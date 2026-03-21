"""
NIGHTWATCH Near-Earth Object (NEO) Close Approach Client
NASA CNEOS Close Approach Data (CAD) API and NEO Feed integration.

Tracks asteroids and comets making close approaches to Earth.
Complements fireball_client.py which tracks atmospheric entries.

API Documentation:
    CAD: https://ssd-api.jpl.nasa.gov/doc/cad.html
    NEO Feed: https://api.nasa.gov/neo/
"""

import aiohttp
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking.NEO")

# Earth-Moon distance in AU for context
LUNAR_DISTANCE_AU = 0.00257


@dataclass
class CloseApproach:
    """A near-Earth object close approach event from NASA CAD API."""
    designation: str
    orbit_id: Optional[str]
    jd_close: Optional[float]  # Julian date of close approach
    approach_date: datetime
    distance_au: float  # Distance in AU
    distance_ld: float  # Distance in Lunar Distances
    velocity_km_s: float  # Relative velocity
    velocity_km_h: float  # Relative velocity in km/h
    h_magnitude: Optional[float]  # Absolute magnitude (brightness/size indicator)
    diameter_min_m: Optional[float]  # Estimated minimum diameter in meters
    diameter_max_m: Optional[float]  # Estimated maximum diameter in meters
    body: str  # "Earth" for our purposes
    fullname: Optional[str]  # Full object name

    @property
    def distance_km(self) -> float:
        """Distance in kilometers."""
        return self.distance_au * 149_597_870.7

    @property
    def is_potentially_hazardous(self) -> bool:
        """Check if this qualifies as potentially hazardous.

        PHA criteria: H < 22 (large enough) and MOID <= 0.05 AU.
        """
        if self.h_magnitude is not None and self.h_magnitude < 22:
            return self.distance_au <= 0.05
        return False

    @property
    def threat_level(self) -> str:
        """Assess approach threat level for NIGHTWATCH alerts."""
        if self.distance_ld < 1.0:
            return "CLOSE"  # Closer than the Moon
        elif self.distance_ld < 5.0:
            return "NEAR"
        elif self.distance_ld < 20.0:
            return "MODERATE"
        else:
            return "DISTANT"

    @property
    def size_category(self) -> str:
        """Categorize object by estimated size."""
        if self.diameter_max_m is None:
            if self.h_magnitude is not None:
                # Estimate from absolute magnitude
                d_est = 1329 * (10 ** (-self.h_magnitude / 5)) * 1000  # meters
                if d_est > 1000:
                    return "large (>1km)"
                elif d_est > 140:
                    return "significant (>140m)"
                elif d_est > 25:
                    return "notable (>25m)"
                else:
                    return "small (<25m)"
            return "unknown"

        d = self.diameter_max_m
        if d > 1000:
            return "large (>1km)"
        elif d > 140:
            return "significant (>140m)"
        elif d > 25:
            return "notable (>25m)"
        else:
            return "small (<25m)"

    @property
    def coordinates_str(self) -> str:
        """Format approach info for Lexicon prayer output."""
        return (
            f"{self.designation} at {self.distance_ld:.1f}LD "
            f"({self.distance_km:.0f}km), {self.velocity_km_s:.1f}km/s"
        )

    @property
    def approach_id(self) -> str:
        """Generate unique ID for this approach."""
        date_str = self.approach_date.strftime("%Y%m%d")
        return f"neo_{date_str}_{self.designation}"


@dataclass
class NEOFeedObject:
    """A near-Earth object from NASA NEO Feed API."""
    neo_id: str
    name: str
    absolute_magnitude_h: float
    estimated_diameter_min_m: float
    estimated_diameter_max_m: float
    is_potentially_hazardous: bool
    close_approach_date: datetime
    miss_distance_km: float
    miss_distance_ld: float
    relative_velocity_km_s: float
    orbiting_body: str

    @property
    def approach_id(self) -> str:
        date_str = self.close_approach_date.strftime("%Y%m%d")
        return f"neofeed_{date_str}_{self.neo_id}"


class CADClient:
    """
    Async client for NASA CNEOS Close Approach Data (CAD) API.

    API Documentation: https://ssd-api.jpl.nasa.gov/doc/cad.html

    The CAD API provides data on past and future close approaches
    of NEOs (asteroids and comets) to Earth and other solar system bodies.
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
        dist_max: float = 0.05,  # AU - default to PHA distance
        dist_max_unit: str = "AU",
        min_h: Optional[float] = None,
        sort: str = "dist",
        limit: int = 50,
        body: str = "Earth",
    ) -> List[CloseApproach]:
        """
        Fetch close approach data from NASA CAD API.

        Args:
            date_min: Start of date range (default: today)
            date_max: End of date range (default: +60 days)
            dist_max: Maximum approach distance
            dist_max_unit: Distance unit (AU, LD, km)
            min_h: Minimum absolute magnitude (filter small objects)
            sort: Sort field (dist, date, -dist, -date)
            limit: Maximum results
            body: Body to check approaches for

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
            "dist-max": f"{dist_max}{dist_max_unit}",
            "sort": sort,
            "limit": limit,
            "body": body,
        }

        if min_h is not None:
            params["h-max"] = min_h  # CAD API uses h-max for filtering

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

    async def fetch_today_approaches(
        self, lookahead_days: int = 7
    ) -> List[CloseApproach]:
        """Fetch close approaches for the next N days."""
        return await self.fetch_close_approaches(
            date_min=datetime.utcnow(),
            date_max=datetime.utcnow() + timedelta(days=lookahead_days),
            dist_max=0.05,
        )

    async def fetch_close_flybys(
        self, max_lunar_distances: float = 10.0, days: int = 30
    ) -> List[CloseApproach]:
        """Fetch objects passing closer than N lunar distances."""
        max_au = max_lunar_distances * LUNAR_DISTANCE_AU
        return await self.fetch_close_approaches(
            date_min=datetime.utcnow(),
            date_max=datetime.utcnow() + timedelta(days=days),
            dist_max=max_au,
            sort="dist",
        )

    async def fetch_recent_approaches(self, days: int = 7) -> List[CloseApproach]:
        """Fetch close approaches from the recent past."""
        return await self.fetch_close_approaches(
            date_min=datetime.utcnow() - timedelta(days=days),
            date_max=datetime.utcnow(),
            dist_max=0.05,
            sort="-date",
        )

    def _parse_approaches(self, data: dict) -> List[CloseApproach]:
        """Parse CAD API response into CloseApproach objects."""
        approaches = []

        if "data" not in data or "fields" not in data:
            logger.debug(f"CAD API returned no data. Count: {data.get('count', 0)}")
            return approaches

        fields = data["fields"]
        field_map = {field: idx for idx, field in enumerate(fields)}

        for row in data["data"]:
            try:
                # Parse distance
                dist_str = self._get_field(row, field_map, "dist")
                dist_au = float(dist_str) if dist_str else 1.0

                # Parse velocity
                v_rel = self._get_field(row, field_map, "v_rel")
                velocity_km_s = float(v_rel) if v_rel else 0.0

                # Parse absolute magnitude
                h_str = self._get_field(row, field_map, "h")
                h_mag = float(h_str) if h_str else None

                # Parse diameter estimates (if available)
                dmin = self._parse_float(
                    self._get_field(row, field_map, "diameter")
                )
                dmax = self._parse_float(
                    self._get_field(row, field_map, "diameter_sigma")
                )

                # Estimate diameter from H magnitude if not directly provided
                if dmin is None and h_mag is not None:
                    # D = 1329 / sqrt(albedo) * 10^(-H/5) km
                    # Assume albedo = 0.14 (average)
                    d_km = 1329 / math.sqrt(0.14) * (10 ** (-h_mag / 5))
                    dmin = d_km * 1000 * 0.5  # meters, conservative
                    dmax = d_km * 1000 * 2.0  # meters, generous

                # Parse close approach date
                cd_str = self._get_field(row, field_map, "cd")
                approach_date = self._parse_cad_datetime(cd_str)

                # Parse JD
                jd_str = self._get_field(row, field_map, "jd")
                jd = float(jd_str) if jd_str else None

                approach = CloseApproach(
                    designation=self._get_field(row, field_map, "des") or "Unknown",
                    orbit_id=self._get_field(row, field_map, "orbit_id"),
                    jd_close=jd,
                    approach_date=approach_date,
                    distance_au=dist_au,
                    distance_ld=dist_au / LUNAR_DISTANCE_AU,
                    velocity_km_s=velocity_km_s,
                    velocity_km_h=velocity_km_s * 3600,
                    h_magnitude=h_mag,
                    diameter_min_m=dmin,
                    diameter_max_m=dmax,
                    body=self._get_field(row, field_map, "body") or "Earth",
                    fullname=self._get_field(row, field_map, "fullname"),
                )
                approaches.append(approach)
            except (IndexError, KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for CAD row: {e}")
                continue

        return approaches

    def _get_field(self, row: list, field_map: dict, field: str) -> Optional[str]:
        """Safely get a field value from a row."""
        idx = field_map.get(field)
        if idx is not None and idx < len(row):
            val = row[idx]
            return str(val) if val is not None else None
        return None

    def _parse_float(self, value: Optional[str]) -> Optional[float]:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _parse_cad_datetime(self, date_str: Optional[str]) -> datetime:
        """Parse CAD API datetime format (YYYY-Mon-DD HH:MM or similar)."""
        if not date_str:
            return datetime.utcnow()

        formats = [
            "%Y-%b-%d %H:%M",  # 2026-Mar-21 14:30
            "%Y-%m-%d %H:%M",
            "%Y-%b-%d",
            "%Y-%m-%d",
            "%Y-%m-%d %H:%M:%S",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue

        logger.debug(f"Could not parse CAD date: {date_str}")
        return datetime.utcnow()


class NEOFeedClient:
    """
    Async client for NASA NEO Feed API.

    API Documentation: https://api.nasa.gov/neo/
    Requires API key (DEMO_KEY for testing, register for production).
    """

    BASE_URL = "https://api.nasa.gov/neo/rest/v1/feed"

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

    async def fetch_feed(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[NEOFeedObject]:
        """
        Fetch NEO feed for a date range (max 7 days).

        Args:
            start_date: Start date (default: today)
            end_date: End date (default: today + 7 days, max 7 day span)

        Returns:
            List of NEOFeedObject sorted by miss distance
        """
        if start_date is None:
            start_date = datetime.utcnow()
        if end_date is None:
            end_date = start_date + timedelta(days=7)

        # API limits to 7-day window
        if (end_date - start_date).days > 7:
            end_date = start_date + timedelta(days=7)

        params = {
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
            "api_key": self.api_key,
        }

        try:
            session = await self._get_session()
            async with session.get(
                self.BASE_URL, params=params, timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_feed(data)

        except aiohttp.ClientError as e:
            logger.error(f"NEO Feed API error: {e}")
            return []

    def _parse_feed(self, data: dict) -> List[NEOFeedObject]:
        """Parse NEO Feed API response."""
        objects = []
        neo_objects = data.get("near_earth_objects", {})

        for date_str, date_neos in neo_objects.items():
            for neo in date_neos:
                try:
                    # Get diameter estimate (prefer meters)
                    diameter = neo.get("estimated_diameter", {})
                    meters = diameter.get("meters", {})
                    dmin = meters.get("estimated_diameter_min", 0)
                    dmax = meters.get("estimated_diameter_max", 0)

                    # Process each close approach
                    for ca in neo.get("close_approach_data", []):
                        miss = ca.get("miss_distance", {})
                        velocity = ca.get("relative_velocity", {})

                        obj = NEOFeedObject(
                            neo_id=neo.get("id", ""),
                            name=neo.get("name", "Unknown"),
                            absolute_magnitude_h=float(
                                neo.get("absolute_magnitude_h", 99)
                            ),
                            estimated_diameter_min_m=dmin,
                            estimated_diameter_max_m=dmax,
                            is_potentially_hazardous=neo.get(
                                "is_potentially_hazardous_asteroid", False
                            ),
                            close_approach_date=self._parse_date(
                                ca.get("close_approach_date_full", date_str)
                            ),
                            miss_distance_km=float(
                                miss.get("kilometers", 0)
                            ),
                            miss_distance_ld=float(miss.get("lunar", 0)),
                            relative_velocity_km_s=float(
                                velocity.get("kilometers_per_second", 0)
                            ),
                            orbiting_body=ca.get("orbiting_body", "Earth"),
                        )
                        objects.append(obj)
                except (KeyError, ValueError, TypeError) as e:
                    logger.debug(f"Parse error for NEO feed object: {e}")
                    continue

        # Sort by miss distance
        objects.sort(key=lambda o: o.miss_distance_km)
        return objects

    def _parse_date(self, date_str: str) -> datetime:
        formats = [
            "%Y-%b-%d %H:%M",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        return datetime.utcnow()


async def fetch_upcoming_approaches(days: int = 7) -> List[CloseApproach]:
    """Convenience function to fetch upcoming close approaches."""
    client = CADClient()
    try:
        return await client.fetch_today_approaches(lookahead_days=days)
    finally:
        await client.close()
