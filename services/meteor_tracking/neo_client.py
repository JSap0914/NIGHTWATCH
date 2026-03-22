"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA SBDB Close-Approach Data API integration.

Provides hourly/daily awareness of objects approaching Earth.
Complements the fireball client (which tracks atmospheric entries)
with pre-entry tracking of approaching objects.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")

# Astronomical unit in km
AU_KM = 149_597_870.7
# Lunar distance in km
LUNAR_DIST_KM = 384_400.0


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str
    orbit_id: Optional[str]
    jd_close: Optional[float]  # Julian date of close approach
    approach_date: datetime
    distance_au: float
    distance_min_au: Optional[float]
    distance_max_au: Optional[float]
    velocity_relative_km_s: float
    velocity_infinity_km_s: Optional[float]
    absolute_magnitude_h: Optional[float]
    estimated_diameter_min_km: Optional[float]
    estimated_diameter_max_km: Optional[float]
    body: str  # "Earth" for Earth close approaches

    @property
    def distance_km(self) -> float:
        """Nominal distance in kilometers."""
        return self.distance_au * AU_KM

    @property
    def distance_lunar(self) -> float:
        """Nominal distance in lunar distances."""
        return self.distance_km / LUNAR_DIST_KM

    @property
    def is_potentially_hazardous(self) -> bool:
        """
        Check PHA criteria: H < 22 and MOID <= 0.05 AU.
        Approximation using close approach distance as proxy for MOID.
        """
        if self.absolute_magnitude_h is None:
            return False
        return self.absolute_magnitude_h < 22.0 and self.distance_au <= 0.05

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        if self.estimated_diameter_max_km is None:
            if self.absolute_magnitude_h is not None:
                # Estimate from absolute magnitude (H) assuming albedo 0.14
                d_km = 1329 * (0.14 ** -0.5) * (10 ** (-0.2 * self.absolute_magnitude_h))
                return _size_category_from_km(d_km)
            return "unknown"
        return _size_category_from_km(self.estimated_diameter_max_km)

    @property
    def threat_level(self) -> str:
        """Simple threat assessment for display."""
        if self.distance_au > 0.05:
            return "routine"
        if self.distance_au > 0.01:
            return "notable"
        if self.distance_au > 0.001:
            return "close"
        return "very-close"

    @property
    def approach_id(self) -> str:
        """Unique identifier for this approach event."""
        date_str = self.approach_date.strftime('%Y%m%d')
        return f"{self.designation}_{date_str}"

    @property
    def coordinates_str(self) -> str:
        """Format distance for Lexicon output."""
        return f"{self.distance_lunar:.1f}LD ({self.distance_km:.0f}km)"

    def to_lexicon(self) -> str:
        """Format as Lexicon entry."""
        lines = [
            f"neo-approach: {self.designation}",
            f"  varek: {self.approach_date.strftime('%Y-%m-%d %H:%M')} UTC",
            f"  distance: {self.coordinates_str}",
            f"  velocity: {self.velocity_relative_km_s:.1f} km/s",
            f"  size: {self.size_category}",
            f"  threat: {self.threat_level}",
        ]
        if self.is_potentially_hazardous:
            lines.append("  pha: yes")
        return "\n".join(lines)


def _size_category_from_km(diameter_km: float) -> str:
    """Categorize NEO by diameter."""
    if diameter_km < 0.001:
        return "tiny (<1m)"
    elif diameter_km < 0.01:
        return "small (1-10m)"
    elif diameter_km < 0.05:
        return "medium (10-50m)"
    elif diameter_km < 0.14:
        return "large (50-140m)"
    elif diameter_km < 1.0:
        return "very-large (140m-1km)"
    else:
        return "massive (>1km)"


class NASACloseApproachClient:
    """
    Async client for NASA SBDB Close-Approach Data API.

    Fetches upcoming and recent NEO close approaches to Earth.
    No API key required for this endpoint.

    API: https://ssd-api.jpl.nasa.gov/cad.api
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
        dist_max_au: float = 0.05,
        sort: str = "dist",
        limit: int = 50,
        diameter: bool = True,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from NASA SBDB CAD API.

        Args:
            date_min: Start of date range (default: now)
            date_max: End of date range (default: +7 days)
            dist_max_au: Maximum distance in AU (default: 0.05 = ~7.5M km)
            sort: Sort field ('dist', 'date', '-date', 'dist-min')
            limit: Maximum results
            diameter: Include diameter estimates

        Returns:
            List of CloseApproach objects sorted by distance
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = datetime.utcnow() + timedelta(days=7)

        params = {
            'date-min': date_min.strftime('%Y-%m-%d'),
            'date-max': date_max.strftime('%Y-%m-%d'),
            'dist-max': f'{dist_max_au}',
            'sort': sort,
            'limit': limit,
            'body': 'Earth',
        }

        if diameter:
            params['diameter'] = 'true'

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

    async def fetch_today(self) -> List[CloseApproach]:
        """Fetch close approaches for the current 48-hour window."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now - timedelta(hours=24),
            date_max=now + timedelta(hours=24),
            dist_max_au=0.05,
        )

    async def fetch_upcoming_week(self) -> List[CloseApproach]:
        """Fetch close approaches for the next 7 days."""
        return await self.fetch_close_approaches(
            date_min=datetime.utcnow(),
            date_max=datetime.utcnow() + timedelta(days=7),
        )

    async def fetch_notable(
        self,
        days_ahead: int = 30,
        max_dist_au: float = 0.01,
    ) -> List[CloseApproach]:
        """Fetch only notably close approaches (within ~1.5M km)."""
        return await self.fetch_close_approaches(
            date_min=datetime.utcnow(),
            date_max=datetime.utcnow() + timedelta(days=days_ahead),
            dist_max_au=max_dist_au,
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.warning("CAD API returned unexpected format")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    orbit_id=self._safe_str(row, field_map, 'orbit_id'),
                    jd_close=self._safe_float(row, field_map, 'jd'),
                    approach_date=self._parse_date(row[field_map.get('cd', 0)]),
                    distance_au=float(row[field_map.get('dist', 0)]),
                    distance_min_au=self._safe_float(row, field_map, 'dist_min'),
                    distance_max_au=self._safe_float(row, field_map, 'dist_max'),
                    velocity_relative_km_s=float(row[field_map.get('v_rel', 0)]),
                    velocity_infinity_km_s=self._safe_float(row, field_map, 'v_inf'),
                    absolute_magnitude_h=self._safe_float(row, field_map, 'h'),
                    estimated_diameter_min_km=self._safe_float(row, field_map, 'diameter_min'),
                    estimated_diameter_max_km=self._safe_float(row, field_map, 'diameter_max'),
                    body='Earth',
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_date(self, date_str: str) -> datetime:
        """Parse CAD API date format."""
        formats = [
            '%Y-%b-%d %H:%M',  # CAD format: "2026-Mar-22 14:30"
            '%Y-%m-%d %H:%M',
            '%Y-%m-%d %H:%M:%S',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.warning(f"Could not parse date: {date_str}")
        return datetime.utcnow()

    def _safe_float(self, row: list, field_map: dict, field: str) -> Optional[float]:
        """Safely extract a float from a row."""
        if field not in field_map:
            return None
        try:
            val = row[field_map[field]]
            if val is None or val == '' or val == 'null':
                return None
            return float(val)
        except (IndexError, ValueError, TypeError):
            return None

    def _safe_str(self, row: list, field_map: dict, field: str) -> Optional[str]:
        """Safely extract a string from a row."""
        if field not in field_map:
            return None
        try:
            val = row[field_map[field]]
            return str(val) if val is not None and val != '' else None
        except (IndexError, TypeError):
            return None


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = NASACloseApproachClient()
    try:
        return await client.fetch_close_approaches(
            date_min=datetime.utcnow(),
            date_max=datetime.utcnow() + timedelta(days=days),
        )
    finally:
        await client.close()
