"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA NEO API for tracking asteroid and comet close approaches.

Fetches hourly/daily close approach data from NASA's NeoWs API.
Integrates with NIGHTWATCH alert system for proximity warnings.
"""

import aiohttp
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, date, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.NEO")


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    neo_id: str
    name: str
    close_approach_date: date
    close_approach_datetime: Optional[datetime]

    # Size estimates (meters)
    estimated_diameter_min_m: float
    estimated_diameter_max_m: float

    # Close approach parameters
    miss_distance_km: float
    miss_distance_lunar: float  # In lunar distances (1 LD = 384,400 km)
    relative_velocity_km_s: float

    # Hazard classification
    is_potentially_hazardous: bool
    is_sentry_object: bool  # On JPL Sentry impact monitoring list

    # Orbital data
    orbit_class: Optional[str] = None
    absolute_magnitude_h: Optional[float] = None

    @property
    def estimated_diameter_avg_m(self) -> float:
        """Average estimated diameter in meters."""
        return (self.estimated_diameter_min_m + self.estimated_diameter_max_m) / 2

    @property
    def miss_distance_earth_radii(self) -> float:
        """Miss distance in Earth radii (1 ER = 6,371 km)."""
        return self.miss_distance_km / 6371.0

    @property
    def size_category(self) -> str:
        """Categorize object by size."""
        avg = self.estimated_diameter_avg_m
        if avg < 1:
            return "pebble"
        elif avg < 10:
            return "boulder"
        elif avg < 50:
            return "house-sized"
        elif avg < 140:
            return "stadium-sized"
        elif avg < 1000:
            return "city-threatening"
        else:
            return "extinction-class"

    @property
    def threat_level(self) -> str:
        """Assess threat level based on size and distance."""
        if self.miss_distance_lunar < 0.5 and self.estimated_diameter_avg_m > 140:
            return "HIGH"
        elif self.miss_distance_lunar < 1.0 and self.is_potentially_hazardous:
            return "ELEVATED"
        elif self.miss_distance_lunar < 5.0 and self.is_potentially_hazardous:
            return "WATCH"
        elif self.miss_distance_lunar < 20.0:
            return "NOTICE"
        return "ROUTINE"

    @property
    def approach_id(self) -> str:
        """Unique identifier for this approach."""
        return f"neo_{self.neo_id}_{self.close_approach_date.isoformat()}"

    @property
    def coordinates_str(self) -> str:
        """Format for display (NEOs don't have fixed ground coords)."""
        return f"miss:{self.miss_distance_lunar:.2f}LD vel:{self.relative_velocity_km_s:.1f}km/s"

    def to_prayer_string(self) -> str:
        """Format for Lexicon prayer output."""
        hazard = "hazardous" if self.is_potentially_hazardous else "benign"
        return (
            f"neo-approach: {self.name} "
            f"({self.size_category}, {hazard}) "
            f"miss-distance: {self.miss_distance_lunar:.2f} lunar-distances"
        )


@dataclass
class NEOFeedSummary:
    """Summary of NEO feed data for a date range."""
    element_count: int
    close_approaches: List[CloseApproach]
    start_date: date
    end_date: date
    hazardous_count: int = 0
    closest_approach: Optional[CloseApproach] = None

    @property
    def has_hazardous(self) -> bool:
        return self.hazardous_count > 0


class NASANeoClient:
    """
    Async client for NASA NeoWs (Near Earth Object Web Service) API.

    API Documentation: https://api.nasa.gov/neo
    Default API key: DEMO_KEY (rate limited to 30 req/hr, 50 req/day)
    """

    BASE_URL = "https://api.nasa.gov/neo/rest/v1"

    def __init__(
        self,
        api_key: str = "DEMO_KEY",
        session: Optional[aiohttp.ClientSession] = None
    ):
        self.api_key = api_key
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

    async def fetch_feed(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> NEOFeedSummary:
        """
        Fetch NEO close approach feed for a date range.

        The API limits to 7 days per request.

        Args:
            start_date: Start date (default: today)
            end_date: End date (default: start_date + 7 days)

        Returns:
            NEOFeedSummary with all close approaches
        """
        if start_date is None:
            start_date = date.today()
        if end_date is None:
            end_date = start_date + timedelta(days=7)

        # API enforces max 7-day window
        if (end_date - start_date).days > 7:
            end_date = start_date + timedelta(days=7)

        params = {
            'start_date': start_date.isoformat(),
            'end_date': end_date.isoformat(),
            'api_key': self.api_key,
        }

        try:
            session = await self._get_session()
            async with session.get(
                f"{self.BASE_URL}/feed",
                params=params,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_feed(data, start_date, end_date)

        except aiohttp.ClientError as e:
            logger.error(f"NASA NEO API error: {e}")
            return NEOFeedSummary(
                element_count=0,
                close_approaches=[],
                start_date=start_date,
                end_date=end_date,
            )

    async def fetch_neo_by_id(self, neo_id: str) -> Optional[CloseApproach]:
        """
        Fetch detailed info for a specific NEO by its ID.

        Args:
            neo_id: The NEO reference ID

        Returns:
            CloseApproach for the next close approach, or None
        """
        params = {'api_key': self.api_key}

        try:
            session = await self._get_session()
            async with session.get(
                f"{self.BASE_URL}/neo/{neo_id}",
                params=params,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                approaches = self._parse_neo_object(data)
                return approaches[0] if approaches else None

        except aiohttp.ClientError as e:
            logger.error(f"NASA NEO lookup error for {neo_id}: {e}")
            return None

    def _parse_feed(
        self, data: dict, start_date: date, end_date: date
    ) -> NEOFeedSummary:
        """Parse NEO feed API response."""
        all_approaches = []
        element_count = data.get('element_count', 0)
        neo_objects = data.get('near_earth_objects', {})

        for date_str, objects in neo_objects.items():
            for obj in objects:
                approaches = self._parse_neo_object(obj)
                all_approaches.extend(approaches)

        # Sort by miss distance (closest first)
        all_approaches.sort(key=lambda a: a.miss_distance_km)

        hazardous = [a for a in all_approaches if a.is_potentially_hazardous]
        closest = all_approaches[0] if all_approaches else None

        return NEOFeedSummary(
            element_count=element_count,
            close_approaches=all_approaches,
            start_date=start_date,
            end_date=end_date,
            hazardous_count=len(hazardous),
            closest_approach=closest,
        )

    def _parse_neo_object(self, obj: dict) -> List[CloseApproach]:
        """Parse a single NEO object into close approach records."""
        approaches = []

        neo_id = str(obj.get('neo_reference_id', obj.get('id', 'unknown')))
        name = obj.get('name', 'unnamed').strip('()')

        # Size estimates
        diameter = obj.get('estimated_diameter', {})
        meters = diameter.get('meters', {})
        diam_min = self._parse_float(meters.get('estimated_diameter_min', 0))
        diam_max = self._parse_float(meters.get('estimated_diameter_max', 0))

        is_hazardous = bool(obj.get('is_potentially_hazardous_asteroid', False))
        is_sentry = bool(obj.get('is_sentry_object', False))
        abs_mag = self._parse_float(obj.get('absolute_magnitude_h'))

        # Orbit class
        orbital_data = obj.get('orbital_data', {})
        orbit_class_obj = orbital_data.get('orbit_class', {})
        orbit_class = orbit_class_obj.get('orbit_class_type') if orbit_class_obj else None

        for ca_data in obj.get('close_approach_data', []):
            try:
                ca_date_str = ca_data.get('close_approach_date', '')
                ca_date = date.fromisoformat(ca_date_str) if ca_date_str else date.today()

                # Parse datetime if available
                ca_datetime = None
                ca_full = ca_data.get('close_approach_date_full', '')
                if ca_full:
                    try:
                        ca_datetime = datetime.strptime(ca_full, '%Y-%b-%d %H:%M')
                    except ValueError:
                        pass

                miss = ca_data.get('miss_distance', {})
                velocity = ca_data.get('relative_velocity', {})

                approach = CloseApproach(
                    neo_id=neo_id,
                    name=name,
                    close_approach_date=ca_date,
                    close_approach_datetime=ca_datetime,
                    estimated_diameter_min_m=diam_min or 0,
                    estimated_diameter_max_m=diam_max or 0,
                    miss_distance_km=self._parse_float(miss.get('kilometers', 0)) or 0,
                    miss_distance_lunar=self._parse_float(miss.get('lunar', 0)) or 0,
                    relative_velocity_km_s=self._km_h_to_km_s(
                        self._parse_float(velocity.get('kilometers_per_hour', 0)) or 0
                    ),
                    is_potentially_hazardous=is_hazardous,
                    is_sentry_object=is_sentry,
                    orbit_class=orbit_class,
                    absolute_magnitude_h=abs_mag,
                )
                approaches.append(approach)
            except (KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for NEO {neo_id} approach: {e}")
                continue

        return approaches

    @staticmethod
    def _parse_float(value) -> Optional[float]:
        if value is None or value == '':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _km_h_to_km_s(km_h: float) -> float:
        """Convert km/h to km/s."""
        return km_h / 3600.0


async def fetch_todays_approaches(api_key: str = "DEMO_KEY") -> NEOFeedSummary:
    """Convenience function to fetch today's close approaches."""
    client = NASANeoClient(api_key=api_key)
    try:
        today = date.today()
        return await client.fetch_feed(
            start_date=today,
            end_date=today + timedelta(days=1),
        )
    finally:
        await client.close()
