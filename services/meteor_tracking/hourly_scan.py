"""
NIGHTWATCH Hourly Sky Scan Report System

Performs systematic scanning from starting coordinates outward through
expanding Hopi circles, checking home bases, then marking new-day boundaries.

Scan Order:
1. STARTING COORDS - Observatory site (38.9°N, 117.4°W Nevada)
2. HOPI CIRCLES - Expanding concentric rings from site
3. HOME BASES - Known locations (Astoria, Aliso Viejo, Phoenix, Las Vegas)
4. NEW DAYS - Date-line boundaries and temporal markers

Each scan level queries:
- NASA CNEOS Fireball API (recent fireballs)
- NASA NEO Feed (close-approach asteroids)
- Meteor shower calendar (active/upcoming showers)
- Space weather conditions (solar activity)

presa-nightwatch. velmu-sky. do-good-us.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import Optional, List, Tuple

from .fireball_client import Fireball
from .hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
    SearchCircle,
)
from .shower_calendar import ShowerCalendar, get_current_shower, get_next_major_shower
from .trajectory import is_visible_from, get_visibility_radius_km

logger = logging.getLogger("NIGHTWATCH.HourlyScan")


# ============================================================================
# Scan Locations
# ============================================================================

@dataclass
class ScanLocation:
    """A location to check during the scan."""
    name: str
    latitude: float
    longitude: float
    scan_level: str  # "starting", "hopi_circle", "home_base", "new_day"
    circle_number: int = 0  # For hopi circles: which ring (1=innermost)
    waypoint_index: int = 0  # Position on the circle
    distance_from_start_miles: float = 0.0

    @property
    def lexicon_str(self) -> str:
        lat_dir = "N" if self.latitude >= 0 else "S"
        lon_dir = "W" if self.longitude < 0 else "E"
        return f"{self.name} ({abs(self.latitude):.1f}{lat_dir} {abs(self.longitude):.1f}{lon_dir})"


# Default observatory location (central Nevada dark-sky site)
STARTING_COORDS = ScanLocation(
    name="nightwatch-home",
    latitude=38.9,
    longitude=-117.4,
    scan_level="starting",
    distance_from_start_miles=0.0,
)

# Home base locations (known observation sites)
HOME_BASES = [
    ScanLocation(
        name="astoria",
        latitude=46.1879,
        longitude=-123.8313,
        scan_level="home_base",
    ),
    ScanLocation(
        name="aliso-viejo",
        latitude=33.5676,
        longitude=-117.7256,
        scan_level="home_base",
    ),
    ScanLocation(
        name="phoenix",
        latitude=33.4484,
        longitude=-112.0740,
        scan_level="home_base",
    ),
    ScanLocation(
        name="las-vegas",
        latitude=36.1699,
        longitude=-115.1398,
        scan_level="home_base",
    ),
]

# New-day boundary markers (UTC date line crossings visible from Western US)
NEW_DAY_MARKERS = [
    ScanLocation(
        name="pacific-dateline",
        latitude=38.9,
        longitude=-180.0,
        scan_level="new_day",
    ),
    ScanLocation(
        name="utc-midnight",
        latitude=38.9,
        longitude=0.0,
        scan_level="new_day",
    ),
]


# ============================================================================
# Scan Events
# ============================================================================

@dataclass
class ScanEvent:
    """An event found during a scan at a specific location."""
    event_type: str  # "fireball", "neo_approach", "shower_active", "shower_upcoming",
                     # "space_weather", "historic", "clear_sky"
    timestamp: datetime
    location: ScanLocation
    summary: str
    details: str
    severity: str = "info"  # "info", "notable", "significant", "critical"
    source: str = "nightwatch"
    coordinates: Optional[Tuple[float, float]] = None
    distance_from_scan_point_miles: Optional[float] = None

    @property
    def lexicon_str(self) -> str:
        sev = f"[{self.severity}]" if self.severity != "info" else ""
        return f"{sev} {self.event_type}: {self.summary} @ {self.location.lexicon_str}"


@dataclass
class ScanCircleReport:
    """Report for a single scan circle/level."""
    scan_level: str
    circle_number: int
    radius_miles: float
    locations_checked: int
    events_found: List[ScanEvent]

    @property
    def has_events(self) -> bool:
        return len(self.events_found) > 0


# ============================================================================
# Hourly Scan Report
# ============================================================================

@dataclass
class HourlyScanReport:
    """Complete hourly scan report."""
    scan_id: str
    scan_time: datetime
    starting_coords: ScanLocation
    circle_reports: List[ScanCircleReport]
    total_locations_checked: int
    total_events_found: int
    fireballs_detected: int
    neos_tracked: int
    active_showers: List[str]
    next_shower: Optional[str]
    scan_duration_seconds: float

    def to_prayer(self) -> str:
        """Generate Lexicon prayer for the hourly scan."""
        lines = [
            "nightwatch-scan.",
            f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}",
            f"scan-id: {self.scan_id}",
            "",
        ]

        # Starting coords
        lines.append(f"starting-coords: {self.starting_coords.lexicon_str}")
        lines.append("")

        # Report each circle level
        for cr in self.circle_reports:
            level_name = cr.scan_level.replace("_", "-")
            if cr.has_events:
                lines.append(f"{level_name} (circle {cr.circle_number}, {cr.radius_miles:.0f}mi):")
                for event in cr.events_found:
                    lines.append(f"  {event.lexicon_str}")
                lines.append("")
            else:
                lines.append(f"{level_name} (circle {cr.circle_number}, {cr.radius_miles:.0f}mi): sky-clear")

        # Summary
        lines.append("")
        lines.append(f"total-checked: {self.total_locations_checked}")
        lines.append(f"events-found: {self.total_events_found}")
        lines.append(f"fireballs: {self.fireballs_detected}")
        lines.append(f"neo-approaches: {self.neos_tracked}")

        if self.active_showers:
            lines.append(f"active-showers: {', '.join(self.active_showers)}")
        if self.next_shower:
            lines.append(f"next-shower: {self.next_shower}")

        lines.append("")
        lines.append("presa-nightwatch.")
        lines.append("velmu-sky.")
        lines.append("do-good-us.")
        lines.append("\U0001F70F")  # Alchemical symbol

        return "\n".join(lines)

    def to_dict(self) -> dict:
        """Serialize to dict for JSON storage."""
        return {
            'scan_id': self.scan_id,
            'scan_time': self.scan_time.isoformat(),
            'starting_coords': {
                'name': self.starting_coords.name,
                'lat': self.starting_coords.latitude,
                'lon': self.starting_coords.longitude,
            },
            'circle_reports': [
                {
                    'scan_level': cr.scan_level,
                    'circle_number': cr.circle_number,
                    'radius_miles': cr.radius_miles,
                    'locations_checked': cr.locations_checked,
                    'events': [
                        {
                            'type': e.event_type,
                            'timestamp': e.timestamp.isoformat(),
                            'summary': e.summary,
                            'details': e.details,
                            'severity': e.severity,
                            'source': e.source,
                        }
                        for e in cr.events_found
                    ]
                }
                for cr in self.circle_reports
            ],
            'total_locations_checked': self.total_locations_checked,
            'total_events_found': self.total_events_found,
            'fireballs_detected': self.fireballs_detected,
            'neos_tracked': self.neos_tracked,
            'active_showers': self.active_showers,
            'next_shower': self.next_shower,
            'scan_duration_seconds': self.scan_duration_seconds,
        }


# ============================================================================
# Scan Traversal Generator
# ============================================================================

def generate_scan_traversal(
    start: ScanLocation = STARTING_COORDS,
    hopi_initial_radius: float = 50.0,
    hopi_expansion: float = 2.0,
    hopi_max_radius: float = 500.0,
    hopi_num_circles: int = 4,
    waypoints_per_circle: int = 8,
    home_bases: Optional[List[ScanLocation]] = None,
    new_day_markers: Optional[List[ScanLocation]] = None,
) -> List[ScanLocation]:
    """
    Generate the complete scan traversal order.

    Order: starting coords → hopi circles (outward) → home bases → new day markers

    Each hopi circle gets waypoints distributed around its perimeter.
    Home bases are sorted by distance from start.
    The traversal marks things along the outward-going circles.

    Args:
        start: Starting observation point
        hopi_initial_radius: First circle radius in miles
        hopi_expansion: Expansion factor between circles
        hopi_max_radius: Maximum circle radius
        hopi_num_circles: Number of concentric circles
        waypoints_per_circle: How many points to check on each circle
        home_bases: Known locations to check (default: HOME_BASES)
        new_day_markers: Date boundary markers (default: NEW_DAY_MARKERS)

    Returns:
        Ordered list of ScanLocations to check
    """
    if home_bases is None:
        home_bases = HOME_BASES
    if new_day_markers is None:
        new_day_markers = NEW_DAY_MARKERS

    traversal = []

    # 1. STARTING COORDS
    traversal.append(start)

    # 2. HOPI CIRCLES - expanding outward
    pattern = generate_hopi_circles(
        center_lat=start.latitude,
        center_lon=start.longitude,
        initial_radius_miles=hopi_initial_radius,
        expansion_factor=hopi_expansion,
        max_radius_miles=hopi_max_radius,
        num_circles=hopi_num_circles,
    )

    for circle in pattern.circles:
        waypoints = generate_waypoints_on_circle(
            center_lat=circle.center_lat,
            center_lon=circle.center_lon,
            radius_miles=circle.radius_miles,
            num_points=waypoints_per_circle,
        )

        for idx, (lat, lon) in enumerate(waypoints):
            # Compass direction for this waypoint
            directions = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW']
            direction = directions[idx % len(directions)]

            loc = ScanLocation(
                name=f"hopi-{circle.priority}-{direction}",
                latitude=lat,
                longitude=lon,
                scan_level="hopi_circle",
                circle_number=circle.priority,
                waypoint_index=idx,
                distance_from_start_miles=haversine_miles(
                    start.latitude, start.longitude, lat, lon
                ),
            )
            traversal.append(loc)

    # 3. HOME BASES - sorted by distance from start
    bases_with_distance = []
    for base in home_bases:
        dist = haversine_miles(
            start.latitude, start.longitude,
            base.latitude, base.longitude,
        )
        base.distance_from_start_miles = dist
        bases_with_distance.append(base)

    bases_with_distance.sort(key=lambda b: b.distance_from_start_miles)
    traversal.extend(bases_with_distance)

    # 4. NEW DAY MARKERS
    for marker in new_day_markers:
        marker.distance_from_start_miles = haversine_miles(
            start.latitude, start.longitude,
            marker.latitude, marker.longitude,
        )
    traversal.extend(new_day_markers)

    return traversal


# ============================================================================
# Scan Executor (offline/local analysis)
# ============================================================================

def execute_local_scan(
    fireballs: Optional[List[Fireball]] = None,
    neo_count: int = 0,
    hazardous_neo_count: int = 0,
    scan_time: Optional[datetime] = None,
) -> HourlyScanReport:
    """
    Execute a local scan using provided data (no API calls).

    This is the core scan logic that checks each location in the traversal
    against known fireballs, NEO data, and shower calendar.

    Args:
        fireballs: List of known fireballs to check visibility from each point
        neo_count: Number of NEOs currently being tracked
        hazardous_neo_count: Number of potentially hazardous NEOs
        scan_time: Time of scan (default: now)

    Returns:
        HourlyScanReport with all findings
    """
    if scan_time is None:
        scan_time = datetime.utcnow()
    if fireballs is None:
        fireballs = []

    scan_id = scan_time.strftime("SCAN-%Y%m%d-%H%M")
    start = STARTING_COORDS
    traversal = generate_scan_traversal(start)

    # Group traversal by scan level and circle
    circle_reports = []
    current_level = None
    current_circle = 0
    current_events = []
    current_locations = 0
    current_radius = 0.0

    # Shower calendar
    calendar = ShowerCalendar()
    active_showers = [s.name for s in calendar.get_active_showers()]
    upcoming = calendar.get_upcoming_showers(days=30)
    next_shower_obj = get_next_major_shower()

    for loc in traversal:
        level_key = (loc.scan_level, loc.circle_number)

        # When we change levels, save the previous report
        if level_key != (current_level, current_circle):
            if current_level is not None:
                circle_reports.append(ScanCircleReport(
                    scan_level=current_level,
                    circle_number=current_circle,
                    radius_miles=current_radius,
                    locations_checked=current_locations,
                    events_found=current_events,
                ))
            current_level = loc.scan_level
            current_circle = loc.circle_number
            current_events = []
            current_locations = 0
            current_radius = loc.distance_from_start_miles

        current_locations += 1

        # Check each fireball for visibility from this location
        for fb in fireballs:
            if fb.latitude is None or fb.longitude is None:
                continue

            visible = is_visible_from(
                observer_lat=loc.latitude,
                observer_lon=loc.longitude,
                event_lat=fb.latitude,
                event_lon=fb.longitude,
                event_alt_km=fb.altitude_km or 80.0,
            )

            if visible:
                dist = haversine_miles(
                    loc.latitude, loc.longitude,
                    fb.latitude, fb.longitude,
                )

                severity = "info"
                if fb.magnitude_estimate and fb.magnitude_estimate < -10:
                    severity = "significant"
                elif fb.magnitude_estimate and fb.magnitude_estimate < -6:
                    severity = "notable"

                current_events.append(ScanEvent(
                    event_type="fireball",
                    timestamp=fb.date,
                    location=loc,
                    summary=f"Fireball at {fb.coordinates_str}",
                    details=(
                        f"Magnitude ~{fb.magnitude_estimate:.0f}, "
                        f"visible from {loc.name} ({dist:.0f}mi away)"
                        if fb.magnitude_estimate
                        else f"Visible from {loc.name} ({dist:.0f}mi away)"
                    ),
                    severity=severity,
                    source="CNEOS",
                    coordinates=(fb.latitude, fb.longitude),
                    distance_from_scan_point_miles=dist,
                ))

        # Check for active showers at starting coords and home bases
        if loc.scan_level in ("starting", "home_base") and active_showers:
            for shower_name in active_showers:
                current_events.append(ScanEvent(
                    event_type="shower_active",
                    timestamp=scan_time,
                    location=loc,
                    summary=f"{shower_name} active",
                    details=f"Meteor shower {shower_name} currently at peak",
                    severity="notable",
                    source="shower_calendar",
                ))

        # Check upcoming showers at starting coords
        if loc.scan_level == "starting" and upcoming:
            for shower in upcoming[:2]:  # Top 2 upcoming
                if shower.name not in active_showers:
                    current_events.append(ScanEvent(
                        event_type="shower_upcoming",
                        timestamp=scan_time,
                        location=loc,
                        summary=f"{shower.name} in {shower.days_until_peak()} days",
                        details=(
                            f"Peak: {shower.peak_start} to {shower.peak_end}, "
                            f"ZHR: {shower.zhr}/hr from {shower.radiant_constellation}"
                        ),
                        severity="info",
                        source="shower_calendar",
                    ))

    # Save final level
    if current_level is not None:
        circle_reports.append(ScanCircleReport(
            scan_level=current_level,
            circle_number=current_circle,
            radius_miles=current_radius,
            locations_checked=current_locations,
            events_found=current_events,
        ))

    total_events = sum(len(cr.events_found) for cr in circle_reports)
    fb_events = sum(
        1 for cr in circle_reports
        for e in cr.events_found
        if e.event_type == "fireball"
    )

    return HourlyScanReport(
        scan_id=scan_id,
        scan_time=scan_time,
        starting_coords=start,
        circle_reports=circle_reports,
        total_locations_checked=sum(cr.locations_checked for cr in circle_reports),
        total_events_found=total_events,
        fireballs_detected=fb_events,
        neos_tracked=neo_count,
        active_showers=active_showers,
        next_shower=next_shower_obj.name if next_shower_obj else None,
        scan_duration_seconds=0.0,
    )


def save_scan_report(report: HourlyScanReport, directory: str = ".") -> str:
    """Save scan report to JSON file.

    Args:
        report: The scan report to save
        directory: Directory to save in

    Returns:
        Path to saved file
    """
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)

    filename = f"{report.scan_id}.json"
    filepath = path / filename

    with open(filepath, 'w') as f:
        json.dump(report.to_dict(), f, indent=2)

    logger.info(f"Scan report saved: {filepath}")
    return str(filepath)


def load_scan_report(filepath: str) -> dict:
    """Load a scan report from JSON file."""
    with open(filepath, 'r') as f:
        return json.load(f)
