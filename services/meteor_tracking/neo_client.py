"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA SBDB Close Approach Data (CAD) API integration.

Tracks asteroids and comets making close approaches to Earth,
providing data for NIGHTWATCH hourly scans and alert generation.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.NEOClient")


# =============================================================================
# Data Types
# =============================================================================


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str          # Object designation (e.g., "2026 FU")
    approach_date: datetime   # Date/time of closest approach
    distance_au: float        # Minimum distance in AU
    distance_km: float        # Minimum distance in km
    distance_lunar: float     # Minimum distance in lunar distances (LD)
    velocity_km_s: float      # Relative velocity at close approach
    diameter_min_m: Optional[float]  # Estimated min diameter in meters
    diameter_max_m: Optional[float]  # Estimated max diameter in meters
    absolute_magnitude: Optional[float]  # H magnitude

    @property
    def distance_miles(self) -> float:
        """Distance in miles."""
        return self.distance_km * 0.621371

    @property
    def size_description(self) -> str:
        """Human-readable size description."""
        if self.diameter_max_m is None:
            return "unknown size"

        d = self.diameter_max_m
        if d < 2:
            return "boulder-sized"
        elif d < 10:
            return "car-sized"
        elif d < 20:
            return "bus-sized"
        elif d < 50:
            return "house-sized"
        elif d < 100:
            return "airplane-sized"
        elif d < 300:
            return "stadium-sized"
        elif d < 1000:
            return "skyscraper-sized"
        else:
            return f"{d/1000:.1f}km diameter"

    @property
    def threat_level(self) -> str:
        """Simple threat assessment based on size and distance."""
        if self.distance_lunar < 1:  # Closer than the Moon
            if self.diameter_max_m and self.diameter_max_m > 50:
                return "CLOSE_WATCH"
            return "NOTABLE"
        elif self.distance_lunar < 5:
            return "NEARBY"
        return "ROUTINE"

    @property
    def approach_id(self) -> str:
        """Generate unique ID for this approach."""
        date_str = self.approach_date.strftime('%Y%m%d')
        return f"neo_{self.designation.replace(' ', '_')}_{date_str}"

    def to_prayer_line(self) -> str:
        """Format as Lexicon prayer line."""
        parts = [
            f"neo-approach: {self.designation}",
            f"({self.size_description})",
            f"distance: {self.distance_lunar:.1f} LD ({self.distance_miles:,.0f} mi)",
            f"velocity: {self.velocity_km_s:.1f} km/s",
        ]
        if self.threat_level != "ROUTINE":
            parts.append(f"level: {self.threat_level}")
        return " | ".join(parts)


# =============================================================================
# NASA SBDB Close Approach Data Client
# =============================================================================


class NEOClient:
    """
    Async client for NASA SBDB Close-Approach Data (CAD) API.

    Fetches near-Earth object close approach predictions from
    NASA's Small-Body Database.
    """

    BASE_URL = "https://ssd-api.jpl.nasa.gov/cad.api"

    # Constants
    AU_TO_KM = 149_597_870.7
    KM_TO_LUNAR = 1 / 384_400  # 1 LD = 384,400 km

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
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        max_distance_au: float = 0.05,  # ~7.5 million km
        min_diameter_m: Optional[float] = None,
        limit: int = 50,
    ) -> List[CloseApproach]:
        """
        Fetch upcoming close approach data from NASA CAD API.

        Args:
            start_date: Start of date range (default: today)
            end_date: End of date range (default: 7 days from now)
            max_distance_au: Maximum distance in AU (0.05 AU default)
            min_diameter_m: Minimum estimated diameter filter
            limit: Maximum results

        Returns:
            List of CloseApproach objects sorted by date
        """
        if start_date is None:
            start_date = datetime.utcnow()
        if end_date is None:
            end_date = datetime.utcnow() + timedelta(days=7)

        params = {
            'date-min': start_date.strftime('%Y-%m-%d'),
            'date-max': end_date.strftime('%Y-%m-%d'),
            'dist-max': f'{max_distance_au}',
            'sort': 'date',
            'limit': limit,
            'diameter': 'true',  # Include size estimates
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
            logger.error(f"NEO CAD API error: {e}")
            return []

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                # Parse distance
                dist_au = self._parse_float(
                    row[field_map['dist']] if 'dist' in field_map else None
                )
                if dist_au is None:
                    continue

                dist_km = dist_au * self.AU_TO_KM
                dist_lunar = dist_km * self.KM_TO_LUNAR

                # Parse velocity
                v_rel = self._parse_float(
                    row[field_map['v_rel']] if 'v_rel' in field_map else None
                ) or 0.0

                # Parse diameter estimates
                diameter_min = self._parse_float(
                    row[field_map['diameter']] if 'diameter' in field_map else None
                )
                diameter_max = self._parse_float(
                    row[field_map['diameter_sigma']] if 'diameter_sigma' in field_map else None
                )

                # If we got diameter but not sigma, estimate range
                if diameter_min is not None and diameter_max is None:
                    diameter_max = diameter_min * 1000  # API gives km, convert to m
                    diameter_min = diameter_min * 500   # rough min estimate

                # Parse H magnitude
                h_mag = self._parse_float(
                    row[field_map['h']] if 'h' in field_map else None
                )

                # Estimate diameter from H magnitude if not provided
                if diameter_max is None and h_mag is not None:
                    diameter_max = self._diameter_from_h(h_mag, albedo=0.15)
                    diameter_min = self._diameter_from_h(h_mag, albedo=0.25)

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    approach_date=self._parse_datetime(
                        str(row[field_map.get('cd', 1)])
                    ),
                    distance_au=dist_au,
                    distance_km=dist_km,
                    distance_lunar=dist_lunar,
                    velocity_km_s=v_rel,
                    diameter_min_m=diameter_min,
                    diameter_max_m=diameter_max,
                    absolute_magnitude=h_mag,
                )
                approaches.append(approach)

            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for NEO row: {e}")
                continue

        return approaches

    @staticmethod
    def _diameter_from_h(h_magnitude: float, albedo: float = 0.15) -> float:
        """
        Estimate asteroid diameter in meters from absolute magnitude.

        D = 1329 / sqrt(albedo) * 10^(-H/5) km
        """
        d_km = 1329.0 / math.sqrt(albedo) * (10 ** (-h_magnitude / 5.0))
        return d_km * 1000  # Convert to meters

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse API date format."""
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
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'None':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


# =============================================================================
# Convenience Functions
# =============================================================================


async def fetch_close_approaches_today() -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = NEOClient()
    try:
        now = datetime.utcnow()
        return await client.fetch_close_approaches(
            start_date=now,
            end_date=now + timedelta(days=1),
        )
    finally:
        await client.close()


async def fetch_close_approaches_week() -> List[CloseApproach]:
    """Convenience function to fetch this week's close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_close_approaches()
    finally:
        await client.close()


async def fetch_notable_approaches(
    days: int = 30,
    max_lunar_distance: float = 5.0,
) -> List[CloseApproach]:
    """
    Fetch notable close approaches (closer than N lunar distances).

    Args:
        days: Number of days to look ahead
        max_lunar_distance: Maximum distance in lunar distances

    Returns:
        List of CloseApproach objects that are notably close
    """
    client = NEOClient()
    try:
        # Convert lunar distance to AU
        max_au = max_lunar_distance * 384_400 / NEOClient.AU_TO_KM
        return await client.fetch_close_approaches(
            end_date=datetime.utcnow() + timedelta(days=days),
            max_distance_au=max_au,
        )
    finally:
        await client.close()
