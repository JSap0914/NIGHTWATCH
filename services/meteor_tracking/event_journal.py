"""
NIGHTWATCH Event Journal
Persistent structured log of all sky events detected during scans.

Each scan cycle records findings from starting coords through hopi circles
to home bases, marking events along outward-going circles.

presa-nightwatch. velmu-sky. do-good-us.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


class EventType(Enum):
    """Types of sky events nightwatch tracks."""
    FIREBALL = "fireball"
    BOLIDE = "bolide"
    NEO_APPROACH = "neo_approach"
    METEOR_SHOWER = "meteor_shower"
    SPACE_WEATHER = "space_weather"
    AURORA = "aurora"
    SPORADIC_METEOR = "sporadic_meteor"
    SATELLITE_REENTRY = "satellite_reentry"


class EventSource(Enum):
    """Data source for events."""
    NASA_CNEOS = "nasa_cneos"
    AMS = "ams"
    NOAA_SWPC = "noaa_swpc"
    IAU_MPC = "iau_mpc"
    OBSERVER = "observer"
    NIGHTWATCH_SCAN = "nightwatch_scan"


class ScanZone(Enum):
    """Zone within the hopi circles search pattern."""
    STARTING_COORDS = "starting_coords"    # Exact observatory location
    CIRCLE_1 = "circle_1"                  # 10mi inner ring
    CIRCLE_2 = "circle_2"                  # 20mi ring
    CIRCLE_3 = "circle_3"                  # 40mi ring
    CIRCLE_4 = "circle_4"                  # 80mi ring
    CIRCLE_5 = "circle_5"                  # 100mi outer ring
    HOME_BASE = "home_base"                # Known location check
    NEW_DAYS = "new_days"                  # Upcoming/recent events beyond circles


@dataclass
class SkyEvent:
    """A single sky event detected during a scan."""
    event_id: str
    event_type: EventType
    source: EventSource
    timestamp: datetime
    scan_zone: ScanZone

    # Location
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    altitude_km: Optional[float] = None

    # Event specifics
    magnitude: Optional[float] = None
    velocity_km_s: Optional[float] = None
    energy_kt: Optional[float] = None
    duration_seconds: Optional[float] = None

    # Classification
    significance: str = "routine"  # routine, notable, significant, major, exceptional
    description: str = ""
    details: Dict[str, Any] = field(default_factory=dict)

    # Search pattern context
    distance_from_center_mi: Optional[float] = None
    home_base_name: Optional[str] = None
    bearing_from_center_deg: Optional[float] = None

    def to_dict(self) -> dict:
        """Serialize for JSON storage."""
        d = {
            'event_id': self.event_id,
            'event_type': self.event_type.value,
            'source': self.source.value,
            'timestamp': self.timestamp.isoformat(),
            'scan_zone': self.scan_zone.value,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'altitude_km': self.altitude_km,
            'magnitude': self.magnitude,
            'velocity_km_s': self.velocity_km_s,
            'energy_kt': self.energy_kt,
            'duration_seconds': self.duration_seconds,
            'significance': self.significance,
            'description': self.description,
            'details': self.details,
            'distance_from_center_mi': self.distance_from_center_mi,
            'home_base_name': self.home_base_name,
            'bearing_from_center_deg': self.bearing_from_center_deg,
        }
        return d

    @classmethod
    def from_dict(cls, d: dict) -> 'SkyEvent':
        """Deserialize from JSON storage."""
        return cls(
            event_id=d['event_id'],
            event_type=EventType(d['event_type']),
            source=EventSource(d['source']),
            timestamp=datetime.fromisoformat(d['timestamp']),
            scan_zone=ScanZone(d['scan_zone']),
            latitude=d.get('latitude'),
            longitude=d.get('longitude'),
            altitude_km=d.get('altitude_km'),
            magnitude=d.get('magnitude'),
            velocity_km_s=d.get('velocity_km_s'),
            energy_kt=d.get('energy_kt'),
            duration_seconds=d.get('duration_seconds'),
            significance=d.get('significance', 'routine'),
            description=d.get('description', ''),
            details=d.get('details', {}),
            distance_from_center_mi=d.get('distance_from_center_mi'),
            home_base_name=d.get('home_base_name'),
            bearing_from_center_deg=d.get('bearing_from_center_deg'),
        )


@dataclass
class ScanRecord:
    """Record of a single hourly scan cycle."""
    scan_id: str
    scan_time: datetime
    center_lat: float
    center_lon: float
    center_name: str
    events: List[SkyEvent] = field(default_factory=list)
    zones_scanned: List[str] = field(default_factory=list)
    home_bases_checked: List[str] = field(default_factory=list)
    space_weather_summary: str = ""
    active_showers: List[str] = field(default_factory=list)
    scan_duration_seconds: float = 0.0
    notes: List[str] = field(default_factory=list)

    @property
    def event_count(self) -> int:
        return len(self.events)

    @property
    def has_significant_events(self) -> bool:
        return any(
            e.significance in ("significant", "major", "exceptional")
            for e in self.events
        )

    def to_dict(self) -> dict:
        return {
            'scan_id': self.scan_id,
            'scan_time': self.scan_time.isoformat(),
            'center_lat': self.center_lat,
            'center_lon': self.center_lon,
            'center_name': self.center_name,
            'events': [e.to_dict() for e in self.events],
            'zones_scanned': self.zones_scanned,
            'home_bases_checked': self.home_bases_checked,
            'space_weather_summary': self.space_weather_summary,
            'active_showers': self.active_showers,
            'scan_duration_seconds': self.scan_duration_seconds,
            'notes': self.notes,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'ScanRecord':
        return cls(
            scan_id=d['scan_id'],
            scan_time=datetime.fromisoformat(d['scan_time']),
            center_lat=d['center_lat'],
            center_lon=d['center_lon'],
            center_name=d['center_name'],
            events=[SkyEvent.from_dict(e) for e in d.get('events', [])],
            zones_scanned=d.get('zones_scanned', []),
            home_bases_checked=d.get('home_bases_checked', []),
            space_weather_summary=d.get('space_weather_summary', ''),
            active_showers=d.get('active_showers', []),
            scan_duration_seconds=d.get('scan_duration_seconds', 0.0),
            notes=d.get('notes', []),
        )

    def to_lexicon_summary(self) -> str:
        """Format scan record as Lexicon status."""
        lines = []
        lines.append("nightwatch-scan-complete.")
        lines.append(f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M')}")
        lines.append(f"center-wit: {self.center_name} ({self.center_lat:.1f}N {abs(self.center_lon):.1f}W)")
        lines.append(f"zones-scanned: {len(self.zones_scanned)}")
        lines.append(f"events-found: {self.event_count}")

        if self.space_weather_summary:
            lines.append(f"space-weather: {self.space_weather_summary}")

        if self.active_showers:
            lines.append(f"active-showers: {', '.join(self.active_showers)}")

        for event in self.events:
            sig_marker = "!" if event.significance in ("major", "exceptional") else ""
            lines.append(f"  {sig_marker}{event.scan_zone.value}: {event.description}")

        if not self.events:
            lines.append("  sky-quiet. presa-watching.")

        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")
        return "\n".join(lines)


class EventJournal:
    """
    Persistent event journal for NIGHTWATCH scans.

    Stores scan records and events to disk for historical reference.
    Supports querying by date, zone, event type, and significance.
    """

    def __init__(self, journal_dir: Optional[str] = None):
        self.journal_dir = Path(journal_dir) if journal_dir else Path.home() / ".nightwatch" / "journal"
        self.journal_dir.mkdir(parents=True, exist_ok=True)
        self._scan_records: List[ScanRecord] = []
        self._loaded_dates: set = set()

    def _date_file(self, dt: datetime) -> Path:
        """Get journal file path for a given date."""
        return self.journal_dir / f"scan_{dt.strftime('%Y%m%d')}.json"

    def _load_date(self, dt: datetime):
        """Load scan records for a specific date."""
        date_key = dt.strftime('%Y%m%d')
        if date_key in self._loaded_dates:
            return

        filepath = self._date_file(dt)
        if filepath.exists():
            try:
                with open(filepath, 'r') as f:
                    data = json.load(f)
                for record_data in data.get('scans', []):
                    record = ScanRecord.from_dict(record_data)
                    if not any(r.scan_id == record.scan_id for r in self._scan_records):
                        self._scan_records.append(record)
            except (json.JSONDecodeError, KeyError) as e:
                logger.warning(f"Could not load journal for {date_key}: {e}")

        self._loaded_dates.add(date_key)

    def record_scan(self, scan: ScanRecord):
        """Record a completed scan."""
        self._scan_records.append(scan)
        self._save_date(scan.scan_time)
        logger.info(
            f"Scan recorded: {scan.scan_id} - "
            f"{scan.event_count} events, "
            f"{len(scan.zones_scanned)} zones"
        )

    def _save_date(self, dt: datetime):
        """Save all scans for a given date to disk."""
        date_key = dt.strftime('%Y%m%d')
        filepath = self._date_file(dt)

        # Get all scans for this date
        date_scans = [
            s for s in self._scan_records
            if s.scan_time.strftime('%Y%m%d') == date_key
        ]

        data = {
            'date': dt.strftime('%Y-%m-%d'),
            'scan_count': len(date_scans),
            'scans': [s.to_dict() for s in date_scans],
        }

        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)

    def get_scans_for_date(self, dt: datetime) -> List[ScanRecord]:
        """Get all scans for a specific date."""
        self._load_date(dt)
        date_key = dt.strftime('%Y%m%d')
        return [
            s for s in self._scan_records
            if s.scan_time.strftime('%Y%m%d') == date_key
        ]

    def get_recent_scans(self, count: int = 10) -> List[ScanRecord]:
        """Get most recent scan records."""
        # Load today's scans
        self._load_date(datetime.now())
        sorted_scans = sorted(self._scan_records, key=lambda s: s.scan_time, reverse=True)
        return sorted_scans[:count]

    def get_significant_events(self, days: int = 7) -> List[SkyEvent]:
        """Get significant events from recent scans."""
        events = []
        now = datetime.now()
        for i in range(days):
            dt = datetime(now.year, now.month, now.day)
            dt = dt.replace(day=max(1, dt.day - i))
            self._load_date(dt)

        for scan in self._scan_records:
            for event in scan.events:
                if event.significance in ("significant", "major", "exceptional"):
                    events.append(event)

        return sorted(events, key=lambda e: e.timestamp, reverse=True)

    def get_events_by_zone(self, zone: ScanZone, days: int = 7) -> List[SkyEvent]:
        """Get events from a specific scan zone."""
        events = []
        now = datetime.now()
        for i in range(days):
            dt = datetime(now.year, now.month, now.day)
            dt = dt.replace(day=max(1, dt.day - i))
            self._load_date(dt)

        for scan in self._scan_records:
            for event in scan.events:
                if event.scan_zone == zone:
                    events.append(event)

        return sorted(events, key=lambda e: e.timestamp, reverse=True)

    def get_event_count_by_type(self, days: int = 30) -> Dict[str, int]:
        """Get event counts grouped by type."""
        counts: Dict[str, int] = {}
        now = datetime.now()
        for i in range(days):
            dt = datetime(now.year, now.month, now.day)
            dt = dt.replace(day=max(1, dt.day - i))
            self._load_date(dt)

        for scan in self._scan_records:
            for event in scan.events:
                key = event.event_type.value
                counts[key] = counts.get(key, 0) + 1

        return counts

    def to_lexicon_journal(self, days: int = 1) -> str:
        """Generate Lexicon-formatted journal summary."""
        scans = []
        now = datetime.now()
        for i in range(days):
            dt = datetime(now.year, now.month, now.day)
            dt = dt.replace(day=max(1, dt.day - i))
            scans.extend(self.get_scans_for_date(dt))

        if not scans:
            return "nightwatch-journal.\nne-scans-yet.\npresa-when-called."

        lines = ["nightwatch-journal."]
        lines.append(f"days-covered: {days}")
        lines.append(f"total-scans: {len(scans)}")

        total_events = sum(s.event_count for s in scans)
        lines.append(f"total-events: {total_events}")

        significant = [
            e for s in scans for e in s.events
            if e.significance in ("significant", "major", "exceptional")
        ]
        if significant:
            lines.append(f"significant-events: {len(significant)}")
            for event in significant[:5]:
                lines.append(f"  {event.description}")

        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("velmu-sky.")
        return "\n".join(lines)
