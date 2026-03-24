"""
NIGHTWATCH Event Journal
Persistent hourly event log for celestial monitoring.

Records fireballs, NEO close approaches, and shower activity
in structured format with Lexicon annotations.

Starting coords → hopi circles → home bases → new days.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, date
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


class EventType(Enum):
    """Types of events tracked in the journal."""
    FIREBALL = "fireball"
    NEO_APPROACH = "neo_approach"
    SHOWER_ACTIVE = "shower_active"
    SHOWER_UPCOMING = "shower_upcoming"
    SPACE_WEATHER = "space_weather"
    HOURLY_SCAN = "hourly_scan"
    HISTORIC_TRACE = "historic_trace"


class ScanRegion(Enum):
    """Scan regions following the hopi circles pattern."""
    STARTING_COORDS = "starting_coords"     # Observer location origin
    CIRCLE_1 = "circle_1"                    # Inner circle (10 mi)
    CIRCLE_2 = "circle_2"                    # Second circle (20 mi)
    CIRCLE_3 = "circle_3"                    # Third circle (40 mi)
    CIRCLE_4 = "circle_4"                    # Fourth circle (80 mi)
    CIRCLE_5 = "circle_5"                    # Outer circle (100 mi)
    HOME_BASE = "home_base"                  # Home base summary
    NEW_DAY = "new_day"                      # Day transition marker


@dataclass
class JournalEntry:
    """A single journal entry recording an event or scan result."""
    timestamp: str
    event_type: str
    scan_region: str
    title: str
    coordinates_lat: Optional[float]
    coordinates_lon: Optional[float]
    details: Dict[str, Any]
    prayer_fragment: Optional[str] = None
    source: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "event_type": self.event_type,
            "scan_region": self.scan_region,
            "title": self.title,
            "coordinates_lat": self.coordinates_lat,
            "coordinates_lon": self.coordinates_lon,
            "details": self.details,
            "prayer_fragment": self.prayer_fragment,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "JournalEntry":
        return cls(**data)


@dataclass
class HourlyScanResult:
    """Results of an hourly scan cycle."""
    scan_time: datetime
    observer_lat: float
    observer_lon: float
    location_name: str
    entries: List[JournalEntry] = field(default_factory=list)
    fireballs_found: int = 0
    neo_approaches_found: int = 0
    active_showers: int = 0
    api_errors: List[str] = field(default_factory=list)

    @property
    def total_events(self) -> int:
        return self.fireballs_found + self.neo_approaches_found

    @property
    def scan_id(self) -> str:
        return self.scan_time.strftime("%Y%m%d_%H%M")

    def to_lexicon(self) -> str:
        """Format scan result as Lexicon report."""
        lines = []
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(
            f"origin: {self.location_name} "
            f"({abs(self.observer_lat):.1f}{'N' if self.observer_lat >= 0 else 'S'} "
            f"{abs(self.observer_lon):.1f}{'W' if self.observer_lon < 0 else 'E'})"
        )
        lines.append("")

        # Scan results by region
        regions_with_entries: Dict[str, List[JournalEntry]] = {}
        for entry in self.entries:
            region = entry.scan_region
            if region not in regions_with_entries:
                regions_with_entries[region] = []
            regions_with_entries[region].append(entry)

        if regions_with_entries:
            for region, entries in regions_with_entries.items():
                lines.append(f"scan-{region}:")
                for entry in entries:
                    lines.append(f"  wit: {entry.title}")
                    if entry.prayer_fragment:
                        lines.append(f"  {entry.prayer_fragment}")
                lines.append("")
        else:
            lines.append("scan-result: sky-quiet")
            lines.append("ne-luminara-this-hour.")
            lines.append("")

        # Summary
        if self.total_events > 0:
            lines.append(f"events-total: {self.total_events}")
        if self.fireballs_found > 0:
            lines.append(f"luminara-count: {self.fireballs_found}")
        if self.neo_approaches_found > 0:
            lines.append(f"neo-passing: {self.neo_approaches_found}")
        if self.active_showers > 0:
            lines.append(f"showers-active: {self.active_showers}")

        if self.api_errors:
            lines.append(f"api-ne-reach: {len(self.api_errors)}")

        lines.append("")
        lines.append("presa-scan-complete.")
        lines.append("es-home-nightwatch.")

        return "\n".join(lines)


class EventJournal:
    """
    Persistent event journal for NIGHTWATCH celestial monitoring.

    Stores entries organized by day, with each day's file containing
    all hourly scan results and event detections.

    Directory structure:
        journal/
            2026-03-24.json    # One file per day
            2026-03-25.json
            latest_scan.json   # Most recent scan result
    """

    def __init__(self, journal_dir: Optional[str] = None):
        if journal_dir:
            self.journal_dir = Path(journal_dir)
        else:
            self.journal_dir = Path.home() / ".nightwatch" / "journal"
        self.journal_dir.mkdir(parents=True, exist_ok=True)

    def _day_file(self, day: date) -> Path:
        """Get file path for a specific day's journal."""
        return self.journal_dir / f"{day.isoformat()}.json"

    def _load_day(self, day: date) -> List[dict]:
        """Load entries for a specific day."""
        path = self._day_file(day)
        if not path.exists():
            return []
        try:
            with open(path, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            logger.warning(f"Could not load journal for {day}: {e}")
            return []

    def _save_day(self, day: date, entries: List[dict]):
        """Save entries for a specific day."""
        path = self._day_file(day)
        try:
            with open(path, "w") as f:
                json.dump(entries, f, indent=2, default=str)
        except IOError as e:
            logger.error(f"Could not save journal for {day}: {e}")

    def record_entry(self, entry: JournalEntry):
        """Record a single journal entry."""
        today = date.today()
        entries = self._load_day(today)
        entries.append(entry.to_dict())
        self._save_day(today, entries)
        logger.debug(f"Journal entry recorded: {entry.title}")

    def record_scan(self, scan: HourlyScanResult):
        """Record a full hourly scan result."""
        today = date.today()
        entries = self._load_day(today)

        # Add scan marker entry
        scan_entry = JournalEntry(
            timestamp=scan.scan_time.isoformat(),
            event_type=EventType.HOURLY_SCAN.value,
            scan_region=ScanRegion.STARTING_COORDS.value,
            title=f"Hourly scan {scan.scan_id}",
            coordinates_lat=scan.observer_lat,
            coordinates_lon=scan.observer_lon,
            details={
                "fireballs_found": scan.fireballs_found,
                "neo_approaches_found": scan.neo_approaches_found,
                "active_showers": scan.active_showers,
                "api_errors": scan.api_errors,
                "total_events": scan.total_events,
            },
            prayer_fragment=f"scan-{scan.scan_id}-complete",
            source="nightwatch-scanner",
        )
        entries.append(scan_entry.to_dict())

        # Add individual event entries
        for event_entry in scan.entries:
            entries.append(event_entry.to_dict())

        self._save_day(today, entries)

        # Also save as latest scan
        latest_path = self.journal_dir / "latest_scan.json"
        try:
            with open(latest_path, "w") as f:
                json.dump(
                    {
                        "scan_id": scan.scan_id,
                        "scan_time": scan.scan_time.isoformat(),
                        "location": scan.location_name,
                        "total_events": scan.total_events,
                        "lexicon_report": scan.to_lexicon(),
                        "entries": [e.to_dict() for e in scan.entries],
                    },
                    f,
                    indent=2,
                    default=str,
                )
        except IOError as e:
            logger.error(f"Could not save latest scan: {e}")

        logger.info(
            f"Hourly scan recorded: {scan.scan_id} — "
            f"{scan.total_events} events, "
            f"{len(scan.api_errors)} API errors"
        )

    def get_today_entries(self) -> List[JournalEntry]:
        """Get all entries for today."""
        raw = self._load_day(date.today())
        return [JournalEntry.from_dict(e) for e in raw]

    def get_entries_for_day(self, day: date) -> List[JournalEntry]:
        """Get all entries for a specific day."""
        raw = self._load_day(day)
        return [JournalEntry.from_dict(e) for e in raw]

    def get_latest_scan(self) -> Optional[dict]:
        """Load the most recent scan result."""
        latest_path = self.journal_dir / "latest_scan.json"
        if not latest_path.exists():
            return None
        try:
            with open(latest_path, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return None

    def get_event_count(self, days: int = 7) -> Dict[str, int]:
        """Get event counts over the last N days."""
        counts: Dict[str, int] = {}
        today = date.today()
        for i in range(days):
            day = date.fromordinal(today.toordinal() - i)
            entries = self._load_day(day)
            for entry in entries:
                event_type = entry.get("event_type", "unknown")
                counts[event_type] = counts.get(event_type, 0) + 1
        return counts

    def search_entries(
        self,
        event_type: Optional[str] = None,
        days: int = 7,
        min_lat: Optional[float] = None,
        max_lat: Optional[float] = None,
        min_lon: Optional[float] = None,
        max_lon: Optional[float] = None,
    ) -> List[JournalEntry]:
        """Search journal entries with filters."""
        results = []
        today = date.today()

        for i in range(days):
            day = date.fromordinal(today.toordinal() - i)
            entries = self._load_day(day)

            for raw in entries:
                if event_type and raw.get("event_type") != event_type:
                    continue

                lat = raw.get("coordinates_lat")
                lon = raw.get("coordinates_lon")

                if min_lat is not None and lat is not None and lat < min_lat:
                    continue
                if max_lat is not None and lat is not None and lat > max_lat:
                    continue
                if min_lon is not None and lon is not None and lon < min_lon:
                    continue
                if max_lon is not None and lon is not None and lon > max_lon:
                    continue

                results.append(JournalEntry.from_dict(raw))

        return results
