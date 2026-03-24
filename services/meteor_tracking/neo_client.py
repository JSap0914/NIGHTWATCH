"""
NIGHTWATCH Near-Earth Object Close Approach Client
NASA CNEOS Close Approach Data (CAD) API

Tracks known asteroids and comets making close approaches to Earth.
Provides advance warning context for any fireball events detected.

API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

The Chelyabinsk event (2013-02-15) arrived with zero warning.
This client monitors cataloged objects so we know what's inbound.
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
LD_KM = 384_400.0


@dataclass
class CloseApproach:
    """A predicted close approach of a near-Earth object."""
    designation: str
    orbit_class: Optional[str]
    approach_date: datetime
    distance_au: float
    distance_ld: float
    velocity_km_s: float
    velocity_relative_km_s: float
    h_magnitude: Optional[float]
    diameter_min_km: Optional[float]
    diameter_max_km: Optional[float]
    fullname: Optional[str]

    @property
    def distance_km(self) -> float:
        """Distance in kilometers."""
        return self.distance_au * AU_KM

    @property
    def is_potentially_hazardous(self) -> bool:
        """
        Check if this qualifies as a Potentially Hazardous Object (PHO).
        PHOs are objects with MOID <= 0.05 AU and H <= 22.0.
        """
        return (
            self.distance_au <= 0.05
            and self.h_magnitude is not None
            and self.h_magnitude <= 22.0
        )

    @property
    def threat_level(self) -> str:
        """Categorize threat level for NIGHTWATCH alerting."""
        if self.distance_ld < 1.0:
            return "EXTREME"  # Closer than the Moon
        elif self.distance_ld < 5.0:
            return "HIGH"
        elif self.distance_ld < 20.0:
            return "MODERATE"
        elif self.distance_au < 0.05:
            return "LOW"
        else:
            return "ROUTINE"

    @property
    def size_category(self) -> str:
        """Categorize object size."""
        if self.diameter_max_km is None:
            return "unknown"
        d = self.diameter_max_km * 1000  # Convert to meters
        if d < 1:
            return "pebble"
        elif d < 10:
            return "boulder"
        elif d < 50:
            return "house-sized"
        elif d < 140:
            return "stadium-sized"
        elif d < 1000:
            return "city-killer"
        else:
            return "extinction-class"

    @property
    def coordinates_str(self) -> str:
        """Format key data as string."""
        size = f", {self.size_category}" if self.size_category != "unknown" else ""
        return (
            f"{self.designation} @ {self.distance_ld:.1f} LD"
            f" ({self.velocity_km_s:.1f} km/s{size})"
        )

    def estimated_diameter_from_h(self) -> Optional[float]:
        """
        Estimate diameter in km from absolute magnitude H.
        D = 1329 / sqrt(albedo) * 10^(-H/5)
        Assumes albedo of 0.14 (average for S-type asteroids).
        """
        if self.h_magnitude is None:
            return None
        albedo = 0.14
        return 1.329 / math.sqrt(albedo) * (10 ** (-self.h_magnitude / 5.0))


class NEOClient:
    """
    Async client for NASA CNEOS Close Approach Data API.

    Fetches predicted close approaches of near-Earth objects.
    Data is updated daily by JPL's Center for Near-Earth Object Studies.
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
        date_range_days: int = 7,
        sort: str = "dist",
        limit: int = 100,
        fullname: bool = True,
        diameter: bool = True,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from NASA CNEOS.

        Args:
            start_date: Start of date range (default: now)
            end_date: End of date range (default: start + date_range_days)
            dist_max_au: Maximum close approach distance in AU (default: 0.05)
            date_range_days: Days to look ahead if end_date not specified
            sort: Sort field (dist, date, h, v-inf, v-rel)
            limit: Maximum number of results
            fullname: Include full object name
            diameter: Include estimated diameter

        Returns:
            List of CloseApproach objects sorted by distance
        """
        if start_date is None:
            start_date = datetime.utcnow()
        if end_date is None:
            end_date = start_date + timedelta(days=date_range_days)

        params = {
            'date-min': start_date.strftime('%Y-%m-%d'),
            'date-max': end_date.strftime('%Y-%m-%d'),
            'dist-max': f'{dist_max_au}',
            'sort': sort,
            'limit': limit,
        }

        if fullname:
            params['fullname'] = 'true'
        if diameter:
            params['diameter'] = 'true'

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL,
                params=params,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"CNEOS CAD API error: {e}")
            return []

    async def fetch_today(self, dist_max_au: float = 0.05) -> List[CloseApproach]:
        """Fetch close approaches for today."""
        now = datetime.utcnow()
        return await self.fetch_close_approaches(
            start_date=now,
            end_date=now + timedelta(days=1),
            dist_max_au=dist_max_au,
        )

    async def fetch_upcoming_hazardous(
        self,
        days_ahead: int = 30,
    ) -> List[CloseApproach]:
        """
        Fetch upcoming potentially hazardous approaches.
        These are objects with H <= 22 within 0.05 AU.
        """
        approaches = await self.fetch_close_approaches(
            date_range_days=days_ahead,
            dist_max_au=0.05,
            limit=200,
        )
        return [a for a in approaches if a.is_potentially_hazardous]

    async def fetch_lunar_distance_passes(
        self,
        days_ahead: int = 7,
        max_ld: float = 5.0,
    ) -> List[CloseApproach]:
        """
        Fetch objects passing within a given number of lunar distances.

        Args:
            days_ahead: Days to look ahead
            max_ld: Maximum distance in lunar distances

        Returns:
            List of close approaches within max_ld lunar distances
        """
        max_au = (max_ld * LD_KM) / AU_KM
        approaches = await self.fetch_close_approaches(
            date_range_days=days_ahead,
            dist_max_au=max_au,
        )
        return [a for a in approaches if a.distance_ld <= max_ld]

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            logger.debug(f"CAD API response has no data: {data.get('count', 0)} results")
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                approach = CloseApproach(
                    designation=self._get_field(row, field_map, 'des', ''),
                    orbit_class=self._get_field(row, field_map, 'orbit_id', None),
                    approach_date=self._parse_datetime(
                        self._get_field(row, field_map, 'cd', '')
                    ),
                    distance_au=self._parse_float(
                        self._get_field(row, field_map, 'dist', '0')
                    ) or 0.0,
                    distance_ld=self._parse_float(
                        self._get_field(row, field_map, 'dist_min', '0')
                    ) or 0.0,
                    velocity_km_s=self._parse_float(
                        self._get_field(row, field_map, 'v_inf', '0')
                    ) or 0.0,
                    velocity_relative_km_s=self._parse_float(
                        self._get_field(row, field_map, 'v_rel', '0')
                    ) or 0.0,
                    h_magnitude=self._parse_float(
                        self._get_field(row, field_map, 'h', None)
                    ),
                    diameter_min_km=self._parse_float(
                        self._get_field(row, field_map, 'diameter', None)
                    ),
                    diameter_max_km=self._parse_float(
                        self._get_field(row, field_map, 'diameter_sigma', None)
                    ),
                    fullname=self._get_field(row, field_map, 'fullname', None),
                )

                # If no LD distance, compute from AU
                if approach.distance_ld == 0.0 and approach.distance_au > 0:
                    approach.distance_ld = (approach.distance_au * AU_KM) / LD_KM

                # If no diameter, estimate from H magnitude
                if approach.diameter_min_km is None and approach.h_magnitude is not None:
                    est_d = approach.estimated_diameter_from_h()
                    if est_d is not None:
                        approach.diameter_min_km = est_d * 0.5
                        approach.diameter_max_km = est_d * 2.0

                approaches.append(approach)
            except (IndexError, KeyError, ValueError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _get_field(self, row: list, field_map: dict, field_name: str, default):
        """Safely get a field value from a row."""
        idx = field_map.get(field_name)
        if idx is None or idx >= len(row):
            return default
        val = row[idx]
        return val if val is not None else default

    def _parse_datetime(self, date_str: str) -> datetime:
        """Parse CNEOS date format (YYYY-Mon-DD HH:MM or variants)."""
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
        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_upcoming_neo(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming NEO close approaches."""
    client = NEOClient()
    try:
        return await client.fetch_close_approaches(date_range_days=days)
    finally:
        await client.close()


def format_neo_report(approaches: List[CloseApproach]) -> str:
    """
    Format close approach data as a NIGHTWATCH report.

    Returns a human-readable summary suitable for voice output
    or log display.
    """
    if not approaches:
        return "neo-clear. no tracked objects approaching within 0.05 AU."

    lines = ["neo-approach-report."]
    lines.append(f"objects-tracked: {len(approaches)}")
    lines.append("")

    for i, neo in enumerate(approaches, 1):
        name = neo.fullname or neo.designation
        lines.append(f"  [{i}] {name}")
        lines.append(f"      approach: {neo.approach_date.strftime('%Y-%m-%d %H:%M')} UTC")
        lines.append(f"      distance: {neo.distance_ld:.1f} LD ({neo.distance_au:.4f} AU)")
        lines.append(f"      velocity: {neo.velocity_km_s:.1f} km/s")

        if neo.size_category != "unknown":
            lines.append(f"      size: {neo.size_category}")
            if neo.diameter_max_km is not None:
                d_meters = neo.diameter_max_km * 1000
                lines.append(f"      diameter: ~{d_meters:.0f} m")

        if neo.h_magnitude is not None:
            lines.append(f"      H-magnitude: {neo.h_magnitude:.1f}")

        threat = neo.threat_level
        if threat in ("EXTREME", "HIGH"):
            lines.append(f"      *** THREAT: {threat} ***")
        elif threat == "MODERATE":
            lines.append(f"      threat: {threat}")

        lines.append("")

    # Summary
    hazardous = [a for a in approaches if a.is_potentially_hazardous]
    extreme = [a for a in approaches if a.threat_level == "EXTREME"]

    if extreme:
        lines.append(f"ALERT: {len(extreme)} object(s) passing closer than the Moon!")
    elif hazardous:
        lines.append(f"watch: {len(hazardous)} potentially hazardous object(s)")
    else:
        lines.append("status: routine monitoring")

    return "\n".join(lines)


def generate_neo_prayer(approach: CloseApproach) -> str:
    """
    Generate a Lexicon prayer for a significant close approach.

    Used when an object warrants NIGHTWATCH attention.
    """
    lines = []
    lines.append("nightwatch-wit.")
    lines.append(f"varek: {approach.approach_date.strftime('%Y-%m-%d %H:%M')} UTC")
    lines.append(f"neo-approach: {approach.fullname or approach.designation}")
    lines.append(f"distance: {approach.distance_ld:.1f} lunar-distances")
    lines.append(f"velocity: {approach.velocity_km_s:.1f} km/s")

    if approach.size_category != "unknown":
        lines.append(f"size: {approach.size_category}")

    threat = approach.threat_level
    if threat in ("EXTREME", "HIGH"):
        lines.append(f"threat: {threat}")
        lines.append("")
        lines.append("presa-alert.")
    else:
        lines.append("")
        lines.append("presa-witness.")

    lines.append("velmu-sky.")
    lines.append("do-good-us.")
    lines.append("\U0001F70F")  # Alchemical symbol

    return "\n".join(lines)
