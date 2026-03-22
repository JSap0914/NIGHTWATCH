"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data (CAD) API integration.

Complements the fireball client: fireballs are objects that already entered,
NEOs are objects approaching that we want to watch for.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional, List, TYPE_CHECKING

if TYPE_CHECKING:
    import aiohttp

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# Earth-Moon distance in AU (average)
LUNAR_DISTANCE_AU = 0.00257


@dataclass
class CloseApproach:
    """A near-Earth object close approach event from NASA CAD API."""

    designation: str  # Object designation (e.g., "2026 EG1")
    orbit_id: Optional[str]  # JPL orbit solution ID
    fullname: Optional[str]  # Full object name
    approach_date: datetime  # Time of close approach (TDB)
    distance_au: float  # Nominal close-approach distance in AU
    distance_km: float  # Distance in kilometers
    velocity_km_s: float  # Velocity relative to Earth in km/s
    velocity_km_h: float  # Velocity in km/h for display
    h_mag: Optional[float]  # Absolute magnitude (H)
    diameter_min_m: Optional[float]  # Estimated minimum diameter in meters
    diameter_max_m: Optional[float]  # Estimated maximum diameter in meters

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (LD)."""
        return self.distance_au / LUNAR_DISTANCE_AU

    @property
    def distance_miles(self) -> float:
        """Distance in miles."""
        return self.distance_km * 0.621371

    @property
    def is_closer_than_moon(self) -> bool:
        """Check if approach is closer than the Moon."""
        return self.distance_lunar < 1.0

    @property
    def size_category(self) -> str:
        """Categorize the object by estimated size."""
        if self.diameter_max_m is None:
            return "unknown-size"
        avg = ((self.diameter_min_m or 0) + self.diameter_max_m) / 2
        if avg < 1:
            return "pebble"
        elif avg < 10:
            return "car-sized"
        elif avg < 25:
            return "bus-sized"
        elif avg < 100:
            return "building-sized"
        elif avg < 500:
            return "stadium-sized"
        elif avg < 1000:
            return "mountain-sized"
        else:
            return "extinction-class"

    @property
    def threat_level(self) -> str:
        """
        Simple threat assessment based on size and distance.

        Not a replacement for NASA's Sentry system — just for
        NIGHTWATCH alert prioritization.
        """
        if self.is_closer_than_moon and self.diameter_max_m and self.diameter_max_m > 100:
            return "HIGH"
        elif self.is_closer_than_moon:
            return "NOTABLE"
        elif self.distance_lunar < 5 and self.diameter_max_m and self.diameter_max_m > 50:
            return "WATCH"
        return "INFO"

    @property
    def approach_id(self) -> str:
        """Generate unique ID for this approach."""
        date_str = self.approach_date.strftime("%Y%m%d")
        return f"neo_{self.designation.replace(' ', '_')}_{date_str}"

    def to_prayer_string(self) -> str:
        """Format for Lexicon prayer output."""
        size = self.size_category
        dist = f"{self.distance_lunar:.2f}LD"
        return f"neo-approach: {self.designation} ({size}) at {dist}"


def estimate_diameter_from_h(h_mag: float) -> tuple[float, float]:
    """
    Estimate diameter range from absolute magnitude (H).

    Uses the standard albedo range assumption:
    - Low albedo (0.05): dark C-type asteroids → larger
    - High albedo (0.25): bright S-type asteroids → smaller

    Formula: D = 1329 / sqrt(albedo) * 10^(-H/5) km
    """
    if h_mag is None:
        return (0.0, 0.0)

    # D in km, convert to meters
    d_low_albedo = 1329.0 / math.sqrt(0.05) * 10 ** (-h_mag / 5) * 1000
    d_high_albedo = 1329.0 / math.sqrt(0.25) * 10 ** (-h_mag / 5) * 1000

    return (d_high_albedo, d_low_albedo)  # min, max (high albedo = smaller)


class CADClient:
    """
    Async client for NASA CNEOS Close Approach Data (CAD) API.

    Monitors near-Earth objects making close approaches to Earth.
    Complements the fireball client — fireballs have already entered,
    NEOs are still approaching.

    API: https://ssd-api.jpl.nasa.gov/cad.api
    """

    BASE_URL = "https://ssd-api.jpl.nasa.gov/cad.api"

    def __init__(self, session=None):
        self._session = session
        self._owns_session = session is None

    async def _get_session(self):
        import aiohttp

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
        limit: int = 50,
    ) -> List[CloseApproach]:
        """
        Fetch upcoming close approaches from CAD API.

        Args:
            start_date: Start of date range (default: today)
            end_date: End of date range (default: 30 days from now)
            dist_max_au: Maximum distance in AU (default: 0.05 AU ≈ 19.5 LD)
            sort: Sort field (dist, date, -dist, -date)
            limit: Maximum number of results

        Returns:
            List of CloseApproach objects sorted by specified field
        """
        now = datetime.now(timezone.utc)
        if start_date is None:
            start_date = now
        if end_date is None:
            end_date = now + timedelta(days=30)

        params = {
            "date-min": start_date.strftime("%Y-%m-%d"),
            "date-max": end_date.strftime("%Y-%m-%d"),
            "dist-max": f"{dist_max_au}",
            "sort": sort,
            "limit": limit,
            "body": "Earth",
        }

        try:
            import aiohttp

            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except Exception as e:
            logger.error(f"CAD API error: {e}")
            return []

    async def fetch_recent_approaches(
        self, days_back: int = 7, dist_max_au: float = 0.05
    ) -> List[CloseApproach]:
        """Fetch recent close approaches (looking backwards)."""
        now = datetime.now(timezone.utc)
        return await self.fetch_close_approaches(
            start_date=now - timedelta(days=days_back),
            end_date=now,
            dist_max_au=dist_max_au,
            sort="-date",
        )

    async def fetch_closest_today(self) -> List[CloseApproach]:
        """Fetch today's close approaches, sorted by distance."""
        now = datetime.now(timezone.utc)
        return await self.fetch_close_approaches(
            start_date=now,
            end_date=now + timedelta(days=1),
            dist_max_au=0.1,  # Wider net for single day
            sort="dist",
        )

    async def fetch_notable_approaches(
        self, days_ahead: int = 30
    ) -> List[CloseApproach]:
        """
        Fetch notable upcoming approaches (closer than 5 LD or large objects).

        Returns approaches sorted by distance, filtered to interesting ones.
        """
        approaches = await self.fetch_close_approaches(
            end_date=datetime.now(timezone.utc) + timedelta(days=days_ahead),
            dist_max_au=0.05,
            sort="dist",
            limit=100,
        )

        # Filter to notable ones
        notable = []
        for approach in approaches:
            if approach.is_closer_than_moon:
                notable.append(approach)
            elif approach.diameter_max_m and approach.diameter_max_m > 50:
                notable.append(approach)
            elif approach.distance_lunar < 5:
                notable.append(approach)

        return notable

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if "data" not in data or "fields" not in data:
            logger.debug(f"CAD API returned no data: {data.get('count', 0)} results")
            return approaches

        fields = data["fields"]
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data["data"]:
            try:
                approach = self._parse_single_approach(row, field_map)
                if approach:
                    approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_single_approach(
        self, row: list, field_map: dict
    ) -> Optional[CloseApproach]:
        """Parse a single row from the CAD API response."""
        designation = self._get_field(row, field_map, "des", "")
        if not designation:
            return None

        # Parse distance (AU)
        dist_au = self._parse_float(self._get_field(row, field_map, "dist"))
        if dist_au is None:
            return None

        # Parse velocity (km/s)
        v_rel = self._parse_float(self._get_field(row, field_map, "v_rel"))
        if v_rel is None:
            v_rel = 0.0

        # Parse absolute magnitude
        h_mag = self._parse_float(self._get_field(row, field_map, "h"))

        # Estimate diameter from H magnitude
        diameter_min, diameter_max = (None, None)
        if h_mag is not None:
            diameter_min, diameter_max = estimate_diameter_from_h(h_mag)

        # Parse approach date
        cd_str = self._get_field(row, field_map, "cd", "")
        approach_date = self._parse_cad_datetime(cd_str)

        return CloseApproach(
            designation=designation,
            orbit_id=self._get_field(row, field_map, "orbit_id"),
            fullname=self._get_field(row, field_map, "fullname"),
            approach_date=approach_date,
            distance_au=dist_au,
            distance_km=dist_au * 149597870.7,  # AU to km
            velocity_km_s=v_rel,
            velocity_km_h=v_rel * 3600,
            h_mag=h_mag,
            diameter_min_m=diameter_min,
            diameter_max_m=diameter_max,
        )

    def _get_field(
        self, row: list, field_map: dict, field_name: str, default=None
    ):
        """Safely get a field value from a row."""
        idx = field_map.get(field_name)
        if idx is not None and idx < len(row):
            return row[idx]
        return default

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _parse_cad_datetime(self, date_str: str) -> datetime:
        """
        Parse CAD API datetime format.

        CAD uses: "YYYY-Mon-DD HH:MM" (e.g., "2026-Mar-22 09:30")
        or sometimes: "YYYY-MM-DD HH:MM"
        """
        formats = [
            "%Y-%b-%d %H:%M",  # 2026-Mar-22 09:30
            "%Y-%m-%d %H:%M",  # 2026-03-22 09:30
            "%Y-%b-%d",  # 2026-Mar-22
            "%Y-%m-%d",  # 2026-03-22
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt).replace(
                    tzinfo=timezone.utc
                )
            except ValueError:
                continue
        logger.warning(f"Could not parse CAD date: {date_str}")
        return datetime.now(timezone.utc)


async def fetch_upcoming_neos(
    days: int = 7, dist_max_au: float = 0.05
) -> List[CloseApproach]:
    """Convenience function to fetch upcoming NEO close approaches."""
    client = CADClient()
    try:
        return await client.fetch_close_approaches(
            end_date=datetime.now(timezone.utc) + timedelta(days=days),
            dist_max_au=dist_max_au,
        )
    finally:
        await client.close()
