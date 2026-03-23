"""
NIGHTWATCH Near-Earth Object Close Approach Client
Tracks asteroids making close approaches to Earth.

Uses NASA's NeoWs (Near Earth Object Web Service) API.
API Documentation: https://api.nasa.gov/neo/

Complements the fireball client by tracking objects BEFORE potential entry,
while fireball_client.py tracks objects DURING/AFTER atmospheric entry.
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, date, timedelta
from typing import List, Optional

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    neo_id: str
    name: str
    close_approach_date: date
    close_approach_datetime: Optional[datetime]

    # Distance
    miss_distance_km: float
    miss_distance_lunar: float  # In lunar distances (1 LD = 384,400 km)
    miss_distance_au: float

    # Velocity
    relative_velocity_km_s: float
    relative_velocity_km_h: float

    # Size estimates
    estimated_diameter_min_m: float
    estimated_diameter_max_m: float

    # Hazard classification
    is_potentially_hazardous: bool
    is_sentry_object: bool  # On NASA Sentry impact monitoring list

    # Orbital data
    orbiting_body: str  # Usually "Earth"
    absolute_magnitude_h: Optional[float] = None
    orbit_class: Optional[str] = None  # Apollo, Aten, Amor, etc.

    @property
    def estimated_diameter_avg_m(self) -> float:
        """Average of min/max diameter estimates."""
        return (self.estimated_diameter_min_m + self.estimated_diameter_max_m) / 2

    @property
    def miss_distance_earth_radii(self) -> float:
        """Miss distance in Earth radii (1 RE = 6,371 km)."""
        return self.miss_distance_km / 6371.0

    @property
    def threat_level(self) -> str:
        """Simple threat classification for voice output."""
        if self.miss_distance_lunar < 0.5 and self.estimated_diameter_avg_m > 50:
            return "close-watch"
        if self.miss_distance_lunar < 1.0 and self.is_potentially_hazardous:
            return "notable"
        if self.miss_distance_lunar < 5.0:
            return "tracked"
        return "routine"

    @property
    def size_description(self) -> str:
        """Human-readable size description."""
        avg = self.estimated_diameter_avg_m
        if avg > 1000:
            return f"{avg / 1000:.1f} km (city-killer class)"
        if avg > 140:
            return f"{avg:.0f} m (regional damage potential)"
        if avg > 25:
            return f"{avg:.0f} m (local damage potential)"
        if avg > 1:
            return f"{avg:.1f} m (fireball/meteorite potential)"
        return f"{avg:.2f} m (small, burns up in atmosphere)"

    @property
    def summary(self) -> str:
        """One-line summary for logs and voice."""
        hazard = " [PHA]" if self.is_potentially_hazardous else ""
        return (
            f"{self.name}{hazard}: {self.miss_distance_lunar:.2f} LD, "
            f"~{self.estimated_diameter_avg_m:.0f}m, "
            f"{self.relative_velocity_km_s:.1f} km/s "
            f"on {self.close_approach_date}"
        )

    def to_lexicon(self) -> str:
        """Format as Lexicon prayer notation."""
        lines = [
            "nightwatch-track.",
            f"varek: {self.close_approach_date}",
            f"neo-name: {self.name}",
            f"distance-lunar: {self.miss_distance_lunar:.2f} LD",
            f"velocity: {self.relative_velocity_km_s:.1f} km/s",
            f"size-est: {self.size_description}",
        ]
        if self.is_potentially_hazardous:
            lines.append("hazard-class: potentially-hazardous-asteroid")
        lines.append(f"threat-level: {self.threat_level}")
        lines.append("presa-wit.")
        return "\n".join(lines)


class NEOClient:
    """
    Async client for NASA NeoWs (Near Earth Object Web Service).

    API key: Uses DEMO_KEY by default (rate-limited to 30 req/hr).
    For production, register at https://api.nasa.gov/
    """

    BASE_URL = "https://api.nasa.gov/neo/rest/v1"
    LUNAR_DISTANCE_KM = 384_400.0

    def __init__(
        self,
        api_key: str = "DEMO_KEY",
        session: Optional[aiohttp.ClientSession] = None,
    ):
        self.api_key = api_key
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
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[CloseApproach]:
        """
        Fetch NEO close approaches for a date range.

        Args:
            start_date: Start of range (default: today)
            end_date: End of range (default: start + 7 days, max 7 day span)

        Returns:
            List of CloseApproach objects sorted by miss distance
        """
        if start_date is None:
            start_date = date.today()
        if end_date is None:
            end_date = start_date + timedelta(days=7)

        # API limits to 7-day windows
        if (end_date - start_date).days > 7:
            end_date = start_date + timedelta(days=7)

        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "api_key": self.api_key,
        }

        try:
            session = await self._get_session()
            async with session.get(
                f"{self.BASE_URL}/feed", params=params, timeout=30
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_feed(data)

        except aiohttp.ClientError as e:
            logger.error(f"NEO API error: {e}")
            return []

    async def fetch_neo_by_id(self, neo_id: str) -> Optional[CloseApproach]:
        """Fetch details for a specific NEO by its SPK-ID."""
        params = {"api_key": self.api_key}

        try:
            session = await self._get_session()
            async with session.get(
                f"{self.BASE_URL}/neo/{neo_id}",
                params=params,
                timeout=30,
            ) as response:
                if response.status == 200:
                    data = await response.json()
                    approaches = self._parse_neo_object(data)
                    return approaches[0] if approaches else None
                return None

        except aiohttp.ClientError as e:
            logger.error(f"NEO lookup error for {neo_id}: {e}")
            return None

    def _parse_feed(self, data: dict) -> List[CloseApproach]:
        """Parse the NeoWs feed response."""
        approaches = []

        near_earth_objects = data.get("near_earth_objects", {})
        for date_str, neo_list in near_earth_objects.items():
            for neo in neo_list:
                approaches.extend(self._parse_neo_object(neo))

        # Sort by miss distance (closest first)
        approaches.sort(key=lambda x: x.miss_distance_km)
        return approaches

    def _parse_neo_object(self, neo: dict) -> List[CloseApproach]:
        """Parse a single NEO object into CloseApproach entries."""
        approaches = []

        neo_id = str(neo.get("id", neo.get("neo_reference_id", "unknown")))
        name = neo.get("name", "Unknown").strip("()")
        is_hazardous = neo.get("is_potentially_hazardous_asteroid", False)
        is_sentry = neo.get("is_sentry_object", False)
        abs_mag = self._parse_float(neo.get("absolute_magnitude_h"))

        # Diameter estimates
        diameter = neo.get("estimated_diameter", {}).get("meters", {})
        diam_min = self._parse_float(diameter.get("estimated_diameter_min")) or 0
        diam_max = self._parse_float(diameter.get("estimated_diameter_max")) or 0

        # Orbit class
        orbit_data = neo.get("orbital_data", {})
        orbit_class = None
        if orbit_data:
            orbit_class_data = orbit_data.get("orbit_class", {})
            orbit_class = orbit_class_data.get("orbit_class_type") if orbit_class_data else None

        for ca_data in neo.get("close_approach_data", []):
            try:
                ca_date = self._parse_date(
                    ca_data.get("close_approach_date", "")
                )
                ca_datetime = self._parse_datetime(
                    ca_data.get("close_approach_date_full", "")
                )

                miss = ca_data.get("miss_distance", {})
                miss_km = self._parse_float(miss.get("kilometers")) or 0
                miss_lunar = self._parse_float(miss.get("lunar")) or 0
                miss_au = self._parse_float(miss.get("astronomical")) or 0

                vel = ca_data.get("relative_velocity", {})
                vel_km_s = self._parse_float(vel.get("kilometers_per_second")) or 0
                vel_km_h = self._parse_float(vel.get("kilometers_per_hour")) or 0

                approach = CloseApproach(
                    neo_id=neo_id,
                    name=name,
                    close_approach_date=ca_date,
                    close_approach_datetime=ca_datetime,
                    miss_distance_km=miss_km,
                    miss_distance_lunar=miss_lunar,
                    miss_distance_au=miss_au,
                    relative_velocity_km_s=vel_km_s,
                    relative_velocity_km_h=vel_km_h,
                    estimated_diameter_min_m=diam_min,
                    estimated_diameter_max_m=diam_max,
                    is_potentially_hazardous=is_hazardous,
                    is_sentry_object=is_sentry,
                    orbiting_body=ca_data.get("orbiting_body", "Earth"),
                    absolute_magnitude_h=abs_mag,
                    orbit_class=orbit_class,
                )
                approaches.append(approach)
            except (KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for NEO close approach: {e}")
                continue

        return approaches

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _parse_date(self, date_str: str) -> date:
        try:
            return datetime.strptime(date_str, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return date.today()

    def _parse_datetime(self, dt_str: str) -> Optional[datetime]:
        if not dt_str:
            return None
        formats = [
            "%Y-%b-%d %H:%M",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(dt_str, fmt)
            except (ValueError, TypeError):
                continue
        return None


def filter_notable_approaches(
    approaches: List[CloseApproach],
    max_lunar_distance: float = 20.0,
    min_diameter_m: float = 10.0,
    hazardous_only: bool = False,
) -> List[CloseApproach]:
    """
    Filter close approaches to only notable ones.

    Args:
        approaches: List of all approaches
        max_lunar_distance: Maximum miss distance in lunar distances
        min_diameter_m: Minimum estimated diameter (average)
        hazardous_only: Only return potentially hazardous asteroids

    Returns:
        Filtered and sorted list
    """
    filtered = []
    for ca in approaches:
        if ca.miss_distance_lunar > max_lunar_distance:
            continue
        if ca.estimated_diameter_avg_m < min_diameter_m:
            continue
        if hazardous_only and not ca.is_potentially_hazardous:
            continue
        filtered.append(ca)

    filtered.sort(key=lambda x: x.miss_distance_km)
    return filtered


def format_approach_report(approaches: List[CloseApproach]) -> str:
    """Format a list of close approaches as a readable report."""
    if not approaches:
        return "nightwatch-track.\nneo-status: no notable close approaches in window.\npresa-wit."

    lines = ["nightwatch-track.", ""]

    for i, ca in enumerate(approaches, 1):
        hazard = " [PHA]" if ca.is_potentially_hazardous else ""
        lines.append(f"  {i}. {ca.name}{hazard}")
        lines.append(f"     Date: {ca.close_approach_date}")
        lines.append(f"     Distance: {ca.miss_distance_lunar:.2f} LD ({ca.miss_distance_km:,.0f} km)")
        lines.append(f"     Size: {ca.size_description}")
        lines.append(f"     Velocity: {ca.relative_velocity_km_s:.1f} km/s")
        lines.append(f"     Threat: {ca.threat_level}")
        if ca.orbit_class:
            lines.append(f"     Orbit: {ca.orbit_class}")
        lines.append("")

    lines.append(f"total-tracked: {len(approaches)} objects")
    lines.append("presa-wit.")
    lines.append("velmu-sky.")

    return "\n".join(lines)
