"""
NIGHTWATCH Hourly Scan Report Generator
Systematic sky survey following the outward-circle pattern.

Scan pattern:
1. Starting coords (NIGHTWATCH observatory)
2. Hopi circles expanding outward
3. Home bases (known locations)
4. New days (upcoming events)

Each scan marks observations along outward-going circles.

presa-nightwatch. velmu-sky-scan.
"""

import asyncio
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, List, Tuple

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
    SearchCircle,
)
from .neo_client import NEOClient, CloseApproach
from .trajectory import is_visible_from, get_visibility_radius_km
from .shower_calendar import ShowerCalendar, MeteorShower
from .lexicon_prayers import LexiconFormatter

logger = logging.getLogger("NIGHTWATCH.HourlyScan")


# =========================================================================
# Data structures
# =========================================================================

@dataclass
class ScanMarker:
    """A marked observation along the scan pattern."""
    latitude: float
    longitude: float
    circle_index: int  # Which hopi circle (0 = center, 1+ = outward)
    waypoint_index: int  # Position on the circle
    marker_type: str  # "fireball", "ams_report", "neo_approach", "clear"
    description: str
    timestamp: Optional[datetime] = None
    distance_miles: float = 0.0  # Distance from starting coords

    @property
    def coordinates_str(self) -> str:
        fmt = LexiconFormatter()
        return fmt.format_coordinates(self.latitude, self.longitude)


@dataclass
class ScanRegion:
    """A scanned region with its findings."""
    name: str
    center_lat: float
    center_lon: float
    radius_miles: float
    markers: List[ScanMarker] = field(default_factory=list)
    scan_time: Optional[datetime] = None

    @property
    def has_events(self) -> bool:
        return any(m.marker_type != "clear" for m in self.markers)

    @property
    def event_count(self) -> int:
        return sum(1 for m in self.markers if m.marker_type != "clear")


@dataclass
class HourlyScanReport:
    """Complete hourly scan report."""
    scan_id: str
    scan_start: datetime
    scan_end: datetime
    starting_coords: Tuple[float, float]
    circle_regions: List[ScanRegion]  # Hopi circle regions
    home_base_regions: List[ScanRegion]  # Home base scans
    upcoming_events: List[str]  # New days section
    total_fireballs_cneos: int = 0
    total_fireballs_ams: int = 0
    active_showers: List[str] = field(default_factory=list)
    scan_notes: List[str] = field(default_factory=list)

    @property
    def total_events(self) -> int:
        circle_events = sum(r.event_count for r in self.circle_regions)
        base_events = sum(r.event_count for r in self.home_base_regions)
        return circle_events + base_events

    def to_prayer(self) -> str:
        """Generate Lexicon-style scan report."""
        fmt = LexiconFormatter()
        lines = []

        # Opening
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.scan_start.strftime('%Y-%m-%d %H:%M')}")
        lines.append("")

        # Starting coords
        start_coords = fmt.format_coordinates(*self.starting_coords)
        lines.append(f"origin-wit: {start_coords}")
        lines.append("")

        # Circle scan results
        lines.append("# circles-outward")
        for region in self.circle_regions:
            if region.has_events:
                lines.append(f"  circle-{region.name}: {region.event_count} marks")
                for marker in region.markers:
                    if marker.marker_type != "clear":
                        lines.append(f"    mark: {marker.coordinates_str} - {marker.description}")
            else:
                lines.append(f"  circle-{region.name}: sky-quiet")

        lines.append("")

        # Home bases
        lines.append("# home-bases")
        for region in self.home_base_regions:
            status = f"{region.event_count} marks" if region.has_events else "sky-quiet"
            lines.append(f"  {region.name.lower()}-wit: {status}")
            for marker in region.markers:
                if marker.marker_type != "clear":
                    lines.append(f"    mark: {marker.coordinates_str} - {marker.description}")

        lines.append("")

        # Upcoming events (new days)
        lines.append("# new-days")
        if self.upcoming_events:
            for event in self.upcoming_events:
                lines.append(f"  ahead: {event}")
        else:
            lines.append("  ahead: sky-quiet-expected")

        # Active showers
        if self.active_showers:
            lines.append("")
            lines.append("# shower-active")
            for shower in self.active_showers:
                lines.append(f"  rain: {shower}")

        # Summary
        lines.append("")
        lines.append(f"scan-total: {self.total_events} marks across {len(self.circle_regions)} circles")
        lines.append(f"cneos-checked: {self.total_fireballs_cneos}")
        lines.append(f"ams-checked: {self.total_fireballs_ams}")

        # Notes
        if self.scan_notes:
            lines.append("")
            for note in self.scan_notes:
                lines.append(f"note: {note}")

        # Closing
        lines.append("")
        lines.append("presa-scan-complete.")
        lines.append("velmu-sky.")
        lines.append(fmt.ALCHEMICAL_SYMBOL)

        return "\n".join(lines)


# =========================================================================
# Scanner
# =========================================================================

# Home bases: locations NIGHTWATCH monitors
HOME_BASES = {
    'Nevada': (39.5, -117.0),
    'Aliso Viejo': (33.5676, -117.7256),
    'Astoria': (46.1879, -123.8313),
    'Phoenix': (33.4484, -112.0740),
    'Las Vegas': (36.1699, -115.1398),
}


class HourlyScanRunner:
    """
    Runs the hourly scan pattern for NIGHTWATCH.

    Pattern:
    1. Start at observatory coords
    2. Expand outward through Hopi circles, marking any fireballs
       detected within each ring
    3. Check each home base location for local events
    4. Look ahead at upcoming showers and close approaches (new days)
    """

    def __init__(
        self,
        starting_lat: float = 38.9,
        starting_lon: float = -117.4,
        scan_radius_miles: float = 500.0,
        num_circles: int = 5,
        cneos_client: Optional[CNEOSClient] = None,
        ams_client: Optional[AMSClient] = None,
        neo_client: Optional[NEOClient] = None,
    ):
        self.starting_lat = starting_lat
        self.starting_lon = starting_lon
        self.scan_radius_miles = scan_radius_miles
        self.num_circles = num_circles

        self._cneos = cneos_client
        self._ams = ams_client
        self._neo = neo_client
        self._owns_clients = cneos_client is None
        self._shower_calendar = ShowerCalendar()

    async def _ensure_clients(self):
        """Lazily initialize API clients."""
        if self._cneos is None:
            self._cneos = CNEOSClient()
        if self._ams is None:
            self._ams = AMSClient()
        if self._neo is None:
            self._neo = NEOClient()

    async def close(self):
        """Close owned API clients."""
        if self._owns_clients:
            if self._cneos:
                await self._cneos.close()
            if self._ams:
                await self._ams.close()
            if self._neo:
                await self._neo.close()

    async def run_scan(
        self,
        lookback_hours: int = 24,
        lookahead_days: int = 7,
    ) -> HourlyScanReport:
        """
        Execute a full hourly scan.

        Args:
            lookback_hours: How far back to check for events
            lookahead_days: How far ahead to look for upcoming events

        Returns:
            Complete HourlyScanReport
        """
        await self._ensure_clients()
        scan_start = datetime.utcnow()

        logger.info(f"Starting hourly scan from {self.starting_lat:.1f}N, {abs(self.starting_lon):.1f}W")

        # Fetch all recent data
        start_date = datetime.utcnow() - timedelta(hours=lookback_hours)
        end_date = datetime.utcnow()

        cneos_fireballs = await self._fetch_cneos(start_date, end_date)
        ams_fireballs = await self._fetch_ams(start_date, end_date)
        neo_approaches = await self._fetch_neo(lookahead_days)

        # Generate scan circles
        scan_pattern = generate_hopi_circles(
            center_lat=self.starting_lat,
            center_lon=self.starting_lon,
            initial_radius_miles=50.0,
            expansion_factor=2.0,
            max_radius_miles=self.scan_radius_miles,
            num_circles=self.num_circles,
        )

        # Phase 1: Scan circles outward from starting coords
        circle_regions = self._scan_circles(
            scan_pattern, cneos_fireballs, ams_fireballs
        )

        # Phase 2: Scan home bases
        home_base_regions = self._scan_home_bases(
            cneos_fireballs, ams_fireballs
        )

        # Phase 3: Look ahead (new days) - showers + NEO approaches
        upcoming = self._scan_upcoming(lookahead_days, neo_approaches)

        # Active showers
        active_showers = [
            f"{s.name} (ZHR {s.zhr})"
            for s in self._shower_calendar.get_active_showers()
        ]

        # Build scan notes
        notes = []
        if not cneos_fireballs and not ams_fireballs:
            notes.append("No fireball events in scan window - sky quiet")
        if active_showers:
            notes.append(f"Active shower monitoring: {', '.join(s.split(' (')[0] for s in active_showers)}")

        scan_end = datetime.utcnow()

        report = HourlyScanReport(
            scan_id=scan_start.strftime("%Y%m%d%H%M%S"),
            scan_start=scan_start,
            scan_end=scan_end,
            starting_coords=(self.starting_lat, self.starting_lon),
            circle_regions=circle_regions,
            home_base_regions=home_base_regions,
            upcoming_events=upcoming,
            total_fireballs_cneos=len(cneos_fireballs),
            total_fireballs_ams=len(ams_fireballs),
            active_showers=active_showers,
            scan_notes=notes,
        )

        logger.info(
            f"Scan complete: {report.total_events} events across "
            f"{len(circle_regions)} circles, {len(home_base_regions)} bases"
        )

        return report

    # =========================================================================
    # Data fetching
    # =========================================================================

    async def _fetch_cneos(
        self, start_date: datetime, end_date: datetime
    ) -> List[Fireball]:
        """Fetch CNEOS fireball data with error handling."""
        try:
            return await self._cneos.fetch_fireballs(
                start_date=start_date, end_date=end_date
            )
        except Exception as e:
            logger.error(f"CNEOS fetch error: {e}")
            return []

    async def _fetch_ams(
        self, start_date: datetime, end_date: datetime
    ) -> List[AMSFireball]:
        """Fetch AMS fireball data with error handling."""
        try:
            return await self._ams.fetch_fireballs(
                start_date=start_date, end_date=end_date
            )
        except Exception as e:
            logger.error(f"AMS fetch error: {e}")
            return []

    async def _fetch_neo(self, lookahead_days: int) -> List[CloseApproach]:
        """Fetch NEO close approach data with error handling."""
        try:
            return await self._neo.fetch_close_approaches(
                start_date=datetime.utcnow(),
                end_date=datetime.utcnow() + timedelta(days=lookahead_days),
                max_distance_au=0.05,
            )
        except Exception as e:
            logger.error(f"NEO fetch error: {e}")
            return []

    # =========================================================================
    # Circle scanning
    # =========================================================================

    def _scan_circles(
        self,
        pattern: SearchPattern,
        cneos_fireballs: List[Fireball],
        ams_fireballs: List[AMSFireball],
    ) -> List[ScanRegion]:
        """
        Scan each Hopi circle ring for events.
        Events are assigned to the innermost circle that contains them.
        """
        regions = []
        prev_radius = 0.0

        for circle in pattern.circles:
            region = ScanRegion(
                name=f"{circle.priority}",
                center_lat=circle.center_lat,
                center_lon=circle.center_lon,
                radius_miles=circle.radius_miles,
                scan_time=datetime.utcnow(),
            )

            # Check CNEOS fireballs in this ring
            for fb in cneos_fireballs:
                if fb.latitude is None or fb.longitude is None:
                    continue
                dist = haversine_miles(
                    self.starting_lat, self.starting_lon,
                    fb.latitude, fb.longitude
                )
                if prev_radius < dist <= circle.radius_miles:
                    region.markers.append(ScanMarker(
                        latitude=fb.latitude,
                        longitude=fb.longitude,
                        circle_index=circle.priority,
                        waypoint_index=0,
                        marker_type="fireball",
                        description=self._describe_cneos_fireball(fb),
                        timestamp=fb.date,
                        distance_miles=dist,
                    ))

            # Check AMS fireballs in this ring
            for ams_fb in ams_fireballs:
                if ams_fb.latitude is None or ams_fb.longitude is None:
                    continue
                dist = haversine_miles(
                    self.starting_lat, self.starting_lon,
                    ams_fb.latitude, ams_fb.longitude
                )
                if prev_radius < dist <= circle.radius_miles:
                    region.markers.append(ScanMarker(
                        latitude=ams_fb.latitude,
                        longitude=ams_fb.longitude,
                        circle_index=circle.priority,
                        waypoint_index=0,
                        marker_type="ams_report",
                        description=self._describe_ams_fireball(ams_fb),
                        timestamp=ams_fb.date,
                        distance_miles=dist,
                    ))

            # If no events, mark waypoints as clear
            if not region.markers:
                waypoints = generate_waypoints_on_circle(
                    circle.center_lat, circle.center_lon,
                    circle.radius_miles, num_points=4
                )
                # Add a single clear marker at north point
                if waypoints:
                    region.markers.append(ScanMarker(
                        latitude=waypoints[0][0],
                        longitude=waypoints[0][1],
                        circle_index=circle.priority,
                        waypoint_index=0,
                        marker_type="clear",
                        description="sky-quiet",
                        distance_miles=circle.radius_miles,
                    ))

            regions.append(region)
            prev_radius = circle.radius_miles

        return regions

    # =========================================================================
    # Home base scanning
    # =========================================================================

    def _scan_home_bases(
        self,
        cneos_fireballs: List[Fireball],
        ams_fireballs: List[AMSFireball],
    ) -> List[ScanRegion]:
        """Scan each home base for nearby events (within 200 mile radius)."""
        regions = []
        base_radius = 200.0  # miles

        for name, (lat, lon) in HOME_BASES.items():
            region = ScanRegion(
                name=name,
                center_lat=lat,
                center_lon=lon,
                radius_miles=base_radius,
                scan_time=datetime.utcnow(),
            )

            for fb in cneos_fireballs:
                if fb.latitude is None or fb.longitude is None:
                    continue
                dist = haversine_miles(lat, lon, fb.latitude, fb.longitude)
                if dist <= base_radius:
                    region.markers.append(ScanMarker(
                        latitude=fb.latitude,
                        longitude=fb.longitude,
                        circle_index=0,
                        waypoint_index=0,
                        marker_type="fireball",
                        description=self._describe_cneos_fireball(fb),
                        timestamp=fb.date,
                        distance_miles=dist,
                    ))

            for ams_fb in ams_fireballs:
                if ams_fb.latitude is None or ams_fb.longitude is None:
                    continue
                dist = haversine_miles(lat, lon, ams_fb.latitude, ams_fb.longitude)
                if dist <= base_radius:
                    region.markers.append(ScanMarker(
                        latitude=ams_fb.latitude,
                        longitude=ams_fb.longitude,
                        circle_index=0,
                        waypoint_index=0,
                        marker_type="ams_report",
                        description=self._describe_ams_fireball(ams_fb),
                        timestamp=ams_fb.date,
                        distance_miles=dist,
                    ))

            regions.append(region)

        return regions

    # =========================================================================
    # Upcoming events (new days)
    # =========================================================================

    def _scan_upcoming(
        self,
        lookahead_days: int,
        neo_approaches: Optional[List[CloseApproach]] = None,
    ) -> List[str]:
        """Look ahead for upcoming meteor showers, NEO approaches, and events."""
        upcoming = []

        # Upcoming showers
        showers = self._shower_calendar.get_upcoming_showers(days=lookahead_days)
        for shower in showers[:3]:
            days_until = shower.days_until_peak()
            upcoming.append(
                f"{shower.name} peak in {days_until} days "
                f"(ZHR {shower.zhr}, {shower.radiant_constellation})"
            )

        # NEO close approaches
        if neo_approaches:
            notable = [a for a in neo_approaches if a.is_notable]
            others = [a for a in neo_approaches if not a.is_notable]

            for approach in notable[:5]:
                upcoming.append(f"NEO NOTABLE: {approach.summary}")
            for approach in others[:3]:
                upcoming.append(f"NEO: {approach.summary}")

        # Equinox/solstice awareness
        now = datetime.utcnow()
        if now.month == 3 and 19 <= now.day <= 22:
            upcoming.append("Vernal Equinox window - equal day/night calibration")
        elif now.month == 6 and 19 <= now.day <= 22:
            upcoming.append("Summer Solstice - shortest dark window")
        elif now.month == 9 and 21 <= now.day <= 24:
            upcoming.append("Autumnal Equinox - increasing dark hours")
        elif now.month == 12 and 20 <= now.day <= 23:
            upcoming.append("Winter Solstice - maximum dark hours, prime observing")

        return upcoming

    # =========================================================================
    # Event descriptions
    # =========================================================================

    def _describe_cneos_fireball(self, fb: Fireball) -> str:
        """Generate concise description of CNEOS fireball."""
        parts = [f"CNEOS {fb.date.strftime('%m/%d %H:%M')}"]
        if fb.magnitude_estimate:
            parts.append(f"mag {fb.magnitude_estimate:.0f}")
        if fb.velocity_km_s:
            parts.append(f"{fb.velocity_km_s:.0f}km/s")
        if fb.altitude_km:
            parts.append(f"alt {fb.altitude_km:.0f}km")
        if fb.calculated_total_impact_energy_kt:
            parts.append(f"{fb.calculated_total_impact_energy_kt:.2f}kT")
        return " | ".join(parts)

    def _describe_ams_fireball(self, fb: AMSFireball) -> str:
        """Generate concise description of AMS fireball report."""
        parts = [f"AMS#{fb.event_id} {fb.date.strftime('%m/%d %H:%M')}"]
        if fb.magnitude:
            parts.append(f"mag {fb.magnitude:.0f}")
        parts.append(f"{fb.num_reports} reports")
        if fb.terminal_flash:
            parts.append("terminal-flash")
        if fb.fragmentation:
            parts.append("fragmented")
        if fb.sound_reported:
            parts.append("sonic-boom")
        return " | ".join(parts)


# =========================================================================
# Convenience function
# =========================================================================

async def run_hourly_scan(
    starting_lat: float = 38.9,
    starting_lon: float = -117.4,
    lookback_hours: int = 24,
    lookahead_days: int = 7,
) -> HourlyScanReport:
    """
    Convenience function to run a single hourly scan.

    Args:
        starting_lat: Observatory latitude
        starting_lon: Observatory longitude
        lookback_hours: How far back to check
        lookahead_days: How far ahead to look

    Returns:
        HourlyScanReport with all findings
    """
    scanner = HourlyScanRunner(
        starting_lat=starting_lat,
        starting_lon=starting_lon,
    )
    try:
        return await scanner.run_scan(
            lookback_hours=lookback_hours,
            lookahead_days=lookahead_days,
        )
    finally:
        await scanner.close()
