"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data (CAD) API

Tracks asteroids and comets making close approaches to Earth.
Complements fireball_client.py with pre-entry tracking.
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
    close_approach_date: datetime
    miss_distance_au: float
    miss_distance_km: float
    relative_velocity_km_s: float
    estimated_diameter_min_m: Optional[float]
    estimated_diameter_max_m: Optional[float]
    absolute_magnitude_h: Optional[float]
    orbit_id: Optional[str] = None

    @property
    def miss_distance_lunar(self) -> float:
        """Miss distance in lunar distances (1 LD ≈ 384,400 km)."""
        return self.miss_distance_km / 384400.0

    @property
    def estimated_diameter_m(self) -> Optional[float]:
        """Best estimate of diameter (geometric mean of min/max)."""
        if self.estimated_diameter_min_m and self.estimated_diameter_max_m:
            return math.sqrt(
                self.estimated_diameter_min_m * self.estimated_diameter_max_m
            )
        return self.estimated_diameter_min_m or self.estimated_diameter_max_m

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        d = self.estimated_diameter_m
        if d is None:
            return "unknown-size"
        if d < 5:
            return "car-sized"
        elif d < 15:
            return "bus-sized"
        elif d < 50:
            return "house-sized"
        elif d < 150:
            return "building-sized"
        elif d < 500:
            return "stadium-sized"
        elif d < 1000:
            return "mountain-sized"
        else:
            return "city-killer"

    @property
    def is_closer_than_moon(self) -> bool:
        """Check if approach is closer than the Moon."""
        return self.miss_distance_lunar < 1.0

    @property
    def threat_score(self) -> float:
        """
        Simple threat assessment score (0-10).
        Based on proximity and size. NOT a scientific hazard rating.
        """
        # Proximity factor (closer = higher, max at 0.001 AU)
        proximity = max(0, 5 - math.log10(max(self.miss_distance_au, 1e-6)) - 1)

        # Size factor (larger = higher)
        size_factor = 0
        d = self.estimated_diameter_m
        if d:
            size_factor = min(5, math.log10(max(d, 1)) * 1.5)

        return min(10, proximity + size_factor)

    @property
    def approach_summary(self) -> str:
        """One-line summary of approach."""
        d = self.estimated_diameter_m
        size = f"~{d:.0f}m" if d else "unknown-size"
        dist = f"{self.miss_distance_lunar:.2f} LD"
        date_str = self.close_approach_date.strftime("%Y-%m-%d")
        return f"{self.designation} ({size}, {self.size_category}) at {dist} on {date_str}"


class CADClient:
    """
    Async client for NASA CNEOS Close Approach Data (CAD) API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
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
        sort: str = "dist",
        limit: int = 50,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            date_min: Start of date range (default: today)
            date_max: End of date range (default: 7 days from now)
            dist_max_au: Maximum distance in AU (default: 0.05 AU ≈ 7.5M km)
            sort: Sort field (dist, date, -dist, -date)
            limit: Maximum results

        Returns:
            List of CloseApproach objects
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = datetime.utcnow() + timedelta(days=7)

        params = {
            "date-min": date_min.strftime("%Y-%m-%d"),
            "date-max": date_max.strftime("%Y-%m-%d"),
            "dist-max": str(dist_max_au),
            "sort": sort,
            "limit": limit,
        }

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

    async def fetch_recent_approaches(
        self, days_back: int = 7, days_forward: int = 7
    ) -> List[CloseApproach]:
        """Fetch close approaches around the current date."""
        date_min = datetime.utcnow() - timedelta(days=days_back)
        date_max = datetime.utcnow() + timedelta(days=days_forward)
        return await self.fetch_close_approaches(
            date_min=date_min, date_max=date_max
        )

    async def fetch_closest_today(self) -> List[CloseApproach]:
        """Fetch today's closest approaches."""
        today = datetime.utcnow()
        tomorrow = today + timedelta(days=1)
        return await self.fetch_close_approaches(
            date_min=today, date_max=tomorrow, dist_max_au=0.1
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if "data" not in data or "fields" not in data:
            return approaches

        fields = data["fields"]
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data["data"]:
            try:
                approach = CloseApproach(
                    designation=self._get_field(row, field_map, "des", "unknown"),
                    close_approach_date=self._parse_datetime(
                        self._get_field(row, field_map, "cd", "")
                    ),
                    miss_distance_au=float(
                        self._get_field(row, field_map, "dist", "1.0")
                    ),
                    miss_distance_km=float(
                        self._get_field(row, field_map, "dist", "1.0")
                    )
                    * 149597870.7,  # AU to km
                    relative_velocity_km_s=float(
                        self._get_field(row, field_map, "v_rel", "0")
                    ),
                    estimated_diameter_min_m=self._parse_diameter(
                        self._get_field(row, field_map, "diameter", None),
                        self._get_field(row, field_map, "h", None),
                        is_min=True,
                    ),
                    estimated_diameter_max_m=self._parse_diameter(
                        self._get_field(row, field_map, "diameter", None),
                        self._get_field(row, field_map, "h", None),
                        is_min=False,
                    ),
                    absolute_magnitude_h=self._parse_float(
                        self._get_field(row, field_map, "h", None)
                    ),
                    orbit_id=self._get_field(row, field_map, "orbit_id", None),
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _get_field(self, row: list, field_map: dict, field_name: str, default):
        """Safely get a field from a row."""
        idx = field_map.get(field_name)
        if idx is not None and idx < len(row):
            val = row[idx]
            return val if val is not None else default
        return default

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API datetime format."""
        formats = [
            "%Y-%b-%d %H:%M",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d",
            "%Y-%b-%d",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _parse_diameter(
        self, diameter_str, h_mag_str, is_min: bool = True
    ) -> Optional[float]:
        """
        Parse or estimate diameter from API data.

        If diameter is directly available, use it.
        Otherwise estimate from absolute magnitude H using:
            D = 1329 * 10^(-H/5) / sqrt(albedo)
        """
        if diameter_str is not None and diameter_str != "":
            try:
                d = float(diameter_str)
                # Apply ±30% uncertainty
                return d * 0.7 if is_min else d * 1.3
            except (ValueError, TypeError):
                pass

        if h_mag_str is not None and h_mag_str != "":
            try:
                h = float(h_mag_str)
                # Assume albedo range: 0.05 (dark) to 0.25 (bright)
                albedo = 0.25 if is_min else 0.05
                diameter_km = 1.329 * (10 ** (-h / 5)) / math.sqrt(albedo)
                return diameter_km * 1000  # km to meters
            except (ValueError, TypeError):
                pass

        return None


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = CADClient()
    try:
        return await client.fetch_close_approaches(
            date_min=datetime.utcnow(),
            date_max=datetime.utcnow() + timedelta(days=days),
        )
    finally:
        await client.close()
