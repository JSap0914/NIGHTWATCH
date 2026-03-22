"""
NIGHTWATCH Hourly Event Scanner
Systematic sky survey using Hopi circles expanding awareness pattern.

Scan order:
1. Starting coords (observatory zenith / home position)
2. Hopi circles (expanding concentric rings outward)
3. Home bases (known observation locations)
4. New day markers along outward-going circles

Each hourly scan checks:
- NASA CNEOS fireballs (recent detections)
- NASA NeoWs near-earth objects (close approaches)
- Active meteor showers
- Space weather conditions (via shower calendar context)
- Historic event traces when skies are quiet
"""

import asyncio
import logging
import time
from datetime import datetime, timedelta, date
from typing import Optional, List, Callable, Any

from .fireball_client import CNEOSClient, Fireball
from .neo_client import NeoWsClient, NearEarthObject
from .shower_calendar import ShowerCalendar, MeteorShower
from .trajectory import is_visible_from
from .hopi_circles import generate_hopi_circles, SearchPattern
from .event_log import (
    EventLog,
    EventType,
    SpatialZone,
    SkyEvent,
    ScanZoneResult,
    HourlyScanResult,
    classify_event_zone,
    is_near_home_base,
    HOME_BASES,
    format_scan_report,
)
from .lexicon_prayers import generate_status_prayer

logger = logging.getLogger("NIGHTWATCH.HourlyScanner")


# =========================================================================
# Historic Events Database (for quiet sky periods)
# =========================================================================

HISTORIC_EVENTS = [
    {
        'date': '1908-06-30',
        'title': 'Tunguska Event',
        'description': (
            'Massive airburst over Siberia flattened 2,150 sq km of forest. '
            'Estimated 12 megaton yield from a ~50-100m asteroid or comet fragment. '
            'No crater found - object disintegrated at ~5-10 km altitude.'
        ),
        'lat': 60.886, 'lon': 101.894,
        'magnitude': -30, 'velocity_km_s': 15.0,
        'type': EventType.BOLIDE,
    },
    {
        'date': '2013-02-15',
        'title': 'Chelyabinsk Meteor',
        'description': (
            '~20m asteroid entered atmosphere at 19.16 km/s over Russia. '
            '500 kiloton airburst injured 1,500 people. Brightest object in the sky '
            'since 1908 Tunguska. Fragments recovered from Lake Chebarkul.'
        ),
        'lat': 54.8, 'lon': 61.1,
        'magnitude': -28, 'velocity_km_s': 19.16,
        'type': EventType.BOLIDE,
    },
    {
        'date': '2008-10-07',
        'title': 'Asteroid 2008 TC3 (Almahata Sitta)',
        'description': (
            'First asteroid tracked before impact. 4.1m object detected 20 hours before '
            'entry over Sudan. Entered at 12.4 km/s, fragmented at 37 km altitude. '
            '600+ meteorite fragments recovered. Anomalous ureilite composition.'
        ),
        'lat': 20.7, 'lon': 32.2,
        'magnitude': -18, 'velocity_km_s': 12.4,
        'type': EventType.BOLIDE,
    },
    {
        'date': '1992-10-09',
        'title': 'Peekskill Meteorite',
        'description': (
            'Fireball seen by thousands across eastern US during Friday night football games. '
            'Captured on 16 separate video cameras. 12.4 kg meteorite struck a parked '
            '1980 Chevy Malibu in Peekskill, NY. H6 ordinary chondrite.'
        ),
        'lat': 41.29, 'lon': -73.92,
        'magnitude': -13, 'velocity_km_s': 14.72,
        'type': EventType.FIREBALL,
    },
    {
        'date': '2018-06-02',
        'title': 'Botswana Bolide (2018 LA)',
        'description': (
            'Second asteroid detected before impact. ~2m object discovered 8 hours before '
            'entry over Botswana/South Africa border. Fragments recovered in Central '
            'Kalahari Game Reserve. Howardite-eucrite-diogenite (HED) meteorite.'
        ),
        'lat': -21.5, 'lon': 25.5,
        'magnitude': -20, 'velocity_km_s': 17.0,
        'type': EventType.BOLIDE,
    },
    {
        'date': '2026-03-08',
        'title': 'Western Europe Bolide',
        'description': (
            'Bright fireball (mag -15 to -20) seen across Belgium, Germany, France, '
            'Netherlands at ~18:55 local. Entered at ~70 km altitude, ~100,000 km/h. '
            'Estimated 3-4 cm diameter. Fragment struck residential roof in Koblenz, Germany.'
        ),
        'lat': 50.36, 'lon': 7.59,
        'magnitude': -17, 'velocity_km_s': 27.8,
        'type': EventType.BOLIDE,
    },
]


def get_historic_event_for_scan(scan_number: int) -> dict:
    """
    Rotate through historic events based on scan number.
    Each hourly scan gets a different historic event to trace.
    """
    idx = scan_number % len(HISTORIC_EVENTS)
    return HISTORIC_EVENTS[idx]


# =========================================================================
# Hourly Scanner
# =========================================================================

class HourlyScanner:
    """
    Performs systematic hourly sky scans using the Hopi circles pattern.

    The scan moves outward from observatory center:
    1. Check zenith / starting position
    2. Expand through concentric Hopi circles
    3. Check known home base locations
    4. Log everything with spatial context

    When no live events are found, traces a historic event.
    """

    def __init__(
        self,
        observatory_lat: float = 39.5,
        observatory_lon: float = -117.0,
        observatory_name: str = "Nevada",
        neo_api_key: str = "DEMO_KEY",
        log_dir: str = "data/event_logs",
        scan_callback: Optional[Callable[[HourlyScanResult], Any]] = None,
    ):
        self.observatory_lat = observatory_lat
        self.observatory_lon = observatory_lon
        self.observatory_name = observatory_name
        self.neo_api_key = neo_api_key
        self._scan_callback = scan_callback

        # Clients
        self._cneos = CNEOSClient()
        self._neows = NeoWsClient(api_key=neo_api_key)
        self._shower_calendar = ShowerCalendar()

        # Event log
        self._event_log = EventLog(log_dir=log_dir)

        # State
        self._running = False
        self._scan_task: Optional[asyncio.Task] = None
        self._scan_count = 0
        self._last_scan: Optional[HourlyScanResult] = None

        # Generate the Hopi circles search pattern from observatory
        self._search_pattern = generate_hopi_circles(
            center_lat=observatory_lat,
            center_lon=observatory_lon,
            initial_radius_miles=10.0,
            expansion_factor=2.0,
            max_radius_miles=160.0,
            num_circles=5,
        )

        logger.info(
            f"Hourly scanner initialized at {observatory_name} "
            f"({observatory_lat}, {observatory_lon})"
        )

    async def start(self, interval_seconds: float = 3600):
        """Start the hourly scanning loop."""
        if self._running:
            return

        self._running = True
        self._scan_task = asyncio.create_task(
            self._scan_loop(interval_seconds)
        )
        logger.info(f"Hourly scanner started (interval: {interval_seconds}s)")

    async def stop(self):
        """Stop the scanning loop."""
        self._running = False
        if self._scan_task:
            self._scan_task.cancel()
            try:
                await self._scan_task
            except asyncio.CancelledError:
                pass
            self._scan_task = None

        await self._cneos.close()
        await self._neows.close()
        logger.info("Hourly scanner stopped")

    async def _scan_loop(self, interval_seconds: float):
        """Main scanning loop."""
        # Run first scan immediately
        await self.run_scan()

        while self._running:
            try:
                await asyncio.sleep(interval_seconds)
                await self.run_scan()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scan loop error: {e}")
                await asyncio.sleep(60)

    async def run_scan(self) -> HourlyScanResult:
        """
        Execute a single hourly scan.

        Returns:
            HourlyScanResult with all findings
        """
        start_time = time.monotonic()
        self._scan_count += 1
        scan_id = f"scan_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"

        logger.info(f"Starting hourly scan #{self._scan_count}: {scan_id}")

        # Collect events from all sources
        all_events: List[SkyEvent] = []

        # Fetch data from sources concurrently
        results = await asyncio.gather(
            self._fetch_fireballs(),
            self._fetch_neos(),
            return_exceptions=True,
        )

        # Process results (handle exceptions from gather)
        for result in results:
            if isinstance(result, list):
                all_events.extend(result)
            elif isinstance(result, Exception):
                logger.warning(f"Data source fetch failed: {result}")

        # Shower events (synchronous check)
        shower_events = self._check_showers()
        all_events.extend(shower_events)

        # If no live events, add a historic trace
        if not all_events:
            historic = get_historic_event_for_scan(self._scan_count)
            all_events.append(SkyEvent(
                event_type=historic['type'],
                timestamp=datetime.strptime(historic['date'], '%Y-%m-%d'),
                title=f"[HISTORIC] {historic['title']}",
                description=historic['description'],
                latitude=historic.get('lat'),
                longitude=historic.get('lon'),
                magnitude=historic.get('magnitude'),
                velocity_km_s=historic.get('velocity_km_s'),
                source="historic_database",
            ))

        # Classify events into Hopi circles zones
        zones = self._classify_into_zones(all_events)

        # Build scan result
        elapsed = time.monotonic() - start_time
        scan = HourlyScanResult(
            scan_id=scan_id,
            scan_timestamp=datetime.utcnow(),
            observatory_lat=self.observatory_lat,
            observatory_lon=self.observatory_lon,
            observatory_name=self.observatory_name,
            zones=zones,
            total_events=len(all_events),
            scan_duration_seconds=elapsed,
            prayer=self._generate_scan_prayer(),
            notes=self._generate_notes(all_events),
        )

        # Persist
        self._event_log.append_scan(scan)
        self._last_scan = scan

        # Callback
        if self._scan_callback:
            try:
                if asyncio.iscoroutinefunction(self._scan_callback):
                    await self._scan_callback(scan)
                else:
                    self._scan_callback(scan)
            except Exception as e:
                logger.error(f"Scan callback error: {e}")

        logger.info(
            f"Scan #{self._scan_count} complete: "
            f"{scan.total_events} events in {elapsed:.1f}s"
        )

        return scan

    async def _fetch_fireballs(self) -> List[SkyEvent]:
        """Fetch recent fireballs from CNEOS."""
        events = []
        try:
            fireballs = await self._cneos.fetch_fireballs(
                start_date=datetime.utcnow() - timedelta(days=1),
                end_date=datetime.utcnow(),
            )
            for fb in fireballs:
                # Check visibility from observatory
                if fb.latitude is not None and fb.longitude is not None:
                    visible = is_visible_from(
                        self.observatory_lat, self.observatory_lon,
                        fb.latitude, fb.longitude,
                    )
                else:
                    visible = False

                events.append(SkyEvent(
                    event_type=EventType.FIREBALL,
                    timestamp=fb.date,
                    title=f"Fireball at {fb.coordinates_str}",
                    description=(
                        f"CNEOS fireball at {fb.coordinates_str}, "
                        f"alt {fb.altitude_km or '?'} km, "
                        f"vel {fb.velocity_km_s or '?'} km/s"
                        f"{' [VISIBLE]' if visible else ''}"
                    ),
                    latitude=fb.latitude,
                    longitude=fb.longitude,
                    magnitude=fb.magnitude_estimate,
                    velocity_km_s=fb.velocity_km_s,
                    source="CNEOS",
                ))
        except Exception as e:
            logger.warning(f"Fireball fetch error: {e}")
        return events

    async def _fetch_neos(self) -> List[SkyEvent]:
        """Fetch today's NEO close approaches."""
        events = []
        try:
            today = date.today()
            neos = await self._neows.fetch_feed(
                start_date=today,
                end_date=today,
            )
            for neo in neos:
                events.append(SkyEvent(
                    event_type=EventType.NEO_APPROACH,
                    timestamp=neo.close_approach_datetime or datetime.combine(
                        neo.close_approach_date, datetime.min.time()
                    ),
                    title=f"NEO {neo.name}",
                    description=neo.to_log_entry(),
                    distance_km=neo.miss_distance_km,
                    velocity_km_s=neo.relative_velocity_km_s,
                    source="NeoWs",
                ))
        except Exception as e:
            logger.warning(f"NEO fetch error: {e}")
        return events

    def _check_showers(self) -> List[SkyEvent]:
        """Check for active meteor showers."""
        events = []
        active = self._shower_calendar.get_active_showers()
        for shower in active:
            events.append(SkyEvent(
                event_type=EventType.METEOR_SHOWER,
                timestamp=datetime.now(),
                title=f"Active Shower: {shower.name}",
                description=(
                    f"{shower.name} meteor shower active. "
                    f"ZHR: {shower.zhr}/hour. "
                    f"Radiant: {shower.radiant_constellation} "
                    f"({shower.radiant_ra}, {shower.radiant_dec}). "
                    f"Parent: {shower.parent_body}"
                ),
                source="ShowerCalendar",
            ))

        # Also check upcoming (within 7 days)
        upcoming = self._shower_calendar.get_upcoming_showers(days=7)
        for shower in upcoming:
            if not shower.is_active:
                days = shower.days_until_peak()
                events.append(SkyEvent(
                    event_type=EventType.METEOR_SHOWER,
                    timestamp=datetime.now(),
                    title=f"Upcoming: {shower.name} in {days} days",
                    description=(
                        f"{shower.name} peaks {shower.peak_start}. "
                        f"Expected ZHR: {shower.zhr}/hour."
                    ),
                    source="ShowerCalendar",
                ))

        return events

    def _classify_into_zones(self, events: List[SkyEvent]) -> List[ScanZoneResult]:
        """
        Classify events into Hopi circles spatial zones.

        Follows the scan pattern:
        starting_coords -> circles outward -> home_bases -> beyond
        """
        # Initialize zone buckets
        zone_events: dict = {zone: [] for zone in SpatialZone}
        zone_radii = {
            SpatialZone.STARTING_COORDS: 0,
            SpatialZone.CIRCLE_1: 10,
            SpatialZone.CIRCLE_2: 20,
            SpatialZone.CIRCLE_3: 40,
            SpatialZone.CIRCLE_4: 80,
            SpatialZone.CIRCLE_5: 160,
            SpatialZone.HOME_BASE: None,
            SpatialZone.BEYOND_CIRCLES: None,
            SpatialZone.GLOBAL: None,
        }

        # Track home base events separately with location names
        home_base_names: dict = {}

        for event in events:
            zone = classify_event_zone(
                event.latitude, event.longitude,
                self.observatory_lat, self.observatory_lon,
                self._search_pattern,
            )

            # Check if near a home base
            if event.has_coordinates:
                base_name = is_near_home_base(event.latitude, event.longitude)
                if base_name and base_name != self.observatory_name:
                    zone = SpatialZone.HOME_BASE
                    if base_name not in home_base_names:
                        home_base_names[base_name] = []
                    home_base_names[base_name].append(event)
                    continue

            zone_events[zone].append(event)

        # Build zone results in scan order
        results = []

        # Starting coords
        results.append(ScanZoneResult(
            zone=SpatialZone.STARTING_COORDS,
            zone_radius_miles=0,
            events=zone_events[SpatialZone.STARTING_COORDS],
            notes=f"Zenith at {self.observatory_name}",
        ))

        # Hopi circles (expanding)
        for zone_type in [SpatialZone.CIRCLE_1, SpatialZone.CIRCLE_2,
                          SpatialZone.CIRCLE_3, SpatialZone.CIRCLE_4,
                          SpatialZone.CIRCLE_5]:
            if zone_events[zone_type]:
                results.append(ScanZoneResult(
                    zone=zone_type,
                    zone_radius_miles=zone_radii[zone_type],
                    events=zone_events[zone_type],
                ))

        # Home bases
        for base_name, base_events in home_base_names.items():
            results.append(ScanZoneResult(
                zone=SpatialZone.HOME_BASE,
                zone_radius_miles=None,
                events=base_events,
                notes=base_name,
            ))

        # Beyond circles
        if zone_events[SpatialZone.BEYOND_CIRCLES]:
            results.append(ScanZoneResult(
                zone=SpatialZone.BEYOND_CIRCLES,
                zone_radius_miles=None,
                events=zone_events[SpatialZone.BEYOND_CIRCLES],
            ))

        # Global (non-spatial)
        if zone_events[SpatialZone.GLOBAL]:
            results.append(ScanZoneResult(
                zone=SpatialZone.GLOBAL,
                zone_radius_miles=None,
                events=zone_events[SpatialZone.GLOBAL],
                notes="Non-spatial / orbital events",
            ))

        return results

    def _generate_scan_prayer(self) -> str:
        """Generate a Lexicon prayer for the scan."""
        scans_today = len(self._event_log.get_todays_scans())
        events_today = self._event_log.get_total_events_today()

        return generate_status_prayer(
            active_windows=0,
            last_check=datetime.now(),
            known_fireballs=events_today,
            next_shower_name=None,
            next_shower_date=None,
        )

    def _generate_notes(self, events: List[SkyEvent]) -> str:
        """Generate scan notes."""
        parts = []

        fireball_count = sum(1 for e in events if e.event_type == EventType.FIREBALL)
        neo_count = sum(1 for e in events if e.event_type == EventType.NEO_APPROACH)
        shower_count = sum(1 for e in events if e.event_type == EventType.METEOR_SHOWER)
        historic_count = sum(1 for e in events if e.event_type == EventType.HISTORIC_TRACE
                            or '[HISTORIC]' in e.title)

        if fireball_count:
            parts.append(f"{fireball_count} fireball(s)")
        if neo_count:
            parts.append(f"{neo_count} NEO approach(es)")
        if shower_count:
            parts.append(f"{shower_count} shower event(s)")
        if historic_count:
            parts.append(f"{historic_count} historic trace(s)")

        return ", ".join(parts) if parts else "quiet skies"

    # =========================================================================
    # Public API
    # =========================================================================

    async def get_last_scan(self) -> Optional[HourlyScanResult]:
        """Get the most recent scan result."""
        return self._last_scan

    async def get_last_scan_report(self) -> str:
        """Get formatted report of last scan."""
        if self._last_scan:
            return format_scan_report(self._last_scan)
        return "No scans completed yet."

    def get_scan_count(self) -> int:
        """Get total number of scans performed this session."""
        return self._scan_count

    @property
    def is_running(self) -> bool:
        return self._running
