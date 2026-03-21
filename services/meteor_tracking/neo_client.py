"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA JPL SBDB and CNEOS close approach data for asteroid tracking.

Fills the gap: NIGHTWATCH tracks fireballs (past events) but not
incoming asteroids (future close approaches). This module adds
awareness of what's heading our way.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.NEO")

# Astronomical constants
AU_KM = 149_597_870.7  # 1 AU in kilometers
LUNAR_DISTANCE_KM = 384_400.0  # Average Earth-Moon distance in km
AU_TO_LD = AU_KM / LUNAR_DISTANCE_KM  # ~389.17


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str  # Object name/designation (e.g., "2026 FS")
    close_approach_date: datetime
    distance_au: float  # Miss distance in AU
    distance_km: float  # Miss distance in km
    velocity_km_s: float  # Relative velocity
    diameter_min_m: Optional[float]  # Estimated min diameter in meters
    diameter_max_m: Optional[float]  # Estimated max diameter in meters
    absolute_magnitude: Optional[float]  # H magnitude
    orbit_id: Optional[str] = None

    @property
    def distance_lunar(self) -> float:
        """Miss distance in lunar distances (LD)."""
        return self.distance_km / LUNAR_DISTANCE_KM

    @property
    def distance_str(self) -> str:
        """Human-readable distance string."""
        ld = self.distance_lunar
        if ld < 1.0:
            return f"{ld:.2f} LD (closer than the Moon)"
        elif ld < 5.0:
            return f"{ld:.1f} LD"
        else:
            return f"{self.distance_au:.4f} AU ({ld:.0f} LD)"

    @property
    def diameter_str(self) -> str:
        """Human-readable diameter estimate."""
        if self.diameter_min_m is not None and self.diameter_max_m is not None:
            if self.diameter_max_m < 10:
                return f"{self.diameter_min_m:.1f}-{self.diameter_max_m:.1f} m"
            return f"{self.diameter_min_m:.0f}-{self.diameter_max_m:.0f} m"
        return "size unknown"

    @property
    def velocity_km_h(self) -> float:
        """Velocity in km/h."""
        return self.velocity_km_s * 3600

    @property
    def is_potentially_hazardous(self) -> bool:
        """
        Check if object meets PHA criteria.
        MOID <= 0.05 AU and H <= 22.0 (diameter >= ~140m).
        We approximate using close approach distance and size.
        """
        large_enough = (self.diameter_max_m or 0) >= 140
        close_enough = self.distance_au <= 0.05
        return large_enough and close_enough

    @property
    def threat_level(self) -> str:
        """Qualitative threat assessment."""
        if self.is_potentially_hazardous:
            return "POTENTIALLY HAZARDOUS"
        ld = self.distance_lunar
        if ld < 1.0:
            return "VERY CLOSE"
        elif ld < 5.0:
            return "CLOSE"
        elif ld < 20.0:
            return "MODERATE"
        return "ROUTINE"

    @property
    def coordinates_str(self) -> str:
        """Format for Lexicon prayer output."""
        return f"{self.designation} at {self.distance_str}"

    def to_lexicon(self) -> str:
        """Format as Lexicon-style entry."""
        lines = [
            f"neo-approach: {self.designation}",
            f"  varek: {self.close_approach_date.strftime('%Y-%m-%d %H:%M UTC')}",
            f"  distance: {self.distance_str}",
            f"  velocity: {self.velocity_km_s:.1f} km/s ({self.velocity_km_h:,.0f} km/h)",
            f"  size: {self.diameter_str}",
            f"  threat: {self.threat_level.lower()}",
        ]
        return "\n".join(lines)


class CNEOSCloseApproachClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    Fetches upcoming and recent asteroid close approaches to Earth.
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
        dist_max: str = "0.05",  # AU - default to NEO range
        sort: str = "dist",
        limit: int = 20,
        diameter: bool = True,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            date_min: Start date (default: now)
            date_max: End date (default: 60 days from now)
            dist_max: Maximum distance in AU (default: 0.05 AU = ~19.5 LD)
            sort: Sort field (dist, date, -dist, -date)
            limit: Maximum results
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
            'body': 'Earth',
        }

        if diameter:
            params['diameter'] = 'true'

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
            logger.error(f"CNEOS CAD API error: {e}")
            return []

    async def fetch_today(self) -> List[CloseApproach]:
        """Fetch close approaches for today."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=1),
            dist_max="0.5",  # Wider net for daily scan
        )

    async def fetch_this_week(self) -> List[CloseApproach]:
        """Fetch close approaches for the next 7 days."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=7),
            dist_max="0.1",
        )

    async def fetch_closest(self, days: int = 30) -> List[CloseApproach]:
        """Fetch the closest approaches in the next N days."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=days),
            dist_max="0.05",
            sort="dist",
            limit=10,
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                # Extract fields by name
                des = self._get_field(row, field_map, 'des', '')
                cd = self._get_field(row, field_map, 'cd', '')
                dist = self._parse_float(self._get_field(row, field_map, 'dist'))
                dist_min = self._parse_float(self._get_field(row, field_map, 'dist_min'))
                v_rel = self._parse_float(self._get_field(row, field_map, 'v_rel'))
                v_inf = self._parse_float(self._get_field(row, field_map, 'v_inf'))
                h = self._parse_float(self._get_field(row, field_map, 'h'))

                # Diameter estimates (if requested)
                diameter_min = self._parse_float(
                    self._get_field(row, field_map, 'diameter')
                )
                diameter_max = self._parse_float(
                    self._get_field(row, field_map, 'diameter_sigma')
                )

                # If no explicit diameter, estimate from H magnitude
                if diameter_min is None and h is not None:
                    diameter_min, diameter_max = self._estimate_diameter_from_h(h)

                dist_au = dist if dist is not None else 0
                dist_km = dist_au * AU_KM

                approach = CloseApproach(
                    designation=str(des).strip(),
                    close_approach_date=self._parse_datetime(cd),
                    distance_au=dist_au,
                    distance_km=dist_km,
                    velocity_km_s=(v_rel or v_inf or 0),
                    diameter_min_m=diameter_min,
                    diameter_max_m=diameter_max,
                    absolute_magnitude=h,
                    orbit_id=self._get_field(row, field_map, 'orbit_id'),
                )
                approaches.append(approach)

            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _get_field(self, row: list, field_map: dict, name: str, default=None):
        """Safely get a field from a row by name."""
        idx = field_map.get(name)
        if idx is not None and idx < len(row):
            return row[idx]
        return default

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'null':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CNEOS date format (YYYY-Mon-DD HH:MM)."""
        formats = [
            '%Y-%b-%d %H:%M',  # 2026-Mar-21 14:30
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

    @staticmethod
    def _estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> tuple:
        """
        Estimate asteroid diameter from absolute magnitude H.

        Uses: D = 1329 / sqrt(albedo) * 10^(-H/5) km

        Args:
            h_mag: Absolute magnitude
            albedo: Assumed geometric albedo (0.14 = S-type average)

        Returns:
            (min_diameter_m, max_diameter_m) assuming albedo range 0.05-0.25
        """
        def diameter_km(h: float, p: float) -> float:
            return 1329.0 / math.sqrt(p) * (10 ** (-h / 5.0))

        d_high_albedo = diameter_km(h_mag, 0.25)  # Smaller estimate
        d_low_albedo = diameter_km(h_mag, 0.05)  # Larger estimate

        return (d_high_albedo * 1000, d_low_albedo * 1000)  # Convert to meters


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming NEO close approaches."""
    client = CNEOSCloseApproachClient()
    try:
        return await client.fetch_this_week()
    finally:
        await client.close()


async def fetch_today_approaches() -> List[CloseApproach]:
    """Convenience function to fetch today's NEO close approaches."""
    client = CNEOSCloseApproachClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()
