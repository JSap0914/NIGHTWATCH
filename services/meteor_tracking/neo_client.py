"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS/SBDB Close Approach API

Tracks asteroids and comets passing near Earth.
When combined with fireball data, gives full situational awareness.
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, date, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# 1 AU in km, 1 LD (lunar distance) in km
AU_KM = 149_597_870.7
LD_KM = 384_400.0


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str  # Object designation (e.g. "2026 FS")
    fullname: Optional[str]  # Full name if named
    close_approach_date: date
    close_approach_datetime: Optional[datetime]  # Full datetime if available
    distance_au: float  # Distance in AU
    distance_km: float  # Distance in km
    distance_ld: float  # Distance in lunar distances
    velocity_km_s: float  # Relative velocity
    diameter_min_m: Optional[float]  # Estimated min diameter in meters
    diameter_max_m: Optional[float]  # Estimated max diameter in meters
    h_mag: Optional[float]  # Absolute magnitude (H)
    orbit_class: Optional[str]  # Orbit classification

    @property
    def is_closer_than_moon(self) -> bool:
        """Check if approach is closer than the Moon."""
        return self.distance_ld < 1.0

    @property
    def is_potentially_hazardous(self) -> bool:
        """
        Check if this would qualify as potentially hazardous.
        PHA criteria: MOID <= 0.05 AU and H <= 22.0
        """
        return self.distance_au <= 0.05 and (
            self.h_mag is not None and self.h_mag <= 22.0
        )

    @property
    def size_description(self) -> str:
        """Human-readable size description."""
        if self.diameter_min_m is None:
            return "size unknown"
        min_m = self.diameter_min_m
        max_m = self.diameter_max_m or min_m

        if max_m < 1:
            return f"{min_m*100:.0f}-{max_m*100:.0f} cm"
        elif max_m < 10:
            return f"{min_m:.1f}-{max_m:.1f} m"
        elif max_m < 100:
            return f"{min_m:.0f}-{max_m:.0f} m"
        elif max_m < 1000:
            return f"{min_m:.0f}-{max_m:.0f} m ({min_m/0.3048:.0f}-{max_m/0.3048:.0f} ft)"
        else:
            return f"{min_m/1000:.1f}-{max_m/1000:.1f} km"

    @property
    def distance_description(self) -> str:
        """Human-readable distance description."""
        if self.distance_ld < 1.0:
            return f"{self.distance_ld:.2f} LD (closer than Moon)"
        elif self.distance_ld < 5.0:
            return f"{self.distance_ld:.1f} LD ({self.distance_km/1e6:.2f}M km)"
        else:
            return f"{self.distance_au:.4f} AU ({self.distance_ld:.0f} LD)"

    @property
    def approach_id(self) -> str:
        """Generate unique ID for this approach."""
        return f"{self.designation}_{self.close_approach_date.isoformat()}"

    @property
    def risk_level(self) -> str:
        """Assess risk level for NIGHTWATCH reporting."""
        if self.is_potentially_hazardous and self.is_closer_than_moon:
            return "HIGH"
        elif self.is_potentially_hazardous or self.is_closer_than_moon:
            return "ELEVATED"
        elif self.distance_ld < 5.0:
            return "WATCH"
        else:
            return "NOMINAL"

    def to_lexicon_str(self) -> str:
        """Format for Lexicon prayer output."""
        risk = self.risk_level
        prefix = {
            "HIGH": "neo-alert-high",
            "ELEVATED": "neo-watch-elevated",
            "WATCH": "neo-watch",
            "NOMINAL": "neo-pass",
        }[risk]
        return (
            f"{prefix}: {self.designation} "
            f"at {self.distance_description}, "
            f"v={self.velocity_km_s:.1f}km/s, "
            f"{self.size_description}"
        )


class CNEOSCloseApproachClient:
    """
    Async client for NASA CNEOS/SBDB Close Approach API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

    Provides near-Earth object close approach data from JPL's
    Center for Near-Earth Object Studies.
    """

    BASE_URL = "https://ssd-api.jpl.nasa.gov/cad.api"

    def __init__(self, session: Optional[aiohttp.ClientSession] = None):
        self._session = session
        self._owns_session = session is None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = aiohttp.ClientSession(
                headers={"User-Agent": "NIGHTWATCH/1.0 (observatory-neo-tracking)"}
            )
        return self._session

    async def close(self):
        if self._owns_session and self._session:
            await self._session.close()
            self._session = None

    async def fetch_close_approaches(
        self,
        date_min: Optional[date] = None,
        date_max: Optional[date] = None,
        dist_max: str = "0.05",  # AU -- default to PHA threshold
        sort: str = "dist",
        limit: int = 50,
        diameter: bool = True,
        fullname: bool = True,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from CNEOS CAD API.

        Args:
            date_min: Start date (default: today)
            date_max: End date (default: 7 days from now)
            dist_max: Maximum distance in AU (default: 0.05 AU)
            sort: Sort field (dist, date, etc.)
            limit: Maximum results
            diameter: Include diameter estimates
            fullname: Include full object name

        Returns:
            List of CloseApproach objects sorted by distance
        """
        if date_min is None:
            date_min = date.today()
        if date_max is None:
            date_max = date.today() + timedelta(days=7)

        params = {
            "date-min": date_min.isoformat(),
            "date-max": date_max.isoformat(),
            "dist-max": dist_max,
            "sort": sort,
            "limit": limit,
        }

        if diameter:
            params["diameter"] = "true"
        if fullname:
            params["fullname"] = "true"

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

    async def fetch_today(self) -> List[CloseApproach]:
        """Convenience: fetch today's close approaches within 0.05 AU."""
        today = date.today()
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=today + timedelta(days=1),
        )

    async def fetch_week(self) -> List[CloseApproach]:
        """Convenience: fetch this week's close approaches."""
        today = date.today()
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=today + timedelta(days=7),
        )

    async def fetch_lunar_distance(
        self,
        days: int = 30,
    ) -> List[CloseApproach]:
        """
        Fetch objects passing closer than the Moon.

        These are the most interesting events for NIGHTWATCH --
        objects that pass between Earth and Moon.
        """
        today = date.today()
        return await self.fetch_close_approaches(
            date_min=today,
            date_max=today + timedelta(days=days),
            dist_max="0.00257",  # ~1 LD in AU
            sort="dist",
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if "data" not in data or "fields" not in data:
            logger.debug(f"No data in CAD response: {data.get('signature', {})}")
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
        """Parse a single API row into a CloseApproach."""
        dist_au = self._parse_float(self._get_field(row, field_map, "dist"))
        if dist_au is None:
            return None

        # Parse close approach date/time
        cd_str = self._get_field(row, field_map, "cd")
        ca_date, ca_datetime = self._parse_ca_datetime(cd_str)

        # Parse velocity
        v_rel = self._parse_float(self._get_field(row, field_map, "v_rel"))

        # Parse diameter
        diameter_min = self._parse_float(self._get_field(row, field_map, "diameter"))
        diameter_max = self._parse_float(self._get_field(row, field_map, "diameter_sigma"))

        # If we have diameter and sigma, compute min/max
        if diameter_min is not None and diameter_max is not None:
            # API gives diameter in km, sigma is uncertainty
            d_km = diameter_min
            sigma_km = diameter_max
            diameter_min_m = max(0, (d_km - sigma_km)) * 1000
            diameter_max_m = (d_km + sigma_km) * 1000
        elif diameter_min is not None:
            diameter_min_m = diameter_min * 1000
            diameter_max_m = diameter_min * 1000
        else:
            diameter_min_m = None
            diameter_max_m = None

        # Parse H magnitude
        h_mag = self._parse_float(self._get_field(row, field_map, "h"))

        # Estimate diameter from H if not available
        if diameter_min_m is None and h_mag is not None:
            est_d = self._estimate_diameter_from_h(h_mag)
            diameter_min_m = est_d * 0.5  # Rough range
            diameter_max_m = est_d * 2.0

        designation = self._get_field(row, field_map, "des") or "unknown"
        full = self._get_field(row, field_map, "fullname")

        dist_ld = self._parse_float(self._get_field(row, field_map, "dist_min"))

        return CloseApproach(
            designation=designation.strip(),
            fullname=full.strip() if full else None,
            close_approach_date=ca_date,
            close_approach_datetime=ca_datetime,
            distance_au=dist_au,
            distance_km=dist_au * AU_KM,
            distance_ld=dist_au * AU_KM / LD_KM,
            velocity_km_s=v_rel or 0.0,
            diameter_min_m=diameter_min_m,
            diameter_max_m=diameter_max_m,
            h_mag=h_mag,
            orbit_class=self._get_field(row, field_map, "orbit_id"),
        )

    def _get_field(self, row: list, field_map: dict, field: str) -> Optional[str]:
        """Safely get a field from a row."""
        idx = field_map.get(field)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    def _parse_ca_datetime(self, cd_str: Optional[str]) -> tuple:
        """Parse close approach date/time string."""
        if not cd_str:
            return date.today(), None

        # CNEOS format: "2026-Mar-21 14:30" or "2026-Mar-21"
        formats = [
            "%Y-%b-%d %H:%M",
            "%Y-%b-%d",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d",
        ]

        for fmt in formats:
            try:
                dt = datetime.strptime(cd_str.strip(), fmt)
                return dt.date(), dt
            except ValueError:
                continue

        return date.today(), None

    def _parse_float(self, value: Optional[str]) -> Optional[float]:
        if value is None or value == "" or value == "null":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> float:
        """
        Estimate diameter in meters from absolute magnitude H.

        Uses the standard formula:
        D = 1329 / sqrt(albedo) * 10^(-H/5) km

        Default albedo 0.14 (typical S-type asteroid).
        """
        d_km = 1329.0 / math.sqrt(albedo) * 10 ** (-h_mag / 5.0)
        return d_km * 1000  # Convert to meters


async def fetch_todays_close_approaches() -> List[CloseApproach]:
    """Convenience function to fetch today's NEO close approaches."""
    client = CNEOSCloseApproachClient()
    try:
        return await client.fetch_today()
    finally:
        await client.close()


async def fetch_lunar_distance_approaches(days: int = 30) -> List[CloseApproach]:
    """Convenience function to fetch objects passing closer than the Moon."""
    client = CNEOSCloseApproachClient()
    try:
        return await client.fetch_lunar_distance(days=days)
    finally:
        await client.close()
