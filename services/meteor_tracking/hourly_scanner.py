"""
NIGHTWATCH Hourly Event Scanner
Systematic sky event monitoring following the Hopi circles pattern.

Scan pattern:
    Starting coords → Hopi circles → Home bases → New days

Each hourly scan checks:
1. CNEOS fireball database for recent bolide events
2. JPL CAD API for near-Earth object close approaches
3. Active meteor shower status
4. Visibility from all home base locations

Results are structured as expanding awareness circles from the
primary observation site outward.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Tuple

from .fireball_client import CNEOSClient, Fireball
from .close_approach_client import CADClient, CloseApproach
from .shower_calendar import ShowerCalendar, MeteorShower
from .trajectory import is_visible_from, get_visibility_radius_km
from .hopi_circles import generate_hopi_circles, generate_waypoints_on_circle, SearchPattern
from .lexicon_prayers import LexiconFormatter

logger = logging.getLogger("NIGHTWATCH.HourlyScanner")


@dataclass
class HomeBase:
    """An observation location monitored by NIGHTWATCH."""
    name: str
    latitude: float
    longitude: float
    timezone: str = "America/Los_Angeles"

    @property
    def coordinates_str(self) -> str:
        fmt = LexiconFormatter()
        return fmt.format_coordinates(self.latitude, self.longitude)


# Default home bases matching watch_manager.py locations
DEFAULT_HOME_BASES = [
    HomeBase("Nevada", 39.5, -117.0, "America/Los_Angeles"),
    HomeBase("Aliso Viejo", 33.5676, -117.7256, "America/Los_Angeles"),
    HomeBase("Astoria", 46.1879, -123.8313, "America/Los_Angeles"),
    HomeBase("Phoenix", 33.4484, -112.0740, "America/Phoenix"),
    HomeBase("Las Vegas", 36.1699, -115.1398, "America/Los_Angeles"),
]


@dataclass
class CircleScanResult:
    """Result from scanning a single Hopi circle ring."""
    circle_number: int
    circle_name: str
    radius_miles: float
    fireballs: List[Fireball] = field(default_factory=list)
    close_approaches: List[CloseApproach] = field(default_factory=list)
    active_showers: List[MeteorShower] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    @property
    def has_events(self) -> bool:
        return bool(self.fireballs or self.close_approaches or self.active_showers)

    @property
    def event_count(self) -> int:
        return len(self.fireballs) + len(self.close_approaches) + len(self.active_showers)


@dataclass
class ScanResult:
    """Complete result of an hourly scan."""
    scan_time: datetime
    primary_location: HomeBase
    circles: List[CircleScanResult]
    home_base_visibility: Dict[str, List[str]]  # base_name -> list of visible event summaries
    upcoming_marks: List[str]  # Notable dates/events ahead
    prayer: str  # Lexicon-formatted scan prayer

    @property
    def total_events(self) -> int:
        return sum(c.event_count for c in self.circles)

    @property
    def has_alerts(self) -> bool:
        """Check if any close approaches have alert-level threat."""
        for circle in self.circles:
            for ca in circle.close_approaches:
                if ca.threat_level == "alert":
                    return True
        return False


class HourlyEventScanner:
    """
    Systematic hourly sky event scanner for NIGHTWATCH.

    Follows the expanding Hopi circles search pattern:
    - Circle 1 (Inner, 10mi): Local sky conditions, sporadic activity
    - Circle 2 (Regional, 50mi): CNEOS fireballs visible from site
    - Circle 3 (Home Bases, 200mi): Events visible from any home base
    - Circle 4 (Extended, 500mi): All regional fireball events
    - Circle 5 (New Days, global): Close approaches, upcoming showers

    Each circle expands awareness outward from the starting coordinates.
    """

    # Scan circle definitions (name, radius_miles, fireball_visibility_km)
    CIRCLES = [
        ("inner-sky", 10, 50),
        ("regional", 50, 200),
        ("home-bases", 200, 800),
        ("extended", 500, 2000),
        ("new-days", 0, None),  # Global scope, no distance filter
    ]

    def __init__(
        self,
        primary_location: Optional[HomeBase] = None,
        home_bases: Optional[List[HomeBase]] = None,
        cneos_client: Optional[CNEOSClient] = None,
        cad_client: Optional[CADClient] = None,
    ):
        self.primary = primary_location or DEFAULT_HOME_BASES[0]
        self.home_bases = home_bases or DEFAULT_HOME_BASES
        self._cneos = cneos_client
        self._cad = cad_client
        self._owns_clients = cneos_client is None or cad_client is None
        self._shower_calendar = ShowerCalendar()
        self._last_scan: Optional[ScanResult] = None
        self._scan_count = 0

    async def _ensure_clients(self):
        """Lazily initialize API clients."""
        if self._cneos is None:
            self._cneos = CNEOSClient()
        if self._cad is None:
            self._cad = CADClient()

    async def close(self):
        """Clean up API clients."""
        if self._owns_clients:
            if self._cneos:
                await self._cneos.close()
            if self._cad:
                await self._cad.close()

    async def scan(self) -> ScanResult:
        """
        Perform a full hourly scan.

        Returns a ScanResult with events organized by Hopi circles,
        visibility from home bases, and upcoming event marks.
        """
        await self._ensure_clients()
        scan_time = datetime.utcnow()
        self._scan_count += 1

        logger.info(
            f"Hourly scan #{self._scan_count} from "
            f"{self.primary.name} ({self.primary.coordinates_str})"
        )

        # Fetch all data concurrently
        fireballs, approaches, active_showers, upcoming_showers = await asyncio.gather(
            self._fetch_fireballs(),
            self._fetch_approaches(),
            self._get_active_showers(),
            self._get_upcoming_showers(),
            return_exceptions=True,
        )

        # Handle errors gracefully
        if isinstance(fireballs, BaseException):
            logger.error(f"Fireball fetch failed: {fireballs}")
            fireballs = []
        if isinstance(approaches, BaseException):
            logger.error(f"Close approach fetch failed: {approaches}")
            approaches = []
        if isinstance(active_showers, BaseException):
            logger.error(f"Active shower check failed: {active_showers}")
            active_showers = []
        if isinstance(upcoming_showers, BaseException):
            logger.error(f"Upcoming shower check failed: {upcoming_showers}")
            upcoming_showers = []

        # Organize into circles
        circles = self._organize_into_circles(fireballs, approaches, active_showers)

        # Check visibility from home bases
        home_visibility = self._check_home_base_visibility(fireballs, approaches)

        # Build upcoming marks
        marks = self._build_upcoming_marks(upcoming_showers, approaches)

        # Generate scan prayer
        prayer = self._generate_scan_prayer(scan_time, circles, home_visibility, marks)

        result = ScanResult(
            scan_time=scan_time,
            primary_location=self.primary,
            circles=circles,
            home_base_visibility=home_visibility,
            upcoming_marks=marks,
            prayer=prayer,
        )

        self._last_scan = result
        logger.info(
            f"Scan complete: {result.total_events} events across "
            f"{len(circles)} circles"
        )

        return result

    async def _fetch_fireballs(self) -> List[Fireball]:
        """Fetch fireballs from the last 24 hours."""
        start = datetime.utcnow() - timedelta(hours=24)
        return await self._cneos.fetch_fireballs(
            start_date=start,
            end_date=datetime.utcnow()
        )

    async def _fetch_approaches(self) -> List[CloseApproach]:
        """Fetch close approaches for today and the next 7 days."""
        return await self._cad.fetch_close_approaches(
            date_min=datetime.utcnow(),
            date_max=datetime.utcnow() + timedelta(days=7),
            dist_max_au=0.05,
        )

    async def _get_active_showers(self) -> List[MeteorShower]:
        """Get currently active meteor showers."""
        return self._shower_calendar.get_active_showers()

    async def _get_upcoming_showers(self) -> List[MeteorShower]:
        """Get showers peaking within 90 days."""
        return self._shower_calendar.get_upcoming_showers(days=90)

    def _organize_into_circles(
        self,
        fireballs: List[Fireball],
        approaches: List[CloseApproach],
        active_showers: List[MeteorShower],
    ) -> List[CircleScanResult]:
        """
        Organize events into expanding Hopi circles from primary location.

        Each fireball is assigned to the innermost circle that contains it
        based on distance from the primary observation site.
        """
        circles = []

        for i, (name, radius_mi, vis_km) in enumerate(self.CIRCLES):
            circle = CircleScanResult(
                circle_number=i + 1,
                circle_name=name,
                radius_miles=radius_mi,
            )

            if i < 4:  # Distance-filtered circles
                vis_km_threshold = vis_km or 0
                for fb in fireballs:
                    if fb.latitude is None or fb.longitude is None:
                        continue
                    visible = is_visible_from(
                        self.primary.latitude, self.primary.longitude,
                        fb.latitude, fb.longitude,
                        event_alt_km=fb.altitude_km or 80.0,
                        min_elevation_deg=max(1, 90 - (i * 20)),
                    )
                    if visible:
                        # Check if it was already assigned to an inner circle
                        already_assigned = any(
                            fb in c.fireballs for c in circles
                        )
                        if not already_assigned:
                            circle.fireballs.append(fb)

            else:  # New Days circle — global scope
                # All unassigned fireballs go to outer circle
                assigned = set()
                for c in circles:
                    for fb in c.fireballs:
                        assigned.add(id(fb))
                for fb in fireballs:
                    if id(fb) not in assigned:
                        circle.fireballs.append(fb)

                # All close approaches go to New Days circle
                circle.close_approaches = list(approaches)

                # Active showers
                circle.active_showers = list(active_showers)

            # Add context notes
            if i == 0:
                if active_showers:
                    for shower in active_showers:
                        circle.notes.append(
                            f"Active shower: {shower.name} (ZHR {shower.zhr})"
                        )
                else:
                    circle.notes.append("No major showers active — sporadic watch")
            elif i == 2:
                circle.notes.append(
                    f"{len(self.home_bases)} home bases monitored"
                )

            circles.append(circle)

        return circles

    def _check_home_base_visibility(
        self,
        fireballs: List[Fireball],
        approaches: List[CloseApproach],
    ) -> Dict[str, List[str]]:
        """Check which events are visible from each home base."""
        visibility = {}

        for base in self.home_bases:
            visible_events = []

            for fb in fireballs:
                if fb.latitude is None or fb.longitude is None:
                    continue
                if is_visible_from(
                    base.latitude, base.longitude,
                    fb.latitude, fb.longitude,
                    event_alt_km=fb.altitude_km or 80.0,
                ):
                    visible_events.append(
                        f"Fireball {fb.coordinates_str} "
                        f"(mag ~{fb.magnitude_estimate:.0f})"
                        if fb.magnitude_estimate
                        else f"Fireball {fb.coordinates_str}"
                    )

            # Close approaches are visible globally (space objects)
            for ca in approaches:
                if ca.threat_level in ("alert", "watch"):
                    visible_events.append(ca.approach_summary)

            visibility[base.name] = visible_events

        return visibility

    def _build_upcoming_marks(
        self,
        upcoming_showers: List[MeteorShower],
        approaches: List[CloseApproach],
    ) -> List[str]:
        """Build list of upcoming notable dates/events."""
        marks = []

        # Upcoming showers
        for shower in upcoming_showers[:3]:
            days = shower.days_until_peak()
            marks.append(
                f"{shower.name} peak {shower.peak_start} "
                f"(ZHR {shower.zhr}, {days}d away)"
            )

        # Notable close approaches
        for ca in approaches:
            if ca.threat_level in ("alert", "watch"):
                marks.append(
                    f"NEO {ca.designation}: {ca.dist_lunar:.2f} LD on "
                    f"{ca.close_approach_date.strftime('%Y-%m-%d')} "
                    f"[{ca.threat_level}]"
                )

        return marks

    def _generate_scan_prayer(
        self,
        scan_time: datetime,
        circles: List[CircleScanResult],
        home_visibility: Dict[str, List[str]],
        marks: List[str],
    ) -> str:
        """Generate Lexicon-formatted scan prayer."""
        fmt = LexiconFormatter()
        lines = []

        # Opening
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {scan_time.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(
            f"presa-from: {self.primary.name} "
            f"({self.primary.coordinates_str})"
        )
        lines.append("")

        # Circle results
        for circle in circles:
            event_count = circle.event_count
            status = f"{event_count} events" if event_count > 0 else "clear"
            lines.append(
                f"circle-{circle.circle_number} ({circle.circle_name}): {status}"
            )

            for fb in circle.fireballs:
                mag_str = f"mag ~{fb.magnitude_estimate:.0f}" if fb.magnitude_estimate else "mag ?"
                lines.append(f"  fireball: {fb.coordinates_str} ({mag_str})")

            for ca in circle.close_approaches:
                lines.append(
                    f"  neo: {ca.designation} {ca.dist_lunar:.2f}LD "
                    f"[{ca.threat_level}]"
                )

            for shower in circle.active_showers:
                lines.append(
                    f"  shower: {shower.name} ZHR={shower.zhr}"
                )

            for note in circle.notes:
                lines.append(f"  note: {note}")

        # Home base visibility summary
        lines.append("")
        bases_with_events = sum(
            1 for events in home_visibility.values() if events
        )
        lines.append(
            f"home-bases: {bases_with_events}/{len(self.home_bases)} "
            f"with visible events"
        )

        # Upcoming marks
        if marks:
            lines.append("")
            lines.append("marks-ahead:")
            for mark in marks:
                lines.append(f"  {mark}")

        # Closing
        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")
        lines.append("velmu-sky.")
        lines.append(fmt.ALCHEMICAL_SYMBOL)

        return "\n".join(lines)

    @property
    def last_scan(self) -> Optional[ScanResult]:
        """Get the most recent scan result."""
        return self._last_scan

    @property
    def scan_count(self) -> int:
        """Total number of scans performed."""
        return self._scan_count
