"""
NIGHTWATCH Hourly Event Log
Persistent log of astronomical events detected during watch sessions.

Records fireballs, close approaches, shower activity, and sporadic events
in a structured format that follows the Hopi circles outward-scan pattern.

Storage: JSON-lines file at ~/.nightwatch/event_log.jsonl
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


class EventType(Enum):
    """Types of astronomical events NIGHTWATCH can log."""
    FIREBALL = "fireball"
    CLOSE_APPROACH = "close_approach"
    SHOWER_PEAK = "shower_peak"
    SPORADIC_METEOR = "sporadic_meteor"
    NEO_DISCOVERY = "neo_discovery"
    SPACE_WEATHER = "space_weather"
    HOURLY_SCAN = "hourly_scan"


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


@dataclass
class EventLogEntry:
    """A single event log entry."""
    timestamp: str
    event_type: str
    scan_ring: str
    summary: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    magnitude: Optional[float] = None
    distance_ld: Optional[float] = None
    velocity_km_s: Optional[float] = None
    source: Optional[str] = None
    designation: Optional[str] = None
    prayer_fragment: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        d = asdict(self)
        # Remove None values for compact storage
        return {k: v for k, v in d.items() if v is not None}

    def to_json_line(self) -> str:
        """Format as a single JSON line."""
        return json.dumps(self.to_dict(), separators=(',', ':'))

    @classmethod
    def from_dict(cls, data: dict) -> 'EventLogEntry':
        """Create from dictionary."""
        return cls(
            timestamp=data['timestamp'],
            event_type=data['event_type'],
            scan_ring=data['scan_ring'],
            summary=data['summary'],
            latitude=data.get('latitude'),
            longitude=data.get('longitude'),
            magnitude=data.get('magnitude'),
            distance_ld=data.get('distance_ld'),
            velocity_km_s=data.get('velocity_km_s'),
            source=data.get('source'),
            designation=data.get('designation'),
            prayer_fragment=data.get('prayer_fragment'),
            metadata=data.get('metadata', {}),
        )


class EventLog:
    """
    Persistent event log for NIGHTWATCH astronomical events.

    Uses JSON-lines format for append-friendly storage.
    Each line is a complete JSON object (one event per line).

    File location: ~/.nightwatch/event_log.jsonl
    """

    DEFAULT_PATH = Path.home() / ".nightwatch" / "event_log.jsonl"

    def __init__(self, log_path: Optional[Path] = None):
        self.log_path = log_path or self.DEFAULT_PATH
        self._ensure_directory()

    def _ensure_directory(self):
        """Create parent directory if it doesn't exist."""
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def log_event(self, entry: EventLogEntry):
        """Append an event to the log file."""
        try:
            with open(self.log_path, 'a') as f:
                f.write(entry.to_json_line() + '\n')
            logger.debug(f"Event logged: {entry.event_type} — {entry.summary}")
        except OSError as e:
            logger.error(f"Failed to write event log: {e}")

    def log_fireball(
        self,
        lat: float,
        lon: float,
        magnitude: Optional[float],
        velocity_km_s: Optional[float],
        source: str,
        scan_ring: ScanRing = ScanRing.GLOBAL,
    ):
        """Convenience method to log a fireball detection."""
        lat_dir = "N" if lat >= 0 else "S"
        lon_dir = "W" if lon < 0 else "E"
        coords = f"{abs(lat):.1f}{lat_dir} {abs(lon):.1f}{lon_dir}"
        mag_str = f"mag {magnitude:.0f}" if magnitude else "mag unknown"

        entry = EventLogEntry(
            timestamp=datetime.utcnow().isoformat(),
            event_type=EventType.FIREBALL.value,
            scan_ring=scan_ring.value,
            summary=f"Fireball at {coords} ({mag_str})",
            latitude=lat,
            longitude=lon,
            magnitude=magnitude,
            velocity_km_s=velocity_km_s,
            source=source,
            prayer_fragment=f"luminara-flash: {coords}",
        )
        self.log_event(entry)

    def log_close_approach(
        self,
        designation: str,
        distance_ld: float,
        velocity_km_s: float,
        diameter_m: Optional[float],
        approach_date: datetime,
    ):
        """Convenience method to log a NEO close approach."""
        size = f"{diameter_m:.0f}m" if diameter_m else "size-unknown"
        entry = EventLogEntry(
            timestamp=datetime.utcnow().isoformat(),
            event_type=EventType.CLOSE_APPROACH.value,
            scan_ring=ScanRing.ORBITAL.value,
            summary=f"NEO {designation} at {distance_ld:.2f} LD ({size})",
            distance_ld=distance_ld,
            velocity_km_s=velocity_km_s,
            designation=designation,
            source="CNEOS-CAD",
            prayer_fragment=f"neo-approach: {designation} dist {distance_ld:.2f}LD",
            metadata={
                "approach_date": approach_date.isoformat(),
                "estimated_diameter_m": diameter_m,
            },
        )
        self.log_event(entry)

    def log_hourly_scan(
        self,
        location_name: str,
        lat: float,
        lon: float,
        fireballs_found: int = 0,
        approaches_found: int = 0,
        active_showers: int = 0,
    ):
        """Log an hourly scan cycle completion."""
        entry = EventLogEntry(
            timestamp=datetime.utcnow().isoformat(),
            event_type=EventType.HOURLY_SCAN.value,
            scan_ring=ScanRing.HOME_BASE.value,
            summary=(
                f"Hourly scan from {location_name}: "
                f"{fireballs_found} fireballs, "
                f"{approaches_found} approaches, "
                f"{active_showers} active showers"
            ),
            latitude=lat,
            longitude=lon,
            source="nightwatch-scanner",
            metadata={
                "fireballs_found": fireballs_found,
                "approaches_found": approaches_found,
                "active_showers": active_showers,
            },
        )
        self.log_event(entry)

    def get_recent_events(
        self,
        count: int = 50,
        event_type: Optional[EventType] = None,
    ) -> List[EventLogEntry]:
        """
        Read recent events from the log.

        Args:
            count: Maximum number of events to return
            event_type: Filter by event type (None = all)

        Returns:
            List of recent events (newest first)
        """
        if not self.log_path.exists():
            return []

        entries = []
        try:
            with open(self.log_path, 'r') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                        entry = EventLogEntry.from_dict(data)
                        if event_type is None or entry.event_type == event_type.value:
                            entries.append(entry)
                    except (json.JSONDecodeError, KeyError):
                        continue
        except OSError as e:
            logger.error(f"Failed to read event log: {e}")

        # Return most recent entries
        return entries[-count:][::-1]

    def get_event_count(self) -> int:
        """Get total number of events in the log."""
        if not self.log_path.exists():
            return 0
        count = 0
        try:
            with open(self.log_path, 'r') as f:
                for line in f:
                    if line.strip():
                        count += 1
        except OSError:
            pass
        return count
