"""
NIGHTWATCH Hourly Scan Report System
Systematic event search following the protocol:
Starting Coords → Hopi Circles → Home Bases → New Days

Runs on a configurable interval to check federal data sources
(NASA CNEOS, AMS) and generate structured scan reports with
Lexicon prayer formatting.
"""

import asyncio
import json
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Tuple

from .fireball_client import Fireball, CNEOSClient, AMSClient, AMSFireball
from .hopi_circles import generate_hopi_circles, SearchPattern, haversine_miles
from .trajectory import (
    calculate_trajectory,
    estimate_trajectory_from_single_point,
    is_visible_from,
    get_visibility_radius_km,
    TrajectoryResult,
)
from .shower_calendar import ShowerCalendar, get_next_major_shower
from .lexicon_prayers import LexiconFormatter

logger = logging.getLogger("NIGHTWATCH.HourlyScan")


@dataclass
class ScanEvent:
    """A single event found during a scan, enriched with NIGHTWATCH analysis."""
    source: str  # "cneos" or "ams"
    fireball: Optional[Fireball] = None
    ams_fireball: Optional[AMSFireball] = None
    trajectory: Optional[TrajectoryResult] = None
    search_pattern: Optional[SearchPattern] = None
    distance_from_home_miles: Optional[float] = None
    visible_from_home: bool = False
    hopi_circle_index: Optional[int] = None  # which circle it falls in

    @property
    def event_id(self) -> str:
        if self.fireball:
            return self.fireball.fireball_id
        if self.ams_fireball:
            return f"ams_{self.ams_fireball.event_id}"
        return "unknown"

    @property
    def latitude(self) -> Optional[float]:
        if self.fireball and self.fireball.latitude is not None:
            return self.fireball.latitude
        if self.ams_fireball and self.ams_fireball.latitude is not None:
            return self.ams_fireball.latitude
        return None

    @property
    def longitude(self) -> Optional[float]:
        if self.fireball and self.fireball.longitude is not None:
            return self.fireball.longitude
        if self.ams_fireball and self.ams_fireball.longitude is not None:
            return self.ams_fireball.longitude
        return None

    @property
    def event_time(self) -> Optional[datetime]:
        if self.fireball:
            return self.fireball.date
        if self.ams_fireball:
            return self.ams_fireball.date
        return None

    @property
    def coordinates_str(self) -> str:
        if self.fireball:
            return self.fireball.coordinates_str
        if self.ams_fireball:
            return self.ams_fireball.coordinates_str
        return "coordinates-unknown"


@dataclass
class ScanReport:
    """A complete hourly scan report."""
    scan_time: datetime
    scan_id: str
    home_lat: float
    home_lon: float
    home_name: str
    events_found: List[ScanEvent]
    events_in_circles: List[ScanEvent]  # events within hopi circle range
    events_at_home: List[ScanEvent]  # events visible from home
    next_shower_name: Optional[str] = None
    next_shower_days: Optional[int] = None
    scan_duration_seconds: float = 0.0
    sources_checked: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    @property
    def event_count(self) -> int:
        return len(self.events_found)

    def to_prayer(self) -> str:
        """Generate full scan report in Lexicon prayer format."""
        fmt = LexiconFormatter()
        lines = []

        # Opening
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"scan-id: {self.scan_id}")
        lines.append("")

        # Starting coords (home base)
        home_coords = fmt.format_coordinates(self.home_lat, self.home_lon)
        lines.append(f"starting-coords: {self.home_name} ({home_coords})")
        lines.append("")

        # Events found
        if not self.events_found:
            lines.append("sky-report: ne-luminara (no fireballs detected)")
        else:
            lines.append(f"sky-report: {len(self.events_found)} luminara-events")
            lines.append("")

            # Hopi circles section — events sorted by distance from home
            if self.events_at_home:
                lines.append("home-visible:")
                for event in self.events_at_home:
                    lines.append(f"  luminara: {event.coordinates_str}")
                    if event.event_time:
                        lines.append(f"    varek: {event.event_time.strftime('%Y-%m-%d %H:%M UTC')}")
                    if event.distance_from_home_miles is not None:
                        lines.append(f"    distance: {event.distance_from_home_miles:.0f}mi")
                lines.append("")

            if self.events_in_circles:
                lines.append("hopi-circles:")
                for event in self.events_in_circles:
                    circle_label = f"circle-{event.hopi_circle_index}" if event.hopi_circle_index else "outer"
                    lines.append(f"  {circle_label}: {event.coordinates_str}")
                    if event.event_time:
                        lines.append(f"    varek: {event.event_time.strftime('%Y-%m-%d %H:%M UTC')}")
                    if event.distance_from_home_miles is not None:
                        lines.append(f"    distance: {event.distance_from_home_miles:.0f}mi")
                    if event.trajectory and event.trajectory.entry_direction != "unknown":
                        lines.append(f"    vector: {event.trajectory.vector_trace_str}")
                    if event.search_pattern:
                        lines.append(f"    debris: {event.search_pattern.to_prayer_string()}")
                lines.append("")

            # Distant events (outside circles)
            distant = [e for e in self.events_found
                       if e not in self.events_at_home and e not in self.events_in_circles]
            if distant:
                lines.append("outward-marks:")
                for event in distant[:10]:  # cap at 10 distant events
                    lines.append(f"  luminara: {event.coordinates_str}")
                    if event.event_time:
                        lines.append(f"    varek: {event.event_time.strftime('%Y-%m-%d %H:%M UTC')}")
                    if event.distance_from_home_miles is not None:
                        lines.append(f"    distance: {event.distance_from_home_miles:.0f}mi")
                lines.append("")

        # New days section
        lines.append("new-days:")
        if self.next_shower_name:
            lines.append(f"  next-shower: {self.next_shower_name} ({self.next_shower_days}d)")
        lines.append(f"  sources-checked: {', '.join(self.sources_checked)}")
        lines.append(f"  scan-duration: {self.scan_duration_seconds:.1f}s")

        if self.errors:
            lines.append("")
            lines.append("scan-errors:")
            for err in self.errors:
                lines.append(f"  - {err}")

        # Closing
        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")
        lines.append(fmt.ALCHEMICAL_SYMBOL)

        return "\n".join(lines)

    def to_dict(self) -> dict:
        """Serialize report to dict for JSON persistence."""
        return {
            'scan_time': self.scan_time.isoformat(),
            'scan_id': self.scan_id,
            'home_lat': self.home_lat,
            'home_lon': self.home_lon,
            'home_name': self.home_name,
            'event_count': self.event_count,
            'events_in_circles': len(self.events_in_circles),
            'events_at_home': len(self.events_at_home),
            'next_shower_name': self.next_shower_name,
            'next_shower_days': self.next_shower_days,
            'scan_duration_seconds': self.scan_duration_seconds,
            'sources_checked': self.sources_checked,
            'errors': self.errors,
            'events': [
                {
                    'event_id': e.event_id,
                    'source': e.source,
                    'lat': e.latitude,
                    'lon': e.longitude,
                    'time': e.event_time.isoformat() if e.event_time else None,
                    'distance_miles': e.distance_from_home_miles,
                    'visible_from_home': e.visible_from_home,
                    'hopi_circle': e.hopi_circle_index,
                    'coordinates': e.coordinates_str,
                }
                for e in self.events_found
            ],
        }


@dataclass
class HourlyScanConfig:
    """Configuration for hourly scan."""
    # Home base location (NIGHTWATCH observatory)
    home_lat: float = 38.9
    home_lon: float = -117.4
    home_name: str = "Nevada"

    # Scan parameters
    scan_interval_seconds: float = 3600.0  # 1 hour default
    lookback_days: int = 1  # how far back to search
    max_events: int = 100

    # Hopi circles for proximity sorting
    hopi_initial_radius_miles: float = 100.0
    hopi_expansion_factor: float = 2.5
    hopi_max_radius_miles: float = 5000.0
    hopi_num_circles: int = 6

    # Data sources
    cneos_enabled: bool = True
    ams_enabled: bool = True

    # Persistence
    report_dir: Optional[str] = None  # directory for scan reports
    history_file: Optional[str] = None  # cumulative scan log


class HourlyScanService:
    """
    Hourly scan service for NIGHTWATCH.

    Follows the protocol: Starting Coords → Hopi Circles → Home Bases → New Days

    Each scan:
    1. Starts from home coordinates (Nevada observatory)
    2. Fetches events from federal sources (CNEOS, AMS)
    3. Sorts events into hopi circles by distance from home
    4. Marks events visible from home base
    5. Notes outward-going events along expanding circles
    6. Records upcoming showers (new days)
    7. Generates Lexicon prayer report
    """

    def __init__(self, config: Optional[HourlyScanConfig] = None):
        self.config = config or HourlyScanConfig()
        self._cneos: Optional[CNEOSClient] = None
        self._ams: Optional[AMSClient] = None
        self._running = False
        self._scan_task: Optional[asyncio.Task] = None
        self._known_event_ids: set = set()
        self._scan_count = 0

        # Generate hopi circles for home base
        self._home_circles = generate_hopi_circles(
            center_lat=self.config.home_lat,
            center_lon=self.config.home_lon,
            initial_radius_miles=self.config.hopi_initial_radius_miles,
            expansion_factor=self.config.hopi_expansion_factor,
            max_radius_miles=self.config.hopi_max_radius_miles,
            num_circles=self.config.hopi_num_circles,
        )

        logger.info(
            f"Hourly scan initialized: home={self.config.home_name} "
            f"({self.config.home_lat}, {self.config.home_lon}), "
            f"{len(self._home_circles.circles)} hopi circles to {self._home_circles.max_radius_miles:.0f}mi"
        )

    async def start(self):
        """Start the hourly scan loop."""
        if self._running:
            return

        if self.config.cneos_enabled:
            self._cneos = CNEOSClient()
        if self.config.ams_enabled:
            self._ams = AMSClient()

        self._running = True
        self._scan_task = asyncio.create_task(self._scan_loop())
        logger.info("Hourly scan service started")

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

        if self._cneos:
            await self._cneos.close()
        if self._ams:
            await self._ams.close()

        logger.info("Hourly scan service stopped")

    async def _scan_loop(self):
        """Main scan loop."""
        while self._running:
            try:
                report = await self.run_scan()
                logger.info(
                    f"Scan {report.scan_id} complete: "
                    f"{report.event_count} events, "
                    f"{len(report.events_in_circles)} in circles, "
                    f"{len(report.events_at_home)} visible from home"
                )
                self._persist_report(report)
                await asyncio.sleep(self.config.scan_interval_seconds)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scan loop error: {e}")
                await asyncio.sleep(60)

    async def run_scan(self) -> ScanReport:
        """
        Run a single scan cycle.

        Returns a complete ScanReport with events categorized by
        the hopi circles protocol.
        """
        start_time = datetime.utcnow()
        self._scan_count += 1
        scan_id = f"scan-{start_time.strftime('%Y%m%d-%H%M%S')}-{self._scan_count:04d}"

        errors = []
        sources_checked = []
        all_events: List[ScanEvent] = []

        lookback = datetime.utcnow() - timedelta(days=self.config.lookback_days)

        # Fetch from CNEOS
        if self._cneos:
            try:
                cneos_fireballs = await self._cneos.fetch_fireballs(
                    start_date=lookback,
                    end_date=datetime.utcnow(),
                    limit=self.config.max_events,
                )
                sources_checked.append("cneos")
                for fb in cneos_fireballs:
                    event = ScanEvent(source="cneos", fireball=fb)
                    all_events.append(event)
            except Exception as e:
                errors.append(f"cneos: {e}")

        # Fetch from AMS
        if self._ams:
            try:
                ams_fireballs = await self._ams.fetch_fireballs(
                    start_date=lookback,
                    end_date=datetime.utcnow(),
                )
                sources_checked.append("ams")
                for fb in ams_fireballs:
                    event = ScanEvent(source="ams", ams_fireball=fb)
                    all_events.append(event)
            except Exception as e:
                errors.append(f"ams: {e}")

        # Enrich each event with distance, visibility, trajectory, hopi circle
        events_in_circles = []
        events_at_home = []

        for event in all_events:
            self._enrich_event(event)

            if event.visible_from_home:
                events_at_home.append(event)

            if event.hopi_circle_index is not None:
                events_in_circles.append(event)

        # Sort by distance (closest first — inner circles first)
        all_events.sort(key=lambda e: e.distance_from_home_miles or float('inf'))
        events_in_circles.sort(key=lambda e: e.hopi_circle_index or float('inf'))
        events_at_home.sort(key=lambda e: e.distance_from_home_miles or float('inf'))

        # Next shower info
        next_shower = get_next_major_shower()
        next_shower_name = next_shower.name if next_shower else None
        next_shower_days = next_shower.days_until_peak() if next_shower else None

        scan_duration = (datetime.utcnow() - start_time).total_seconds()

        report = ScanReport(
            scan_time=start_time,
            scan_id=scan_id,
            home_lat=self.config.home_lat,
            home_lon=self.config.home_lon,
            home_name=self.config.home_name,
            events_found=all_events,
            events_in_circles=events_in_circles,
            events_at_home=events_at_home,
            next_shower_name=next_shower_name,
            next_shower_days=next_shower_days,
            scan_duration_seconds=scan_duration,
            sources_checked=sources_checked,
            errors=errors,
        )

        return report

    def _enrich_event(self, event: ScanEvent):
        """Enrich a scan event with distance, visibility, trajectory, and circle assignment."""
        lat = event.latitude
        lon = event.longitude

        if lat is None or lon is None:
            return

        # Distance from home
        event.distance_from_home_miles = haversine_miles(
            self.config.home_lat, self.config.home_lon,
            lat, lon,
        )

        # Visibility from home
        alt_km = 80.0  # default fireball altitude
        if event.fireball and event.fireball.altitude_km:
            alt_km = event.fireball.altitude_km

        event.visible_from_home = is_visible_from(
            self.config.home_lat, self.config.home_lon,
            lat, lon,
            event_alt_km=alt_km,
        )

        # Assign to hopi circle (innermost circle that contains the point)
        for circle in self._home_circles.circles:
            if event.distance_from_home_miles <= circle.radius_miles:
                event.hopi_circle_index = circle.priority
                break

        # Trajectory estimation
        if event.fireball and event.fireball.velocity_km_s:
            event.trajectory = estimate_trajectory_from_single_point(
                lat, lon,
                velocity_km_s=event.fireball.velocity_km_s,
            )

        # Generate search pattern for bright events with possible debris
        if event.fireball:
            mag = event.fireball.magnitude_estimate
            if mag is not None and mag < -8:
                event.search_pattern = generate_hopi_circles(
                    lat, lon,
                    initial_radius_miles=10,
                    max_radius_miles=50,
                )
        elif event.ams_fireball and event.ams_fireball.debris_likely:
            event.search_pattern = generate_hopi_circles(
                lat, lon,
                initial_radius_miles=10,
                max_radius_miles=50,
            )

    def _persist_report(self, report: ScanReport):
        """Save scan report to disk if configured."""
        if self.config.report_dir:
            report_path = Path(self.config.report_dir)
            report_path.mkdir(parents=True, exist_ok=True)

            # Save prayer text
            prayer_file = report_path / f"{report.scan_id}.txt"
            prayer_file.write_text(report.to_prayer())

            # Save JSON data
            json_file = report_path / f"{report.scan_id}.json"
            json_file.write_text(json.dumps(report.to_dict(), indent=2))

        if self.config.history_file:
            history_path = Path(self.config.history_file)
            history_path.parent.mkdir(parents=True, exist_ok=True)

            # Append summary to history log
            entry = {
                'scan_id': report.scan_id,
                'scan_time': report.scan_time.isoformat(),
                'event_count': report.event_count,
                'in_circles': len(report.events_in_circles),
                'at_home': len(report.events_at_home),
                'errors': report.errors,
            }

            # Append as JSONL
            with open(history_path, 'a') as f:
                f.write(json.dumps(entry) + '\n')


def generate_scan_report_from_events(
    events: List[Fireball],
    home_lat: float = 38.9,
    home_lon: float = -117.4,
    home_name: str = "Nevada",
) -> ScanReport:
    """
    Generate a scan report from a pre-fetched list of fireballs.

    Useful for testing or when events are already available.
    """
    scanner = HourlyScanService(HourlyScanConfig(
        home_lat=home_lat,
        home_lon=home_lon,
        home_name=home_name,
        cneos_enabled=False,
        ams_enabled=False,
    ))

    scan_events = []
    for fb in events:
        event = ScanEvent(source="cneos", fireball=fb)
        scanner._enrich_event(event)
        scan_events.append(event)

    scan_events.sort(key=lambda e: e.distance_from_home_miles or float('inf'))

    events_in_circles = [e for e in scan_events if e.hopi_circle_index is not None]
    events_at_home = [e for e in scan_events if e.visible_from_home]

    next_shower = get_next_major_shower()

    return ScanReport(
        scan_time=datetime.utcnow(),
        scan_id=f"manual-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}",
        home_lat=home_lat,
        home_lon=home_lon,
        home_name=home_name,
        events_found=scan_events,
        events_in_circles=events_in_circles,
        events_at_home=events_at_home,
        next_shower_name=next_shower.name if next_shower else None,
        next_shower_days=next_shower.days_until_peak() if next_shower else None,
        sources_checked=["manual"],
    )
