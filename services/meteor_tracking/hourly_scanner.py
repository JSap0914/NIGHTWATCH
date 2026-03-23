"""
NIGHTWATCH Hourly Event Scanner
Structured scanning following the ritual pattern:
  starting coords → hopi circles → home bases → new days

This is the heartbeat of NIGHTWATCH meteor awareness.
Each hour, expand outward from home, mark what's moving,
trace what fell, and look forward.

Usage:
    scanner = HourlyScanner(config)
    report = await scanner.run_scan()
    print(report.to_prayer())
"""

import asyncio
import logging
from datetime import datetime, timedelta, date
from typing import Optional, List, Tuple

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .neo_client import NEOClient, CloseApproach
from .trajectory import (
    calculate_trajectory,
    estimate_trajectory_from_single_point,
    is_visible_from,
    TrajectoryResult,
)
from .hopi_circles import generate_hopi_circles, SearchPattern
from .shower_calendar import ShowerCalendar, get_next_major_shower
from .scan_report import (
    ScanReport,
    ScanReportStore,
    HomeBase,
    NewDayEntry,
    TracedEvent,
)
from .lexicon_prayers import generate_prayer_of_finding

logger = logging.getLogger("NIGHTWATCH.HourlyScanner")


class ScannerConfig:
    """Configuration for the hourly scanner."""

    def __init__(
        self,
        home_latitude: float = 39.5,
        home_longitude: float = -117.0,
        home_name: str = "Nevada",
        # Scanning parameters
        fireball_lookback_days: int = 7,
        neo_lookahead_days: int = 7,
        neo_lookback_days: int = 2,
        neo_dist_max_au: float = 0.05,
        # Hopi circles parameters
        hopi_initial_radius_miles: float = 10.0,
        hopi_expansion_factor: float = 2.0,
        hopi_max_radius_miles: float = 80.0,
        hopi_num_circles: int = 4,
        # Thresholds
        fireball_magnitude_threshold: float = -4.0,
        trace_magnitude_threshold: float = -8.0,  # Only trace very bright ones
        neo_close_threshold_ld: float = 5.0,  # Highlight approaches < 5 LD
        # Storage
        report_dir: str = "data/scan_reports",
        # API toggles
        cneos_enabled: bool = True,
        ams_enabled: bool = True,
        neo_enabled: bool = True,
    ):
        self.home_latitude = home_latitude
        self.home_longitude = home_longitude
        self.home_name = home_name
        self.fireball_lookback_days = fireball_lookback_days
        self.neo_lookahead_days = neo_lookahead_days
        self.neo_lookback_days = neo_lookback_days
        self.neo_dist_max_au = neo_dist_max_au
        self.hopi_initial_radius_miles = hopi_initial_radius_miles
        self.hopi_expansion_factor = hopi_expansion_factor
        self.hopi_max_radius_miles = hopi_max_radius_miles
        self.hopi_num_circles = hopi_num_circles
        self.fireball_magnitude_threshold = fireball_magnitude_threshold
        self.trace_magnitude_threshold = trace_magnitude_threshold
        self.neo_close_threshold_ld = neo_close_threshold_ld
        self.report_dir = report_dir
        self.cneos_enabled = cneos_enabled
        self.ams_enabled = ams_enabled
        self.neo_enabled = neo_enabled


class HourlyScanner:
    """
    NIGHTWATCH hourly event scanner.

    Performs structured scans following the ritual pattern:

    1. STARTING COORDS — Begin from observatory home
    2. GATHER — Fetch fireballs (CNEOS + AMS) and NEO approaches
    3. HOPI CIRCLES — Trace significant events with expanding search patterns
    4. HOME BASES — Mark active monitoring points
    5. NEW DAYS — Look forward to upcoming events

    The scan produces a ScanReport that can be:
    - Rendered as a Lexicon prayer
    - Persisted to JSON for history
    - Fed into the alert system
    """

    def __init__(self, config: Optional[ScannerConfig] = None):
        self.config = config or ScannerConfig()
        self._store = ScanReportStore(self.config.report_dir)

        # Clients initialized lazily
        self._cneos: Optional[CNEOSClient] = None
        self._ams: Optional[AMSClient] = None
        self._neo: Optional[NEOClient] = None
        self._shower_calendar = ShowerCalendar()

        # State tracking across scans
        self._known_fireball_ids: set = set()
        self._known_approach_ids: set = set()
        self._scan_count: int = 0

    async def _ensure_clients(self):
        """Lazily initialize API clients."""
        if self.config.cneos_enabled and self._cneos is None:
            self._cneos = CNEOSClient()
        if self.config.ams_enabled and self._ams is None:
            self._ams = AMSClient()
        if self.config.neo_enabled and self._neo is None:
            self._neo = NEOClient()

    async def close(self):
        """Clean up API clients."""
        if self._cneos:
            await self._cneos.close()
        if self._ams:
            await self._ams.close()
        if self._neo:
            await self._neo.close()

    async def run_scan(self, sky_conditions: str = "monitoring") -> ScanReport:
        """
        Run a complete hourly scan.

        Returns:
            ScanReport with all findings
        """
        await self._ensure_clients()
        self._scan_count += 1
        now = datetime.utcnow()

        scan_id = f"scan_{now.strftime('%Y%m%d_%H%M%S')}_{self._scan_count}"
        logger.info(f"Starting hourly scan: {scan_id}")

        # === STEP 1: STARTING COORDS ===
        report = ScanReport(
            scan_id=scan_id,
            timestamp=now,
            scan_type='hourly',
            home_latitude=self.config.home_latitude,
            home_longitude=self.config.home_longitude,
            home_name=self.config.home_name,
            sky_conditions=sky_conditions,
        )

        # Always add observatory as home base
        report.home_bases.append(HomeBase(
            name=self.config.home_name,
            latitude=self.config.home_latitude,
            longitude=self.config.home_longitude,
            role='observatory',
            status='CLEAR',
        ))

        # === STEP 2: GATHER (parallel API calls) ===
        fireballs, close_approaches = await self._gather_events(now)
        report.fireballs = fireballs
        report.close_approaches = close_approaches

        # === STEP 3: HOPI CIRCLES — trace significant events ===
        traced = self._trace_significant_events(fireballs, close_approaches)
        report.traced_events = traced

        # Add home bases for traced events
        for te in traced:
            if te.starting_coords:
                report.home_bases.append(HomeBase(
                    name=te.description[:40],
                    latitude=te.starting_coords[0],
                    longitude=te.starting_coords[1],
                    role='meteorite_fall' if te.meteorites_confirmed else 'fireball_zone',
                    status='ACTIVE_TRACE' if te.meteorites_confirmed else 'MONITORING',
                    event_ref=te.event_id,
                ))

        # === STEP 4: HOME BASES — already populated above ===

        # === STEP 5: NEW DAYS — forward watch ===
        report.new_days = self._build_new_days(now, close_approaches)

        # Space weather placeholder (would integrate with NOAA API)
        report.geomagnetic_status = None
        report.aurora_forecast = None

        # Compute summary
        report.compute_summary()

        # Persist
        try:
            self._store.save(report)
        except Exception as e:
            logger.warning(f"Could not save scan report: {e}")

        # Track known events
        for fb in fireballs:
            self._known_fireball_ids.add(fb.fireball_id)
        for ca in close_approaches:
            self._known_approach_ids.add(ca.approach_id)

        logger.info(
            f"Scan complete: {scan_id} — "
            f"{len(fireballs)} fireballs, {len(close_approaches)} approaches, "
            f"{len(traced)} traced"
        )

        return report

    async def _gather_events(
        self, now: datetime
    ) -> Tuple[List[Fireball], List[CloseApproach]]:
        """Gather events from all sources in parallel."""
        tasks = []

        # Fireball lookback
        if self._cneos:
            tasks.append(self._fetch_cneos_fireballs(now))
        else:
            tasks.append(self._empty_fireballs())

        # NEO approaches (lookback + lookahead)
        if self._neo:
            tasks.append(self._fetch_neo_approaches(now))
        else:
            tasks.append(self._empty_approaches())

        results = await asyncio.gather(*tasks, return_exceptions=True)

        fireballs = []
        approaches = []

        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"Gather task {i} failed: {result}")
                continue
            if i == 0:
                fireballs = result
            elif i == 1:
                approaches = result

        return fireballs, approaches

    async def _fetch_cneos_fireballs(self, now: datetime) -> List[Fireball]:
        """Fetch fireballs from CNEOS."""
        start = now - timedelta(days=self.config.fireball_lookback_days)
        return await self._cneos.fetch_fireballs(start_date=start, end_date=now)

    async def _fetch_neo_approaches(self, now: datetime) -> List[CloseApproach]:
        """Fetch NEO close approaches (recent + upcoming)."""
        # Look back and forward
        start = now - timedelta(days=self.config.neo_lookback_days)
        end = now + timedelta(days=self.config.neo_lookahead_days)
        return await self._neo.fetch_close_approaches(
            start_date=start,
            end_date=end,
            dist_max_au=self.config.neo_dist_max_au,
        )

    @staticmethod
    async def _empty_fireballs() -> List[Fireball]:
        return []

    @staticmethod
    async def _empty_approaches() -> List[CloseApproach]:
        return []

    def _trace_significant_events(
        self,
        fireballs: List[Fireball],
        close_approaches: List[CloseApproach],
    ) -> List[TracedEvent]:
        """
        Trace significant events with hopi circles.

        Only traces fireballs bright enough to potentially produce debris
        or NEO approaches that are very close.
        """
        traced = []

        # Trace bright fireballs
        for fb in fireballs:
            if fb.latitude is None or fb.longitude is None:
                continue

            mag = fb.magnitude_estimate
            if mag is not None and mag > self.config.trace_magnitude_threshold:
                continue  # Not bright enough to trace

            # Calculate trajectory
            trajectory = estimate_trajectory_from_single_point(
                fb.latitude, fb.longitude, fb.velocity_km_s
            )

            # Generate hopi circles centered on fireball location
            search_pattern = generate_hopi_circles(
                center_lat=fb.latitude,
                center_lon=fb.longitude,
                initial_radius_miles=self.config.hopi_initial_radius_miles,
                expansion_factor=self.config.hopi_expansion_factor,
                max_radius_miles=self.config.hopi_max_radius_miles,
                num_circles=self.config.hopi_num_circles,
            )

            te = TracedEvent(
                event_id=fb.fireball_id,
                event_type='fireball',
                timestamp=fb.date,
                description=f"Fireball at {fb.coordinates_str}",
                starting_coords=(fb.latitude, fb.longitude),
                entry_vector=trajectory.vector_trace_str if trajectory else None,
                search_pattern=search_pattern,
                trajectory=trajectory,
                meteorites_confirmed=False,
                notes=[
                    f"magnitude ~{mag:.0f}" if mag else "magnitude unknown",
                    f"velocity {fb.velocity_km_s:.1f} km/s" if fb.velocity_km_s else "velocity unknown",
                ],
            )
            traced.append(te)

        # Trace very close NEO approaches
        for ca in close_approaches:
            if ca.distance_ld > self.config.neo_close_threshold_ld:
                continue

            te = TracedEvent(
                event_id=ca.approach_id,
                event_type='neo_approach',
                timestamp=ca.close_approach_date,
                description=f"NEO {ca.designation} at {ca.coordinates_str}",
                starting_coords=None,  # NEOs don't have ground coords
                entry_vector=None,
                search_pattern=None,  # No ground search for fly-bys
                trajectory=None,
                meteorites_confirmed=False,
                notes=[
                    f"{ca.size_category}",
                    f"{ca.velocity_km_s:.1f} km/s",
                    f"threat: {ca.threat_level}",
                ],
            )
            traced.append(te)

        return traced

    def _build_new_days(
        self,
        now: datetime,
        close_approaches: List[CloseApproach],
    ) -> List[NewDayEntry]:
        """Build forward-looking watch entries."""
        new_days = []

        # Upcoming NEO approaches
        for ca in close_approaches:
            if ca.close_approach_date > now:
                priority = 'high' if ca.distance_ld < 2.0 else 'medium' if ca.distance_ld < 10.0 else 'low'
                new_days.append(NewDayEntry(
                    date=ca.close_approach_date.date(),
                    description=f"NEO {ca.designation} approach at {ca.distance_ld:.1f} LD ({ca.size_category})",
                    priority=priority,
                    category='neo',
                ))

        # Next meteor shower
        next_shower = get_next_major_shower()
        if next_shower:
            days_until = next_shower.days_until_peak()
            if 0 < days_until <= 60:
                new_days.append(NewDayEntry(
                    date=next_shower.peak_start,
                    description=f"{next_shower.name} peak (ZHR {next_shower.zhr}/hr, parent: {next_shower.parent_body})",
                    priority='high' if days_until <= 7 else 'medium',
                    category='shower',
                ))

        # Active showers
        active_showers = self._shower_calendar.get_active_showers()
        for shower in active_showers:
            new_days.append(NewDayEntry(
                date=date.today(),
                description=f"{shower.name} ACTIVE NOW (ZHR {shower.zhr}/hr)",
                priority='high',
                category='shower',
            ))

        # Sort by date then priority
        priority_order = {'high': 0, 'medium': 1, 'low': 2}
        new_days.sort(key=lambda nd: (nd.date, priority_order.get(nd.priority, 3)))

        return new_days

    def get_new_events(self, report: ScanReport) -> Tuple[List[Fireball], List[CloseApproach]]:
        """
        Get events from a report that weren't in previous scans.
        Useful for triggering alerts only on new findings.
        """
        new_fireballs = [
            fb for fb in report.fireballs
            if fb.fireball_id not in self._known_fireball_ids
        ]
        new_approaches = [
            ca for ca in report.close_approaches
            if ca.approach_id not in self._known_approach_ids
        ]
        return new_fireballs, new_approaches

    def get_store(self) -> ScanReportStore:
        """Get the report store for external access."""
        return self._store


async def run_hourly_scan(
    home_lat: float = 39.5,
    home_lon: float = -117.0,
    home_name: str = "Nevada",
    sky_conditions: str = "monitoring",
) -> ScanReport:
    """
    Convenience function for running a single hourly scan.

    Returns:
        ScanReport with all findings
    """
    config = ScannerConfig(
        home_latitude=home_lat,
        home_longitude=home_lon,
        home_name=home_name,
    )
    scanner = HourlyScanner(config)
    try:
        return await scanner.run_scan(sky_conditions=sky_conditions)
    finally:
        await scanner.close()
