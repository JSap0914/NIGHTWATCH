"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data API integration.

Fetches scheduled and recent NEO close approaches for hourly event monitoring.
API docs: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")

# Distance constants
AU_TO_KM = 149_597_870.7
AU_TO_MILES = 92_955_807.3
LUNAR_DISTANCE_KM = 384_400.0
LUNAR_DISTANCE_AU = LUNAR_DISTANCE_KM / AU_TO_KM


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str
    orbit_id: Optional[str]
    jd_close: Optional[float]  # Julian date of close approach
    approach_date: datetime
    distance_au: float
    distance_km: float
    velocity_km_s: float
    velocity_relative_km_s: Optional[float]
    h_mag: Optional[float]  # Absolute magnitude (brightness/size proxy)
    diameter_min_km: Optional[float]
    diameter_max_km: Optional[float]
    fullname: Optional[str]

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (LD)."""
        return self.distance_au / LUNAR_DISTANCE_AU

    @property
    def distance_miles(self) -> float:
        """Distance in miles."""
        return self.distance_au * AU_TO_MILES

    @property
    def is_sub_lunar(self) -> bool:
        """Whether approach is closer than the Moon."""
        return self.distance_lunar < 1.0

    @property
    def size_description(self) -> str:
        """Human-readable size description."""
        if self.diameter_max_km is None:
            if self.h_mag is not None:
                return f"H={self.h_mag:.1f}"
            return "size-unknown"

        max_m = self.diameter_max_km * 1000
        if max_m < 10:
            return "small (< 10m)"
        elif max_m < 50:
            return f"bus-sized (~{max_m:.0f}m)"
        elif max_m < 140:
            return f"building-sized (~{max_m:.0f}m)"
        elif max_m < 1000:
            return f"large (~{max_m:.0f}m)"
        else:
            return f"major ({self.diameter_max_km:.1f}km)"

    @property
    def threat_level(self) -> str:
        """Simple threat assessment based on size and distance."""
        if self.diameter_max_km is None:
            return "unknown"
        max_m = self.diameter_max_km * 1000
        if max_m >= 140 and self.distance_lunar < 5:
            return "attention"
        elif self.is_sub_lunar and max_m >= 10:
            return "notable"
        elif self.distance_lunar < 10:
            return "routine"
        return "distant"

    @property
    def approach_id(self) -> str:
        """Generate unique ID for this approach."""
        date_str = self.approach_date.strftime('%Y%m%d')
        return f"neo_{date_str}_{self.designation.replace(' ', '_')}"

    @property
    def coordinates_str(self) -> str:
        """Format distance for display."""
        if self.is_sub_lunar:
            return f"{self.distance_lunar:.2f} LD ({self.distance_km:.0f} km)"
        return f"{self.distance_lunar:.1f} LD ({self.distance_au:.4f} AU)"


def estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> tuple[float, float]:
    """
    Estimate diameter range from absolute magnitude H.

    Uses standard formula: D = 1329 / sqrt(albedo) * 10^(-H/5) km

    Args:
        h_mag: Absolute magnitude
        albedo: Assumed albedo (0.05 for dark, 0.25 for bright)

    Returns:
        (min_diameter_km, max_diameter_km) using albedo range 0.05-0.25
    """
    d_dark = 1329.0 / math.sqrt(0.05) * 10 ** (-h_mag / 5)
    d_bright = 1329.0 / math.sqrt(0.25) * 10 ** (-h_mag / 5)
    return (d_bright, d_dark)  # bright albedo = smaller, dark = larger


class NEOClient:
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
        h_max: Optional[float] = None,
        sort: str = "dist",
        limit: int = 50
    ) -> List[CloseApproach]:
        """
        Fetch NEO close approach data from CNEOS CAD API.

        Args:
            date_min: Start of date range (default: today)
            date_max: End of date range (default: +7 days)
            dist_max: Maximum distance filter (e.g., "10LD", "0.05AU")
            h_max: Maximum absolute magnitude (smaller = brighter/larger)
            sort: Sort field (dist, date, h, v-rel)
            limit: Maximum results

        Returns:
            List of CloseApproach objects
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = datetime.utcnow() + timedelta(days=7)

        params = {
            'date-min': date_min.strftime('%Y-%m-%d'),
            'date-max': date_max.strftime('%Y-%m-%d'),
            'dist-max': dist_max,
            'sort': sort,
            'limit': limit,
            'diameter': 'true',  # Include diameter estimates
        }

        if h_max is not None:
            params['h-max'] = h_max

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
        except Exception as e:
            logger.error(f"Unexpected error fetching NEO data: {e}")
            return []

    async def fetch_today_approaches(self) -> List[CloseApproach]:
        """Fetch close approaches for today only."""
        today = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=today + timedelta(days=1),
            dist_max="50LD"
        )

    async def fetch_week_approaches(self) -> List[CloseApproach]:
        """Fetch close approaches for the coming week."""
        today = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=today + timedelta(days=7),
            dist_max="20LD"
        )

    async def fetch_notable_approaches(
        self,
        days_ahead: int = 30,
        max_distance_ld: float = 5.0
    ) -> List[CloseApproach]:
        """Fetch only notably close approaches (sub-5 LD by default)."""
        today = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=today + timedelta(days=days_ahead),
            dist_max=f"{max_distance_ld}LD",
            sort="dist"
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.debug(f"CAD API returned no data: {data.get('count', 0)} results")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                # Parse H magnitude and estimate diameter if not provided
                h_mag = self._parse_float(
                    row[field_map['h']] if 'h' in field_map else None
                )
                diameter_min = self._parse_float(
                    row[field_map['diameter']] if 'diameter' in field_map else None
                )
                diameter_max = self._parse_float(
                    row[field_map['diameter_sigma']] if 'diameter_sigma' in field_map else None
                )

                # If no diameter but have H magnitude, estimate
                if diameter_min is None and h_mag is not None:
                    est_min, est_max = estimate_diameter_from_h(h_mag)
                    diameter_min = est_min
                    diameter_max = est_max

                dist_au = float(row[field_map.get('dist', 0)])

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    orbit_id=str(row[field_map['orbit_id']]) if 'orbit_id' in field_map else None,
                    jd_close=self._parse_float(row[field_map['jd']] if 'jd' in field_map else None),
                    approach_date=self._parse_datetime(row[field_map.get('cd', 0)]),
                    distance_au=dist_au,
                    distance_km=dist_au * AU_TO_KM,
                    velocity_km_s=float(row[field_map.get('v_inf', 0)]) if 'v_inf' in field_map else 0.0,
                    velocity_relative_km_s=self._parse_float(
                        row[field_map['v_rel']] if 'v_rel' in field_map else None
                    ),
                    h_mag=h_mag,
                    diameter_min_km=diameter_min,
                    diameter_max_km=diameter_max,
                    fullname=str(row[field_map['fullname']]).strip() if 'fullname' in field_map else None
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str) -> datetime:
        """Parse CAD API datetime formats."""
        if date_str is None:
            return datetime.utcnow()
        date_str = str(date_str)
        formats = [
            '%Y-%b-%d %H:%M',
            '%Y-%m-%d %H:%M',
            '%Y-%b-%d',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'null':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = NEOClient()
    try:
        today = datetime.utcnow()
        return await client.fetch_close_approaches(
            date_min=today,
            date_max=today + timedelta(days=days)
        )
    finally:
        await client.close()
