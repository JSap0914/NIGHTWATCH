"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA SBDB Close-Approach Data API integration.

Tracks asteroids and comets making close approaches to Earth.
API: https://ssd-api.jpl.nasa.gov/cad.api
"""

import aiohttp
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.NEO")


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str  # Object designation (e.g., "2024 YR4")
    orbit_id: Optional[str]
    close_approach_date: datetime
    distance_au: float  # Distance in AU
    distance_lunar: float  # Distance in Lunar distances
    distance_km: float  # Distance in km
    velocity_km_s: float  # Relative velocity
    absolute_magnitude: Optional[float]  # H parameter
    estimated_diameter_m: Optional[float]

    @property
    def distance_earth_radii(self) -> float:
        """Distance in Earth radii (6371 km)."""
        return self.distance_km / 6371.0

    @property
    def is_very_close(self) -> bool:
        """Within 1 lunar distance."""
        return self.distance_lunar < 1.0

    @property
    def is_notable(self) -> bool:
        """Notable approach: close AND sizeable."""
        close = self.distance_lunar < 5.0
        sizeable = self.estimated_diameter_m and self.estimated_diameter_m > 10
        return close and (sizeable or self.is_very_close)

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        if self.estimated_diameter_m is None:
            return "unknown size"
        d = self.estimated_diameter_m
        if d < 1:
            return "pebble-class"
        elif d < 10:
            return "boulder-class"
        elif d < 50:
            return "house-class"
        elif d < 140:
            return "stadium-class"
        elif d < 1000:
            return "city-class"
        else:
            return "extinction-class"

    @property
    def summary(self) -> str:
        """One-line summary."""
        dist_str = f"{self.distance_lunar:.1f} LD" if self.distance_lunar < 10 else f"{self.distance_au:.4f} AU"
        size_str = f" ({self.size_category})" if self.estimated_diameter_m else ""
        return (
            f"{self.designation}: {self.close_approach_date.strftime('%Y-%m-%d %H:%M')} "
            f"at {dist_str}, {self.velocity_km_s:.1f} km/s{size_str}"
        )


def estimate_diameter_from_h(h_magnitude: float, albedo: float = 0.14) -> float:
    """
    Estimate diameter in meters from absolute magnitude H.

    Uses the standard formula:
    D = 1329 / sqrt(albedo) * 10^(-H/5) km
    Default albedo 0.14 (S-type asteroid average).
    """
    d_km = (1329.0 / (albedo ** 0.5)) * (10.0 ** (-h_magnitude / 5.0))
    return d_km * 1000.0  # Convert to meters


class NEOClient:
    """
    Async client for NASA SBDB Close-Approach Data API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

    Provides near-Earth object close approach data including
    asteroids and comets passing near Earth.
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
        max_distance_au: float = 0.05,  # ~7.5 million km, ~19.5 LD
        min_diameter_m: Optional[float] = None,
        limit: int = 50,
    ) -> List[CloseApproach]:
        """
        Fetch upcoming/recent close approaches.

        Args:
            start_date: Start of date window (default: today)
            end_date: End of date window (default: 7 days ahead)
            max_distance_au: Maximum distance filter in AU
            min_diameter_m: Minimum estimated diameter filter
            limit: Max results

        Returns:
            List of CloseApproach objects sorted by date
        """
        if start_date is None:
            start_date = datetime.utcnow()
        if end_date is None:
            end_date = datetime.utcnow() + timedelta(days=7)

        params = {
            'date-min': start_date.strftime('%Y-%m-%d'),
            'date-max': end_date.strftime('%Y-%m-%d'),
            'dist-max': f'{max_distance_au}',
            'sort': 'date',
            'limit': limit,
        }

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=30
            ) as response:
                response.raise_for_status()
                data = await response.json()
                approaches = self._parse_approaches(data)

                # Filter by diameter if requested
                if min_diameter_m:
                    approaches = [
                        a for a in approaches
                        if a.estimated_diameter_m is None
                        or a.estimated_diameter_m >= min_diameter_m
                    ]

                return approaches

        except aiohttp.ClientError as e:
            logger.error(f"NEO API error: {e}")
            return []

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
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
                diameter = estimate_diameter_from_h(h_mag) if h_mag else None

                dist_au = self._parse_float(row[field_map.get('dist', -1)])
                dist_km = dist_au * 1.496e8 if dist_au else 0  # AU to km

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    orbit_id=str(row[field_map['orbit_id']]) if 'orbit_id' in field_map else None,
                    close_approach_date=self._parse_datetime(
                        row[field_map.get('cd', 0)]
                    ),
                    distance_au=dist_au or 0,
                    distance_lunar=dist_au * 389.17 if dist_au else 0,  # AU to LD
                    distance_km=dist_km,
                    velocity_km_s=self._parse_float(
                        row[field_map.get('v_rel', -1)]
                    ) or 0,
                    absolute_magnitude=h_mag,
                    estimated_diameter_m=diameter,
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for NEO approach: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API date format."""
        # CAD API uses format like "2026-Mar-21 09:30"
        formats = [
            '%Y-%b-%d %H:%M',
            '%Y-%m-%d %H:%M:%S',
            '%Y-%m-%d %H:%M',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.warning(f"Could not parse NEO date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_upcoming_approaches(
    days: int = 7,
    max_distance_au: float = 0.05,
) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_close_approaches(
            end_date=datetime.utcnow() + timedelta(days=days),
            max_distance_au=max_distance_au,
        )
    finally:
        await client.close()
