"""
NIGHTWATCH Event Log Writer
Automated hourly scan documentation using Hopi circles search pattern.

Generates structured event logs following the NIGHTWATCH coordinate system:
  Starting Coords -> Hopi Circles (expanding) -> Home Bases -> New Days
"""

import logging
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from .fireball_client import Fireball, CloseApproach
from .hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
)
from .lexicon_prayers import (
    generate_prayer_of_finding,
    LexiconFormatter,
)
from .trajectory import calculate_trajectory, TrajectoryResult

logger = logging.getLogger("NIGHTWATCH.EventLog")


@dataclass
class ScanEvent:
    """An event detected during a scan, placed within the Hopi circles."""
    event_type: str  # "fireball", "neo_approach", "shower_active"
    timestamp: datetime
    latitude: Optional[float]
    longitude: Optional[float]
    circle_index: int  # Which Hopi circle it falls in (0 = home, -1 = beyond)
    distance_from_home_mi: float
    summary: str
    details: dict = field(default_factory=dict)
    prayer: Optional[str] = None


@dataclass
class HourlyScan:
    """Results of an hourly NIGHTWATCH scan."""
    scan_time: datetime
    home_lat: float
    home_lon: float
    home_name: str
    search_pattern: SearchPattern
    events: List[ScanEvent] = field(default_factory=list)
    neo_approaches: List[CloseApproach] = field(default_factory=list)
    next_shower_name: Optional[str] = None
    next_shower_date: Optional[str] = None

    @property
    def events_by_circle(self) -> dict:
        """Group events by their Hopi circle index."""
        grouped = {}
        for event in sorted(self.events, key=lambda e: e.circle_index):
            idx = event.circle_index
            if idx not in grouped:
                grouped[idx] = []
            grouped[idx].append(event)
        return grouped


# Default Hopi circle radii for hourly scans (miles)
SCAN_CIRCLE_RADII = [0, 100, 200, 500, 1000, 2000]
CIRCLE_LABELS = [
    "Starting Coords (0 mi) — Home Base",
    "Hopi Circle 1 (100 mi radius) — Local Region",
    "Hopi Circle 2 (200 mi radius) — Extended Region",
    "Hopi Circle 3 (500 mi radius) — State/Multi-State",
    "Hopi Circle 4 (1000 mi radius) — Continental",
    "Home Bases (2000 mi radius) — Full Continental US",
]


def classify_event_circle(
    event_lat: float,
    event_lon: float,
    home_lat: float,
    home_lon: float,
) -> Tuple[int, float]:
    """
    Determine which Hopi circle an event falls within.

    Returns:
        Tuple of (circle_index, distance_miles)
        circle_index -1 means beyond all circles
    """
    distance = haversine_miles(home_lat, home_lon, event_lat, event_lon)

    for i, radius in enumerate(SCAN_CIRCLE_RADII):
        if distance <= radius:
            return i, distance

    # Check if within the last defined circle
    if distance <= SCAN_CIRCLE_RADII[-1]:
        return len(SCAN_CIRCLE_RADII) - 1, distance

    return -1, distance


def create_scan_event_from_fireball(
    fireball: Fireball,
    home_lat: float,
    home_lon: float,
) -> Optional[ScanEvent]:
    """Create a ScanEvent from a Fireball, classifying it into Hopi circles."""
    if fireball.latitude is None or fireball.longitude is None:
        return None

    circle_idx, distance = classify_event_circle(
        fireball.latitude, fireball.longitude,
        home_lat, home_lon,
    )

    # Generate prayer
    trajectory = None
    if fireball.velocity_km_s:
        trajectory = calculate_trajectory(
            start_lat=fireball.latitude,
            start_lon=fireball.longitude,
            end_lat=fireball.latitude,
            end_lon=fireball.longitude,
            velocity_km_s=fireball.velocity_km_s,
        )

    prayer = generate_prayer_of_finding(
        timestamp=fireball.date,
        lat=fireball.latitude,
        lon=fireball.longitude,
        magnitude=fireball.magnitude_estimate,
        trajectory=trajectory,
    )

    fmt = LexiconFormatter()
    coords_str = fmt.format_coordinates(fireball.latitude, fireball.longitude)

    return ScanEvent(
        event_type="fireball",
        timestamp=fireball.date,
        latitude=fireball.latitude,
        longitude=fireball.longitude,
        circle_index=circle_idx,
        distance_from_home_mi=distance,
        summary=f"Fireball at {coords_str}, {distance:.0f} mi from home",
        details={
            "altitude_km": fireball.altitude_km,
            "velocity_km_s": fireball.velocity_km_s,
            "energy_j": fireball.total_radiated_energy_j,
            "impact_energy_kt": fireball.calculated_total_impact_energy_kt,
            "magnitude": fireball.magnitude_estimate,
        },
        prayer=prayer,
    )


class EventLogWriter:
    """
    Writes NIGHTWATCH hourly scan event logs to markdown files.

    Follows the coordinate system:
    Starting Coords -> Hopi Circles (outward) -> Home Bases -> New Days
    """

    def __init__(
        self,
        log_dir: str = "docs/event_logs",
        home_lat: float = 38.9,
        home_lon: float = -117.4,
        home_name: str = "Nevada Dark Sky Observatory",
    ):
        self.log_dir = Path(log_dir)
        self.home_lat = home_lat
        self.home_lon = home_lon
        self.home_name = home_name
        self.fmt = LexiconFormatter()

    def build_scan(
        self,
        fireballs: List[Fireball],
        close_approaches: List[CloseApproach],
        next_shower_name: Optional[str] = None,
        next_shower_date: Optional[str] = None,
        scan_time: Optional[datetime] = None,
    ) -> HourlyScan:
        """
        Build an HourlyScan from raw data.

        Args:
            fireballs: Recent fireball events
            close_approaches: NEO close approach data
            next_shower_name: Name of next upcoming shower
            next_shower_date: Date string for next shower
            scan_time: Override scan timestamp (default: now)

        Returns:
            HourlyScan with events classified into Hopi circles
        """
        if scan_time is None:
            scan_time = datetime.utcnow()

        pattern = generate_hopi_circles(
            self.home_lat, self.home_lon,
            initial_radius_miles=100,
            expansion_factor=2,
            max_radius_miles=2000,
            num_circles=5,
        )

        scan = HourlyScan(
            scan_time=scan_time,
            home_lat=self.home_lat,
            home_lon=self.home_lon,
            home_name=self.home_name,
            search_pattern=pattern,
            neo_approaches=close_approaches,
            next_shower_name=next_shower_name,
            next_shower_date=next_shower_date,
        )

        # Classify each fireball into a Hopi circle
        for fb in fireballs:
            event = create_scan_event_from_fireball(fb, self.home_lat, self.home_lon)
            if event:
                scan.events.append(event)

        return scan

    def write_scan(self, scan: HourlyScan) -> Path:
        """
        Write an HourlyScan to a markdown file.

        Args:
            scan: The scan to write

        Returns:
            Path to the written file
        """
        self.log_dir.mkdir(parents=True, exist_ok=True)
        filename = scan.scan_time.strftime("%Y-%m-%d_%H%M_scan.md")
        filepath = self.log_dir / filename

        lines = self._render_scan(scan)
        filepath.write_text("\n".join(lines))

        logger.info(f"Event log written: {filepath}")
        return filepath

    def _render_scan(self, scan: HourlyScan) -> List[str]:
        """Render a complete scan to markdown lines."""
        lines = []

        # Header
        varek = scan.scan_time.strftime("%Y-%m-%d %H:%M UTC")
        lines.append("# NIGHTWATCH Hourly Event Scan")
        lines.append(f"## varek: {varek}")
        lines.append("")
        lines.append("nightwatch-scan.")
        lines.append("presa-sky. velmu-watch. do-good-us.")
        lines.append("")
        lines.append("---")
        lines.append("")

        # Starting coordinates
        coords = self.fmt.format_coordinates(scan.home_lat, scan.home_lon)
        lines.append("## Starting Coordinates (NIGHTWATCH Home)")
        lines.append(f"- **Site**: {scan.home_name}")
        lines.append(f"- **Coords**: {coords}")
        lines.append("")
        lines.append("---")
        lines.append("")

        # Each Hopi circle
        events_by_circle = scan.events_by_circle
        for i, label in enumerate(CIRCLE_LABELS):
            lines.append(f"## CIRCLE {i}: {label}")
            lines.append("")

            circle_events = events_by_circle.get(i, [])
            if circle_events:
                for event in circle_events:
                    lines.extend(self._render_event(event))
            else:
                lines.append("### No events detected in this circle.")
                lines.append("")

            lines.append("---")
            lines.append("")

        # Beyond all circles
        beyond = events_by_circle.get(-1, [])
        if beyond:
            lines.append("## BEYOND CIRCLES: Distant Events")
            lines.append("")
            for event in beyond:
                lines.extend(self._render_event(event))
            lines.append("---")
            lines.append("")

        # NEO Close Approaches (New Days section)
        lines.append("## NEW DAYS: Near-Earth Object Close Approaches")
        lines.append("")
        if scan.neo_approaches:
            for approach in scan.neo_approaches:
                lines.extend(self._render_approach(approach))
        else:
            lines.append("### No close approaches in the current window.")
            lines.append("")

        lines.append("---")
        lines.append("")

        # Status footer
        lines.append("## Scan Status")
        lines.append("")
        lines.append("nightwatch-status.")
        lines.append(f"fireballs-scanned: {len(scan.events)}")
        lines.append(f"neo-approaches: {len(scan.neo_approaches)}")
        if scan.next_shower_name:
            lines.append(f"next-major-shower: {scan.next_shower_name} ({scan.next_shower_date})")
        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")

        return lines

    def _render_event(self, event: ScanEvent) -> List[str]:
        """Render a single event to markdown lines."""
        lines = []
        lines.append(f"### {event.event_type.upper()}: {event.summary}")
        lines.append("")

        lines.append(f"- **Time**: {event.timestamp.strftime('%Y-%m-%d %H:%M UTC')}")
        if event.latitude is not None and event.longitude is not None:
            coords = self.fmt.format_coordinates(event.latitude, event.longitude)
            lines.append(f"- **Coords**: {coords}")
        lines.append(f"- **Distance from home**: {event.distance_from_home_mi:.0f} mi")

        # Event-specific details
        details = event.details
        if details.get("altitude_km"):
            lines.append(f"- **Altitude**: {details['altitude_km']:.0f} km")
        if details.get("velocity_km_s"):
            lines.append(f"- **Velocity**: {details['velocity_km_s']:.1f} km/s")
        if details.get("magnitude") is not None:
            desc = self.fmt.magnitude_description(details["magnitude"])
            lines.append(f"- **Magnitude**: {details['magnitude']:.0f} ({desc})")
        if details.get("impact_energy_kt"):
            lines.append(f"- **Impact energy**: {details['impact_energy_kt']:.3f} kt TNT")

        # Prayer
        if event.prayer:
            lines.append("")
            lines.append("#### Prayer of Finding:")
            lines.append("```")
            lines.append(event.prayer)
            lines.append("```")

        lines.append("")
        return lines

    def _render_approach(self, approach: CloseApproach) -> List[str]:
        """Render a close approach to markdown lines."""
        lines = []
        lines.append(f"### {approach.designation}")
        lines.append("")
        lines.append(f"- **Close approach**: {approach.close_approach_date.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"- **Distance**: {approach.distance_km:,.0f} km ({approach.distance_lunar:.2f} lunar distances)")
        lines.append(f"- **Velocity**: {approach.velocity_km_s:.1f} km/s")
        if approach.estimated_diameter_m:
            lines.append(f"- **Size**: {approach.size_description}")
        if approach.is_inside_moon_orbit:
            lines.append("- **NOTE**: Passes INSIDE Moon orbit")
        lines.append("")
        return lines
