"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data (CAD) API

Monitors asteroids and comets passing near Earth.
Complements fireball_client.py which tracks atmospheric entries.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")

# Earth-Moon distance in AU (average)
LUNAR_DISTANCE_AU = 0.00257
# 1 AU in kilometers
AU_TO_KM = 149_597_870.7
# 1 AU in miles
AU_TO_MILES = 92_955_807.3


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str
    close_approach_date: datetime
    distance_au: float
    distance_km: float
    velocity_km_s: float
    estimated_diameter_min_m: Optional[float]
    estimated_diameter_max_m: Optional[float]
    absolute_magnitude_h: Optional[float]
    orbit_id: Optional[str] = None

    @property
    def distance_miles(self) -> float:
        return self.distance_au * AU_TO_MILES

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (LD)."""
        return self.distance_au / LUNAR_DISTANCE_AU

    @property
    def is_sub_lunar(self) -> bool:
        """True if passing closer than the Moon."""
        return self.distance_lunar < 1.0

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        if self.estimated_diameter_max_m is None:
            return "unknown"
        d = self.estimated_diameter_max_m
        if d < 10:
            return "small (car-sized)"
        elif d < 25:
            return "medium (bus-sized)"
        elif d < 100:
            return "large (building-sized)"
        elif d < 500:
            return "very large (stadium-sized)"
        else:
            return "massive (city-threatening)"

    @property
    def threat_level(self) -> str:
        """Rough threat assessment based on size and distance."""
        if self.estimated_diameter_max_m is None:
            return "unknown"
        d = self.estimated_diameter_max_m
        ld = self.distance_lunar
        if d > 140 and ld < 20:
            return "potentially hazardous"
        elif d > 50 and ld < 5:
            return "notable"
        elif ld < 1:
            return "close pass"
        return "routine"

    @property
    def coordinates_str(self) -> str:
        """Format distance for Lexicon output."""
        return f"{self.distance_lunar:.2f}LD ({self.distance_km:.0f}km)"

    @property
    def speed_mph(self) -> float:
        return self.velocity_km_s * 2236.936

    def to_summary(self) -> str:
        """Human-readable summary line."""
        size = ""
        if self.estimated_diameter_min_m and self.estimated_diameter_max_m:
            size = f" ~{self.estimated_diameter_min_m:.0f}-{self.estimated_diameter_max_m:.0f}m"
        return (
            f"{self.designation}: {self.close_approach_date.strftime('%Y-%m-%d %H:%M')} "
            f"at {self.distance_lunar:.2f} LD ({self.distance_km:,.0f} km)"
            f"{size} @ {self.velocity_km_s:.1f} km/s"
        )


class NEOClient:
    """
    Async client for NASA CNEOS Close Approach Data (CAD) API.

    Provides near-Earth object close approach monitoring for NIGHTWATCH.
    Tracks asteroids and comets approaching within configurable distance.

    API: https://ssd-api.jpl.nasa.gov/cad.api
    No API key required.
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
        limit: int = 50,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            start_date: Start of date range (default: today)
            end_date: End of date range (default: 7 days from now)
            dist_max_au: Maximum distance in AU (0.05 AU ~ 19.5 LD)
            sort: Sort field ('dist', 'date', '-date')
            limit: Maximum results

        Returns:
            List of CloseApproach objects sorted by distance
        """
        if start_date is None:
            start_date = datetime.utcnow()
        if end_date is None:
            end_date = datetime.utcnow() + timedelta(days=7)

        params = {
            'date-min': start_date.strftime('%Y-%m-%d'),
            'date-max': end_date.strftime('%Y-%m-%d'),
            'dist-max': f'{dist_max_au}',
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

    async def fetch_today(self, dist_max_au: float = 0.05) -> List[CloseApproach]:
        """Fetch today's close approaches."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            start_date=now,
            end_date=now + timedelta(days=1),
            dist_max_au=dist_max_au,
        )

    async def fetch_upcoming(
        self, days: int = 7, dist_max_au: float = 0.05
    ) -> List[CloseApproach]:
        """Fetch upcoming close approaches for the next N days."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            start_date=now,
            end_date=now + timedelta(days=days),
            dist_max_au=dist_max_au,
        )

    async def fetch_sub_lunar(self, days: int = 30) -> List[CloseApproach]:
        """Fetch objects passing closer than the Moon in the next N days."""
        approaches = await self.fetch_upcoming(
            days=days, dist_max_au=LUNAR_DISTANCE_AU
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
                vel = self._parse_float(
                    row[field_map['v_rel']] if 'v_rel' in field_map else None
                )

                if dist_au is None:
                    continue

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    close_approach_date=self._parse_datetime(
                        row[field_map['cd']] if 'cd' in field_map else ''
                    ),
                    distance_au=dist_au,
                    distance_km=dist_au * AU_TO_KM,
                    velocity_km_s=vel or 0.0,
                    estimated_diameter_min_m=self._diameter_from_h(
                        self._parse_float(
                            row[field_map['h']] if 'h' in field_map else None
                        ),
                        albedo=0.25,
                    ),
                    estimated_diameter_max_m=self._diameter_from_h(
                        self._parse_float(
                            row[field_map['h']] if 'h' in field_map else None
                        ),
                        albedo=0.05,
                    ),
                    absolute_magnitude_h=self._parse_float(
                        row[field_map['h']] if 'h' in field_map else None
                    ),
                    orbit_id=str(row[field_map['orbit_id']])
                    if 'orbit_id' in field_map
                    else None,
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API datetime formats."""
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
        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _diameter_from_h(h_mag: Optional[float], albedo: float = 0.14) -> Optional[float]:
        """
        Estimate asteroid diameter in meters from absolute magnitude H.

        Formula: D = (1329 / sqrt(albedo)) * 10^(-H/5) km
        Then convert to meters.

        Args:
            h_mag: Absolute magnitude H
            albedo: Assumed geometric albedo (0.05=dark, 0.14=avg, 0.25=bright)

        Returns:
            Estimated diameter in meters
        """
        if h_mag is None:
            return None
        d_km = (1329.0 / math.sqrt(albedo)) * (10.0 ** (-h_mag / 5.0))
        return d_km * 1000.0  # Convert to meters


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_upcoming(days=days)
    finally:
        await client.close()
