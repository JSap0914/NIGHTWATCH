"""
NIGHTWATCH Hourly Scanner
Systematic sky event search following the sacred pattern:

  1. Starting Coords — check the observatory location
  2. Hopi Circles — expand outward through concentric rings
  3. Home Bases — check all known locations
  4. New Days — scan for upcoming/recent events beyond circles

Events are marked along outward-going circles, building a complete
picture from center to horizon to world.

presa-nightwatch. velmu-sky. do-good-us.
"""

import asyncio
import logging
import math
import time
from datetime import datetime, timedelta
from typing import Optional, List, Tuple, Dict, Any

from .event_journal import (
    EventJournal,
    ScanRecord,
    SkyEvent,
    EventType,
    EventSource,
    ScanZone,
)
from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .hopi_circles import generate_hopi_circles, haversine_miles, generate_waypoints_on_circle
from .shower_calendar import ShowerCalendar, get_current_shower, get_next_major_shower
from .trajectory import is_visible_from, calculate_trajectory
from .lexicon_prayers import generate_prayer_of_finding, LexiconFormatter
from .watch_manager import WatchManager

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# Home base locations for systematic checking
HOME_BASES: Dict[str, Tuple[float, float]] = {
    'Nevada': (39.5, -117.0),
    'Aliso Viejo': (33.5676, -117.7256),
    'Astoria': (46.1879, -123.8313),
    'Phoenix': (33.4484, -112.0740),
    'Las Vegas': (36.1699, -115.1398),
}

# Hopi circle radii in miles (expanding pattern)
CIRCLE_RADII = [10.0, 20.0, 40.0, 80.0, 100.0]

# Map circle index to ScanZone
CIRCLE_ZONES = {
    0: ScanZone.CIRCLE_1,
    1: ScanZone.CIRCLE_2,
    2: ScanZone.CIRCLE_3,
    3: ScanZone.CIRCLE_4,
    4: ScanZone.CIRCLE_5,
}


def _classify_significance(
    fireball: Fireball,
    distance_mi: Optional[float] = None,
) -> str:
    """Classify event significance based on properties and proximity."""
    mag = fireball.magnitude_estimate
    energy = fireball.calculated_total_impact_energy_kt

    # Exceptional: daylight-visible or very high energy
    if mag is not None and mag < -15:
        return "exceptional"
    if energy is not None and energy > 1.0:
        return "exceptional"

    # Major: very bright, close, or with debris potential
    if mag is not None and mag < -10:
        return "major"
    if distance_mi is not None and distance_mi < 50:
        return "major"

    # Significant: bright or moderately close
    if mag is not None and mag < -6:
        return "significant"
    if distance_mi is not None and distance_mi < 200:
        return "significant"

    # Notable: detected with known coordinates
    if fireball.latitude is not None and fireball.longitude is not None:
        return "notable"

    return "routine"


def _classify_ams_significance(
    fireball: AMSFireball,
    distance_mi: Optional[float] = None,
) -> str:
    """Classify AMS event significance."""
    if fireball.debris_likely:
        return "major"
    if fireball.num_reports > 100:
        return "significant"
    if fireball.sound_reported:
        return "significant"
    if fireball.magnitude is not None and fireball.magnitude < -8:
        return "significant"
    if distance_mi is not None and distance_mi < 200:
        return "notable"
    if fireball.num_reports > 20:
        return "notable"
    return "routine"


def _bearing_degrees(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate bearing from point 1 to point 2 in degrees."""
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlon = lon2 - lon1
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    bearing = math.degrees(math.atan2(x, y))
    return (bearing + 360) % 360


def _determine_scan_zone(
    center_lat: float,
    center_lon: float,
    event_lat: float,
    event_lon: float,
) -> Tuple[ScanZone, float]:
    """Determine which hopi circle zone an event falls in."""
    distance = haversine_miles(center_lat, center_lon, event_lat, event_lon)

    if distance <= 1.0:
        return ScanZone.STARTING_COORDS, distance
    for i, radius in enumerate(CIRCLE_RADII):
        if distance <= radius:
            return CIRCLE_ZONES[i], distance
    return ScanZone.NEW_DAYS, distance


class HourlyScanner:
    """
    Performs systematic hourly scans of the sky event landscape.

    Scan pattern follows the sacred geometry:
    1. Starting Coords: Check observatory location for local events
    2. Hopi Circles: Expand outward through 5 concentric rings
    3. Home Bases: Check all known monitoring locations
    4. New Days: Scan for events beyond circles, upcoming threats

    Each scan produces a ScanRecord written to the EventJournal.
    """

    def __init__(
        self,
        center_lat: float = 39.5,
        center_lon: float = -117.0,
        center_name: str = "Nevada",
        journal: Optional[EventJournal] = None,
        cneos_client: Optional[CNEOSClient] = None,
        ams_client: Optional[AMSClient] = None,
        scan_interval_seconds: float = 3600.0,
    ):
        self.center_lat = center_lat
        self.center_lon = center_lon
        self.center_name = center_name

        self.journal = journal or EventJournal()
        self._cneos = cneos_client
        self._ams = ams_client
        self._owns_cneos = cneos_client is None
        self._owns_ams = ams_client is None
        self._shower_calendar = ShowerCalendar()

        self.scan_interval = scan_interval_seconds
        self._running = False
        self._scan_task: Optional[asyncio.Task] = None
        self._known_event_ids: set = set()

        # Space weather state
        self.current_kp_index: Optional[float] = None
        self.geomagnetic_storm_level: Optional[str] = None
        self.solar_wind_speed: Optional[float] = None

    async def start(self):
        """Start the hourly scanning loop."""
        if self._running:
            return

        # Create clients if not provided
        if self._cneos is None:
            self._cneos = CNEOSClient()
            self._owns_cneos = True
        if self._ams is None:
            self._ams = AMSClient()
            self._owns_ams = True

        self._running = True
        self._scan_task = asyncio.create_task(self._scan_loop())
        logger.info("Hourly scanner started")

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

        if self._owns_cneos and self._cneos:
            await self._cneos.close()
        if self._owns_ams and self._ams:
            await self._ams.close()

        logger.info("Hourly scanner stopped")

    async def _scan_loop(self):
        """Main scanning loop."""
        while self._running:
            try:
                await self.run_scan()
                await asyncio.sleep(self.scan_interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scan loop error: {e}", exc_info=True)
                await asyncio.sleep(300)  # Back off 5 min on error

    async def run_scan(self) -> ScanRecord:
        """
        Execute a single scan cycle following the sacred pattern.

        Returns:
            ScanRecord with all findings
        """
        start_time = time.monotonic()
        scan_time = datetime.now()
        scan_id = scan_time.strftime("%Y%m%d%H%M%S")

        logger.info(f"Beginning hourly scan {scan_id} from {self.center_name}")

        record = ScanRecord(
            scan_id=scan_id,
            scan_time=scan_time,
            center_lat=self.center_lat,
            center_lon=self.center_lon,
            center_name=self.center_name,
        )

        # Fetch all data sources in parallel
        cneos_fireballs, ams_fireballs = await self._fetch_all_sources()

        # === Phase 1: Starting Coords ===
        self._scan_starting_coords(record, cneos_fireballs, ams_fireballs)
        record.zones_scanned.append(ScanZone.STARTING_COORDS.value)

        # === Phase 2: Hopi Circles (outward expansion) ===
        self._scan_hopi_circles(record, cneos_fireballs, ams_fireballs)
        for i in range(5):
            record.zones_scanned.append(CIRCLE_ZONES[i].value)

        # === Phase 3: Home Bases ===
        self._scan_home_bases(record, cneos_fireballs, ams_fireballs)

        # === Phase 4: New Days ===
        self._scan_new_days(record, cneos_fireballs, ams_fireballs)
        record.zones_scanned.append(ScanZone.NEW_DAYS.value)

        # === Shower & Space Weather Context ===
        self._add_shower_context(record)
        self._add_space_weather_context(record)

        # Finalize
        record.scan_duration_seconds = time.monotonic() - start_time
        self.journal.record_scan(record)

        logger.info(
            f"Scan {scan_id} complete: {record.event_count} events in "
            f"{record.scan_duration_seconds:.1f}s"
        )

        return record

    async def _fetch_all_sources(
        self,
    ) -> Tuple[List[Fireball], List[AMSFireball]]:
        """Fetch data from all sources concurrently."""
        cneos_task = self._fetch_cneos()
        ams_task = self._fetch_ams()

        cneos_fireballs, ams_fireballs = await asyncio.gather(
            cneos_task, ams_task, return_exceptions=True
        )

        if isinstance(cneos_fireballs, Exception):
            logger.error(f"CNEOS fetch error: {cneos_fireballs}")
            cneos_fireballs = []
        if isinstance(ams_fireballs, Exception):
            logger.error(f"AMS fetch error: {ams_fireballs}")
            ams_fireballs = []

        return cneos_fireballs, ams_fireballs

    async def _fetch_cneos(self) -> List[Fireball]:
        """Fetch recent fireballs from NASA CNEOS."""
        if not self._cneos:
            return []
        try:
            return await self._cneos.fetch_fireballs(
                start_date=datetime.utcnow() - timedelta(days=7),
                end_date=datetime.utcnow(),
            )
        except Exception as e:
            logger.error(f"CNEOS fetch failed: {e}")
            return []

    async def _fetch_ams(self) -> List[AMSFireball]:
        """Fetch recent fireballs from American Meteor Society."""
        if not self._ams:
            return []
        try:
            return await self._ams.fetch_fireballs(
                start_date=datetime.utcnow() - timedelta(days=7),
                end_date=datetime.utcnow(),
            )
        except Exception as e:
            logger.error(f"AMS fetch failed: {e}")
            return []

    def _scan_starting_coords(
        self,
        record: ScanRecord,
        cneos: List[Fireball],
        ams: List[AMSFireball],
    ):
        """Phase 1: Check events at/near starting coordinates."""
        for fb in cneos:
            if fb.latitude is None or fb.longitude is None:
                continue
            dist = haversine_miles(self.center_lat, self.center_lon, fb.latitude, fb.longitude)
            if dist <= 1.0:
                event = self._cneos_to_event(fb, ScanZone.STARTING_COORDS, dist)
                if event.event_id not in self._known_event_ids:
                    record.events.append(event)
                    self._known_event_ids.add(event.event_id)

        for fb in ams:
            if fb.latitude is None or fb.longitude is None:
                continue
            dist = haversine_miles(self.center_lat, self.center_lon, fb.latitude, fb.longitude)
            if dist <= 1.0:
                event = self._ams_to_event(fb, ScanZone.STARTING_COORDS, dist)
                if event.event_id not in self._known_event_ids:
                    record.events.append(event)
                    self._known_event_ids.add(event.event_id)

    def _scan_hopi_circles(
        self,
        record: ScanRecord,
        cneos: List[Fireball],
        ams: List[AMSFireball],
    ):
        """Phase 2: Scan outward through hopi circles."""
        for fb in cneos:
            if fb.latitude is None or fb.longitude is None:
                continue

            zone, dist = _determine_scan_zone(
                self.center_lat, self.center_lon,
                fb.latitude, fb.longitude,
            )

            # Only circles (not starting_coords or new_days)
            if zone in CIRCLE_ZONES.values():
                event = self._cneos_to_event(fb, zone, dist)
                if event.event_id not in self._known_event_ids:
                    record.events.append(event)
                    self._known_event_ids.add(event.event_id)

        for fb in ams:
            if fb.latitude is None or fb.longitude is None:
                continue

            zone, dist = _determine_scan_zone(
                self.center_lat, self.center_lon,
                fb.latitude, fb.longitude,
            )

            if zone in CIRCLE_ZONES.values():
                event = self._ams_to_event(fb, zone, dist)
                if event.event_id not in self._known_event_ids:
                    record.events.append(event)
                    self._known_event_ids.add(event.event_id)

    def _scan_home_bases(
        self,
        record: ScanRecord,
        cneos: List[Fireball],
        ams: List[AMSFireball],
    ):
        """Phase 3: Check events near each home base."""
        for base_name, (base_lat, base_lon) in HOME_BASES.items():
            record.home_bases_checked.append(base_name)

            for fb in cneos:
                if fb.latitude is None or fb.longitude is None:
                    continue

                dist = haversine_miles(base_lat, base_lon, fb.latitude, fb.longitude)
                if dist <= 200.0:  # 200 mile visibility radius from home base
                    event = self._cneos_to_event(fb, ScanZone.HOME_BASE, dist)
                    event.home_base_name = base_name
                    if event.event_id not in self._known_event_ids:
                        record.events.append(event)
                        self._known_event_ids.add(event.event_id)

            for fb in ams:
                if fb.latitude is None or fb.longitude is None:
                    continue

                dist = haversine_miles(base_lat, base_lon, fb.latitude, fb.longitude)
                if dist <= 200.0:
                    event = self._ams_to_event(fb, ScanZone.HOME_BASE, dist)
                    event.home_base_name = base_name
                    if event.event_id not in self._known_event_ids:
                        record.events.append(event)
                        self._known_event_ids.add(event.event_id)

    def _scan_new_days(
        self,
        record: ScanRecord,
        cneos: List[Fireball],
        ams: List[AMSFireball],
    ):
        """Phase 4: Scan for events beyond circles (global notable events)."""
        for fb in cneos:
            fb_id = fb.fireball_id
            if fb_id in self._known_event_ids:
                continue
            if fb.latitude is None or fb.longitude is None:
                continue

            dist = haversine_miles(
                self.center_lat, self.center_lon,
                fb.latitude, fb.longitude,
            )

            # Only include if beyond circles and significant enough
            significance = _classify_significance(fb, dist)
            if significance in ("significant", "major", "exceptional"):
                event = self._cneos_to_event(fb, ScanZone.NEW_DAYS, dist)
                record.events.append(event)
                self._known_event_ids.add(event.event_id)

        for fb in ams:
            ams_id = f"ams_{fb.event_id}"
            if ams_id in self._known_event_ids:
                continue
            if fb.latitude is None or fb.longitude is None:
                continue

            dist = haversine_miles(
                self.center_lat, self.center_lon,
                fb.latitude, fb.longitude,
            )

            significance = _classify_ams_significance(fb, dist)
            if significance in ("significant", "major", "exceptional"):
                event = self._ams_to_event(fb, ScanZone.NEW_DAYS, dist)
                record.events.append(event)
                self._known_event_ids.add(event.event_id)

    def _add_shower_context(self, record: ScanRecord):
        """Add meteor shower context to scan record."""
        active = self._shower_calendar.get_active_showers()
        for shower in active:
            record.active_showers.append(shower.name)

        upcoming = self._shower_calendar.get_upcoming_showers(days=30)
        if upcoming:
            next_shower = upcoming[0]
            days = next_shower.days_until_peak()
            if days > 0:
                record.notes.append(
                    f"Next shower: {next_shower.name} in {days} days "
                    f"(ZHR {next_shower.zhr})"
                )

    def _add_space_weather_context(self, record: ScanRecord):
        """Add space weather context to scan record."""
        parts = []
        if self.geomagnetic_storm_level:
            parts.append(f"geomagnetic: {self.geomagnetic_storm_level}")
        if self.current_kp_index is not None:
            parts.append(f"Kp: {self.current_kp_index:.0f}")
        if self.solar_wind_speed is not None:
            parts.append(f"solar-wind: {self.solar_wind_speed:.0f} km/s")

        record.space_weather_summary = ", ".join(parts) if parts else "nominal"

    def update_space_weather(
        self,
        kp_index: Optional[float] = None,
        storm_level: Optional[str] = None,
        solar_wind_speed: Optional[float] = None,
    ):
        """Update space weather state from external source."""
        if kp_index is not None:
            self.current_kp_index = kp_index
        if storm_level is not None:
            self.geomagnetic_storm_level = storm_level
        if solar_wind_speed is not None:
            self.solar_wind_speed = solar_wind_speed

    def _cneos_to_event(
        self,
        fb: Fireball,
        zone: ScanZone,
        distance_mi: float,
    ) -> SkyEvent:
        """Convert a CNEOS fireball to a SkyEvent."""
        significance = _classify_significance(fb, distance_mi)
        bearing = _bearing_degrees(
            self.center_lat, self.center_lon,
            fb.latitude, fb.longitude,
        ) if fb.latitude and fb.longitude else None

        mag_str = f" mag {fb.magnitude_estimate:.0f}" if fb.magnitude_estimate else ""
        coord_str = fb.coordinates_str
        desc = f"CNEOS fireball at {coord_str}{mag_str}, {distance_mi:.0f}mi from center"

        return SkyEvent(
            event_id=fb.fireball_id,
            event_type=EventType.FIREBALL,
            source=EventSource.NASA_CNEOS,
            timestamp=fb.date,
            scan_zone=zone,
            latitude=fb.latitude,
            longitude=fb.longitude,
            altitude_km=fb.altitude_km,
            magnitude=fb.magnitude_estimate,
            velocity_km_s=fb.velocity_km_s,
            energy_kt=fb.calculated_total_impact_energy_kt,
            significance=significance,
            description=desc,
            distance_from_center_mi=distance_mi,
            bearing_from_center_deg=bearing,
        )

    def _ams_to_event(
        self,
        fb: AMSFireball,
        zone: ScanZone,
        distance_mi: float,
    ) -> SkyEvent:
        """Convert an AMS fireball to a SkyEvent."""
        significance = _classify_ams_significance(fb, distance_mi)
        bearing = _bearing_degrees(
            self.center_lat, self.center_lon,
            fb.latitude, fb.longitude,
        ) if fb.latitude and fb.longitude else None

        desc_parts = [f"AMS event #{fb.event_id}"]
        if fb.num_reports > 1:
            desc_parts.append(f"{fb.num_reports} reports")
        if fb.magnitude:
            desc_parts.append(f"mag {fb.magnitude:.0f}")
        desc_parts.append(f"{distance_mi:.0f}mi from center")
        if fb.sound_reported:
            desc_parts.append("sonic boom")
        if fb.debris_likely:
            desc_parts.append("DEBRIS LIKELY")
        desc = ", ".join(desc_parts)

        return SkyEvent(
            event_id=f"ams_{fb.event_id}",
            event_type=EventType.BOLIDE if fb.debris_likely else EventType.FIREBALL,
            source=EventSource.AMS,
            timestamp=fb.date,
            scan_zone=zone,
            latitude=fb.latitude,
            longitude=fb.longitude,
            magnitude=fb.magnitude,
            velocity_km_s=None,
            duration_seconds=fb.duration_seconds,
            significance=significance,
            description=desc,
            distance_from_center_mi=distance_mi,
            bearing_from_center_deg=bearing,
            details={
                'num_reports': fb.num_reports,
                'direction': fb.direction,
                'terminal_flash': fb.terminal_flash,
                'fragmentation': fb.fragmentation,
                'sound_reported': fb.sound_reported,
            },
        )

    def get_scan_summary(self) -> str:
        """Get a summary of the most recent scan in Lexicon format."""
        recent = self.journal.get_recent_scans(count=1)
        if not recent:
            return "nightwatch-scanner.\nne-scans-yet.\npresa-when-called."
        return recent[0].to_lexicon_summary()
