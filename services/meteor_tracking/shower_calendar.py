"""
NIGHTWATCH Meteor Shower Calendar
Annual shower predictions and peak dates.
"""

from datetime import datetime, date
from dataclasses import dataclass
from typing import Optional, List


@dataclass
class MeteorShower:
    """A meteor shower with peak dates and characteristics."""
    name: str
    peak_start: date
    peak_end: date
    zhr: int  # Zenithal Hourly Rate at peak
    radiant_ra: float
    radiant_dec: float
    radiant_constellation: str
    velocity_km_s: float
    parent_body: Optional[str] = None
    notes: Optional[str] = None
    active_start: Optional[date] = None  # Start of activity window
    active_end: Optional[date] = None    # End of activity window
    iau_code: Optional[str] = None       # IAU shower code (e.g., "PER", "GEM")
    @property
    def is_active(self) -> bool:
        """Check if shower is currently active (within activity window or at peak)."""
        today = date.today()
        if self.active_start and self.active_end:
            return self.active_start <= today <= self.active_end
        return self.peak_start <= today <= self.peak_end

    @property
    def is_at_peak(self) -> bool:
        """Check if shower is currently at peak."""
        today = date.today()
        return self.peak_start <= today <= self.peak_end

    def days_until_peak(self) -> int:
        """Days until peak starts (negative if past)."""
        today = date.today()
        if today < self.peak_start:
            return (self.peak_start - today).days
        elif today > self.peak_end:
            return -(today - self.peak_end).days
        return 0

    def current_zhr_estimate(self) -> float:
        """Estimate current ZHR based on distance from peak.

        Activity roughly follows a Gaussian profile centered on peak.
        Returns 0 if outside the activity window.
        """
        today = date.today()
        start = self.active_start or self.peak_start
        end = self.active_end or self.peak_end

        if today < start or today > end:
            return 0.0

        if self.peak_start <= today <= self.peak_end:
            return float(self.zhr)

        # Calculate fraction based on distance from peak center
        peak_center = self.peak_start.toordinal() + (self.peak_end.toordinal() - self.peak_start.toordinal()) / 2
        today_ord = today.toordinal()
        distance = abs(today_ord - peak_center)

        # Half-width of activity window
        if today < self.peak_start:
            half_width = peak_center - start.toordinal()
        else:
            half_width = end.toordinal() - peak_center

        if half_width <= 0:
            return float(self.zhr)

        # Gaussian falloff
        import math
        sigma = half_width / 2.5  # ~2% at edges
        fraction = math.exp(-(distance ** 2) / (2 * sigma ** 2))
        return self.zhr * fraction

    def is_visible_from_latitude(self, observer_lat: float) -> bool:
        """Check if shower radiant can rise above horizon from given latitude.

        A radiant at declination D is visible from latitude L when
        the culmination altitude (90 - |lat - dec|) is above ~10 degrees.
        """
        # Generic check: radiant culmination altitude = 90 - |lat - dec|
        # Visible if culmination altitude > 10 degrees
        culmination_alt = 90 - abs(observer_lat - self.radiant_dec)
        return culmination_alt > 10


# Major meteor showers (2026 dates - adjust year as needed)
# Includes both major (ZHR > 10) and notable minor showers
METEOR_SHOWERS_2026 = [
    MeteorShower(
        name="Quadrantids",
        peak_start=date(2026, 1, 3),
        peak_end=date(2026, 1, 4),
        zhr=120,
        radiant_ra=230.0,
        radiant_dec=49.0,
        radiant_constellation="Bootes",
        velocity_km_s=41.0,
        parent_body="Asteroid 2003 EH1",
        notes="Sharp peak, only ~6 hours at maximum",
        active_start=date(2026, 1, 1),
        active_end=date(2026, 1, 6),
        iau_code="QUA",
    ),
    # --- Minor February/March showers ---
    MeteorShower(
        name="Alpha Centaurids",
        peak_start=date(2026, 2, 8),
        peak_end=date(2026, 2, 9),
        zhr=6,
        radiant_ra=210.0,
        radiant_dec=-59.0,
        radiant_constellation="Centaurus",
        velocity_km_s=56.0,
        parent_body=None,
        notes="Southern Hemisphere only, can produce bright fireballs",
        active_start=date(2026, 1, 28),
        active_end=date(2026, 2, 21),
        iau_code="ACE",
    ),
    MeteorShower(
        name="Gamma Normids",
        peak_start=date(2026, 3, 14),
        peak_end=date(2026, 3, 15),
        zhr=6,
        radiant_ra=249.0,
        radiant_dec=-50.0,
        radiant_constellation="Norma",
        velocity_km_s=56.0,
        parent_body=None,
        notes="Southern Hemisphere shower, unknown parent body, can produce fireballs",
        active_start=date(2026, 2, 25),
        active_end=date(2026, 3, 28),
        iau_code="GNO",
    ),
    MeteorShower(
        name="Xi Herculids",
        peak_start=date(2026, 3, 12),
        peak_end=date(2026, 3, 13),
        zhr=2,
        radiant_ra=255.0,
        radiant_dec=49.0,
        radiant_constellation="Hercules",
        velocity_km_s=34.4,
        parent_body=None,
        notes="Weak but rich in bright meteors; radiant circumpolar from mid-northern latitudes; IAU #346",
        active_start=date(2026, 3, 6),
        active_end=date(2026, 3, 20),
        iau_code="XHE",
    ),
    MeteorShower(
        name="Eta Virginids",
        peak_start=date(2026, 3, 18),
        peak_end=date(2026, 3, 19),
        zhr=2,
        radiant_ra=184.8,
        radiant_dec=3.9,
        radiant_constellation="Virgo",
        velocity_km_s=27.0,
        parent_body="Possibly D/1766 G1 Helfenzrieder or asteroid 2003 FB5",
        notes="Fireball-producing; 4-year activity cycle suggests high activity in 2026; IAU #11",
        active_start=date(2026, 3, 6),
        active_end=date(2026, 3, 27),
        iau_code="EVI",
    ),
    MeteorShower(
        name="Theta Virginids",
        peak_start=date(2026, 3, 20),
        peak_end=date(2026, 3, 21),
        zhr=2,
        radiant_ra=195.2,
        radiant_dec=-4.8,
        radiant_constellation="Virgo",
        velocity_km_s=13.2,
        parent_body=None,
        notes="Very slow meteors; IAU working list #730; distinct from Eta Virginids",
        active_start=date(2026, 3, 10),
        active_end=date(2026, 4, 21),
        iau_code="ATV",
    ),
    MeteorShower(
        name="Alpha Virginids",
        peak_start=date(2026, 4, 7),
        peak_end=date(2026, 4, 18),
        zhr=5,
        radiant_ra=203.5,
        radiant_dec=2.9,
        radiant_constellation="Virgo",
        velocity_km_s=19.0,
        parent_body=None,
        notes="Broad peak; becomes active in March; IAU #21",
        active_start=date(2026, 3, 10),
        active_end=date(2026, 5, 6),
        iau_code="AVB",
    ),
    # --- Major spring/summer showers ---
    MeteorShower(
        name="Lyrids",
        peak_start=date(2026, 4, 21),
        peak_end=date(2026, 4, 22),
        zhr=18,
        radiant_ra=271.0,
        radiant_dec=34.0,
        radiant_constellation="Lyra",
        velocity_km_s=49.0,
        parent_body="Comet C/1861 G1 Thatcher",
        notes="Oldest recorded shower, 687 BCE",
        active_start=date(2026, 4, 14),
        active_end=date(2026, 4, 30),
        iau_code="LYR",
    ),
    MeteorShower(
        name="Eta Aquariids",
        peak_start=date(2026, 5, 5),
        peak_end=date(2026, 5, 6),
        zhr=50,
        radiant_ra=338.0,
        radiant_dec=-1.0,
        radiant_constellation="Aquarius",
        velocity_km_s=66.0,
        parent_body="Comet 1P/Halley",
        notes="Best viewed from Southern Hemisphere",
        active_start=date(2026, 4, 19),
        active_end=date(2026, 5, 28),
        iau_code="ETA",
    ),
    MeteorShower(
        name="Delta Aquariids",
        peak_start=date(2026, 7, 28),
        peak_end=date(2026, 7, 30),
        zhr=20,
        radiant_ra=339.0,
        radiant_dec=-16.0,
        radiant_constellation="Aquarius",
        velocity_km_s=41.0,
        parent_body="Comet 96P/Machholz",
        notes="Broad peak, good for Southern Hemisphere",
        active_start=date(2026, 7, 12),
        active_end=date(2026, 8, 23),
        iau_code="SDA",
    ),
    MeteorShower(
        name="Perseids",
        peak_start=date(2026, 8, 11),
        peak_end=date(2026, 8, 13),
        zhr=100,
        radiant_ra=46.0,
        radiant_dec=58.0,
        radiant_constellation="Perseus",
        velocity_km_s=59.0,
        parent_body="Comet 109P/Swift-Tuttle",
        notes="Most popular shower, warm summer nights",
        active_start=date(2026, 7, 17),
        active_end=date(2026, 8, 24),
        iau_code="PER",
    ),
    MeteorShower(
        name="Orionids",
        peak_start=date(2026, 10, 20),
        peak_end=date(2026, 10, 22),
        zhr=20,
        radiant_ra=95.0,
        radiant_dec=16.0,
        radiant_constellation="Orion",
        velocity_km_s=66.0,
        parent_body="Comet 1P/Halley",
        notes="Second Halley shower of the year",
        active_start=date(2026, 10, 2),
        active_end=date(2026, 11, 7),
        iau_code="ORI",
    ),
    MeteorShower(
        name="Leonids",
        peak_start=date(2026, 11, 17),
        peak_end=date(2026, 11, 18),
        zhr=15,
        radiant_ra=152.0,
        radiant_dec=22.0,
        radiant_constellation="Leo",
        velocity_km_s=71.0,
        parent_body="Comet 55P/Tempel-Tuttle",
        notes="Famous for historic meteor storms (1833, 1966)",
        active_start=date(2026, 11, 6),
        active_end=date(2026, 11, 30),
        iau_code="LEO",
    ),
    MeteorShower(
        name="Geminids",
        peak_start=date(2026, 12, 13),
        peak_end=date(2026, 12, 14),
        zhr=150,
        radiant_ra=112.0,
        radiant_dec=33.0,
        radiant_constellation="Gemini",
        velocity_km_s=35.0,
        parent_body="Asteroid 3200 Phaethon",
        notes="King of meteor showers, multicolored",
        active_start=date(2026, 12, 4),
        active_end=date(2026, 12, 20),
        iau_code="GEM",
    ),
    MeteorShower(
        name="Ursids",
        peak_start=date(2026, 12, 21),
        peak_end=date(2026, 12, 22),
        zhr=10,
        radiant_ra=217.0,
        radiant_dec=76.0,
        radiant_constellation="Ursa Minor",
        velocity_km_s=33.0,
        parent_body="Comet 8P/Tuttle",
        notes="Winter solstice shower",
        active_start=date(2026, 12, 17),
        active_end=date(2026, 12, 26),
        iau_code="URS",
    ),
]


class ShowerCalendar:
    """Meteor shower calendar for NIGHTWATCH."""

    # Nevada observatory default latitude
    DEFAULT_OBSERVER_LAT = 39.5

    def __init__(self, year: int = None):
        self.year = year or datetime.now().year
        self.showers = self._get_showers_for_year(self.year)

    def _get_showers_for_year(self, year: int) -> List[MeteorShower]:
        """Get showers for a given year."""
        # For simplicity, use 2026 dates (adjust in production)
        return METEOR_SHOWERS_2026

    def get_active_showers(self) -> List[MeteorShower]:
        """Get currently active meteor showers (within activity window)."""
        return [s for s in self.showers if s.is_active]

    def get_active_showers_visible_from(self, latitude: float) -> List[MeteorShower]:
        """Get active showers visible from a given latitude."""
        return [
            s for s in self.showers
            if s.is_active and s.is_visible_from_latitude(latitude)
        ]

    def get_peak_showers(self) -> List[MeteorShower]:
        """Get showers currently at their peak."""
        return [s for s in self.showers if s.is_at_peak]

    def get_upcoming_showers(self, days: int = 30) -> List[MeteorShower]:
        """Get showers peaking within the next N days."""
        upcoming = []
        for shower in self.showers:
            days_until = shower.days_until_peak()
            if 0 <= days_until <= days:
                upcoming.append(shower)
        return sorted(upcoming, key=lambda s: s.peak_start)

    def get_shower_by_name(self, name: str) -> Optional[MeteorShower]:
        """Find a shower by name (case-insensitive partial match)."""
        name_lower = name.lower()
        for shower in self.showers:
            if name_lower in shower.name.lower():
                return shower
        return None

    def get_shower_by_iau_code(self, code: str) -> Optional[MeteorShower]:
        """Find a shower by IAU three-letter code."""
        code_upper = code.upper()
        for shower in self.showers:
            if shower.iau_code and shower.iau_code == code_upper:
                return shower
        return None

    def get_tonight_summary(self, latitude: float = None) -> str:
        """Get a summary of meteor activity for tonight.

        Args:
            latitude: Observer latitude (default: Nevada observatory)

        Returns:
            Human-readable summary of tonight's meteor activity
        """
        lat = latitude or self.DEFAULT_OBSERVER_LAT
        active = self.get_active_showers_visible_from(lat)
        peak = [s for s in active if s.is_at_peak]
        upcoming = self.get_upcoming_showers(days=14)

        lines = []
        if active:
            lines.append(f"Active showers visible from {lat:.1f}N:")
            for s in active:
                zhr_now = s.current_zhr_estimate()
                status = " [AT PEAK]" if s.is_at_peak else ""
                lines.append(f"  {s.name}: ~{zhr_now:.0f}/hr in {s.radiant_constellation}{status}")
        else:
            lines.append("No active showers visible from your location.")

        if upcoming:
            lines.append(f"\nUpcoming peaks (next 14 days):")
            for s in upcoming:
                days = s.days_until_peak()
                lines.append(f"  {s.name}: peak in {days} days (ZHR {s.zhr})")

        # Sporadic rate estimate
        lines.append(f"\nSporadic background: ~5-8/hr after midnight")

        return "\n".join(lines)

    def parse_shower_reference(self, text: str) -> Optional[MeteorShower]:
        """Parse natural language shower reference."""
        text_lower = text.lower()

        # Direct name match
        for shower in self.showers:
            if shower.name.lower() in text_lower:
                return shower

        # IAU code match
        for shower in self.showers:
            if shower.iau_code and shower.iau_code.lower() in text_lower.split():
                return shower

        # Month-based matching (prefer highest ZHR shower in that month)
        months = {
            'january': 1, 'february': 2, 'march': 3, 'april': 4,
            'may': 5, 'june': 6, 'july': 7, 'august': 8,
            'september': 9, 'october': 10, 'november': 11, 'december': 12
        }

        for month_name, month_num in months.items():
            if month_name in text_lower:
                month_showers = [
                    s for s in self.showers
                    if s.peak_start.month == month_num
                ]
                if month_showers:
                    return max(month_showers, key=lambda s: s.zhr)

        return None


def get_current_shower() -> Optional[MeteorShower]:
    """Get currently active shower, if any."""
    calendar = ShowerCalendar()
    active = calendar.get_active_showers()
    return active[0] if active else None


def get_next_major_shower() -> Optional[MeteorShower]:
    """Get next major shower (ZHR > 50)."""
    calendar = ShowerCalendar()
    upcoming = calendar.get_upcoming_showers(days=365)
    major = [s for s in upcoming if s.zhr >= 50]
    return major[0] if major else None
