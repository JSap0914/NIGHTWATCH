"""
NIGHTWATCH Hourly Scan Report Generator
Systematic sky sweep: starting coords → hopi circles → home bases → outward.

Generates periodic scan reports documenting events detected across
expanding search circles, following the sacred geometry pattern.
"""

import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, List, Tuple

from .hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
    SearchCircle,
)
from .fireball_client import Fireball, AMSFireball
from .trajectory import TrajectoryResult, calculate_trajectory, is_visible_from

logger = logging.getLogger("NIGHTWATCH.HourlyScan")


class EventType(Enum):
    """Types of trackable events."""
    FIREBALL = "fireball"
    BOLIDE = "bolide"
    NEO_APPROACH = "neo-approach"
    METEOR_SHOWER = "meteor-shower"
    ATMOSPHERIC_ENTRY = "atmospheric-entry"
    DEBRIS_IMPACT = "debris-impact"


class ScanZone(Enum):
    """Search zones in the outward scan pattern."""
    STARTING_COORDS = "starting-coords"
    INNER_CIRCLE = "inner-circle"
    HOME_BASES = "home-bases"
    OUTER_CIRCLE = "outer-circle"
    NEW_DAYS = "new-days"


@dataclass
class ScanEvent:
    """A single event detected during an hourly scan."""
    event_id: str
    event_type: EventType
    timestamp: datetime
    latitude: Optional[float]
    longitude: Optional[float]
    zone: ScanZone
    circle_number: int  # Which hopi circle (0 = center, 1 = first ring, etc.)
    distance_from_center_miles: float
    magnitude: Optional[float] = None
    energy_kt: Optional[float] = None
    velocity_km_s: Optional[float] = None
    altitude_km: Optional[float] = None
    description: str = ""
    source: str = ""
    trajectory: Optional[TrajectoryResult] = None
    debris_likely: bool = False
    observer_reports: int = 0

    @property
    def priority(self) -> int:
        """Calculate priority (lower = higher priority)."""
        # Closer events are higher priority
        distance_factor = min(self.distance_from_center_miles / 100, 10)

        # Brighter events are higher priority
        mag_factor = 0
        if self.magnitude is not None:
            mag_factor = max(0, (self.magnitude + 20) / 5)  # -20 mag = 0, -5 mag = 3

        # Debris impacts are highest priority
        type_factor = {
            EventType.DEBRIS_IMPACT: 0,
            EventType.BOLIDE: 1,
            EventType.FIREBALL: 2,
            EventType.ATMOSPHERIC_ENTRY: 2,
            EventType.NEO_APPROACH: 3,
            EventType.METEOR_SHOWER: 4,
        }.get(self.event_type, 5)

        return int(distance_factor + mag_factor + type_factor)

    @property
    def coordinates_str(self) -> str:
        """Format coordinates."""
        if self.latitude is not None and self.longitude is not None:
            lat_dir = "N" if self.latitude >= 0 else "S"
            lon_dir = "W" if self.longitude < 0 else "E"
            return f"{abs(self.latitude):.1f}{lat_dir} {abs(self.longitude):.1f}{lon_dir}"
        return "coordinates-unknown"


@dataclass
class ScanReport:
    """A complete hourly scan report."""
    scan_id: str
    scan_time: datetime
    center_lat: float
    center_lon: float
    center_name: str
    events: List[ScanEvent] = field(default_factory=list)
    search_pattern: Optional[SearchPattern] = None
    total_area_scanned_sq_miles: float = 0.0
    scan_duration_seconds: float = 0.0

    @property
    def event_count(self) -> int:
        return len(self.events)

    @property
    def events_by_zone(self) -> dict:
        """Group events by scan zone."""
        zones = {}
        for event in self.events:
            zone_name = event.zone.value
            if zone_name not in zones:
                zones[zone_name] = []
            zones[zone_name].append(event)
        return zones

    @property
    def events_sorted_by_priority(self) -> List[ScanEvent]:
        """Events sorted by priority (highest first)."""
        return sorted(self.events, key=lambda e: e.priority)

    @property
    def highest_priority_event(self) -> Optional[ScanEvent]:
        """Get the highest priority event."""
        sorted_events = self.events_sorted_by_priority
        return sorted_events[0] if sorted_events else None


# =========================================================================
# Home base locations for the scan pattern
# =========================================================================

HOME_BASES = {
    "nevada": (38.9, -117.4, "NIGHTWATCH Observatory"),
    "aliso_viejo": (33.5676, -117.7256, "Aliso Viejo"),
    "astoria": (46.1879, -123.8313, "Astoria"),
    "phoenix": (33.4484, -112.0740, "Phoenix"),
    "las_vegas": (36.1699, -115.1398, "Las Vegas"),
}

# Default starting coordinates (NIGHTWATCH Observatory, Nevada)
DEFAULT_CENTER = (38.9, -117.4)


def classify_zone(
    event_lat: float,
    event_lon: float,
    center_lat: float,
    center_lon: float,
    pattern: SearchPattern,
) -> Tuple[ScanZone, int]:
    """
    Classify which scan zone an event falls in.

    Pattern: starting coords (center) → inner circles → home bases → outer circles → new days

    Args:
        event_lat, event_lon: Event coordinates
        center_lat, center_lon: Scan center
        pattern: Hopi circles search pattern

    Returns:
        (zone, circle_number) tuple
    """
    distance = haversine_miles(center_lat, center_lon, event_lat, event_lon)

    # Check if at starting coordinates (within 1 mile)
    if distance < 1.0:
        return ScanZone.STARTING_COORDS, 0

    # Check home bases (within 5 miles of any home base)
    for _name, (base_lat, base_lon, _label) in HOME_BASES.items():
        base_dist = haversine_miles(base_lat, base_lon, event_lat, event_lon)
        if base_dist < 5.0:
            return ScanZone.HOME_BASES, 0

    # Check which hopi circle the event falls in
    for i, circle in enumerate(pattern.circles):
        if distance <= circle.radius_miles:
            if i == 0:
                return ScanZone.INNER_CIRCLE, 1
            return ScanZone.OUTER_CIRCLE, i + 1

    # Beyond all circles = new days (furthest reach)
    circle_num = len(pattern.circles) + 1
    return ScanZone.NEW_DAYS, circle_num


def generate_scan_report(
    fireballs: Optional[List[Fireball]] = None,
    ams_fireballs: Optional[List[AMSFireball]] = None,
    neo_approaches: Optional[list] = None,
    center_lat: float = DEFAULT_CENTER[0],
    center_lon: float = DEFAULT_CENTER[1],
    center_name: str = "NIGHTWATCH Observatory",
    scan_radius_miles: float = 5000.0,
) -> ScanReport:
    """
    Generate a complete hourly scan report.

    Scans outward from starting coordinates through hopi circles,
    checking home bases, and marking events along the expanding pattern.

    Args:
        fireballs: CNEOS fireball data
        ams_fireballs: AMS fireball reports
        neo_approaches: NEO close approach data
        center_lat, center_lon: Scan center coordinates
        center_name: Name of center location
        scan_radius_miles: Maximum scan radius

    Returns:
        Complete ScanReport with events classified by zone
    """
    scan_start = datetime.utcnow()

    # Generate the hopi circles search pattern
    pattern = generate_hopi_circles(
        center_lat=center_lat,
        center_lon=center_lon,
        initial_radius_miles=50.0,
        expansion_factor=3.0,
        max_radius_miles=scan_radius_miles,
        num_circles=6,
    )

    report = ScanReport(
        scan_id=scan_start.strftime("SCAN-%Y%m%d-%H%M%S"),
        scan_time=scan_start,
        center_lat=center_lat,
        center_lon=center_lon,
        center_name=center_name,
        search_pattern=pattern,
        total_area_scanned_sq_miles=pattern.total_area_sq_miles,
    )

    # Process CNEOS fireballs
    if fireballs:
        for fb in fireballs:
            event = _fireball_to_scan_event(fb, center_lat, center_lon, pattern)
            if event:
                report.events.append(event)

    # Process AMS fireballs
    if ams_fireballs:
        for ams_fb in ams_fireballs:
            event = _ams_fireball_to_scan_event(ams_fb, center_lat, center_lon, pattern)
            if event:
                report.events.append(event)

    # Process NEO approaches
    if neo_approaches:
        for neo in neo_approaches:
            event = _neo_to_scan_event(neo, center_lat, center_lon, pattern)
            if event:
                report.events.append(event)

    report.scan_duration_seconds = (datetime.utcnow() - scan_start).total_seconds()

    logger.info(
        f"Scan {report.scan_id}: {report.event_count} events found "
        f"across {report.total_area_scanned_sq_miles:.0f} sq miles"
    )

    return report


def _fireball_to_scan_event(
    fb: Fireball,
    center_lat: float,
    center_lon: float,
    pattern: SearchPattern,
) -> Optional[ScanEvent]:
    """Convert a CNEOS Fireball to a ScanEvent."""
    if fb.latitude is None or fb.longitude is None:
        return None

    distance = haversine_miles(center_lat, center_lon, fb.latitude, fb.longitude)
    zone, circle_num = classify_zone(
        fb.latitude, fb.longitude, center_lat, center_lon, pattern
    )

    # Determine event type from magnitude
    event_type = EventType.FIREBALL
    if fb.magnitude_estimate is not None and fb.magnitude_estimate < -14:
        event_type = EventType.BOLIDE

    debris_likely = False
    if fb.calculated_total_impact_energy_kt and fb.calculated_total_impact_energy_kt > 0.01:
        debris_likely = True

    return ScanEvent(
        event_id=fb.fireball_id,
        event_type=event_type,
        timestamp=fb.date,
        latitude=fb.latitude,
        longitude=fb.longitude,
        zone=zone,
        circle_number=circle_num,
        distance_from_center_miles=distance,
        magnitude=fb.magnitude_estimate,
        energy_kt=fb.calculated_total_impact_energy_kt,
        velocity_km_s=fb.velocity_km_s,
        altitude_km=fb.altitude_km,
        description=f"CNEOS fireball at {fb.coordinates_str}",
        source="NASA CNEOS",
        debris_likely=debris_likely,
    )


def _ams_fireball_to_scan_event(
    ams_fb: AMSFireball,
    center_lat: float,
    center_lon: float,
    pattern: SearchPattern,
) -> Optional[ScanEvent]:
    """Convert an AMS Fireball to a ScanEvent."""
    if ams_fb.latitude is None or ams_fb.longitude is None:
        return None

    distance = haversine_miles(center_lat, center_lon, ams_fb.latitude, ams_fb.longitude)
    zone, circle_num = classify_zone(
        ams_fb.latitude, ams_fb.longitude, center_lat, center_lon, pattern
    )

    event_type = EventType.FIREBALL
    if ams_fb.magnitude is not None and ams_fb.magnitude < -14:
        event_type = EventType.BOLIDE

    return ScanEvent(
        event_id=f"AMS-{ams_fb.event_id}",
        event_type=event_type,
        timestamp=ams_fb.date,
        latitude=ams_fb.latitude,
        longitude=ams_fb.longitude,
        zone=zone,
        circle_number=circle_num,
        distance_from_center_miles=distance,
        magnitude=ams_fb.magnitude,
        description=f"AMS fireball report ({ams_fb.num_reports} observers)",
        source="American Meteor Society",
        debris_likely=ams_fb.debris_likely,
        observer_reports=ams_fb.num_reports,
    )


def _neo_to_scan_event(
    neo: dict,
    center_lat: float,
    center_lon: float,
    pattern: SearchPattern,
) -> Optional[ScanEvent]:
    """Convert a NEO close approach dict to a ScanEvent."""
    # NEO approaches don't have ground coordinates, but we track them
    # as events at the center with distance = approach distance
    designation = neo.get("designation", "unknown")
    approach_date = neo.get("close_approach_date")
    dist_km = neo.get("miss_distance_km", 0)
    velocity = neo.get("relative_velocity_km_s")
    diameter_m = neo.get("estimated_diameter_m")

    # Convert miss distance to a conceptual "scan distance" in miles
    dist_miles = dist_km * 0.621371 if dist_km else 0

    # NEOs are placed at center coords (they're overhead, not ground events)
    zone = ScanZone.NEW_DAYS
    circle_num = len(pattern.circles) + 1

    timestamp = datetime.utcnow()
    if approach_date:
        try:
            timestamp = datetime.strptime(str(approach_date), "%Y-%m-%d")
        except (ValueError, TypeError):
            pass

    desc = f"NEO {designation}"
    if diameter_m:
        desc += f" (~{diameter_m:.0f}m diameter)"
    if dist_km:
        desc += f", {dist_km:.0f} km miss distance"

    return ScanEvent(
        event_id=f"NEO-{designation}",
        event_type=EventType.NEO_APPROACH,
        timestamp=timestamp,
        latitude=center_lat,
        longitude=center_lon,
        zone=zone,
        circle_number=circle_num,
        distance_from_center_miles=dist_miles,
        velocity_km_s=velocity,
        description=desc,
        source="NASA CNEOS CAD",
    )


def format_scan_report_lexicon(report: ScanReport) -> str:
    """
    Format a scan report in Lexicon style.

    Pattern: starting coords → hopi circles → home bases → new days
    Events listed outward along expanding circles.
    """
    lines = []

    # Header
    lines.append("nightwatch-scan.")
    lines.append(f"varek: {report.scan_time.strftime('%Y-%m-%d %H:%M UTC')}")
    lines.append(f"scan-id: {report.scan_id}")
    lines.append("")

    # Center
    lat_dir = "N" if report.center_lat >= 0 else "S"
    lon_dir = "W" if report.center_lon < 0 else "E"
    center_str = f"{abs(report.center_lat):.1f}{lat_dir} {abs(report.center_lon):.1f}{lon_dir}"
    lines.append(f"starting-coords: {report.center_name} ({center_str})")
    lines.append(f"scan-area: {report.total_area_scanned_sq_miles:.0f} sq-miles")
    lines.append("")

    if not report.events:
        lines.append("sky-clear. ne-events-found.")
        lines.append("")
        lines.append("presa-watching.")
        lines.append("velmu-sky.")
        return "\n".join(lines)

    # Events by zone, following the outward pattern
    zone_order = [
        ScanZone.STARTING_COORDS,
        ScanZone.INNER_CIRCLE,
        ScanZone.HOME_BASES,
        ScanZone.OUTER_CIRCLE,
        ScanZone.NEW_DAYS,
    ]

    zone_labels = {
        ScanZone.STARTING_COORDS: "at-center",
        ScanZone.INNER_CIRCLE: "inner-circles",
        ScanZone.HOME_BASES: "home-bases",
        ScanZone.OUTER_CIRCLE: "outer-circles",
        ScanZone.NEW_DAYS: "new-days-reach",
    }

    events_by_zone = report.events_by_zone
    event_num = 0

    for zone in zone_order:
        zone_key = zone.value
        if zone_key not in events_by_zone:
            continue

        zone_events = sorted(events_by_zone[zone_key], key=lambda e: e.priority)
        lines.append(f"--- {zone_labels[zone]} ---")

        for event in zone_events:
            event_num += 1
            lines.append(f"  [{event_num}] {event.event_type.value}: {event.coordinates_str}")
            lines.append(f"      varek: {event.timestamp.strftime('%Y-%m-%d %H:%M')}")
            lines.append(f"      distance: {event.distance_from_center_miles:.0f} miles from center")

            if event.magnitude is not None:
                lines.append(f"      magnitude: {event.magnitude:.1f}")
            if event.energy_kt is not None:
                lines.append(f"      energy: {event.energy_kt:.3f} kt")
            if event.velocity_km_s is not None:
                lines.append(f"      velocity: {event.velocity_km_s:.1f} km/s")
            if event.debris_likely:
                lines.append("      possible-debris: yes")
            if event.observer_reports > 0:
                lines.append(f"      observer-reports: {event.observer_reports}")

            lines.append(f"      source: {event.source}")
            if event.description:
                lines.append(f"      note: {event.description}")
            lines.append("")

    # Summary
    lines.append(f"total-events: {report.event_count}")
    lines.append(f"scan-duration: {report.scan_duration_seconds:.1f}s")
    lines.append("")

    # Closing
    highest = report.highest_priority_event
    if highest and highest.debris_likely:
        lines.append("luminara-wit-debris.")
        lines.append("circles-search-recommended.")
    elif highest:
        lines.append("luminara-wit.")

    lines.append("presa-watching.")
    lines.append("velmu-sky.")

    return "\n".join(lines)
