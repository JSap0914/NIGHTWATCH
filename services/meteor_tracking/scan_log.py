"""
NIGHTWATCH Hourly Scan Log
Records and persists event scan results from each monitoring cycle.

Each scan follows the pattern:
  starting coords → hopi circles → home bases → new days

Events are marked by distance from home in expanding hopi circle rings.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional, List

from .hopi_circles import haversine_miles

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class ScannedEvent:
    """A single event detected during a scan cycle."""
    event_type: str          # "fireball", "neo_approach", "bolide", "shower"
    source: str              # "cneos", "ams", "neo_cad", "manual"
    timestamp: str           # ISO format when event occurred
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    magnitude: Optional[float] = None
    energy_kt: Optional[float] = None
    velocity_km_s: Optional[float] = None
    size_description: Optional[str] = None
    distance_from_home_mi: Optional[float] = None
    hopi_circle_ring: Optional[int] = None   # Which ring it falls in (0=beyond)
    debris_confirmed: bool = False
    observer_reports: int = 0
    summary: str = ""
    raw_data: Optional[dict] = None


@dataclass
class ScanResult:
    """Result of a single hourly scan cycle."""
    scan_time: str                          # ISO format
    home_lat: float
    home_lon: float
    home_name: str
    events: List[ScannedEvent] = field(default_factory=list)
    hopi_rings_checked: int = 5
    hopi_initial_radius_mi: float = 10.0
    hopi_expansion_factor: float = 2.0
    next_shower: Optional[str] = None
    next_shower_date: Optional[str] = None
    notes: str = ""

    @property
    def event_count(self) -> int:
        return len(self.events)

    @property
    def nearby_events(self) -> List[ScannedEvent]:
        """Events within the hopi circle search area."""
        return [e for e in self.events if e.hopi_circle_ring and e.hopi_circle_ring > 0]

    @property
    def distant_events(self) -> List[ScannedEvent]:
        """Events beyond the hopi circle search area."""
        return [e for e in self.events if not e.hopi_circle_ring or e.hopi_circle_ring == 0]


def classify_hopi_ring(
    event_lat: Optional[float],
    event_lon: Optional[float],
    home_lat: float,
    home_lon: float,
    initial_radius_mi: float = 10.0,
    expansion_factor: float = 2.0,
    num_rings: int = 5
) -> tuple:
    """
    Classify which hopi circle ring an event falls into.

    Returns:
        (ring_number, distance_miles) where ring 0 = beyond all rings
    """
    if event_lat is None or event_lon is None:
        return (0, None)

    distance = haversine_miles(home_lat, home_lon, event_lat, event_lon)

    radius = initial_radius_mi
    for ring in range(1, num_rings + 1):
        if distance <= radius:
            return (ring, distance)
        radius *= expansion_factor

    return (0, distance)


class ScanLog:
    """
    Persistent log of hourly scan results.

    Stores scan history as JSONL (one JSON object per line) for
    efficient append-only writes and streaming reads.
    """

    def __init__(
        self,
        log_file: Optional[str] = None,
        home_lat: float = 39.5,
        home_lon: float = -117.0,
        home_name: str = "Nevada"
    ):
        self.log_file = log_file
        self.home_lat = home_lat
        self.home_lon = home_lon
        self.home_name = home_name

    def create_scan(self) -> ScanResult:
        """Create a new scan result for the current time."""
        from .shower_calendar import get_next_major_shower

        next_shower = get_next_major_shower()
        return ScanResult(
            scan_time=datetime.utcnow().isoformat(),
            home_lat=self.home_lat,
            home_lon=self.home_lon,
            home_name=self.home_name,
            next_shower=next_shower.name if next_shower else None,
            next_shower_date=str(next_shower.peak_start) if next_shower else None,
        )

    def add_event(
        self,
        scan: ScanResult,
        event_type: str,
        source: str,
        timestamp: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        magnitude: Optional[float] = None,
        energy_kt: Optional[float] = None,
        velocity_km_s: Optional[float] = None,
        size_description: Optional[str] = None,
        debris_confirmed: bool = False,
        observer_reports: int = 0,
        summary: str = "",
        raw_data: Optional[dict] = None,
    ) -> ScannedEvent:
        """Add an event to a scan, auto-classifying its hopi ring."""
        ring, distance = classify_hopi_ring(
            latitude, longitude,
            scan.home_lat, scan.home_lon,
            scan.hopi_initial_radius_mi,
            scan.hopi_expansion_factor,
            scan.hopi_rings_checked,
        )

        event = ScannedEvent(
            event_type=event_type,
            source=source,
            timestamp=timestamp,
            latitude=latitude,
            longitude=longitude,
            magnitude=magnitude,
            energy_kt=energy_kt,
            velocity_km_s=velocity_km_s,
            size_description=size_description,
            distance_from_home_mi=round(distance, 1) if distance else None,
            hopi_circle_ring=ring,
            debris_confirmed=debris_confirmed,
            observer_reports=observer_reports,
            summary=summary,
            raw_data=raw_data,
        )
        scan.events.append(event)
        return event

    def save_scan(self, scan: ScanResult):
        """Append scan result to the log file."""
        if not self.log_file:
            logger.debug("No log file configured, skipping save")
            return

        path = Path(self.log_file)
        path.parent.mkdir(parents=True, exist_ok=True)

        record = asdict(scan)
        with open(path, 'a') as f:
            f.write(json.dumps(record) + '\n')

        logger.info(
            f"Scan saved: {scan.event_count} events "
            f"({len(scan.nearby_events)} nearby, "
            f"{len(scan.distant_events)} distant)"
        )

    def load_scans(self, limit: int = 100) -> List[ScanResult]:
        """Load recent scan results from the log file."""
        if not self.log_file or not Path(self.log_file).exists():
            return []

        scans = []
        with open(self.log_file, 'r') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    events = [ScannedEvent(**e) for e in data.pop('events', [])]
                    scan = ScanResult(**data)
                    scan.events = events
                    scans.append(scan)
                except (json.JSONDecodeError, TypeError) as e:
                    logger.debug(f"Skipping malformed scan record: {e}")

        return scans[-limit:]

    def format_scan_prayer(self, scan: ScanResult) -> str:
        """Format a scan result in Lexicon style."""
        lines = []
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {scan.scan_time}")
        lines.append(f"home-wit: {scan.home_name} ({scan.home_lat}N {abs(scan.home_lon)}W)")
        lines.append("")

        if not scan.events:
            lines.append("sky-quiet. ne-luminara.")
        else:
            # Report by hopi ring, inner to outer
            for ring in range(1, scan.hopi_rings_checked + 1):
                ring_events = [e for e in scan.events if e.hopi_circle_ring == ring]
                if ring_events:
                    radius = scan.hopi_initial_radius_mi * (scan.hopi_expansion_factor ** (ring - 1))
                    lines.append(f"circle-{ring} ({radius:.0f}mi):")
                    for e in ring_events:
                        lines.append(f"  {e.event_type}: {e.summary}")
                else:
                    radius = scan.hopi_initial_radius_mi * (scan.hopi_expansion_factor ** (ring - 1))
                    lines.append(f"circle-{ring} ({radius:.0f}mi): clear")

            # Beyond rings
            distant = scan.distant_events
            if distant:
                lines.append("beyond-circles:")
                for e in distant:
                    dist_str = f"{e.distance_from_home_mi:.0f}mi" if e.distance_from_home_mi else "unknown-dist"
                    lines.append(f"  {e.event_type} ({dist_str}): {e.summary}")

        if scan.next_shower:
            lines.append("")
            lines.append(f"next-shower: {scan.next_shower} ({scan.next_shower_date})")

        lines.append("")
        lines.append("presa-scan-complete.")
        lines.append("do-good-us.")

        return "\n".join(lines)
