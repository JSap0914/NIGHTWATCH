"""
NIGHTWATCH Near Earth Object Close Approach Client
NASA SSD/CNEOS Close Approach Data API integration.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

Tracks asteroids and comets making close approaches to Earth,
complementing the fireball client for complete sky awareness.
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str
    orbit_id: Optional[str]
    close_approach_date: datetime
    distance_au: float
    distance_miles: float
    velocity_km_s: float
    velocity_km_h: float
    diameter_min_m: Optional[float]
    diameter_max_m: Optional[float]
    absolute_magnitude_h: Optional[float]

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (1 LD = 0.00257 AU)."""
        return self.distance_au / 0.00257

    @property
    def is_closer_than_moon(self) -> bool:
        """Check if approach is closer than the Moon."""
        return self.distance_lunar < 1.0

    @property
    def size_description(self) -> str:
        """Human-readable size description."""
        if self.diameter_max_m is None:
            return "size unknown"
        d = self.diameter_max_m
        if d < 1:
            return f"{d*100:.0f} cm"
        elif d < 10:
            return f"{d:.1f} m (car-sized)"
        elif d < 25:
            return f"{d:.0f} m (bus-sized)"
        elif d < 50:
            return f"{d:.0f} m (house-sized)"
        elif d < 140:
            return f"{d:.0f} m (stadium-sized)"
        elif d < 500:
            return f"{d:.0f} m (skyscraper-sized)"
        elif d < 1000:
            return f"{d:.0f} m ({d/1000:.1f} km)"
        else:
            return f"{d/1000:.1f} km (city-killer)"

    @property
    def threat_level(self) -> str:
        """Rough threat assessment based on size and distance."""
        if self.diameter_max_m is None:
            return "unknown"
        if self.distance_lunar > 10:
            return "safe"
        if self.diameter_max_m < 10 and self.distance_lunar > 1:
            return "safe"
        if self.is_closer_than_moon and self.diameter_max_m > 50:
            return "notable"
        if self.distance_lunar < 0.5 and self.diameter_max_m > 140:
            return "concerning"
        return "safe"

    @property
    def coordinates_str(self) -> str:
        """Format approach data for display."""
        return f"{self.designation} at {self.distance_lunar:.1f} LD ({self.distance_au:.4f} AU)"

    @property
    def approach_id(self) -> str:
        """Generate unique ID for this approach."""
        date_str = self.close_approach_date.strftime('%Y%m%d')
        return f"neo_{date_str}_{self.designation.replace(' ', '_')}"


class NEOClient:
    """
    Async client for NASA SSD Close Approach Data API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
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
        diameter_min_m: Optional[float] = None,
        limit: int = 50,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from NASA SSD API.

        Args:
            start_date: Start of date range (default: today)
            end_date: End of date range (default: 7 days from now)
            dist_max_au: Maximum distance in AU (default: 0.05 AU ~ 19.5 LD)
            diameter_min_m: Minimum estimated diameter in meters
            limit: Maximum number of results

        Returns:
            List of CloseApproach objects sorted by date
        """
        if start_date is None:
            start_date = datetime.utcnow()
        if end_date is None:
            end_date = start_date + timedelta(days=7)

        params = {
            'date-min': start_date.strftime('%Y-%m-%d'),
            'date-max': end_date.strftime('%Y-%m-%d'),
            'dist-max': f'{dist_max_au}',
            'sort': 'date',
            'limit': limit,
            'diameter': 'true',
        }

        if diameter_min_m:
            params['min-dist-min'] = '0'

        try:
            session = await self._get_session()
            async with session.get(self.BASE_URL, params=params, timeout=30) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"NASA CAD API error: {e}")
            return []

    async def fetch_today(self) -> List[CloseApproach]:
        """Fetch close approaches for today."""
        today = datetime.utcnow()
        return await self.fetch_close_approaches(
            start_date=today,
            end_date=today + timedelta(days=1),
            dist_max_au=0.1,
        )

    async def fetch_this_week(self) -> List[CloseApproach]:
        """Fetch close approaches for this week."""
        today = datetime.utcnow()
        return await self.fetch_close_approaches(
            start_date=today,
            end_date=today + timedelta(days=7),
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                # Parse distance in AU
                dist_au = self._parse_float(row[field_map.get('dist', -1)] if 'dist' in field_map else None) or 0

                # Parse velocity
                v_rel = self._parse_float(row[field_map.get('v_rel', -1)] if 'v_rel' in field_map else None) or 0

                # Parse diameter estimates
                d_min = self._parse_float(row[field_map.get('diameter', -1)] if 'diameter' in field_map else None)
                d_max = self._parse_float(row[field_map.get('diameter_sigma', -1)] if 'diameter_sigma' in field_map else None)

                # If diameter fields not available, estimate from absolute magnitude
                h_mag = self._parse_float(row[field_map.get('h', -1)] if 'h' in field_map else None)
                if d_min is None and h_mag is not None:
                    d_min, d_max = self._estimate_diameter_from_h(h_mag)

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    orbit_id=str(row[field_map.get('orbit_id', -1)]) if 'orbit_id' in field_map else None,
                    close_approach_date=self._parse_datetime(row[field_map.get('cd', 0)]),
                    distance_au=dist_au,
                    distance_miles=dist_au * 92_955_807.3,
                    velocity_km_s=v_rel,
                    velocity_km_h=v_rel * 3600,
                    diameter_min_m=d_min,
                    diameter_max_m=d_max,
                    absolute_magnitude_h=h_mag,
                )
                approaches.append(approach)

            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for NEO approach row: {e}")
                continue

        return approaches

    def _estimate_diameter_from_h(self, h_mag: float, albedo: float = 0.14) -> tuple:
        """
        Estimate asteroid diameter from absolute magnitude H.

        Uses the standard formula:
        D = 1329 / sqrt(albedo) * 10^(-H/5) km

        Returns (min_diameter_m, max_diameter_m) using albedo range 0.05-0.25.
        """
        d_low_albedo = 1329 / math.sqrt(0.05) * 10 ** (-h_mag / 5) * 1000  # meters
        d_high_albedo = 1329 / math.sqrt(0.25) * 10 ** (-h_mag / 5) * 1000
        return d_high_albedo, d_low_albedo  # low albedo = larger size

    def _parse_datetime(self, date_str: str) -> datetime:
        formats = ['%Y-%b-%d %H:%M', '%Y-%m-%d %H:%M', '%Y-%m-%d']
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'N/A':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_todays_approaches() -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()


async def fetch_weekly_approaches() -> List[CloseApproach]:
    """Convenience function to fetch this week's close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_this_week()
    finally:
        await client.close()
