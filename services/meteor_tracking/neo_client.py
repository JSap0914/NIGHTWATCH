"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data (CAD) API

Tracks asteroids and comets making close approaches to Earth.
Complements fireball monitoring with predictive tracking.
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
    designation: str
    orbit_id: Optional[str]
    close_approach_date: datetime
    distance_au: float
    distance_km: float
    relative_velocity_km_s: float
    absolute_magnitude_h: Optional[float]
    estimated_diameter_min_m: Optional[float]
    estimated_diameter_max_m: Optional[float]
    orbit_class: Optional[str]

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (1 LD = 384,400 km)."""
        return self.distance_km / 384400.0

    @property
    def is_potentially_hazardous(self) -> bool:
        """Check if object meets PHA criteria (>140m, <0.05 AU)."""
        large_enough = (
            self.estimated_diameter_min_m is not None
            and self.estimated_diameter_min_m >= 140
        )
        close_enough = self.distance_au < 0.05
        return large_enough and close_enough

    @property
    def size_category(self) -> str:
        """Categorize object by estimated size."""
        if self.estimated_diameter_max_m is None:
            return "unknown-size"
        d = self.estimated_diameter_max_m
        if d < 1:
            return "pebble"
        elif d < 10:
            return "boulder"
        elif d < 50:
            return "house-sized"
        elif d < 140:
            return "building-sized"
        elif d < 500:
            return "stadium-sized"
        elif d < 1000:
            return "mountain-sized"
        else:
            return "extinction-class"

    @property
    def threat_level(self) -> str:
        """Simple threat assessment for alerting."""
        if self.is_potentially_hazardous:
            return "ELEVATED"
        if self.distance_lunar < 1.0:
            return "NOTABLE"  # Closer than the Moon
        if self.distance_lunar < 5.0:
            return "WATCH"
        return "ROUTINE"

    @property
    def summary_str(self) -> str:
        """One-line summary for reports."""
        return (
            f"{self.designation}: {self.distance_lunar:.1f} LD "
            f"({self.distance_km:.0f} km), "
            f"v={self.relative_velocity_km_s:.1f} km/s, "
            f"{self.size_category}"
        )


def h_magnitude_to_diameter(h_mag: float, albedo: float = 0.14) -> tuple:
    """
    Estimate asteroid diameter from absolute magnitude H.

    Uses the standard formula:
    D = 1329 / sqrt(albedo) * 10^(-H/5) km

    Args:
        h_mag: Absolute magnitude H
        albedo: Assumed geometric albedo (default 0.14 for S-type)

    Returns:
        (min_diameter_m, max_diameter_m) using albedo range 0.05-0.25
    """
    d_low_albedo = 1329000 / math.sqrt(0.05) * 10 ** (-h_mag / 5)  # meters
    d_high_albedo = 1329000 / math.sqrt(0.25) * 10 ** (-h_mag / 5)  # meters
    return d_high_albedo, d_low_albedo  # High albedo = smaller, low = larger


class NEOClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

    Fetches upcoming and recent close approaches of asteroids
    and comets to Earth within configurable distance thresholds.
    """

    BASE_URL = "https://ssd-api.jpl.nasa.gov/cad.api"

    def __init__(self, session: Optional[aiohttp.ClientSession] = None):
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
        date_min: Optional[datetime] = None,
        date_max: Optional[datetime] = None,
        dist_max_au: float = 0.05,
        min_h_mag: Optional[float] = None,
        limit: int = 50,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            date_min: Start of date range (default: today)
            date_max: End of date range (default: 7 days from now)
            dist_max_au: Maximum distance in AU (default: 0.05 = ~7.5M km)
            min_h_mag: Minimum absolute magnitude (brighter = larger object)
            limit: Maximum number of results

        Returns:
            List of CloseApproach objects sorted by date
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = datetime.utcnow() + timedelta(days=7)

        params = {
            "date-min": date_min.strftime("%Y-%m-%d"),
            "date-max": date_max.strftime("%Y-%m-%d"),
            "dist-max": str(dist_max_au),
            "sort": "date",
        }

        if min_h_mag is not None:
            params["h-max"] = str(min_h_mag)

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

    async def fetch_today(self) -> List[CloseApproach]:
        """Fetch close approaches for today only."""
        today = datetime.utcnow()
        tomorrow = today + timedelta(days=1)
        return await self.fetch_close_approaches(
            date_min=today, date_max=tomorrow, dist_max_au=0.1
        )

    async def fetch_week(self) -> List[CloseApproach]:
        """Fetch close approaches for the next 7 days."""
        return await self.fetch_close_approaches(dist_max_au=0.05)

    async def fetch_notable(
        self, days: int = 30, max_h_mag: float = 26.0
    ) -> List[CloseApproach]:
        """
        Fetch notable close approaches (larger objects, closer passes).

        Args:
            days: Number of days to look ahead
            max_h_mag: Maximum H magnitude (lower = larger/brighter)

        Returns:
            Notable CloseApproach objects
        """
        approaches = await self.fetch_close_approaches(
            date_max=datetime.utcnow() + timedelta(days=days),
            dist_max_au=0.05,
            min_h_mag=max_h_mag,
        )
        # Filter to notable ones
        return [a for a in approaches if a.threat_level != "ROUTINE"]

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if "data" not in data or "fields" not in data:
            logger.debug(f"CAD API returned {data.get('count', 0)} results")
            return approaches

        fields = data["fields"]
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data["data"]:
            try:
                h_mag = self._parse_float(
                    row[field_map["h"]] if "h" in field_map else None
                )

                # Estimate diameter from H magnitude
                diam_min, diam_max = None, None
                if h_mag is not None:
                    diam_min, diam_max = h_magnitude_to_diameter(h_mag)

                dist_au = float(row[field_map["dist"]])

                approach = CloseApproach(
                    designation=str(row[field_map["des"]]),
                    orbit_id=str(row[field_map["orbit_id"]])
                    if "orbit_id" in field_map
                    else None,
                    close_approach_date=self._parse_datetime(row[field_map["cd"]]),
                    distance_au=dist_au,
                    distance_km=dist_au * 149597870.7,  # AU to km
                    relative_velocity_km_s=float(row[field_map["v_rel"]]),
                    absolute_magnitude_h=h_mag,
                    estimated_diameter_min_m=diam_min,
                    estimated_diameter_max_m=diam_max,
                    orbit_class=str(row[field_map["orbit_class"]])
                    if "orbit_class" in field_map
                    else None,
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CNEOS date format."""
        formats = [
            "%Y-%b-%d %H:%M",
            "%Y-%m-%d %H:%M",
            "%Y-%b-%d",
            "%Y-%m-%d",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.warning(f"Could not parse date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_todays_approaches() -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()
