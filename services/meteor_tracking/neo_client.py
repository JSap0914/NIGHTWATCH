"""
NIGHTWATCH Near-Earth Object Close-Approach Client
NASA SBDB Close-Approach Data API

Provides forward-looking tracking of asteroids and comets approaching Earth.
Complements fireball_client.py which tracks past atmospheric entries.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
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
    designation: str          # Object designation (e.g., "2024 AA1")
    orbit_id: Optional[str]   # JPL orbit solution ID
    fullname: Optional[str]   # Full object name
    date: datetime            # Close approach date/time (TDB)
    distance_au: float        # Nominal distance in AU
    distance_ld: float        # Nominal distance in lunar distances
    distance_km: float        # Nominal distance in km
    velocity_km_s: float      # Relative velocity at close approach
    velocity_km_h: float      # Relative velocity in km/h
    h_mag: Optional[float]    # Absolute magnitude (H)
    diameter_m_min: Optional[float]  # Estimated minimum diameter in meters
    diameter_m_max: Optional[float]  # Estimated maximum diameter in meters
    is_pha: bool              # Is Potentially Hazardous Asteroid

    @property
    def distance_earth_radii(self) -> float:
        """Distance in Earth radii (1 ER = 6371 km)."""
        return self.distance_km / 6371.0

    @property
    def is_very_close(self) -> bool:
        """Check if approach is within 1 lunar distance."""
        return self.distance_ld < 1.0

    @property
    def is_notable(self) -> bool:
        """Check if this approach is noteworthy for alerting."""
        close = self.distance_ld < 5.0
        large = self.diameter_m_max is not None and self.diameter_m_max > 50
        fast = self.velocity_km_s > 20
        return close and (large or fast or self.is_pha)

    @property
    def size_category(self) -> str:
        """Categorize object by estimated size."""
        if self.diameter_m_max is None:
            return "unknown-size"
        if self.diameter_m_max < 10:
            return "small (< 10m)"
        elif self.diameter_m_max < 50:
            return "medium (10-50m)"
        elif self.diameter_m_max < 140:
            return "large (50-140m)"
        elif self.diameter_m_max < 1000:
            return "very-large (140m-1km)"
        else:
            return "massive (> 1km)"

    @property
    def approach_summary(self) -> str:
        """Human-readable approach summary."""
        size = f", {self.size_category}" if self.diameter_m_max else ""
        pha = " [PHA]" if self.is_pha else ""
        return (
            f"{self.designation}{pha}: "
            f"{self.distance_ld:.1f} LD ({self.distance_km:.0f} km) "
            f"at {self.velocity_km_s:.1f} km/s on "
            f"{self.date.strftime('%Y-%m-%d %H:%M UTC')}"
            f"{size}"
        )

    @property
    def lexicon_entry(self) -> str:
        """Format for Lexicon prayer output."""
        closeness = "near" if self.distance_ld < 5 else "passing"
        return (
            f"neo-{closeness}: {self.designation} "
            f"dist-{self.distance_ld:.1f}LD "
            f"vel-{self.velocity_km_s:.0f}km/s "
            f"varek-{self.date.strftime('%Y%m%d')}"
        )


def estimate_diameter_from_h(h_mag: float) -> tuple:
    """
    Estimate asteroid diameter range from absolute magnitude H.

    Uses standard albedo range (0.05 to 0.25) for conversion.
    Formula: D = 1329 / sqrt(albedo) * 10^(-H/5) km

    Args:
        h_mag: Absolute magnitude

    Returns:
        (min_diameter_m, max_diameter_m) tuple
    """
    # High albedo = smaller estimate, low albedo = larger estimate
    d_min_km = 1329.0 / math.sqrt(0.25) * (10 ** (-h_mag / 5.0))
    d_max_km = 1329.0 / math.sqrt(0.05) * (10 ** (-h_mag / 5.0))
    return (d_min_km * 1000.0, d_max_km * 1000.0)


class SBDBCloseApproachClient:
    """
    Async client for NASA SBDB Close-Approach Data API.

    Fetches upcoming (and recent) close approaches of NEOs to Earth.
    Free API, no key required, rate-limited to reasonable usage.

    API Docs: https://ssd-api.jpl.nasa.gov/doc/cad.html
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
        dist_max_ld: float = 20.0,
        h_max: Optional[float] = None,
        sort: str = "dist",
        limit: int = 50,
        pha_only: bool = False,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from NASA SBDB.

        Args:
            date_min: Start date (default: now)
            date_max: End date (default: 7 days from now)
            dist_max_ld: Maximum distance in lunar distances (default: 20 LD)
            h_max: Maximum absolute magnitude (dimmer = smaller, e.g., 30)
            sort: Sort field ('dist', 'date', 'dist-min', 'v-rel', 'h')
            limit: Maximum results
            pha_only: Only return Potentially Hazardous Asteroids

        Returns:
            List of CloseApproach objects sorted by specified field
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = datetime.utcnow() + timedelta(days=7)

        params = {
            'date-min': date_min.strftime('%Y-%m-%d'),
            'date-max': date_max.strftime('%Y-%m-%d'),
            'dist-max': f'{dist_max_ld}LD',
            'sort': sort,
            'limit': limit,
            'body': 'Earth',
        }

        if h_max is not None:
            params['h-max'] = h_max
        if pha_only:
            params['pha'] = 'true'

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL,
                params=params,
                timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"SBDB Close-Approach API error: {e}")
            return []

    async def fetch_upcoming_notable(
        self,
        days_ahead: int = 30,
        max_distance_ld: float = 10.0,
    ) -> List[CloseApproach]:
        """
        Fetch notable upcoming close approaches.

        Filters for objects that are close AND (large OR fast OR PHA).

        Args:
            days_ahead: How many days to look ahead
            max_distance_ld: Maximum lunar distance

        Returns:
            List of notable CloseApproach objects
        """
        approaches = await self.fetch_close_approaches(
            date_max=datetime.utcnow() + timedelta(days=days_ahead),
            dist_max_ld=max_distance_ld,
            sort='date',
            limit=100,
        )
        return [a for a in approaches if a.is_notable]

    async def fetch_today(self) -> List[CloseApproach]:
        """Fetch close approaches happening today."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=1),
            dist_max_ld=50.0,  # Wider net for daily check
            sort='dist',
            limit=20,
        )

    async def fetch_phas(
        self,
        days_ahead: int = 365,
    ) -> List[CloseApproach]:
        """
        Fetch Potentially Hazardous Asteroid close approaches.

        Args:
            days_ahead: How far ahead to look

        Returns:
            List of PHA CloseApproach objects
        """
        return await self.fetch_close_approaches(
            date_max=datetime.utcnow() + timedelta(days=days_ahead),
            dist_max_ld=50.0,
            pha_only=True,
            sort='date',
            limit=50,
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.debug(f"SBDB response missing data/fields. Count: {data.get('count', 0)}")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                approach = self._parse_row(row, field_map)
                if approach:
                    approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for close approach row: {e}")
                continue

        return approaches

    def _parse_row(self, row: list, field_map: dict) -> Optional[CloseApproach]:
        """Parse a single data row into a CloseApproach."""
        designation = self._get_field(row, field_map, 'des', '')
        if not designation:
            return None

        # Parse absolute magnitude for diameter estimation
        h_mag = self._parse_float(self._get_field(row, field_map, 'h'))
        diameter_min = None
        diameter_max = None
        if h_mag is not None:
            diameter_min, diameter_max = estimate_diameter_from_h(h_mag)

        # Parse distance (API returns AU by default)
        dist_au = self._parse_float(self._get_field(row, field_map, 'dist'))
        if dist_au is None:
            dist_au = 0.0

        # Convert AU to other units
        dist_km = dist_au * 149597870.7  # 1 AU in km
        dist_ld = dist_au * 389.17       # 1 AU in lunar distances

        # Parse velocity (API returns km/s)
        v_rel = self._parse_float(self._get_field(row, field_map, 'v_rel'))
        if v_rel is None:
            v_rel = 0.0

        return CloseApproach(
            designation=designation,
            orbit_id=self._get_field(row, field_map, 'orbit_id'),
            fullname=self._get_field(row, field_map, 'fullname'),
            date=self._parse_datetime(self._get_field(row, field_map, 'cd', '')),
            distance_au=dist_au,
            distance_ld=dist_ld,
            distance_km=dist_km,
            velocity_km_s=v_rel,
            velocity_km_h=v_rel * 3600.0,
            h_mag=h_mag,
            diameter_m_min=diameter_min,
            diameter_m_max=diameter_max,
            is_pha=self._get_field(row, field_map, 'pha', 'N') == 'Y',
        )

    def _get_field(self, row: list, field_map: dict, field_name: str, default=None):
        """Safely get a field value from a data row."""
        idx = field_map.get(field_name)
        if idx is not None and idx < len(row):
            return row[idx]
        return default

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse SBDB date format (YYYY-MMM-DD HH:MM or similar)."""
        formats = [
            '%Y-%b-%d %H:%M',    # 2026-Mar-23 14:30
            '%Y-%m-%d %H:%M',    # 2026-03-23 14:30
            '%Y-%b-%d',          # 2026-Mar-23
            '%Y-%m-%d',          # 2026-03-23
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.debug(f"Could not parse SBDB date: {date_str}")
        return datetime.utcnow()


async def fetch_upcoming_neos(days: int = 7, max_ld: float = 20.0) -> List[CloseApproach]:
    """Convenience function to fetch upcoming NEO close approaches."""
    client = SBDBCloseApproachClient()
    try:
        return await client.fetch_close_approaches(
            date_max=datetime.utcnow() + timedelta(days=days),
            dist_max_ld=max_ld,
        )
    finally:
        await client.close()


async def fetch_todays_neos() -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = SBDBCloseApproachClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()
