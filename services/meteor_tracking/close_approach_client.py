"""
NIGHTWATCH Close Approach Data Client
NASA CNEOS Close Approach API for near-Earth object tracking.

Fetches asteroids and comets passing near Earth within configurable distance.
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
    distance_km: float
    velocity_km_s: float
    diameter_min_m: Optional[float]
    diameter_max_m: Optional[float]
    absolute_magnitude_h: Optional[float]

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (1 LD = 384,400 km)."""
        return self.distance_km / 384400.0

    @property
    def distance_miles(self) -> float:
        return self.distance_km * 0.621371

    @property
    def size_description(self) -> str:
        """Human-readable size estimate."""
        if self.diameter_max_m is None:
            return "unknown size"
        d = self.diameter_max_m
        if d < 5:
            return f"~{d:.0f}m (car-sized)"
        elif d < 15:
            return f"~{d:.0f}m (bus-sized)"
        elif d < 30:
            return f"~{d:.0f}m (house-sized)"
        elif d < 100:
            return f"~{d:.0f}m (airplane-sized)"
        elif d < 500:
            return f"~{d:.0f}m (stadium-sized)"
        else:
            return f"~{d:.0f}m (mountain-sized)"

    @property
    def threat_level(self) -> str:
        """Simple threat assessment based on size and distance."""
        if self.distance_lunar > 10:
            return "NONE"
        if self.diameter_max_m and self.diameter_max_m > 140 and self.distance_lunar < 1:
            return "ELEVATED"
        if self.distance_lunar < 0.5:
            return "WATCH"
        return "NONE"

    @property
    def approach_id(self) -> str:
        """Unique identifier for this approach."""
        date_str = self.close_approach_date.strftime('%Y%m%d')
        return f"{self.designation}_{date_str}"


class CloseApproachClient:
    """
    Async client for NASA CNEOS Close Approach API.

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
        date_min: Optional[datetime] = None,
        date_max: Optional[datetime] = None,
        dist_max_au: float = 0.05,
        diameter_min_m: Optional[float] = None,
        sort: str = "dist",
        limit: int = 50
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS API.

        Args:
            date_min: Start of date range (default: today)
            date_max: End of date range (default: +7 days)
            dist_max_au: Maximum distance in AU (default: 0.05 = ~7.5M km)
            diameter_min_m: Minimum estimated diameter in meters
            sort: Sort field (dist, date, dist-min)
            limit: Maximum number of results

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
            'dist-max': f'{dist_max_au}',
            'sort': sort,
            'limit': limit,
            'diameter': 'true',
        }

        if diameter_min_m:
            params['min-dist-min'] = '0'

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"CNEOS Close Approach API error: {e}")
            return []

    async def fetch_today(self, dist_max_au: float = 0.05) -> List[CloseApproach]:
        """Convenience: fetch today's close approaches."""
        today = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=today + timedelta(days=1),
            dist_max_au=dist_max_au
        )

    async def fetch_week(self, dist_max_au: float = 0.05) -> List[CloseApproach]:
        """Convenience: fetch this week's close approaches."""
        today = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=today + timedelta(days=7),
            dist_max_au=dist_max_au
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
                approach = CloseApproach(
                    designation=str(row[field_map['des']]),
                    orbit_id=self._safe_str(row, field_map.get('orbit_id')),
                    close_approach_date=self._parse_datetime(
                        row[field_map['cd']]
                    ),
                    distance_au=float(row[field_map['dist']]),
                    distance_km=float(row[field_map['dist']]) * 149597870.7,
                    velocity_km_s=float(row[field_map['v_rel']]),
                    diameter_min_m=self._parse_float(
                        row[field_map.get('diameter', -1)]
                        if 'diameter' in field_map else None
                    ),
                    diameter_max_m=self._parse_float(
                        row[field_map.get('diameter_sigma', -1)]
                        if 'diameter_sigma' in field_map else None
                    ),
                    absolute_magnitude_h=self._parse_float(
                        row[field_map.get('h', -1)]
                        if 'h' in field_map else None
                    ),
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for close approach row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CNEOS date format (YYYY-Mon-DD HH:MM or YYYY-MM-DD)."""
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
        logger.warning(f"Could not parse date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'null':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _safe_str(self, row, idx) -> Optional[str]:
        if idx is None:
            return None
        try:
            val = row[idx]
            return str(val) if val else None
        except (IndexError, TypeError):
            return None


def estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> float:
    """
    Estimate asteroid diameter from absolute magnitude H.

    Uses the standard formula:
    D = 1329 / sqrt(albedo) * 10^(-H/5) km

    Args:
        h_mag: Absolute magnitude H
        albedo: Geometric albedo (default 0.14 for S-type asteroids)

    Returns:
        Estimated diameter in meters
    """
    d_km = 1329.0 / math.sqrt(albedo) * (10 ** (-h_mag / 5.0))
    return d_km * 1000.0  # Convert to meters


async def fetch_close_approaches_today() -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = CloseApproachClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()
