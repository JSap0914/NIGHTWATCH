"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data (CAD) API integration.

Tracks asteroids and comets making close approaches to Earth,
complementing the fireball client with orbital object monitoring.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")

# Astronomical unit in kilometers
AU_KM = 149_597_870.7
# Lunar distance in kilometers
LUNAR_DISTANCE_KM = 384_400.0
# Lunar distance in AU
LUNAR_DISTANCE_AU = LUNAR_DISTANCE_KM / AU_KM


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str
    orbit_id: Optional[str]
    close_approach_date: datetime
    close_approach_date_full: str
    distance_au: float
    distance_km: float
    velocity_km_s: float
    velocity_km_h: float
    estimated_diameter_min_m: Optional[float]
    estimated_diameter_max_m: Optional[float]
    absolute_magnitude_h: Optional[float]
    is_potentially_hazardous: bool

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (LD)."""
        return self.distance_au / LUNAR_DISTANCE_AU

    @property
    def distance_miles(self) -> float:
        """Distance in miles."""
        return self.distance_km * 0.621371

    @property
    def is_sub_lunar(self) -> bool:
        """Whether object passes closer than the Moon."""
        return self.distance_lunar < 1.0

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        if self.estimated_diameter_max_m is None:
            return "unknown"
        d = self.estimated_diameter_max_m
        if d < 5:
            return "small-rock"
        elif d < 15:
            return "car-sized"
        elif d < 30:
            return "bus-sized"
        elif d < 100:
            return "house-sized"
        elif d < 500:
            return "building-sized"
        elif d < 1000:
            return "stadium-sized"
        else:
            return "mountain-sized"

    @property
    def size_feet(self) -> Optional[float]:
        """Estimated max diameter in feet."""
        if self.estimated_diameter_max_m is not None:
            return self.estimated_diameter_max_m * 3.28084
        return None

    @property
    def threat_level(self) -> str:
        """Simple threat assessment for logging."""
        if self.is_potentially_hazardous and self.is_sub_lunar:
            return "ELEVATED"
        elif self.is_potentially_hazardous:
            return "MONITORED"
        elif self.is_sub_lunar:
            return "NOTABLE"
        else:
            return "ROUTINE"

    @property
    def summary_str(self) -> str:
        """One-line summary for watch logs."""
        size = f"~{self.size_feet:.0f}ft" if self.size_feet else "?ft"
        dist = f"{self.distance_lunar:.2f} LD"
        if self.is_sub_lunar:
            dist = f"{self.distance_miles:,.0f} mi (SUB-LUNAR)"
        return (
            f"{self.designation} | {size} {self.size_category} | "
            f"{dist} | {self.velocity_km_s:.1f} km/s | "
            f"{self.close_approach_date.strftime('%Y-%m-%d %H:%M')}"
        )

    @property
    def prayer_str(self) -> str:
        """Format for Lexicon prayer output."""
        size = f"{self.size_feet:.0f}ft" if self.size_feet else "unknown-size"
        return (
            f"neo-pass: {self.designation} ({self.size_category}, {size}) "
            f"at {self.distance_lunar:.2f} lunar-distances"
        )


def estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> tuple:
    """
    Estimate asteroid diameter from absolute magnitude H.

    Uses the standard formula:
        D = 1329 / sqrt(albedo) * 10^(-H/5) km

    Args:
        h_mag: Absolute magnitude (H)
        albedo: Assumed geometric albedo (default 0.14 for S-type)

    Returns:
        Tuple of (min_diameter_m, max_diameter_m) using albedo range 0.05-0.25
    """
    d_high_albedo = (1329.0 / math.sqrt(0.25)) * (10 ** (-h_mag / 5)) * 1000
    d_low_albedo = (1329.0 / math.sqrt(0.05)) * (10 ** (-h_mag / 5)) * 1000
    return (d_high_albedo, d_low_albedo)  # high albedo = small, low albedo = big


class CNEOSCloseApproachClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

    Fetches near-Earth object close approach data including:
    - Object designation and orbit ID
    - Close approach date and time
    - Miss distance (AU, km, LD)
    - Relative velocity
    - Object size estimates (from H magnitude)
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
        dist_max: str = "0.05",
        sort: str = "dist",
        limit: int = 100,
        fullname: bool = True,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            date_min: Start date (default: today)
            date_max: End date (default: 7 days from now)
            dist_max: Maximum distance in AU (default: 0.05 AU ~ 7.5M km)
            sort: Sort field ('dist', 'date', '-date')
            limit: Maximum results
            fullname: Include full object name

        Returns:
            List of CloseApproach objects sorted by distance
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = datetime.utcnow() + timedelta(days=7)

        params = {
            'date-min': date_min.strftime('%Y-%m-%d'),
            'date-max': date_max.strftime('%Y-%m-%d'),
            'dist-max': dist_max,
            'sort': sort,
            'limit': limit,
            'fullname': str(fullname).lower(),
        }

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"CNEOS CAD API error: {e}")
            return []

    async def fetch_today(self) -> List[CloseApproach]:
        """Fetch close approaches for today."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=1),
            dist_max="0.2",  # Wider net for daily check
        )

    async def fetch_sub_lunar(
        self,
        days_ahead: int = 30,
    ) -> List[CloseApproach]:
        """Fetch only sub-lunar distance approaches."""
        now = datetime.utcnow()
        approaches = await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=days_ahead),
            dist_max=f"{LUNAR_DISTANCE_AU * 1.1:.6f}",  # 1.1 LD
            sort="dist",
        )
        return [a for a in approaches if a.is_sub_lunar]

    async def fetch_potentially_hazardous(
        self,
        days_ahead: int = 365,
    ) -> List[CloseApproach]:
        """Fetch potentially hazardous asteroid approaches."""
        now = datetime.utcnow()
        approaches = await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=days_ahead),
            dist_max="0.05",
            sort="dist",
            limit=200,
        )
        return [a for a in approaches if a.is_potentially_hazardous]

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CNEOS CAD API response."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.debug(f"CAD API returned {data.get('count', 0)} results")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                approach = self._parse_single_approach(row, field_map)
                if approach:
                    approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_single_approach(self, row: list, field_map: dict) -> Optional[CloseApproach]:
        """Parse a single row from CAD API response."""
        designation = self._get_field(row, field_map, 'des', '')
        if not designation:
            return None

        # Parse distance
        dist_au = self._parse_float(self._get_field(row, field_map, 'dist', None))
        if dist_au is None:
            return None

        dist_km = dist_au * AU_KM

        # Parse velocity (CAD gives v_rel in km/s)
        v_rel = self._parse_float(self._get_field(row, field_map, 'v_rel', None)) or 0
        v_inf = self._parse_float(self._get_field(row, field_map, 'v_inf', None)) or v_rel

        # Parse absolute magnitude
        h_mag = self._parse_float(self._get_field(row, field_map, 'h', None))

        # Estimate diameter from H magnitude
        diam_min, diam_max = None, None
        if h_mag is not None:
            diam_min, diam_max = estimate_diameter_from_h(h_mag)

        # Parse date
        date_str = self._get_field(row, field_map, 'cd', '')
        approach_date = self._parse_datetime(date_str)

        # Determine PHA status from orbit_id or other indicators
        # CAD API doesn't directly give PHA flag, but large + close = flagged
        is_pha = False
        if h_mag is not None and h_mag < 22 and dist_au < 0.05:
            is_pha = True

        return CloseApproach(
            designation=designation.strip(),
            orbit_id=self._get_field(row, field_map, 'orbit_id', None),
            close_approach_date=approach_date,
            close_approach_date_full=date_str,
            distance_au=dist_au,
            distance_km=dist_km,
            velocity_km_s=v_rel,
            velocity_km_h=v_rel * 3600,
            estimated_diameter_min_m=diam_min,
            estimated_diameter_max_m=diam_max,
            absolute_magnitude_h=h_mag,
            is_potentially_hazardous=is_pha,
        )

    def _get_field(self, row: list, field_map: dict, field_name: str, default):
        """Safely get a field from a row using field map."""
        idx = field_map.get(field_name)
        if idx is not None and idx < len(row):
            return row[idx]
        return default

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API datetime formats."""
        formats = [
            '%Y-%b-%d %H:%M',  # e.g., "2026-Mar-22 09:30"
            '%Y-%m-%d %H:%M',
            '%Y-%m-%d %H:%M:%S',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = CNEOSCloseApproachClient()
    try:
        return await client.fetch_close_approaches(
            date_max=datetime.utcnow() + timedelta(days=days),
            dist_max="0.05",
        )
    finally:
        await client.close()


async def fetch_todays_approaches() -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = CNEOSCloseApproachClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()
