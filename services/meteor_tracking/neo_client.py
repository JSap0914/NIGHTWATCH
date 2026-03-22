"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data (CAD) API

Tracks asteroids and comets passing near Earth.
API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

presa-nightwatch. velmu-sky. es-wit-neo.
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.NEOTracking")


class NEOThreatLevel(Enum):
    """Threat classification for close approaches."""
    NONE = "none"           # >10 LD, routine
    WATCH = "watch"         # 1-10 LD, noteworthy
    CLOSE = "close"         # 0.5-1 LD, significant
    VERY_CLOSE = "very_close"  # <0.5 LD, exceptional


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str                      # Object designation (e.g., "2026 EG1")
    orbit_id: Optional[str]              # JPL orbit solution ID
    close_approach_date: datetime         # Date/time of closest approach
    distance_au: float                    # Miss distance in AU
    distance_km: float                    # Miss distance in km
    distance_lunar: float                 # Miss distance in Lunar Distances
    velocity_km_s: float                  # Relative velocity in km/s
    velocity_km_h: float                  # Relative velocity in km/h
    diameter_min_m: Optional[float]       # Estimated min diameter in meters
    diameter_max_m: Optional[float]       # Estimated max diameter in meters
    absolute_magnitude: Optional[float]   # H (absolute magnitude)

    @property
    def threat_level(self) -> NEOThreatLevel:
        """Classify threat based on miss distance."""
        if self.distance_lunar < 0.5:
            return NEOThreatLevel.VERY_CLOSE
        elif self.distance_lunar < 1.0:
            return NEOThreatLevel.CLOSE
        elif self.distance_lunar < 10.0:
            return NEOThreatLevel.WATCH
        return NEOThreatLevel.NONE

    @property
    def size_description(self) -> str:
        """Human-readable size description."""
        if self.diameter_max_m is None:
            return "size unknown"
        max_m = self.diameter_max_m
        if max_m < 1:
            return f"{max_m*100:.0f}cm"
        elif max_m < 10:
            return f"{max_m:.1f}m (car-sized)"
        elif max_m < 25:
            return f"{max_m:.0f}m (bus-sized)"
        elif max_m < 50:
            return f"{max_m:.0f}m (house-sized)"
        elif max_m < 150:
            return f"{max_m:.0f}m (stadium-sized)"
        elif max_m < 500:
            return f"{max_m:.0f}m (skyscraper-sized)"
        elif max_m < 1000:
            return f"{max_m:.0f}m (mountain-sized)"
        else:
            return f"{max_m/1000:.1f}km (city-killer+)"

    @property
    def distance_description(self) -> str:
        """Human-readable distance description."""
        if self.distance_lunar < 1.0:
            return f"{self.distance_lunar:.2f} LD (closer than Moon)"
        elif self.distance_lunar < 5.0:
            return f"{self.distance_lunar:.1f} LD ({self.distance_lunar:.1f}x Moon distance)"
        else:
            return f"{self.distance_lunar:.0f} LD"

    @property
    def neo_id(self) -> str:
        """Generate unique ID for this approach."""
        date_str = self.close_approach_date.strftime('%Y%m%d')
        return f"neo_{self.designation.replace(' ', '_')}_{date_str}"

    @property
    def is_noteworthy(self) -> bool:
        """Check if this approach is noteworthy for NIGHTWATCH."""
        # Close approach (< 5 LD)
        if self.distance_lunar < 5.0:
            return True
        # Large object (> 100m) within 20 LD
        if self.diameter_max_m and self.diameter_max_m > 100 and self.distance_lunar < 20:
            return True
        return False


class CNEOSCloseApproachClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    The CAD API provides data on past and future close approaches
    to Earth by near-Earth objects (NEOs).

    API endpoint: https://ssd-api.jpl.nasa.gov/cad.api
    """

    BASE_URL = "https://ssd-api.jpl.nasa.gov/cad.api"

    # Lunar Distance in km
    LUNAR_DISTANCE_KM = 384400.0
    # AU in km
    AU_KM = 149597870.7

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
        dist_max: str = "10LD",
        sort: str = "dist",
        limit: int = 50,
        diameter: bool = True,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            date_min: Start of date range (default: now)
            date_max: End of date range (default: +60 days)
            dist_max: Maximum distance filter (e.g., "10LD", "0.05AU")
            sort: Sort field ("date", "dist", "v-rel", "h")
            limit: Maximum number of results
            diameter: Include diameter estimates

        Returns:
            List of CloseApproach objects sorted by date
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = datetime.utcnow() + timedelta(days=60)

        params = {
            'date-min': date_min.strftime('%Y-%m-%d'),
            'date-max': date_max.strftime('%Y-%m-%d'),
            'dist-max': dist_max,
            'sort': sort,
            'limit': limit,
        }

        if diameter:
            params['diameter'] = 'true'

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL,
                params=params,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"CNEOS CAD API error: {e}")
            return []

    async def fetch_recent_and_upcoming(
        self,
        days_back: int = 7,
        days_forward: int = 30,
        dist_max: str = "10LD",
    ) -> List[CloseApproach]:
        """
        Fetch both recent past and upcoming close approaches.

        Args:
            days_back: How many days in the past to look
            days_forward: How many days ahead to look
            dist_max: Maximum distance filter

        Returns:
            List of CloseApproach objects sorted by date
        """
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now - timedelta(days=days_back),
            date_max=now + timedelta(days=days_forward),
            dist_max=dist_max,
            sort="date",
        )

    async def fetch_closest_today(self) -> List[CloseApproach]:
        """Fetch the closest approaches happening today."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=1),
            dist_max="50LD",
            sort="dist",
            limit=10,
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.debug(f"CAD API returned no data (count: {data.get('count', 0)})")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                approach = self._parse_row(row, field_map)
                if approach:
                    approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_row(self, row: list, field_map: dict) -> Optional[CloseApproach]:
        """Parse a single data row into a CloseApproach."""
        # Required fields
        des = self._get_field(row, field_map, 'des', '')
        cd = self._get_field(row, field_map, 'cd', '')
        dist = self._parse_float(self._get_field(row, field_map, 'dist', None))
        v_rel = self._parse_float(self._get_field(row, field_map, 'v_rel', None))

        if not des or not cd or dist is None or v_rel is None:
            return None

        # Parse close approach datetime
        ca_date = self._parse_ca_datetime(cd)

        # Distance conversions
        dist_au = dist
        dist_km = dist * self.AU_KM
        dist_lunar = dist_km / self.LUNAR_DISTANCE_KM

        # Velocity (API gives km/s)
        velocity_km_s = v_rel
        velocity_km_h = v_rel * 3600

        # Optional fields
        h = self._parse_float(self._get_field(row, field_map, 'h', None))
        diameter_min = self._parse_float(self._get_field(row, field_map, 'diameter_min', None))
        diameter_max = self._parse_float(self._get_field(row, field_map, 'diameter_max', None))

        # Convert diameter from km to meters if present
        if diameter_min is not None:
            diameter_min *= 1000
        if diameter_max is not None:
            diameter_max *= 1000

        orbit_id = self._get_field(row, field_map, 'orbit_id', None)

        return CloseApproach(
            designation=des,
            orbit_id=orbit_id,
            close_approach_date=ca_date,
            distance_au=dist_au,
            distance_km=dist_km,
            distance_lunar=dist_lunar,
            velocity_km_s=velocity_km_s,
            velocity_km_h=velocity_km_h,
            diameter_min_m=diameter_min,
            diameter_max_m=diameter_max,
            absolute_magnitude=h,
        )

    def _get_field(self, row: list, field_map: dict, field: str, default):
        """Safely get a field value from a row."""
        idx = field_map.get(field)
        if idx is None or idx >= len(row):
            return default
        val = row[idx]
        return val if val is not None and val != '' else default

    def _parse_ca_datetime(self, date_str: str) -> datetime:
        """Parse CNEOS close approach datetime string."""
        # CAD API format: "YYYY-Mon-DD HH:MM" or "YYYY-MM-DD HH:MM"
        formats = [
            '%Y-%b-%d %H:%M',
            '%Y-%m-%d %H:%M',
            '%Y-%b-%d',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_upcoming_neos(days: int = 30, max_dist_ld: int = 10) -> List[CloseApproach]:
    """Convenience function to fetch upcoming NEO close approaches."""
    client = CNEOSCloseApproachClient()
    try:
        return await client.fetch_close_approaches(
            date_min=datetime.utcnow(),
            date_max=datetime.utcnow() + timedelta(days=days),
            dist_max=f"{max_dist_ld}LD",
            sort="date",
        )
    finally:
        await client.close()


async def fetch_noteworthy_neos(days: int = 30) -> List[CloseApproach]:
    """Fetch only noteworthy upcoming close approaches."""
    approaches = await fetch_upcoming_neos(days=days, max_dist_ld=20)
    return [a for a in approaches if a.is_noteworthy]
