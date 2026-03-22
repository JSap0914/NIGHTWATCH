"""
NIGHTWATCH Close Approach Data (CAD) Client
NASA JPL Small-Body Close-Approach Data API

Tracks asteroids and comets approaching Earth within configurable distance.
Provides hourly/daily updates on near-Earth object passages.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# Astronomical unit in miles and km
AU_KM = 149_597_870.7
AU_MILES = 92_955_807.3
LUNAR_DISTANCE_KM = 384_400.0
LUNAR_DISTANCE_MILES = 238_855.0


@dataclass
class CloseApproach:
    """A single close approach event from NASA JPL CAD API."""
    designation: str
    orbit_id: Optional[str]
    jd_close: Optional[float]  # Julian date of close approach
    approach_date: datetime
    distance_au: float  # Nominal distance in AU
    distance_min_au: Optional[float]  # Minimum possible distance
    distance_max_au: Optional[float]  # Maximum possible distance
    velocity_km_s: Optional[float]  # Relative velocity at close approach
    velocity_inf_km_s: Optional[float]  # Velocity at infinity
    absolute_magnitude: Optional[float]  # H parameter
    estimated_diameter_m: Optional[float]  # Estimated diameter in meters
    body: str  # Reference body (usually "Earth")

    @property
    def distance_km(self) -> float:
        """Distance in kilometers."""
        return self.distance_au * AU_KM

    @property
    def distance_miles(self) -> float:
        """Distance in miles."""
        return self.distance_au * AU_MILES

    @property
    def distance_lunar(self) -> float:
        """Distance in lunar distances (LD)."""
        return self.distance_km / LUNAR_DISTANCE_KM

    @property
    def is_sub_lunar(self) -> bool:
        """True if approach is closer than the Moon."""
        return self.distance_lunar < 1.0

    @property
    def threat_level(self) -> str:
        """Categorize threat level based on distance and size."""
        ld = self.distance_lunar
        diameter = self.estimated_diameter_m or 0

        if ld < 0.5 and diameter > 50:
            return "HIGH"
        elif ld < 1.0 and diameter > 20:
            return "ELEVATED"
        elif ld < 5.0:
            return "WATCH"
        elif ld < 20.0:
            return "NOMINAL"
        else:
            return "ROUTINE"

    @property
    def size_category(self) -> str:
        """Human-readable size category."""
        d = self.estimated_diameter_m
        if d is None:
            return "unknown"
        if d < 5:
            return "small (< car)"
        elif d < 15:
            return "bus-sized"
        elif d < 50:
            return "house-sized"
        elif d < 150:
            return "building-sized"
        elif d < 500:
            return "stadium-sized"
        else:
            return "city-block-sized"

    @property
    def summary(self) -> str:
        """One-line summary for logging."""
        ld_str = f"{self.distance_lunar:.2f} LD"
        size_str = f" ({self.size_category})" if self.estimated_diameter_m else ""
        vel_str = f" @ {self.velocity_km_s:.1f} km/s" if self.velocity_km_s else ""
        return (
            f"{self.designation}: {self.approach_date.strftime('%Y-%m-%d %H:%M')} UTC, "
            f"{ld_str}{size_str}{vel_str} [{self.threat_level}]"
        )

    def to_lexicon(self) -> str:
        """Format for Lexicon prayer output."""
        ld = self.distance_lunar
        threat = self.threat_level
        lines = [
            f"neo-approach: {self.designation}",
            f"varek: {self.approach_date.strftime('%Y-%m-%d %H:%M')} UTC",
            f"distance: {ld:.2f} lunar-distances ({self.distance_km:.0f} km)",
        ]
        if self.estimated_diameter_m:
            lines.append(f"size: {self.estimated_diameter_m:.0f}m ({self.size_category})")
        if self.velocity_km_s:
            lines.append(f"velocity: {self.velocity_km_s:.1f} km/s")
        lines.append(f"watch-level: {threat.lower()}")
        return "\n".join(lines)


def estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> float:
    """
    Estimate asteroid diameter from absolute magnitude (H).

    Uses the standard formula:
        D = 1329 / sqrt(albedo) * 10^(-H/5) km

    Args:
        h_mag: Absolute magnitude (H parameter)
        albedo: Assumed geometric albedo (default 0.14 for S-type)

    Returns:
        Estimated diameter in meters
    """
    d_km = (1329.0 / math.sqrt(albedo)) * (10.0 ** (-h_mag / 5.0))
    return d_km * 1000.0  # Convert to meters


class CADClient:
    """
    Async client for NASA JPL Close-Approach Data API.

    Provides daily/hourly monitoring of asteroids and comets
    approaching Earth within configurable distance thresholds.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html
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
        date_min: Optional[datetime] = None,
        date_max: Optional[datetime] = None,
        dist_max_au: float = 0.05,
        sort: str = "dist",
        limit: int = 100,
        body: str = "Earth",
        fullname: bool = True,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from NASA JPL.

        Args:
            date_min: Start of date range (default: today)
            date_max: End of date range (default: +7 days)
            dist_max_au: Maximum distance in AU (default 0.05 = ~7.5M km)
            sort: Sort field (dist, date, -dist, -date)
            limit: Maximum results
            body: Reference body (Earth, Moon, etc.)
            fullname: Include full designation

        Returns:
            List of CloseApproach objects sorted by distance
        """
        if date_min is None:
            date_min = datetime.utcnow()
        if date_max is None:
            date_max = date_min + timedelta(days=7)

        params = {
            "date-min": date_min.strftime("%Y-%m-%d"),
            "date-max": date_max.strftime("%Y-%m-%d"),
            "dist-max": f"{dist_max_au}",
            "sort": sort,
            "limit": limit,
            "body": body,
        }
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
            logger.error(f"CAD API error: {e}")
            return []

    async def fetch_today(self, dist_max_au: float = 0.05) -> List[CloseApproach]:
        """Convenience method: fetch today's close approaches."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=1),
            dist_max_au=dist_max_au,
        )

    async def fetch_this_week(self, dist_max_au: float = 0.05) -> List[CloseApproach]:
        """Convenience method: fetch this week's close approaches."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=7),
            dist_max_au=dist_max_au,
        )

    async def fetch_sub_lunar(
        self,
        days_ahead: int = 30,
    ) -> List[CloseApproach]:
        """Fetch only sub-lunar distance approaches (closer than the Moon)."""
        now = datetime.utcnow()
        # 1 LD ≈ 0.00257 AU
        return await self.fetch_close_approaches(
            date_min=now,
            date_max=now + timedelta(days=days_ahead),
            dist_max_au=0.00257,
            sort="dist",
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if "data" not in data or "fields" not in data:
            logger.warning(f"CAD API: unexpected response format, count={data.get('count', '?')}")
            return approaches

        fields = data["fields"]
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data["data"]:
            try:
                # Extract H magnitude for diameter estimation
                h_mag = self._parse_float(
                    row[field_map["h"]] if "h" in field_map else None
                )
                diameter = estimate_diameter_from_h(h_mag) if h_mag is not None else None

                approach = CloseApproach(
                    designation=str(
                        row[field_map.get("fullname", field_map.get("des", 0))]
                    ).strip(),
                    orbit_id=self._parse_str(
                        row[field_map["orbit_id"]] if "orbit_id" in field_map else None
                    ),
                    jd_close=self._parse_float(
                        row[field_map["jd"]] if "jd" in field_map else None
                    ),
                    approach_date=self._parse_datetime(
                        row[field_map.get("cd", 0)]
                    ),
                    distance_au=float(row[field_map["dist"]]),
                    distance_min_au=self._parse_float(
                        row[field_map["dist_min"]] if "dist_min" in field_map else None
                    ),
                    distance_max_au=self._parse_float(
                        row[field_map["dist_max"]] if "dist_max" in field_map else None
                    ),
                    velocity_km_s=self._parse_float(
                        row[field_map["v_rel"]] if "v_rel" in field_map else None
                    ),
                    velocity_inf_km_s=self._parse_float(
                        row[field_map["v_inf"]] if "v_inf" in field_map else None
                    ),
                    absolute_magnitude=h_mag,
                    estimated_diameter_m=diameter,
                    body="Earth" if "body" not in field_map else str(row[field_map["body"]]),
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CAD API datetime formats."""
        formats = [
            "%Y-%b-%d %H:%M",  # CAD format: "2026-Mar-22 09:30"
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d",
        ]
        if isinstance(date_str, str):
            for fmt in formats:
                try:
                    return datetime.strptime(date_str.strip(), fmt)
                except ValueError:
                    continue
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _parse_str(self, value) -> Optional[str]:
        if value is None or value == "":
            return None
        return str(value).strip()


async def fetch_close_approaches_today(dist_max_au: float = 0.05) -> List[CloseApproach]:
    """Convenience function to fetch today's close approaches."""
    client = CADClient()
    try:
        return await client.fetch_today(dist_max_au=dist_max_au)
    finally:
        await client.close()


async def fetch_sub_lunar_approaches(days: int = 30) -> List[CloseApproach]:
    """Convenience function to fetch sub-lunar approaches in the next N days."""
    client = CADClient()
    try:
        return await client.fetch_sub_lunar(days_ahead=days)
    finally:
        await client.close()
