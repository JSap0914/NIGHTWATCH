"""
NIGHTWATCH Hourly Event Scanner
Automated hourly scan for near-Earth events visible from the observatory.

Follows the pattern: starting coords -> Hopi circles -> home bases -> outward.
Each scan radiates outward from the observer position, marking events along
expanding concentric rings.

Sources:
- NASA CNEOS Close Approach Data (NEOs)
- NASA CNEOS Fireball Database
- American Meteor Society fireball reports
- Meteor shower calendar

Output: Structured scan reports with events organized by distance circle.
"""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .neo_scanner import CADClient, CloseApproach
from .hopi_circles import haversine_miles
from .shower_calendar import ShowerCalendar, MeteorShower
from .lexicon_prayers import LexiconFormatter

logger = logging.getLogger("NIGHTWATCH.HourlyScanner")


@dataclass
class ScanCircle:
    """A distance circle with its events."""
    name: str
    priority: int
    min_miles: float
    max_miles: float
    events: List[dict] = field(default_factory=list)

    @property
    def event_count(self) -> int:
        return len(self.events)


@dataclass
class ScanConfig:
    """Configuration for hourly scanner."""
    # Observer location (Nevada dark sky site)
    observer_lat: float = 39.5
    observer_lon: float = -117.0
    observer_name: str = "Nevada"
    observer_elevation_m: float = 1800.0

    # Scan intervals
    scan_interval_seconds: float = 3600.0  # 1 hour
    fireball_lookback_days: int = 7
    neo_lookforward_days: int = 60
    neo_distance_max: str = "20LD"

    # Circle definitions (miles from observer)
    circle_radii: List[float] = field(default_factory=lambda: [
        100,    # Circle 1: Home base
        500,    # Circle 2: Regional
        1500,   # Circle 3: Continental
        5000,   # Circle 4: Hemispheric
        99999,  # Circle 5: Global
    ])

    # Data sources
    cneos_fireballs: bool = True
    cneos_neo: bool = True
    ams_fireballs: bool = True
    shower_calendar: bool = True

    # Output
    report_dir: Optional[str] = None
    state_file: Optional[str] = None


@dataclass
class ScanReport:
    """A complete hourly scan report."""
    scan_time: datetime
    observer_lat: float
    observer_lon: float
    observer_name: str
    circles: List[ScanCircle]
    neo_approaches: List[CloseApproach]
    active_showers: List[MeteorShower]
    upcoming_showers: List[MeteorShower]
    total_events: int
    scan_duration_seconds: float

    def to_prayer(self) -> str:
        """Generate Lexicon-style scan report."""
        fmt = LexiconFormatter()
        lines = []

        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}")
        coords = fmt.format_coordinates(self.observer_lat, self.observer_lon)
        lines.append(f"home-base: {self.observer_name} ({coords})")
        lines.append("")

        # Events by circle
        for circle in self.circles:
            if circle.event_count > 0:
                lines.append(f"circle-{circle.priority} ({circle.name}):")
                for event in circle.events:
                    lines.append(f"  {event['type']}: {event['summary']}")
                lines.append("")

        # NEO approaches
        if self.neo_approaches:
            lines.append(f"neo-watch: {len(self.neo_approaches)} close approaches")
            for neo in self.neo_approaches[:5]:
                lines.append(f"  {neo.to_scan_line()}")
            lines.append("")

        # Showers
        if self.active_showers:
            for shower in self.active_showers:
                lines.append(f"shower-active: {shower.name} (ZHR {shower.zhr})")

        if self.upcoming_showers:
            next_s = self.upcoming_showers[0]
            lines.append(
                f"shower-next: {next_s.name} ({next_s.peak_start})"
            )

        lines.append("")
        lines.append(f"events-total: {self.total_events}")
        lines.append(f"scan-duration: {self.scan_duration_seconds:.1f}s")
        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")

        return "\n".join(lines)

    def to_dict(self) -> dict:
        """Serialize for JSON storage."""
        return {
            "scan_time": self.scan_time.isoformat(),
            "observer": {
                "lat": self.observer_lat,
                "lon": self.observer_lon,
                "name": self.observer_name,
            },
            "circles": [
                {
                    "name": c.name,
                    "priority": c.priority,
                    "min_miles": c.min_miles,
                    "max_miles": c.max_miles,
                    "events": c.events,
                }
                for c in self.circles
            ],
            "neo_approaches": [
                {
                    "designation": n.designation,
                    "date": n.approach_date.isoformat(),
                    "distance_lunar": n.distance_lunar,
                    "velocity_km_s": n.velocity_km_s,
                    "size": n.size_description,
                    "threat": n.threat_level,
                }
                for n in self.neo_approaches
            ],
            "active_showers": [s.name for s in self.active_showers],
            "upcoming_showers": [
                {"name": s.name, "peak": str(s.peak_start), "zhr": s.zhr}
                for s in self.upcoming_showers
            ],
            "total_events": self.total_events,
            "scan_duration_seconds": self.scan_duration_seconds,
        }


class HourlyScanner:
    """
    Automated hourly scanner for near-Earth events.

    Scans all configured data sources and organizes events into
    concentric distance circles from the observer position,
    following the Hopi circles pattern of expanding awareness.
    """

    CIRCLE_NAMES = [
        "home-base",
        "regional",
        "continental",
        "hemispheric",
        "global",
    ]

    def __init__(
        self,
        config: Optional[ScanConfig] = None,
        report_callback=None,
    ):
        self.config = config or ScanConfig()
        self._report_callback = report_callback

        # Initialize clients (lazy)
        self._cneos_client: Optional[CNEOSClient] = None
        self._ams_client: Optional[AMSClient] = None
        self._cad_client: Optional[CADClient] = None
        self._shower_calendar = ShowerCalendar()

        # State
        self._running = False
        self._scan_task: Optional[asyncio.Task] = None
        self._scan_count = 0
        self._known_event_ids: set = set()
        self._last_report: Optional[ScanReport] = None

        if self.config.state_file:
            self._load_state()

    def _get_cneos_client(self) -> CNEOSClient:
        if self._cneos_client is None:
            self._cneos_client = CNEOSClient()
        return self._cneos_client

    def _get_ams_client(self) -> AMSClient:
        if self._ams_client is None:
            self._ams_client = AMSClient()
        return self._ams_client

    def _get_cad_client(self) -> CADClient:
        if self._cad_client is None:
            self._cad_client = CADClient()
        return self._cad_client

    async def start(self):
        """Start the hourly scan loop."""
        if self._running:
            return

        self._running = True
        self._scan_task = asyncio.create_task(self._scan_loop())
        logger.info(
            f"Hourly scanner started (observer: {self.config.observer_name} "
            f"{self.config.observer_lat}N {abs(self.config.observer_lon)}W)"
        )

    async def stop(self):
        """Stop the hourly scan loop."""
        self._running = False
        if self._scan_task:
            self._scan_task.cancel()
            try:
                await self._scan_task
            except asyncio.CancelledError:
                pass
            self._scan_task = None

        # Close clients
        for client in [self._cneos_client, self._ams_client, self._cad_client]:
            if client:
                await client.close()

        self._save_state()
        logger.info("Hourly scanner stopped")

    async def _scan_loop(self):
        """Main scanning loop."""
        # Run first scan immediately
        await self._run_scan()

        while self._running:
            try:
                await asyncio.sleep(self.config.scan_interval_seconds)
                await self._run_scan()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scan loop error: {e}")
                await asyncio.sleep(300)  # Back off on error

    async def scan_now(self) -> ScanReport:
        """Run a single scan immediately and return the report."""
        return await self._run_scan()

    async def _run_scan(self) -> ScanReport:
        """Execute a single hourly scan."""
        start_time = datetime.utcnow()
        self._scan_count += 1
        logger.info(f"Starting hourly scan #{self._scan_count}")

        # Build circles
        circles = self._build_circles()

        # Fetch data from all sources concurrently
        fireballs, ams_fireballs, neo_approaches = await asyncio.gather(
            self._fetch_cneos_fireballs(),
            self._fetch_ams_fireballs(),
            self._fetch_neo_approaches(),
        )

        # Place fireball events into circles by distance from observer
        for fb in fireballs:
            if fb.latitude is not None and fb.longitude is not None:
                event = self._fireball_to_event(fb)
                self._place_in_circle(circles, fb.latitude, fb.longitude, event)

        for afb in ams_fireballs:
            if afb.latitude is not None and afb.longitude is not None:
                event = self._ams_fireball_to_event(afb)
                self._place_in_circle(circles, afb.latitude, afb.longitude, event)

        # Get shower info
        active_showers = self._shower_calendar.get_active_showers()
        upcoming_showers = self._shower_calendar.get_upcoming_showers(days=30)

        # Build total event count
        total_events = sum(c.event_count for c in circles) + len(neo_approaches)

        scan_duration = (datetime.utcnow() - start_time).total_seconds()

        report = ScanReport(
            scan_time=start_time,
            observer_lat=self.config.observer_lat,
            observer_lon=self.config.observer_lon,
            observer_name=self.config.observer_name,
            circles=circles,
            neo_approaches=neo_approaches,
            active_showers=active_showers,
            upcoming_showers=upcoming_showers,
            total_events=total_events,
            scan_duration_seconds=scan_duration,
        )

        self._last_report = report
        self._save_state()

        # Save report file
        if self.config.report_dir:
            self._save_report(report)

        # Notify callback
        if self._report_callback:
            try:
                if asyncio.iscoroutinefunction(self._report_callback):
                    await self._report_callback(report)
                else:
                    self._report_callback(report)
            except Exception as e:
                logger.error(f"Report callback error: {e}")

        logger.info(
            f"Scan #{self._scan_count} complete: "
            f"{total_events} events, {scan_duration:.1f}s"
        )

        return report

    def _build_circles(self) -> List[ScanCircle]:
        """Build the concentric search circles."""
        circles = []
        prev_radius = 0.0

        for i, radius in enumerate(self.config.circle_radii):
            name = self.CIRCLE_NAMES[i] if i < len(self.CIRCLE_NAMES) else f"circle-{i+1}"
            circles.append(
                ScanCircle(
                    name=name,
                    priority=i + 1,
                    min_miles=prev_radius,
                    max_miles=radius,
                )
            )
            prev_radius = radius

        return circles

    def _place_in_circle(
        self,
        circles: List[ScanCircle],
        event_lat: float,
        event_lon: float,
        event: dict,
    ):
        """Place an event into the appropriate distance circle."""
        distance = haversine_miles(
            self.config.observer_lat,
            self.config.observer_lon,
            event_lat,
            event_lon,
        )
        event["distance_miles"] = round(distance, 1)

        for circle in circles:
            if circle.min_miles <= distance < circle.max_miles:
                circle.events.append(event)
                return

        # Beyond all circles — place in last one
        if circles:
            circles[-1].events.append(event)

    def _fireball_to_event(self, fb: Fireball) -> dict:
        """Convert a CNEOS fireball to a scan event dict."""
        return {
            "type": "cneos-fireball",
            "id": fb.fireball_id,
            "date": fb.date.isoformat(),
            "lat": fb.latitude,
            "lon": fb.longitude,
            "coords": fb.coordinates_str,
            "altitude_km": fb.altitude_km,
            "velocity_km_s": fb.velocity_km_s,
            "magnitude": fb.magnitude_estimate,
            "energy_kt": fb.calculated_total_impact_energy_kt,
            "summary": (
                f"CNEOS fireball at {fb.coordinates_str}, "
                f"{fb.date.strftime('%Y-%m-%d %H:%M')}"
                + (f", mag {fb.magnitude_estimate:.0f}" if fb.magnitude_estimate else "")
            ),
        }

    def _ams_fireball_to_event(self, afb: AMSFireball) -> dict:
        """Convert an AMS fireball to a scan event dict."""
        return {
            "type": "ams-fireball",
            "id": afb.event_id,
            "date": afb.date.isoformat(),
            "lat": afb.latitude,
            "lon": afb.longitude,
            "coords": afb.coordinates_str,
            "magnitude": afb.magnitude,
            "duration_s": afb.duration_seconds,
            "reports": afb.num_reports,
            "terminal_flash": afb.terminal_flash,
            "fragmentation": afb.fragmentation,
            "debris_likely": afb.debris_likely,
            "summary": (
                f"AMS event {afb.event_id} at {afb.coordinates_str}, "
                f"{afb.num_reports} reports"
                + (", DEBRIS POSSIBLE" if afb.debris_likely else "")
            ),
        }

    async def _fetch_cneos_fireballs(self) -> List[Fireball]:
        """Fetch recent fireballs from CNEOS."""
        if not self.config.cneos_fireballs:
            return []
        try:
            client = self._get_cneos_client()
            start = datetime.utcnow() - timedelta(
                days=self.config.fireball_lookback_days
            )
            return await client.fetch_fireballs(start_date=start)
        except Exception as e:
            logger.error(f"CNEOS fireball fetch error: {e}")
            return []

    async def _fetch_ams_fireballs(self) -> List[AMSFireball]:
        """Fetch recent fireballs from AMS."""
        if not self.config.ams_fireballs:
            return []
        try:
            client = self._get_ams_client()
            start = datetime.utcnow() - timedelta(
                days=self.config.fireball_lookback_days
            )
            return await client.fetch_fireballs(start_date=start)
        except Exception as e:
            logger.error(f"AMS fireball fetch error: {e}")
            return []

    async def _fetch_neo_approaches(self) -> List[CloseApproach]:
        """Fetch upcoming NEO close approaches."""
        if not self.config.cneos_neo:
            return []
        try:
            client = self._get_cad_client()
            # Get both recent and upcoming
            recent = await client.fetch_recent_approaches(
                days_back=7, dist_max=self.config.neo_distance_max
            )
            upcoming = await client.fetch_close_approaches(
                dist_max=self.config.neo_distance_max,
                limit=20,
            )

            # Merge and deduplicate by approach_id
            seen = set()
            merged = []
            for approach in recent + upcoming:
                if approach.approach_id not in seen:
                    seen.add(approach.approach_id)
                    merged.append(approach)

            # Sort by distance
            merged.sort(key=lambda a: a.distance_au)
            return merged

        except Exception as e:
            logger.error(f"NEO approach fetch error: {e}")
            return []

    def _save_report(self, report: ScanReport):
        """Save scan report to file."""
        report_dir = Path(self.config.report_dir)
        report_dir.mkdir(parents=True, exist_ok=True)

        filename = f"scan_{report.scan_time.strftime('%Y%m%d_%H%M%S')}.json"
        filepath = report_dir / filename

        with open(filepath, "w") as f:
            json.dump(report.to_dict(), f, indent=2)

        logger.debug(f"Report saved: {filepath}")

    def _load_state(self):
        """Load scanner state from file."""
        if not self.config.state_file:
            return
        state_path = Path(self.config.state_file)
        if not state_path.exists():
            return
        try:
            with open(state_path) as f:
                data = json.load(f)
            self._scan_count = data.get("scan_count", 0)
            self._known_event_ids = set(data.get("known_event_ids", []))
        except (json.JSONDecodeError, KeyError) as e:
            logger.warning(f"Could not load scanner state: {e}")

    def _save_state(self):
        """Save scanner state to file."""
        if not self.config.state_file:
            return
        state_path = Path(self.config.state_file)
        state_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "scan_count": self._scan_count,
            "known_event_ids": list(self._known_event_ids)[-1000:],  # Keep last 1000
            "last_scan": datetime.utcnow().isoformat(),
        }
        with open(state_path, "w") as f:
            json.dump(data, f, indent=2)

    def get_last_report(self) -> Optional[ScanReport]:
        """Get the most recent scan report."""
        return self._last_report

    def get_status(self) -> str:
        """Get scanner status as Lexicon string."""
        lines = [
            "nightwatch-scanner-status.",
            f"scans-completed: {self._scan_count}",
            f"events-tracked: {len(self._known_event_ids)}",
            f"scanner-running: {'yes' if self._running else 'no'}",
        ]

        if self._last_report:
            lines.append(
                f"last-scan: {self._last_report.scan_time.strftime('%Y-%m-%d %H:%M UTC')}"
            )
            lines.append(f"last-events: {self._last_report.total_events}")

        lines.append("")
        lines.append("presa-when-called.")

        return "\n".join(lines)
