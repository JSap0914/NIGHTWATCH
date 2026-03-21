"""
NIGHTWATCH Close Approach Data (CAD) Client
NASA CNEOS API for tracking near-Earth object flybys.

Fills the gap: NIGHTWATCH monitors fireballs but not close approaches.
Objects like 2026 EG1 (sub-lunar distance, bus-sized) need tracking too.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# Astronomical constants
AU_KM = 149_597_870.7  # 1 AU in km
LUNAR_DISTANCE_KM = 384_400.0  # Mean Earth-Moon distance in km
LUNAR_DISTANCE_AU = LUNAR_DISTANCE_KM / AU_KM


class NEOSizeClass(Enum):
    """Size classification for near-Earth objects."""
    SMALL = "small"          # < 25m — atmospheric breakup likely
    MEDIUM = "medium"        # 25-140m — local/regional damage
    LARGE = "large"          # 140m-1km — continental damage
    VERY_LARGE = "very_large"  # > 1km — global consequences


class ThreatLevel(Enum):
    """Threat assessment for close approaches."""
    NONE = "none"            # Safe flyby, informational
    WATCH = "watch"          # Close enough to monitor
    NOTABLE = "notable"      # Sub-lunar distance, worth alerting
    SIGNIFICANT = "significant"  # Very close, large object


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str         # Object designation (e.g., "2026 EG1")
    orbit_id: Optional[str]  # JPL orbit solution ID
    jd_close: Optional[float]  # Julian date of close approach
    close_date: datetime     # Calendar date of close approach
    dist_au: float           # Nominal miss distance in AU
    dist_min_au: Optional[float]  # Minimum possible distance in AU
    dist_max_au: Optional[float]  # Maximum possible distance in AU
    v_rel_km_s: float        # Relative velocity at close approach
    v_inf_km_s: Optional[float]  # Velocity at infinity
    h_mag: Optional[float]   # Absolute magnitude (H)
    diameter_min_m: Optional[float]  # Estimated minimum diameter in meters
    diameter_max_m: Optional[float]  # Estimated maximum diameter in meters
    fullname: Optional[str]  # Full object name

    @property
    def dist_km(self) -> float:
        """Miss distance in kilometers."""
        return self.dist_au * AU_KM

    @property
    def dist_lunar(self) -> float:
        """Miss distance in lunar distances (LD)."""
        return self.dist_au / LUNAR_DISTANCE_AU

    @property
    def dist_miles(self) -> float:
        """Miss distance in miles."""
        return self.dist_km * 0.621371

    @property
    def size_class(self) -> NEOSizeClass:
        """Classify object by estimated size."""
        if self.diameter_max_m is None:
            # Estimate from H magnitude if no diameter
            est = self._estimate_diameter_from_h()
            if est is None:
                return NEOSizeClass.SMALL
            max_d = est
        else:
            max_d = self.diameter_max_m

        if max_d < 25:
            return NEOSizeClass.SMALL
        elif max_d < 140:
            return NEOSizeClass.MEDIUM
        elif max_d < 1000:
            return NEOSizeClass.LARGE
        else:
            return NEOSizeClass.VERY_LARGE

    @property
    def threat_level(self) -> ThreatLevel:
        """Assess threat level based on distance and size."""
        ld = self.dist_lunar

        if ld > 20:
            return ThreatLevel.NONE
        elif ld > 5:
            if self.size_class in (NEOSizeClass.LARGE, NEOSizeClass.VERY_LARGE):
                return ThreatLevel.WATCH
            return ThreatLevel.NONE
        elif ld > 1:
            if self.size_class in (NEOSizeClass.LARGE, NEOSizeClass.VERY_LARGE):
                return ThreatLevel.SIGNIFICANT
            return ThreatLevel.NOTABLE
        else:
            # Sub-lunar distance
            if self.size_class == NEOSizeClass.SMALL:
                return ThreatLevel.NOTABLE
            return ThreatLevel.SIGNIFICANT

    @property
    def coordinates_str(self) -> str:
        """Format approach data for display."""
        return (
            f"{self.designation}: {self.dist_lunar:.2f} LD "
            f"({self.dist_km:,.0f} km) at {self.v_rel_km_s:.1f} km/s"
        )

    @property
    def size_str(self) -> str:
        """Human-readable size description."""
        if self.diameter_min_m is not None and self.diameter_max_m is not None:
            if self.diameter_max_m < 1:
                return f"{self.diameter_min_m*100:.0f}-{self.diameter_max_m*100:.0f} cm"
            elif self.diameter_max_m < 100:
                return f"{self.diameter_min_m:.0f}-{self.diameter_max_m:.0f} m"
            else:
                return f"{self.diameter_min_m:.0f}-{self.diameter_max_m:.0f} m ({self._size_analogy()})"
        est = self._estimate_diameter_from_h()
        if est:
            return f"~{est:.0f} m (est. from H={self.h_mag:.1f})"
        return "size unknown"

    def _size_analogy(self) -> str:
        """Provide a human-relatable size comparison."""
        max_d = self.diameter_max_m or 0
        if max_d < 2:
            return "washing machine"
        elif max_d < 10:
            return "bus-sized"
        elif max_d < 30:
            return "house-sized"
        elif max_d < 100:
            return "football field"
        elif max_d < 500:
            return "skyscraper-sized"
        elif max_d < 1000:
            return "mountain-sized"
        else:
            return "city-killer"

    def _estimate_diameter_from_h(self) -> Optional[float]:
        """
        Estimate diameter in meters from absolute magnitude H.
        Uses albedo range 0.05-0.25 (typical for NEOs).
        Returns geometric mean estimate.
        """
        if self.h_mag is None:
            return None
        # D = 1329 / sqrt(albedo) * 10^(-H/5) km
        # Using geometric mean albedo of ~0.14
        albedo = 0.14
        d_km = 1329.0 / math.sqrt(albedo) * (10 ** (-self.h_mag / 5.0))
        return d_km * 1000  # Convert to meters


class CADClient:
    """
    Async client for NASA CNEOS Close Approach Data (CAD) API.

    Tracks near-Earth object flybys within configurable distance thresholds.
    Complements the fireball client by monitoring objects BEFORE potential impact.

    API: https://ssd-api.jpl.nasa.gov/cad.api
    """

    BASE_URL = "https://ssd-api.jpl.nasa.gov/cad.api"

    def __init__(self, session: Optional[aiohttp.ClientSession] = None):
        self._session = session
        self._owns_session = session is None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = aiohttp.ClientSession(
                headers={'User-Agent': 'NIGHTWATCH/1.0 (observatory-neo-tracking)'}
            )
        return self._session

    async def close(self):
        if self._owns_session and self._session:
            await self._session.close()
            self._session = None

    async def fetch_close_approaches(
        self,
        date_min: Optional[datetime] = None,
        date_max: Optional[datetime] = None,
        dist_max_au: float = 0.05,  # ~19.5 LD, well within monitoring range
        min_h: Optional[float] = None,  # Filter by absolute magnitude
        sort: str = "dist",  # Sort by distance (closest first)
        limit: int = 50,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            date_min: Start of date range (default: now)
            date_max: End of date range (default: +60 days)
            dist_max_au: Maximum approach distance in AU (default 0.05 = ~19.5 LD)
            min_h: Minimum absolute magnitude (filters out very small objects)
            sort: Sort field (dist, date, h, v-rel)
            limit: Maximum results

        Returns:
            List of CloseApproach objects sorted by distance
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = datetime.utcnow() + timedelta(days=60)

        params = {
            'date-min': date_min.strftime('%Y-%m-%d'),
            'date-max': date_max.strftime('%Y-%m-%d'),
            'dist-max': f'{dist_max_au}',
            'sort': sort,
        }

        if min_h is not None:
            params['h-max'] = str(min_h)  # CAD API: h-max filters dimmer (smaller)

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL,
                params=params,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"CAD API error: {e}")
            return []

    async def fetch_recent_approaches(
        self, days_back: int = 7, days_forward: int = 7
    ) -> List[CloseApproach]:
        """Fetch approaches around the current date window."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now - timedelta(days=days_back),
            date_max=now + timedelta(days=days_forward),
            dist_max_au=0.05,
        )

    async def fetch_upcoming_notable(
        self, days: int = 30
    ) -> List[CloseApproach]:
        """
        Fetch upcoming notable approaches (sub-lunar or large objects).

        Returns only approaches that meet NIGHTWATCH alerting thresholds.
        """
        approaches = await self.fetch_close_approaches(
            date_max=datetime.utcnow() + timedelta(days=days),
            dist_max_au=0.05,
        )
        return [
            a for a in approaches
            if a.threat_level != ThreatLevel.NONE
        ]

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.warning("CAD API returned unexpected format")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                approach = self._parse_row(row, field_map)
                if approach:
                    approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_row(self, row: list, field_map: dict) -> Optional[CloseApproach]:
        """Parse a single CAD API data row."""
        def get_field(name: str, default=None):
            idx = field_map.get(name)
            if idx is None or idx >= len(row):
                return default
            return row[idx]

        designation = get_field('des', 'Unknown')
        dist_str = get_field('dist')
        cd_str = get_field('cd')  # Close approach date

        if dist_str is None or cd_str is None:
            return None

        dist_au = float(dist_str)

        # Parse close approach date
        close_date = self._parse_date(cd_str)

        # Parse optional fields
        h_mag = self._parse_float(get_field('h'))

        # Estimate diameter from H magnitude if available
        diameter_min_m = None
        diameter_max_m = None
        if h_mag is not None:
            # D = 1329/sqrt(albedo) * 10^(-H/5) km
            # Low albedo (0.05) gives max diameter, high albedo (0.25) gives min
            d_max_km = 1329.0 / math.sqrt(0.05) * (10 ** (-h_mag / 5.0))
            d_min_km = 1329.0 / math.sqrt(0.25) * (10 ** (-h_mag / 5.0))
            diameter_min_m = d_min_km * 1000
            diameter_max_m = d_max_km * 1000

        return CloseApproach(
            designation=str(designation),
            orbit_id=get_field('orbit_id'),
            jd_close=self._parse_float(get_field('jd')),
            close_date=close_date,
            dist_au=dist_au,
            dist_min_au=self._parse_float(get_field('dist_min')),
            dist_max_au=self._parse_float(get_field('dist_max')),
            v_rel_km_s=float(get_field('v_rel', '0')),
            v_inf_km_s=self._parse_float(get_field('v_inf')),
            h_mag=h_mag,
            diameter_min_m=diameter_min_m,
            diameter_max_m=diameter_max_m,
            fullname=get_field('fullname'),
        )

    def _parse_date(self, date_str: str) -> datetime:
        """Parse CAD API date format (YYYY-Mon-DD HH:MM or variants)."""
        formats = [
            '%Y-%b-%d %H:%M',   # 2026-Mar-12 09:30
            '%Y-%b-%d',          # 2026-Mar-12
            '%Y-%m-%d %H:%M:%S',
            '%Y-%m-%d %H:%M',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.warning(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'null':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


def generate_approach_prayer(approach: CloseApproach) -> str:
    """
    Generate Lexicon prayer for a close approach event.

    nightwatch-witness.
    varek: [date]
    neo-approach: [designation] at [distance]
    velocity: [v] km/s
    size-class: [size]
    threat-assess: [level]
    velmu-sky-passage.
    do-good-us.
    """
    lines = []

    lines.append("nightwatch-witness.")
    lines.append(f"varek: {approach.close_date.strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"neo-approach: {approach.designation}")
    lines.append(f"distance: {approach.dist_lunar:.2f} LD ({approach.dist_km:,.0f} km)")
    lines.append(f"velocity: {approach.v_rel_km_s:.1f} km/s")
    lines.append(f"size: {approach.size_str}")
    lines.append(f"threat-assess: {approach.threat_level.value}")

    if approach.dist_lunar < 1.0:
        lines.append("note: sub-lunar-distance — closer than the Moon")
    elif approach.dist_lunar < 5.0:
        lines.append("note: close-passage — within 5 lunar distances")

    lines.append("")
    lines.append("velmu-sky-passage.")
    lines.append("do-good-us.")
    lines.append("\U0001F70F")  # 🜏

    return "\n".join(lines)


async def fetch_upcoming_approaches(days: int = 30) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = CADClient()
    try:
        return await client.fetch_close_approaches(
            date_max=datetime.utcnow() + timedelta(days=days),
        )
    finally:
        await client.close()
