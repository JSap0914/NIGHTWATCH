"""
NIGHTWATCH Near-Earth Object (NEO) Client
NASA NEO Feed and Close Approach Data

Tracks asteroids and comets approaching Earth.
Part of the hourly scan system for objects of interest.
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, date
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")

# NASA API key - DEMO_KEY for development, real key for production
DEFAULT_API_KEY = "DEMO_KEY"


@dataclass
class NearEarthObject:
    """A near-Earth object from NASA NEO Feed."""
    neo_id: str
    name: str
    absolute_magnitude_h: float
    estimated_diameter_min_m: float
    estimated_diameter_max_m: float
    is_potentially_hazardous: bool
    close_approach_date: datetime
    relative_velocity_km_s: float
    miss_distance_km: float
    miss_distance_lunar: float
    orbiting_body: str

    @property
    def size_class(self) -> str:
        """Classify NEO by estimated size."""
        avg_m = (self.estimated_diameter_min_m + self.estimated_diameter_max_m) / 2
        if avg_m < 1:
            return "sub-meter"
        elif avg_m < 10:
            return "small"
        elif avg_m < 100:
            return "medium"
        elif avg_m < 1000:
            return "large"
        else:
            return "very-large"

    @property
    def threat_description(self) -> str:
        """Human-readable threat assessment."""
        if self.miss_distance_lunar < 1:
            return "extremely-close (sub-lunar)"
        elif self.miss_distance_lunar < 5:
            return "very-close"
        elif self.miss_distance_lunar < 20:
            return "close-approach"
        else:
            return "distant-pass"

    @property
    def energy_estimate_kt(self) -> Optional[float]:
        """Rough kinetic energy estimate in kilotons TNT equivalent.

        KE = 0.5 * m * v^2, assuming density ~2500 kg/m^3 (stony asteroid)
        """
        avg_m = (self.estimated_diameter_min_m + self.estimated_diameter_max_m) / 2
        radius_m = avg_m / 2
        volume_m3 = (4/3) * math.pi * radius_m ** 3
        mass_kg = volume_m3 * 2500  # stony asteroid density
        v_m_s = self.relative_velocity_km_s * 1000
        ke_joules = 0.5 * mass_kg * v_m_s ** 2
        kt_tnt = ke_joules / 4.184e12  # 1 kt TNT = 4.184e12 J
        return kt_tnt

    @property
    def lexicon_str(self) -> str:
        """Format for Lexicon prayer output."""
        hazard = "hazardous" if self.is_potentially_hazardous else "non-hazardous"
        return (
            f"neo-approach: {self.name} ({self.size_class}, {hazard}) "
            f"miss {self.miss_distance_lunar:.1f} lunar-distances "
            f"at {self.relative_velocity_km_s:.1f} km/s"
        )


@dataclass
class NEOSummary:
    """Summary of NEO activity for a date range."""
    start_date: date
    end_date: date
    total_count: int
    hazardous_count: int
    closest_approach: Optional[NearEarthObject]
    largest_object: Optional[NearEarthObject]
    objects: List[NearEarthObject]

    @property
    def lexicon_str(self) -> str:
        """Format for Lexicon prayer output."""
        lines = [
            f"neo-scan: {self.start_date} to {self.end_date}",
            f"total-objects: {self.total_count}",
            f"hazardous-count: {self.hazardous_count}",
        ]
        if self.closest_approach:
            lines.append(
                f"closest: {self.closest_approach.name} "
                f"at {self.closest_approach.miss_distance_lunar:.1f} LD"
            )
        if self.largest_object:
            avg = (self.largest_object.estimated_diameter_min_m +
                   self.largest_object.estimated_diameter_max_m) / 2
            lines.append(f"largest: {self.largest_object.name} (~{avg:.0f}m)")
        return "\n".join(lines)


class NEOClient:
    """
    Async client for NASA NEO (Near-Earth Object) Feed API.

    API Documentation: https://api.nasa.gov/neo/
    Endpoints:
      - /neo/rest/v1/feed: NEOs by close approach date
      - /neo/rest/v1/neo/{id}: Lookup specific NEO
    """

    BASE_URL = "https://api.nasa.gov/neo/rest/v1"

    def __init__(
        self,
        api_key: str = DEFAULT_API_KEY,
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
        end_date: Optional[date] = None
    ) -> NEOSummary:
        """
        Fetch NEO close approach data for a date range.

        Args:
            start_date: Start date (default: today)
            end_date: End date (default: start + 7 days, max 7 days)

        Returns:
            NEOSummary with all objects for the date range
        """
        if start_date is None:
            start_date = date.today()
        if end_date is None:
            end_date = start_date + timedelta(days=7)

        # API max range is 7 days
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
                timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_feed(data, start_date, end_date)

        except aiohttp.ClientError as e:
            logger.error(f"NEO Feed API error: {e}")
            return NEOSummary(
                start_date=start_date,
                end_date=end_date,
                total_count=0,
                hazardous_count=0,
                closest_approach=None,
                largest_object=None,
                objects=[]
            )

    def _parse_feed(self, data: dict, start_date: date, end_date: date) -> NEOSummary:
        """Parse NEO Feed API response."""
        objects = []
        near_earth_objects = data.get('near_earth_objects', {})

        for date_str, day_objects in near_earth_objects.items():
            for obj in day_objects:
                try:
                    neo = self._parse_neo(obj)
                    if neo:
                        objects.append(neo)
                except (KeyError, ValueError, TypeError) as e:
                    logger.debug(f"Parse error for NEO: {e}")
                    continue

        # Sort by miss distance (closest first)
        objects.sort(key=lambda x: x.miss_distance_km)

        hazardous = [o for o in objects if o.is_potentially_hazardous]

        closest = objects[0] if objects else None
        largest = max(
            objects,
            key=lambda x: x.estimated_diameter_max_m,
            default=None
        )

        return NEOSummary(
            start_date=start_date,
            end_date=end_date,
            total_count=len(objects),
            hazardous_count=len(hazardous),
            closest_approach=closest,
            largest_object=largest,
            objects=objects
        )

    def _parse_neo(self, obj: dict) -> Optional[NearEarthObject]:
        """Parse a single NEO object from the API response."""
        close_approaches = obj.get('close_approach_data', [])
        if not close_approaches:
            return None

        # Use first (most relevant) close approach
        ca = close_approaches[0]

        diameter = obj.get('estimated_diameter', {}).get('meters', {})

        return NearEarthObject(
            neo_id=str(obj.get('neo_reference_id', obj.get('id', 'unknown'))),
            name=obj.get('name', 'Unknown'),
            absolute_magnitude_h=float(obj.get('absolute_magnitude_h', 99)),
            estimated_diameter_min_m=float(diameter.get('estimated_diameter_min', 0)),
            estimated_diameter_max_m=float(diameter.get('estimated_diameter_max', 0)),
            is_potentially_hazardous=bool(obj.get('is_potentially_hazardous_asteroid', False)),
            close_approach_date=self._parse_approach_date(
                ca.get('close_approach_date_full', ca.get('close_approach_date', ''))
            ),
            relative_velocity_km_s=float(
                ca.get('relative_velocity', {}).get('kilometers_per_second', 0)
            ),
            miss_distance_km=float(
                ca.get('miss_distance', {}).get('kilometers', 0)
            ),
            miss_distance_lunar=float(
                ca.get('miss_distance', {}).get('lunar', 0)
            ),
            orbiting_body=ca.get('orbiting_body', 'Earth')
        )

    def _parse_approach_date(self, date_str: str) -> datetime:
        """Parse close approach date from API."""
        formats = [
            '%Y-%b-%d %H:%M',  # "2026-Mar-23 14:30"
            '%Y-%m-%d %H:%M',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        return datetime.utcnow()


async def fetch_todays_neos(api_key: str = DEFAULT_API_KEY) -> NEOSummary:
    """Convenience function to fetch today's NEO approaches."""
    client = NEOClient(api_key=api_key)
    try:
        today = date.today()
        return await client.fetch_feed(
            start_date=today,
            end_date=today + timedelta(days=1)
        )
    finally:
        await client.close()
