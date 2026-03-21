"""
NIGHTWATCH Event Journal
Persistent timestamped log of all astronomical events detected by NIGHTWATCH.

Follows the outward-circle scan pattern:
    starting coords → hopi circles → home bases → new days

Each hourly scan produces a JournalEntry documenting what was found
(or explicitly noting the quiet sky).

presa-nightwatch. velmu-sky. do-good-us.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, date
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

logger = logging.getLogger("NIGHTWATCH.EventJournal")


class EventType(Enum):
    """Types of events the journal can record."""
    FIREBALL = "fireball"
    NEO_APPROACH = "neo_approach"
    METEOR_SHOWER = "meteor_shower"
    SATELLITE_REENTRY = "satellite_reentry"
    SPACE_WEATHER = "space_weather"
    AURORA = "aurora"
    SPORADIC_METEOR = "sporadic_meteor"
    QUIET_SKY = "quiet_sky"


class EventSource(Enum):
    """Data source for the event."""
    NASA_CNEOS = "nasa_cneos"
    NASA_CAD = "nasa_cad"
    NASA_DONKI = "nasa_donki"
    AMS = "ams"
    NOAA_SWPC = "noaa_swpc"
    USSPACECOM = "usspacecom"
    VISUAL_OBSERVATION = "visual_observation"
    NIGHTWATCH_SCAN = "nightwatch_scan"


class ScanRing(Enum):
    """Position in the outward scan pattern."""
    STARTING_COORDS = "starting_coords"    # Home site (Nevada 38.9N 117.4W)
    HOPI_CIRCLE_1 = "hopi_circle_1"        # First ring (~10mi)
    HOPI_CIRCLE_2 = "hopi_circle_2"        # Second ring (~20mi)
    HOPI_CIRCLE_3 = "hopi_circle_3"        # Third ring (~40mi)
    HOME_BASES = "home_bases"              # Known observation sites
    NEW_DAYS = "new_days"                  # Beyond local - national/global
    ORBITAL = "orbital"                    # Space-based events


@dataclass
class ScanCoordinate:
    """A coordinate marked during the outward scan."""
    latitude: float
    longitude: float
    ring: ScanRing
    label: str
    distance_from_home_miles: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            'latitude': self.latitude,
            'longitude': self.longitude,
            'ring': self.ring.value,
            'label': self.label,
            'distance_from_home_miles': self.distance_from_home_miles,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'ScanCoordinate':
        return cls(
            latitude=data['latitude'],
            longitude=data['longitude'],
            ring=ScanRing(data['ring']),
            label=data['label'],
            distance_from_home_miles=data.get('distance_from_home_miles'),
        )


@dataclass
class JournalEvent:
    """A single astronomical event recorded in the journal."""
    event_type: EventType
    source: EventSource
    timestamp: datetime
    title: str
    description: str
    coordinates: Optional[ScanCoordinate] = None
    magnitude: Optional[float] = None
    energy_kt: Optional[float] = None
    velocity_km_s: Optional[float] = None
    distance_au: Optional[float] = None
    distance_miles: Optional[float] = None
    raw_data: Optional[Dict[str, Any]] = None

    def to_dict(self) -> dict:
        d = {
            'event_type': self.event_type.value,
            'source': self.source.value,
            'timestamp': self.timestamp.isoformat(),
            'title': self.title,
            'description': self.description,
            'magnitude': self.magnitude,
            'energy_kt': self.energy_kt,
            'velocity_km_s': self.velocity_km_s,
            'distance_au': self.distance_au,
            'distance_miles': self.distance_miles,
        }
        if self.coordinates:
            d['coordinates'] = self.coordinates.to_dict()
        if self.raw_data:
            d['raw_data'] = self.raw_data
        return d

    @classmethod
    def from_dict(cls, data: dict) -> 'JournalEvent':
        coords = None
        if data.get('coordinates'):
            coords = ScanCoordinate.from_dict(data['coordinates'])
        return cls(
            event_type=EventType(data['event_type']),
            source=EventSource(data['source']),
            timestamp=datetime.fromisoformat(data['timestamp']),
            title=data['title'],
            description=data['description'],
            coordinates=coords,
            magnitude=data.get('magnitude'),
            energy_kt=data.get('energy_kt'),
            velocity_km_s=data.get('velocity_km_s'),
            distance_au=data.get('distance_au'),
            distance_miles=data.get('distance_miles'),
            raw_data=data.get('raw_data'),
        )


@dataclass
class JournalEntry:
    """
    A single hourly scan entry in the event journal.

    Documents what NIGHTWATCH found (or didn't find) during one scan cycle.
    Follows the outward-circle pattern from home coordinates.
    """
    scan_id: str
    scan_time: datetime
    home_lat: float
    home_lon: float
    home_name: str
    events: List[JournalEvent] = field(default_factory=list)
    scan_rings_checked: List[str] = field(default_factory=list)
    active_showers: List[str] = field(default_factory=list)
    space_weather_kp: Optional[float] = None
    sky_conditions: str = "unknown"
    notes: List[str] = field(default_factory=list)

    @property
    def event_count(self) -> int:
        return len(self.events)

    @property
    def has_events(self) -> bool:
        return any(e.event_type != EventType.QUIET_SKY for e in self.events)

    def add_event(self, event: JournalEvent):
        """Add an event to this scan entry."""
        self.events.append(event)

    def to_prayer_string(self) -> str:
        """Format as Lexicon prayer."""
        lines = []
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M')}")

        lat_dir = "N" if self.home_lat >= 0 else "S"
        lon_dir = "W" if self.home_lon < 0 else "E"
        lines.append(f"home-wit: {self.home_name} ({abs(self.home_lat):.1f}{lat_dir} {abs(self.home_lon):.1f}{lon_dir})")

        if self.scan_rings_checked:
            lines.append(f"rings-checked: {', '.join(self.scan_rings_checked)}")

        if self.has_events:
            lines.append(f"events-found: {self.event_count}")
            for event in self.events:
                if event.event_type != EventType.QUIET_SKY:
                    lines.append(f"  {event.event_type.value}: {event.title}")
                    if event.coordinates:
                        lines.append(f"    at {event.coordinates.label}")
        else:
            lines.append("sky-quiet: presa-watching.")

        if self.active_showers:
            lines.append(f"showers-active: {', '.join(self.active_showers)}")

        if self.space_weather_kp is not None:
            kp_desc = "quiet" if self.space_weather_kp < 4 else "active" if self.space_weather_kp < 6 else "storm"
            lines.append(f"space-weather: Kp={self.space_weather_kp:.0f} ({kp_desc})")

        lines.append("")
        lines.append("presa-nightwatch.")
        lines.append("velmu-sky.")
        lines.append("\U0001F70F")

        return "\n".join(lines)

    def to_dict(self) -> dict:
        return {
            'scan_id': self.scan_id,
            'scan_time': self.scan_time.isoformat(),
            'home_lat': self.home_lat,
            'home_lon': self.home_lon,
            'home_name': self.home_name,
            'events': [e.to_dict() for e in self.events],
            'scan_rings_checked': self.scan_rings_checked,
            'active_showers': self.active_showers,
            'space_weather_kp': self.space_weather_kp,
            'sky_conditions': self.sky_conditions,
            'notes': self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'JournalEntry':
        return cls(
            scan_id=data['scan_id'],
            scan_time=datetime.fromisoformat(data['scan_time']),
            home_lat=data['home_lat'],
            home_lon=data['home_lon'],
            home_name=data['home_name'],
            events=[JournalEvent.from_dict(e) for e in data.get('events', [])],
            scan_rings_checked=data.get('scan_rings_checked', []),
            active_showers=data.get('active_showers', []),
            space_weather_kp=data.get('space_weather_kp'),
            sky_conditions=data.get('sky_conditions', 'unknown'),
            notes=data.get('notes', []),
        )


class EventJournal:
    """
    Persistent event journal for NIGHTWATCH.

    Stores entries as JSON Lines (one JSON object per line) for append-only
    durability and easy streaming reads. One file per day.

    Directory structure:
        journal_dir/
            2026/
                2026-03-21.jsonl
                2026-03-22.jsonl
    """

    def __init__(self, journal_dir: str = "~/.nightwatch/journal"):
        self.journal_dir = Path(journal_dir).expanduser()
        self.journal_dir.mkdir(parents=True, exist_ok=True)

    def _day_file(self, dt: datetime) -> Path:
        """Get the journal file for a specific day."""
        year_dir = self.journal_dir / str(dt.year)
        year_dir.mkdir(parents=True, exist_ok=True)
        return year_dir / f"{dt.strftime('%Y-%m-%d')}.jsonl"

    def append(self, entry: JournalEntry):
        """Append a scan entry to the journal."""
        filepath = self._day_file(entry.scan_time)
        with open(filepath, 'a') as f:
            f.write(json.dumps(entry.to_dict()) + '\n')
        logger.info(f"Journal entry appended: {entry.scan_id} ({entry.event_count} events)")

    def read_day(self, dt: datetime) -> List[JournalEntry]:
        """Read all entries for a given day."""
        filepath = self._day_file(dt)
        if not filepath.exists():
            return []

        entries = []
        with open(filepath, 'r') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(JournalEntry.from_dict(json.loads(line)))
                    except (json.JSONDecodeError, KeyError) as e:
                        logger.warning(f"Skipping malformed journal line: {e}")
        return entries

    def read_range(self, start: datetime, end: datetime) -> List[JournalEntry]:
        """Read all entries within a date range."""
        entries = []
        current = start.replace(hour=0, minute=0, second=0, microsecond=0)
        end_day = end.replace(hour=23, minute=59, second=59)

        while current <= end_day:
            day_entries = self.read_day(current)
            for entry in day_entries:
                if start <= entry.scan_time <= end:
                    entries.append(entry)
            current = datetime(current.year, current.month, current.day) + __import__('datetime').timedelta(days=1)

        return sorted(entries, key=lambda e: e.scan_time)

    def get_latest(self, count: int = 10) -> List[JournalEntry]:
        """Get the most recent journal entries."""
        today = datetime.now()
        entries = []
        days_back = 0

        while len(entries) < count and days_back < 30:
            dt = datetime(today.year, today.month, today.day) - __import__('datetime').timedelta(days=days_back)
            day_entries = self.read_day(dt)
            entries.extend(reversed(day_entries))
            days_back += 1

        return entries[:count]

    def count_events_today(self) -> Dict[str, int]:
        """Count events by type for today."""
        today_entries = self.read_day(datetime.now())
        counts: Dict[str, int] = {}
        for entry in today_entries:
            for event in entry.events:
                key = event.event_type.value
                counts[key] = counts.get(key, 0) + 1
        return counts

    def search_events(
        self,
        event_type: Optional[EventType] = None,
        source: Optional[EventSource] = None,
        days_back: int = 7,
        min_magnitude: Optional[float] = None,
    ) -> List[JournalEvent]:
        """Search journal for specific events."""
        from datetime import timedelta
        end = datetime.now()
        start = end - timedelta(days=days_back)

        entries = self.read_range(start, end)
        results = []

        for entry in entries:
            for event in entry.events:
                if event_type and event.event_type != event_type:
                    continue
                if source and event.source != source:
                    continue
                if min_magnitude is not None and event.magnitude is not None:
                    if event.magnitude > min_magnitude:
                        continue
                results.append(event)

        return results


def create_scan_id(scan_time: datetime, home_name: str) -> str:
    """Generate a unique scan ID."""
    return f"{scan_time.strftime('%Y%m%d_%H%M')}_{home_name.lower().replace(' ', '_')}"


def create_hourly_entry(
    home_lat: float = 38.9,
    home_lon: float = -117.4,
    home_name: str = "Nevada",
    scan_time: Optional[datetime] = None,
) -> JournalEntry:
    """Create a new hourly scan entry with default home coordinates."""
    if scan_time is None:
        scan_time = datetime.now()

    scan_id = create_scan_id(scan_time, home_name)

    return JournalEntry(
        scan_id=scan_id,
        scan_time=scan_time,
        home_lat=home_lat,
        home_lon=home_lon,
        home_name=home_name,
        scan_rings_checked=[
            ScanRing.STARTING_COORDS.value,
            ScanRing.HOPI_CIRCLE_1.value,
            ScanRing.HOPI_CIRCLE_2.value,
            ScanRing.HOPI_CIRCLE_3.value,
            ScanRing.HOME_BASES.value,
            ScanRing.NEW_DAYS.value,
            ScanRing.ORBITAL.value,
        ],
    )
