"""
NIGHTWATCH NEO Close Approach Client
NASA SBDB Close Approach Data API for tracking objects approaching Earth.

Hourly scanning for objects that could enter the atmosphere.
Objects that get close enough become potential fireballs.

API: https://ssd-api.jpl.nasa.gov/cad.api
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class CloseApproach:
    """A near-Earth object close approach event."""
    designation: str          # Object designation (e.g., "2024 YR4")
    orbit_id: Optional[str]   # Orbit solution ID
    jd_close: Optional[float] # Julian date of closest approach
    close_date: datetime      # Calendar date of closest approach
    dist_au: float            # Nominal close approach distance (AU)
    dist_min_au: float        # Minimum possible distance (AU)
    dist_max_au: float        # Maximum possible distance (AU)
    v_rel_km_s: float         # Relative velocity at close approach (km/s)
    v_inf_km_s: Optional[float]  # Velocity at infinity (km/s)
    h_mag: Optional[float]    # Absolute magnitude (H)
    diameter_est_m: Optional[float]  # Estimated diameter in meters
    fullname: Optional[str]   # Full name/designation

    @property
    def dist_km(self) -> float:
        """Close approach distance in km."""
        return self.dist_au * 149_597_870.7

    @property
    def dist_lunar(self) -> float:
        """Close approach distance in lunar distances (LD)."""
        return self.dist_au * 389.17  # 1 AU = ~389.17 LD

    @property
    def is_very_close(self) -> bool:
        """Check if approach is within 1 lunar distance."""
        return self.dist_lunar < 1.0

    @property
    def is_notable(self) -> bool:
        """Check if approach is notable (within 10 LD or very fast)."""
        return self.dist_lunar < 10.0 or self.v_rel_km_s > 30.0

    @property
    def threat_score(self) -> float:
        """
        Simple threat/interest score for prioritization.
        Higher = more interesting for NIGHTWATCH.

        Factors: proximity, velocity, estimated size.
        """
        proximity_score = max(0, 10.0 - self.dist_lunar) / 10.0
        velocity_score = min(1.0, self.v_rel_km_s / 50.0)
        size_score = 0.0
        if self.diameter_est_m:
            size_score = min(1.0, self.diameter_est_m / 100.0)

        return (proximity_score * 0.5) + (velocity_score * 0.2) + (size_score * 0.3)

    @property
    def size_class(self) -> str:
        """Classify object by estimated size."""
        if self.diameter_est_m is None:
            return "unknown-size"
        if self.diameter_est_m < 1:
            return "pebble"
        elif self.diameter_est_m < 10:
            return "boulder"
        elif self.diameter_est_m < 50:
            return "house-sized"
        elif self.diameter_est_m < 140:
            return "stadium-sized"
        elif self.diameter_est_m < 1000:
            return "city-threat"
        else:
            return "extinction-class"

    @property
    def coordinates_str(self) -> str:
        """Format approach info as string."""
        return (
            f"{self.designation}: {self.dist_lunar:.2f} LD, "
            f"{self.v_rel_km_s:.1f} km/s, {self.size_class}"
        )

    def to_lexicon(self) -> str:
        """Format for Lexicon prayer output."""
        lines = [
            f"neo-approach: {self.designation}",
            f"  close-date: {self.close_date.strftime('%Y-%m-%d %H:%M')}",
            f"  dist-lunar: {self.dist_lunar:.2f} LD ({self.dist_km:.0f} km)",
            f"  velocity: {self.v_rel_km_s:.1f} km/s",
            f"  size-class: {self.size_class}",
        ]
        if self.h_mag is not None:
            lines.append(f"  h-magnitude: {self.h_mag:.1f}")
        if self.is_very_close:
            lines.append("  ALERT: within-lunar-distance")
        return "\n".join(lines)


def estimate_diameter_from_h(h_mag: float, albedo: float = 0.14) -> float:
    """
    Estimate diameter in meters from absolute magnitude H.
    Uses standard formula: D = 1329 / sqrt(albedo) * 10^(-H/5) km
    Default albedo 0.14 (typical for S-type asteroids).
    """
    d_km = (1329.0 / math.sqrt(albedo)) * (10 ** (-h_mag / 5.0))
    return d_km * 1000.0  # Convert to meters


class NEOCloseApproachClient:
    """
    Async client for NASA SBDB Close Approach Data API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

    Fetches upcoming and recent close approaches of near-Earth objects.
    Designed for hourly scanning to detect new approaches.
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
        sort: str = "dist",
        limit: int = 50,
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from NASA SBDB CAD API.

        Args:
            date_min: Start of date range (default: now)
            date_max: End of date range (default: +60 days)
            dist_max: Maximum close approach distance (e.g., "10LD", "0.05AU")
            sort: Sort field (dist, date, -dist, -date)
            limit: Maximum results

        Returns:
            List of CloseApproach objects sorted by distance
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
            'diameter': 'true',  # Include diameter estimates
        }

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=30
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_approaches(data)

        except aiohttp.ClientError as e:
            logger.error(f"NEO CAD API error: {e}")
            return []

    async def fetch_recent_approaches(
        self, days_back: int = 7, dist_max: str = "10LD"
    ) -> List[CloseApproach]:
        """Fetch recent close approaches (objects that already passed)."""
        date_min = datetime.utcnow() - timedelta(days=days_back)
        date_max = datetime.utcnow()
        return await self.fetch_close_approaches(
            date_min=date_min, date_max=date_max,
            dist_max=dist_max, sort="-date"
        )

    async def fetch_upcoming_approaches(
        self, days_ahead: int = 30, dist_max: str = "10LD"
    ) -> List[CloseApproach]:
        """Fetch upcoming close approaches."""
        date_min = datetime.utcnow()
        date_max = datetime.utcnow() + timedelta(days=days_ahead)
        return await self.fetch_close_approaches(
            date_min=date_min, date_max=date_max,
            dist_max=dist_max, sort="date"
        )

    async def fetch_hourly_scan(self) -> List[CloseApproach]:
        """
        Hourly scan: check for approaches within next 7 days at very close range,
        plus next 30 days at moderate range.

        Returns combined list sorted by threat_score descending.
        """
        results = []

        # Very close approaches in next 7 days (within 5 LD)
        imminent = await self.fetch_close_approaches(
            date_min=datetime.utcnow(),
            date_max=datetime.utcnow() + timedelta(days=7),
            dist_max="5LD",
            sort="dist",
            limit=20
        )
        results.extend(imminent)

        # Moderate approaches in next 30 days (within 10 LD)
        upcoming = await self.fetch_close_approaches(
            date_min=datetime.utcnow() + timedelta(days=7),
            date_max=datetime.utcnow() + timedelta(days=30),
            dist_max="10LD",
            sort="dist",
            limit=20
        )
        # Avoid duplicates
        seen = {r.designation for r in results}
        for approach in upcoming:
            if approach.designation not in seen:
                results.append(approach)
                seen.add(approach.designation)

        # Sort by threat score descending
        results.sort(key=lambda x: x.threat_score, reverse=True)
        return results

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse API response into CloseApproach objects."""
        approaches = []

        if 'data' not in data or 'fields' not in data:
            return approaches

        fields = data['fields']
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data['data']:
            try:
                h_mag = self._parse_float(
                    row[field_map['h']] if 'h' in field_map else None
                )
                diameter = self._parse_float(
                    row[field_map.get('diameter', -1)]
                    if 'diameter' in field_map else None
                )
                # Estimate diameter from H magnitude if not provided
                if diameter is None and h_mag is not None:
                    diameter = estimate_diameter_from_h(h_mag)
                elif diameter is not None:
                    diameter = diameter * 1000.0  # API gives km, we want meters

                approach = CloseApproach(
                    designation=str(row[field_map.get('des', 0)]),
                    orbit_id=str(row[field_map['orbit_id']])
                        if 'orbit_id' in field_map else None,
                    jd_close=self._parse_float(
                        row[field_map['jd']] if 'jd' in field_map else None
                    ),
                    close_date=self._parse_datetime(
                        str(row[field_map.get('cd', 0)])
                    ),
                    dist_au=float(row[field_map.get('dist', 0)]),
                    dist_min_au=float(row[field_map.get('dist_min', 0)])
                        if 'dist_min' in field_map else float(row[field_map.get('dist', 0)]),
                    dist_max_au=float(row[field_map.get('dist_max', 0)])
                        if 'dist_max' in field_map else float(row[field_map.get('dist', 0)]),
                    v_rel_km_s=float(row[field_map.get('v_rel', 0)]),
                    v_inf_km_s=self._parse_float(
                        row[field_map['v_inf']] if 'v_inf' in field_map else None
                    ),
                    h_mag=h_mag,
                    diameter_est_m=diameter,
                    fullname=str(row[field_map['fullname']])
                        if 'fullname' in field_map else None,
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for NEO approach row: {e}")
                continue

        return approaches

    def _parse_datetime(self, date_str: str) -> datetime:
        formats = [
            '%Y-%b-%d %H:%M',
            '%Y-%m-%d %H:%M:%S',
            '%Y-%m-%d %H:%M',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        return datetime.utcnow()

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'None':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_upcoming_neo(days: int = 30) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = NEOCloseApproachClient()
    try:
        return await client.fetch_upcoming_approaches(days_ahead=days)
    finally:
        await client.close()
