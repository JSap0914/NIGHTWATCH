"""
NIGHTWATCH Hourly Event Log
Persistent record of sky scans, fireball detections, and NEO close approaches.

Each scan cycle writes an entry. Historical entries enable trend analysis
and provide a searchable archive for NIGHTWATCH operations.

presa-nightwatch. varek-log. do-good-us.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, date, timedelta
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


class EventType(Enum):
    """Types of logged events."""
    SCAN = "scan"                    # Routine hourly scan
    FIREBALL = "fireball"            # Fireball detection
    NEO_APPROACH = "neo_approach"    # NEO close approach
    CLOSE_APPROACH = "close_approach"  # Alias for neo_approach (compat)
    SHOWER_ACTIVE = "shower_active"  # Meteor shower peak active
    SHOWER_PEAK = "shower_peak"      # Alias (compat)
    HOURLY_SCAN = "hourly_scan"      # Alias for scan (compat)
    WATCH_CREATED = "watch_created"  # New watch window
    WATCH_EXPIRED = "watch_expired"  # Watch window expired
    DEBRIS_SEARCH = "debris_search"  # Hopi circles search initiated
    GEOMAG_STORM = "geomag_storm"    # Geomagnetic storm event
    SPACE_WEATHER = "space_weather"  # General space weather alert


class ScanResult(Enum):
    """Result of an hourly scan."""
    CLEAR = "clear"          # No events detected
    EVENT = "event"          # One or more events found
    ERROR = "error"          # API or connectivity error
    SKIPPED = "skipped"      # Scan skipped (e.g., daytime)


class ScanRing(Enum):
    """Which Hopi circle ring the event was detected in."""
    HOME_BASE = "home_base"       # Circle 0: observatory site
    RING_1 = "ring_1"             # Circle 1: 10mi
    RING_2 = "ring_2"             # Circle 2: 20mi
    RING_3 = "ring_3"             # Circle 3: 40mi
    RING_4 = "ring_4"             # Circle 4: 80mi
    RING_5 = "ring_5"             # Circle 5: 160mi (max scan)
    ORBITAL = "orbital"           # Space-based (NEOs, approaches)
    GLOBAL = "global"             # Worldwide fireball reports


class GeomagnStormLevel(Enum):
    """NOAA G-scale geomagnetic storm levels.

    Scale defined by NOAA Space Weather Prediction Center.
    Kp index thresholds for each level.
    """
    QUIET = "quiet"      # Kp 0-3, no storm
    G1_MINOR = "G1"      # Kp 5, minor
    G2_MODERATE = "G2"   # Kp 6, moderate
    G3_STRONG = "G3"     # Kp 7, strong
    G4_SEVERE = "G4"     # Kp 8, severe
    G5_EXTREME = "G5"    # Kp 9, extreme

    @property
    def kp_min(self) -> int:
        """Minimum Kp index for this storm level."""
        kp_map = {
            "quiet": 0, "G1": 5, "G2": 6, "G3": 7, "G4": 8, "G5": 9,
        }
        return kp_map.get(self.value, 0)

    @property
    def aurora_latitude_approx(self) -> float:
        """Approximate lowest latitude where aurora may be visible (degrees N/S).

        Based on NOAA Geomagnetic Storm Scale.
        """
        lat_map = {
            "quiet": 67.0,
            "G1": 60.0,   # Northern states, Scandinavia
            "G2": 55.0,   # Pacific NW, UK, N Germany
            "G3": 50.0,   # Oregon, S England, N France
            "G4": 45.0,   # California, Mediterranean
            "G5": 40.0,   # Can reach below 40N in extreme events
        }
        return lat_map.get(self.value, 67.0)

    def observable_from(self, observer_lat: float) -> bool:
        """Check if aurora would be potentially observable from given latitude."""
        return abs(observer_lat) >= self.aurora_latitude_approx

    @property
    def observing_impact(self) -> str:
        """Impact on astronomical observing conditions."""
        impacts = {
            "quiet": "none",
            "G1": "minimal - possible faint horizon glow at high latitudes",
            "G2": "minor - aurora may compete with faint targets above 55N",
            "G3": "moderate - bright aurora possible above 50N, possible horizon glow at 40N",
            "G4": "significant - aurora visible at mid-latitudes, sky brightness affected",
            "G5": "severe - bright aurora at low latitudes, significant sky glow everywhere",
        }
        return impacts.get(self.value, "unknown")


@dataclass
class EventLogEntry:
    """A single entry in the NIGHTWATCH event log."""
    timestamp: str
    event_type: str
    scan_result: str
    summary: str
    details: Dict[str, Any] = field(default_factory=dict)
    coordinates: Optional[Dict[str, float]] = None
    hopi_circle: Optional[int] = None  # Which search circle this falls in (1=closest)
    source: Optional[str] = None

    @classmethod
    def from_scan(
        cls,
        result: ScanResult,
        summary: str,
        fireballs_found: int = 0,
        neo_approaches: int = 0,
        active_windows: int = 0,
        observer_lat: float = 38.9,
        observer_lon: float = -117.4,
    ) -> 'EventLogEntry':
        """Create a scan log entry."""
        return cls(
            timestamp=datetime.utcnow().isoformat() + 'Z',
            event_type=EventType.SCAN.value,
            scan_result=result.value,
            summary=summary,
            details={
                'fireballs_found': fireballs_found,
                'neo_approaches': neo_approaches,
                'active_windows': active_windows,
            },
            coordinates={'lat': observer_lat, 'lon': observer_lon},
            source='nightwatch-scan',
        )

    @classmethod
    def from_fireball(
        cls,
        fireball_id: str,
        lat: Optional[float],
        lon: Optional[float],
        magnitude: Optional[float],
        energy_kt: Optional[float],
        velocity_km_s: Optional[float],
        hopi_circle: Optional[int] = None,
    ) -> 'EventLogEntry':
        """Create a fireball event log entry."""
        coords = None
        if lat is not None and lon is not None:
            coords = {'lat': lat, 'lon': lon}

        return cls(
            timestamp=datetime.utcnow().isoformat() + 'Z',
            event_type=EventType.FIREBALL.value,
            scan_result=ScanResult.EVENT.value,
            summary=f"Fireball {fireball_id} detected",
            details={
                'fireball_id': fireball_id,
                'magnitude': magnitude,
                'energy_kt': energy_kt,
                'velocity_km_s': velocity_km_s,
            },
            coordinates=coords,
            hopi_circle=hopi_circle,
            source='cneos' if not fireball_id.startswith('AMS') else 'ams',
        )

    @classmethod
    def from_geomag_storm(
        cls,
        level: 'GeomagnStormLevel',
        kp_index: int,
        trigger: str = "",
        observer_lat: float = 38.9,
        observer_lon: float = -117.4,
        aurora_reported: bool = False,
    ) -> 'EventLogEntry':
        """Create a geomagnetic storm event log entry.

        Args:
            level: NOAA G-scale storm level
            kp_index: Planetary K-index value (0-9)
            trigger: What caused the storm (CME, CH HSS, etc.)
            observer_lat: Observer latitude for aurora assessment
            observer_lon: Observer longitude
            aurora_reported: Whether aurora has been reported at/near site
        """
        aurora_possible = level.observable_from(observer_lat)
        return cls(
            timestamp=datetime.utcnow().isoformat() + 'Z',
            event_type=EventType.GEOMAG_STORM.value,
            scan_result=ScanResult.EVENT.value,
            summary=f"Geomagnetic storm {level.value} (Kp={kp_index})",
            details={
                'storm_level': level.value,
                'kp_index': kp_index,
                'trigger': trigger,
                'aurora_possible_at_site': aurora_possible,
                'aurora_min_latitude': level.aurora_latitude_approx,
                'aurora_reported': aurora_reported,
                'observing_impact': level.observing_impact,
            },
            coordinates={'lat': observer_lat, 'lon': observer_lon},
            source='noaa-swpc',
        )

    @classmethod
    def from_neo_approach(
        cls,
        designation: str,
        distance_lunar: float,
        distance_km: float,
        velocity_km_s: float,
        diameter_max_m: Optional[float],
        approach_date: str,
    ) -> 'EventLogEntry':
        """Create a NEO close approach log entry."""
        return cls(
            timestamp=datetime.utcnow().isoformat() + 'Z',
            event_type=EventType.NEO_APPROACH.value,
            scan_result=ScanResult.EVENT.value,
            summary=f"NEO {designation} at {distance_lunar:.2f} LD",
            details={
                'designation': designation,
                'distance_lunar': distance_lunar,
                'distance_km': distance_km,
                'velocity_km_s': velocity_km_s,
                'diameter_max_m': diameter_max_m,
                'approach_date': approach_date,
            },
            source='cneos-cad',
        )


class EventLog:
    """
    Persistent event log for NIGHTWATCH hourly scans.

    Stores entries as JSON lines (one JSON object per line) for efficient
    append-only writes and easy parsing. Files are organized by date.

    Directory structure:
        log_dir/
            2026-03-22.jsonl
            2026-03-23.jsonl
            ...
    """

    def __init__(self, log_dir: str = "data/event_logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def _log_file_for_date(self, dt: Optional[datetime] = None) -> Path:
        """Get the log file path for a given date."""
        if dt is None:
            dt = datetime.utcnow()
        return self.log_dir / f"{dt.strftime('%Y-%m-%d')}.jsonl"

    def append(self, entry: EventLogEntry) -> None:
        """Append an entry to today's log file."""
        log_file = self._log_file_for_date()
        try:
            with open(log_file, 'a') as f:
                f.write(json.dumps(asdict(entry)) + '\n')
            logger.debug(f"Event logged: {entry.event_type} - {entry.summary}")
        except OSError as e:
            logger.error(f"Failed to write event log: {e}")

    def read_today(self) -> List[EventLogEntry]:
        """Read all entries from today's log."""
        return self.read_date(datetime.utcnow())

    def read_date(self, dt: datetime) -> List[EventLogEntry]:
        """Read all entries for a specific date."""
        log_file = self._log_file_for_date(dt)
        if not log_file.exists():
            return []

        entries = []
        try:
            with open(log_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        data = json.loads(line)
                        entries.append(EventLogEntry(**data))
        except (OSError, json.JSONDecodeError) as e:
            logger.error(f"Failed to read event log {log_file}: {e}")

        return entries

    def read_range(
        self, start_date: datetime, end_date: datetime
    ) -> List[EventLogEntry]:
        """Read entries across a date range."""
        entries = []
        current = start_date.date()
        end = end_date.date()
        while current <= end:
            dt = datetime.combine(current, datetime.min.time())
            entries.extend(self.read_date(dt))
            current = current + timedelta(days=1)
        return entries

    def count_events_today(self, event_type: Optional[EventType] = None) -> int:
        """Count events logged today, optionally filtered by type."""
        entries = self.read_today()
        if event_type:
            return sum(1 for e in entries if e.event_type == event_type.value)
        return len(entries)

    def get_last_scan(self) -> Optional[EventLogEntry]:
        """Get the most recent scan entry."""
        entries = self.read_today()
        scans = [e for e in entries if e.event_type == EventType.SCAN.value]
        return scans[-1] if scans else None

    def get_fireballs_today(self) -> List[EventLogEntry]:
        """Get all fireball events logged today."""
        entries = self.read_today()
        return [e for e in entries if e.event_type == EventType.FIREBALL.value]

    def get_neo_approaches_today(self) -> List[EventLogEntry]:
        """Get all NEO approach events logged today."""
        entries = self.read_today()
        return [e for e in entries if e.event_type == EventType.NEO_APPROACH.value]

    def get_space_weather_today(self) -> List[EventLogEntry]:
        """Get all space weather events logged today (geomagnetic storms, alerts)."""
        entries = self.read_today()
        weather_types = {EventType.GEOMAG_STORM.value, EventType.SPACE_WEATHER.value}
        return [e for e in entries if e.event_type in weather_types]

    def get_latest_storm_level(self) -> Optional[str]:
        """Get the most recent geomagnetic storm level logged today."""
        storms = self.get_space_weather_today()
        geomag = [s for s in storms if s.event_type == EventType.GEOMAG_STORM.value]
        if geomag:
            return geomag[-1].details.get('storm_level', 'quiet')
        return None

    def generate_daily_summary(self, dt: Optional[datetime] = None) -> str:
        """
        Generate a daily summary in Lexicon style.

        Returns a formatted report of the day's events.
        """
        if dt is None:
            dt = datetime.utcnow()
        entries = self.read_date(dt)

        if not entries:
            return f"varek-log: {dt.strftime('%Y-%m-%d')}\nne-events. sky-quiet.\nes-presa.\n"

        scans = [e for e in entries if e.event_type == EventType.SCAN.value]
        fireballs = [e for e in entries if e.event_type == EventType.FIREBALL.value]
        neos = [e for e in entries if e.event_type == EventType.NEO_APPROACH.value]
        storms = [e for e in entries if e.event_type == EventType.GEOMAG_STORM.value]

        lines = [
            f"varek-log: {dt.strftime('%Y-%m-%d')}",
            f"scans-completed: {len(scans)}",
        ]

        if fireballs:
            lines.append(f"fireballs-detected: {len(fireballs)}")
            for fb in fireballs:
                lines.append(f"  luminara: {fb.summary}")

        if neos:
            lines.append(f"neo-approaches: {len(neos)}")
            for neo in neos:
                lines.append(f"  approach: {neo.summary}")

        if storms:
            lines.append(f"geomag-events: {len(storms)}")
            for storm in storms:
                kp = storm.details.get('kp_index', '?')
                lines.append(f"  storm: {storm.summary} (Kp={kp})")

        if not fireballs and not neos and not storms:
            lines.append("sky-quiet. ne-events.")

        lines.append("")
        lines.append("es-presa.")

        return "\n".join(lines)
