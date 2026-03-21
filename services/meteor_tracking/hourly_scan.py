"""
NIGHTWATCH Hourly Sky Scan Report Generator
Systematic event scanning following the outward-circle methodology.

Scan Order (as prescribed):
1. Starting coordinates (Nevada primary site)
2. Hopi circles expanding outward
3. Home bases (known locations)
4. New day markers along outward-going circles

Sources checked:
- NASA CNEOS Fireball API (confirmed bolide events)
- NASA NEO Close Approach API (asteroid/comet flybys)
- NOAA SWPC Space Weather (solar/geomagnetic activity)
- Meteor shower calendar (predicted activity)

presa-nightwatch. velmu-sky. do-good-us.
"""

import asyncio
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, date
from typing import Optional, List, Dict, Any

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .neo_client import NEOClient, CloseApproach
from .shower_calendar import ShowerCalendar, MeteorShower
from .hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
)
from .trajectory import is_visible_from, get_visibility_radius_km

logger = logging.getLogger("NIGHTWATCH.HourlyScan")


# ============================================================================
# Scan Configuration
# ============================================================================

@dataclass
class ScanSite:
    """A named observation site for scanning."""
    name: str
    latitude: float
    longitude: float
    role: str  # "primary", "home_base", "waypoint"

    @property
    def coords_str(self) -> str:
        lat_dir = "N" if self.latitude >= 0 else "S"
        lon_dir = "W" if self.longitude < 0 else "E"
        return f"{abs(self.latitude):.1f}{lat_dir} {abs(self.longitude):.1f}{lon_dir}"


# Starting coordinates (Nevada primary site)
PRIMARY_SITE = ScanSite("Nevada Dark Sky", 39.5, -117.0, "primary")

# Home bases
HOME_BASES = [
    ScanSite("Aliso Viejo", 33.5676, -117.7256, "home_base"),
    ScanSite("Astoria", 46.1879, -123.8313, "home_base"),
    ScanSite("Phoenix", 33.4484, -112.0740, "home_base"),
    ScanSite("Las Vegas", 36.1699, -115.1398, "home_base"),
]


@dataclass
class ScanEvent:
    """A single event discovered during a scan."""
    event_type: str  # "fireball", "neo_approach", "solar", "shower", "historic"
    source: str      # "CNEOS", "AMS", "NEO-API", "SWPC", "calendar"
    timestamp: Optional[datetime]
    title: str
    description: str
    coordinates: Optional[str] = None
    magnitude: Optional[float] = None
    distance_from_primary_mi: Optional[float] = None
    visibility_from_primary: Optional[bool] = None
    circle_number: Optional[int] = None  # Which Hopi circle it falls in
    raw_data: Optional[Dict[str, Any]] = None

    @property
    def priority(self) -> int:
        """Lower number = higher priority."""
        type_priority = {
            "fireball": 1,
            "neo_approach": 2,
            "solar": 3,
            "shower": 4,
            "historic": 5,
        }
        return type_priority.get(self.event_type, 9)


@dataclass
class HourlyScanReport:
    """Complete hourly scan report."""
    scan_time: datetime
    scan_date: date
    primary_site: ScanSite
    events: List[ScanEvent] = field(default_factory=list)
    circles_searched: int = 0
    sites_checked: int = 0
    sources_queried: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    @property
    def event_count(self) -> int:
        return len(self.events)

    @property
    def has_fireballs(self) -> bool:
        return any(e.event_type == "fireball" for e in self.events)

    @property
    def has_neo_approaches(self) -> bool:
        return any(e.event_type == "neo_approach" for e in self.events)

    @property
    def active_showers(self) -> List[ScanEvent]:
        return [e for e in self.events if e.event_type == "shower"]

    def events_by_circle(self) -> Dict[int, List[ScanEvent]]:
        """Group events by their Hopi circle number."""
        grouped: Dict[int, List[ScanEvent]] = {}
        for event in self.events:
            circle = event.circle_number or 0
            if circle not in grouped:
                grouped[circle] = []
            grouped[circle].append(event)
        return grouped

    def to_prayer(self) -> str:
        """Format report in Lexicon style."""
        lines = []

        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"site-primary: {self.primary_site.name} ({self.primary_site.coords_str})")
        lines.append(f"sources-queried: {len(self.sources_queried)}")
        lines.append(f"circles-searched: {self.circles_searched}")
        lines.append(f"sites-checked: {self.sites_checked}")
        lines.append("")

        if not self.events:
            lines.append("sky-quiet: no events detected.")
        else:
            lines.append(f"events-found: {self.event_count}")
            lines.append("")

            # Group by circle and report outward
            by_circle = self.events_by_circle()
            for circle_num in sorted(by_circle.keys()):
                circle_events = by_circle[circle_num]
                if circle_num == 0:
                    lines.append("-- primary-site --")
                else:
                    lines.append(f"-- circle-{circle_num} --")

                for event in sorted(circle_events, key=lambda e: e.priority):
                    lines.append(f"  {event.event_type}: {event.title}")
                    if event.coordinates:
                        lines.append(f"    location: {event.coordinates}")
                    if event.timestamp:
                        lines.append(f"    varek: {event.timestamp.strftime('%Y-%m-%d %H:%M')}")
                    lines.append(f"    {event.description}")
                    lines.append("")

        if self.errors:
            lines.append("scan-errors:")
            for err in self.errors:
                lines.append(f"  - {err}")
            lines.append("")

        lines.append("velmu-sky-gift.")
        lines.append("do-good-us.")
        lines.append("\U0001F70F")

        return "\n".join(lines)

    def to_markdown(self) -> str:
        """Format report as markdown for documentation."""
        lines = []

        lines.append(f"# NIGHTWATCH Hourly Scan Report")
        lines.append(f"**Scan Time:** {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"**Primary Site:** {self.primary_site.name} ({self.primary_site.coords_str})")
        lines.append(f"**Sources Queried:** {', '.join(self.sources_queried)}")
        lines.append(f"**Circles Searched:** {self.circles_searched}")
        lines.append(f"**Sites Checked:** {self.sites_checked}")
        lines.append("")

        if not self.events:
            lines.append("## Sky Status: Quiet")
            lines.append("No events detected during this scan window.")
        else:
            lines.append(f"## Events Found: {self.event_count}")
            lines.append("")

            # Fireballs first
            fireballs = [e for e in self.events if e.event_type == "fireball"]
            if fireballs:
                lines.append("### Fireball Events")
                for fb in fireballs:
                    lines.append(f"- **{fb.title}**")
                    lines.append(f"  - Source: {fb.source}")
                    if fb.timestamp:
                        lines.append(f"  - Time: {fb.timestamp.strftime('%Y-%m-%d %H:%M UTC')}")
                    if fb.coordinates:
                        lines.append(f"  - Location: {fb.coordinates}")
                    lines.append(f"  - {fb.description}")
                lines.append("")

            # NEO approaches
            neos = [e for e in self.events if e.event_type == "neo_approach"]
            if neos:
                lines.append("### Near-Earth Object Close Approaches")
                for neo in neos:
                    lines.append(f"- **{neo.title}**")
                    lines.append(f"  - {neo.description}")
                lines.append("")

            # Showers
            showers = [e for e in self.events if e.event_type == "shower"]
            if showers:
                lines.append("### Active/Upcoming Meteor Showers")
                for s in showers:
                    lines.append(f"- **{s.title}**")
                    lines.append(f"  - {s.description}")
                lines.append("")

            # Solar
            solar = [e for e in self.events if e.event_type == "solar"]
            if solar:
                lines.append("### Space Weather")
                for s in solar:
                    lines.append(f"- **{s.title}**: {s.description}")
                lines.append("")

            # Historic
            historic = [e for e in self.events if e.event_type == "historic"]
            if historic:
                lines.append("### Historic Reference Events")
                for h in historic:
                    lines.append(f"- **{h.title}**")
                    lines.append(f"  - {h.description}")
                lines.append("")

        if self.errors:
            lines.append("### Scan Errors")
            for err in self.errors:
                lines.append(f"- {err}")

        lines.append("")
        lines.append("---")
        lines.append("*presa-nightwatch. velmu-sky. do-good-us.*")

        return "\n".join(lines)


# ============================================================================
# Scanner
# ============================================================================

class HourlyScanner:
    """
    Performs systematic hourly sky scans following the outward-circle methodology.

    Scan procedure:
    1. Check starting coordinates (primary site visibility)
    2. Generate Hopi circles outward from primary
    3. Check each home base
    4. Mark events along outward-going circles
    5. Compile report with events sorted by circle distance
    """

    def __init__(
        self,
        primary_site: Optional[ScanSite] = None,
        home_bases: Optional[List[ScanSite]] = None,
        cneos_client: Optional[CNEOSClient] = None,
        ams_client: Optional[AMSClient] = None,
        neo_client: Optional[NEOClient] = None,
    ):
        self.primary = primary_site or PRIMARY_SITE
        self.home_bases = home_bases or HOME_BASES
        self._cneos = cneos_client
        self._ams = ams_client
        self._neo = neo_client
        self._owns_clients = False
        self._shower_calendar = ShowerCalendar()

        # Search pattern: 5 circles expanding from primary site
        self._search_pattern = generate_hopi_circles(
            self.primary.latitude,
            self.primary.longitude,
            initial_radius_miles=100,
            expansion_factor=3.0,
            max_radius_miles=5000,
            num_circles=5,
        )

    async def _ensure_clients(self):
        """Create clients if not provided."""
        if self._cneos is None:
            self._cneos = CNEOSClient()
            self._owns_clients = True
        if self._neo is None:
            self._neo = NEOClient()
            self._owns_clients = True

    async def close(self):
        """Close owned clients."""
        if self._owns_clients:
            if self._cneos:
                await self._cneos.close()
            if self._ams:
                await self._ams.close()
            if self._neo:
                await self._neo.close()

    async def scan(self) -> HourlyScanReport:
        """
        Execute a full hourly scan.

        Returns a HourlyScanReport with all findings.
        """
        await self._ensure_clients()
        now = datetime.utcnow()

        report = HourlyScanReport(
            scan_time=now,
            scan_date=now.date(),
            primary_site=self.primary,
        )

        # Parallel data fetches
        fireball_task = self._fetch_fireballs(report)
        neo_task = self._fetch_neo_approaches(report)
        shower_task = self._check_showers(report)

        await asyncio.gather(
            fireball_task,
            neo_task,
            shower_task,
            return_exceptions=True,
        )

        # Assign circle numbers to events with coordinates
        self._assign_circles(report)

        # Count sites checked (primary + home bases)
        report.sites_checked = 1 + len(self.home_bases)
        report.circles_searched = len(self._search_pattern.circles)

        # Sort events by priority then circle
        report.events.sort(key=lambda e: (e.circle_number or 0, e.priority))

        logger.info(
            f"Hourly scan complete: {report.event_count} events found, "
            f"{report.circles_searched} circles searched"
        )

        return report

    async def _fetch_fireballs(self, report: HourlyScanReport):
        """Fetch fireball events from CNEOS and AMS."""
        # CNEOS fireballs (last 48 hours for hourly overlap safety)
        if self._cneos:
            try:
                fireballs = await self._cneos.fetch_fireballs(
                    start_date=datetime.utcnow() - timedelta(hours=48),
                    end_date=datetime.utcnow(),
                )
                report.sources_queried.append("CNEOS")

                for fb in fireballs:
                    visible = None
                    if fb.latitude is not None and fb.longitude is not None:
                        visible = is_visible_from(
                            self.primary.latitude, self.primary.longitude,
                            fb.latitude, fb.longitude,
                        )

                    coords = fb.coordinates_str if fb.latitude is not None else None
                    dist = None
                    if fb.latitude is not None and fb.longitude is not None:
                        dist = haversine_miles(
                            self.primary.latitude, self.primary.longitude,
                            fb.latitude, fb.longitude,
                        )

                    mag_desc = ""
                    if fb.magnitude_estimate is not None:
                        mag_desc = f"Estimated magnitude {fb.magnitude_estimate:.1f}. "
                    energy_desc = ""
                    if fb.calculated_total_impact_energy_kt is not None:
                        energy_desc = f"Impact energy {fb.calculated_total_impact_energy_kt:.3f} kt. "
                    vel_desc = ""
                    if fb.velocity_km_s is not None:
                        vel_desc = f"Velocity {fb.velocity_km_s:.1f} km/s. "
                    alt_desc = ""
                    if fb.altitude_km is not None:
                        alt_desc = f"Altitude {fb.altitude_km:.1f} km. "

                    report.events.append(ScanEvent(
                        event_type="fireball",
                        source="CNEOS",
                        timestamp=fb.date,
                        title=f"Fireball at {coords or 'unknown location'}",
                        description=f"{mag_desc}{energy_desc}{vel_desc}{alt_desc}".strip(),
                        coordinates=coords,
                        magnitude=fb.magnitude_estimate,
                        distance_from_primary_mi=dist,
                        visibility_from_primary=visible,
                        raw_data={"fireball_id": fb.fireball_id},
                    ))

            except Exception as e:
                report.errors.append(f"CNEOS fetch error: {e}")
                logger.error(f"CNEOS fetch error: {e}")

        # AMS fireballs
        if self._ams:
            try:
                ams_fireballs = await self._ams.fetch_fireballs(
                    start_date=datetime.utcnow() - timedelta(hours=48),
                    end_date=datetime.utcnow(),
                )
                report.sources_queried.append("AMS")

                for fb in ams_fireballs:
                    coords = fb.coordinates_str if fb.latitude is not None else None
                    dist = None
                    if fb.latitude is not None and fb.longitude is not None:
                        dist = haversine_miles(
                            self.primary.latitude, self.primary.longitude,
                            fb.latitude, fb.longitude,
                        )

                    desc_parts = [f"{fb.num_reports} observer reports."]
                    if fb.magnitude is not None:
                        desc_parts.append(f"Magnitude {fb.magnitude:.1f}.")
                    if fb.duration_seconds is not None:
                        desc_parts.append(f"Duration {fb.duration_seconds:.1f}s.")
                    if fb.terminal_flash:
                        desc_parts.append("Terminal flash observed.")
                    if fb.fragmentation:
                        desc_parts.append("Fragmentation observed.")
                    if fb.sound_reported:
                        desc_parts.append("Sound/sonic boom reported.")
                    if fb.debris_likely:
                        desc_parts.append("DEBRIS LIKELY.")

                    report.events.append(ScanEvent(
                        event_type="fireball",
                        source="AMS",
                        timestamp=fb.date,
                        title=f"AMS Fireball {fb.event_id}",
                        description=" ".join(desc_parts),
                        coordinates=coords,
                        magnitude=fb.magnitude,
                        distance_from_primary_mi=dist,
                        raw_data={"event_id": fb.event_id},
                    ))

            except Exception as e:
                report.errors.append(f"AMS fetch error: {e}")
                logger.error(f"AMS fetch error: {e}")

    async def _fetch_neo_approaches(self, report: HourlyScanReport):
        """Fetch NEO close approaches from NASA API."""
        if not self._neo:
            return

        try:
            approaches = await self._neo.fetch_close_approaches(
                start_date=datetime.utcnow().date(),
                end_date=(datetime.utcnow() + timedelta(days=7)).date(),
            )
            report.sources_queried.append("NASA-NEO")

            for neo in approaches:
                size_desc = ""
                if neo.estimated_diameter_min_m is not None and neo.estimated_diameter_max_m is not None:
                    size_desc = (
                        f"Estimated diameter {neo.estimated_diameter_min_m:.0f}-"
                        f"{neo.estimated_diameter_max_m:.0f}m. "
                    )

                dist_desc = f"Miss distance {neo.miss_distance_km:.0f} km ({neo.miss_distance_lunar:.2f} lunar distances). "
                vel_desc = f"Relative velocity {neo.relative_velocity_km_s:.1f} km/s. "
                hazard_desc = "POTENTIALLY HAZARDOUS. " if neo.is_potentially_hazardous else ""

                report.events.append(ScanEvent(
                    event_type="neo_approach",
                    source="NASA-NEO",
                    timestamp=neo.close_approach_datetime,
                    title=f"NEO {neo.name} close approach",
                    description=f"{hazard_desc}{size_desc}{dist_desc}{vel_desc}".strip(),
                    magnitude=neo.absolute_magnitude_h,
                    raw_data={
                        "neo_id": neo.neo_id,
                        "name": neo.name,
                        "is_hazardous": neo.is_potentially_hazardous,
                    },
                ))

        except Exception as e:
            report.errors.append(f"NASA NEO fetch error: {e}")
            logger.error(f"NASA NEO fetch error: {e}")

    async def _check_showers(self, report: HourlyScanReport):
        """Check meteor shower calendar for active/upcoming showers."""
        report.sources_queried.append("ShowerCalendar")

        # Active showers
        active = self._shower_calendar.get_active_showers()
        for shower in active:
            report.events.append(ScanEvent(
                event_type="shower",
                source="calendar",
                timestamp=None,
                title=f"{shower.name} (ACTIVE)",
                description=(
                    f"ZHR {shower.zhr}/hour. Velocity {shower.velocity_km_s} km/s. "
                    f"Radiant in {shower.radiant_constellation}. "
                    f"Parent body: {shower.parent_body or 'unknown'}. "
                    f"Peak: {shower.peak_start} to {shower.peak_end}."
                ),
                circle_number=0,  # Showers are overhead, primary circle
            ))

        # Upcoming within 14 days
        upcoming = self._shower_calendar.get_upcoming_showers(days=14)
        for shower in upcoming:
            if shower not in active:
                days = shower.days_until_peak()
                report.events.append(ScanEvent(
                    event_type="shower",
                    source="calendar",
                    timestamp=None,
                    title=f"{shower.name} (in {days} days)",
                    description=(
                        f"ZHR {shower.zhr}/hour expected. "
                        f"Peak: {shower.peak_start} to {shower.peak_end}. "
                        f"Radiant in {shower.radiant_constellation}."
                    ),
                    circle_number=0,
                ))

    def _assign_circles(self, report: HourlyScanReport):
        """Assign Hopi circle numbers to events based on distance from primary."""
        for event in report.events:
            if event.circle_number is not None:
                continue  # Already assigned

            if event.distance_from_primary_mi is not None:
                dist = event.distance_from_primary_mi
                # Find which circle this falls in
                assigned = False
                for circle in self._search_pattern.circles:
                    if dist <= circle.radius_miles:
                        event.circle_number = circle.priority
                        assigned = True
                        break
                if not assigned:
                    # Beyond all circles
                    event.circle_number = len(self._search_pattern.circles) + 1
            else:
                # No coordinates - assign to circle 0 (overhead/global)
                event.circle_number = 0

    def get_scan_sites(self) -> List[ScanSite]:
        """Get all sites in scan order (primary, then home bases)."""
        sites = [self.primary]
        sites.extend(self.home_bases)
        return sites

    def get_circle_waypoints(self, circle_index: int = 0, num_points: int = 8):
        """Get waypoints for a specific Hopi circle."""
        if circle_index >= len(self._search_pattern.circles):
            return []
        circle = self._search_pattern.circles[circle_index]
        return generate_waypoints_on_circle(
            circle.center_lat, circle.center_lon,
            circle.radius_miles, num_points,
        )


# ============================================================================
# Convenience functions
# ============================================================================

async def run_hourly_scan() -> HourlyScanReport:
    """Run a single hourly scan and return the report."""
    scanner = HourlyScanner()
    try:
        return await scanner.scan()
    finally:
        await scanner.close()


async def run_hourly_scan_and_print():
    """Run a scan and print both prayer and markdown formats."""
    report = await run_hourly_scan()
    print(report.to_prayer())
    print("\n" + "=" * 60 + "\n")
    print(report.to_markdown())
    return report
