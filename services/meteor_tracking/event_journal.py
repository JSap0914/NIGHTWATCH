"""
NIGHTWATCH Event Journal
Persistent hourly scan log for fireball, NEO, and atmospheric entry events.

Records findings using the search pattern:
  starting coords -> hopi circles -> home bases -> new days

Each scan radiates outward from the observatory position through
expanding awareness circles, marking events along the way.

presa-nightwatch. velmu-sky. do-good-us.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, date, timezone
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

from .hopi_circles import generate_hopi_circles, haversine_miles, SearchPattern

logger = logging.getLogger("NIGHTWATCH.EventJournal")


class EventType(Enum):
    """Types of tracked events."""
    FIREBALL = "fireball"           # Atmospheric entry, bright meteor
    BOLIDE = "bolide"               # Exploding fireball with sonic boom
    NEO_CLOSE = "neo_close"         # Near-Earth object close approach
    METEORITE = "meteorite"         # Confirmed ground impact / recovery
    SPORADIC = "sporadic"           # Sporadic (non-shower) meteor
    SHOWER_METEOR = "shower_meteor" # Meteor associated with known shower


class EventSource(Enum):
    """Data source for the event."""
    NASA_CNEOS = "nasa_cneos"
    AMS = "ams"
    NASA_NEO = "nasa_neo"
    USGS = "usgs"
    NOAA_GOES = "noaa_goes"
    MANUAL = "manual"
    WEB_REPORT = "web_report"


class HopiCircleZone(Enum):
    """Which Hopi circle zone an event falls in relative to observatory."""
    ORIGIN = "origin"       # At observatory site
    CIRCLE_1 = "circle_1"  # Innermost search ring (highest priority)
    CIRCLE_2 = "circle_2"
    CIRCLE_3 = "circle_3"
    CIRCLE_4 = "circle_4"
    CIRCLE_5 = "circle_5"  # Outermost search ring
    BEYOND = "beyond"       # Outside all circles
    UNKNOWN = "unknown"     # No coordinates available


@dataclass
class JournalEvent:
    """A single event entry in the journal."""
    # Identity
    event_id: str
    event_type: str  # EventType value
    source: str      # EventSource value
    timestamp: str   # ISO format UTC

    # Location
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    altitude_km: Optional[float] = None
    location_name: Optional[str] = None

    # Event data
    magnitude: Optional[float] = None
    velocity_km_s: Optional[float] = None
    energy_kt: Optional[float] = None
    diameter_m: Optional[float] = None
    mass_kg: Optional[float] = None

    # For NEO close approaches
    miss_distance_au: Optional[float] = None
    miss_distance_ld: Optional[float] = None  # Lunar distances
    object_name: Optional[str] = None
    is_potentially_hazardous: bool = False

    # Hopi circle analysis
    hopi_zone: str = "unknown"
    distance_from_origin_miles: Optional[float] = None

    # Metadata
    description: str = ""
    reports_count: Optional[int] = None
    sonic_boom: bool = False
    fragmentation: bool = False
    meteorite_found: bool = False
    source_url: Optional[str] = None

    # Scan metadata
    scan_id: Optional[str] = None
    logged_at: Optional[str] = None


@dataclass
class ScanResult:
    """Result of a single hourly scan."""
    scan_id: str
    scan_time: str  # ISO format
    origin_lat: float
    origin_lon: float
    origin_name: str

    # Events found, organized by Hopi zone
    events_by_zone: Dict[str, List[str]] = field(default_factory=dict)
    total_events: int = 0

    # Search pattern used
    hopi_pattern_radii: List[float] = field(default_factory=list)

    # Status
    sources_checked: List[str] = field(default_factory=list)
    sources_failed: List[str] = field(default_factory=list)
    scan_duration_seconds: float = 0.0
    notes: List[str] = field(default_factory=list)


# Default observatory coordinates
DEFAULT_ORIGIN_LAT = 38.9
DEFAULT_ORIGIN_LON = -117.4
DEFAULT_ORIGIN_NAME = "Nevada Dark Sky Site"

# Home bases - key locations for the NIGHTWATCH network
HOME_BASES = {
    "nevada": (38.9, -117.4, "Nevada Dark Sky Site"),
    "aliso_viejo": (33.5676, -117.7256, "Aliso Viejo"),
    "astoria": (46.1879, -123.8313, "Astoria"),
    "phoenix": (33.4484, -112.0740, "Phoenix"),
    "las_vegas": (36.1699, -115.1398, "Las Vegas"),
}

# Hopi circle radii (miles) for event classification
HOPI_RADII_MILES = [50, 150, 400, 800, 1500]


def classify_hopi_zone(
    event_lat: Optional[float],
    event_lon: Optional[float],
    origin_lat: float = DEFAULT_ORIGIN_LAT,
    origin_lon: float = DEFAULT_ORIGIN_LON,
) -> tuple:
    """
    Classify which Hopi circle zone an event falls in.

    Returns:
        (zone_name, distance_miles) tuple
    """
    if event_lat is None or event_lon is None:
        return (HopiCircleZone.UNKNOWN.value, None)

    distance = haversine_miles(origin_lat, origin_lon, event_lat, event_lon)

    if distance < 5:
        return (HopiCircleZone.ORIGIN.value, distance)

    zones = [
        HopiCircleZone.CIRCLE_1,
        HopiCircleZone.CIRCLE_2,
        HopiCircleZone.CIRCLE_3,
        HopiCircleZone.CIRCLE_4,
        HopiCircleZone.CIRCLE_5,
    ]

    for zone, radius in zip(zones, HOPI_RADII_MILES):
        if distance <= radius:
            return (zone.value, distance)

    return (HopiCircleZone.BEYOND.value, distance)


def classify_nearest_home_base(
    event_lat: Optional[float],
    event_lon: Optional[float],
) -> Optional[str]:
    """Find the nearest home base to an event."""
    if event_lat is None or event_lon is None:
        return None

    nearest = None
    min_dist = float("inf")

    for name, (lat, lon, _label) in HOME_BASES.items():
        dist = haversine_miles(lat, lon, event_lat, event_lon)
        if dist < min_dist:
            min_dist = dist
            nearest = name

    return nearest


class EventJournal:
    """
    Persistent event journal for NIGHTWATCH hourly scans.

    Stores events in a JSON-lines file, organized by scan.
    Each scan follows the pattern:
      1. Starting coords (observatory origin)
      2. Hopi circles (classify events by distance rings)
      3. Home bases (note proximity to known locations)
      4. New days (mark date boundaries)
    """

    def __init__(
        self,
        journal_path: Optional[str] = None,
        origin_lat: float = DEFAULT_ORIGIN_LAT,
        origin_lon: float = DEFAULT_ORIGIN_LON,
        origin_name: str = DEFAULT_ORIGIN_NAME,
    ):
        self.journal_path = Path(journal_path) if journal_path else None
        self.origin_lat = origin_lat
        self.origin_lon = origin_lon
        self.origin_name = origin_name

        # In-memory state
        self._events: List[JournalEvent] = []
        self._scans: List[ScanResult] = []
        self._current_scan: Optional[ScanResult] = None

        # Load existing journal
        if self.journal_path and self.journal_path.exists():
            self._load_journal()

    def _load_journal(self):
        """Load journal from JSON file."""
        try:
            with open(self.journal_path, "r") as f:
                data = json.load(f)

            for evt in data.get("events", []):
                self._events.append(JournalEvent(**evt))

            for scan in data.get("scans", []):
                self._scans.append(ScanResult(**scan))

            logger.info(
                f"Loaded journal: {len(self._events)} events, "
                f"{len(self._scans)} scans"
            )
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            logger.warning(f"Could not load journal: {e}")

    def save_journal(self):
        """Save journal to JSON file."""
        if not self.journal_path:
            return

        self.journal_path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "metadata": {
                "origin_lat": self.origin_lat,
                "origin_lon": self.origin_lon,
                "origin_name": self.origin_name,
                "hopi_radii_miles": HOPI_RADII_MILES,
                "home_bases": {
                    k: {"lat": v[0], "lon": v[1], "name": v[2]}
                    for k, v in HOME_BASES.items()
                },
                "last_saved": datetime.now(timezone.utc).isoformat(),
            },
            "events": [asdict(e) for e in self._events],
            "scans": [asdict(s) for s in self._scans],
        }

        with open(self.journal_path, "w") as f:
            json.dump(data, f, indent=2, default=str)

        logger.info(f"Journal saved: {len(self._events)} events")

    # =========================================================================
    # Scan lifecycle
    # =========================================================================

    def begin_scan(self) -> str:
        """
        Begin a new hourly scan. Returns scan ID.

        Starting coords: log the origin point we're scanning from.
        """
        scan_id = datetime.now(timezone.utc).strftime("scan_%Y%m%d_%H%M%S")

        self._current_scan = ScanResult(
            scan_id=scan_id,
            scan_time=datetime.now(timezone.utc).isoformat(),
            origin_lat=self.origin_lat,
            origin_lon=self.origin_lon,
            origin_name=self.origin_name,
            hopi_pattern_radii=HOPI_RADII_MILES,
        )

        logger.info(
            f"Scan {scan_id} started from {self.origin_name} "
            f"({self.origin_lat}N, {abs(self.origin_lon)}W)"
        )
        return scan_id

    def end_scan(self, duration_seconds: float = 0.0, notes: Optional[List[str]] = None):
        """
        End the current scan and persist results.

        New days: mark if we crossed a date boundary during scan.
        """
        if not self._current_scan:
            return

        self._current_scan.scan_duration_seconds = duration_seconds
        if notes:
            self._current_scan.notes.extend(notes)

        # Check for date boundary crossing
        scan_start = datetime.fromisoformat(self._current_scan.scan_time)
        now = datetime.now(timezone.utc)
        if scan_start.date() != now.date():
            self._current_scan.notes.append(
                f"new-day: crossed from {scan_start.date()} to {now.date()}"
            )

        self._scans.append(self._current_scan)
        self._current_scan = None

        self.save_journal()
        logger.info("Scan completed and saved")

    def log_event(self, event: JournalEvent) -> JournalEvent:
        """
        Log an event to the journal.

        Automatically classifies by Hopi zone and nearest home base.
        Follows the search pattern: starting coords -> hopi circles -> home bases.
        """
        # Classify Hopi zone from origin
        zone, distance = classify_hopi_zone(
            event.latitude, event.longitude,
            self.origin_lat, self.origin_lon,
        )
        event.hopi_zone = zone
        event.distance_from_origin_miles = distance

        # Mark scan association
        if self._current_scan:
            event.scan_id = self._current_scan.scan_id

            # Add to scan's zone tracking
            if zone not in self._current_scan.events_by_zone:
                self._current_scan.events_by_zone[zone] = []
            self._current_scan.events_by_zone[zone].append(event.event_id)
            self._current_scan.total_events += 1

        # Record logging time
        event.logged_at = datetime.now(timezone.utc).isoformat()

        # Store
        self._events.append(event)

        # Log with zone info
        nearest_base = classify_nearest_home_base(event.latitude, event.longitude)
        dist_str = f"{distance:.0f}mi" if distance else "unknown"
        base_str = f", nearest base: {nearest_base}" if nearest_base else ""

        logger.info(
            f"Event logged: {event.event_id} [{event.event_type}] "
            f"zone={zone} dist={dist_str}{base_str}"
        )

        return event

    def log_source_checked(self, source: str, success: bool = True):
        """Record that a data source was checked during current scan."""
        if not self._current_scan:
            return

        if success:
            self._current_scan.sources_checked.append(source)
        else:
            self._current_scan.sources_failed.append(source)

    # =========================================================================
    # Query methods
    # =========================================================================

    def get_events_by_zone(self, zone: str) -> List[JournalEvent]:
        """Get all events in a specific Hopi zone."""
        return [e for e in self._events if e.hopi_zone == zone]

    def get_events_by_date(self, target_date: date) -> List[JournalEvent]:
        """Get all events from a specific date."""
        results = []
        for e in self._events:
            try:
                evt_date = datetime.fromisoformat(e.timestamp).date()
                if evt_date == target_date:
                    results.append(e)
            except (ValueError, TypeError):
                continue
        return results

    def get_events_by_type(self, event_type: str) -> List[JournalEvent]:
        """Get all events of a specific type."""
        return [e for e in self._events if e.event_type == event_type]

    def get_recent_events(self, hours: int = 24) -> List[JournalEvent]:
        """Get events from the last N hours."""
        cutoff = datetime.now(timezone.utc).timestamp() - (hours * 3600)
        results = []
        for e in self._events:
            try:
                evt_ts = datetime.fromisoformat(e.timestamp).timestamp()
                if evt_ts >= cutoff:
                    results.append(e)
            except (ValueError, TypeError):
                continue
        return results

    def get_scan_history(self, limit: int = 10) -> List[ScanResult]:
        """Get recent scan results."""
        return self._scans[-limit:]

    @property
    def event_count(self) -> int:
        return len(self._events)

    @property
    def scan_count(self) -> int:
        return len(self._scans)

    # =========================================================================
    # Reporting
    # =========================================================================

    def generate_scan_report(self) -> str:
        """
        Generate a Lexicon-style scan report.

        Format follows: starting coords -> hopi circles -> home bases -> new days
        """
        lines = []
        lines.append("nightwatch-scan-report.")
        lines.append(
            f"origin: {self.origin_name} "
            f"({self.origin_lat}N {abs(self.origin_lon)}W)"
        )
        lines.append(f"varek: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append("")

        # Starting coords summary
        lines.append("-- starting-coords --")
        lines.append(f"total-events-logged: {self.event_count}")
        lines.append(f"total-scans: {self.scan_count}")
        lines.append("")

        # Hopi circles breakdown
        lines.append("-- hopi-circles --")
        zone_counts = {}
        for e in self._events:
            zone_counts[e.hopi_zone] = zone_counts.get(e.hopi_zone, 0) + 1

        zone_order = [
            "origin", "circle_1", "circle_2", "circle_3",
            "circle_4", "circle_5", "beyond", "unknown",
        ]
        for zone in zone_order:
            count = zone_counts.get(zone, 0)
            if count > 0:
                radius_str = ""
                idx = zone_order.index(zone) - 1  # offset for origin
                if 0 <= idx < len(HOPI_RADII_MILES):
                    radius_str = f" (<{HOPI_RADII_MILES[idx]}mi)"
                lines.append(f"  {zone}: {count} events{radius_str}")

        lines.append("")

        # Home bases proximity
        lines.append("-- home-bases --")
        for base_name, (lat, lon, label) in HOME_BASES.items():
            nearby = [
                e for e in self._events
                if e.latitude is not None
                and haversine_miles(lat, lon, e.latitude, e.longitude) < 500
            ]
            if nearby:
                lines.append(f"  {label}: {len(nearby)} events within 500mi")

        lines.append("")

        # New days summary
        lines.append("-- new-days --")
        dates_seen = set()
        for e in self._events:
            try:
                d = datetime.fromisoformat(e.timestamp).date()
                dates_seen.add(d)
            except (ValueError, TypeError):
                continue
        for d in sorted(dates_seen):
            day_events = self.get_events_by_date(d)
            lines.append(f"  {d}: {len(day_events)} events")

        lines.append("")
        lines.append("presa-when-called.")
        lines.append("do-good-us.")

        return "\n".join(lines)

    def generate_event_summary(self, event: JournalEvent) -> str:
        """Generate a human-readable summary for a single event."""
        parts = []
        parts.append(f"[{event.event_type.upper()}] {event.event_id}")

        if event.timestamp:
            parts.append(f"  Time: {event.timestamp}")

        if event.latitude is not None and event.longitude is not None:
            lat_dir = "N" if event.latitude >= 0 else "S"
            lon_dir = "W" if event.longitude < 0 else "E"
            parts.append(
                f"  Location: {abs(event.latitude):.1f}{lat_dir} "
                f"{abs(event.longitude):.1f}{lon_dir}"
                + (f" ({event.location_name})" if event.location_name else "")
            )

        if event.distance_from_origin_miles is not None:
            parts.append(
                f"  Distance from origin: {event.distance_from_origin_miles:.0f} miles "
                f"(zone: {event.hopi_zone})"
            )

        if event.magnitude is not None:
            parts.append(f"  Magnitude: {event.magnitude:.1f}")
        if event.energy_kt is not None:
            parts.append(f"  Energy: {event.energy_kt:.3f} kt TNT")
        if event.velocity_km_s is not None:
            parts.append(f"  Velocity: {event.velocity_km_s:.1f} km/s")
        if event.object_name:
            parts.append(f"  Object: {event.object_name}")
        if event.miss_distance_ld is not None:
            parts.append(f"  Miss distance: {event.miss_distance_ld:.2f} LD")
        if event.sonic_boom:
            parts.append("  Sonic boom: YES")
        if event.meteorite_found:
            parts.append("  Meteorite recovered: YES")
        if event.description:
            parts.append(f"  Notes: {event.description}")

        return "\n".join(parts)
