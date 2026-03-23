"""
NIGHTWATCH Hourly Scanner
Structured sky patrol following the ordered search pattern:
    Starting Coords → Hopi Circles → Home Bases → New Days

Each scan cycle expands outward from the observatory origin,
checking data sources at each ring, then reviews home base
locations, and finally looks forward to upcoming events.

Produces structured scan logs for the event journal.
"""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .neo_client import SBDBCloseApproachClient, CloseApproach
from .hopi_circles import generate_hopi_circles, generate_waypoints_on_circle, haversine_miles, SearchPattern
from .shower_calendar import ShowerCalendar, get_next_major_shower
from .trajectory import is_visible_from

logger = logging.getLogger("NIGHTWATCH.HourlyScanner")


class ScanPhase(Enum):
    """Phases of the hourly scan pattern."""
    STARTING_COORDS = "starting_coords"
    HOPI_CIRCLES = "hopi_circles"
    HOME_BASES = "home_bases"
    NEW_DAYS = "new_days"


class CircleMark(Enum):
    """Mark for each scanned circle."""
    CLEAR = "CLEAR"
    EVENT_DETECTED = "EVENT_DETECTED"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
    ERROR = "ERROR"


@dataclass
class CircleScanResult:
    """Result of scanning one Hopi circle ring."""
    priority: int
    radius_miles: float
    mark: CircleMark
    fireballs_found: List[Fireball] = field(default_factory=list)
    ams_reports_found: List[AMSFireball] = field(default_factory=list)
    neos_in_range: List[CloseApproach] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


@dataclass
class HomeBaseScan:
    """Result of scanning a home base location."""
    name: str
    latitude: float
    longitude: float
    sky_quality_bortle: Optional[int]
    assessment: str
    events_visible: int = 0
    notes: List[str] = field(default_factory=list)


@dataclass
class NewDaysScan:
    """Forward-looking scan results."""
    upcoming_neos: List[CloseApproach] = field(default_factory=list)
    upcoming_phas: List[CloseApproach] = field(default_factory=list)
    next_shower_name: Optional[str] = None
    next_shower_days: Optional[int] = None
    sporadic_rate: float = 6.0  # background rate per hour
    notes: List[str] = field(default_factory=list)


@dataclass
class ScanResult:
    """Complete result of one hourly scan cycle."""
    scan_id: str
    timestamp: datetime
    origin_lat: float
    origin_lon: float
    phase_results: Dict[str, Any] = field(default_factory=dict)
    circle_results: List[CircleScanResult] = field(default_factory=list)
    home_base_results: List[HomeBaseScan] = field(default_factory=list)
    new_days: Optional[NewDaysScan] = None
    total_events_detected: int = 0
    scan_duration_seconds: float = 0.0

    def to_lexicon(self) -> str:
        """Format scan result as Lexicon prayer."""
        lines = [
            "nightwatch-scan-complete.",
            f"varek: {self.timestamp.strftime('%Y-%m-%d %H:%M UTC')}",
            "",
            f"circles-scanned: {len(self.circle_results)}",
            f"home-bases-checked: {len(self.home_base_results)}",
            f"events-detected: {self.total_events_detected}",
        ]

        if self.new_days:
            if self.new_days.upcoming_neos:
                lines.append(f"neos-approaching: {len(self.new_days.upcoming_neos)}")
            if self.new_days.next_shower_name:
                lines.append(
                    f"next-shower: {self.new_days.next_shower_name} "
                    f"({self.new_days.next_shower_days} days)"
                )

        lines.extend([
            "",
            "es-home-nightwatch.",
            "presa-when-called.",
            "velmu-sky.",
        ])
        return "\n".join(lines)

    def to_dict(self) -> dict:
        """Serialize scan result for JSON storage."""
        return {
            'scan_id': self.scan_id,
            'timestamp': self.timestamp.isoformat(),
            'origin': {'lat': self.origin_lat, 'lon': self.origin_lon},
            'circles': [
                {
                    'priority': c.priority,
                    'radius_miles': c.radius_miles,
                    'mark': c.mark.value,
                    'fireballs': len(c.fireballs_found),
                    'ams_reports': len(c.ams_reports_found),
                    'neos': len(c.neos_in_range),
                    'notes': c.notes,
                }
                for c in self.circle_results
            ],
            'home_bases': [
                {
                    'name': h.name,
                    'lat': h.latitude,
                    'lon': h.longitude,
                    'assessment': h.assessment,
                    'events_visible': h.events_visible,
                }
                for h in self.home_base_results
            ],
            'new_days': {
                'upcoming_neos': len(self.new_days.upcoming_neos) if self.new_days else 0,
                'upcoming_phas': len(self.new_days.upcoming_phas) if self.new_days else 0,
                'next_shower': self.new_days.next_shower_name if self.new_days else None,
                'notes': self.new_days.notes if self.new_days else [],
            },
            'total_events': self.total_events_detected,
            'duration_seconds': self.scan_duration_seconds,
        }


# Default home base locations
DEFAULT_HOME_BASES = [
    HomeBaseScan(
        name="Nevada Observatory",
        latitude=38.9,
        longitude=-117.4,
        sky_quality_bortle=2,
        assessment="primary",
    ),
    HomeBaseScan(
        name="Aliso Viejo",
        latitude=33.5676,
        longitude=-117.7256,
        sky_quality_bortle=7,
        assessment="development",
    ),
    HomeBaseScan(
        name="Astoria",
        latitude=46.1879,
        longitude=-123.8313,
        sky_quality_bortle=4,
        assessment="backup",
    ),
]


class HourlyScanner:
    """
    Executes the structured hourly scan pattern.

    The scan follows the ritual order:
    1. Starting Coords: Establish origin point
    2. Hopi Circles: Expand outward in concentric rings, checking each
    3. Home Bases: Check each known observation site
    4. New Days: Look forward to upcoming events

    Events are marked along outward-going circles.
    """

    def __init__(
        self,
        origin_lat: float = 38.9,
        origin_lon: float = -117.4,
        home_bases: Optional[List[HomeBaseScan]] = None,
        scan_log_dir: Optional[str] = None,
        cneos_client: Optional[CNEOSClient] = None,
        ams_client: Optional[AMSClient] = None,
        neo_client: Optional[SBDBCloseApproachClient] = None,
    ):
        self.origin_lat = origin_lat
        self.origin_lon = origin_lon
        self.home_bases = home_bases or [
            HomeBaseScan(
                name=h.name,
                latitude=h.latitude,
                longitude=h.longitude,
                sky_quality_bortle=h.sky_quality_bortle,
                assessment=h.assessment,
            )
            for h in DEFAULT_HOME_BASES
        ]
        self.scan_log_dir = scan_log_dir

        # API clients (created lazily if not provided)
        self._cneos = cneos_client
        self._ams = ams_client
        self._neo = neo_client
        self._owns_clients = cneos_client is None

        # Scan state
        self._shower_calendar = ShowerCalendar()
        self._scan_count = 0

    async def _ensure_clients(self):
        """Create API clients if not provided."""
        if self._cneos is None:
            self._cneos = CNEOSClient()
        if self._ams is None:
            self._ams = AMSClient()
        if self._neo is None:
            self._neo = SBDBCloseApproachClient()

    async def close(self):
        """Close owned API clients."""
        if self._owns_clients:
            if self._cneos:
                await self._cneos.close()
            if self._ams:
                await self._ams.close()
            if self._neo:
                await self._neo.close()

    async def run_scan(self) -> ScanResult:
        """
        Execute one complete hourly scan cycle.

        Returns:
            ScanResult with all findings
        """
        start_time = datetime.utcnow()
        self._scan_count += 1
        scan_id = f"scan_{start_time.strftime('%Y%m%d_%H%M%S')}_{self._scan_count}"

        logger.info(f"Starting hourly scan {scan_id}")

        await self._ensure_clients()

        result = ScanResult(
            scan_id=scan_id,
            timestamp=start_time,
            origin_lat=self.origin_lat,
            origin_lon=self.origin_lon,
        )

        # Fetch data once, then scan against it
        fireballs, ams_reports, neos = await self._fetch_all_data()

        # Phase 1: Starting Coords
        result.phase_results['starting_coords'] = {
            'lat': self.origin_lat,
            'lon': self.origin_lon,
            'timestamp': start_time.isoformat(),
        }

        # Phase 2: Hopi Circles — expand outward
        search_pattern = generate_hopi_circles(
            self.origin_lat, self.origin_lon,
            initial_radius_miles=10.0,
            expansion_factor=2.0,
            max_radius_miles=160.0,
            num_circles=5,
        )

        for circle in search_pattern.circles:
            circle_result = self._scan_circle(
                circle.priority,
                circle.radius_miles,
                fireballs,
                ams_reports,
            )
            result.circle_results.append(circle_result)

        # Phase 3: Home Bases
        for base in self.home_bases:
            base_result = self._scan_home_base(base, fireballs, ams_reports)
            result.home_base_results.append(base_result)

        # Phase 4: New Days — forward looking
        result.new_days = await self._scan_new_days(neos)

        # Tally events
        result.total_events_detected = sum(
            len(c.fireballs_found) + len(c.ams_reports_found)
            for c in result.circle_results
        )

        result.scan_duration_seconds = (datetime.utcnow() - start_time).total_seconds()

        logger.info(
            f"Scan {scan_id} complete: "
            f"{result.total_events_detected} events, "
            f"{len(neos)} NEOs tracked, "
            f"{result.scan_duration_seconds:.1f}s"
        )

        # Persist scan log
        if self.scan_log_dir:
            self._save_scan_log(result)

        return result

    async def _fetch_all_data(self):
        """Fetch all data sources concurrently."""
        fireball_task = self._fetch_fireballs()
        ams_task = self._fetch_ams_reports()
        neo_task = self._fetch_neos()

        fireballs, ams_reports, neos = await asyncio.gather(
            fireball_task, ams_task, neo_task,
            return_exceptions=True,
        )

        # Handle exceptions gracefully
        if isinstance(fireballs, Exception):
            logger.error(f"Fireball fetch failed: {fireballs}")
            fireballs = []
        if isinstance(ams_reports, Exception):
            logger.error(f"AMS fetch failed: {ams_reports}")
            ams_reports = []
        if isinstance(neos, Exception):
            logger.error(f"NEO fetch failed: {neos}")
            neos = []

        return fireballs, ams_reports, neos

    async def _fetch_fireballs(self) -> List[Fireball]:
        """Fetch recent fireballs from CNEOS."""
        return await self._cneos.fetch_fireballs(
            start_date=datetime.utcnow() - timedelta(days=1),
            end_date=datetime.utcnow(),
        )

    async def _fetch_ams_reports(self) -> List[AMSFireball]:
        """Fetch recent AMS fireball reports."""
        return await self._ams.fetch_fireballs(
            start_date=datetime.utcnow() - timedelta(days=1),
            end_date=datetime.utcnow(),
            min_reports=1,
        )

    async def _fetch_neos(self) -> List[CloseApproach]:
        """Fetch upcoming NEO close approaches."""
        return await self._neo.fetch_close_approaches(
            date_max=datetime.utcnow() + timedelta(days=7),
            dist_max_ld=20.0,
        )

    def _scan_circle(
        self,
        priority: int,
        radius_miles: float,
        fireballs: List[Fireball],
        ams_reports: List[AMSFireball],
    ) -> CircleScanResult:
        """
        Scan one Hopi circle ring for events.

        Check each fireball and AMS report to see if it falls
        within this circle's radius from the origin.
        """
        result = CircleScanResult(
            priority=priority,
            radius_miles=radius_miles,
            mark=CircleMark.CLEAR,
        )

        # Inner radius is the previous circle (or 0 for first)
        inner_radius = radius_miles / 2.0 if priority > 1 else 0.0

        # Check fireballs
        for fb in fireballs:
            if fb.latitude is None or fb.longitude is None:
                continue
            dist = haversine_miles(
                self.origin_lat, self.origin_lon,
                fb.latitude, fb.longitude,
            )
            if inner_radius <= dist <= radius_miles:
                result.fireballs_found.append(fb)
                result.mark = CircleMark.EVENT_DETECTED
                result.notes.append(
                    f"CNEOS fireball at {fb.coordinates_str} "
                    f"({dist:.0f}mi from origin)"
                )

        # Check AMS reports
        for report in ams_reports:
            if report.latitude is None or report.longitude is None:
                continue
            dist = haversine_miles(
                self.origin_lat, self.origin_lon,
                report.latitude, report.longitude,
            )
            if inner_radius <= dist <= radius_miles:
                result.ams_reports_found.append(report)
                result.mark = CircleMark.EVENT_DETECTED
                result.notes.append(
                    f"AMS report #{report.event_id} at {report.coordinates_str} "
                    f"({dist:.0f}mi, {report.num_reports} observers)"
                )

        return result

    def _scan_home_base(
        self,
        base: HomeBaseScan,
        fireballs: List[Fireball],
        ams_reports: List[AMSFireball],
    ) -> HomeBaseScan:
        """Check what events would be visible from a home base."""
        events_visible = 0

        for fb in fireballs:
            if fb.latitude is None or fb.longitude is None:
                continue
            if is_visible_from(
                base.latitude, base.longitude,
                fb.latitude, fb.longitude,
                event_alt_km=80.0,
            ):
                events_visible += 1

        for report in ams_reports:
            if report.latitude is None or report.longitude is None:
                continue
            if is_visible_from(
                base.latitude, base.longitude,
                report.latitude, report.longitude,
                event_alt_km=80.0,
            ):
                events_visible += 1

        return HomeBaseScan(
            name=base.name,
            latitude=base.latitude,
            longitude=base.longitude,
            sky_quality_bortle=base.sky_quality_bortle,
            assessment=base.assessment,
            events_visible=events_visible,
            notes=base.notes.copy(),
        )

    async def _scan_new_days(self, neos: List[CloseApproach]) -> NewDaysScan:
        """Look forward to upcoming events."""
        scan = NewDaysScan()

        # NEO close approaches
        scan.upcoming_neos = neos

        # Filter for PHAs
        scan.upcoming_phas = [n for n in neos if n.is_pha]

        # Next meteor shower
        next_shower = get_next_major_shower()
        if next_shower:
            scan.next_shower_name = next_shower.name
            scan.next_shower_days = next_shower.days_until_peak()

        # Active showers
        active = self._shower_calendar.get_active_showers()
        if active:
            scan.notes.append(
                f"Active shower: {active[0].name} (ZHR {active[0].zhr}/hr)"
            )
            scan.sporadic_rate += active[0].zhr
        else:
            scan.notes.append("No active showers — sporadic background only")

        # Notable NEOs
        notable = [n for n in neos if n.is_notable]
        if notable:
            for n in notable[:3]:
                scan.notes.append(f"Notable NEO: {n.approach_summary}")

        return scan

    def _save_scan_log(self, result: ScanResult):
        """Persist scan result to JSON log file."""
        log_dir = Path(self.scan_log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)

        date_str = result.timestamp.strftime('%Y-%m-%d')
        log_file = log_dir / f"{date_str}_scans.jsonl"

        with open(log_file, 'a') as f:
            json.dump(result.to_dict(), f)
            f.write('\n')

        logger.debug(f"Scan log saved to {log_file}")


async def run_single_scan(
    origin_lat: float = 38.9,
    origin_lon: float = -117.4,
    log_dir: Optional[str] = None,
) -> ScanResult:
    """Convenience function to run a single scan cycle."""
    scanner = HourlyScanner(
        origin_lat=origin_lat,
        origin_lon=origin_lon,
        scan_log_dir=log_dir,
    )
    try:
        return await scanner.run_scan()
    finally:
        await scanner.close()
