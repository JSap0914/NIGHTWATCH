"""
NIGHTWATCH Near-Earth Object Close Approach Tracker
Monitors asteroid and comet close approaches using NASA SBDB/CAD API.

presa-nightwatch. velmu-sky. wit-neo.
"""

import aiohttp
import asyncio
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.NEOTracker")


@dataclass
class NEOCloseApproach:
    """A near-Earth object close approach event."""
    designation: str          # Object designation (e.g., "2026 EG1")
    close_approach_date: datetime
    distance_au: float        # Distance in AU
    distance_ld: float        # Distance in Lunar Distances
    velocity_km_s: float      # Relative velocity
    diameter_min_m: Optional[float]  # Estimated minimum diameter in meters
    diameter_max_m: Optional[float]  # Estimated maximum diameter in meters
    absolute_magnitude: Optional[float]  # H magnitude

    @property
    def distance_km(self) -> float:
        """Distance in kilometers."""
        return self.distance_au * 149_597_870.7

    @property
    def distance_miles(self) -> float:
        """Distance in miles."""
        return self.distance_km * 0.621371

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        if self.diameter_max_m is None:
            return "unknown size"
        d = self.diameter_max_m
        if d < 1:
            return "pebble"
        elif d < 5:
            return "boulder"
        elif d < 15:
            return "bus-sized"
        elif d < 30:
            return "house-sized"
        elif d < 100:
            return "airplane-sized"
        elif d < 500:
            return "stadium-sized"
        elif d < 1000:
            return "skyscraper-sized"
        else:
            return f"large ({d:.0f}m)"

    @property
    def threat_level(self) -> str:
        """Rough threat assessment based on size and distance."""
        if self.distance_ld > 20:
            return "NOMINAL"
        if self.diameter_max_m and self.diameter_max_m > 140 and self.distance_ld < 5:
            return "ATTENTION"
        if self.distance_ld < 1:
            return "CLOSE"
        return "NOMINAL"

    @property
    def is_closer_than_moon(self) -> bool:
        """Whether object passes closer than the Moon."""
        return self.distance_ld < 1.0

    def to_prayer_string(self) -> str:
        """Format for Lexicon prayer output."""
        return (
            f"neo-pass: {self.designation} "
            f"{self.distance_ld:.2f}LD "
            f"{self.size_category} "
            f"{self.velocity_km_s:.1f}km/s"
        )

    def to_summary(self) -> str:
        """Human-readable summary."""
        lines = [
            f"NEO: {self.designation}",
            f"  Close approach: {self.close_approach_date.strftime('%Y-%m-%d %H:%M UTC')}",
            f"  Distance: {self.distance_ld:.2f} LD ({self.distance_km:,.0f} km)",
            f"  Velocity: {self.velocity_km_s:.1f} km/s",
            f"  Size: {self.size_category}",
        ]
        if self.diameter_min_m and self.diameter_max_m:
            lines.append(f"  Diameter: {self.diameter_min_m:.0f}-{self.diameter_max_m:.0f} m")
        if self.is_closer_than_moon:
            lines.append(f"  ** CLOSER THAN MOON **")
        return "\n".join(lines)


class NEOClient:
    """
    Async client for NASA SBDB Close Approach Data (CAD) API.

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
        sort: str = "dist",
        limit: int = 50,
    ) -> List[NEOCloseApproach]:
        """
        Fetch close approach data from NASA CAD API.

        Args:
            date_min: Start of date range (default: today)
            date_max: End of date range (default: 7 days from now)
            dist_max_au: Maximum distance in AU (default: 0.05 AU ~7.5M km)
            sort: Sort field ('dist', 'date', 'v-rel')
            limit: Maximum number of results

        Returns:
            List of NEOCloseApproach objects sorted by distance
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
            'diameter': 'true',  # Include diameter estimates
        }

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=30
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"NASA CAD API error: {e}")
            return []

    def _parse_approaches(self, data: dict) -> List[NEOCloseApproach]:
        """Parse API response into NEOCloseApproach objects."""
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

                # Calculate lunar distance (1 LD = 0.00257 AU)
                dist_ld = dist_au / 0.00257

                approach = NEOCloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    close_approach_date=self._parse_datetime(
                        row[field_map.get('cd', 1)]
                    ),
                    distance_au=dist_au,
                    distance_ld=dist_ld,
                    velocity_km_s=self._parse_float(
                        row[field_map.get('v_rel', -1)] if 'v_rel' in field_map else None
                    ) or 0.0,
                    diameter_min_m=self._diameter_meters(
                        row[field_map.get('diameter', -1)] if 'diameter' in field_map else None,
                        row[field_map.get('diameter_sigma', -1)] if 'diameter_sigma' in field_map else None,
                        is_min=True
                    ),
                    diameter_max_m=self._diameter_meters(
                        row[field_map.get('diameter', -1)] if 'diameter' in field_map else None,
                        row[field_map.get('diameter_sigma', -1)] if 'diameter_sigma' in field_map else None,
                        is_min=False
                    ),
                    absolute_magnitude=self._parse_float(
                        row[field_map.get('h', -1)] if 'h' in field_map else None
                    ),
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for NEO approach row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API datetime format."""
        formats = [
            '%Y-%b-%d %H:%M',
            '%Y-%m-%d %H:%M',
            '%Y-%b-%d',
            '%Y-%m-%d',
        ]
        if date_str:
            for fmt in formats:
                try:
                    return datetime.strptime(date_str.strip(), fmt)
                except ValueError:
                    continue
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'null':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _diameter_meters(
        self,
        diameter_km,
        sigma_km,
        is_min: bool
    ) -> Optional[float]:
        """Convert diameter from km to meters, applying sigma for min/max."""
        d = self._parse_float(diameter_km)
        if d is None:
            return None
        s = self._parse_float(sigma_km) or 0.0
        if is_min:
            return max(0, (d - s)) * 1000
        return (d + s) * 1000


async def fetch_upcoming_approaches(
    days: int = 7,
    dist_max_au: float = 0.05
) -> List[NEOCloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_close_approaches(
            date_min=datetime.utcnow(),
            date_max=datetime.utcnow() + timedelta(days=days),
            dist_max_au=dist_max_au,
        )
    finally:
        await client.close()


async def fetch_recent_approaches(
    days: int = 7,
    dist_max_au: float = 0.05
) -> List[NEOCloseApproach]:
    """Convenience function to fetch recent close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_close_approaches(
            date_min=datetime.utcnow() - timedelta(days=days),
            date_max=datetime.utcnow(),
            dist_max_au=dist_max_au,
        )
    finally:
        await client.close()
