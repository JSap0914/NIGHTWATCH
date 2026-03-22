"""
NIGHTWATCH Close Approach Data (CAD) Client
NASA JPL Small-Body Database API for near-Earth object tracking.

Provides hourly/daily monitoring of asteroids and comets passing near Earth.
This complements the fireball client (post-event detection) with
pre-event awareness of known objects on close approach trajectories.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# Astronomical unit in kilometers
AU_KM = 149_597_870.7

# Lunar distance in kilometers
LD_KM = 384_400.0


@dataclass
class CloseApproach:
    """A near-Earth object close approach event from JPL CAD API."""
    designation: str              # Object designation (e.g., "2024 AA1")
    orbit_id: Optional[str]      # Orbit solution ID
    jd_close: Optional[float]    # Julian date of closest approach
    close_approach_date: datetime  # Calendar date of closest approach
    dist_au: float               # Nominal distance in AU
    dist_min_au: Optional[float]  # Minimum possible distance in AU
    dist_max_au: Optional[float]  # Maximum possible distance in AU
    velocity_km_s: Optional[float]  # Relative velocity km/s
    velocity_inf_km_s: Optional[float]  # Velocity at infinity km/s
    absolute_magnitude: Optional[float]  # H (absolute magnitude)
    estimated_diameter_m: Optional[float]  # Estimated diameter in meters
    body: str = "Earth"          # Reference body (default Earth)

    @property
    def dist_km(self) -> float:
        """Distance in kilometers."""
        return self.dist_au * AU_KM

    @property
    def dist_lunar(self) -> float:
        """Distance in lunar distances (LD)."""
        return self.dist_km / LD_KM

    @property
    def is_close(self) -> bool:
        """Object passes closer than the Moon."""
        return self.dist_lunar < 1.0

    @property
    def is_very_close(self) -> bool:
        """Object passes within 0.5 lunar distances."""
        return self.dist_lunar < 0.5

    @property
    def size_category(self) -> str:
        """Categorize object by estimated diameter."""
        if self.estimated_diameter_m is None:
            return "unknown-size"
        d = self.estimated_diameter_m
        if d < 1:
            return "pebble"
        elif d < 10:
            return "boulder"
        elif d < 50:
            return "house-size"
        elif d < 140:
            return "large (potentially hazardous threshold)"
        elif d < 1000:
            return "very-large"
        else:
            return "extinction-class"

    @property
    def threat_level(self) -> str:
        """
        Simple threat assessment based on size and distance.
        Not a replacement for Sentry/PDCO analysis — just for alerting.
        """
        if self.estimated_diameter_m is None:
            if self.dist_lunar < 1.0:
                return "watch"
            return "info"

        d = self.estimated_diameter_m
        dist = self.dist_lunar

        if d >= 140 and dist < 5.0:
            return "alert"
        elif d >= 50 and dist < 2.0:
            return "alert"
        elif d >= 10 and dist < 1.0:
            return "watch"
        elif dist < 1.0:
            return "watch"
        else:
            return "info"

    @property
    def approach_summary(self) -> str:
        """One-line summary for logging and alerts."""
        size = f"{self.estimated_diameter_m:.0f}m" if self.estimated_diameter_m else "?m"
        vel = f"{self.velocity_km_s:.1f}km/s" if self.velocity_km_s else "?km/s"
        return (
            f"{self.designation} | {self.close_approach_date.strftime('%Y-%m-%d %H:%M')} | "
            f"{self.dist_lunar:.2f} LD ({self.dist_km:.0f} km) | "
            f"{size} | {vel} | [{self.threat_level}]"
        )

    @property
    def coordinates_str(self) -> str:
        """Format as descriptive string (close approaches don't have ground coords)."""
        return f"{self.dist_lunar:.2f} lunar-distances"


def estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> float:
    """
    Estimate asteroid diameter from absolute magnitude H.

    Uses standard formula: D = 1329 / sqrt(albedo) * 10^(-H/5)

    Args:
        h_mag: Absolute magnitude H
        albedo: Assumed geometric albedo (default 0.14 for S-type asteroids)

    Returns:
        Estimated diameter in meters
    """
    d_km = 1329.0 / math.sqrt(albedo) * (10 ** (-h_mag / 5.0))
    return d_km * 1000.0  # Convert to meters


class CADClient:
    """
    Async client for NASA JPL Close Approach Data (CAD) API.

    Provides queries for:
    - Today's close approaches
    - Upcoming approaches within N days
    - Close approaches filtered by distance, size, velocity
    - Historical close approach lookup

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

    Rate limits: No API key required. Be respectful (~1 request/minute).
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
        """Close the HTTP session if we own it."""
        if self._owns_session and self._session:
            await self._session.close()
            self._session = None

    async def fetch_close_approaches(
        self,
        date_min: Optional[datetime] = None,
        date_max: Optional[datetime] = None,
        dist_max_au: float = 0.05,
        h_max: Optional[float] = None,
        sort: str = "dist",
        limit: int = 100,
        body: str = "Earth"
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from JPL CAD API.

        Args:
            date_min: Start of date range (default: today)
            date_max: End of date range (default: +7 days)
            dist_max_au: Maximum distance in AU (default 0.05 AU = ~7.5M km)
            h_max: Maximum absolute magnitude (filters to larger objects)
            sort: Sort field ('dist', 'date', 'dist-min', 'h')
            limit: Maximum number of results
            body: Reference body (default "Earth")

        Returns:
            List of CloseApproach objects
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = date_min + timedelta(days=7)

        params = {
            'date-min': date_min.strftime('%Y-%m-%d'),
            'date-max': date_max.strftime('%Y-%m-%d'),
            'dist-max': f'{dist_max_au}',
            'sort': sort,
            'limit': str(limit),
            'body': body,
        }

        if h_max is not None:
            params['h-max'] = str(h_max)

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
            logger.error(f"JPL CAD API error: {e}")
            return []

    async def fetch_today(self, dist_max_au: float = 0.05) -> List[CloseApproach]:
        """Fetch today's close approaches."""
        today = datetime.utcnow()
        tomorrow = today + timedelta(days=1)
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=tomorrow,
            dist_max_au=dist_max_au
        )

    async def fetch_this_week(self, dist_max_au: float = 0.05) -> List[CloseApproach]:
        """Fetch this week's close approaches."""
        today = datetime.utcnow()
        week_end = today + timedelta(days=7)
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=week_end,
            dist_max_au=dist_max_au
        )

    async def fetch_notable(
        self,
        days_ahead: int = 30,
        max_lunar_dist: float = 5.0
    ) -> List[CloseApproach]:
        """
        Fetch notable close approaches (within N lunar distances).

        Args:
            days_ahead: How many days to look ahead
            max_lunar_dist: Maximum distance in lunar distances

        Returns:
            List of CloseApproach objects sorted by distance
        """
        dist_max_au = (max_lunar_dist * LD_KM) / AU_KM
        today = datetime.utcnow()
        end = today + timedelta(days=days_ahead)
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=end,
            dist_max_au=dist_max_au,
            sort='dist'
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.warning(f"Unexpected CAD API response format: {list(data.keys())}")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                h_mag = self._parse_float(
                    row[field_map['h']] if 'h' in field_map else None
                )

                estimated_diameter = None
                if h_mag is not None:
                    estimated_diameter = estimate_diameter_from_h(h_mag)

                dist_au = self._parse_float(
                    row[field_map['dist']] if 'dist' in field_map else None
                )
                if dist_au is None:
                    continue  # Distance is required

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]) if 'des' in field_map else 'unknown',
                    orbit_id=str(row[field_map['orbit_id']]) if 'orbit_id' in field_map else None,
                    jd_close=self._parse_float(
                        row[field_map['jd']] if 'jd' in field_map else None
                    ),
                    close_approach_date=self._parse_datetime(
                        row[field_map['cd']] if 'cd' in field_map else '2000-Jan-01 00:00'
                    ),
                    dist_au=dist_au,
                    dist_min_au=self._parse_float(
                        row[field_map['dist_min']] if 'dist_min' in field_map else None
                    ),
                    dist_max_au=self._parse_float(
                        row[field_map['dist_max']] if 'dist_max' in field_map else None
                    ),
                    velocity_km_s=self._parse_float(
                        row[field_map['v_rel']] if 'v_rel' in field_map else None
                    ),
                    velocity_inf_km_s=self._parse_float(
                        row[field_map['v_inf']] if 'v_inf' in field_map else None
                    ),
                    absolute_magnitude=h_mag,
                    estimated_diameter_m=estimated_diameter,
                    body=str(row[field_map['body']]) if 'body' in field_map else 'Earth',
                )
                approaches.append(approach)

            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse JPL CAD datetime format (e.g., '2026-Mar-22 09:30')."""
        formats = [
            '%Y-%b-%d %H:%M',    # 2026-Mar-22 09:30
            '%Y-%m-%d %H:%M',    # 2026-03-22 09:30
            '%Y-%b-%d',          # 2026-Mar-22
            '%Y-%m-%d',          # 2026-03-22
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        """Safely parse a float value."""
        if value is None or value == '' or value == 'None':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_todays_approaches(dist_max_au: float = 0.05) -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = CADClient()
    try:
        return await client.fetch_today(dist_max_au=dist_max_au)
    finally:
        await client.close()


async def fetch_notable_approaches(
    days: int = 30,
    max_lunar_dist: float = 5.0
) -> List[CloseApproach]:
    """Convenience function to fetch notable upcoming approaches."""
    client = CADClient()
    try:
        return await client.fetch_notable(
            days_ahead=days,
            max_lunar_dist=max_lunar_dist
        )
    finally:
        await client.close()
