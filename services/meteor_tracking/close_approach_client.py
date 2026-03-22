"""
NIGHTWATCH Close Approach Data Client
NASA CNEOS Close Approach API (CAD) for near-Earth object tracking.

Fetches upcoming and recent close approaches of asteroids and comets
to Earth, complementing the fireball client with predictive awareness.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# Earth-Moon distance in AU (average)
LUNAR_DISTANCE_AU = 0.00257


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str
    orbit_id: Optional[str]
    close_approach_date: datetime
    distance_au: float
    distance_km: float
    velocity_km_s: float
    velocity_km_h: float
    estimated_diameter_min_m: Optional[float]
    estimated_diameter_max_m: Optional[float]
    absolute_magnitude_h: Optional[float]
    body: str  # Which body the object approaches (default "Earth")

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (LD)."""
        return self.distance_au / LUNAR_DISTANCE_AU

    @property
    def distance_miles(self) -> float:
        """Distance in miles."""
        return self.distance_km * 0.621371

    @property
    def size_category(self) -> str:
        """Human-readable size category based on estimated diameter."""
        if self.estimated_diameter_max_m is None:
            return "unknown-size"
        d = self.estimated_diameter_max_m
        if d < 5:
            return "car-sized"
        elif d < 15:
            return "bus-sized"
        elif d < 30:
            return "house-sized"
        elif d < 100:
            return "airplane-sized"
        elif d < 500:
            return "stadium-sized"
        elif d < 1000:
            return "skyscraper-sized"
        else:
            return "mountain-sized"

    @property
    def threat_level(self) -> str:
        """Simple threat assessment based on size and distance."""
        if self.distance_au > 0.05:
            return "none"
        if self.estimated_diameter_max_m is None:
            return "unknown"
        if self.estimated_diameter_max_m < 10 and self.distance_au > 0.001:
            return "none"
        if self.distance_au < 0.001:  # Within ~150,000 km
            return "monitor"
        return "none"

    @property
    def coordinates_str(self) -> str:
        """Format approach info as string."""
        return (
            f"{self.designation}: {self.distance_lunar:.2f} LD "
            f"({self.size_category}) on {self.close_approach_date.strftime('%Y-%m-%d')}"
        )

    @property
    def approach_id(self) -> str:
        """Generate unique ID for this approach."""
        date_str = self.close_approach_date.strftime("%Y%m%d")
        return f"cad_{self.designation}_{date_str}"

    def is_closer_than_moon(self) -> bool:
        """Check if approach is closer than the Moon's average distance."""
        return self.distance_lunar < 1.0


@dataclass
class CloseApproachSummary:
    """Summary of close approaches for a time period."""
    start_date: datetime
    end_date: datetime
    total_approaches: int
    closest_approach: Optional[CloseApproach]
    sub_lunar_approaches: List[CloseApproach]
    largest_object: Optional[CloseApproach]

    def to_prayer_string(self) -> str:
        """Format for Lexicon prayer output."""
        lines = [f"neo-watch: {self.total_approaches} approaches"]
        if self.closest_approach:
            lines.append(
                f"closest: {self.closest_approach.designation} at "
                f"{self.closest_approach.distance_lunar:.2f} LD"
            )
        if self.sub_lunar_approaches:
            lines.append(
                f"sub-lunar: {len(self.sub_lunar_approaches)} objects closer than Moon"
            )
        return "\n".join(lines)


class CloseApproachClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    Provides near-Earth object close approach data for monitoring
    asteroids and comets passing near Earth.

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
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        dist_max_au: float = 0.05,
        sort: str = "dist",
        limit: int = 100,
        diameter: bool = True,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            start_date: Start of date range (default: today)
            end_date: End of date range (default: 7 days from now)
            dist_max_au: Maximum distance in AU (default: 0.05 AU ~7.5M km)
            sort: Sort field ('dist', 'date', '-date', 'dist-min')
            limit: Maximum number of results
            diameter: Include diameter estimates

        Returns:
            List of CloseApproach objects
        """
        if start_date is None:
            start_date = datetime.utcnow()
        if end_date is None:
            end_date = datetime.utcnow() + timedelta(days=7)

        params = {
            "date-min": start_date.strftime("%Y-%m-%d"),
            "date-max": end_date.strftime("%Y-%m-%d"),
            "dist-max": str(dist_max_au),
            "sort": sort,
            "limit": limit,
        }

        if diameter:
            params["diameter"] = "true"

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
        """Convenience: fetch today's close approaches."""
        today = datetime.utcnow()
        tomorrow = today + timedelta(days=1)
        return await self.fetch_close_approaches(
            start_date=today, end_date=tomorrow
        )

    async def fetch_this_week(self) -> List[CloseApproach]:
        """Convenience: fetch this week's close approaches."""
        today = datetime.utcnow()
        week_end = today + timedelta(days=7)
        return await self.fetch_close_approaches(
            start_date=today, end_date=week_end
        )

    async def fetch_sub_lunar(
        self,
        days: int = 30,
    ) -> List[CloseApproach]:
        """Fetch approaches closer than the Moon within N days."""
        today = datetime.utcnow()
        end = today + timedelta(days=days)
        approaches = await self.fetch_close_approaches(
            start_date=today,
            end_date=end,
            dist_max_au=LUNAR_DISTANCE_AU,
            sort="dist",
        )
        return approaches

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if "data" not in data or "fields" not in data:
            return approaches

        fields = data["fields"]
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data["data"]:
            try:
                approach = CloseApproach(
                    designation=self._get_field(row, field_map, "des", "unknown"),
                    orbit_id=self._get_field(row, field_map, "orbit_id"),
                    close_approach_date=self._parse_datetime(
                        self._get_field(row, field_map, "cd", "")
                    ),
                    distance_au=self._parse_float(
                        self._get_field(row, field_map, "dist")
                    ) or 0.0,
                    distance_km=self._au_to_km(
                        self._parse_float(
                            self._get_field(row, field_map, "dist")
                        ) or 0.0
                    ),
                    velocity_km_s=self._parse_float(
                        self._get_field(row, field_map, "v_rel")
                    ) or 0.0,
                    velocity_km_h=(
                        self._parse_float(
                            self._get_field(row, field_map, "v_rel")
                        ) or 0.0
                    ) * 3600,
                    estimated_diameter_min_m=self._km_to_m(
                        self._parse_float(
                            self._get_field(row, field_map, "diameter")
                        )
                    ),
                    estimated_diameter_max_m=self._km_to_m(
                        self._parse_float(
                            self._get_field(row, field_map, "diameter")
                        )
                    ),
                    absolute_magnitude_h=self._parse_float(
                        self._get_field(row, field_map, "h")
                    ),
                    body=self._get_field(row, field_map, "body", "Earth"),
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _get_field(
        self, row: list, field_map: dict, field_name: str, default=None
    ):
        """Safely get a field value from a row."""
        idx = field_map.get(field_name)
        if idx is None or idx >= len(row):
            return default
        return row[idx] if row[idx] is not None else default

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CNEOS date string."""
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
        logger.debug(f"Could not parse date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _au_to_km(au: float) -> float:
        """Convert AU to kilometers."""
        return au * 149597870.7

    @staticmethod
    def _km_to_m(km: Optional[float]) -> Optional[float]:
        """Convert km to meters."""
        if km is None:
            return None
        return km * 1000


def summarize_approaches(approaches: List[CloseApproach]) -> CloseApproachSummary:
    """Create a summary from a list of close approaches."""
    if not approaches:
        return CloseApproachSummary(
            start_date=datetime.utcnow(),
            end_date=datetime.utcnow(),
            total_approaches=0,
            closest_approach=None,
            sub_lunar_approaches=[],
            largest_object=None,
        )

    sorted_by_dist = sorted(approaches, key=lambda a: a.distance_au)
    sub_lunar = [a for a in approaches if a.is_closer_than_moon()]

    largest = None
    if any(a.estimated_diameter_max_m is not None for a in approaches):
        with_size = [a for a in approaches if a.estimated_diameter_max_m is not None]
        if with_size:
            largest = max(with_size, key=lambda a: a.estimated_diameter_max_m)

    dates = [a.close_approach_date for a in approaches]

    return CloseApproachSummary(
        start_date=min(dates),
        end_date=max(dates),
        total_approaches=len(approaches),
        closest_approach=sorted_by_dist[0],
        sub_lunar_approaches=sub_lunar,
        largest_object=largest,
    )


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = CloseApproachClient()
    try:
        return await client.fetch_this_week() if days <= 7 else (
            await client.fetch_close_approaches(
                end_date=datetime.utcnow() + timedelta(days=days)
            )
        )
    finally:
        await client.close()
