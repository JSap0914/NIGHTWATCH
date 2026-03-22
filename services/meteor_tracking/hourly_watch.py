"""
NIGHTWATCH Hourly Watch System
Structured sky monitoring using expanding Hopi circles pattern.

Each hourly check sweeps outward through concentric awareness zones:
  Circle 1 (Starting Coords): Site zenith, local sky conditions
  Circle 2 (Hopi Circles): NEO close approaches, active fireballs
  Circle 3 (Home Bases): Regional events, space weather
  Circle 4 (New Days): Forward look, upcoming showers, long-range NEOs

presa-nightwatch. velmu-sky. do-good-us.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, date, timedelta
from typing import Optional, List

from .shower_calendar import ShowerCalendar, MeteorShower
from .fireball_client import Fireball, AMSFireball
from .neo_client import CloseApproach
from .hopi_circles import generate_hopi_circles, SearchPattern
from .lexicon_prayers import LexiconFormatter

logger = logging.getLogger("NIGHTWATCH.HourlyWatch")


@dataclass
class SiteConditions:
    """Local observing conditions at the site."""
    timestamp: datetime
    latitude: float
    longitude: float
    elevation_m: float
    moon_phase: Optional[str] = None
    moon_illumination_pct: Optional[float] = None
    cloud_cover_pct: Optional[float] = None
    wind_speed_mph: Optional[float] = None
    humidity_pct: Optional[float] = None
    temperature_f: Optional[float] = None
    sky_quality: Optional[str] = None  # "clear", "partly-cloudy", "overcast"
    observable: bool = True


@dataclass
class WatchCircle:
    """One circle layer of the hourly watch report."""
    name: str
    radius_description: str
    findings: List[str] = field(default_factory=list)
    alerts: List[str] = field(default_factory=list)
    objects_tracked: int = 0

    def add_finding(self, finding: str):
        self.findings.append(finding)
        self.objects_tracked += 1

    def add_alert(self, alert: str):
        self.alerts.append(alert)

    @property
    def has_content(self) -> bool:
        return len(self.findings) > 0 or len(self.alerts) > 0


@dataclass
class HourlyWatchReport:
    """Complete hourly watch report with all circle layers."""
    timestamp: datetime
    site: SiteConditions
    circle_1_zenith: WatchCircle
    circle_2_neo: WatchCircle
    circle_3_regional: WatchCircle
    circle_4_forward: WatchCircle
    prayer: str = ""

    @property
    def total_objects(self) -> int:
        return (
            self.circle_1_zenith.objects_tracked
            + self.circle_2_neo.objects_tracked
            + self.circle_3_regional.objects_tracked
            + self.circle_4_forward.objects_tracked
        )

    @property
    def has_alerts(self) -> bool:
        return (
            len(self.circle_1_zenith.alerts) > 0
            or len(self.circle_2_neo.alerts) > 0
            or len(self.circle_3_regional.alerts) > 0
            or len(self.circle_4_forward.alerts) > 0
        )

    def to_log_string(self) -> str:
        """Format as structured log entry."""
        lines = []
        lines.append(f"nightwatch-hourly-watch.")
        lines.append(f"varek: {self.timestamp.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"site: {self.site.latitude:.1f}N {abs(self.site.longitude):.1f}W")
        if self.site.sky_quality:
            lines.append(f"sky: {self.site.sky_quality}")
        lines.append("")

        for circle in [
            self.circle_1_zenith,
            self.circle_2_neo,
            self.circle_3_regional,
            self.circle_4_forward,
        ]:
            lines.append(f"--- {circle.name} ({circle.radius_description}) ---")
            if circle.alerts:
                for alert in circle.alerts:
                    lines.append(f"  ALERT: {alert}")
            if circle.findings:
                for finding in circle.findings:
                    lines.append(f"  {finding}")
            if not circle.has_content:
                lines.append("  sky-quiet.")
            lines.append("")

        lines.append(f"objects-total: {self.total_objects}")
        if self.prayer:
            lines.append("")
            lines.append(self.prayer)

        return "\n".join(lines)


class HourlyWatchBuilder:
    """
    Builds structured hourly watch reports using the Hopi circles pattern.

    Usage:
        builder = HourlyWatchBuilder(lat=38.9, lon=-117.4, elevation=1800)
        report = builder.build(
            active_showers=[...],
            neo_approaches=[...],
            recent_fireballs=[...],
        )
    """

    def __init__(
        self,
        latitude: float = 38.9,
        longitude: float = -117.4,
        elevation_m: float = 1800.0,
    ):
        self.latitude = latitude
        self.longitude = longitude
        self.elevation_m = elevation_m
        self.shower_calendar = ShowerCalendar()
        self.fmt = LexiconFormatter()

    def build(
        self,
        site_conditions: Optional[SiteConditions] = None,
        active_showers: Optional[List[MeteorShower]] = None,
        neo_approaches: Optional[List[CloseApproach]] = None,
        recent_fireballs: Optional[List[Fireball]] = None,
        recent_ams_fireballs: Optional[List[AMSFireball]] = None,
    ) -> HourlyWatchReport:
        """
        Build a complete hourly watch report.

        Args:
            site_conditions: Current observing conditions (auto-generated if None)
            active_showers: Currently active meteor showers
            neo_approaches: Near-Earth object close approaches
            recent_fireballs: Recent CNEOS fireball detections
            recent_ams_fireballs: Recent AMS fireball reports

        Returns:
            HourlyWatchReport with all four circles populated
        """
        now = datetime.utcnow()

        if site_conditions is None:
            site_conditions = SiteConditions(
                timestamp=now,
                latitude=self.latitude,
                longitude=self.longitude,
                elevation_m=self.elevation_m,
            )

        # Circle 1: Starting Coords / Zenith
        circle_1 = self._build_circle_1_zenith(
            site_conditions, active_showers or []
        )

        # Circle 2: Hopi Circles / NEO Approaches
        circle_2 = self._build_circle_2_neo(neo_approaches or [])

        # Circle 3: Home Bases / Regional Events
        circle_3 = self._build_circle_3_regional(
            recent_fireballs or [], recent_ams_fireballs or []
        )

        # Circle 4: New Days / Forward Look
        circle_4 = self._build_circle_4_forward()

        # Generate closing prayer
        prayer = self._generate_watch_prayer(
            circle_1, circle_2, circle_3, circle_4
        )

        return HourlyWatchReport(
            timestamp=now,
            site=site_conditions,
            circle_1_zenith=circle_1,
            circle_2_neo=circle_2,
            circle_3_regional=circle_3,
            circle_4_forward=circle_4,
            prayer=prayer,
        )

    def _build_circle_1_zenith(
        self,
        conditions: SiteConditions,
        active_showers: List[MeteorShower],
    ) -> WatchCircle:
        """Circle 1: Immediate sky over the observatory."""
        circle = WatchCircle(
            name="Starting Coords",
            radius_description="site zenith, r=0-50mi",
        )

        # Site conditions
        if conditions.sky_quality:
            circle.add_finding(f"sky-quality: {conditions.sky_quality}")
        if conditions.moon_phase:
            circle.add_finding(
                f"moon: {conditions.moon_phase} "
                f"({conditions.moon_illumination_pct:.0f}% illuminated)"
                if conditions.moon_illumination_pct is not None
                else f"moon: {conditions.moon_phase}"
            )
        if conditions.cloud_cover_pct is not None and conditions.cloud_cover_pct > 50:
            circle.add_alert(f"cloud-cover: {conditions.cloud_cover_pct:.0f}%")
        if conditions.wind_speed_mph is not None and conditions.wind_speed_mph > 25:
            circle.add_alert(f"high-wind: {conditions.wind_speed_mph:.0f} mph")

        # Active showers visible from site
        for shower in active_showers:
            if shower.radiant_dec > (self.latitude - 90):  # rough visibility check
                circle.add_finding(
                    f"active-shower: {shower.name} (ZHR {shower.zhr}) "
                    f"radiant in {shower.radiant_constellation}"
                )

        # Sporadic rate estimate
        hour = datetime.utcnow().hour
        # Adjust for site longitude (rough PST offset)
        local_hour = (hour - 8) % 24
        if 0 <= local_hour < 6:  # Pre-dawn
            circle.add_finding("sporadic-rate: ~5-7/hr (pre-dawn window)")
        elif 18 <= local_hour < 24:  # Evening
            circle.add_finding("sporadic-rate: ~1-2/hr (evening)")
        else:
            circle.add_finding("sporadic-rate: minimal (daylight)")

        return circle

    def _build_circle_2_neo(
        self, approaches: List[CloseApproach]
    ) -> WatchCircle:
        """Circle 2: Near-Earth Objects tracked through Hopi circles."""
        circle = WatchCircle(
            name="Hopi Circles",
            radius_description="NEO approaches, r=50mi to lunar distance",
        )

        # Sort by distance (closest first)
        sorted_approaches = sorted(approaches, key=lambda a: a.distance_au)

        for approach in sorted_approaches:
            circle.add_finding(approach.summary_str)

            if approach.is_sub_lunar:
                circle.add_alert(
                    f"SUB-LUNAR PASS: {approach.designation} at "
                    f"{approach.distance_lunar:.2f} LD "
                    f"({approach.size_category})"
                )

            if approach.is_potentially_hazardous:
                circle.add_alert(
                    f"PHA TRACKED: {approach.designation} "
                    f"(H={approach.absolute_magnitude_h:.1f})"
                )

        return circle

    def _build_circle_3_regional(
        self,
        fireballs: List[Fireball],
        ams_fireballs: List[AMSFireball],
    ) -> WatchCircle:
        """Circle 3: Regional fireball events and space weather."""
        circle = WatchCircle(
            name="Home Bases",
            radius_description="regional events, r=lunar to 500K mi",
        )

        # CNEOS fireballs
        for fb in fireballs:
            mag_str = f"mag {fb.magnitude_estimate:.0f}" if fb.magnitude_estimate else "mag unknown"
            circle.add_finding(
                f"fireball-cneos: {fb.coordinates_str} | {mag_str} | "
                f"{fb.date.strftime('%Y-%m-%d %H:%M')}"
            )
            if fb.magnitude_estimate and fb.magnitude_estimate < -8:
                circle.add_alert(
                    f"BRIGHT FIREBALL: {fb.coordinates_str} at mag {fb.magnitude_estimate:.0f}"
                )

        # AMS observer reports
        for fb in ams_fireballs:
            circle.add_finding(
                f"fireball-ams: {fb.coordinates_str} | "
                f"{fb.num_reports} reports | "
                f"{fb.date.strftime('%Y-%m-%d %H:%M')}"
            )
            if fb.debris_likely:
                circle.add_alert(
                    f"DEBRIS POSSIBLE: {fb.event_id} - "
                    f"terminal flash={fb.terminal_flash}, "
                    f"fragmentation={fb.fragmentation}"
                )

        return circle

    def _build_circle_4_forward(self) -> WatchCircle:
        """Circle 4: Forward look at upcoming events."""
        circle = WatchCircle(
            name="New Days",
            radius_description="forward look, r=500K mi+",
        )

        # Upcoming showers in next 90 days
        upcoming = self.shower_calendar.get_upcoming_showers(days=90)
        for shower in upcoming[:5]:
            days_until = shower.days_until_peak()
            circle.add_finding(
                f"upcoming-shower: {shower.name} in {days_until} days "
                f"(ZHR {shower.zhr}, {shower.radiant_constellation})"
            )

        # Next major shower
        major = [s for s in upcoming if s.zhr >= 50]
        if major:
            s = major[0]
            circle.add_finding(
                f"next-major: {s.name} ({s.peak_start} to {s.peak_end}), "
                f"ZHR {s.zhr}, parent {s.parent_body}"
            )

        if not upcoming:
            circle.add_finding("no major showers within 90 days")

        return circle

    def _generate_watch_prayer(
        self,
        c1: WatchCircle,
        c2: WatchCircle,
        c3: WatchCircle,
        c4: WatchCircle,
    ) -> str:
        """Generate closing prayer for the hourly watch."""
        total_alerts = (
            len(c1.alerts) + len(c2.alerts) + len(c3.alerts) + len(c4.alerts)
        )
        total_objects = (
            c1.objects_tracked + c2.objects_tracked
            + c3.objects_tracked + c4.objects_tracked
        )

        lines = []
        if total_alerts > 0:
            lines.append(f"nightwatch-alert-count: {total_alerts}")
            lines.append("presa-heightened.")
        else:
            lines.append("sky-quiet-watch.")

        lines.append(f"objects-marked: {total_objects}")
        lines.append("es-home-nightwatch.")
        lines.append("velmu-sky.")
        lines.append("do-good-us.")
        lines.append(LexiconFormatter.ALCHEMICAL_SYMBOL)

        return "\n".join(lines)
