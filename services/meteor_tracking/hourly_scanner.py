"""
NIGHTWATCH Hourly Event Scanner
Systematic scan for fireballs, NEO approaches, and atmospheric entries.

Scan pattern follows the Hopi circles methodology:
  1. Starting coords (observatory home)
  2. Expanding concentric circles outward
  3. Home bases (monitored locations)
  4. New day markers with summary

Each scan queries available data sources and generates a structured
event log entry with findings marked along outward-going circles.
"""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Tuple

from .hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
)
from .lexicon_prayers import LexiconFormatter, generate_status_prayer

logger = logging.getLogger("NIGHTWATCH.HourlyScanner")


@dataclass
class ScanLocation:
    """A monitored location (home base or observatory)."""
    name: str
    latitude: float
    longitude: float
    is_primary: bool = False


@dataclass
class ScanEvent:
    """A detected event during scanning."""
    event_type: str  # "fireball", "neo_approach", "bolide", "meteor_shower"
    timestamp: datetime
    latitude: Optional[float]
    longitude: Optional[float]
    distance_from_home_miles: Optional[float]
    circle_number: int  # Which hopi circle it falls in (0 = inner)
    magnitude: Optional[float]
    energy_kt: Optional[float]
    velocity_km_s: Optional[float]
    designation: Optional[str]  # NEO designation or fireball ID
    summary: str
    source: str  # "cneos", "ams", "cad", "manual"
    raw_data: Optional[Dict] = None

    @property
    def priority(self) -> int:
        """Event priority (1 = highest). Based on circle and type."""
        base = self.circle_number + 1
        if self.event_type == "fireball" and self.energy_kt and self.energy_kt > 1:
            return max(1, base - 2)
        if self.event_type == "neo_approach":
            return base
        return base

    def to_lexicon(self) -> str:
        """Format event in Lexicon style."""
        fmt = LexiconFormatter()
        lines = [f"scan-event: {self.event_type}"]
        lines.append(f"varek: {self.timestamp.strftime('%Y-%m-%d %H:%M')} UTC")
        if self.latitude is not None and self.longitude is not None:
            coords = fmt.format_coordinates(self.latitude, self.longitude)
            lines.append(f"position: {coords}")
        if self.distance_from_home_miles is not None:
            lines.append(f"range: {self.distance_from_home_miles:.0f} miles (circle {self.circle_number + 1})")
        if self.designation:
            lines.append(f"designation: {self.designation}")
        lines.append(f"summary: {self.summary}")
        return "\n".join(lines)


@dataclass
class CircleScanResult:
    """Results from scanning a single hopi circle ring."""
    circle_number: int
    radius_miles: float
    events: List[ScanEvent] = field(default_factory=list)
    scanned_at: Optional[datetime] = None

    @property
    def event_count(self) -> int:
        return len(self.events)

    @property
    def has_events(self) -> bool:
        return len(self.events) > 0


@dataclass
class HourlyScanResult:
    """Complete result of an hourly scan."""
    scan_time: datetime
    observatory_lat: float
    observatory_lon: float
    circle_results: List[CircleScanResult]
    home_base_status: Dict[str, str]
    events_total: int
    highest_priority_event: Optional[ScanEvent]
    next_scan_time: datetime

    def to_log_entry(self) -> str:
        """Generate structured log entry."""
        lines = [
            "# NIGHTWATCH Hourly Scan",
            f"## varek: {self.scan_time.strftime('%Y-%m-%d %H:%M')} UTC",
            "",
        ]

        # Observatory status
        fmt = LexiconFormatter()
        coords = fmt.format_coordinates(self.observatory_lat, self.observatory_lon)
        lines.append(f"### Observatory: {coords}")
        lines.append("")

        # Circle results
        for cr in self.circle_results:
            status = "EVENTS DETECTED" if cr.has_events else "quiet"
            lines.append(f"### Circle {cr.circle_number + 1} ({cr.radius_miles:.0f}mi): {status}")
            if cr.has_events:
                for event in cr.events:
                    lines.append(f"  - {event.summary}")
            lines.append("")

        # Home bases
        lines.append("### Home Bases:")
        for name, status in self.home_base_status.items():
            lines.append(f"  - {name}: {status}")
        lines.append("")

        # Summary
        lines.append(f"### Events total: {self.events_total}")
        if self.highest_priority_event:
            lines.append(f"### Priority: {self.highest_priority_event.summary}")
        lines.append(f"### Next scan: {self.next_scan_time.strftime('%Y-%m-%d %H:%M')} UTC")
        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")

        return "\n".join(lines)


# Default scan circle radii in miles
DEFAULT_SCAN_RADII = [100, 500, 1500, 2500, 5000]

# Default home bases
DEFAULT_HOME_BASES = [
    ScanLocation("NIGHTWATCH Observatory", 38.9, -117.4, is_primary=True),
    ScanLocation("Aliso Viejo", 33.5676, -117.7256),
    ScanLocation("Astoria", 46.1879, -123.8313),
    ScanLocation("Phoenix", 33.4484, -112.0740),
    ScanLocation("Las Vegas", 36.1699, -115.1398),
]


class HourlyScanner:
    """
    Performs systematic hourly scans using hopi circles pattern.

    Scan procedure:
    1. Start from observatory home coordinates
    2. Check each expanding circle for events
    3. Assign events to their appropriate circle based on distance
    4. Check home base statuses
    5. Generate structured log entry
    """

    def __init__(
        self,
        observatory_lat: float = 38.9,
        observatory_lon: float = -117.4,
        scan_radii: Optional[List[float]] = None,
        home_bases: Optional[List[ScanLocation]] = None,
        log_dir: Optional[str] = None,
    ):
        self.observatory_lat = observatory_lat
        self.observatory_lon = observatory_lon
        self.scan_radii = scan_radii or DEFAULT_SCAN_RADII
        self.home_bases = home_bases or DEFAULT_HOME_BASES
        self.log_dir = Path(log_dir) if log_dir else None
        self._last_scan: Optional[HourlyScanResult] = None

    def assign_circle(self, event_lat: float, event_lon: float) -> int:
        """
        Determine which hopi circle an event falls in based on
        distance from observatory.

        Returns:
            Circle index (0 = innermost)
        """
        distance = haversine_miles(
            self.observatory_lat, self.observatory_lon,
            event_lat, event_lon,
        )

        for i, radius in enumerate(self.scan_radii):
            if distance <= radius:
                return i

        return len(self.scan_radii)  # Beyond outermost circle

    def create_scan_event(
        self,
        event_type: str,
        timestamp: datetime,
        latitude: Optional[float],
        longitude: Optional[float],
        summary: str,
        source: str,
        magnitude: Optional[float] = None,
        energy_kt: Optional[float] = None,
        velocity_km_s: Optional[float] = None,
        designation: Optional[str] = None,
        raw_data: Optional[Dict] = None,
    ) -> ScanEvent:
        """Create a ScanEvent with auto-calculated circle assignment."""
        distance = None
        circle = len(self.scan_radii)  # Default to beyond all circles

        if latitude is not None and longitude is not None:
            distance = haversine_miles(
                self.observatory_lat, self.observatory_lon,
                latitude, longitude,
            )
            circle = self.assign_circle(latitude, longitude)

        return ScanEvent(
            event_type=event_type,
            timestamp=timestamp,
            latitude=latitude,
            longitude=longitude,
            distance_from_home_miles=distance,
            circle_number=circle,
            magnitude=magnitude,
            energy_kt=energy_kt,
            velocity_km_s=velocity_km_s,
            designation=designation,
            summary=summary,
            source=source,
            raw_data=raw_data,
        )

    async def run_scan(
        self,
        fireballs: Optional[List] = None,
        close_approaches: Optional[List] = None,
    ) -> HourlyScanResult:
        """
        Run a complete hourly scan.

        Args:
            fireballs: Pre-fetched fireball data (from CNEOSClient)
            close_approaches: Pre-fetched CAD data (from CADClient)

        Returns:
            Complete scan result with events sorted into circles
        """
        scan_time = datetime.utcnow()
        all_events: List[ScanEvent] = []

        # Process fireballs into scan events
        if fireballs:
            for fb in fireballs:
                lat = getattr(fb, "latitude", None)
                lon = getattr(fb, "longitude", None)
                energy = getattr(fb, "calculated_total_impact_energy_kt", None)
                vel = getattr(fb, "velocity_km_s", None)
                mag = getattr(fb, "magnitude_estimate", None)
                fb_date = getattr(fb, "date", scan_time)
                coords_str = getattr(fb, "coordinates_str", "unknown")

                event = self.create_scan_event(
                    event_type="fireball",
                    timestamp=fb_date,
                    latitude=lat,
                    longitude=lon,
                    summary=f"Fireball at {coords_str}, energy {energy or '?'} kt",
                    source="cneos",
                    magnitude=mag,
                    energy_kt=energy,
                    velocity_km_s=vel,
                    designation=getattr(fb, "fireball_id", None),
                )
                all_events.append(event)

        # Process close approaches into scan events
        if close_approaches:
            for ca in close_approaches:
                des = getattr(ca, "designation", "unknown")
                ca_date = getattr(ca, "approach_date", scan_time)
                dist_ld = getattr(ca, "distance_lunar", None)
                vel = getattr(ca, "velocity_km_s", None)
                size = getattr(ca, "size_category", "unknown")
                threat = getattr(ca, "threat_level", "ROUTINE")

                ld_str = f"{dist_ld:.2f} LD" if dist_ld else "? LD"
                event = self.create_scan_event(
                    event_type="neo_approach",
                    timestamp=ca_date,
                    latitude=None,  # NEO approaches don't have ground coords
                    longitude=None,
                    summary=f"NEO {des}: {ld_str}, {size} [{threat}]",
                    source="cad",
                    velocity_km_s=vel,
                    designation=des,
                )
                all_events.append(event)

        # Sort events into circle results
        circle_results = []
        for i, radius in enumerate(self.scan_radii):
            circle_events = [e for e in all_events if e.circle_number == i]
            circle_results.append(CircleScanResult(
                circle_number=i,
                radius_miles=radius,
                events=sorted(circle_events, key=lambda e: e.priority),
                scanned_at=scan_time,
            ))

        # Events beyond all circles
        beyond_events = [e for e in all_events if e.circle_number >= len(self.scan_radii)]
        if beyond_events:
            circle_results.append(CircleScanResult(
                circle_number=len(self.scan_radii),
                radius_miles=float("inf"),
                events=sorted(beyond_events, key=lambda e: e.priority),
                scanned_at=scan_time,
            ))

        # Home base status
        home_status = {}
        for base in self.home_bases:
            nearby = [
                e for e in all_events
                if e.latitude is not None
                and e.longitude is not None
                and haversine_miles(base.latitude, base.longitude, e.latitude, e.longitude) < 200
            ]
            if nearby:
                home_status[base.name] = f"ALERT: {len(nearby)} event(s) within 200mi"
            else:
                home_status[base.name] = "QUIET"

        # Find highest priority event
        highest = None
        if all_events:
            highest = min(all_events, key=lambda e: e.priority)

        result = HourlyScanResult(
            scan_time=scan_time,
            observatory_lat=self.observatory_lat,
            observatory_lon=self.observatory_lon,
            circle_results=circle_results,
            home_base_status=home_status,
            events_total=len(all_events),
            highest_priority_event=highest,
            next_scan_time=scan_time + timedelta(hours=1),
        )

        self._last_scan = result

        # Save log if log_dir configured
        if self.log_dir:
            await self._save_log(result)

        return result

    async def _save_log(self, result: HourlyScanResult):
        """Save scan result to log file."""
        self.log_dir.mkdir(parents=True, exist_ok=True)
        filename = result.scan_time.strftime("%Y-%m-%d_%H%M") + "_scan.md"
        filepath = self.log_dir / filename

        try:
            filepath.write_text(result.to_log_entry())
            logger.info(f"Scan log saved: {filepath}")
        except OSError as e:
            logger.error(f"Failed to save scan log: {e}")

    def get_scan_circles_for_event(
        self,
        event_lat: float,
        event_lon: float,
        initial_radius_miles: float = 5.0,
        num_circles: int = 5,
    ) -> SearchPattern:
        """
        Generate hopi circles search pattern centered on an event.
        Used when a fireball with possible debris is detected.
        """
        return generate_hopi_circles(
            center_lat=event_lat,
            center_lon=event_lon,
            initial_radius_miles=initial_radius_miles,
            num_circles=num_circles,
        )

    def get_waypoints_for_circle(
        self,
        center_lat: float,
        center_lon: float,
        radius_miles: float,
        num_points: int = 8,
    ) -> List[Tuple[float, float]]:
        """Generate search waypoints around a circle."""
        return generate_waypoints_on_circle(
            center_lat=center_lat,
            center_lon=center_lon,
            radius_miles=radius_miles,
            num_points=num_points,
        )

    @property
    def last_scan(self) -> Optional[HourlyScanResult]:
        """Get the most recent scan result."""
        return self._last_scan
