"""
NIGHTWATCH Near-Earth Object Scanner
NASA CNEOS Close Approach Data (CAD) API client.

Monitors asteroids and comets making close approaches to Earth.
Complements the fireball client with predictive NEO tracking.

API: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.NEOScanner")


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str
    orbit_id: Optional[str]
    jd_close: Optional[float]  # Julian date of close approach
    approach_date: datetime
    distance_au: float  # Distance in astronomical units
    distance_lunar: float  # Distance in lunar distances
    distance_km: float  # Distance in kilometers
    velocity_km_s: float  # Relative velocity
    velocity_km_h: float  # Relative velocity in km/h
    diameter_min_m: Optional[float]  # Estimated minimum diameter (meters)
    diameter_max_m: Optional[float]  # Estimated maximum diameter (meters)
    absolute_magnitude: Optional[float]  # H magnitude
    is_potentially_hazardous: bool

    @property
    def size_description(self) -> str:
        """Human-readable size description."""
        if self.diameter_max_m is None:
            return "size unknown"
        max_m = self.diameter_max_m
        if max_m < 1:
            return f"{max_m*100:.0f} cm"
        elif max_m < 10:
            return f"{max_m:.1f} m (car-sized)"
        elif max_m < 30:
            return f"{max_m:.0f} m (bus-sized)"
        elif max_m < 100:
            return f"{max_m:.0f} m (building-sized)"
        elif max_m < 500:
            return f"{max_m:.0f} m (stadium-sized)"
        elif max_m < 1000:
            return f"{max_m:.0f} m (mountain-sized)"
        else:
            return f"{max_m/1000:.1f} km"

    @property
    def threat_level(self) -> str:
        """Assess threat level based on distance and size."""
        if self.distance_lunar < 0.5 and self.diameter_max_m and self.diameter_max_m > 50:
            return "CRITICAL"
        elif self.distance_lunar < 1.0:
            return "HIGH"
        elif self.distance_lunar < 5.0:
            return "MODERATE"
        elif self.distance_lunar < 20.0:
            return "LOW"
        return "MINIMAL"

    @property
    def approach_id(self) -> str:
        """Unique identifier for this approach."""
        date_str = self.approach_date.strftime("%Y%m%d")
        return f"{self.designation}_{date_str}"

    def to_scan_line(self) -> str:
        """Format as a single scan report line."""
        dist = f"{self.distance_lunar:.2f} LD" if self.distance_lunar < 100 else f"{self.distance_au:.4f} AU"
        vel = f"{self.velocity_km_s:.1f} km/s"
        return (
            f"{self.designation}: {dist}, {vel}, "
            f"{self.size_description}, [{self.threat_level}]"
        )


class CADClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
    No API key required.
    """

    BASE_URL = "https://ssd-api.jpl.nasa.gov/cad.api"

    # 1 Lunar Distance in AU
    LD_TO_AU = 0.00257
    AU_TO_KM = 149_597_870.7

    def __init__(self, session: Optional[aiohttp.ClientSession] = None):
        self._session = session
        self._owns_session = session is None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = aiohttp.ClientSession(
                headers={"User-Agent": "NIGHTWATCH/1.0 (observatory-neo-scanner)"}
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
        Fetch upcoming close approaches from CNEOS CAD API.

        Args:
            date_min: Start date (default: today)
            date_max: End date (default: 60 days from now)
            dist_max: Maximum distance filter (e.g., "10LD", "0.05AU")
            sort: Sort field ("dist", "date", "v-rel")
            limit: Maximum results
            diameter: Include estimated diameter data

        Returns:
            List of CloseApproach objects sorted by distance
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = datetime.utcnow() + timedelta(days=60)

        params = {
            "date-min": date_min.strftime("%Y-%m-%d"),
            "date-max": date_max.strftime("%Y-%m-%d"),
            "dist-max": dist_max,
            "sort": sort,
            "limit": limit,
        }

        if diameter:
            params["diameter"] = "true"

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

    async def fetch_recent_approaches(
        self, days_back: int = 7, dist_max: str = "20LD"
    ) -> List[CloseApproach]:
        """Fetch recent close approaches (past N days)."""
        date_min = datetime.utcnow() - timedelta(days=days_back)
        date_max = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=date_min, date_max=date_max, dist_max=dist_max
        )

    async def fetch_today(self, dist_max: str = "50LD") -> List[CloseApproach]:
        """Fetch close approaches for today."""
        today = datetime.utcnow()
        tomorrow = today + timedelta(days=1)
        return await self.fetch_close_approaches(
            date_min=today, date_max=tomorrow, dist_max=dist_max
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if "data" not in data or "fields" not in data:
            logger.warning("CAD API response missing data or fields")
            return approaches

        fields = data["fields"]
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data["data"]:
            try:
                approach = self._parse_row(row, field_map)
                if approach:
                    approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_row(self, row: list, field_map: dict) -> Optional[CloseApproach]:
        """Parse a single row from CAD API data."""
        designation = self._get_field(row, field_map, "des", "")
        if not designation:
            return None

        # Parse distance
        dist_au = self._parse_float(self._get_field(row, field_map, "dist"))
        if dist_au is None:
            return None

        dist_lunar = dist_au / self.LD_TO_AU
        dist_km = dist_au * self.AU_TO_KM

        # Parse velocity (km/s)
        v_rel = self._parse_float(self._get_field(row, field_map, "v_rel"))
        if v_rel is None:
            v_rel = 0.0

        # Parse date
        cd_str = self._get_field(row, field_map, "cd", "")
        approach_date = self._parse_cad_date(cd_str)

        # Parse diameter estimates
        diameter_min = self._parse_float(
            self._get_field(row, field_map, "diameter_min")
        )
        diameter_max = self._parse_float(
            self._get_field(row, field_map, "diameter_max")
        )
        # Convert from km to meters if present
        if diameter_min is not None:
            diameter_min *= 1000
        if diameter_max is not None:
            diameter_max *= 1000

        # H magnitude
        h_mag = self._parse_float(self._get_field(row, field_map, "h"))

        # Julian date
        jd = self._parse_float(self._get_field(row, field_map, "jd"))

        # PHA flag (not directly in CAD, inferred from size and orbit)
        is_pha = (
            diameter_max is not None
            and diameter_max >= 140
            and dist_au < 0.05
        )

        return CloseApproach(
            designation=designation,
            orbit_id=self._get_field(row, field_map, "orbit_id"),
            jd_close=jd,
            approach_date=approach_date,
            distance_au=dist_au,
            distance_lunar=dist_lunar,
            distance_km=dist_km,
            velocity_km_s=v_rel,
            velocity_km_h=v_rel * 3600,
            diameter_min_m=diameter_min,
            diameter_max_m=diameter_max,
            absolute_magnitude=h_mag,
            is_potentially_hazardous=is_pha,
        )

    def _get_field(
        self, row: list, field_map: dict, field_name: str, default=None
    ):
        """Safely get a field value from a row."""
        idx = field_map.get(field_name)
        if idx is not None and idx < len(row):
            return row[idx]
        return default

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _parse_cad_date(self, date_str: str) -> datetime:
        """Parse CAD API date format (YYYY-Mon-DD HH:MM)."""
        formats = [
            "%Y-%b-%d %H:%M",  # 2026-Mar-23 14:30
            "%Y-%m-%d %H:%M",
            "%Y-%b-%d",
            "%Y-%m-%d",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()


def estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> float:
    """
    Estimate asteroid diameter in meters from absolute magnitude H.

    Uses the standard formula:
    D = 1329 / sqrt(albedo) * 10^(-H/5)

    Args:
        h_mag: Absolute magnitude H
        albedo: Assumed geometric albedo (default 0.14 for S-type)

    Returns:
        Estimated diameter in meters
    """
    d_km = 1329 / math.sqrt(albedo) * (10 ** (-h_mag / 5))
    return d_km * 1000  # Convert to meters
