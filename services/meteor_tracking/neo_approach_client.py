"""
NIGHTWATCH NEO Close Approach Client
NASA CNEOS Close Approach Data API integration.

Tracks near-Earth objects making close passes to detect potential
observation opportunities and early-warning situations like 2026 EG1
(bus-sized asteroid, 4 days warning, closer than the Moon).

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")

# Earth-Moon distance in AU for LD calculations
LUNAR_DISTANCE_AU = 0.00257


@dataclass
class NEOApproach:
    """A near-Earth object close approach event."""
    designation: str
    close_approach_date: datetime
    nominal_distance_au: float
    minimum_distance_au: float
    relative_velocity_km_s: float
    estimated_diameter_min_m: Optional[float]
    estimated_diameter_max_m: Optional[float]
    absolute_magnitude_h: Optional[float]
    orbit_id: Optional[str]

    @property
    def distance_lunar(self) -> float:
        """Distance in Lunar Distances (LD)."""
        return self.nominal_distance_au / LUNAR_DISTANCE_AU

    @property
    def distance_km(self) -> float:
        """Distance in kilometers."""
        return self.nominal_distance_au * 1.496e8

    @property
    def is_sub_lunar(self) -> bool:
        """Whether approach is closer than the Moon."""
        return self.distance_lunar < 1.0

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        if self.estimated_diameter_max_m is None:
            return "unknown"
        d = self.estimated_diameter_max_m
        if d < 1:
            return "pebble"
        elif d < 10:
            return "car-sized"
        elif d < 25:
            return "bus-sized"
        elif d < 50:
            return "house-sized"
        elif d < 140:
            return "stadium-sized"
        elif d < 1000:
            return "city-threatening"
        else:
            return "extinction-class"

    @property
    def threat_level(self) -> str:
        """Simple threat assessment based on size and distance."""
        if self.estimated_diameter_max_m is None:
            return "unknown"
        d = self.estimated_diameter_max_m
        ld = self.distance_lunar

        if d >= 140 and ld < 5:
            return "elevated"
        elif d >= 50 and ld < 1:
            return "close-watch"
        elif ld < 1:
            return "notable"
        elif ld < 5:
            return "routine"
        else:
            return "distant"

    @property
    def approach_str(self) -> str:
        """Format for Lexicon prayer output."""
        size = self.size_category
        dist = f"{self.distance_lunar:.2f}LD"
        if self.is_sub_lunar:
            dist = f"{self.distance_lunar:.2f}LD (sub-lunar)"
        return f"{self.designation} {size} at {dist}"

    @property
    def coordinates_str(self) -> str:
        """Format designation and distance as compact string."""
        return f"{self.designation} {self.distance_lunar:.1f}LD {self.relative_velocity_km_s:.1f}km/s"


class NEOApproachClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    Fetches upcoming and recent near-Earth object close approaches.
    Complements the CNEOSClient (fireballs) by tracking objects
    before they potentially enter the atmosphere.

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

    async def fetch_approaches(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        max_distance_au: float = 0.05,
        min_diameter_m: Optional[float] = None,
        sort_by: str = "dist",
        limit: int = 100,
    ) -> List[NEOApproach]:
        """
        Fetch NEO close approach data from CNEOS API.

        Args:
            start_date: Start of date range (default: now)
            end_date: End of date range (default: 7 days from now)
            max_distance_au: Maximum distance in AU (default 0.05 = ~19.5 LD)
            min_diameter_m: Minimum estimated diameter in meters
            sort_by: Sort field ('dist', 'date', 'v-rel', 'h')
            limit: Maximum number of results

        Returns:
            List of NEOApproach objects sorted by requested field
        """
        if start_date is None:
            start_date = datetime.utcnow()
        if end_date is None:
            end_date = datetime.utcnow() + timedelta(days=7)

        params = {
            'date-min': start_date.strftime('%Y-%m-%d'),
            'date-max': end_date.strftime('%Y-%m-%d'),
            'dist-max': f'{max_distance_au}',
            'sort': sort_by,
            'limit': limit,
            'diameter': 'true',
        }

        if min_diameter_m is not None:
            # API uses km for diameter filter
            params['diameter-min'] = f'{min_diameter_m / 1000:.4f}'

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=30
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"CNEOS CAD API error: {e}")
            return []

    async def fetch_sub_lunar(
        self,
        days_ahead: int = 30,
    ) -> List[NEOApproach]:
        """
        Fetch only sub-lunar distance approaches (closer than the Moon).

        These are the most notable events for NIGHTWATCH alerting.
        Example: 2026 EG1 passed at 0.83 LD on March 12, 2026.

        Args:
            days_ahead: How many days ahead to search

        Returns:
            List of NEOApproach objects closer than 1 LD
        """
        approaches = await self.fetch_approaches(
            end_date=datetime.utcnow() + timedelta(days=days_ahead),
            max_distance_au=LUNAR_DISTANCE_AU,  # 1 LD
            sort_by='dist',
        )
        return approaches

    async def fetch_recent(
        self,
        days_back: int = 7,
        max_distance_au: float = 0.05,
    ) -> List[NEOApproach]:
        """
        Fetch recent close approaches (past events).

        Args:
            days_back: How many days to look back
            max_distance_au: Maximum distance filter

        Returns:
            List of recent NEOApproach objects
        """
        return await self.fetch_approaches(
            start_date=datetime.utcnow() - timedelta(days=days_back),
            end_date=datetime.utcnow(),
            max_distance_au=max_distance_au,
            sort_by='date',
        )

    def _parse_approaches(self, data: dict) -> List[NEOApproach]:
        """Parse API response into NEOApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                approach = NEOApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    close_approach_date=self._parse_datetime(
                        row[field_map['cd']] if 'cd' in field_map else ''
                    ),
                    nominal_distance_au=self._parse_float(
                        row[field_map['dist']] if 'dist' in field_map else None
                    ) or 0.0,
                    minimum_distance_au=self._parse_float(
                        row[field_map['dist_min']] if 'dist_min' in field_map else None
                    ) or 0.0,
                    relative_velocity_km_s=self._parse_float(
                        row[field_map['v_rel']] if 'v_rel' in field_map else None
                    ) or 0.0,
                    estimated_diameter_min_m=self._diameter_to_meters(
                        row[field_map['diameter']] if 'diameter' in field_map else None,
                        factor=0.5,
                    ),
                    estimated_diameter_max_m=self._diameter_to_meters(
                        row[field_map['diameter']] if 'diameter' in field_map else None,
                        factor=1.5,
                    ),
                    absolute_magnitude_h=self._parse_float(
                        row[field_map['h']] if 'h' in field_map else None
                    ),
                    orbit_id=str(row[field_map['orbit_id']]) if 'orbit_id' in field_map else None,
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CNEOS CAD date format."""
        # CAD API returns dates like "2026-Mar-12 03:27"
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
        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _diameter_to_meters(self, value, factor: float = 1.0) -> Optional[float]:
        """Convert API diameter (km) to meters with estimation factor."""
        f = self._parse_float(value)
        if f is None:
            return None
        return f * 1000 * factor


def estimate_diameter_from_h(h_magnitude: float, albedo: float = 0.14) -> float:
    """
    Estimate asteroid diameter from absolute magnitude H.

    Uses the standard formula:
        D = 1329 / sqrt(albedo) * 10^(-H/5) km

    Args:
        h_magnitude: Absolute magnitude (H)
        albedo: Assumed geometric albedo (default 0.14 for S-type)

    Returns:
        Estimated diameter in meters
    """
    d_km = 1329.0 / math.sqrt(albedo) * 10 ** (-h_magnitude / 5.0)
    return d_km * 1000  # Convert to meters


async def fetch_upcoming_approaches(
    days: int = 7, max_distance_au: float = 0.05
) -> List[NEOApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = NEOApproachClient()
    try:
        return await client.fetch_approaches(
            end_date=datetime.utcnow() + timedelta(days=days),
            max_distance_au=max_distance_au,
        )
    finally:
        await client.close()
