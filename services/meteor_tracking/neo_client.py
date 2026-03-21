"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data (CAD) API integration.

Monitors asteroid and comet close approaches to Earth,
providing proximity alerts for objects passing within
configurable distance thresholds.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")

# Distance conversion constants
AU_TO_KM = 149_597_870.7
AU_TO_MILES = 92_955_807.3
LUNAR_DISTANCE_KM = 384_400.0
LUNAR_DISTANCE_AU = LUNAR_DISTANCE_KM / AU_TO_KM


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str
    date: datetime
    distance_au: float
    distance_km: float
    velocity_km_s: float
    estimated_diameter_min_m: Optional[float]
    estimated_diameter_max_m: Optional[float]
    absolute_magnitude_h: Optional[float]
    orbit_id: Optional[str]
    body: str  # "Earth" for our purposes

    @property
    def distance_miles(self) -> float:
        return self.distance_au * AU_TO_MILES

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (Moon = 1.0)."""
        return self.distance_au / LUNAR_DISTANCE_AU

    @property
    def is_sub_lunar(self) -> bool:
        """True if closer than the Moon."""
        return self.distance_lunar < 1.0

    @property
    def size_description(self) -> str:
        """Human-readable size estimate."""
        if self.estimated_diameter_min_m is None:
            if self.absolute_magnitude_h is not None:
                est = estimate_diameter_from_h(self.absolute_magnitude_h)
                return f"~{est:.0f} m (estimated from H={self.absolute_magnitude_h:.1f})"
            return "size unknown"

        min_m = self.estimated_diameter_min_m
        max_m = self.estimated_diameter_max_m or min_m

        if max_m < 1:
            return f"{min_m*100:.0f}-{max_m*100:.0f} cm"
        elif max_m < 100:
            return f"{min_m:.0f}-{max_m:.0f} m"
        elif max_m < 1000:
            return f"{min_m:.0f}-{max_m:.0f} m"
        else:
            return f"{min_m/1000:.1f}-{max_m/1000:.1f} km"

    @property
    def threat_level(self) -> str:
        """Assess threat level based on distance and size."""
        if self.distance_lunar > 50:
            return "none"
        if self.distance_lunar > 10:
            return "minimal"
        if self.distance_lunar > 1:
            return "low"

        # Sub-lunar distance
        max_d = self.estimated_diameter_max_m
        if max_d is None and self.absolute_magnitude_h is not None:
            max_d = estimate_diameter_from_h(self.absolute_magnitude_h)

        if max_d is None:
            return "monitor"
        if max_d < 10:
            return "low"
        if max_d < 50:
            return "monitor"
        return "elevated"

    @property
    def coordinates_str(self) -> str:
        """Format for Lexicon output."""
        return f"{self.designation} @ {self.distance_lunar:.2f} LD"

    @property
    def approach_id(self) -> str:
        """Unique ID for this approach event."""
        return f"{self.designation}_{self.date.strftime('%Y%m%d')}"


def estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> float:
    """
    Estimate asteroid diameter in meters from absolute magnitude H.

    Uses the standard formula: D = 1329 / sqrt(albedo) * 10^(-H/5) km
    Default albedo 0.14 (typical S-type asteroid).

    Args:
        h_mag: Absolute magnitude H
        albedo: Geometric albedo (default 0.14)

    Returns:
        Estimated diameter in meters
    """
    d_km = 1329.0 / math.sqrt(albedo) * 10 ** (-h_mag / 5.0)
    return d_km * 1000.0  # Convert to meters


class CADClient:
    """
    Async client for NASA CNEOS Close Approach Data (CAD) API.

    Fetches upcoming and recent asteroid/comet close approaches to Earth.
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
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        dist_max_au: float = 0.05,
        min_diameter_m: Optional[float] = None,
        sort: str = "dist",
        limit: int = 50
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            start_date: Start of date range (default: now)
            end_date: End of date range (default: 30 days ahead)
            dist_max_au: Maximum close approach distance in AU (0.05 AU ~ 20 LD)
            min_diameter_m: Minimum estimated diameter filter
            sort: Sort field ('dist', 'date', 'h' for abs magnitude)
            limit: Maximum number of results

        Returns:
            List of CloseApproach objects sorted by specified field
        """
        if start_date is None:
            start_date = datetime.utcnow()
        if end_date is None:
            end_date = datetime.utcnow() + timedelta(days=30)

        params = {
            'date-min': start_date.strftime('%Y-%m-%d'),
            'date-max': end_date.strftime('%Y-%m-%d'),
            'dist-max': str(dist_max_au),
            'sort': sort,
            'body': 'Earth',
        }

        if min_diameter_m is not None:
            # Convert meters to km for the API's diameter filter
            params['diameter-min'] = str(min_diameter_m / 1000.0)

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=30
            ) as response:
                response.raise_for_status()
                data = await response.json()
                approaches = self._parse_approaches(data)
                return approaches[:limit]

        except aiohttp.ClientError as e:
            logger.error(f"CNEOS CAD API error: {e}")
            return []

    async def fetch_sub_lunar_approaches(
        self,
        days_ahead: int = 30,
        days_behind: int = 7
    ) -> List[CloseApproach]:
        """
        Fetch only sub-lunar distance approaches (closer than the Moon).

        Args:
            days_ahead: How many days to look forward
            days_behind: How many days to look backward

        Returns:
            List of sub-lunar CloseApproach objects
        """
        start = datetime.utcnow() - timedelta(days=days_behind)
        end = datetime.utcnow() + timedelta(days=days_ahead)

        approaches = await self.fetch_close_approaches(
            start_date=start,
            end_date=end,
            dist_max_au=LUNAR_DISTANCE_AU,
            sort='dist'
        )

        return [a for a in approaches if a.is_sub_lunar]

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.warning("CAD API response missing data or fields")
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

                # Parse velocity (given in km/s relative to Earth)
                v_rel = self._parse_float(
                    row[field_map['v_rel']] if 'v_rel' in field_map else None
                )

                # Parse absolute magnitude
                h_mag = self._parse_float(
                    row[field_map['h']] if 'h' in field_map else None
                )

                # Estimate diameter from H magnitude if available
                diam_min = None
                diam_max = None
                if h_mag is not None:
                    # Use albedo range 0.05-0.25 for min/max diameter
                    diam_min = estimate_diameter_from_h(h_mag, albedo=0.25)
                    diam_max = estimate_diameter_from_h(h_mag, albedo=0.05)

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    date=self._parse_datetime(
                        row[field_map['cd']] if 'cd' in field_map else ''
                    ),
                    distance_au=dist_au,
                    distance_km=dist_au * AU_TO_KM,
                    velocity_km_s=v_rel or 0.0,
                    estimated_diameter_min_m=diam_min,
                    estimated_diameter_max_m=diam_max,
                    absolute_magnitude_h=h_mag,
                    orbit_id=str(row[field_map['orbit_id']])
                    if 'orbit_id' in field_map else None,
                    body='Earth'
                )
                approaches.append(approach)

            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API datetime formats."""
        formats = [
            '%Y-%b-%d %H:%M',      # "2026-Mar-21 14:30"
            '%Y-%m-%d %H:%M',      # "2026-03-21 14:30"
            '%Y-%b-%d',            # "2026-Mar-21"
            '%Y-%m-%d',            # "2026-03-21"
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


async def fetch_upcoming_approaches(
    days: int = 14, dist_max_au: float = 0.05
) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = CADClient()
    try:
        return await client.fetch_close_approaches(
            end_date=datetime.utcnow() + timedelta(days=days),
            dist_max_au=dist_max_au
        )
    finally:
        await client.close()
