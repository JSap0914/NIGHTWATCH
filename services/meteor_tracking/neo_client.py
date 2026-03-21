"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA NEO API for asteroid and comet close-approach data.

API Documentation: https://api.nasa.gov/neo/
Provides daily/hourly updates on objects passing near Earth.

presa-nightwatch. velmu-sky. do-good-us.
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, date, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.NEOClient")


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    neo_id: str
    name: str
    close_approach_datetime: datetime
    relative_velocity_km_s: float
    miss_distance_km: float
    miss_distance_lunar: float
    miss_distance_au: float
    orbiting_body: str
    is_potentially_hazardous: bool
    absolute_magnitude_h: Optional[float]
    estimated_diameter_min_m: Optional[float]
    estimated_diameter_max_m: Optional[float]
    is_sentry_object: bool

    @property
    def size_category(self) -> str:
        """Categorize NEO by estimated size."""
        if self.estimated_diameter_max_m is None:
            return "unknown"
        d = self.estimated_diameter_max_m
        if d < 1:
            return "tiny (<1m)"
        elif d < 10:
            return "small (1-10m)"
        elif d < 50:
            return "medium (10-50m)"
        elif d < 140:
            return "significant (50-140m)"
        elif d < 1000:
            return "large (140m-1km)"
        else:
            return "very large (>1km)"

    @property
    def threat_level(self) -> str:
        """Simple threat assessment."""
        if not self.is_potentially_hazardous:
            return "none"
        if self.miss_distance_lunar < 1:
            return "close-watch"
        elif self.miss_distance_lunar < 5:
            return "monitor"
        return "tracked"

    @property
    def approach_summary(self) -> str:
        """One-line summary of approach."""
        hazard = " [PHA]" if self.is_potentially_hazardous else ""
        size = f" ~{self.estimated_diameter_max_m:.0f}m" if self.estimated_diameter_max_m else ""
        return (
            f"{self.name}{hazard}{size} - "
            f"{self.miss_distance_lunar:.2f} LD at "
            f"{self.relative_velocity_km_s:.1f} km/s on "
            f"{self.close_approach_datetime.strftime('%Y-%m-%d %H:%M')}"
        )


class NEOClient:
    """
    Async client for NASA Near-Earth Object API.

    Uses the NeoWs (Near Earth Object Web Service) API.
    Free API key: DEMO_KEY (rate limited) or register at https://api.nasa.gov/

    Endpoints used:
    - /neo/rest/v1/feed: Browse NEO close approaches by date
    - /neo/rest/v1/neo/{id}: Lookup specific NEO
    """

    BASE_URL = "https://api.nasa.gov/neo/rest/v1"

    def __init__(
        self,
        api_key: str = "DEMO_KEY",
        session: Optional[aiohttp.ClientSession] = None,
    ):
        self.api_key = api_key
        self._session = session
        self._owns_session = session is None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = aiohttp.ClientSession(
                headers={"User-Agent": "NIGHTWATCH/1.0 (observatory-neo-tracking)"}
            )
        return self._session

    async def close(self):
        if self._owns_session and self._session:
            await self._session.close()
            self._session = None

    async def fetch_close_approaches(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[CloseApproach]:
        """
        Fetch NEO close approaches for a date range.

        The NASA API limits to 7-day windows per request.

        Args:
            start_date: Start date (default: today)
            end_date: End date (default: start_date + 7 days)

        Returns:
            List of CloseApproach objects sorted by approach time
        """
        if start_date is None:
            start_date = date.today()
        if end_date is None:
            end_date = start_date + timedelta(days=7)

        # API limits to 7-day windows
        if (end_date - start_date).days > 7:
            end_date = start_date + timedelta(days=7)

        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "api_key": self.api_key,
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
                return self._parse_feed(data)

        except aiohttp.ClientError as e:
            logger.error(f"NASA NEO API error: {e}")
            return []

    async def fetch_neo_by_id(self, neo_id: str) -> Optional[CloseApproach]:
        """Fetch details for a specific NEO by its ID."""
        params = {"api_key": self.api_key}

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

    def _parse_feed(self, data: dict) -> List[CloseApproach]:
        """Parse the /feed endpoint response."""
        approaches = []

        near_earth_objects = data.get("near_earth_objects", {})

        for date_str, neos in near_earth_objects.items():
            for neo_data in neos:
                parsed = self._parse_neo_object(neo_data)
                approaches.extend(parsed)

        # Sort by approach time
        approaches.sort(key=lambda a: a.close_approach_datetime)
        return approaches

    def _parse_neo_object(self, neo_data: dict) -> List[CloseApproach]:
        """Parse a single NEO object into CloseApproach(es)."""
        approaches = []

        neo_id = str(neo_data.get("id", neo_data.get("neo_reference_id", "unknown")))
        name = neo_data.get("name", "Unknown NEO")
        is_hazardous = bool(neo_data.get("is_potentially_hazardous_asteroid", False))
        is_sentry = bool(neo_data.get("is_sentry_object", False))

        abs_mag = self._parse_float(neo_data.get("absolute_magnitude_h"))

        # Estimated diameter
        diameter_data = neo_data.get("estimated_diameter", {})
        meters = diameter_data.get("meters", {})
        diameter_min = self._parse_float(meters.get("estimated_diameter_min"))
        diameter_max = self._parse_float(meters.get("estimated_diameter_max"))

        # Close approach data
        close_approach_list = neo_data.get("close_approach_data", [])
        for ca in close_approach_list:
            try:
                # Parse approach datetime
                epoch_ms = ca.get("epoch_date_close_approach")
                if epoch_ms:
                    approach_dt = datetime.utcfromtimestamp(epoch_ms / 1000)
                else:
                    date_str = ca.get("close_approach_date_full", ca.get("close_approach_date", ""))
                    approach_dt = self._parse_datetime(date_str)

                # Parse velocity
                velocity_data = ca.get("relative_velocity", {})
                velocity_km_s = self._parse_float(velocity_data.get("kilometers_per_second"))
                if velocity_km_s is None:
                    velocity_km_h = self._parse_float(velocity_data.get("kilometers_per_hour"))
                    velocity_km_s = velocity_km_h / 3600 if velocity_km_h else 0.0

                # Parse miss distance
                miss_data = ca.get("miss_distance", {})
                miss_km = self._parse_float(miss_data.get("kilometers")) or 0.0
                miss_lunar = self._parse_float(miss_data.get("lunar")) or 0.0
                miss_au = self._parse_float(miss_data.get("astronomical")) or 0.0

                orbiting_body = ca.get("orbiting_body", "Earth")

                approaches.append(CloseApproach(
                    neo_id=neo_id,
                    name=name,
                    close_approach_datetime=approach_dt,
                    relative_velocity_km_s=velocity_km_s or 0.0,
                    miss_distance_km=miss_km,
                    miss_distance_lunar=miss_lunar,
                    miss_distance_au=miss_au,
                    orbiting_body=orbiting_body,
                    is_potentially_hazardous=is_hazardous,
                    absolute_magnitude_h=abs_mag,
                    estimated_diameter_min_m=diameter_min,
                    estimated_diameter_max_m=diameter_max,
                    is_sentry_object=is_sentry,
                ))

            except (KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for NEO approach: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse various date formats from NASA API."""
        formats = [
            "%Y-%b-%d %H:%M",      # 2026-Mar-21 09:30
            "%Y-%m-%d %H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        logger.warning(f"Could not parse NEO date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


# ============================================================================
# Convenience functions
# ============================================================================

async def fetch_todays_approaches(api_key: str = "DEMO_KEY") -> List[CloseApproach]:
    """Fetch today's close approaches."""
    client = NEOClient(api_key=api_key)
    try:
        return await client.fetch_close_approaches(
            start_date=date.today(),
            end_date=date.today() + timedelta(days=1),
        )
    finally:
        await client.close()


async def fetch_weeks_approaches(api_key: str = "DEMO_KEY") -> List[CloseApproach]:
    """Fetch this week's close approaches."""
    client = NEOClient(api_key=api_key)
    try:
        return await client.fetch_close_approaches()
    finally:
        await client.close()


async def get_hazardous_approaches(
    days: int = 7, api_key: str = "DEMO_KEY"
) -> List[CloseApproach]:
    """Fetch only potentially hazardous asteroid approaches."""
    client = NEOClient(api_key=api_key)
    try:
        all_approaches = await client.fetch_close_approaches(
            start_date=date.today(),
            end_date=date.today() + timedelta(days=min(days, 7)),
        )
        return [a for a in all_approaches if a.is_potentially_hazardous]
    finally:
        await client.close()
