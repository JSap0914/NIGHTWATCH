"""
NIGHTWATCH Hourly Scan Orchestrator
Combines all data sources into a single hourly heartbeat report.

Scan pattern follows the Hopi circles methodology:
1. Starting coords (home base position)
2. Hopi circles (expanding search rings from each base)
3. Home bases (all configured observation sites)
4. New days (upcoming events in the next observation windows)

Each scan marks events along outward-going circles from each base.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, List, Tuple

from .fireball_client import CNEOSClient, Fireball
from .neo_client import NEOCloseApproachClient, CloseApproach
from .shower_calendar import ShowerCalendar, MeteorShower
from .hopi_circles import generate_hopi_circles, SearchPattern, haversine_miles
from .trajectory import is_visible_from, get_visibility_radius_km

logger = logging.getLogger("NIGHTWATCH.HourlyScan")


@dataclass
class ObservationBase:
    """A NIGHTWATCH observation site."""
    name: str
    latitude: float
    longitude: float
    elevation_m: float = 0.0
    timezone: str = "UTC"

    @property
    def coords_str(self) -> str:
        lat_dir = "N" if self.latitude >= 0 else "S"
        lon_dir = "W" if self.longitude < 0 else "E"
        return f"{abs(self.latitude):.1f}{lat_dir} {abs(self.longitude):.1f}{lon_dir}"


# Default NIGHTWATCH observation bases
DEFAULT_BASES = [
    ObservationBase("Nevada", 39.5, -117.0, 1400, "America/Los_Angeles"),
    ObservationBase("Astoria", 46.1879, -123.8313, 10, "America/Los_Angeles"),
    ObservationBase("Aliso Viejo", 33.5676, -117.7256, 130, "America/Los_Angeles"),
]


@dataclass
class CircleEvent:
    """An event detected within a specific Hopi circle from a base."""
    base_name: str
    circle_priority: int       # 1 = innermost
    circle_radius_miles: float
    event_type: str            # "fireball", "neo_approach", "shower_active"
    event_summary: str
    distance_from_base_miles: Optional[float] = None
    threat_score: float = 0.0


@dataclass
class HourlyScanResult:
    """Complete result of an hourly scan."""
    scan_time: datetime
    scan_id: str

    # Events by category
    fireballs: List[Fireball] = field(default_factory=list)
    neo_approaches: List[CloseApproach] = field(default_factory=list)
    active_showers: List[MeteorShower] = field(default_factory=list)
    upcoming_showers: List[MeteorShower] = field(default_factory=list)

    # Events mapped to circles per base
    circle_events: List[CircleEvent] = field(default_factory=list)

    # Summary
    total_events: int = 0
    max_threat_score: float = 0.0
    alert_level: str = "quiet"  # quiet, watching, alert, urgent

    def to_lexicon(self) -> str:
        """Format scan result as Lexicon prayer."""
        lines = []
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"scan-id: {self.scan_id}")
        lines.append(f"alert-level: {self.alert_level}")
        lines.append("")

        # Active showers
        if self.active_showers:
            for shower in self.active_showers:
                lines.append(f"shower-active: {shower.name} (ZHR {shower.zhr})")
        elif self.upcoming_showers:
            next_s = self.upcoming_showers[0]
            days = next_s.days_until_peak()
            lines.append(f"next-shower: {next_s.name} in {days} days")
        else:
            lines.append("showers: ne-active")

        # NEO approaches
        if self.neo_approaches:
            lines.append("")
            lines.append(f"neo-approaches: {len(self.neo_approaches)}")
            for neo in self.neo_approaches[:5]:
                lines.append(f"  {neo.to_lexicon()}")
        else:
            lines.append("neo-approaches: ne")

        # Fireballs
        if self.fireballs:
            lines.append("")
            lines.append(f"fireballs-detected: {len(self.fireballs)}")
            for fb in self.fireballs[:5]:
                lines.append(f"  luminara-flash: {fb.coordinates_str}")
        else:
            lines.append("fireballs: ne-detected")

        # Circle events summary
        if self.circle_events:
            lines.append("")
            lines.append("circle-mapping:")
            for ce in self.circle_events[:10]:
                lines.append(
                    f"  {ce.base_name} circle-{ce.circle_priority} "
                    f"({ce.circle_radius_miles:.0f}mi): "
                    f"{ce.event_type} - {ce.event_summary}"
                )

        lines.append("")
        lines.append(f"total-events: {self.total_events}")
        lines.append("es-home-nightwatch.")
        lines.append("presa-scan-complete.")

        return "\n".join(lines)


class HourlyScanRunner:
    """
    Orchestrates hourly scans across all data sources and observation bases.

    Scan pattern:
    1. Starting coords: Begin from primary base
    2. Hopi circles: Generate expanding search rings
    3. Home bases: Check visibility from each base
    4. New days: Look ahead for upcoming events
    """

    def __init__(
        self,
        bases: Optional[List[ObservationBase]] = None,
        cneos_enabled: bool = True,
        neo_enabled: bool = True,
        circle_radii_miles: Optional[List[float]] = None,
    ):
        self.bases = bases or DEFAULT_BASES
        self._cneos = CNEOSClient() if cneos_enabled else None
        self._neo = NEOCloseApproachClient() if neo_enabled else None
        self._shower_calendar = ShowerCalendar()

        # Default expanding circle radii (miles from each base)
        self.circle_radii = circle_radii_miles or [50, 150, 500, 1500, 5000]

        self._scan_count = 0

    async def close(self):
        """Clean up resources."""
        if self._cneos:
            await self._cneos.close()
        if self._neo:
            await self._neo.close()

    async def run_scan(self) -> HourlyScanResult:
        """
        Execute a full hourly scan.

        Returns:
            HourlyScanResult with all findings mapped to circles.
        """
        self._scan_count += 1
        scan_time = datetime.utcnow()
        scan_id = f"scan-{scan_time.strftime('%Y%m%d%H%M')}-{self._scan_count}"

        logger.info(f"Starting hourly scan: {scan_id}")

        result = HourlyScanResult(
            scan_time=scan_time,
            scan_id=scan_id,
        )

        # Parallel data fetching
        tasks = []
        if self._cneos:
            tasks.append(self._fetch_fireballs())
        if self._neo:
            tasks.append(self._fetch_neo_approaches())

        fetched = await asyncio.gather(*tasks, return_exceptions=True)

        idx = 0
        if self._cneos:
            if isinstance(fetched[idx], list):
                result.fireballs = fetched[idx]
            else:
                logger.error(f"Fireball fetch error: {fetched[idx]}")
            idx += 1
        if self._neo:
            if isinstance(fetched[idx], list):
                result.neo_approaches = fetched[idx]
            else:
                logger.error(f"NEO fetch error: {fetched[idx]}")

        # Shower data (no network needed)
        result.active_showers = self._shower_calendar.get_active_showers()
        result.upcoming_showers = self._shower_calendar.get_upcoming_showers(days=60)

        # Map events to Hopi circles for each base
        result.circle_events = self._map_events_to_circles(result)

        # Calculate totals
        result.total_events = (
            len(result.fireballs) +
            len(result.neo_approaches) +
            len(result.active_showers)
        )

        # Determine alert level
        result.max_threat_score = max(
            (neo.threat_score for neo in result.neo_approaches),
            default=0.0
        )
        result.alert_level = self._determine_alert_level(result)

        logger.info(
            f"Scan {scan_id} complete: {result.total_events} events, "
            f"alert={result.alert_level}"
        )

        return result

    async def _fetch_fireballs(self) -> List[Fireball]:
        """Fetch recent fireballs from CNEOS."""
        return await self._cneos.fetch_fireballs(
            start_date=datetime.utcnow() - timedelta(days=1),
            end_date=datetime.utcnow(),
            limit=20
        )

    async def _fetch_neo_approaches(self) -> List[CloseApproach]:
        """Fetch NEO approaches via hourly scan method."""
        return await self._neo.fetch_hourly_scan()

    def _map_events_to_circles(
        self, result: HourlyScanResult
    ) -> List[CircleEvent]:
        """
        Map all events to Hopi circles around each observation base.

        For each base, generate expanding circles and check which events
        fall within each ring. This creates the outward-going circle
        mapping pattern.
        """
        circle_events = []

        for base in self.bases:
            # Map fireballs to circles by distance
            for fb in result.fireballs:
                if fb.latitude is None or fb.longitude is None:
                    continue

                dist = haversine_miles(
                    base.latitude, base.longitude,
                    fb.latitude, fb.longitude
                )

                circle_pri = self._distance_to_circle_priority(dist)
                if circle_pri is not None:
                    circle_events.append(CircleEvent(
                        base_name=base.name,
                        circle_priority=circle_pri,
                        circle_radius_miles=self.circle_radii[circle_pri - 1],
                        event_type="fireball",
                        event_summary=f"{fb.coordinates_str} mag~{fb.magnitude_estimate or '?'}",
                        distance_from_base_miles=dist,
                    ))

            # Map NEO approaches (all bases can see NEOs, but relevance varies)
            for neo in result.neo_approaches:
                # NEOs are space-wide events, map to outermost circles
                # unless very close (could become a visible fireball)
                if neo.is_very_close:
                    circle_pri = 1  # Innermost - imminent!
                elif neo.dist_lunar < 5:
                    circle_pri = 2
                elif neo.dist_lunar < 10:
                    circle_pri = 3
                else:
                    circle_pri = len(self.circle_radii)

                circle_events.append(CircleEvent(
                    base_name=base.name,
                    circle_priority=circle_pri,
                    circle_radius_miles=self.circle_radii[min(circle_pri - 1, len(self.circle_radii) - 1)],
                    event_type="neo_approach",
                    event_summary=neo.coordinates_str,
                    threat_score=neo.threat_score,
                ))

            # Map active showers (visible from base?)
            for shower in result.active_showers:
                # Showers are visible from all bases in the hemisphere
                circle_events.append(CircleEvent(
                    base_name=base.name,
                    circle_priority=1,  # Showers are overhead
                    circle_radius_miles=self.circle_radii[0],
                    event_type="shower_active",
                    event_summary=f"{shower.name} ZHR={shower.zhr}",
                ))

        return circle_events

    def _distance_to_circle_priority(self, distance_miles: float) -> Optional[int]:
        """Map a distance to a circle priority (1 = innermost)."""
        for i, radius in enumerate(self.circle_radii):
            if distance_miles <= radius:
                return i + 1
        return None  # Beyond all circles

    def _determine_alert_level(self, result: HourlyScanResult) -> str:
        """Determine overall alert level from scan results."""
        # Urgent: very close NEO or very bright fireball nearby
        if any(neo.is_very_close for neo in result.neo_approaches):
            return "urgent"

        if any(
            fb.magnitude_estimate is not None and fb.magnitude_estimate < -10
            for fb in result.fireballs
        ):
            return "urgent"

        # Alert: notable NEO approaches or bright fireballs
        if any(neo.is_notable for neo in result.neo_approaches):
            return "alert"

        if result.fireballs:
            return "alert"

        # Watching: active showers or upcoming events
        if result.active_showers:
            return "watching"

        if result.upcoming_showers:
            next_days = result.upcoming_showers[0].days_until_peak()
            if next_days <= 7:
                return "watching"

        return "quiet"


async def run_hourly_scan(
    bases: Optional[List[ObservationBase]] = None,
) -> HourlyScanResult:
    """Convenience function to run a single hourly scan."""
    runner = HourlyScanRunner(bases=bases)
    try:
        return await runner.run_scan()
    finally:
        await runner.close()
