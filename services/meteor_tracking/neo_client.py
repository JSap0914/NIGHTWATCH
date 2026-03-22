"""
NIGHTWATCH Near-Earth Object API Client
NASA NeoWs (Near Earth Object Web Service) integration.

Tracks asteroids and comets making close approaches to Earth.
Complements the CNEOS fireball data with orbital approach data.
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, date
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class NearEarthObject:
    """A near-earth object from NASA NeoWs API."""
    neo_id: str
    name: str
    estimated_diameter_min_m: float
    estimated_diameter_max_m: float
    is_potentially_hazardous: bool
    close_approach_date: date
    close_approach_datetime: Optional[datetime]
    miss_distance_km: float
    miss_distance_lunar: float
    relative_velocity_km_s: float
    orbiting_body: str

    @property
    def size_category(self) -> str:
        """Categorize by estimated size."""
        avg = (self.estimated_diameter_min_m + self.estimated_diameter_max_m) / 2
        if avg < 10:
            return "small (< 10m)"
        elif avg < 50:
            return "bus-sized (10-50m)"
        elif avg < 150:
            return "airplane-sized (50-150m)"
        elif avg < 500:
            return "building-sized (150-500m)"
        elif avg < 1000:
            return "stadium-sized (500m-1km)"
        else:
            return "large (> 1km)"

    @property
    def avg_diameter_m(self) -> float:
        return (self.estimated_diameter_min_m + self.estimated_diameter_max_m) / 2

    @property
    def miss_distance_earth_radii(self) -> float:
        """Distance in Earth radii (useful for perspective)."""
        return self.miss_distance_km / 6371.0

    @property
    def threat_score(self) -> float:
        """
        Simple threat assessment score (0-1).
        Higher = closer + bigger + faster.
        Not a real risk assessment - just for prioritizing display.
        """
        # Distance factor: closer = higher score (1 LD = 1.0, 10 LD = 0.1)
        dist_factor = min(1.0, 1.0 / max(self.miss_distance_lunar, 0.1))

        # Size factor: bigger = higher score
        size_factor = min(1.0, self.avg_diameter_m / 500.0)

        # Hazardous bonus
        hazard_bonus = 0.2 if self.is_potentially_hazardous else 0.0

        return min(1.0, (dist_factor * 0.5 + size_factor * 0.3 + hazard_bonus))

    def to_log_entry(self) -> str:
        """Format for event log."""
        hazard = " [PHA]" if self.is_potentially_hazardous else ""
        return (
            f"NEO {self.name}{hazard}: {self.size_category}, "
            f"{self.miss_distance_lunar:.1f} LD, "
            f"{self.relative_velocity_km_s:.1f} km/s"
        )


class NeoWsClient:
    """
    Async client for NASA NeoWs (Near Earth Object Web Service).

    API Documentation: https://api.nasa.gov/
    Rate limit: 30 req/hour with DEMO_KEY, 1000/hour with registered key.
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
    ) -> List[NearEarthObject]:
        """
        Fetch NEO close approach data for a date range.

        Args:
            start_date: Start date (default: today)
            end_date: End date (default: start_date + 7 days, max 7 day span)

        Returns:
            List of NearEarthObject sorted by miss distance
        """
        if start_date is None:
            start_date = date.today()
        if end_date is None:
            end_date = start_date + timedelta(days=7)

        # API limit: 7 day span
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
                return self._parse_feed(data)

        except aiohttp.ClientError as e:
            logger.error(f"NeoWs API error: {e}")
            return []

    async def fetch_object(self, neo_id: str) -> Optional[NearEarthObject]:
        """
        Fetch detailed data for a specific NEO by ID.

        Args:
            neo_id: NASA SPK-ID for the object

        Returns:
            NearEarthObject or None
        """
        params = {'api_key': self.api_key}

        try:
            session = await self._get_session()
            async with session.get(
                f"{self.BASE_URL}/neo/{neo_id}",
                params=params,
                timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_single_neo(data)

        except aiohttp.ClientError as e:
            logger.error(f"NeoWs lookup error for {neo_id}: {e}")
            return None

    def _parse_feed(self, data: dict) -> List[NearEarthObject]:
        """Parse feed response into NearEarthObject list."""
        neos = []

        near_earth_objects = data.get('near_earth_objects', {})
        for date_str, objects in near_earth_objects.items():
            for obj in objects:
                neo = self._parse_neo_from_feed(obj, date_str)
                if neo:
                    neos.append(neo)

        # Sort by miss distance (closest first)
        neos.sort(key=lambda n: n.miss_distance_km)
        return neos

    def _parse_neo_from_feed(self, obj: dict, date_str: str) -> Optional[NearEarthObject]:
        """Parse a single NEO from the feed endpoint."""
        try:
            diameter = obj.get('estimated_diameter', {}).get('meters', {})
            close_approach = obj.get('close_approach_data', [{}])[0]
            miss = close_approach.get('miss_distance', {})
            velocity = close_approach.get('relative_velocity', {})

            # Parse close approach datetime
            ca_datetime = None
            ca_full = close_approach.get('close_approach_date_full')
            if ca_full:
                try:
                    ca_datetime = datetime.strptime(ca_full, '%Y-%b-%d %H:%M')
                except ValueError:
                    pass

            return NearEarthObject(
                neo_id=str(obj.get('id', obj.get('neo_reference_id', 'unknown'))),
                name=obj.get('name', 'Unknown'),
                estimated_diameter_min_m=float(diameter.get('estimated_diameter_min', 0)),
                estimated_diameter_max_m=float(diameter.get('estimated_diameter_max', 0)),
                is_potentially_hazardous=bool(obj.get('is_potentially_hazardous_asteroid', False)),
                close_approach_date=date.fromisoformat(date_str),
                close_approach_datetime=ca_datetime,
                miss_distance_km=float(miss.get('kilometers', 0)),
                miss_distance_lunar=float(miss.get('lunar', 0)),
                relative_velocity_km_s=float(velocity.get('kilometers_per_second', 0)),
                orbiting_body=close_approach.get('orbiting_body', 'Earth'),
            )
        except (IndexError, KeyError, ValueError, TypeError) as e:
            logger.debug(f"Parse error for NEO object: {e}")
            return None

    def _parse_single_neo(self, data: dict) -> Optional[NearEarthObject]:
        """Parse a single NEO from the lookup endpoint."""
        try:
            diameter = data.get('estimated_diameter', {}).get('meters', {})
            close_approaches = data.get('close_approach_data', [])

            # Get the most recent/next close approach
            if not close_approaches:
                return None

            # Find closest future approach
            now = datetime.utcnow()
            best = None
            for ca in close_approaches:
                ca_date_str = ca.get('close_approach_date', '')
                try:
                    ca_date = date.fromisoformat(ca_date_str)
                    if best is None or abs((ca_date - now.date()).days) < abs((best[0] - now.date()).days):
                        best = (ca_date, ca)
                except ValueError:
                    continue

            if best is None:
                return None

            ca_date, ca = best
            miss = ca.get('miss_distance', {})
            velocity = ca.get('relative_velocity', {})

            return NearEarthObject(
                neo_id=str(data.get('id', 'unknown')),
                name=data.get('name', 'Unknown'),
                estimated_diameter_min_m=float(diameter.get('estimated_diameter_min', 0)),
                estimated_diameter_max_m=float(diameter.get('estimated_diameter_max', 0)),
                is_potentially_hazardous=bool(data.get('is_potentially_hazardous_asteroid', False)),
                close_approach_date=ca_date,
                close_approach_datetime=None,
                miss_distance_km=float(miss.get('kilometers', 0)),
                miss_distance_lunar=float(miss.get('lunar', 0)),
                relative_velocity_km_s=float(velocity.get('kilometers_per_second', 0)),
                orbiting_body=ca.get('orbiting_body', 'Earth'),
            )
        except (KeyError, ValueError, TypeError) as e:
            logger.debug(f"Parse error for single NEO: {e}")
            return None


async def fetch_todays_neos(api_key: str = "DEMO_KEY") -> List[NearEarthObject]:
    """Convenience function to fetch today's close approaches."""
    client = NeoWsClient(api_key=api_key)
    try:
        today = date.today()
        return await client.fetch_feed(start_date=today, end_date=today)
    finally:
        await client.close()


async def fetch_weeks_neos(api_key: str = "DEMO_KEY") -> List[NearEarthObject]:
    """Convenience function to fetch this week's close approaches."""
    client = NeoWsClient(api_key=api_key)
    try:
        return await client.fetch_feed()
    finally:
        await client.close()
