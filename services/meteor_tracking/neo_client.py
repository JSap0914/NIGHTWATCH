"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data (CAD) API integration.

Tracks asteroids and comets making close approaches to Earth,
complementing the fireball_client which handles atmospheric entries.

API docs: https://ssd-api.jpl.nasa.gov/doc/cad.html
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
    designation: str                    # Object designation (e.g., "2026 EG1")
    orbit_id: Optional[str]            # JPL orbit solution ID
    close_approach_date: datetime       # Date/time of closest approach
    distance_au: float                  # Miss distance in AU
    distance_lunar: float              # Miss distance in lunar distances
    distance_km: float                 # Miss distance in km
    velocity_km_s: float               # Relative velocity at close approach
    velocity_km_h: float               # Relative velocity in km/h
    h_magnitude: Optional[float]       # Absolute magnitude (H)
    estimated_diameter_min_m: Optional[float]  # Min estimated diameter (meters)
    estimated_diameter_max_m: Optional[float]  # Max estimated diameter (meters)
    body: str = "Earth"                # Close approach body

    @property
    def is_closer_than_moon(self) -> bool:
        """Check if approach is closer than the Moon's average distance."""
        return self.distance_lunar < 1.0

    @property
    def distance_miles(self) -> float:
        """Miss distance in miles."""
        return self.distance_km * 0.621371

    @property
    def size_description(self) -> str:
        """Human-readable size description."""
        if self.estimated_diameter_min_m is None:
            if self.h_magnitude is not None:
                # Estimate from H magnitude (assuming albedo 0.14)
                diameter_km = 1329 / math.sqrt(0.14) * (10 ** (-0.2 * self.h_magnitude))
                diameter_m = diameter_km * 1000
                return _size_category(diameter_m)
            return "size unknown"
        avg_m = (self.estimated_diameter_min_m + (self.estimated_diameter_max_m or self.estimated_diameter_min_m)) / 2
        return _size_category(avg_m)

    @property
    def threat_level(self) -> str:
        """Rough threat classification based on distance and size."""
        if self.distance_lunar > 10:
            return "routine"
        if self.distance_lunar > 1:
            return "notable"
        if self.distance_lunar > 0.1:
            return "close"
        return "very_close"

    @property
    def approach_summary(self) -> str:
        """One-line summary of the approach."""
        dist = f"{self.distance_lunar:.2f} LD" if self.distance_lunar < 10 else f"{self.distance_au:.4f} AU"
        return (
            f"{self.designation}: {dist} on "
            f"{self.close_approach_date.strftime('%Y-%m-%d %H:%M')} UTC, "
            f"{self.velocity_km_s:.1f} km/s, {self.size_description}"
        )


def _size_category(diameter_m: float) -> str:
    """Categorize NEO size in human terms."""
    if diameter_m < 1:
        return f"{diameter_m*100:.0f}cm object"
    if diameter_m < 5:
        return f"{diameter_m:.1f}m (car-sized)"
    if diameter_m < 15:
        return f"{diameter_m:.0f}m (bus-sized)"
    if diameter_m < 50:
        return f"{diameter_m:.0f}m (house-sized)"
    if diameter_m < 150:
        return f"{diameter_m:.0f}m (building-sized)"
    if diameter_m < 500:
        return f"{diameter_m:.0f}m (stadium-sized)"
    if diameter_m < 1000:
        return f"{diameter_m:.0f}m (large asteroid)"
    return f"{diameter_m/1000:.1f}km (potentially hazardous)"


class NEOClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    Fetches near-Earth object close approach data for
    NIGHTWATCH monitoring and alerting.

    API: https://ssd-api.jpl.nasa.gov/cad.api
    No API key required.
    """

    BASE_URL = "https://ssd-api.jpl.nasa.gov/cad.api"

    # Conversion constants
    AU_TO_KM = 149_597_870.7
    AU_TO_LUNAR = 389.17  # 1 AU ≈ 389.17 lunar distances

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
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            date_min: Start of date range (default: today)
            date_max: End of date range (default: +7 days)
            dist_max_au: Maximum distance in AU (default: 0.05 ≈ 7.5M km)
            sort: Sort field ('dist', 'date', 'v-rel')
            limit: Maximum results

        Returns:
            List of CloseApproach objects sorted by specified field
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = date_min + timedelta(days=7)

        params = {
            'date-min': date_min.strftime('%Y-%m-%d'),
            'date-max': date_max.strftime('%Y-%m-%d'),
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

    async def fetch_today(self, days_around: int = 1) -> List[CloseApproach]:
        """Convenience: fetch approaches around today."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now - timedelta(days=days_around),
            date_max=now + timedelta(days=days_around),
        )

    async def fetch_week(self) -> List[CloseApproach]:
        """Convenience: fetch approaches for this week."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=7),
        )

    async def fetch_closest(
        self, days: int = 30, limit: int = 5
    ) -> List[CloseApproach]:
        """Fetch the closest approaches in the next N days."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=days),
            sort='dist',
            limit=limit,
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.warning("No data in CAD API response")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                dist_au = self._parse_float(row[field_map['dist']])
                v_rel = self._parse_float(row[field_map['v_rel']])

                if dist_au is None or v_rel is None:
                    continue

                approach = CloseApproach(
                    designation=str(row[field_map['des']]),
                    orbit_id=self._safe_get(row, field_map, 'orbit_id'),
                    close_approach_date=self._parse_cad_date(row[field_map['cd']]),
                    distance_au=dist_au,
                    distance_lunar=dist_au * self.AU_TO_LUNAR,
                    distance_km=dist_au * self.AU_TO_KM,
                    velocity_km_s=v_rel,
                    velocity_km_h=v_rel * 3600,
                    h_magnitude=self._parse_float(
                        self._safe_get(row, field_map, 'h')
                    ),
                    estimated_diameter_min_m=self._diameter_from_h(
                        self._parse_float(self._safe_get(row, field_map, 'h')),
                        albedo_high=0.25
                    ),
                    estimated_diameter_max_m=self._diameter_from_h(
                        self._parse_float(self._safe_get(row, field_map, 'h')),
                        albedo_high=0.05
                    ),
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_cad_date(self, date_str: str) -> datetime:
        """Parse CAD API date format (YYYY-Mon-DD HH:MM or YYYY-Mon-DD)."""
        formats = [
            '%Y-%b-%d %H:%M',
            '%Y-%b-%d',
            '%Y-%m-%d %H:%M',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()

    @staticmethod
    def _parse_float(value) -> Optional[float]:
        if value is None or value == '':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _safe_get(row: list, field_map: dict, key: str):
        """Safely get a value from a row using field map."""
        if key not in field_map:
            return None
        idx = field_map[key]
        if idx >= len(row):
            return None
        return row[idx]

    @staticmethod
    def _diameter_from_h(
        h_mag: Optional[float], albedo_high: float = 0.14
    ) -> Optional[float]:
        """
        Estimate diameter in meters from absolute magnitude H.

        D = 1329 / sqrt(albedo) * 10^(-H/5) km
        """
        if h_mag is None:
            return None
        try:
            diameter_km = 1329 / math.sqrt(albedo_high) * (10 ** (-h_mag / 5))
            return diameter_km * 1000  # convert to meters
        except (ValueError, ZeroDivisionError):
            return None


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_week() if days <= 7 else await client.fetch_close_approaches(
            date_max=datetime.utcnow() + timedelta(days=days)
        )
    finally:
        await client.close()
