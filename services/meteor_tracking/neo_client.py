"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA SBDB Close-Approach Data API (CAD) and NEO Feed

Tracks asteroids and comets passing near Earth.
Complements fireball_client.py with pre-approach awareness.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# Astronomical unit in kilometers
AU_KM = 149_597_870.7
# Lunar distance in kilometers
LD_KM = 384_400.0


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str
    orbit_id: Optional[str]
    fullname: Optional[str]
    approach_date: datetime
    distance_au: float
    distance_ld: float
    velocity_km_s: float
    velocity_km_h: float
    h_mag: Optional[float]  # Absolute magnitude (brightness/size proxy)
    diameter_min_m: Optional[float]
    diameter_max_m: Optional[float]
    orbit_class: Optional[str]

    @property
    def distance_km(self) -> float:
        """Distance in kilometers."""
        return self.distance_au * AU_KM

    @property
    def distance_miles(self) -> float:
        """Distance in miles."""
        return self.distance_km * 0.621371

    @property
    def is_within_lunar_distance(self) -> bool:
        """Check if approach is closer than the Moon."""
        return self.distance_ld < 1.0

    @property
    def is_potentially_hazardous(self) -> bool:
        """
        Rough PHA criteria check.
        MOID < 0.05 AU and H < 22 (diameter > ~140m).
        """
        if self.h_mag is not None and self.h_mag < 22:
            return self.distance_au < 0.05
        return False

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        if self.diameter_max_m is None:
            if self.h_mag is not None:
                # Estimate from H magnitude (assuming albedo 0.14)
                d = 1329 * (10 ** (-self.h_mag / 5)) / math.sqrt(0.14)
                return self._categorize_diameter(d)
            return "unknown"
        avg = (self.diameter_min_m + self.diameter_max_m) / 2
        return self._categorize_diameter(avg)

    @staticmethod
    def _categorize_diameter(d_meters: float) -> str:
        if d_meters < 1:
            return "pebble"
        elif d_meters < 10:
            return "car-sized"
        elif d_meters < 50:
            return "bus-sized"
        elif d_meters < 140:
            return "building-sized"
        elif d_meters < 500:
            return "stadium-sized"
        elif d_meters < 1000:
            return "mountain-sized"
        else:
            return "city-killer"

    @property
    def approach_id(self) -> str:
        """Unique ID for this approach event."""
        date_str = self.approach_date.strftime('%Y%m%d')
        return f"{self.designation}_{date_str}"

    @property
    def summary(self) -> str:
        """Human-readable one-line summary."""
        dist_str = f"{self.distance_ld:.2f} LD" if self.distance_ld < 20 else f"{self.distance_au:.4f} AU"
        size = self.size_category
        name = self.fullname or self.designation
        return f"{name} ({size}) at {dist_str}, {self.velocity_km_s:.1f} km/s"

    @property
    def lexicon_str(self) -> str:
        """Format for Lexicon prayer output."""
        dist = f"{self.distance_ld:.2f}LD"
        name = self.designation
        return f"neo-approach: {name} {dist} {self.size_category} {self.velocity_km_s:.0f}km/s"


@dataclass
class NEOStats:
    """Summary statistics from a close approach query."""
    total_count: int
    within_lunar: int
    closest_designation: Optional[str]
    closest_distance_ld: Optional[float]
    largest_designation: Optional[str]
    largest_diameter_m: Optional[float]
    query_start: datetime
    query_end: datetime


class CADClient:
    """
    Async client for NASA SBDB Close-Approach Data (CAD) API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
    No API key required. Rate limit: ~1000 requests/day.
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
        min_h_mag: Optional[float] = None,
        sort: str = "dist",
        limit: int = 100
    ) -> List[CloseApproach]:
        """
        Fetch near-Earth object close approaches.

        Args:
            start_date: Start of date range (default: today)
            end_date: End of date range (default: 7 days from now)
            dist_max_au: Maximum approach distance in AU (default: 0.05 AU ~19.5 LD)
            min_h_mag: Minimum absolute magnitude (filters out tiny objects)
            sort: Sort field ('dist', 'date', 'h', 'v-inf')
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
            'diameter': 'true',  # Include diameter estimates
        }

        if min_h_mag is not None:
            params['h-max'] = str(min_h_mag)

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

    async def fetch_today(self, dist_max_au: float = 0.05) -> List[CloseApproach]:
        """Fetch close approaches for today."""
        today = datetime.utcnow()
        tomorrow = today + timedelta(days=1)
        return await self.fetch_close_approaches(
            start_date=today, end_date=tomorrow, dist_max_au=dist_max_au
        )

    async def fetch_this_week(self, dist_max_au: float = 0.05) -> List[CloseApproach]:
        """Fetch close approaches for the next 7 days."""
        return await self.fetch_close_approaches(dist_max_au=dist_max_au)

    async def fetch_notable(
        self,
        days: int = 30,
        max_distance_ld: float = 5.0
    ) -> List[CloseApproach]:
        """
        Fetch notable close approaches (within N lunar distances).

        Args:
            days: Number of days to search
            max_distance_ld: Maximum distance in lunar distances

        Returns:
            Close approaches sorted by distance
        """
        max_au = max_distance_ld * LD_KM / AU_KM
        start = datetime.utcnow()
        end = start + timedelta(days=days)
        return await self.fetch_close_approaches(
            start_date=start, end_date=end, dist_max_au=max_au
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.warning(f"CAD API: unexpected response format (count={data.get('count', '?')})")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                approach = CloseApproach(
                    designation=self._get_field(row, field_map, 'des', ''),
                    orbit_id=self._get_field(row, field_map, 'orbit_id'),
                    fullname=self._get_field_str(row, field_map, 'fullname'),
                    approach_date=self._parse_datetime(
                        self._get_field(row, field_map, 'cd', '')
                    ),
                    distance_au=self._parse_float(
                        self._get_field(row, field_map, 'dist')
                    ) or 0.0,
                    distance_ld=self._parse_float(
                        self._get_field(row, field_map, 'dist_min')
                    ) or 0.0,
                    velocity_km_s=self._parse_float(
                        self._get_field(row, field_map, 'v_rel')
                    ) or 0.0,
                    velocity_km_h=0.0,  # Computed below
                    h_mag=self._parse_float(
                        self._get_field(row, field_map, 'h')
                    ),
                    diameter_min_m=self._diameter_to_meters(
                        self._get_field(row, field_map, 'diameter')
                    ),
                    diameter_max_m=self._diameter_to_meters(
                        self._get_field(row, field_map, 'diameter_sigma')
                    ),
                    orbit_class=self._get_field_str(row, field_map, 'orbit_class')
                )

                # Compute derived fields
                approach.velocity_km_h = approach.velocity_km_s * 3600
                # CAD API returns dist in AU and dist_min in AU (not LD)
                # Convert dist to LD for the distance_ld field
                approach.distance_ld = approach.distance_au * AU_KM / LD_KM

                # Handle diameter: if sigma given, use it as max estimate
                if approach.diameter_min_m and approach.diameter_max_m:
                    # diameter_sigma is the uncertainty, compute max
                    approach.diameter_max_m = (
                        approach.diameter_min_m + approach.diameter_max_m
                    )

                approaches.append(approach)
            except (IndexError, KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _get_field(self, row: list, field_map: dict, name: str, default=None):
        """Safely get a field from a row by name."""
        idx = field_map.get(name)
        if idx is not None and idx < len(row):
            return row[idx]
        return default

    def _get_field_str(self, row: list, field_map: dict, name: str) -> Optional[str]:
        """Get field as stripped string."""
        val = self._get_field(row, field_map, name)
        if val is not None:
            return str(val).strip()
        return None

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API datetime format."""
        formats = [
            '%Y-%b-%d %H:%M',   # 2026-Mar-21 09:30
            '%Y-%m-%d %H:%M',   # 2026-03-21 09:30
            '%Y-%b-%d',         # 2026-Mar-21
            '%Y-%m-%d',         # 2026-03-21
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

    def _diameter_to_meters(self, value) -> Optional[float]:
        """Convert diameter value (km in API) to meters."""
        f = self._parse_float(value)
        if f is not None:
            return f * 1000  # API returns km, we want meters
        return None

    def compute_stats(self, approaches: List[CloseApproach],
                      start: datetime, end: datetime) -> NEOStats:
        """Compute summary statistics from a list of approaches."""
        within_lunar = [a for a in approaches if a.is_within_lunar_distance]

        closest = min(approaches, key=lambda a: a.distance_au) if approaches else None
        largest = None
        max_diam = 0
        for a in approaches:
            d = a.diameter_max_m or 0
            if d > max_diam:
                max_diam = d
                largest = a

        return NEOStats(
            total_count=len(approaches),
            within_lunar=len(within_lunar),
            closest_designation=closest.designation if closest else None,
            closest_distance_ld=closest.distance_ld if closest else None,
            largest_designation=largest.designation if largest else None,
            largest_diameter_m=max_diam if largest else None,
            query_start=start,
            query_end=end
        )


async def fetch_close_approaches_today() -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = CADClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()


async def fetch_notable_approaches(days: int = 7, max_ld: float = 5.0) -> List[CloseApproach]:
    """Convenience function to fetch notable upcoming approaches."""
    client = CADClient()
    try:
        return await client.fetch_notable(days=days, max_distance_ld=max_ld)
    finally:
        await client.close()
