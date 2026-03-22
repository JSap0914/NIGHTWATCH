"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA SBDB Close-Approach Data (CAD) API integration.

Tracks asteroids and comets making close approaches to Earth,
complementing the fireball detection system with predictive awareness.

API: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# Earth-Moon distance in AU for reference
LUNAR_DISTANCE_AU = 0.00257


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str              # Object designation (e.g., "2024 YR4")
    fullname: str                 # Full name with number if assigned
    close_approach_date: datetime # Date/time of closest approach
    distance_au: float            # Miss distance in AU
    distance_lunar: float         # Miss distance in lunar distances (LD)
    distance_km: float            # Miss distance in kilometers
    velocity_km_s: float          # Relative velocity at close approach
    velocity_km_h: float          # Relative velocity in km/h
    h_magnitude: Optional[float]  # Absolute magnitude (H)
    diameter_min_m: Optional[float]  # Estimated minimum diameter in meters
    diameter_max_m: Optional[float]  # Estimated maximum diameter in meters
    orbit_id: Optional[str]       # Orbit solution ID

    @property
    def is_potentially_hazardous(self) -> bool:
        """Check if this meets PHA criteria (< 0.05 AU and H < 22)."""
        return self.distance_au < 0.05 and (
            self.h_magnitude is not None and self.h_magnitude < 22
        )

    @property
    def risk_level(self) -> str:
        """Classify approach risk for NIGHTWATCH alerting."""
        if self.distance_lunar < 1:
            return "extreme"   # Closer than the Moon
        elif self.distance_lunar < 5:
            return "high"      # Within 5 lunar distances
        elif self.distance_lunar < 20:
            return "moderate"  # Within 20 LD
        elif self.distance_lunar < 50:
            return "low"       # Routine close approach
        return "nominal"       # Far pass

    @property
    def size_class(self) -> str:
        """Classify object size for human-readable output."""
        if self.diameter_max_m is None:
            return "unknown-size"
        d = self.diameter_max_m
        if d < 1:
            return "pebble"
        elif d < 10:
            return "boulder"
        elif d < 50:
            return "house-sized"
        elif d < 140:
            return "stadium-sized"
        elif d < 500:
            return "skyscraper-sized"
        elif d < 1000:
            return "mountain-sized"
        return "extinction-class"

    @property
    def approach_id(self) -> str:
        """Generate unique ID for this approach."""
        date_str = self.close_approach_date.strftime('%Y%m%d')
        return f"neo_{date_str}_{self.designation.replace(' ', '_')}"

    @property
    def summary(self) -> str:
        """Human-readable one-line summary."""
        size = f", {self.size_class}" if self.diameter_max_m else ""
        return (
            f"{self.fullname or self.designation}: "
            f"{self.distance_lunar:.1f} LD ({self.distance_km:.0f} km) "
            f"at {self.velocity_km_s:.1f} km/s{size}"
        )

    def to_prayer_string(self) -> str:
        """Format for Lexicon prayer output."""
        risk = self.risk_level
        date_str = self.close_approach_date.strftime("%Y-%m-%d %H:%M")
        return (
            f"neo-approach: {self.designation}. "
            f"varek: {date_str}. "
            f"distance: {self.distance_lunar:.1f} lunar. "
            f"velocity: {self.velocity_km_s:.1f} km/s. "
            f"risk: {risk}."
        )


class NEOClient:
    """
    Async client for NASA SBDB Close-Approach Data (CAD) API.

    Fetches predicted close approaches of asteroids and comets to Earth.
    This is PREDICTIVE data (calculated orbital mechanics), unlike the
    fireball API which reports OBSERVED atmospheric entries.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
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
        date_min: Optional[str] = None,
        date_max: Optional[str] = None,
        dist_max: str = "0.05",
        sort: str = "dist",
        limit: int = 50,
        diameter: bool = True,
        fullname: bool = True,
    ) -> List[CloseApproach]:
        """
        Fetch upcoming close approaches from NASA CAD API.

        Args:
            date_min: Start date (YYYY-MM-DD), default: today
            date_max: End date (YYYY-MM-DD), default: +60 days
            dist_max: Maximum distance in AU (default 0.05 = PHA threshold)
            sort: Sort field ('dist', 'date', '-date')
            limit: Maximum number of results
            diameter: Include diameter estimates
            fullname: Include full object names

        Returns:
            List of CloseApproach objects sorted by distance
        """
        if date_min is None:
            date_min = datetime.utcnow().strftime('%Y-%m-%d')
        if date_max is None:
            date_max = (datetime.utcnow() + timedelta(days=60)).strftime('%Y-%m-%d')

        params = {
            'date-min': date_min,
            'date-max': date_max,
            'dist-max': dist_max,
            'sort': sort,
            'limit': limit,
            'body': 'Earth',
        }

        if diameter:
            params['diameter'] = 'true'
        if fullname:
            params['fullname'] = 'true'

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"NASA CAD API error: {e}")
            return []

    async def fetch_today(self, dist_max: str = "0.5") -> List[CloseApproach]:
        """Fetch close approaches happening today."""
        today = datetime.utcnow().strftime('%Y-%m-%d')
        tomorrow = (datetime.utcnow() + timedelta(days=1)).strftime('%Y-%m-%d')
        return await self.fetch_close_approaches(
            date_min=today, date_max=tomorrow, dist_max=dist_max
        )

    async def fetch_this_week(self, dist_max: str = "0.2") -> List[CloseApproach]:
        """Fetch close approaches for the next 7 days."""
        today = datetime.utcnow().strftime('%Y-%m-%d')
        week_out = (datetime.utcnow() + timedelta(days=7)).strftime('%Y-%m-%d')
        return await self.fetch_close_approaches(
            date_min=today, date_max=week_out, dist_max=dist_max
        )

    async def fetch_notable(
        self, days: int = 30, max_lunar_dist: float = 20.0
    ) -> List[CloseApproach]:
        """
        Fetch notably close approaches (within N lunar distances).

        These are the ones NIGHTWATCH would want to announce.
        """
        today = datetime.utcnow().strftime('%Y-%m-%d')
        end = (datetime.utcnow() + timedelta(days=days)).strftime('%Y-%m-%d')
        dist_au = max_lunar_dist * LUNAR_DISTANCE_AU
        return await self.fetch_close_approaches(
            date_min=today, date_max=end, dist_max=f"{dist_au:.4f}"
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.warning(f"CAD API returned unexpected format: {list(data.keys())}")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                approach = self._parse_single_approach(row, field_map)
                if approach:
                    approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_single_approach(self, row: list, field_map: dict) -> Optional[CloseApproach]:
        """Parse a single row from the CAD API response."""
        dist_au = self._parse_float(self._get_field(row, field_map, 'dist'))
        if dist_au is None:
            return None

        # Calculate distances in different units
        dist_lunar = dist_au / LUNAR_DISTANCE_AU
        dist_km = dist_au * 149_597_870.7  # AU to km

        # Parse velocity
        v_rel = self._parse_float(self._get_field(row, field_map, 'v_rel'))
        v_km_s = v_rel if v_rel else 0.0
        v_km_h = v_km_s * 3600

        # Parse diameter estimates
        diameter_min = self._parse_float(self._get_field(row, field_map, 'diameter_min'))
        diameter_max = self._parse_float(self._get_field(row, field_map, 'diameter_max'))

        # Convert diameter from km to meters if present
        if diameter_min is not None:
            diameter_min *= 1000
        if diameter_max is not None:
            diameter_max *= 1000

        return CloseApproach(
            designation=self._get_field(row, field_map, 'des') or 'unknown',
            fullname=(self._get_field(row, field_map, 'fullname') or '').strip(),
            close_approach_date=self._parse_datetime(
                self._get_field(row, field_map, 'cd') or ''
            ),
            distance_au=dist_au,
            distance_lunar=dist_lunar,
            distance_km=dist_km,
            velocity_km_s=v_km_s,
            velocity_km_h=v_km_h,
            h_magnitude=self._parse_float(self._get_field(row, field_map, 'h')),
            diameter_min_m=diameter_min,
            diameter_max_m=diameter_max,
            orbit_id=self._get_field(row, field_map, 'orbit_id'),
        )

    def _get_field(self, row: list, field_map: dict, field_name: str) -> Optional[str]:
        """Safely get a field value from a row."""
        idx = field_map.get(field_name)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API date format (YYYY-MMM-DD HH:MM or similar)."""
        formats = [
            '%Y-%b-%d %H:%M',   # 2026-Mar-22 09:30
            '%Y-%m-%d %H:%M',   # 2026-03-22 09:30
            '%Y-%b-%d',         # 2026-Mar-22
            '%Y-%m-%d',         # 2026-03-22
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'None':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = NEOClient()
    try:
        today = datetime.utcnow().strftime('%Y-%m-%d')
        end = (datetime.utcnow() + timedelta(days=days)).strftime('%Y-%m-%d')
        return await client.fetch_close_approaches(
            date_min=today, date_max=end, dist_max="0.2"
        )
    finally:
        await client.close()


async def fetch_todays_approaches() -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()
