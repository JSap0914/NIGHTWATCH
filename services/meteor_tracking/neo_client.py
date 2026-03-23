"""
NIGHTWATCH NEO Close Approach Data Client
NASA CNEOS Close Approach API integration.

Tracks near-Earth objects making close approaches — the other half
of the sky watch alongside fireballs.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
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
    distance_ld: float  # Lunar distances
    velocity_km_s: float
    velocity_km_h: float
    h_magnitude: Optional[float]  # Absolute magnitude (brightness/size proxy)
    estimated_diameter_min_m: Optional[float]
    estimated_diameter_max_m: Optional[float]
    body: str  # "Earth" for Earth approaches

    @property
    def distance_miles(self) -> float:
        """Distance in miles."""
        return self.distance_au * 92_955_807.3

    @property
    def distance_km(self) -> float:
        """Distance in kilometers."""
        return self.distance_au * 149_597_870.7

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        if self.estimated_diameter_max_m is None:
            if self.h_magnitude is not None:
                return self._size_from_h_mag(self.h_magnitude)
            return "unknown"

        d = self.estimated_diameter_max_m
        if d < 5:
            return "car-sized"
        elif d < 15:
            return "bus-sized"
        elif d < 30:
            return "house-sized"
        elif d < 100:
            return "airplane-sized"
        elif d < 300:
            return "stadium-sized"
        elif d < 1000:
            return "skyscraper-sized"
        else:
            return "mountain-sized"

    @staticmethod
    def _size_from_h_mag(h: float) -> str:
        """Estimate size category from absolute magnitude."""
        # H magnitude to diameter (assuming albedo 0.14)
        # D = 1329 / sqrt(albedo) * 10^(-H/5) km
        diameter_km = 1.329 / math.sqrt(0.14) * (10 ** (-h / 5.0))
        diameter_m = diameter_km * 1000

        if diameter_m < 5:
            return "car-sized"
        elif diameter_m < 15:
            return "bus-sized"
        elif diameter_m < 30:
            return "house-sized"
        elif diameter_m < 100:
            return "airplane-sized"
        elif diameter_m < 300:
            return "stadium-sized"
        else:
            return "large"

    @property
    def threat_level(self) -> str:
        """Simple threat assessment based on distance and size."""
        if self.distance_ld < 1.0:
            return "VERY_CLOSE"
        elif self.distance_ld < 5.0:
            return "CLOSE"
        elif self.distance_ld < 20.0:
            return "MODERATE"
        else:
            return "ROUTINE"

    @property
    def coordinates_str(self) -> str:
        """Format for Lexicon output."""
        return f"{self.distance_ld:.1f}LD ({self.distance_miles:,.0f}mi)"

    @property
    def approach_id(self) -> str:
        """Unique identifier for this approach."""
        date_str = self.close_approach_date.strftime('%Y%m%d')
        return f"{self.designation}_{date_str}"


class NEOClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    Monitors near-Earth objects making close approaches to Earth.
    Complements the fireball client — fireballs are entries that already
    happened, NEO approaches are predicted fly-bys.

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
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        dist_max_au: float = 0.05,  # ~7.5 million km, ~19.5 LD
        sort: str = "dist",
        limit: int = 50,
    ) -> List[CloseApproach]:
        """
        Fetch upcoming/recent close approaches from CNEOS API.

        Args:
            start_date: Start of date range (default: today)
            end_date: End of date range (default: 7 days from now)
            dist_max_au: Maximum approach distance in AU (0.05 ≈ 19.5 LD)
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
            'dist-max': str(dist_max_au),
            'sort': sort,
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
            start_date=now,
            end_date=now + timedelta(days=1),
            dist_max_au=0.1,  # Wider net for daily check
        )

    async def fetch_week(self) -> List[CloseApproach]:
        """Fetch close approaches for the coming week."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            start_date=now,
            end_date=now + timedelta(days=7),
        )

    async def fetch_closest_recent(self, days_back: int = 7) -> List[CloseApproach]:
        """Fetch the closest recent approaches (look-back)."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            start_date=now - timedelta(days=days_back),
            end_date=now,
            dist_max_au=0.05,
            sort="dist",
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.debug(f"No close approach data in response: {list(data.keys())}")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                # Parse distance
                dist_au = self._parse_float(row[field_map['dist']]) or 0.0
                dist_ld = dist_au * 389.17  # 1 AU ≈ 389.17 LD

                # Parse velocity
                v_rel = self._parse_float(row[field_map.get('v_rel', -1)]) or 0.0
                v_inf = self._parse_float(row[field_map.get('v_inf', -1)]) or v_rel

                # Parse H magnitude if available
                h_mag = self._parse_float(row[field_map.get('h', -1)])

                # Estimate diameter from H magnitude
                diam_min, diam_max = self._estimate_diameter(h_mag)

                approach = CloseApproach(
                    designation=str(row[field_map['des']]),
                    orbit_id=str(row[field_map.get('orbit_id', '')]) if 'orbit_id' in field_map else None,
                    close_approach_date=self._parse_datetime(row[field_map['cd']]),
                    distance_au=dist_au,
                    distance_ld=dist_ld,
                    velocity_km_s=v_rel,
                    velocity_km_h=v_rel * 3600,
                    h_magnitude=h_mag,
                    estimated_diameter_min_m=diam_min,
                    estimated_diameter_max_m=diam_max,
                    body=str(row[field_map.get('body', 'Earth')]) if 'body' in field_map else "Earth",
                )
                approaches.append(approach)

            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CNEOS datetime formats."""
        formats = [
            '%Y-%b-%d %H:%M',
            '%Y-%m-%d %H:%M',
            '%Y-%b-%d',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(str(date_str).strip(), fmt)
            except ValueError:
                continue
        logger.debug(f"Could not parse date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'None':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _estimate_diameter(h_magnitude: Optional[float]) -> tuple:
        """
        Estimate diameter range from absolute magnitude H.

        Uses standard formula: D = 1329 / sqrt(p) * 10^(-H/5) km
        Assumes albedo range 0.05 (dark) to 0.25 (bright).

        Returns:
            (min_diameter_m, max_diameter_m) or (None, None)
        """
        if h_magnitude is None:
            return (None, None)

        # High albedo = smaller diameter (min estimate)
        d_min_km = 1.329 / math.sqrt(0.25) * (10 ** (-h_magnitude / 5.0))
        # Low albedo = larger diameter (max estimate)
        d_max_km = 1.329 / math.sqrt(0.05) * (10 ** (-h_magnitude / 5.0))

        return (d_min_km * 1000, d_max_km * 1000)


async def fetch_close_approaches_today() -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()


async def fetch_close_approaches_week() -> List[CloseApproach]:
    """Convenience function to fetch this week's close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_week()
    finally:
        await client.close()
