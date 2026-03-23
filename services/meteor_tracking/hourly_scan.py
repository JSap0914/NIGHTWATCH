"""
NIGHTWATCH Hourly Sky Scan
Systematic sweep: starting coords → hopi circles → home bases → outward.

Runs on a configurable interval (default: 1 hour) and checks all data sources:
- NASA CNEOS fireball API
- NASA CNEOS close approach API
- AMS fireball reports
- Meteor shower calendar

Generates a structured scan report following the expanding-circles pattern.
"""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Tuple, Callable, Any

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .close_approach_client import CloseApproachClient, CloseApproach
from .shower_calendar import ShowerCalendar, get_current_shower, get_next_major_shower
from .trajectory import is_visible_from
from .hopi_circles import haversine_miles, generate_hopi_circles

logger = logging.getLogger("NIGHTWATCH.HourlyScan")


# Home base locations for systematic scanning
HOME_BASES: Dict[str, Tuple[float, float]] = {
    'nevada': (39.5, -117.0),
    'aliso_viejo': (33.5676, -117.7256),
    'astoria': (46.1879, -123.8313),
    'phoenix': (33.4484, -112.0740),
    'las_vegas': (36.1699, -115.1398),
}

# Hopi circle radii in miles for the scan pattern
SCAN_RINGS_MILES = [50, 100, 250, 500, 1500]


@dataclass
class ScanEvent:
    """An event detected during a scan."""
    event_type: str  # 'fireball', 'close_approach', 'shower'
    source: str  # 'cneos', 'ams', 'calendar'
    timestamp: datetime
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    description: str = ""
    magnitude: Optional[float] = None
    distance_from_primary_mi: Optional[float] = None
    ring_number: Optional[int] = None
    nearest_base: Optional[str] = None
    distance_from_nearest_base_mi: Optional[float] = None
    raw_data: Optional[dict] = None


@dataclass
class ScanReport:
    """Complete report from an hourly scan."""
    scan_time: datetime
    primary_lat: float
    primary_lon: float
    events_by_ring: Dict[int, List[ScanEvent]] = field(default_factory=dict)
    base_status: Dict[str, List[ScanEvent]] = field(default_factory=dict)
    close_approaches: List[ScanEvent] = field(default_factory=list)
    active_showers: List[str] = field(default_factory=list)
    next_shower: Optional[str] = None
    total_events: int = 0
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Serialize report for storage."""
        return {
            'scan_time': self.scan_time.isoformat(),
            'primary_lat': self.primary_lat,
            'primary_lon': self.primary_lon,
            'total_events': self.total_events,
            'events_by_ring': {
                str(k): [
                    {
                        'event_type': e.event_type,
                        'source': e.source,
                        'timestamp': e.timestamp.isoformat(),
                        'latitude': e.latitude,
                        'longitude': e.longitude,
                        'description': e.description,
                        'ring_number': e.ring_number,
                        'nearest_base': e.nearest_base,
                    }
                    for e in v
                ]
                for k, v in self.events_by_ring.items()
            },
            'base_status': {
                k: [
                    {
                        'event_type': e.event_type,
                        'description': e.description,
                        'distance_mi': e.distance_from_nearest_base_mi,
                    }
                    for e in v
                ]
                for k, v in self.base_status.items()
            },
            'close_approaches': [
                {
                    'description': e.description,
                    'timestamp': e.timestamp.isoformat(),
                }
                for e in self.close_approaches
            ],
            'active_showers': self.active_showers,
            'next_shower': self.next_shower,
            'errors': self.errors,
        }

    def summary(self) -> str:
        """Generate human-readable summary."""
        lines = [
            f"NIGHTWATCH Scan — {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}",
            f"Primary: {self.primary_lat:.1f}°N, {abs(self.primary_lon):.1f}°W",
            f"Total events: {self.total_events}",
            "",
        ]

        for ring_idx, ring_radius in enumerate(SCAN_RINGS_MILES):
            events = self.events_by_ring.get(ring_idx + 1, [])
            status = f"{len(events)} event(s)" if events else "clear"
            lines.append(f"  Ring {ring_idx + 1} (0–{ring_radius}mi): {status}")
            for e in events:
                lines.append(f"    - {e.description}")

        lines.append("")
        lines.append("Home bases:")
        for base_name in HOME_BASES:
            events = self.base_status.get(base_name, [])
            status = f"{len(events)} nearby event(s)" if events else "CLEAR"
            lines.append(f"  {base_name}: {status}")

        if self.close_approaches:
            lines.append("")
            lines.append(f"Close approaches: {len(self.close_approaches)}")
            for ca in self.close_approaches:
                lines.append(f"  - {ca.description}")

        if self.active_showers:
            lines.append("")
            lines.append(f"Active showers: {', '.join(self.active_showers)}")

        if self.next_shower:
            lines.append(f"Next major shower: {self.next_shower}")

        if self.errors:
            lines.append("")
            lines.append(f"Errors: {len(self.errors)}")
            for err in self.errors:
                lines.append(f"  - {err}")

        return "\n".join(lines)


def _classify_ring(distance_miles: float) -> int:
    """Determine which hopi ring an event falls in."""
    for i, radius in enumerate(SCAN_RINGS_MILES):
        if distance_miles <= radius:
            return i + 1
    return len(SCAN_RINGS_MILES) + 1  # Beyond outermost ring


def _find_nearest_base(
    lat: float, lon: float
) -> Tuple[str, float]:
    """Find the nearest home base and distance."""
    nearest_name = ""
    nearest_dist = float('inf')

    for name, (base_lat, base_lon) in HOME_BASES.items():
        dist = haversine_miles(lat, lon, base_lat, base_lon)
        if dist < nearest_dist:
            nearest_dist = dist
            nearest_name = name

    return nearest_name, nearest_dist


class HourlyScanRunner:
    """
    Runs the systematic hourly scan pattern.

    Scan order:
    1. Check starting coords (primary observatory)
    2. Expand through hopi circles from primary
    3. Check each home base
    4. Mark events along outward-going circles
    """

    def __init__(
        self,
        primary_lat: float = 39.5,
        primary_lon: float = -117.0,
        scan_interval_seconds: float = 3600,
        fireball_lookback_hours: int = 24,
        close_approach_days: int = 7,
        log_dir: Optional[str] = None,
        on_scan_complete: Optional[Callable[[ScanReport], Any]] = None,
    ):
        self.primary_lat = primary_lat
        self.primary_lon = primary_lon
        self.scan_interval = scan_interval_seconds
        self.fireball_lookback_hours = fireball_lookback_hours
        self.close_approach_days = close_approach_days
        self.log_dir = Path(log_dir) if log_dir else None
        self._on_scan_complete = on_scan_complete

        self._cneos: Optional[CNEOSClient] = None
        self._ams: Optional[AMSClient] = None
        self._cad: Optional[CloseApproachClient] = None
        self._calendar = ShowerCalendar()

        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._last_report: Optional[ScanReport] = None

    async def start(self):
        """Start the hourly scan loop."""
        if self._running:
            return

        self._cneos = CNEOSClient()
        self._ams = AMSClient()
        self._cad = CloseApproachClient()
        self._running = True
        self._task = asyncio.create_task(self._scan_loop())
        logger.info("Hourly scan runner started")

    async def stop(self):
        """Stop the scan loop and clean up."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        for client in [self._cneos, self._ams, self._cad]:
            if client:
                await client.close()

        logger.info("Hourly scan runner stopped")

    async def _scan_loop(self):
        """Main scan loop."""
        while self._running:
            try:
                report = await self.run_scan()
                self._last_report = report

                if self._on_scan_complete:
                    if asyncio.iscoroutinefunction(self._on_scan_complete):
                        await self._on_scan_complete(report)
                    else:
                        self._on_scan_complete(report)

                if self.log_dir:
                    self._save_report(report)

                await asyncio.sleep(self.scan_interval)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scan loop error: {e}")
                await asyncio.sleep(60)

    async def run_scan(self) -> ScanReport:
        """
        Execute a single scan following the pattern:
        starting coords → hopi circles → home bases → outward.
        """
        scan_time = datetime.utcnow()
        report = ScanReport(
            scan_time=scan_time,
            primary_lat=self.primary_lat,
            primary_lon=self.primary_lon,
        )

        # Initialize ring buckets
        for i in range(1, len(SCAN_RINGS_MILES) + 2):
            report.events_by_ring[i] = []

        # Initialize base status
        for base_name in HOME_BASES:
            report.base_status[base_name] = []

        # Fetch all data sources concurrently
        fireball_events, close_approaches = await self._fetch_all_sources(
            report, scan_time
        )

        # Process fireballs through the scan pattern
        for fb_event in fireball_events:
            self._classify_event(fb_event, report)

        # Process close approaches (no ground coordinates)
        for ca_event in close_approaches:
            report.close_approaches.append(ca_event)

        # Check meteor shower calendar
        active = self._calendar.get_active_showers()
        report.active_showers = [s.name for s in active]

        next_major = get_next_major_shower()
        if next_major:
            days = next_major.days_until_peak()
            report.next_shower = f"{next_major.name} ({next_major.peak_start}, {days}d away)"

        # Count totals
        report.total_events = sum(
            len(v) for v in report.events_by_ring.values()
        ) + len(report.close_approaches)

        logger.info(
            f"Scan complete: {report.total_events} events, "
            f"{len(report.errors)} errors"
        )

        return report

    async def _fetch_all_sources(
        self, report: ScanReport, scan_time: datetime
    ) -> Tuple[List[ScanEvent], List[ScanEvent]]:
        """Fetch from all data sources concurrently."""
        fireball_events: List[ScanEvent] = []
        close_approach_events: List[ScanEvent] = []

        lookback = scan_time - timedelta(hours=self.fireball_lookback_hours)

        # Run all fetches concurrently
        results = await asyncio.gather(
            self._fetch_cneos_fireballs(lookback, scan_time),
            self._fetch_close_approaches(scan_time),
            return_exceptions=True,
        )

        # Process CNEOS fireballs
        if isinstance(results[0], Exception):
            report.errors.append(f"CNEOS fireball fetch: {results[0]}")
        else:
            fireball_events.extend(results[0])

        # Process close approaches
        if isinstance(results[1], Exception):
            report.errors.append(f"Close approach fetch: {results[1]}")
        else:
            close_approach_events.extend(results[1])

        return fireball_events, close_approach_events

    async def _fetch_cneos_fireballs(
        self, start: datetime, end: datetime
    ) -> List[ScanEvent]:
        """Fetch and convert CNEOS fireballs to ScanEvents."""
        events = []
        if not self._cneos:
            return events

        fireballs = await self._cneos.fetch_fireballs(
            start_date=start, end_date=end
        )

        for fb in fireballs:
            if fb.latitude is None or fb.longitude is None:
                continue

            events.append(ScanEvent(
                event_type='fireball',
                source='cneos',
                timestamp=fb.date,
                latitude=fb.latitude,
                longitude=fb.longitude,
                magnitude=fb.magnitude_estimate,
                description=(
                    f"CNEOS fireball at {fb.coordinates_str}, "
                    f"mag ~{fb.magnitude_estimate:.0f}"
                    if fb.magnitude_estimate else
                    f"CNEOS fireball at {fb.coordinates_str}"
                ),
            ))

        return events

    async def _fetch_close_approaches(
        self, scan_time: datetime
    ) -> List[ScanEvent]:
        """Fetch and convert close approaches to ScanEvents."""
        events = []
        if not self._cad:
            return events

        approaches = await self._cad.fetch_close_approaches(
            date_min=scan_time,
            date_max=scan_time + timedelta(days=self.close_approach_days),
        )

        for ca in approaches:
            events.append(ScanEvent(
                event_type='close_approach',
                source='cneos_cad',
                timestamp=ca.close_approach_date,
                description=(
                    f"{ca.designation} — {ca.size_description}, "
                    f"{ca.distance_lunar:.1f} LD, "
                    f"{ca.velocity_km_s:.1f} km/s, "
                    f"threat: {ca.threat_level}"
                ),
            ))

        return events

    def _classify_event(self, event: ScanEvent, report: ScanReport):
        """Classify an event into ring and nearest base."""
        if event.latitude is None or event.longitude is None:
            return

        # Distance from primary observatory
        dist_primary = haversine_miles(
            self.primary_lat, self.primary_lon,
            event.latitude, event.longitude
        )
        event.distance_from_primary_mi = dist_primary
        event.ring_number = _classify_ring(dist_primary)

        # Add to ring bucket
        ring = event.ring_number
        if ring not in report.events_by_ring:
            report.events_by_ring[ring] = []
        report.events_by_ring[ring].append(event)

        # Find nearest base
        nearest_name, nearest_dist = _find_nearest_base(
            event.latitude, event.longitude
        )
        event.nearest_base = nearest_name
        event.distance_from_nearest_base_mi = nearest_dist

        # Add to base status if within 500mi of any base
        for base_name, (base_lat, base_lon) in HOME_BASES.items():
            dist = haversine_miles(
                event.latitude, event.longitude,
                base_lat, base_lon
            )
            if dist <= 500:
                report.base_status[base_name].append(event)

    def _save_report(self, report: ScanReport):
        """Save scan report to log directory."""
        if not self.log_dir:
            return

        self.log_dir.mkdir(parents=True, exist_ok=True)
        filename = f"scan_{report.scan_time.strftime('%Y%m%d_%H%M%S')}.json"
        filepath = self.log_dir / filename

        with open(filepath, 'w') as f:
            json.dump(report.to_dict(), f, indent=2)

        logger.debug(f"Scan report saved: {filepath}")

    @property
    def last_report(self) -> Optional[ScanReport]:
        """Get the most recent scan report."""
        return self._last_report
