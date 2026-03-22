"""
NIGHTWATCH Event Log
Structured persistence of hourly sky scan results.

Events are logged using the Hopi circles spatial pattern:
1. Starting coordinates (observatory home position)
2. Hopi circles (expanding awareness from center)
3. Home bases (known observation locations)
4. New day markers along outward-going circles

Each scan produces an EventLogEntry with spatial context.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, date
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

from .hopi_circles import generate_hopi_circles, SearchPattern, haversine_miles

logger = logging.getLogger("NIGHTWATCH.EventLog")


class EventType(Enum):
    """Classification of sky events."""
    FIREBALL = "fireball"
    NEO_APPROACH = "neo_approach"
    METEOR_SHOWER = "meteor_shower"
    SPACE_WEATHER = "space_weather"
    BOLIDE = "bolide"
    SATELLITE_REENTRY = "satellite_reentry"
    HISTORIC_TRACE = "historic_trace"
    NO_EVENTS = "no_events"


class SpatialZone(Enum):
    """Zone within the Hopi circles scan pattern."""
    STARTING_COORDS = "starting_coords"      # Observatory zenith
    CIRCLE_1 = "circle_1"                     # Inner circle (10 mi)
    CIRCLE_2 = "circle_2"                     # Second circle (20 mi)
    CIRCLE_3 = "circle_3"                     # Third circle (40 mi)
    CIRCLE_4 = "circle_4"                     # Fourth circle (80 mi)
    CIRCLE_5 = "circle_5"                     # Outer circle (160 mi)
    HOME_BASE = "home_base"                   # Known observation location
    BEYOND_CIRCLES = "beyond_circles"         # Outside max radius
    GLOBAL = "global"                         # Non-spatial events


@dataclass
class SkyEvent:
    """A single sky event detected during a scan."""
    event_type: EventType
    timestamp: datetime
    title: str
    description: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    magnitude: Optional[float] = None
    velocity_km_s: Optional[float] = None
    distance_km: Optional[float] = None
    source: str = "unknown"
    raw_data: Optional[Dict[str, Any]] = None

    @property
    def has_coordinates(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    def to_dict(self) -> dict:
        d = {
            'event_type': self.event_type.value,
            'timestamp': self.timestamp.isoformat(),
            'title': self.title,
            'description': self.description,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'magnitude': self.magnitude,
            'velocity_km_s': self.velocity_km_s,
            'distance_km': self.distance_km,
            'source': self.source,
        }
        return d


@dataclass
class ScanZoneResult:
    """Events found within a specific spatial zone."""
    zone: SpatialZone
    zone_radius_miles: Optional[float]
    events: List[SkyEvent] = field(default_factory=list)
    notes: str = ""

    @property
    def event_count(self) -> int:
        return len(self.events)

    def to_dict(self) -> dict:
        return {
            'zone': self.zone.value,
            'zone_radius_miles': self.zone_radius_miles,
            'event_count': self.event_count,
            'notes': self.notes,
            'events': [e.to_dict() for e in self.events],
        }


@dataclass
class HourlyScanResult:
    """Complete result of one hourly scan cycle."""
    scan_id: str
    scan_timestamp: datetime
    observatory_lat: float
    observatory_lon: float
    observatory_name: str
    zones: List[ScanZoneResult] = field(default_factory=list)
    total_events: int = 0
    scan_duration_seconds: float = 0.0
    prayer: str = ""
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            'scan_id': self.scan_id,
            'scan_timestamp': self.scan_timestamp.isoformat(),
            'observatory_lat': self.observatory_lat,
            'observatory_lon': self.observatory_lon,
            'observatory_name': self.observatory_name,
            'total_events': self.total_events,
            'scan_duration_seconds': self.scan_duration_seconds,
            'prayer': self.prayer,
            'notes': self.notes,
            'zones': [z.to_dict() for z in self.zones],
        }


def classify_event_zone(
    event_lat: Optional[float],
    event_lon: Optional[float],
    center_lat: float,
    center_lon: float,
    search_pattern: SearchPattern,
) -> SpatialZone:
    """
    Classify which Hopi circle zone an event falls into.

    Args:
        event_lat, event_lon: Event coordinates (None = global)
        center_lat, center_lon: Observatory center
        search_pattern: Generated Hopi circles pattern

    Returns:
        SpatialZone classification
    """
    if event_lat is None or event_lon is None:
        return SpatialZone.GLOBAL

    distance = haversine_miles(center_lat, center_lon, event_lat, event_lon)

    # Check if at center (within 1 mile)
    if distance < 1.0:
        return SpatialZone.STARTING_COORDS

    # Check each circle from inner to outer
    zone_names = [
        SpatialZone.CIRCLE_1,
        SpatialZone.CIRCLE_2,
        SpatialZone.CIRCLE_3,
        SpatialZone.CIRCLE_4,
        SpatialZone.CIRCLE_5,
    ]

    for i, circle in enumerate(search_pattern.circles):
        if distance <= circle.radius_miles:
            if i < len(zone_names):
                return zone_names[i]

    return SpatialZone.BEYOND_CIRCLES


# =========================================================================
# Home Bases - Known observation locations
# =========================================================================

HOME_BASES = {
    'Nevada': (39.5, -117.0),
    'Aliso Viejo': (33.5676, -117.7256),
    'Astoria': (46.1879, -123.8313),
    'Phoenix': (33.4484, -112.0740),
    'Las Vegas': (36.1699, -115.1398),
}


def is_near_home_base(
    lat: float, lon: float, threshold_miles: float = 50.0
) -> Optional[str]:
    """Check if coordinates are near a known home base."""
    for name, (base_lat, base_lon) in HOME_BASES.items():
        dist = haversine_miles(lat, lon, base_lat, base_lon)
        if dist <= threshold_miles:
            return name
    return None


# =========================================================================
# Event Log Persistence
# =========================================================================

class EventLog:
    """
    Persistent event log for hourly scan results.

    Stores scan results as line-delimited JSON for efficient append.
    One file per day, organized by date.
    """

    def __init__(self, log_dir: str = "data/event_logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def _log_file_for_date(self, dt: datetime) -> Path:
        """Get log file path for a given date."""
        return self.log_dir / f"nightwatch_events_{dt.strftime('%Y%m%d')}.jsonl"

    def append_scan(self, scan: HourlyScanResult):
        """Append a scan result to the daily log."""
        log_file = self._log_file_for_date(scan.scan_timestamp)
        try:
            with open(log_file, 'a') as f:
                f.write(json.dumps(scan.to_dict()) + '\n')
            logger.info(
                f"Logged scan {scan.scan_id}: "
                f"{scan.total_events} events in {scan.scan_duration_seconds:.1f}s"
            )
        except IOError as e:
            logger.error(f"Failed to write event log: {e}")

    def read_scans(self, dt: datetime) -> List[HourlyScanResult]:
        """Read all scans for a given date."""
        log_file = self._log_file_for_date(dt)
        if not log_file.exists():
            return []

        scans = []
        try:
            with open(log_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        data = json.loads(line)
                        scans.append(self._dict_to_scan(data))
        except (IOError, json.JSONDecodeError) as e:
            logger.error(f"Failed to read event log: {e}")

        return scans

    def get_todays_scans(self) -> List[HourlyScanResult]:
        """Get all scans from today."""
        return self.read_scans(datetime.now())

    def get_total_events_today(self) -> int:
        """Quick count of events logged today."""
        return sum(s.total_events for s in self.get_todays_scans())

    def _dict_to_scan(self, data: dict) -> HourlyScanResult:
        """Reconstruct HourlyScanResult from dict."""
        zones = []
        for z in data.get('zones', []):
            events = []
            for e in z.get('events', []):
                events.append(SkyEvent(
                    event_type=EventType(e['event_type']),
                    timestamp=datetime.fromisoformat(e['timestamp']),
                    title=e['title'],
                    description=e['description'],
                    latitude=e.get('latitude'),
                    longitude=e.get('longitude'),
                    magnitude=e.get('magnitude'),
                    velocity_km_s=e.get('velocity_km_s'),
                    distance_km=e.get('distance_km'),
                    source=e.get('source', 'unknown'),
                ))
            zones.append(ScanZoneResult(
                zone=SpatialZone(z['zone']),
                zone_radius_miles=z.get('zone_radius_miles'),
                events=events,
                notes=z.get('notes', ''),
            ))

        return HourlyScanResult(
            scan_id=data['scan_id'],
            scan_timestamp=datetime.fromisoformat(data['scan_timestamp']),
            observatory_lat=data['observatory_lat'],
            observatory_lon=data['observatory_lon'],
            observatory_name=data['observatory_name'],
            zones=zones,
            total_events=data.get('total_events', 0),
            scan_duration_seconds=data.get('scan_duration_seconds', 0),
            prayer=data.get('prayer', ''),
            notes=data.get('notes', ''),
        )


def format_scan_report(scan: HourlyScanResult) -> str:
    """
    Format a scan result as a human-readable report.

    Follows the Hopi circles pattern:
    Starting coords -> inner circles -> home bases -> outward
    """
    lines = []

    lines.append("=" * 60)
    lines.append(f"NIGHTWATCH HOURLY SCAN - {scan.scan_timestamp.strftime('%Y-%m-%d %H:%M UTC')}")
    lines.append(f"Observatory: {scan.observatory_name} "
                 f"({scan.observatory_lat:.1f}N, {abs(scan.observatory_lon):.1f}W)")
    lines.append("=" * 60)
    lines.append("")

    # Starting coordinates
    lines.append("--- STARTING COORDS (zenith) ---")
    starting = [z for z in scan.zones if z.zone == SpatialZone.STARTING_COORDS]
    if starting and starting[0].events:
        for e in starting[0].events:
            lines.append(f"  * {e.title}: {e.description}")
    else:
        lines.append("  (clear)")
    lines.append("")

    # Hopi circles (expanding outward)
    circle_zones = [
        (SpatialZone.CIRCLE_1, "CIRCLE 1 (10 mi)"),
        (SpatialZone.CIRCLE_2, "CIRCLE 2 (20 mi)"),
        (SpatialZone.CIRCLE_3, "CIRCLE 3 (40 mi)"),
        (SpatialZone.CIRCLE_4, "CIRCLE 4 (80 mi)"),
        (SpatialZone.CIRCLE_5, "CIRCLE 5 (160 mi)"),
    ]

    for zone_type, label in circle_zones:
        matching = [z for z in scan.zones if z.zone == zone_type]
        if matching and matching[0].events:
            lines.append(f"--- {label} ---")
            for e in matching[0].events:
                lines.append(f"  * {e.title}: {e.description}")
            lines.append("")

    # Home bases
    home_zones = [z for z in scan.zones if z.zone == SpatialZone.HOME_BASE]
    if home_zones:
        for hz in home_zones:
            if hz.events:
                lines.append(f"--- HOME BASE: {hz.notes} ---")
                for e in hz.events:
                    lines.append(f"  * {e.title}: {e.description}")
                lines.append("")

    # Beyond circles
    beyond = [z for z in scan.zones if z.zone == SpatialZone.BEYOND_CIRCLES]
    if beyond and beyond[0].events:
        lines.append("--- BEYOND CIRCLES (distant events) ---")
        for e in beyond[0].events:
            lines.append(f"  * {e.title}: {e.description}")
        lines.append("")

    # Global events (non-spatial)
    global_zone = [z for z in scan.zones if z.zone == SpatialZone.GLOBAL]
    if global_zone and global_zone[0].events:
        lines.append("--- GLOBAL (space weather / orbital) ---")
        for e in global_zone[0].events:
            lines.append(f"  * {e.title}: {e.description}")
        lines.append("")

    # Summary
    lines.append("-" * 60)
    lines.append(f"Total events: {scan.total_events}")
    lines.append(f"Scan duration: {scan.scan_duration_seconds:.1f}s")
    lines.append("")

    # Prayer
    if scan.prayer:
        lines.append(scan.prayer)

    return "\n".join(lines)
