"""
NIGHTWATCH Close Approach Data Client
NASA CNEOS Close Approach API for tracking near-Earth objects.

presa-nightwatch. wit-sky-visitors.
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
    """A near-Earth object close approach event from NASA CNEOS."""
    designation: str           # Object designation (e.g., "2026 EG1")
    orbit_id: Optional[str]    # JPL orbit solution ID
    close_approach_date: datetime
    nominal_distance_au: float  # Nominal distance in AU
    minimum_distance_au: float  # Minimum possible distance in AU
    maximum_distance_au: float  # Maximum possible distance in AU
    velocity_km_s: float       # Relative velocity at close approach
    velocity_km_h: float       # Relative velocity in km/h
    estimated_diameter_min_m: Optional[float]  # Min estimated diameter (meters)
    estimated_diameter_max_m: Optional[float]  # Max estimated diameter (meters)
    absolute_magnitude_h: Optional[float]       # Absolute magnitude (H)
    orbit_class: Optional[str]  # Orbit classification (Apollo, Aten, etc.)

    # Constants
    AU_TO_KM = 149_597_870.7
    LUNAR_DISTANCE_KM = 384_400.0
    AU_TO_LD = AU_TO_KM / LUNAR_DISTANCE_KM

    @property
    def distance_km(self) -> float:
        """Nominal distance in kilometers."""
        return self.nominal_distance_au * self.AU_TO_KM

    @property
    def distance_miles(self) -> float:
        """Nominal distance in miles."""
        return self.distance_km * 0.621371

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (1 LD = Moon's distance)."""
        return self.nominal_distance_au * self.AU_TO_LD

    @property
    def is_sub_lunar(self) -> bool:
        """Whether the object passes closer than the Moon."""
        return self.distance_lunar < 1.0

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        if self.estimated_diameter_max_m is None:
            return "unknown-size"
        d = self.estimated_diameter_max_m
        if d < 1:
            return "pebble"
        elif d < 5:
            return "boulder"
        elif d < 15:
            return "bus-size"
        elif d < 50:
            return "house-size"
        elif d < 150:
            return "airplane-size"
        elif d < 500:
            return "stadium-size"
        elif d < 1000:
            return "skyscraper-size"
        else:
            return "mountain-size"

    @property
    def threat_level(self) -> str:
        """Rough threat assessment based on size and distance."""
        if self.estimated_diameter_max_m is None:
            return "unknown"
        d = self.estimated_diameter_max_m
        dist_ld = self.distance_lunar

        if d > 140 and dist_ld < 1:
            return "significant"
        elif d > 50 and dist_ld < 5:
            return "noteworthy"
        elif dist_ld < 1:
            return "close-pass"
        elif dist_ld < 5:
            return "moderate"
        else:
            return "routine"

    @property
    def coordinates_str(self) -> str:
        """Format distance for Lexicon output."""
        ld = self.distance_lunar
        if ld < 1:
            return f"{self.distance_km:,.0f}km ({ld:.2f}LD, sub-lunar)"
        return f"{self.distance_km:,.0f}km ({ld:.1f}LD)"

    @property
    def approach_id(self) -> str:
        """Generate unique ID for this approach."""
        date_str = self.close_approach_date.strftime('%Y%m%d')
        return f"CA_{self.designation.replace(' ', '_')}_{date_str}"

    @property
    def size_str(self) -> str:
        """Human-readable size string."""
        if self.estimated_diameter_min_m and self.estimated_diameter_max_m:
            if self.estimated_diameter_max_m < 1:
                return f"{self.estimated_diameter_min_m*100:.0f}-{self.estimated_diameter_max_m*100:.0f}cm"
            return f"{self.estimated_diameter_min_m:.0f}-{self.estimated_diameter_max_m:.0f}m"
        return "size-unknown"

    @property
    def velocity_str(self) -> str:
        """Human-readable velocity string."""
        return f"{self.velocity_km_s:.1f}km/s ({self.velocity_km_h:,.0f}km/h)"


class CADClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

    Tracks asteroids and comets making close approaches to Earth,
    providing distance, velocity, and size estimates.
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
        diameter_min_km: Optional[float] = None,
        sort: str = "date",
        limit: int = 100,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from NASA CNEOS CAD API.

        Args:
            date_min: Start of date range (default: now)
            date_max: End of date range (default: 60 days from now)
            dist_max_au: Maximum distance in AU (default: 0.05 AU ~ 20 LD)
            diameter_min_km: Minimum estimated diameter in km
            sort: Sort field (date, dist, v-rel, h)
            limit: Maximum number of results

        Returns:
            List of CloseApproach objects sorted by date
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = datetime.utcnow() + timedelta(days=60)

        params = {
            'date-min': date_min.strftime('%Y-%m-%d'),
            'date-max': date_max.strftime('%Y-%m-%d'),
            'dist-max': f'{dist_max_au}',
            'sort': sort,
            'limit': limit,
            'diameter': 'true',    # Include diameter estimates
            'fullname': 'true',    # Include full object name
        }

        if diameter_min_km:
            params['diameter-min'] = f'{diameter_min_km}'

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

    async def fetch_recent_and_upcoming(
        self,
        days_back: int = 7,
        days_forward: int = 7,
        dist_max_au: float = 0.05,
    ) -> List[CloseApproach]:
        """
        Fetch both recent and upcoming close approaches.

        Useful for hourly scanning to capture events that just happened
        and events coming soon.
        """
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now - timedelta(days=days_back),
            date_max=now + timedelta(days=days_forward),
            dist_max_au=dist_max_au,
        )

    async def fetch_sub_lunar(
        self,
        days_forward: int = 30,
    ) -> List[CloseApproach]:
        """
        Fetch approaches closer than the Moon (< 1 LD).
        These are the most notable events for nightwatch.
        """
        return await self.fetch_close_approaches(
            dist_max_au=0.00257,  # ~1 lunar distance in AU
            date_max=datetime.utcnow() + timedelta(days=days_forward),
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
                    designation=self._get_field(row, field_map, 'des', ''),
                    orbit_id=self._get_field(row, field_map, 'orbit_id', None),
                    close_approach_date=self._parse_datetime(
                        self._get_field(row, field_map, 'cd', '')
                    ),
                    nominal_distance_au=self._parse_float(
                        self._get_field(row, field_map, 'dist', 0)
                    ) or 0.0,
                    minimum_distance_au=self._parse_float(
                        self._get_field(row, field_map, 'dist_min', 0)
                    ) or 0.0,
                    maximum_distance_au=self._parse_float(
                        self._get_field(row, field_map, 'dist_max', 0)
                    ) or 0.0,
                    velocity_km_s=self._parse_float(
                        self._get_field(row, field_map, 'v_rel', 0)
                    ) or 0.0,
                    velocity_km_h=(
                        self._parse_float(
                            self._get_field(row, field_map, 'v_rel', 0)
                        ) or 0.0
                    ) * 3600,
                    estimated_diameter_min_m=self._diameter_to_meters(
                        self._get_field(row, field_map, 'diameter', None),
                        factor=0.5  # rough min estimate
                    ),
                    estimated_diameter_max_m=self._diameter_to_meters(
                        self._get_field(row, field_map, 'diameter', None),
                        factor=1.5  # rough max estimate
                    ),
                    absolute_magnitude_h=self._parse_float(
                        self._get_field(row, field_map, 'h', None)
                    ),
                    orbit_class=self._get_field(row, field_map, 'orbit_class', None),
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _get_field(self, row: list, field_map: dict, field_name: str, default):
        """Safely get a field from a row."""
        if field_name in field_map:
            idx = field_map[field_name]
            if idx < len(row):
                return row[idx]
        return default

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API datetime format."""
        formats = [
            '%Y-%b-%d %H:%M',   # "2026-Mar-23 09:30"
            '%Y-%m-%d %H:%M',
            '%Y-%m-%d %H:%M:%S',
            '%Y-%m-%d',
        ]
        if not date_str:
            return datetime.utcnow()
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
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

    def _diameter_to_meters(self, diameter_km, factor: float = 1.0) -> Optional[float]:
        """Convert diameter from km to meters with scaling factor."""
        if diameter_km is None or diameter_km == '':
            return None
        try:
            return float(diameter_km) * 1000 * factor
        except (ValueError, TypeError):
            return None


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = CADClient()
    try:
        return await client.fetch_close_approaches(
            date_max=datetime.utcnow() + timedelta(days=days),
        )
    finally:
        await client.close()


async def fetch_notable_approaches(days: int = 30) -> List[CloseApproach]:
    """Fetch notable approaches (sub-lunar or large objects)."""
    client = CADClient()
    try:
        approaches = await client.fetch_recent_and_upcoming(
            days_back=7,
            days_forward=days,
        )
        # Filter to notable ones
        notable = [
            a for a in approaches
            if a.is_sub_lunar or a.threat_level in ('significant', 'noteworthy', 'close-pass')
        ]
        return notable if notable else approaches[:10]
    finally:
        await client.close()
