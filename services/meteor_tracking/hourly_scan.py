"""
NIGHTWATCH Hourly Sky Scan Report Generator
Systematic scan from starting coords through Hopi circles outward.

Pattern: starting coords -> hopi circles -> home bases -> new days
Each scan marks events along outward-going circles from the home base.

This is the heartbeat of NIGHTWATCH awareness - an hourly sweep of
all known data sources, organized spatially from home outward.
"""

import asyncio
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, List, Tuple

from .hopi_circles import (
    SearchCircle,
    SearchPattern,
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
)
from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .neo_client import CNEOSCloseApproachClient, CloseApproach
from .space_weather import SpaceWeatherClient, SpaceWeatherSummary
from .shower_calendar import ShowerCalendar, MeteorShower
from .lexicon_prayers import LexiconFormatter

logger = logging.getLogger("NIGHTWATCH.HourlyScan")


@dataclass
class ScanEvent:
    """An event detected during the hourly scan."""
    category: str  # FIREBALL, NEO, SHOWER, SPACE_WEATHER, AURORA
    priority: int  # 1=highest (ALERT), 5=lowest (INFO)
    name: str
    description: str
    distance_miles: Optional[float]  # Distance from home base (None=overhead/global)
    circle_number: Optional[int]  # Which Hopi circle it falls in (None=global)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    timestamp: Optional[datetime] = None
    data: Optional[dict] = field(default_factory=dict)

    @property
    def priority_label(self) -> str:
        labels = {1: "ALERT", 2: "HIGH", 3: "MEDIUM", 4: "LOW", 5: "INFO"}
        return labels.get(self.priority, "INFO")

    def to_lexicon_line(self) -> str:
        """Format as a single Lexicon scan entry."""
        dist_str = f"{self.distance_miles:.0f}mi" if self.distance_miles else "overhead"
        circle_str = f"circle-{self.circle_number}" if self.circle_number else "all-circles"
        return f"  scan-{self.category.lower()}: {self.name} ({dist_str}, {circle_str}) [{self.priority_label}]"


@dataclass
class HourlyScanReport:
    """Complete hourly scan report organized by Hopi circle."""
    timestamp: datetime
    home_lat: float
    home_lon: float
    home_name: str
    scan_pattern: SearchPattern
    events: List[ScanEvent] = field(default_factory=list)
    space_weather: Optional[SpaceWeatherSummary] = None
    active_showers: List[MeteorShower] = field(default_factory=list)
    upcoming_showers: List[MeteorShower] = field(default_factory=list)
    neo_approaches: List[CloseApproach] = field(default_factory=list)
    fireballs_24h: List[Fireball] = field(default_factory=list)

    @property
    def event_count(self) -> int:
        return len(self.events)

    @property
    def alert_count(self) -> int:
        return sum(1 for e in self.events if e.priority <= 2)

    def events_in_circle(self, circle_num: int) -> List[ScanEvent]:
        """Get events within a specific Hopi circle."""
        return [e for e in self.events if e.circle_number == circle_num]

    def events_beyond_circles(self) -> List[ScanEvent]:
        """Get events beyond the scan pattern."""
        return [e for e in self.events if e.circle_number is None and e.distance_miles is not None]

    def global_events(self) -> List[ScanEvent]:
        """Get events that apply everywhere (overhead, space weather)."""
        return [e for e in self.events if e.distance_miles is None]

    def to_lexicon(self) -> str:
        """Generate full Lexicon-format scan report."""
        fmt = LexiconFormatter()
        lines = []

        # Header
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.timestamp.strftime('%Y-%m-%d %H:%M UTC')}")
        coords = fmt.format_coordinates(self.home_lat, self.home_lon)
        lines.append(f"home-base: {self.home_name} ({coords})")
        lines.append(f"events-found: {self.event_count}")
        if self.alert_count > 0:
            lines.append(f"alerts-active: {self.alert_count}")
        lines.append("")

        # Global events (space weather, overhead NEOs)
        global_evts = self.global_events()
        if global_evts:
            lines.append("--- all-sky ---")
            for event in sorted(global_evts, key=lambda e: e.priority):
                lines.append(event.to_lexicon_line())
            lines.append("")

        # Circle-by-circle sweep
        for circle in self.scan_pattern.circles:
            circle_events = self.events_in_circle(circle.priority)
            status = "clear" if not circle_events else f"{len(circle_events)} events"
            lines.append(
                f"--- circle-{circle.priority} ({circle.radius_miles:.0f}mi) --- [{status}]"
            )
            if circle_events:
                for event in sorted(circle_events, key=lambda e: e.priority):
                    lines.append(event.to_lexicon_line())
            else:
                lines.append("  scan-clear.")
            lines.append("")

        # Beyond circles
        beyond = self.events_beyond_circles()
        if beyond:
            lines.append(f"--- beyond-circles (>{self.scan_pattern.max_radius_miles:.0f}mi) ---")
            for event in sorted(beyond, key=lambda e: e.priority):
                lines.append(event.to_lexicon_line())
            lines.append("")

        # Space weather summary
        if self.space_weather:
            lines.append("--- space-weather ---")
            if self.space_weather.current_kp:
                lines.append(
                    f"  kp: {self.space_weather.current_kp.kp:.1f}"
                    f" ({self.space_weather.geomagnetic_level.label})"
                )
            lines.append(f"  observation-impact: {self.space_weather.observation_impact}")
            lines.append("")

        # Upcoming showers
        if self.upcoming_showers:
            lines.append("--- upcoming-showers ---")
            for shower in self.upcoming_showers[:3]:
                days = shower.days_until_peak()
                lines.append(
                    f"  {shower.name}: {shower.peak_start} "
                    f"(+{days}d, ZHR {shower.zhr})"
                )
            lines.append("")

        # Closing
        lines.append("scan-complete.")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")

        return "\n".join(lines)

    def to_summary(self) -> str:
        """Generate a brief summary for voice output."""
        parts = [f"Hourly scan complete. {self.event_count} events detected."]

        if self.alert_count > 0:
            parts.append(f"{self.alert_count} alerts active.")

        alerts = [e for e in self.events if e.priority <= 2]
        for alert in alerts[:3]:
            parts.append(f"{alert.priority_label}: {alert.name}.")

        if self.space_weather and self.space_weather.geomagnetic_level.value >= 5:
            parts.append(
                f"Space weather: {self.space_weather.geomagnetic_level.label}."
            )

        if self.upcoming_showers:
            next_s = self.upcoming_showers[0]
            days = next_s.days_until_peak()
            if days <= 7:
                parts.append(f"Next shower: {next_s.name} in {days} days.")

        return " ".join(parts)


class HourlyScanRunner:
    """
    Runs the hourly sky scan from home base through Hopi circles.

    Pattern:
    1. Start at home coordinates
    2. Check global conditions (space weather, overhead objects)
    3. Sweep through expanding Hopi circles
    4. Mark events at their distance/circle position
    5. Check beyond-circle events for completeness
    6. Generate Lexicon report
    """

    def __init__(
        self,
        home_lat: float = 38.9,
        home_lon: float = -117.4,
        home_name: str = "Nevada",
        scan_radii: Optional[List[float]] = None,
    ):
        self.home_lat = home_lat
        self.home_lon = home_lon
        self.home_name = home_name
        self.scan_radii = scan_radii or [10, 20, 40, 80, 160]

        # Clients (initialized lazily)
        self._cneos_fireball: Optional[CNEOSClient] = None
        self._cneos_neo: Optional[CNEOSCloseApproachClient] = None
        self._space_weather: Optional[SpaceWeatherClient] = None
        self._shower_calendar = ShowerCalendar()

    async def run_scan(self) -> HourlyScanReport:
        """
        Execute a complete hourly scan.

        Returns:
            HourlyScanReport with all findings organized by circle
        """
        logger.info(f"Starting hourly scan from {self.home_name} "
                     f"({self.home_lat:.1f}N, {abs(self.home_lon):.1f}W)")

        # Generate scan pattern
        pattern = generate_hopi_circles(
            center_lat=self.home_lat,
            center_lon=self.home_lon,
            initial_radius_miles=self.scan_radii[0],
            expansion_factor=self.scan_radii[1] / self.scan_radii[0],
            max_radius_miles=self.scan_radii[-1],
            num_circles=len(self.scan_radii),
        )

        report = HourlyScanReport(
            timestamp=datetime.utcnow(),
            home_lat=self.home_lat,
            home_lon=self.home_lon,
            home_name=self.home_name,
            scan_pattern=pattern,
        )

        # Run all data fetches concurrently
        results = await asyncio.gather(
            self._scan_fireballs(),
            self._scan_neo_approaches(),
            self._scan_space_weather(),
            self._scan_showers(),
            return_exceptions=True,
        )

        fireballs, neo_approaches, space_weather, showers = results

        # Process fireballs
        if isinstance(fireballs, list):
            report.fireballs_24h = fireballs
            for fb in fireballs:
                event = self._fireball_to_event(fb, pattern)
                if event:
                    report.events.append(event)

        # Process NEO approaches
        if isinstance(neo_approaches, list):
            report.neo_approaches = neo_approaches
            for neo in neo_approaches:
                event = self._neo_to_event(neo)
                report.events.append(event)

        # Process space weather
        if isinstance(space_weather, SpaceWeatherSummary):
            report.space_weather = space_weather
            sw_events = self._space_weather_to_events(space_weather)
            report.events.extend(sw_events)

        # Process showers
        if isinstance(showers, tuple):
            active, upcoming = showers
            report.active_showers = active
            report.upcoming_showers = upcoming
            for shower in active:
                event = self._shower_to_event(shower)
                report.events.append(event)

        # Sort events by priority
        report.events.sort(key=lambda e: e.priority)

        logger.info(
            f"Scan complete: {report.event_count} events, "
            f"{report.alert_count} alerts"
        )

        return report

    async def _scan_fireballs(self) -> List[Fireball]:
        """Fetch fireballs from the last 48 hours."""
        try:
            client = CNEOSClient()
            try:
                start = datetime.utcnow() - timedelta(hours=48)
                return await client.fetch_fireballs(start_date=start)
            finally:
                await client.close()
        except Exception as e:
            logger.error(f"Fireball scan error: {e}")
            return []

    async def _scan_neo_approaches(self) -> List[CloseApproach]:
        """Fetch NEO close approaches for the next 7 days."""
        try:
            client = CNEOSCloseApproachClient()
            try:
                return await client.fetch_this_week()
            finally:
                await client.close()
        except Exception as e:
            logger.error(f"NEO scan error: {e}")
            return []

    async def _scan_space_weather(self) -> SpaceWeatherSummary:
        """Fetch current space weather conditions."""
        try:
            client = SpaceWeatherClient(site_latitude=self.home_lat)
            try:
                return await client.get_summary()
            finally:
                await client.close()
        except Exception as e:
            logger.error(f"Space weather scan error: {e}")
            return SpaceWeatherSummary(timestamp=datetime.utcnow())

    async def _scan_showers(self) -> Tuple[List[MeteorShower], List[MeteorShower]]:
        """Check for active and upcoming meteor showers."""
        active = self._shower_calendar.get_active_showers()
        upcoming = self._shower_calendar.get_upcoming_showers(days=30)
        return active, upcoming

    def _fireball_to_event(
        self, fb: Fireball, pattern: SearchPattern
    ) -> Optional[ScanEvent]:
        """Convert a fireball to a scan event with circle assignment."""
        if fb.latitude is None or fb.longitude is None:
            return None

        distance = haversine_miles(
            self.home_lat, self.home_lon,
            fb.latitude, fb.longitude,
        )

        circle_num = self._assign_circle(distance, pattern)

        # Priority based on distance and brightness
        priority = 3  # MEDIUM default
        if distance < 100:
            priority = 1  # ALERT - very close fireball
        elif distance < 500:
            priority = 2  # HIGH
        if fb.magnitude_estimate and fb.magnitude_estimate < -10:
            priority = min(priority, 2)  # At least HIGH for very bright

        fmt = LexiconFormatter()
        coords = fmt.format_coordinates(fb.latitude, fb.longitude)
        mag_str = f"mag {fb.magnitude_estimate:.0f}" if fb.magnitude_estimate else "mag unknown"

        return ScanEvent(
            category="FIREBALL",
            priority=priority,
            name=f"Fireball {coords}",
            description=f"{mag_str}, {fb.velocity_km_s or '?'} km/s at {fb.date}",
            distance_miles=distance,
            circle_number=circle_num,
            latitude=fb.latitude,
            longitude=fb.longitude,
            timestamp=fb.date,
            data={
                "energy_kt": fb.calculated_total_impact_energy_kt,
                "altitude_km": fb.altitude_km,
                "velocity_km_s": fb.velocity_km_s,
            },
        )

    def _neo_to_event(self, neo: CloseApproach) -> ScanEvent:
        """Convert a NEO close approach to a scan event."""
        # NEOs are overhead/orbital - no ground distance
        priority = 5  # INFO default
        if neo.is_potentially_hazardous:
            priority = 1  # ALERT
        elif neo.threat_level == "VERY CLOSE":
            priority = 2  # HIGH
        elif neo.threat_level == "CLOSE":
            priority = 3  # MEDIUM
        elif neo.threat_level == "MODERATE":
            priority = 4  # LOW

        return ScanEvent(
            category="NEO",
            priority=priority,
            name=f"Asteroid {neo.designation}",
            description=(
                f"{neo.distance_str}, {neo.velocity_km_s:.1f} km/s, "
                f"{neo.diameter_str}"
            ),
            distance_miles=None,  # Orbital - no ground distance
            circle_number=None,  # Applies everywhere
            timestamp=neo.close_approach_date,
            data={
                "distance_au": neo.distance_au,
                "distance_ld": neo.distance_lunar,
                "velocity_km_s": neo.velocity_km_s,
                "diameter_str": neo.diameter_str,
                "threat_level": neo.threat_level,
            },
        )

    def _space_weather_to_events(
        self, summary: SpaceWeatherSummary
    ) -> List[ScanEvent]:
        """Convert space weather summary to scan events."""
        events = []

        if summary.geomagnetic_level.value >= 5:
            priority = 2 if summary.geomagnetic_level.value >= 7 else 3
            events.append(ScanEvent(
                category="SPACE_WEATHER",
                priority=priority,
                name=summary.geomagnetic_level.label,
                description=summary.observation_impact,
                distance_miles=None,
                circle_number=None,
                timestamp=summary.timestamp,
            ))

        if summary.aurora_possible_at_site:
            events.append(ScanEvent(
                category="AURORA",
                priority=3,
                name="Aurora possible at site",
                description=(
                    f"Kp {summary.current_kp.kp:.0f} - "
                    f"aurora visibility threshold reached for "
                    f"{self.home_lat:.0f}N"
                ),
                distance_miles=None,
                circle_number=None,
                timestamp=summary.timestamp,
            ))

        if summary.tracking_affected:
            events.append(ScanEvent(
                category="SPACE_WEATHER",
                priority=2,
                name="Tracking interference warning",
                description="Geomagnetic activity may affect mount tracking accuracy",
                distance_miles=None,
                circle_number=None,
                timestamp=summary.timestamp,
            ))

        for alert_text in summary.alerts:
            events.append(ScanEvent(
                category="SPACE_WEATHER",
                priority=3,
                name=alert_text[:60],
                description=alert_text,
                distance_miles=None,
                circle_number=None,
                timestamp=summary.timestamp,
            ))

        return events

    def _shower_to_event(self, shower: MeteorShower) -> ScanEvent:
        """Convert an active meteor shower to a scan event."""
        return ScanEvent(
            category="SHOWER",
            priority=4 if shower.zhr < 50 else 3,
            name=f"{shower.name} (active)",
            description=(
                f"ZHR {shower.zhr}/hr from {shower.radiant_constellation}, "
                f"parent: {shower.parent_body}"
            ),
            distance_miles=None,  # Overhead
            circle_number=None,  # All circles
            timestamp=datetime.combine(shower.peak_start, datetime.min.time()),
        )

    def _assign_circle(
        self, distance_miles: float, pattern: SearchPattern
    ) -> Optional[int]:
        """
        Assign an event to a Hopi circle based on distance.

        Returns circle number (1=innermost) or None if beyond all circles.
        """
        for circle in pattern.circles:
            if distance_miles <= circle.radius_miles:
                return circle.priority
        return None  # Beyond all circles

    async def close(self):
        """Clean up any open connections."""
        pass  # Clients are created/closed per scan


async def run_hourly_scan(
    home_lat: float = 38.9,
    home_lon: float = -117.4,
    home_name: str = "Nevada",
) -> HourlyScanReport:
    """
    Convenience function to run a single hourly scan.

    Args:
        home_lat: Home base latitude
        home_lon: Home base longitude
        home_name: Home base name

    Returns:
        HourlyScanReport with complete findings
    """
    scanner = HourlyScanRunner(
        home_lat=home_lat,
        home_lon=home_lon,
        home_name=home_name,
    )
    return await scanner.run_scan()
