"""
NIGHTWATCH Hourly Report Generator
Structured scan reports following the hopi circles pattern.

Pattern: starting coords → hopi circles → home bases → new days

Each hourly scan:
1. Begins at starting coordinates (observer location)
2. Expands through concentric hopi circles, marking events at each radius
3. Summarizes at home base
4. Marks day transitions
"""

import logging
from datetime import datetime, timedelta
from typing import Optional, List, Tuple

from .event_journal import (
    EventJournal,
    EventType,
    ScanRegion,
    JournalEntry,
    HourlyScanResult,
)
from .fireball_client import CNEOSClient, Fireball
from .neo_client import NEOClient, CloseApproach
from .shower_calendar import ShowerCalendar, MeteorShower
from .hopi_circles import generate_hopi_circles, haversine_miles
from .trajectory import is_visible_from

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


def _assign_scan_region(
    event_lat: Optional[float],
    event_lon: Optional[float],
    observer_lat: float,
    observer_lon: float,
) -> str:
    """
    Assign an event to a scan region based on distance from observer.

    Returns the appropriate ScanRegion value based on which
    hopi circle the event falls within.
    """
    if event_lat is None or event_lon is None:
        return ScanRegion.HOME_BASE.value

    distance = haversine_miles(observer_lat, observer_lon, event_lat, event_lon)

    if distance <= 10:
        return ScanRegion.CIRCLE_1.value
    elif distance <= 20:
        return ScanRegion.CIRCLE_2.value
    elif distance <= 40:
        return ScanRegion.CIRCLE_3.value
    elif distance <= 80:
        return ScanRegion.CIRCLE_4.value
    elif distance <= 100:
        return ScanRegion.CIRCLE_5.value
    else:
        # Beyond hopi circles — still record at home base level
        return ScanRegion.HOME_BASE.value


def _fireball_to_entry(
    fb: Fireball, observer_lat: float, observer_lon: float
) -> JournalEntry:
    """Convert a Fireball to a JournalEntry."""
    region = _assign_scan_region(
        fb.latitude, fb.longitude, observer_lat, observer_lon
    )

    mag_str = f"mag {fb.magnitude_estimate:.0f}" if fb.magnitude_estimate else "mag unknown"

    return JournalEntry(
        timestamp=fb.date.isoformat(),
        event_type=EventType.FIREBALL.value,
        scan_region=region,
        title=f"luminara-flash at {fb.coordinates_str} ({mag_str})",
        coordinates_lat=fb.latitude,
        coordinates_lon=fb.longitude,
        details={
            "altitude_km": fb.altitude_km,
            "velocity_km_s": fb.velocity_km_s,
            "energy_j": fb.total_radiated_energy_j,
            "impact_energy_kt": fb.calculated_total_impact_energy_kt,
            "magnitude_estimate": fb.magnitude_estimate,
        },
        prayer_fragment=f"luminara: {fb.coordinates_str}",
        source="cneos",
    )


def _neo_to_entry(
    neo: CloseApproach, observer_lat: float, observer_lon: float
) -> JournalEntry:
    """Convert a CloseApproach to a JournalEntry."""
    return JournalEntry(
        timestamp=neo.close_approach_date.isoformat(),
        event_type=EventType.NEO_APPROACH.value,
        scan_region=ScanRegion.HOME_BASE.value,  # NEOs are sky-wide events
        title=f"neo-passing: {neo.designation} at {neo.distance_lunar:.1f} LD ({neo.size_category})",
        coordinates_lat=observer_lat,  # Observed from home
        coordinates_lon=observer_lon,
        details={
            "designation": neo.designation,
            "distance_au": neo.distance_au,
            "distance_km": neo.distance_km,
            "distance_lunar": neo.distance_lunar,
            "velocity_km_s": neo.relative_velocity_km_s,
            "h_magnitude": neo.absolute_magnitude_h,
            "diameter_min_m": neo.estimated_diameter_min_m,
            "diameter_max_m": neo.estimated_diameter_max_m,
            "size_category": neo.size_category,
            "threat_level": neo.threat_level,
        },
        prayer_fragment=f"neo-wit: {neo.summary_str}",
        source="cneos-cad",
    )


def _shower_to_entry(
    shower: MeteorShower, is_active: bool, observer_lat: float, observer_lon: float
) -> JournalEntry:
    """Convert a MeteorShower to a JournalEntry."""
    event_type = EventType.SHOWER_ACTIVE if is_active else EventType.SHOWER_UPCOMING

    if is_active:
        title = f"shower-active: {shower.name} (ZHR {shower.zhr})"
        fragment = f"shower-wit: {shower.name} raining, {shower.zhr}/hour"
    else:
        days = shower.days_until_peak()
        title = f"shower-upcoming: {shower.name} in {days} days"
        fragment = f"shower-coming: {shower.name}, {days} days"

    return JournalEntry(
        timestamp=datetime.utcnow().isoformat(),
        event_type=event_type.value,
        scan_region=ScanRegion.HOME_BASE.value,
        title=title,
        coordinates_lat=observer_lat,
        coordinates_lon=observer_lon,
        details={
            "name": shower.name,
            "peak_start": shower.peak_start.isoformat(),
            "peak_end": shower.peak_end.isoformat(),
            "zhr": shower.zhr,
            "radiant_constellation": shower.radiant_constellation,
            "velocity_km_s": shower.velocity_km_s,
            "parent_body": shower.parent_body,
            "is_active": is_active,
            "days_until_peak": shower.days_until_peak(),
        },
        prayer_fragment=fragment,
        source="shower-calendar",
    )


class HourlyReportGenerator:
    """
    Generates structured hourly scan reports.

    Follows the hopi circles scan pattern:
    1. Start at observer coordinates
    2. Check each expanding circle for events
    3. Summarize at home base
    4. Mark day transitions

    Integrates data from:
    - CNEOS Fireball API (recent fireballs)
    - CNEOS CAD API (near-Earth object close approaches)
    - Shower calendar (active/upcoming meteor showers)
    """

    def __init__(
        self,
        observer_lat: float = 39.5,
        observer_lon: float = -117.0,
        location_name: str = "Nevada",
        journal: Optional[EventJournal] = None,
    ):
        self.observer_lat = observer_lat
        self.observer_lon = observer_lon
        self.location_name = location_name
        self.journal = journal or EventJournal()
        self.shower_calendar = ShowerCalendar()

    async def generate_hourly_scan(
        self,
        cneos_client: Optional[CNEOSClient] = None,
        neo_client: Optional[NEOClient] = None,
        include_neo: bool = True,
        fireball_days: int = 1,
    ) -> HourlyScanResult:
        """
        Perform a full hourly scan and generate report.

        Args:
            cneos_client: CNEOS fireball client (created if None)
            neo_client: NEO close approach client (created if None)
            include_neo: Whether to include NEO close approach data
            fireball_days: How many days of fireball data to check

        Returns:
            HourlyScanResult with all findings
        """
        scan = HourlyScanResult(
            scan_time=datetime.utcnow(),
            observer_lat=self.observer_lat,
            observer_lon=self.observer_lon,
            location_name=self.location_name,
        )

        # Phase 1: Starting coords — check fireballs
        own_cneos = cneos_client is None
        if own_cneos:
            cneos_client = CNEOSClient()

        try:
            fireballs = await cneos_client.fetch_fireballs(
                start_date=datetime.utcnow() - timedelta(days=fireball_days),
            )
            for fb in fireballs:
                # Check visibility from observer
                if fb.latitude is not None and fb.longitude is not None:
                    visible = is_visible_from(
                        self.observer_lat,
                        self.observer_lon,
                        fb.latitude,
                        fb.longitude,
                    )
                    if visible:
                        entry = _fireball_to_entry(
                            fb, self.observer_lat, self.observer_lon
                        )
                        scan.entries.append(entry)
                        scan.fireballs_found += 1
        except Exception as e:
            scan.api_errors.append(f"CNEOS fireball: {e}")
            logger.warning(f"CNEOS fireball fetch failed: {e}")
        finally:
            if own_cneos:
                await cneos_client.close()

        # Phase 2: Hopi circles — check NEO approaches
        if include_neo:
            own_neo = neo_client is None
            if own_neo:
                neo_client = NEOClient()

            try:
                approaches = await neo_client.fetch_today()
                for neo in approaches:
                    entry = _neo_to_entry(
                        neo, self.observer_lat, self.observer_lon
                    )
                    scan.entries.append(entry)
                    scan.neo_approaches_found += 1
            except Exception as e:
                scan.api_errors.append(f"CNEOS CAD: {e}")
                logger.warning(f"NEO approach fetch failed: {e}")
            finally:
                if own_neo:
                    await neo_client.close()

        # Phase 3: Home base — check shower calendar
        active_showers = self.shower_calendar.get_active_showers()
        for shower in active_showers:
            entry = _shower_to_entry(
                shower, True, self.observer_lat, self.observer_lon
            )
            scan.entries.append(entry)
            scan.active_showers += 1

        # Also note upcoming showers within 30 days
        upcoming = self.shower_calendar.get_upcoming_showers(days=30)
        for shower in upcoming:
            if not shower.is_active:
                entry = _shower_to_entry(
                    shower, False, self.observer_lat, self.observer_lon
                )
                scan.entries.append(entry)

        # Phase 4: New day marker if needed
        last_scan = self.journal.get_latest_scan()
        if last_scan:
            last_time = last_scan.get("scan_time", "")
            try:
                last_dt = datetime.fromisoformat(last_time)
                if last_dt.date() != scan.scan_time.date():
                    day_entry = JournalEntry(
                        timestamp=scan.scan_time.isoformat(),
                        event_type=EventType.HOURLY_SCAN.value,
                        scan_region=ScanRegion.NEW_DAY.value,
                        title=f"new-day: {scan.scan_time.strftime('%Y-%m-%d')}",
                        coordinates_lat=self.observer_lat,
                        coordinates_lon=self.observer_lon,
                        details={"day": scan.scan_time.strftime("%Y-%m-%d")},
                        prayer_fragment="wak-new-day.",
                        source="nightwatch-scanner",
                    )
                    scan.entries.insert(0, day_entry)
            except (ValueError, TypeError):
                pass

        # Record to journal
        self.journal.record_scan(scan)

        logger.info(
            f"Hourly scan complete: {scan.total_events} events "
            f"({scan.fireballs_found} fireballs, "
            f"{scan.neo_approaches_found} NEOs, "
            f"{scan.active_showers} showers)"
        )

        return scan

    def generate_hopi_circles_overlay(
        self,
        fireballs: List[Fireball],
    ) -> str:
        """
        Generate a text visualization of fireballs overlaid on hopi circles.

        Shows which search circles contain detected fireballs,
        marking events along the outward-going circles.

        Args:
            fireballs: List of detected fireballs

        Returns:
            Text report with hopi circles overlay
        """
        pattern = generate_hopi_circles(
            self.observer_lat,
            self.observer_lon,
            initial_radius_miles=10,
            expansion_factor=2,
            max_radius_miles=100,
            num_circles=5,
        )

        lines = []
        lines.append(
            f"hopi-circles from {self.location_name} "
            f"({abs(self.observer_lat):.1f}{'N' if self.observer_lat >= 0 else 'S'} "
            f"{abs(self.observer_lon):.1f}{'W' if self.observer_lon < 0 else 'E'})"
        )
        lines.append("")

        for circle in pattern.circles:
            events_in_circle = []
            for fb in fireballs:
                if fb.latitude is None or fb.longitude is None:
                    continue
                dist = haversine_miles(
                    circle.center_lat,
                    circle.center_lon,
                    fb.latitude,
                    fb.longitude,
                )
                # Check if in this ring (between this circle and the previous)
                prev_radius = (
                    pattern.circles[circle.priority - 2].radius_miles
                    if circle.priority > 1
                    else 0
                )
                if prev_radius < dist <= circle.radius_miles:
                    events_in_circle.append(fb)

            marker = "*" if events_in_circle else "."
            lines.append(
                f"  circle-{circle.priority} "
                f"({circle.radius_miles:.0f} mi) [{marker}] "
                f"{len(events_in_circle)} events"
            )
            for fb in events_in_circle:
                lines.append(
                    f"    luminara: {fb.coordinates_str} "
                    f"v={fb.velocity_km_s or '?'} km/s"
                )

        lines.append("")
        lines.append(f"total-area: {pattern.total_area_sq_miles:.0f} sq mi")

        return "\n".join(lines)
