"""
NIGHTWATCH Hourly Sky Scan Report
Structured scanning from home coords outward through hopi circles.

Pattern: starting coords → hopi circles → home bases → new days
Each scan marks events along outward-going concentric rings.

presa-nightwatch. velmu-sky. do-good-us.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, date, timedelta
from enum import Enum
from pathlib import Path
from typing import Optional, List, Tuple

from .hopi_circles import (
    generate_hopi_circles,
    haversine_miles,
    SearchCircle,
    SearchPattern,
)
from .trajectory import TrajectoryResult

logger = logging.getLogger("NIGHTWATCH.HourlyScan")


class ScanRing(Enum):
    """Which ring of the outward spiral an event falls in."""
    HOME = "home"           # At starting coordinates (< 1mi)
    CIRCLE_1 = "circle_1"  # Innermost hopi circle
    CIRCLE_2 = "circle_2"
    CIRCLE_3 = "circle_3"
    CIRCLE_4 = "circle_4"
    CIRCLE_5 = "circle_5"  # Outermost hopi circle
    HOME_BASE = "home_base"  # Another known home base
    CONTINENTAL = "continental"  # Across continent
    GLOBAL = "global"       # Across the globe
    CISLUNAR = "cislunar"   # Near-Earth space


class EventSeverity(Enum):
    """Severity/interest level of a detected event."""
    INFO = "info"           # Routine observation
    NOTABLE = "notable"     # Worth logging
    SIGNIFICANT = "significant"  # Bright fireball, close approach
    CRITICAL = "critical"   # Meteorite-producing, property damage


@dataclass
class ScanEvent:
    """A single event found during an hourly scan."""
    event_id: str
    timestamp: datetime
    event_type: str          # fireball, neo_approach, meteorite, space_weather
    latitude: Optional[float]
    longitude: Optional[float]
    ring: ScanRing
    severity: EventSeverity
    summary: str
    details: str
    source: str              # cneos, ams, jpl_cad, noaa_swpc
    energy_description: Optional[str] = None
    velocity_km_s: Optional[float] = None
    trajectory: Optional[TrajectoryResult] = None
    distance_from_home_mi: Optional[float] = None

    def to_dict(self) -> dict:
        """Serialize for JSON storage."""
        d = {
            "event_id": self.event_id,
            "timestamp": self.timestamp.isoformat(),
            "event_type": self.event_type,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "ring": self.ring.value,
            "severity": self.severity.value,
            "summary": self.summary,
            "details": self.details,
            "source": self.source,
            "energy_description": self.energy_description,
            "velocity_km_s": self.velocity_km_s,
            "distance_from_home_mi": self.distance_from_home_mi,
        }
        if self.trajectory:
            d["trajectory"] = {
                "entry_direction": self.trajectory.entry_direction,
                "travel_direction": self.trajectory.travel_direction,
                "entry_angle_deg": self.trajectory.entry_angle_deg,
                "velocity_km_s": self.trajectory.velocity_km_s,
            }
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "ScanEvent":
        """Deserialize from JSON storage."""
        traj = None
        if "trajectory" in d and d["trajectory"]:
            t = d["trajectory"]
            traj = TrajectoryResult(
                entry_direction=t["entry_direction"],
                travel_direction=t["travel_direction"],
                entry_angle_deg=t["entry_angle_deg"],
                velocity_km_s=t["velocity_km_s"],
            )
        return cls(
            event_id=d["event_id"],
            timestamp=datetime.fromisoformat(d["timestamp"]),
            event_type=d["event_type"],
            latitude=d.get("latitude"),
            longitude=d.get("longitude"),
            ring=ScanRing(d["ring"]),
            severity=EventSeverity(d["severity"]),
            summary=d["summary"],
            details=d["details"],
            source=d["source"],
            energy_description=d.get("energy_description"),
            velocity_km_s=d.get("velocity_km_s"),
            trajectory=traj,
            distance_from_home_mi=d.get("distance_from_home_mi"),
        )


@dataclass
class HomeBase:
    """A known home base location for scanning."""
    name: str
    latitude: float
    longitude: float
    priority: int  # 1 = primary

    @property
    def coords_str(self) -> str:
        lat_dir = "N" if self.latitude >= 0 else "S"
        lon_dir = "W" if self.longitude < 0 else "E"
        return f"{abs(self.latitude):.1f}{lat_dir} {abs(self.longitude):.1f}{lon_dir}"


# Default home bases for NIGHTWATCH
DEFAULT_HOME_BASES = [
    HomeBase("Nevada", 39.5, -117.0, 1),
    HomeBase("Aliso Viejo", 33.5676, -117.7256, 2),
    HomeBase("Astoria", 46.1879, -123.8313, 3),
]

# Default hopi circle radii in miles
DEFAULT_CIRCLE_RADII_MI = [10, 20, 40, 80, 160]


@dataclass
class HourlyScanReport:
    """
    Complete hourly scan report following the spiral pattern.

    The scan proceeds outward from the primary home base:
    1. Starting coords (exact home position)
    2. Hopi circles (expanding concentric rings)
    3. Other home bases (known locations)
    4. New days (continental/global events from recent days)

    Events are classified by which ring they fall in and their severity.
    """
    scan_id: str
    scan_time: datetime
    home_base: HomeBase
    search_pattern: SearchPattern
    events: List[ScanEvent] = field(default_factory=list)
    space_weather_summary: Optional[str] = None
    next_shower_name: Optional[str] = None
    next_shower_date: Optional[str] = None
    scan_duration_ms: Optional[float] = None
    notes: List[str] = field(default_factory=list)

    @property
    def event_count(self) -> int:
        return len(self.events)

    @property
    def events_by_ring(self) -> dict:
        """Group events by their scan ring."""
        rings: dict[str, list] = {}
        for event in self.events:
            ring_name = event.ring.value
            if ring_name not in rings:
                rings[ring_name] = []
            rings[ring_name].append(event)
        return rings

    @property
    def max_severity(self) -> EventSeverity:
        """Highest severity among all events."""
        if not self.events:
            return EventSeverity.INFO
        severity_order = [
            EventSeverity.INFO,
            EventSeverity.NOTABLE,
            EventSeverity.SIGNIFICANT,
            EventSeverity.CRITICAL,
        ]
        max_idx = 0
        for event in self.events:
            idx = severity_order.index(event.severity)
            if idx > max_idx:
                max_idx = idx
        return severity_order[max_idx]

    def to_prayer(self) -> str:
        """Generate Lexicon-style scan report."""
        lines = []
        lines.append("nightwatch-scan.")
        lines.append(
            f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}"
        )
        lines.append(
            f"home-wit: {self.home_base.name} ({self.home_base.coords_str})"
        )
        lines.append("")

        if not self.events:
            lines.append("sky-scan: clear-all-rings.")
            lines.append("ne-luminara. ne-debris. ne-approach.")
        else:
            lines.append(f"events-found: {self.event_count}")
            lines.append("")

            # Report by ring, outward
            ring_order = [
                ScanRing.HOME, ScanRing.CIRCLE_1, ScanRing.CIRCLE_2,
                ScanRing.CIRCLE_3, ScanRing.CIRCLE_4, ScanRing.CIRCLE_5,
                ScanRing.HOME_BASE, ScanRing.CONTINENTAL, ScanRing.GLOBAL,
                ScanRing.CISLUNAR,
            ]
            events_by_ring = self.events_by_ring
            for ring in ring_order:
                ring_events = events_by_ring.get(ring.value, [])
                if ring_events:
                    lines.append(f"ring-{ring.value}:")
                    for ev in ring_events:
                        sev_mark = {
                            EventSeverity.INFO: ".",
                            EventSeverity.NOTABLE: "*",
                            EventSeverity.SIGNIFICANT: "**",
                            EventSeverity.CRITICAL: "***",
                        }[ev.severity]
                        lines.append(f"  {sev_mark} {ev.summary}")
                        if ev.distance_from_home_mi is not None:
                            lines.append(
                                f"    distance: {ev.distance_from_home_mi:.0f}mi"
                            )
                    lines.append("")

        if self.space_weather_summary:
            lines.append(f"space-weather: {self.space_weather_summary}")

        if self.next_shower_name:
            lines.append(
                f"next-shower: {self.next_shower_name}"
                f" ({self.next_shower_date})"
            )

        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-scan-complete.")

        return "\n".join(lines)

    def to_dict(self) -> dict:
        """Serialize full report for JSON persistence."""
        return {
            "scan_id": self.scan_id,
            "scan_time": self.scan_time.isoformat(),
            "home_base": {
                "name": self.home_base.name,
                "latitude": self.home_base.latitude,
                "longitude": self.home_base.longitude,
                "priority": self.home_base.priority,
            },
            "event_count": self.event_count,
            "max_severity": self.max_severity.value,
            "events": [e.to_dict() for e in self.events],
            "space_weather_summary": self.space_weather_summary,
            "next_shower_name": self.next_shower_name,
            "next_shower_date": self.next_shower_date,
            "scan_duration_ms": self.scan_duration_ms,
            "notes": self.notes,
            "prayer": self.to_prayer(),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "HourlyScanReport":
        """Deserialize from JSON."""
        hb = d["home_base"]
        home_base = HomeBase(
            name=hb["name"],
            latitude=hb["latitude"],
            longitude=hb["longitude"],
            priority=hb["priority"],
        )
        # Regenerate search pattern from home base
        pattern = generate_hopi_circles(
            home_base.latitude,
            home_base.longitude,
            initial_radius_miles=10,
            max_radius_miles=160,
            num_circles=5,
        )
        events = [ScanEvent.from_dict(e) for e in d.get("events", [])]
        return cls(
            scan_id=d["scan_id"],
            scan_time=datetime.fromisoformat(d["scan_time"]),
            home_base=home_base,
            search_pattern=pattern,
            events=events,
            space_weather_summary=d.get("space_weather_summary"),
            next_shower_name=d.get("next_shower_name"),
            next_shower_date=d.get("next_shower_date"),
            scan_duration_ms=d.get("scan_duration_ms"),
            notes=d.get("notes", []),
        )


def classify_ring(
    home_lat: float,
    home_lon: float,
    event_lat: Optional[float],
    event_lon: Optional[float],
    circle_radii_mi: Optional[List[float]] = None,
) -> Tuple[ScanRing, Optional[float]]:
    """
    Classify which scan ring an event falls in relative to home.

    Args:
        home_lat, home_lon: Home base coordinates
        event_lat, event_lon: Event coordinates (None = cislunar/space)
        circle_radii_mi: Hopi circle radii to use

    Returns:
        (ScanRing, distance_miles) tuple
    """
    if event_lat is None or event_lon is None:
        return ScanRing.CISLUNAR, None

    radii = circle_radii_mi or DEFAULT_CIRCLE_RADII_MI
    distance_mi = haversine_miles(home_lat, home_lon, event_lat, event_lon)

    if distance_mi < 1.0:
        return ScanRing.HOME, distance_mi

    ring_map = [
        (radii[0], ScanRing.CIRCLE_1),
        (radii[1], ScanRing.CIRCLE_2),
        (radii[2], ScanRing.CIRCLE_3),
        (radii[3], ScanRing.CIRCLE_4),
        (radii[4], ScanRing.CIRCLE_5),
    ]

    for radius, ring in ring_map:
        if distance_mi <= radius:
            return ring, distance_mi

    # Beyond hopi circles
    if distance_mi <= 500:
        return ScanRing.HOME_BASE, distance_mi
    elif distance_mi <= 3000:
        return ScanRing.CONTINENTAL, distance_mi
    else:
        return ScanRing.GLOBAL, distance_mi


def classify_severity(
    event_type: str,
    energy_kt: Optional[float] = None,
    magnitude: Optional[float] = None,
    meteorite_confirmed: bool = False,
    property_damage: bool = False,
    distance_mi: Optional[float] = None,
) -> EventSeverity:
    """
    Classify event severity based on characteristics.

    Args:
        event_type: Type of event
        energy_kt: Impact energy in kilotons TNT
        magnitude: Visual magnitude (more negative = brighter)
        meteorite_confirmed: Whether meteorite recovery confirmed
        property_damage: Whether property damage occurred
        distance_mi: Distance from home in miles

    Returns:
        EventSeverity level
    """
    if property_damage or meteorite_confirmed:
        return EventSeverity.CRITICAL

    if event_type == "space_weather":
        return EventSeverity.NOTABLE

    if energy_kt is not None and energy_kt > 1.0:
        return EventSeverity.CRITICAL
    if energy_kt is not None and energy_kt > 0.1:
        return EventSeverity.SIGNIFICANT

    if magnitude is not None and magnitude < -10:
        return EventSeverity.SIGNIFICANT
    if magnitude is not None and magnitude < -6:
        return EventSeverity.NOTABLE

    if event_type == "neo_approach":
        return EventSeverity.SIGNIFICANT

    # Close events are more important
    if distance_mi is not None and distance_mi < 160:
        return EventSeverity.SIGNIFICANT

    return EventSeverity.INFO


def build_scan_report(
    events: List[ScanEvent],
    home_base: Optional[HomeBase] = None,
    space_weather: Optional[str] = None,
    next_shower_name: Optional[str] = None,
    next_shower_date: Optional[str] = None,
) -> HourlyScanReport:
    """
    Build a complete hourly scan report.

    Args:
        events: List of events found during scan
        home_base: Primary observation location
        space_weather: Space weather summary string
        next_shower_name: Name of next meteor shower
        next_shower_date: Date of next shower peak

    Returns:
        Complete HourlyScanReport
    """
    hb = home_base or DEFAULT_HOME_BASES[0]
    now = datetime.utcnow()
    scan_id = now.strftime("scan_%Y%m%d_%H%M%S")

    # Generate hopi circles from home
    pattern = generate_hopi_circles(
        hb.latitude,
        hb.longitude,
        initial_radius_miles=DEFAULT_CIRCLE_RADII_MI[0],
        expansion_factor=2.0,
        max_radius_miles=DEFAULT_CIRCLE_RADII_MI[-1],
        num_circles=len(DEFAULT_CIRCLE_RADII_MI),
    )

    # Classify each event's ring and distance
    classified_events = []
    for event in events:
        if event.distance_from_home_mi is None:
            ring, dist = classify_ring(
                hb.latitude, hb.longitude,
                event.latitude, event.longitude,
            )
            event.ring = ring
            event.distance_from_home_mi = dist
        classified_events.append(event)

    # Sort by ring order then severity
    ring_priority = {r: i for i, r in enumerate(ScanRing)}
    severity_priority = {s: i for i, s in enumerate(EventSeverity)}
    classified_events.sort(
        key=lambda e: (
            ring_priority.get(e.ring, 99),
            -severity_priority.get(e.severity, 0),
        )
    )

    return HourlyScanReport(
        scan_id=scan_id,
        scan_time=now,
        home_base=hb,
        search_pattern=pattern,
        events=classified_events,
        space_weather_summary=space_weather,
        next_shower_name=next_shower_name,
        next_shower_date=next_shower_date,
    )


class ScanLogPersistence:
    """
    Persists hourly scan reports to disk.

    Stores one JSON file per day, appending scan reports.
    Location: ~/.nightwatch/scans/YYYY-MM-DD.json
    """

    def __init__(self, base_dir: Optional[str] = None):
        if base_dir:
            self.base_dir = Path(base_dir)
        else:
            self.base_dir = Path.home() / ".nightwatch" / "scans"

    def _ensure_dir(self):
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _day_file(self, dt: datetime) -> Path:
        return self.base_dir / f"{dt.strftime('%Y-%m-%d')}.json"

    def save_report(self, report: HourlyScanReport):
        """Append a scan report to the day's log file."""
        self._ensure_dir()
        day_file = self._day_file(report.scan_time)

        existing = []
        if day_file.exists():
            try:
                with open(day_file, "r") as f:
                    existing = json.load(f)
            except (json.JSONDecodeError, IOError):
                existing = []

        existing.append(report.to_dict())

        with open(day_file, "w") as f:
            json.dump(existing, f, indent=2)

        logger.info(
            f"Scan report {report.scan_id} saved to {day_file} "
            f"({report.event_count} events)"
        )

    def load_day_reports(self, dt: datetime) -> List[HourlyScanReport]:
        """Load all scan reports for a given day."""
        day_file = self._day_file(dt)
        if not day_file.exists():
            return []

        try:
            with open(day_file, "r") as f:
                data = json.load(f)
            return [HourlyScanReport.from_dict(d) for d in data]
        except (json.JSONDecodeError, IOError, KeyError) as e:
            logger.warning(f"Could not load scan log {day_file}: {e}")
            return []

    def load_recent_reports(self, days: int = 7) -> List[HourlyScanReport]:
        """Load scan reports from the last N days."""
        reports = []
        now = datetime.utcnow()
        for i in range(days):
            dt = now - timedelta(days=i)
            reports.extend(self.load_day_reports(dt))
        return reports

    def get_event_history(
        self, days: int = 7, min_severity: EventSeverity = EventSeverity.INFO
    ) -> List[ScanEvent]:
        """Get all events from recent scans above a severity threshold."""
        severity_order = [
            EventSeverity.INFO,
            EventSeverity.NOTABLE,
            EventSeverity.SIGNIFICANT,
            EventSeverity.CRITICAL,
        ]
        min_idx = severity_order.index(min_severity)

        events = []
        for report in self.load_recent_reports(days):
            for event in report.events:
                if severity_order.index(event.severity) >= min_idx:
                    events.append(event)

        return sorted(events, key=lambda e: e.timestamp, reverse=True)
