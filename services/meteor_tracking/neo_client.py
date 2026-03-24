"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data (CAD) API integration.

Complements the fireball client with asteroid flyby tracking.
Hourly and daily NEO approach monitoring for the nightwatch.
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")

# Astronomical constants
AU_TO_KM = 149_597_870.7
LUNAR_DISTANCE_KM = 384_400.0


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str
    close_approach_date: datetime
    distance_au: float
    distance_km: float
    velocity_km_s: float
    diameter_min_m: Optional[float]
    diameter_max_m: Optional[float]
    absolute_magnitude_h: Optional[float]
    is_potentially_hazardous: bool

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances."""
        return self.distance_km / LUNAR_DISTANCE_KM

    @property
    def is_sub_lunar(self) -> bool:
        """Returns True if approach is closer than the Moon."""
        return self.distance_lunar < 1.0

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        if self.diameter_max_m is None:
            return "unknown"
        d = self.diameter_max_m
        if d < 5:
            return "pebble"
        elif d < 15:
            return "car-sized"
        elif d < 30:
            return "bus-sized"
        elif d < 60:
            return "house-sized"
        elif d < 150:
            return "airplane-sized"
        elif d < 500:
            return "building-sized"
        elif d < 1000:
            return "stadium-sized"
        else:
            return "mountain-sized"

    @property
    def approach_id(self) -> str:
        """Unique identifier for this approach."""
        date_str = self.close_approach_date.strftime('%Y%m%d')
        return f"{self.designation}_{date_str}"

    @property
    def threat_level(self) -> str:
        """Simple threat assessment."""
        if self.is_potentially_hazardous and self.distance_lunar < 5:
            return "elevated"
        if self.is_sub_lunar:
            return "notable"
        if self.distance_lunar < 5:
            return "watch"
        return "routine"

    def to_prayer_string(self) -> str:
        """Format for Lexicon output."""
        dist_str = f"{self.distance_lunar:.1f}LD ({self.distance_km:,.0f}km)"
        size_str = self.size_category
        return f"{self.designation} at {dist_str}, {size_str}, {self.velocity_km_s:.1f}km/s"


class NEOClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

    Fetches near-Earth object close approach data for monitoring
    asteroid flybys visible from or relevant to the observatory.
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
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        dist_max_au: float = 0.05,
        sort: str = "dist",
        limit: int = 100
    ) -> List[CloseApproach]:
        """
        Fetch NEO close approach data from CNEOS CAD API.

        Args:
            start_date: Start of date range (default: today)
            end_date: End of date range (default: +7 days)
            dist_max_au: Maximum approach distance in AU (0.05 AU ~ 7.5M km)
            sort: Sort field ('dist', 'date', 'v-rel')
            limit: Maximum results

        Returns:
            List of CloseApproach objects sorted by distance
        """
        if start_date is None:
            start_date = datetime.utcnow()
        if end_date is None:
            end_date = start_date + timedelta(days=7)

        params = {
            'date-min': start_date.strftime('%Y-%m-%d'),
            'date-max': end_date.strftime('%Y-%m-%d'),
            'dist-max': str(dist_max_au),
            'sort': sort,
            'limit': limit,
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
        """Fetch close approaches for today and tomorrow."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            start_date=now,
            end_date=now + timedelta(days=2),
            dist_max_au=0.05
        )

    async def fetch_sub_lunar(
        self,
        days_ahead: int = 30
    ) -> List[CloseApproach]:
        """
        Fetch approaches closer than the Moon.

        These are the most notable events - objects passing
        between Earth and the Moon's orbit.
        """
        now = datetime.utcnow()
        dist_lunar_au = LUNAR_DISTANCE_KM / AU_TO_KM  # ~0.00257 AU
        approaches = await self.fetch_close_approaches(
            start_date=now,
            end_date=now + timedelta(days=days_ahead),
            dist_max_au=dist_lunar_au * 1.1,  # Slight margin
            sort='dist'
        )
        return [a for a in approaches if a.is_sub_lunar]

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                dist_au = self._parse_float(
                    row[field_map['dist']] if 'dist' in field_map else None
                )
                if dist_au is None:
                    continue

                # Parse diameter from absolute magnitude if available
                h_mag = self._parse_float(
                    row[field_map['h']] if 'h' in field_map else None
                )
                dia_min, dia_max = self._estimate_diameter_from_h(h_mag)

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    close_approach_date=self._parse_datetime(
                        row[field_map.get('cd', 1)]
                    ),
                    distance_au=dist_au,
                    distance_km=dist_au * AU_TO_KM,
                    velocity_km_s=self._parse_float(
                        row[field_map['v_rel']] if 'v_rel' in field_map else None
                    ) or 0.0,
                    diameter_min_m=dia_min,
                    diameter_max_m=dia_max,
                    absolute_magnitude_h=h_mag,
                    is_potentially_hazardous=False  # CAD API doesn't include this directly
                )
                approaches.append(approach)

            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _estimate_diameter_from_h(
        self, h_mag: Optional[float]
    ) -> tuple:
        """
        Estimate asteroid diameter from absolute magnitude H.

        Uses the standard formula:
        D = 1329 * 10^(-H/5) / sqrt(albedo)

        Assumes albedo range 0.05 (dark) to 0.25 (bright) for
        min/max diameter estimates.
        """
        if h_mag is None:
            return None, None

        # D_km = 1329 * 10^(-H/5) / sqrt(albedo)
        factor = 1329.0 * (10 ** (-h_mag / 5.0))

        d_max_km = factor / math.sqrt(0.05)  # Dark asteroid = larger
        d_min_km = factor / math.sqrt(0.25)  # Bright asteroid = smaller

        return d_min_km * 1000, d_max_km * 1000  # Convert to meters

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API date format."""
        formats = [
            '%Y-%b-%d %H:%M',
            '%Y-%m-%d %H:%M',
            '%Y-%b-%d',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_todays_approaches() -> List[CloseApproach]:
    """Convenience function to fetch today's NEO close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()
