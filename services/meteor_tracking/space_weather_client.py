"""
NIGHTWATCH Space Weather Client
NOAA SWPC (Space Weather Prediction Center) API integration.

Tracks solar flares, geomagnetic storms, radiation storms, and
aurora conditions that affect observing and detector sensitivity.
"""

import aiohttp
import logging
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.SpaceWeather")


class GeomagneticScale(IntEnum):
    """NOAA G-scale for geomagnetic storms."""
    G0 = 0  # Quiet
    G1 = 1  # Minor
    G2 = 2  # Moderate
    G3 = 3  # Strong
    G4 = 4  # Severe
    G5 = 5  # Extreme


class SolarRadiationScale(IntEnum):
    """NOAA S-scale for solar radiation storms."""
    S0 = 0  # None
    S1 = 1  # Minor
    S2 = 2  # Moderate
    S3 = 3  # Strong
    S4 = 4  # Severe
    S5 = 5  # Extreme


class RadioBlackoutScale(IntEnum):
    """NOAA R-scale for radio blackouts."""
    R0 = 0  # None
    R1 = 1  # Minor
    R2 = 2  # Moderate
    R3 = 3  # Strong
    R4 = 4  # Severe
    R5 = 5  # Extreme


@dataclass
class SpaceWeatherAlert:
    """A NOAA SWPC space weather alert."""
    issue_datetime: datetime
    product_id: str
    message: str

    # Parsed scale values (None if not applicable to this alert type)
    g_scale: Optional[GeomagneticScale] = None
    s_scale: Optional[SolarRadiationScale] = None
    r_scale: Optional[RadioBlackoutScale] = None

    # Kp index (0-9, measures geomagnetic activity)
    kp_index: Optional[int] = None

    @property
    def alert_id(self) -> str:
        """Unique identifier for this alert."""
        return f"swpc_{self.product_id}_{self.issue_datetime.strftime('%Y%m%d%H%M')}"

    @property
    def max_scale(self) -> int:
        """Maximum scale value across all categories."""
        values = []
        if self.g_scale is not None:
            values.append(int(self.g_scale))
        if self.s_scale is not None:
            values.append(int(self.s_scale))
        if self.r_scale is not None:
            values.append(int(self.r_scale))
        return max(values) if values else 0

    @property
    def severity(self) -> str:
        """Human-readable severity."""
        scale = self.max_scale
        if scale >= 4:
            return "SEVERE"
        elif scale >= 3:
            return "STRONG"
        elif scale >= 2:
            return "MODERATE"
        elif scale >= 1:
            return "MINOR"
        return "QUIET"

    @property
    def affects_observing(self) -> bool:
        """Whether this event affects observatory operations."""
        # Geomagnetic storms G3+ can cause aurora visible from Nevada
        if self.g_scale and self.g_scale >= GeomagneticScale.G3:
            return True
        # Solar radiation S2+ affects CCD sensors
        if self.s_scale and self.s_scale >= SolarRadiationScale.S2:
            return True
        # High Kp means aurora possible at mid-latitudes
        if self.kp_index and self.kp_index >= 7:
            return True
        return False

    @property
    def aurora_possible(self) -> bool:
        """Whether aurora might be visible from mid-latitudes (~39N)."""
        if self.g_scale and self.g_scale >= GeomagneticScale.G3:
            return True
        if self.kp_index and self.kp_index >= 7:
            return True
        return False

    def to_prayer_string(self) -> str:
        """Format for Lexicon prayer output."""
        parts = [f"space-weather: {self.severity}"]
        if self.g_scale and self.g_scale > GeomagneticScale.G0:
            parts.append(f"geomagnetic: G{int(self.g_scale)}")
        if self.s_scale and self.s_scale > SolarRadiationScale.S0:
            parts.append(f"solar-radiation: S{int(self.s_scale)}")
        if self.r_scale and self.r_scale > RadioBlackoutScale.R0:
            parts.append(f"radio-blackout: R{int(self.r_scale)}")
        if self.kp_index is not None:
            parts.append(f"kp: {self.kp_index}")
        if self.aurora_possible:
            parts.append("aurora-possible")
        return " | ".join(parts)


@dataclass
class SpaceWeatherSummary:
    """Summary of current space weather conditions."""
    alerts: List[SpaceWeatherAlert]
    current_kp: Optional[int] = None
    max_g_scale: GeomagneticScale = GeomagneticScale.G0
    max_s_scale: SolarRadiationScale = SolarRadiationScale.S0
    max_r_scale: RadioBlackoutScale = RadioBlackoutScale.R0
    fetch_time: Optional[datetime] = None

    @property
    def is_quiet(self) -> bool:
        return (
            self.max_g_scale == GeomagneticScale.G0
            and self.max_s_scale == SolarRadiationScale.S0
            and self.max_r_scale == RadioBlackoutScale.R0
        )

    @property
    def overall_severity(self) -> str:
        """Overall space weather severity."""
        max_val = max(
            int(self.max_g_scale),
            int(self.max_s_scale),
            int(self.max_r_scale),
        )
        if max_val >= 4:
            return "SEVERE"
        elif max_val >= 3:
            return "STRONG"
        elif max_val >= 2:
            return "MODERATE"
        elif max_val >= 1:
            return "MINOR"
        return "QUIET"

    @property
    def observing_impact(self) -> str:
        """Impact assessment for observatory operations."""
        if any(a.affects_observing for a in self.alerts):
            impacts = []
            if self.max_g_scale >= GeomagneticScale.G3:
                impacts.append("aurora interference possible")
            if self.max_s_scale >= SolarRadiationScale.S2:
                impacts.append("CCD hot pixels elevated")
            if self.current_kp and self.current_kp >= 7:
                impacts.append(f"Kp={self.current_kp} geomagnetic storm")
            return "; ".join(impacts) if impacts else "minor effects"
        return "no significant impact"


class NOAASpaceWeatherClient:
    """
    Async client for NOAA Space Weather Prediction Center APIs.

    Data sources:
    - Alerts: https://services.swpc.noaa.gov/products/alerts.json
    - Kp index: https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json
    - Solar wind: https://services.swpc.noaa.gov/products/solar-wind/

    All endpoints are public, no API key required.
    """

    ALERTS_URL = "https://services.swpc.noaa.gov/products/alerts.json"
    KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"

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

    async def fetch_alerts(self) -> List[SpaceWeatherAlert]:
        """
        Fetch current space weather alerts from NOAA SWPC.

        Returns:
            List of SpaceWeatherAlert objects
        """
        try:
            session = await self._get_session()
            async with session.get(
                self.ALERTS_URL,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_alerts(data)

        except aiohttp.ClientError as e:
            logger.error(f"NOAA SWPC alerts error: {e}")
            return []

    async def fetch_kp_index(self) -> Optional[int]:
        """
        Fetch current planetary Kp index.

        The Kp index ranges from 0 (quiet) to 9 (extreme storm).
        Values >= 5 indicate geomagnetic storm conditions.
        Values >= 7 mean aurora possibly visible at 39N latitude.

        Returns:
            Current Kp index (0-9), or None on error
        """
        try:
            session = await self._get_session()
            async with session.get(
                self.KP_URL,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return self._parse_kp_index(data)

        except aiohttp.ClientError as e:
            logger.error(f"NOAA Kp index error: {e}")
            return None

    async def fetch_summary(self) -> SpaceWeatherSummary:
        """
        Fetch complete space weather summary (alerts + Kp index).

        Returns:
            SpaceWeatherSummary with all current conditions
        """
        # Fetch alerts and Kp in parallel would be ideal,
        # but sequential is simpler and these are fast endpoints
        alerts = await self.fetch_alerts()
        kp = await self.fetch_kp_index()

        # Calculate max scales
        max_g = GeomagneticScale.G0
        max_s = SolarRadiationScale.S0
        max_r = RadioBlackoutScale.R0

        for alert in alerts:
            if alert.g_scale and alert.g_scale > max_g:
                max_g = alert.g_scale
            if alert.s_scale and alert.s_scale > max_s:
                max_s = alert.s_scale
            if alert.r_scale and alert.r_scale > max_r:
                max_r = alert.r_scale

        return SpaceWeatherSummary(
            alerts=alerts,
            current_kp=kp,
            max_g_scale=max_g,
            max_s_scale=max_s,
            max_r_scale=max_r,
            fetch_time=datetime.utcnow(),
        )

    def _parse_alerts(self, data: list) -> List[SpaceWeatherAlert]:
        """Parse NOAA SWPC alerts JSON."""
        alerts = []

        for item in data:
            try:
                message = item.get('message', '')
                product_id = item.get('product_id', 'unknown')

                issue_dt = self._parse_swpc_datetime(
                    item.get('issue_datetime', '')
                )

                # Parse G/S/R scales from message content
                g_scale = self._extract_g_scale(message)
                s_scale = self._extract_s_scale(message)
                r_scale = self._extract_r_scale(message)
                kp = self._extract_kp(message)

                alert = SpaceWeatherAlert(
                    issue_datetime=issue_dt,
                    product_id=product_id,
                    message=message,
                    g_scale=g_scale,
                    s_scale=s_scale,
                    r_scale=r_scale,
                    kp_index=kp,
                )
                alerts.append(alert)
            except (KeyError, ValueError, TypeError) as e:
                logger.debug(f"Parse error for SWPC alert: {e}")
                continue

        return alerts

    def _parse_kp_index(self, data: list) -> Optional[int]:
        """Parse Kp index from NOAA JSON (last entry is most recent)."""
        if not data or len(data) < 2:
            return None

        # Data format: [[header], [time_tag, kp, kp_flag], ...]
        # Last entry is most recent
        try:
            last_entry = data[-1]
            # Kp value is typically at index 1
            kp_value = last_entry[1] if len(last_entry) > 1 else None
            if kp_value is not None:
                return int(float(kp_value))
        except (IndexError, ValueError, TypeError):
            pass

        return None

    @staticmethod
    def _parse_swpc_datetime(dt_str: str) -> datetime:
        """Parse SWPC datetime format."""
        formats = [
            '%Y-%m-%d %H:%M:%S.%f',
            '%Y-%m-%d %H:%M:%S',
            '%Y-%m-%dT%H:%M:%S',
            '%Y-%m-%d %H:%M',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(dt_str.strip(), fmt)
            except ValueError:
                continue
        return datetime.utcnow()

    @staticmethod
    def _extract_g_scale(message: str) -> Optional[GeomagneticScale]:
        """Extract geomagnetic storm scale from alert message."""
        import re
        match = re.search(r'G([0-5])', message)
        if match:
            return GeomagneticScale(int(match.group(1)))
        # Check for "Geomagnetic Storm" keywords
        if 'geomagnetic' in message.lower() and 'storm' in message.lower():
            if 'extreme' in message.lower():
                return GeomagneticScale.G5
            elif 'severe' in message.lower():
                return GeomagneticScale.G4
            elif 'strong' in message.lower():
                return GeomagneticScale.G3
        return None

    @staticmethod
    def _extract_s_scale(message: str) -> Optional[SolarRadiationScale]:
        """Extract solar radiation storm scale from alert message."""
        import re
        match = re.search(r'S([0-5])', message)
        if match:
            return SolarRadiationScale(int(match.group(1)))
        return None

    @staticmethod
    def _extract_r_scale(message: str) -> Optional[RadioBlackoutScale]:
        """Extract radio blackout scale from alert message."""
        import re
        match = re.search(r'R([0-5])', message)
        if match:
            return RadioBlackoutScale(int(match.group(1)))
        return None

    @staticmethod
    def _extract_kp(message: str) -> Optional[int]:
        """Extract Kp index from alert message."""
        import re
        match = re.search(r'Kp\s*(?:=|:)?\s*(\d)', message, re.IGNORECASE)
        if match:
            return int(match.group(1))
        return None


async def fetch_space_weather() -> SpaceWeatherSummary:
    """Convenience function to fetch current space weather conditions."""
    client = NOAASpaceWeatherClient()
    try:
        return await client.fetch_summary()
    finally:
        await client.close()
