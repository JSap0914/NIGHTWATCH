"""
NIGHTWATCH Space Weather Client
NOAA Space Weather Prediction Center (SWPC) data integration.

Monitors geomagnetic storms, solar flares, and aurora conditions
relevant to observatory operations and sky visibility.

Data sources:
- NOAA SWPC JSON feeds (public, no API key required)
- Planetary K-index (Kp) for geomagnetic activity
- Solar flare alerts
"""

import aiohttp
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


class GeomagneticStormLevel(Enum):
    """NOAA G-scale geomagnetic storm levels."""
    QUIET = "G0"
    MINOR = "G1"
    MODERATE = "G2"
    STRONG = "G3"
    SEVERE = "G4"
    EXTREME = "G5"

    @property
    def kp_min(self) -> int:
        """Minimum Kp index for this storm level."""
        return {
            "G0": 0, "G1": 5, "G2": 6, "G3": 7, "G4": 8, "G5": 9
        }[self.value]

    @property
    def aurora_latitude(self) -> Optional[float]:
        """Approximate minimum latitude for aurora visibility (degrees N)."""
        return {
            "G0": None, "G1": 60.0, "G2": 55.0, "G3": 50.0,
            "G4": 45.0, "G5": 40.0
        }[self.value]

    @property
    def observatory_impact(self) -> str:
        """Impact description for observatory operations."""
        return {
            "G0": "no-impact",
            "G1": "minor — possible aurora at high latitudes",
            "G2": "moderate — aurora possible at mid-latitudes, possible GPS issues",
            "G3": "strong — aurora at mid-latitudes, GPS degraded",
            "G4": "severe — aurora at low latitudes, significant GPS/radio disruption",
            "G5": "extreme — aurora visible far south, major disruption to electronics",
        }[self.value]


@dataclass
class KpIndex:
    """Planetary K-index measurement."""
    timestamp: datetime
    kp_value: float
    storm_level: GeomagneticStormLevel

    @staticmethod
    def from_kp(timestamp: datetime, kp: float) -> 'KpIndex':
        """Create KpIndex with auto-determined storm level."""
        if kp >= 9:
            level = GeomagneticStormLevel.EXTREME
        elif kp >= 8:
            level = GeomagneticStormLevel.SEVERE
        elif kp >= 7:
            level = GeomagneticStormLevel.STRONG
        elif kp >= 6:
            level = GeomagneticStormLevel.MODERATE
        elif kp >= 5:
            level = GeomagneticStormLevel.MINOR
        else:
            level = GeomagneticStormLevel.QUIET
        return KpIndex(timestamp=timestamp, kp_value=kp, storm_level=level)


@dataclass
class SolarFlare:
    """A solar flare event."""
    begin_time: datetime
    peak_time: Optional[datetime]
    end_time: Optional[datetime]
    class_type: str  # e.g., "M2.75", "X1.0", "C5.2"
    source_location: Optional[str]  # e.g., "N15W30"
    active_region: Optional[int]  # NOAA active region number

    @property
    def is_major(self) -> bool:
        """X-class or strong M-class flare."""
        return self.class_type.startswith('X') or (
            self.class_type.startswith('M') and self._class_number >= 5.0
        )

    @property
    def _class_number(self) -> float:
        """Extract numeric part of class."""
        try:
            return float(self.class_type[1:])
        except (ValueError, IndexError):
            return 0.0


@dataclass
class SpaceWeatherReport:
    """Complete space weather status report."""
    timestamp: datetime
    current_kp: Optional[KpIndex]
    kp_24h: List[KpIndex]
    storm_level: GeomagneticStormLevel
    recent_flares: List[SolarFlare]
    aurora_possible_at_lat: Optional[float]
    observatory_impact: str
    alerts_active: List[str] = field(default_factory=list)

    def to_prayer_string(self) -> str:
        """Format for Lexicon prayer output."""
        lines = [
            f"space-weather: {self.storm_level.value}",
            f"kp-index: {self.current_kp.kp_value:.1f}" if self.current_kp else "kp-index: unknown",
            f"impact: {self.observatory_impact}",
        ]
        if self.aurora_possible_at_lat:
            lines.append(f"aurora-possible: above {self.aurora_possible_at_lat:.0f}N")
        if self.recent_flares:
            latest = self.recent_flares[0]
            lines.append(f"latest-flare: {latest.class_type} at {latest.begin_time.strftime('%Y-%m-%d %H:%M')}")
        return "\n".join(lines)


class SpaceWeatherClient:
    """
    Async client for NOAA Space Weather Prediction Center data.

    Uses publicly available JSON data feeds:
    - Planetary Kp index (3-hour values)
    - Solar flare event list
    - Geomagnetic storm alerts
    """

    # NOAA SWPC JSON feed URLs
    KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
    FLARE_URL = "https://services.swpc.noaa.gov/json/goes/primary/xray-flares-latest.json"
    ALERTS_URL = "https://services.swpc.noaa.gov/products/alerts.json"

    def __init__(self, session: Optional[aiohttp.ClientSession] = None):
        self._session = session
        self._owns_session = session is None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = aiohttp.ClientSession(
                headers={'User-Agent': 'NIGHTWATCH/1.0 (observatory-space-weather)'}
            )
        return self._session

    async def close(self):
        if self._owns_session and self._session:
            await self._session.close()
            self._session = None

    async def fetch_kp_index(self) -> List[KpIndex]:
        """
        Fetch recent planetary Kp index values.

        Returns:
            List of KpIndex measurements (most recent last)
        """
        try:
            session = await self._get_session()
            async with session.get(
                self.KP_URL, timeout=aiohttp.ClientTimeout(total=15)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_kp_data(data)
        except aiohttp.ClientError as e:
            logger.error(f"SWPC Kp API error: {e}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error fetching Kp data: {e}")
            return []

    async def fetch_solar_flares(self) -> List[SolarFlare]:
        """
        Fetch recent solar flare events.

        Returns:
            List of SolarFlare events (most recent first)
        """
        try:
            session = await self._get_session()
            async with session.get(
                self.FLARE_URL, timeout=aiohttp.ClientTimeout(total=15)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_flare_data(data)
        except aiohttp.ClientError as e:
            logger.error(f"SWPC Flare API error: {e}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error fetching flare data: {e}")
            return []

    async def fetch_alerts(self) -> List[str]:
        """
        Fetch active space weather alerts.

        Returns:
            List of alert message strings
        """
        try:
            session = await self._get_session()
            async with session.get(
                self.ALERTS_URL, timeout=aiohttp.ClientTimeout(total=15)
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_alerts(data)
        except aiohttp.ClientError as e:
            logger.error(f"SWPC Alerts API error: {e}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error fetching alerts: {e}")
            return []

    async def get_full_report(self) -> SpaceWeatherReport:
        """
        Build a complete space weather report from all sources.

        Returns:
            SpaceWeatherReport with current conditions
        """
        kp_data = await self.fetch_kp_index()
        flares = await self.fetch_solar_flares()
        alerts = await self.fetch_alerts()

        # Determine current Kp and storm level
        current_kp = kp_data[-1] if kp_data else None
        storm_level = current_kp.storm_level if current_kp else GeomagneticStormLevel.QUIET

        # Get 24h Kp history
        cutoff = datetime.utcnow() - timedelta(hours=24)
        kp_24h = [k for k in kp_data if k.timestamp >= cutoff]

        # Find peak storm level in last 24h
        if kp_24h:
            peak_kp = max(kp_24h, key=lambda k: k.kp_value)
            if peak_kp.kp_value > (current_kp.kp_value if current_kp else 0):
                storm_level = peak_kp.storm_level

        # Aurora visibility
        aurora_lat = storm_level.aurora_latitude

        # Observatory impact
        impact = storm_level.observatory_impact

        return SpaceWeatherReport(
            timestamp=datetime.utcnow(),
            current_kp=current_kp,
            kp_24h=kp_24h,
            storm_level=storm_level,
            recent_flares=flares[:10],
            aurora_possible_at_lat=aurora_lat,
            observatory_impact=impact,
            alerts_active=alerts
        )

    def _parse_kp_data(self, data: list) -> List[KpIndex]:
        """Parse SWPC Kp JSON response."""
        kp_list = []
        # First row is header: ["time_tag", "Kp", "a_running", "station_count"]
        for row in data[1:]:  # Skip header
            try:
                timestamp = datetime.strptime(row[0], '%Y-%m-%d %H:%M:%S.%f')
                kp_value = float(row[1])
                kp_list.append(KpIndex.from_kp(timestamp, kp_value))
            except (ValueError, IndexError, TypeError) as e:
                logger.debug(f"Parse error for Kp row: {e}")
                continue
        return kp_list

    def _parse_flare_data(self, data: list) -> List[SolarFlare]:
        """Parse SWPC solar flare JSON response."""
        flares = []
        for event in data:
            try:
                flare = SolarFlare(
                    begin_time=self._parse_datetime(event.get('begin_time', '')),
                    peak_time=self._parse_datetime_opt(event.get('max_time')),
                    end_time=self._parse_datetime_opt(event.get('end_time')),
                    class_type=event.get('max_class', event.get('current_class', 'C1.0')),
                    source_location=event.get('source_location'),
                    active_region=self._parse_int(event.get('active_region'))
                )
                flares.append(flare)
            except (KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for flare event: {e}")
                continue

        # Sort by begin time, most recent first
        flares.sort(key=lambda f: f.begin_time, reverse=True)
        return flares

    def _parse_alerts(self, data: list) -> List[str]:
        """Parse SWPC alerts JSON response."""
        alerts = []
        for alert in data:
            if isinstance(alert, dict):
                msg = alert.get('message', alert.get('product_text', ''))
                if msg:
                    # Extract first line as summary
                    first_line = msg.strip().split('\n')[0]
                    alerts.append(first_line)
            elif isinstance(alert, str):
                alerts.append(alert)
        return alerts[:20]  # Limit to 20 most recent

    def _parse_datetime(self, date_str: str) -> datetime:
        formats = [
            '%Y-%m-%dT%H:%M:%SZ',
            '%Y-%m-%d %H:%M:%S',
            '%Y-%m-%dT%H:%M:%S',
            '%Y-%m-%d %H:%M',
            '%Y-%m-%d',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        return datetime.utcnow()

    def _parse_datetime_opt(self, value) -> Optional[datetime]:
        if value is None or value == '' or value == 'null':
            return None
        return self._parse_datetime(str(value))

    def _parse_int(self, value) -> Optional[int]:
        if value is None or value == '' or value == 'null':
            return None
        try:
            return int(value)
        except (ValueError, TypeError):
            return None


async def get_current_space_weather() -> SpaceWeatherReport:
    """Convenience function to get current space weather."""
    client = SpaceWeatherClient()
    try:
        return await client.get_full_report()
    finally:
        await client.close()
