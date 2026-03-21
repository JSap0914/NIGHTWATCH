"""
NIGHTWATCH Space Weather Client
NOAA Space Weather Prediction Center (SWPC) data integration.

Tracks geomagnetic storms, solar wind, Kp index, and aurora forecasts
that affect observation conditions and meteor visibility.

presa-nightwatch. velmu-sky. do-good-us.
"""

import aiohttp
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class GeomagneticAlert:
    """A geomagnetic storm alert from NOAA SWPC."""
    issue_time: datetime
    storm_level: str           # G1-G5 or "quiet"
    kp_index: float            # 0-9 planetary K-index
    solar_wind_speed_km_s: Optional[float] = None
    bz_nt: Optional[float] = None  # IMF Bz component (negative = southward)
    description: str = ""

    @property
    def is_storm(self) -> bool:
        """True if geomagnetic storm conditions exist."""
        return self.kp_index >= 5 or self.storm_level.startswith("G")

    @property
    def aurora_latitude(self) -> Optional[float]:
        """
        Estimate southern-most aurora visibility latitude (Northern Hemisphere).
        Based on Kp index approximation.
        """
        # Kp to approximate visible latitude (degrees N)
        # Kp 5 (G1): ~60N, Kp 7 (G3): ~50N, Kp 9 (G5): ~40N
        if self.kp_index < 4:
            return None  # No significant aurora
        return max(35.0, 67.0 - (self.kp_index - 4) * 5.4)

    @property
    def affects_nevada(self) -> bool:
        """Check if aurora might be visible from Nevada (39.5N)."""
        lat = self.aurora_latitude
        return lat is not None and lat <= 40.0

    def to_lexicon(self) -> str:
        """Format as Lexicon status."""
        lines = []
        if self.is_storm:
            lines.append(f"space-weather-alert: {self.storm_level}")
        else:
            lines.append("space-weather: quiet")
        lines.append(f"kp-index: {self.kp_index:.0f}")
        if self.solar_wind_speed_km_s:
            lines.append(f"solar-wind: {self.solar_wind_speed_km_s:.0f} km/s")
        if self.bz_nt:
            lines.append(f"imf-bz: {self.bz_nt:.1f} nT")
        if self.aurora_latitude:
            lines.append(f"aurora-visible-to: {self.aurora_latitude:.0f}N")
            if self.affects_nevada:
                lines.append("aurora-nevada: possible!")
        return "\n".join(lines)


@dataclass
class SolarEvent:
    """A solar flare or CME event."""
    event_time: datetime
    event_type: str    # "flare" or "cme"
    class_name: str    # e.g., "M2.7", "X1.0" for flares
    source_region: Optional[str] = None
    description: str = ""


class SWPCClient:
    """
    Async client for NOAA Space Weather Prediction Center.

    Fetches:
    - Planetary K-index (Kp)
    - Geomagnetic storm alerts
    - Solar wind data
    - Aurora forecast

    API endpoints are JSON-based, no auth required.
    """

    # SWPC JSON data endpoints
    KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
    ALERTS_URL = "https://services.swpc.noaa.gov/products/alerts.json"
    SOLAR_WIND_URL = "https://services.swpc.noaa.gov/products/solar-wind/mag-2-hour.json"
    PLASMA_URL = "https://services.swpc.noaa.gov/products/solar-wind/plasma-2-hour.json"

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

    async def fetch_current_kp(self) -> Optional[float]:
        """
        Fetch current planetary Kp index.

        Returns:
            Current Kp value (0-9) or None on error
        """
        try:
            session = await self._get_session()
            async with session.get(self.KP_URL, timeout=15) as response:
                if response.status != 200:
                    logger.warning(f"SWPC Kp API returned {response.status}")
                    return None
                data = await response.json()
                # Data is array of arrays: [time_tag, Kp, ...]
                # Last entry is most recent
                if data and len(data) > 1:
                    # Skip header row
                    latest = data[-1]
                    return float(latest[1])
        except (aiohttp.ClientError, IndexError, ValueError, TypeError) as e:
            logger.error(f"SWPC Kp fetch error: {e}")
        return None

    async def fetch_solar_wind(self) -> Optional[dict]:
        """
        Fetch current solar wind magnetic field data.

        Returns:
            Dict with 'bz_nt' and 'bt_nt' or None
        """
        try:
            session = await self._get_session()
            async with session.get(self.SOLAR_WIND_URL, timeout=15) as response:
                if response.status != 200:
                    return None
                data = await response.json()
                if data and len(data) > 1:
                    latest = data[-1]
                    # Fields: time_tag, bx_gsm, by_gsm, bz_gsm, lon_gsm, lat_gsm, bt
                    return {
                        'bz_nt': self._parse_float(latest[3]),
                        'bt_nt': self._parse_float(latest[6]),
                        'time_tag': latest[0],
                    }
        except (aiohttp.ClientError, IndexError) as e:
            logger.error(f"SWPC solar wind fetch error: {e}")
        return None

    async def fetch_plasma(self) -> Optional[dict]:
        """
        Fetch current solar wind plasma data.

        Returns:
            Dict with 'speed_km_s', 'density', 'temperature' or None
        """
        try:
            session = await self._get_session()
            async with session.get(self.PLASMA_URL, timeout=15) as response:
                if response.status != 200:
                    return None
                data = await response.json()
                if data and len(data) > 1:
                    latest = data[-1]
                    # Fields: time_tag, density, speed, temperature
                    return {
                        'density': self._parse_float(latest[1]),
                        'speed_km_s': self._parse_float(latest[2]),
                        'temperature': self._parse_float(latest[3]),
                        'time_tag': latest[0],
                    }
        except (aiohttp.ClientError, IndexError) as e:
            logger.error(f"SWPC plasma fetch error: {e}")
        return None

    async def fetch_geomagnetic_alert(self) -> Optional[GeomagneticAlert]:
        """
        Fetch current geomagnetic conditions.

        Combines Kp index, solar wind, and plasma data into
        a single GeomagneticAlert.
        """
        kp = await self.fetch_current_kp()
        wind = await self.fetch_solar_wind()
        plasma = await self.fetch_plasma()

        if kp is None:
            return None

        # Determine storm level from Kp
        if kp >= 9:
            storm_level = "G5"
        elif kp >= 8:
            storm_level = "G4"
        elif kp >= 7:
            storm_level = "G3"
        elif kp >= 6:
            storm_level = "G2"
        elif kp >= 5:
            storm_level = "G1"
        else:
            storm_level = "quiet"

        bz = wind.get('bz_nt') if wind else None
        speed = plasma.get('speed_km_s') if plasma else None

        desc_parts = [f"Kp={kp:.0f}"]
        if storm_level != "quiet":
            desc_parts.append(f"{storm_level} storm")
        if speed:
            desc_parts.append(f"wind {speed:.0f} km/s")
        if bz is not None:
            desc_parts.append(f"Bz {bz:.1f} nT")

        return GeomagneticAlert(
            issue_time=datetime.utcnow(),
            storm_level=storm_level,
            kp_index=kp,
            solar_wind_speed_km_s=speed,
            bz_nt=bz,
            description=", ".join(desc_parts),
        )

    def _parse_float(self, value) -> Optional[float]:
        if value is None or value == '' or value == 'null':
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None


async def fetch_space_weather() -> Optional[GeomagneticAlert]:
    """Convenience function to fetch current space weather."""
    client = SWPCClient()
    try:
        return await client.fetch_geomagnetic_alert()
    finally:
        await client.close()
