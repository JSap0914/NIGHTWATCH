"""
NIGHTWATCH Close Approach Data Client
NASA CNEOS Close Approach API for predicted NEO encounters.

Complements fireball_client.py:
- Fireballs = past atmospheric entries (reactive detection)
- Close Approaches = predicted future NEO passes (predictive awareness)

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")

# 1 Lunar Distance = ~384,400 km = ~0.00257 AU
LD_TO_AU = 0.00257
AU_TO_KM = 149_597_870.7
LD_TO_KM = 384_400.0


@dataclass
class CloseApproach:
    """A predicted NEO close approach from NASA CNEOS CAD API."""
    designation: str
    orbit_id: Optional[str]
    jd_close: Optional[float]  # Julian date of close approach
    approach_date: datetime
    distance_au: float  # Minimum distance in AU
    distance_ld: float  # Minimum distance in Lunar Distances
    velocity_relative_km_s: float  # Relative velocity
    velocity_infinity_km_s: Optional[float]  # V-infinity
    absolute_magnitude: Optional[float]  # H magnitude
    estimated_diameter_m: Optional[float]  # Estimated diameter

    @property
    def distance_km(self) -> float:
        """Distance in kilometers."""
        return self.distance_au * AU_TO_KM

    @property
    def is_close(self) -> bool:
        """Within 1 Lunar Distance — notably close."""
        return self.distance_ld < 1.0

    @property
    def is_very_close(self) -> bool:
        """Within geostationary orbit distance (~0.1 LD)."""
        return self.distance_ld < 0.1

    @property
    def threat_level(self) -> str:
        """Simple threat assessment based on size and distance."""
        if self.estimated_diameter_m is None:
            size_category = "unknown"
        elif self.estimated_diameter_m > 140:
            size_category = "hazardous"
        elif self.estimated_diameter_m > 25:
            size_category = "significant"
        else:
            size_category = "small"

        if self.distance_ld < 0.1:
            return f"very-close-{size_category}"
        elif self.distance_ld < 1.0:
            return f"close-{size_category}"
        elif self.distance_ld < 5.0:
            return f"near-{size_category}"
        else:
            return f"distant-{size_category}"

    @property
    def summary_str(self) -> str:
        """One-line summary for logging and alerts."""
        size = f"{self.estimated_diameter_m:.0f}m" if self.estimated_diameter_m else "size-unknown"
        return (
            f"{self.designation} — {self.distance_ld:.2f} LD "
            f"({self.distance_km:.0f} km) — {size} — "
            f"{self.velocity_relative_km_s:.1f} km/s — "
            f"{self.approach_date.strftime('%Y-%m-%d %H:%M')}"
        )

    @property
    def lexicon_str(self) -> str:
        """Format for Lexicon prayer output."""
        size = f"{self.estimated_diameter_m:.0f}m" if self.estimated_diameter_m else "size-unknown"
        return (
            f"neo-approach: {self.designation} "
            f"dist {self.distance_ld:.2f}LD "
            f"vel {self.velocity_relative_km_s:.1f}km/s "
            f"size {size}"
        )

    @property
    def days_until(self) -> float:
        """Days until close approach from now."""
        delta = self.approach_date - datetime.utcnow()
        return delta.total_seconds() / 86400


def estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> float:
    """
    Estimate asteroid diameter in meters from absolute magnitude H.

    Uses standard formula: D = 1329 / sqrt(albedo) * 10^(-H/5) km
    Default albedo 0.14 (typical S-type asteroid).

    Args:
        h_mag: Absolute magnitude H
        albedo: Geometric albedo (default 0.14)

    Returns:
        Estimated diameter in meters
    """
    d_km = 1329.0 / math.sqrt(albedo) * (10 ** (-h_mag / 5.0))
    return d_km * 1000.0  # Convert to meters


class CADClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    Fetches predicted NEO close approaches. Complements CNEOSClient
    (which fetches past fireball detections).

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

    async def fetch_approaches(
        self,
        date_min: Optional[datetime] = None,
        date_max: Optional[datetime] = None,
        dist_max_au: float = 0.05,
        sort: str = "date",
        limit: int = 100,
        fullname: bool = True
    ) -> List[CloseApproach]:
        """
        Fetch upcoming NEO close approaches from CNEOS.

        Args:
            date_min: Start of date range (default: now)
            date_max: End of date range (default: 60 days from now)
            dist_max_au: Maximum distance in AU (default 0.05 = ~19.5 LD)
            sort: Sort field (default: by date)
            limit: Maximum results
            fullname: Include full designation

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
            'dist-max': f'{dist_max_au}',
            'sort': sort,
            'limit': limit,
        }

        if fullname:
            params['fullname'] = 'true'

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=30
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"CNEOS CAD API error: {e}")
            return []

    async def fetch_this_week(self) -> List[CloseApproach]:
        """Convenience: fetch close approaches for the next 7 days."""
        return await self.fetch_approaches(
            date_max=datetime.utcnow() + timedelta(days=7),
            dist_max_au=0.05
        )

    async def fetch_close_encounters(
        self, dist_max_ld: float = 5.0, days: int = 30
    ) -> List[CloseApproach]:
        """
        Fetch notably close encounters (within N lunar distances).

        Args:
            dist_max_ld: Maximum distance in Lunar Distances
            days: Number of days ahead to search

        Returns:
            List of close approaches within the distance threshold
        """
        dist_au = dist_max_ld * LD_TO_AU
        approaches = await self.fetch_approaches(
            date_max=datetime.utcnow() + timedelta(days=days),
            dist_max_au=dist_au
        )
        return approaches

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.warning("CAD API response missing 'data' or 'fields'")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                h_mag = self._parse_float(
                    row[field_map['h']] if 'h' in field_map else None
                )

                # Estimate diameter from H magnitude
                diameter = None
                if h_mag is not None:
                    diameter = estimate_diameter_from_h(h_mag)

                dist_au = float(row[field_map['dist']])
                dist_ld = dist_au / LD_TO_AU

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]).strip(),
                    orbit_id=self._parse_str(
                        row[field_map['orbit_id']] if 'orbit_id' in field_map else None
                    ),
                    jd_close=self._parse_float(
                        row[field_map['jd']] if 'jd' in field_map else None
                    ),
                    approach_date=self._parse_datetime(row[field_map['cd']]),
                    distance_au=dist_au,
                    distance_ld=dist_ld,
                    velocity_relative_km_s=float(row[field_map['v_rel']]),
                    velocity_infinity_km_s=self._parse_float(
                        row[field_map['v_inf']] if 'v_inf' in field_map else None
                    ),
                    absolute_magnitude=h_mag,
                    estimated_diameter_m=diameter,
                )
                approaches.append(approach)

            except (IndexError, KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API datetime format."""
        # CAD API uses format: "2026-Mar-21 09:30" or "2026-03-21 09:30"
        formats = [
            '%Y-%b-%d %H:%M',
            '%Y-%m-%d %H:%M:%S',
            '%Y-%m-%d %H:%M',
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
        if value is None or value == '' or value == 'null':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _parse_str(self, value) -> Optional[str]:
        if value is None or value == '':
            return None
        return str(value).strip()


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = CADClient()
    try:
        return await client.fetch_approaches(
            date_max=datetime.utcnow() + timedelta(days=days)
        )
    finally:
        await client.close()
