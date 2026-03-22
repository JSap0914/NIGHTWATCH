"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA JPL Small-Body Database Close Approach Data (CAD) API.

Tracks asteroids and comets approaching Earth within configurable distance.
presa-nightwatch. wit-sky-objects.
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.NEOTracking")


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str          # Object designation (e.g., "2024 YR4")
    orbit_id: Optional[str]   # Orbit solution ID
    approach_date: datetime   # Date of closest approach
    distance_au: float        # Closest distance in AU
    distance_ld: float        # Closest distance in Lunar Distances
    velocity_km_s: float      # Relative velocity at close approach
    h_magnitude: Optional[float]  # Absolute magnitude (brightness proxy for size)
    diameter_est_m: Optional[float]  # Estimated diameter in meters

    @property
    def distance_km(self) -> float:
        """Distance in kilometers."""
        return self.distance_au * 1.496e8

    @property
    def distance_earth_radii(self) -> float:
        """Distance in Earth radii."""
        return self.distance_km / 6371.0

    @property
    def is_very_close(self) -> bool:
        """Within 1 Lunar Distance (~384,400 km)."""
        return self.distance_ld < 1.0

    @property
    def size_category(self) -> str:
        """Categorize object by estimated diameter."""
        if self.diameter_est_m is None:
            return "unknown-size"
        if self.diameter_est_m < 1:
            return "pebble"
        elif self.diameter_est_m < 10:
            return "boulder"
        elif self.diameter_est_m < 50:
            return "house-sized"
        elif self.diameter_est_m < 140:
            return "stadium-sized"
        elif self.diameter_est_m < 1000:
            return "city-threat"
        else:
            return "extinction-class"

    @property
    def approach_id(self) -> str:
        """Unique ID for this approach event."""
        date_str = self.approach_date.strftime('%Y%m%d')
        return f"{self.designation}_{date_str}"

    @property
    def prayer_string(self) -> str:
        """Format for Lexicon prayer output."""
        dist_str = f"{self.distance_ld:.2f}LD" if self.distance_ld < 10 else f"{self.distance_au:.4f}AU"
        return (
            f"neo-approach: {self.designation} "
            f"({self.size_category}) "
            f"dist={dist_str} "
            f"vel={self.velocity_km_s:.1f}km/s"
        )


def estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> float:
    """
    Estimate asteroid diameter from absolute magnitude.

    Uses the standard relation:
        D = 1329 / sqrt(albedo) * 10^(-H/5) km

    Args:
        h_mag: Absolute magnitude (H)
        albedo: Geometric albedo (default 0.14 for S-type)

    Returns:
        Estimated diameter in meters
    """
    d_km = 1329.0 / math.sqrt(albedo) * (10.0 ** (-h_mag / 5.0))
    return d_km * 1000.0  # Convert to meters


class CADClient:
    """
    Async client for NASA JPL Close Approach Data (CAD) API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

    Tracks near-Earth objects (asteroids and comets) making close
    approaches to Earth within configurable distance thresholds.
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
        sort: str = 'dist',
        limit: int = 100
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from NASA JPL CAD API.

        Args:
            start_date: Start of date range (default: now)
            end_date: End of date range (default: 7 days from now)
            dist_max_au: Maximum distance in AU (default 0.05 = ~7.5M km)
            sort: Sort field ('dist', 'date', 'h' for magnitude)
            limit: Maximum number of results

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
            logger.error(f"CAD API error: {e}")
            return []

    async def fetch_upcoming_week(self) -> List[CloseApproach]:
        """Convenience: fetch close approaches for the next 7 days."""
        return await self.fetch_close_approaches(
            start_date=datetime.utcnow(),
            end_date=datetime.utcnow() + timedelta(days=7),
            dist_max_au=0.05,
            sort='dist'
        )

    async def fetch_today(self) -> List[CloseApproach]:
        """Convenience: fetch close approaches for today only."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            start_date=now,
            end_date=now + timedelta(days=1),
            dist_max_au=0.2,  # Wider net for single day
            sort='dist'
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                h_mag = self._parse_float(
                    row[field_map['h']] if 'h' in field_map else None
                )
                diameter = estimate_diameter_from_h(h_mag) if h_mag is not None else None

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    orbit_id=str(row[field_map['orbit_id']]) if 'orbit_id' in field_map else None,
                    approach_date=self._parse_datetime(row[field_map.get('cd', 1)]),
                    distance_au=float(row[field_map.get('dist', 3)]),
                    distance_ld=float(row[field_map.get('dist_min', 4)]) if 'dist_min' in field_map else float(row[field_map.get('dist', 3)]) * 389.17,
                    velocity_km_s=float(row[field_map.get('v_rel', 6)]) if 'v_rel' in field_map else 0.0,
                    h_magnitude=h_mag,
                    diameter_est_m=diameter
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD date format."""
        formats = [
            '%Y-%b-%d %H:%M',  # CAD format: "2026-Mar-22 14:30"
            '%Y-%m-%d %H:%M:%S',
            '%Y-%m-%d %H:%M',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt)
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


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = CADClient()
    try:
        return await client.fetch_close_approaches(
            start_date=datetime.utcnow(),
            end_date=datetime.utcnow() + timedelta(days=days),
        )
    finally:
        await client.close()
