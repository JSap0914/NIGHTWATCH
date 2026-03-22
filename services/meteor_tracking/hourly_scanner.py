"""
NIGHTWATCH Hourly Event Scanner
Automated scanning of federal event sources for meteor, fireball,
atmospheric entry, and near-Earth object events.

Scans follow the NIGHTWATCH coordinate pattern:
    Starting Coords → Hopi Circles → Home Bases → New Days

Sources:
    - NASA CNEOS Fireball Database
    - AMS (American Meteor Society) Fireball Reports
    - NASA NEO Close Approach API (SBDB/CAD)
    - NOAA SWPC Space Weather Alerts
"""

import asyncio
import json
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .hopi_circles import haversine_miles, generate_hopi_circles, SearchPattern
from .neo_client import NEOClient, CloseApproach
from .shower_calendar import ShowerCalendar

logger = logging.getLogger("NIGHTWATCH.HourlyScanner")


# =============================================================================
# Data Types
# =============================================================================


class EventSource(Enum):
    """Source of an event detection."""
    CNEOS = "cneos"
    AMS = "ams"
    NEO_CAD = "neo_cad"
    SWPC = "swpc"
    MANUAL = "manual"


class HopiCircleLevel(Enum):
    """Which Hopi circle an event falls within."""
    CIRCLE_1 = 1   # 0-500mi — Local/Regional
    CIRCLE_2 = 2   # 500-1500mi — Continental
    CIRCLE_3 = 3   # 1500-5000mi — Hemisphere
    CIRCLE_4 = 4   # 5000+mi — Global
    SPACE = 5       # Near-Earth space (NEOs, re-entries)


# Hopi circle radii in miles from observatory home base
HOPI_CIRCLE_RADII = {
    HopiCircleLevel.CIRCLE_1: 500.0,
    HopiCircleLevel.CIRCLE_2: 1500.0,
    HopiCircleLevel.CIRCLE_3: 5000.0,
    HopiCircleLevel.CIRCLE_4: float('inf'),
}


@dataclass
class ScannedEvent:
    """A single event detected during an hourly scan."""
    event_id: str
    timestamp: datetime
    source: EventSource
    event_type: str  # "fireball", "neo_approach", "reentry", "geomagnetic"
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    circle_level: Optional[HopiCircleLevel] = None
    distance_from_home_mi: Optional[float] = None
    magnitude: Optional[float] = None
    energy_kt: Optional[float] = None
    velocity_km_s: Optional[float] = None
    description: str = ""
    details: Dict[str, Any] = field(default_factory=dict)

    def to_prayer_line(self) -> str:
        """Format event as a Lexicon prayer line."""
        parts = [f"event: {self.event_type}"]
        parts.append(f"varek: {self.timestamp.strftime('%Y-%m-%d %H:%M UTC')}")
        if self.latitude is not None and self.longitude is not None:
            lat_dir = "N" if self.latitude >= 0 else "S"
            lon_dir = "W" if self.longitude < 0 else "E"
            parts.append(
                f"luminara-flash: {abs(self.latitude):.1f}{lat_dir} "
                f"{abs(self.longitude):.1f}{lon_dir}"
            )
        if self.circle_level:
            parts.append(f"hopi-circle: {self.circle_level.value}")
        if self.distance_from_home_mi is not None:
            parts.append(f"distance: {self.distance_from_home_mi:.0f}mi")
        if self.description:
            parts.append(f"wit: {self.description}")
        return " | ".join(parts)


@dataclass
class ScanResult:
    """Result of a complete hourly scan."""
    scan_time: datetime
    home_lat: float
    home_lon: float
    events: List[ScannedEvent] = field(default_factory=list)
    active_showers: List[str] = field(default_factory=list)
    space_weather: Dict[str, Any] = field(default_factory=dict)
    scan_duration_seconds: float = 0.0
    errors: List[str] = field(default_factory=list)

    @property
    def event_count(self) -> int:
        return len(self.events)

    def events_by_circle(self) -> Dict[HopiCircleLevel, List[ScannedEvent]]:
        """Group events by Hopi circle level."""
        grouped: Dict[HopiCircleLevel, List[ScannedEvent]] = {}
        for event in self.events:
            level = event.circle_level or HopiCircleLevel.SPACE
            if level not in grouped:
                grouped[level] = []
            grouped[level].append(event)
        return grouped

    def to_prayer(self) -> str:
        """Generate a full scan prayer in Lexicon format."""
        lines = [
            "nightwatch-scan.",
            f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}",
            f"home-base: {abs(self.home_lat):.1f}{'N' if self.home_lat >= 0 else 'S'} "
            f"{abs(self.home_lon):.1f}{'W' if self.home_lon < 0 else 'E'}",
            "",
        ]

        by_circle = self.events_by_circle()

        circle_names = {
            HopiCircleLevel.CIRCLE_1: "hopi-circle-1 (local, 0-500mi)",
            HopiCircleLevel.CIRCLE_2: "hopi-circle-2 (continental, 500-1500mi)",
            HopiCircleLevel.CIRCLE_3: "hopi-circle-3 (hemisphere, 1500-5000mi)",
            HopiCircleLevel.CIRCLE_4: "hopi-circle-4 (global, 5000+mi)",
            HopiCircleLevel.SPACE: "near-space (NEOs, re-entries)",
        }

        for level in HopiCircleLevel:
            events = by_circle.get(level, [])
            if events:
                lines.append(f"--- {circle_names[level]} ---")
                for event in events:
                    lines.append(f"  {event.to_prayer_line()}")
                lines.append("")

        if self.active_showers:
            lines.append("showers-active: " + ", ".join(self.active_showers))

        lines.extend([
            "",
            f"events-total: {self.event_count}",
            f"scan-duration: {self.scan_duration_seconds:.1f}s",
            "",
            "es-home-nightwatch.",
            "presa-when-called.",
        ])

        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize scan result for persistence."""
        return {
            "scan_time": self.scan_time.isoformat(),
            "home_lat": self.home_lat,
            "home_lon": self.home_lon,
            "event_count": self.event_count,
            "events": [
                {
                    "event_id": e.event_id,
                    "timestamp": e.timestamp.isoformat(),
                    "source": e.source.value,
                    "event_type": e.event_type,
                    "latitude": e.latitude,
                    "longitude": e.longitude,
                    "circle_level": e.circle_level.value if e.circle_level else None,
                    "distance_from_home_mi": e.distance_from_home_mi,
                    "magnitude": e.magnitude,
                    "energy_kt": e.energy_kt,
                    "velocity_km_s": e.velocity_km_s,
                    "description": e.description,
                    "details": e.details,
                }
                for e in self.events
            ],
            "active_showers": self.active_showers,
            "space_weather": self.space_weather,
            "scan_duration_seconds": self.scan_duration_seconds,
            "errors": self.errors,
        }


# =============================================================================
# Hourly Scanner
# =============================================================================


class HourlyScanner:
    """
    Automated hourly event scanner for NIGHTWATCH.

    Queries federal event sources and organizes findings using
    the Hopi circles coordinate pattern radiating from home base.

    Usage:
        scanner = HourlyScanner(home_lat=38.9, home_lon=-117.4)
        result = await scanner.scan()
        print(result.to_prayer())
    """

    def __init__(
        self,
        home_lat: float = 38.9,
        home_lon: float = -117.4,
        lookback_hours: int = 24,
        log_dir: Optional[str] = None,
    ):
        self.home_lat = home_lat
        self.home_lon = home_lon
        self.lookback_hours = lookback_hours
        self.log_dir = Path(log_dir) if log_dir else None

        self._cneos = CNEOSClient()
        self._ams = AMSClient()
        self._neo = NEOClient()
        self._shower_calendar = ShowerCalendar()
        self._known_events: set = set()

    async def scan(self) -> ScanResult:
        """
        Perform a complete hourly scan.

        Queries all sources, classifies events by Hopi circle distance,
        and returns organized results.
        """
        start_time = datetime.utcnow()
        result = ScanResult(
            scan_time=start_time,
            home_lat=self.home_lat,
            home_lon=self.home_lon,
        )

        # Scan all sources concurrently
        tasks = [
            self._scan_cneos(result),
            self._scan_ams(result),
            self._scan_neo(result),
            self._scan_showers(result),
        ]

        await asyncio.gather(*tasks, return_exceptions=True)

        # Classify events by Hopi circle
        for event in result.events:
            self._classify_event(event)

        # Sort events by circle level, then by time
        result.events.sort(
            key=lambda e: (
                e.circle_level.value if e.circle_level else 99,
                e.timestamp,
            )
        )

        result.scan_duration_seconds = (
            datetime.utcnow() - start_time
        ).total_seconds()

        # Persist if log directory configured
        if self.log_dir:
            await self._persist_scan(result)

        logger.info(
            f"Hourly scan complete: {result.event_count} events "
            f"in {result.scan_duration_seconds:.1f}s"
        )

        return result

    def _classify_event(self, event: ScannedEvent):
        """Classify an event into a Hopi circle based on distance from home."""
        if event.latitude is None or event.longitude is None:
            event.circle_level = HopiCircleLevel.SPACE
            return

        distance = haversine_miles(
            self.home_lat, self.home_lon,
            event.latitude, event.longitude
        )
        event.distance_from_home_mi = distance

        for level, max_radius in HOPI_CIRCLE_RADII.items():
            if distance <= max_radius:
                event.circle_level = level
                break

    async def _scan_cneos(self, result: ScanResult):
        """Scan NASA CNEOS fireball database."""
        try:
            start_date = datetime.utcnow() - timedelta(hours=self.lookback_hours)
            fireballs = await self._cneos.fetch_fireballs(
                start_date=start_date,
                end_date=datetime.utcnow(),
            )

            for fb in fireballs:
                event_id = fb.fireball_id
                if event_id in self._known_events:
                    continue
                self._known_events.add(event_id)

                event = ScannedEvent(
                    event_id=event_id,
                    timestamp=fb.date,
                    source=EventSource.CNEOS,
                    event_type="fireball",
                    latitude=fb.latitude,
                    longitude=fb.longitude,
                    magnitude=fb.magnitude_estimate,
                    energy_kt=fb.calculated_total_impact_energy_kt,
                    velocity_km_s=fb.velocity_km_s,
                    description=f"CNEOS fireball at {fb.coordinates_str}",
                    details={
                        "altitude_km": fb.altitude_km,
                        "total_radiated_energy_j": fb.total_radiated_energy_j,
                    },
                )
                result.events.append(event)

            logger.debug(f"CNEOS scan: {len(fireballs)} fireballs found")

        except Exception as e:
            error_msg = f"CNEOS scan error: {e}"
            logger.error(error_msg)
            result.errors.append(error_msg)

    async def _scan_ams(self, result: ScanResult):
        """Scan American Meteor Society fireball reports."""
        try:
            start_date = datetime.utcnow() - timedelta(hours=self.lookback_hours)
            fireballs = await self._ams.fetch_fireballs(
                start_date=start_date,
                end_date=datetime.utcnow(),
            )

            for fb in fireballs:
                event_id = f"ams_{fb.event_id}"
                if event_id in self._known_events:
                    continue
                self._known_events.add(event_id)

                event = ScannedEvent(
                    event_id=event_id,
                    timestamp=fb.date,
                    source=EventSource.AMS,
                    event_type="fireball",
                    latitude=fb.latitude,
                    longitude=fb.longitude,
                    magnitude=fb.magnitude,
                    description=(
                        f"AMS fireball {fb.event_id} ({fb.num_reports} reports)"
                    ),
                    details={
                        "num_reports": fb.num_reports,
                        "duration_seconds": fb.duration_seconds,
                        "terminal_flash": fb.terminal_flash,
                        "fragmentation": fb.fragmentation,
                        "sound_reported": fb.sound_reported,
                        "debris_likely": fb.debris_likely,
                    },
                )
                result.events.append(event)

            logger.debug(f"AMS scan: {len(fireballs)} fireballs found")

        except Exception as e:
            error_msg = f"AMS scan error: {e}"
            logger.error(error_msg)
            result.errors.append(error_msg)

    async def _scan_neo(self, result: ScanResult):
        """Scan NASA SBDB for near-Earth object close approaches."""
        try:
            approaches = await self._neo.fetch_close_approaches(
                start_date=datetime.utcnow() - timedelta(hours=12),
                end_date=datetime.utcnow() + timedelta(hours=12),
                max_distance_au=0.05,
            )

            for approach in approaches:
                event_id = approach.approach_id
                if event_id in self._known_events:
                    continue
                self._known_events.add(event_id)

                event = ScannedEvent(
                    event_id=event_id,
                    timestamp=approach.approach_date,
                    source=EventSource.NEO_CAD,
                    event_type="neo_approach",
                    latitude=None,  # NEOs don't have ground coordinates
                    longitude=None,
                    circle_level=HopiCircleLevel.SPACE,
                    magnitude=approach.absolute_magnitude,
                    velocity_km_s=approach.velocity_km_s,
                    description=(
                        f"NEO {approach.designation} "
                        f"({approach.size_description}) "
                        f"at {approach.distance_lunar:.1f} LD"
                    ),
                    details={
                        "designation": approach.designation,
                        "distance_au": approach.distance_au,
                        "distance_km": approach.distance_km,
                        "distance_lunar": approach.distance_lunar,
                        "distance_miles": approach.distance_miles,
                        "diameter_min_m": approach.diameter_min_m,
                        "diameter_max_m": approach.diameter_max_m,
                        "threat_level": approach.threat_level,
                    },
                )
                result.events.append(event)

            logger.debug(f"NEO scan: {len(approaches)} close approaches found")

        except Exception as e:
            error_msg = f"NEO scan error: {e}"
            logger.error(error_msg)
            result.errors.append(error_msg)

    async def _scan_showers(self, result: ScanResult):
        """Check for active meteor showers."""
        try:
            active = self._shower_calendar.get_active_showers()
            result.active_showers = [s.name for s in active]

            upcoming = self._shower_calendar.get_upcoming_showers(days=7)
            for shower in upcoming:
                if shower.name not in result.active_showers:
                    result.active_showers.append(f"{shower.name} (in {shower.days_until_peak()}d)")

        except Exception as e:
            error_msg = f"Shower scan error: {e}"
            logger.error(error_msg)
            result.errors.append(error_msg)

    async def _persist_scan(self, result: ScanResult):
        """Save scan result to log directory."""
        if not self.log_dir:
            return

        self.log_dir.mkdir(parents=True, exist_ok=True)

        # JSON log
        filename = f"scan_{result.scan_time.strftime('%Y%m%d_%H%M%S')}.json"
        filepath = self.log_dir / filename

        try:
            with open(filepath, 'w') as f:
                json.dump(result.to_dict(), f, indent=2, default=str)
            logger.debug(f"Scan persisted to {filepath}")
        except OSError as e:
            logger.error(f"Failed to persist scan: {e}")

    async def close(self):
        """Close API clients."""
        await self._cneos.close()
        await self._ams.close()
        await self._neo.close()


# =============================================================================
# Continuous Scanner (runs on interval)
# =============================================================================


class ContinuousScanner:
    """
    Runs the hourly scanner on a configurable interval.

    Integrates with NIGHTWATCH orchestrator for lifecycle management.
    """

    def __init__(
        self,
        scanner: HourlyScanner,
        interval_seconds: float = 3600,  # Default: 1 hour
        callback=None,
    ):
        self.scanner = scanner
        self.interval_seconds = interval_seconds
        self._callback = callback
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._scan_count = 0
        self._last_result: Optional[ScanResult] = None

    async def start(self):
        """Start continuous scanning."""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._scan_loop())
        logger.info(
            f"Continuous scanner started (interval: {self.interval_seconds}s)"
        )

    async def stop(self):
        """Stop continuous scanning."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        await self.scanner.close()
        logger.info(f"Continuous scanner stopped after {self._scan_count} scans")

    async def _scan_loop(self):
        """Main scan loop."""
        while self._running:
            try:
                result = await self.scanner.scan()
                self._scan_count += 1
                self._last_result = result

                if self._callback:
                    if asyncio.iscoroutinefunction(self._callback):
                        await self._callback(result)
                    else:
                        self._callback(result)

                await asyncio.sleep(self.interval_seconds)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scan loop error: {e}")
                await asyncio.sleep(60)  # Back off on error

    @property
    def last_result(self) -> Optional[ScanResult]:
        return self._last_result

    @property
    def scan_count(self) -> int:
        return self._scan_count
