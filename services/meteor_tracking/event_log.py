"""
NIGHTWATCH Event Log Persistence
Hourly event logging for meteor, NEO, and space weather tracking.

Records each check cycle's findings to disk for historical review,
pattern analysis, and the hourly NIGHTWATCH report.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, date
from pathlib import Path
from typing import Optional, List, Dict, Any

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class EventEntry:
    """A single event entry in the log."""
    event_type: str  # "fireball", "neo", "space_weather", "shower"
    event_id: str
    timestamp: str  # ISO format
    source: str  # "CNEOS", "AMS", "SWPC", "CAD"
    summary: str
    coordinates: Optional[str] = None  # "lat,lon" if applicable
    magnitude: Optional[float] = None
    distance_info: Optional[str] = None
    risk_level: str = "NOMINAL"
    raw_data: Optional[Dict[str, Any]] = None


@dataclass
class HopiCircleStatus:
    """Status of each hopi circle during a check."""
    circle_number: int
    radius_miles: float
    center_lat: float
    center_lon: float
    events_found: int = 0
    event_ids: List[str] = field(default_factory=list)


@dataclass
class HomeBaseStatus:
    """Status of a home base location during a check."""
    name: str
    latitude: float
    longitude: float
    events_nearby: int = 0
    nearest_event_distance_mi: Optional[float] = None
    event_ids: List[str] = field(default_factory=list)


@dataclass
class HourlyReport:
    """A complete hourly NIGHTWATCH report."""
    report_id: str
    timestamp: str  # ISO format
    check_time_utc: str

    # Starting coordinates
    observer_lat: float
    observer_lon: float
    observer_name: str

    # Hopi circles status
    hopi_circles: List[HopiCircleStatus] = field(default_factory=list)

    # Home bases status
    home_bases: List[HomeBaseStatus] = field(default_factory=list)

    # Events found
    events: List[EventEntry] = field(default_factory=list)

    # Summary counts
    fireballs_found: int = 0
    neos_tracked: int = 0
    space_weather_alerts: int = 0
    active_showers: int = 0

    # Next events
    next_shower: Optional[str] = None
    next_neo_approach: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to serializable dict."""
        return {
            "report_id": self.report_id,
            "timestamp": self.timestamp,
            "check_time_utc": self.check_time_utc,
            "observer": {
                "latitude": self.observer_lat,
                "longitude": self.observer_lon,
                "name": self.observer_name,
            },
            "hopi_circles": [
                {
                    "circle": c.circle_number,
                    "radius_miles": c.radius_miles,
                    "center": f"{c.center_lat},{c.center_lon}",
                    "events_found": c.events_found,
                    "event_ids": c.event_ids,
                }
                for c in self.hopi_circles
            ],
            "home_bases": [
                {
                    "name": b.name,
                    "lat": b.latitude,
                    "lon": b.longitude,
                    "events_nearby": b.events_nearby,
                    "nearest_event_mi": b.nearest_event_distance_mi,
                    "event_ids": b.event_ids,
                }
                for b in self.home_bases
            ],
            "events": [
                {
                    "type": e.event_type,
                    "id": e.event_id,
                    "timestamp": e.timestamp,
                    "source": e.source,
                    "summary": e.summary,
                    "coordinates": e.coordinates,
                    "magnitude": e.magnitude,
                    "distance_info": e.distance_info,
                    "risk_level": e.risk_level,
                }
                for e in self.events
            ],
            "summary": {
                "fireballs": self.fireballs_found,
                "neos": self.neos_tracked,
                "space_weather_alerts": self.space_weather_alerts,
                "active_showers": self.active_showers,
                "next_shower": self.next_shower,
                "next_neo_approach": self.next_neo_approach,
            },
        }

    def to_lexicon_report(self) -> str:
        """Generate Lexicon-style report summary."""
        lines = []
        lines.append("nightwatch-report.")
        lines.append(f"varek: {self.check_time_utc}")
        lines.append(f"presa-from: {self.observer_name} "
                      f"({self.observer_lat:.1f}N {abs(self.observer_lon):.1f}W)")
        lines.append("")

        # Hopi circles
        for circle in self.hopi_circles:
            status = "clear" if circle.events_found == 0 else f"{circle.events_found} events"
            lines.append(f"hopi-circle-{circle.circle_number} "
                          f"({circle.radius_miles:.0f}mi): {status}")

        lines.append("")

        # Home bases
        for base in self.home_bases:
            status = "clear" if base.events_nearby == 0 else f"{base.events_nearby} nearby"
            lines.append(f"home-{base.name.lower()}: {status}")

        lines.append("")

        # Events
        if self.events:
            lines.append(f"events-total: {len(self.events)}")
            for event in self.events:
                lines.append(f"  {event.event_type}: {event.summary}")
        else:
            lines.append("events-total: ne (none)")

        # Summary
        lines.append("")
        if self.next_shower:
            lines.append(f"next-shower: {self.next_shower}")
        if self.next_neo_approach:
            lines.append(f"next-neo: {self.next_neo_approach}")

        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")

        return "\n".join(lines)


class EventLog:
    """
    Persistent event log for NIGHTWATCH.

    Stores hourly reports as JSON files organized by date.
    Directory structure:
        {base_dir}/
            2026-03-21/
                report_20260321_200000.json
                report_20260321_210000.json
            2026-03-22/
                report_20260322_010000.json
    """

    def __init__(self, base_dir: Optional[str] = None):
        if base_dir:
            self.base_dir = Path(base_dir)
        else:
            self.base_dir = Path.home() / ".nightwatch" / "event_logs"

    def _ensure_dir(self, dir_path: Path) -> None:
        """Create directory if it doesn't exist."""
        dir_path.mkdir(parents=True, exist_ok=True)

    def _date_dir(self, dt: datetime) -> Path:
        """Get the directory for a specific date."""
        return self.base_dir / dt.strftime("%Y-%m-%d")

    def _report_filename(self, report: HourlyReport) -> str:
        """Generate filename for a report."""
        return f"report_{report.report_id}.json"

    def save_report(self, report: HourlyReport) -> Path:
        """
        Save an hourly report to disk.

        Returns:
            Path to the saved file
        """
        now = datetime.utcnow()
        day_dir = self._date_dir(now)
        self._ensure_dir(day_dir)

        filepath = day_dir / self._report_filename(report)

        with open(filepath, "w") as f:
            json.dump(report.to_dict(), f, indent=2, default=str)

        logger.info(f"Event log saved: {filepath}")
        return filepath

    def load_report(self, filepath: Path) -> Optional[HourlyReport]:
        """Load a report from disk."""
        try:
            with open(filepath, "r") as f:
                data = json.load(f)
            return self._dict_to_report(data)
        except (json.JSONDecodeError, KeyError, FileNotFoundError) as e:
            logger.warning(f"Could not load report {filepath}: {e}")
            return None

    def get_reports_for_date(self, target_date: date) -> List[HourlyReport]:
        """Get all reports for a specific date."""
        day_dir = self.base_dir / target_date.isoformat()
        if not day_dir.exists():
            return []

        reports = []
        for filepath in sorted(day_dir.glob("report_*.json")):
            report = self.load_report(filepath)
            if report:
                reports.append(report)

        return reports

    def get_today_reports(self) -> List[HourlyReport]:
        """Get all reports from today."""
        return self.get_reports_for_date(date.today())

    def get_recent_events(
        self,
        days: int = 7,
        event_type: Optional[str] = None,
    ) -> List[EventEntry]:
        """
        Get recent events across multiple days.

        Args:
            days: Number of days to look back
            event_type: Filter by type ("fireball", "neo", etc.)

        Returns:
            List of EventEntry objects
        """
        events = []
        today = date.today()

        for i in range(days):
            target = today - __import__("datetime").timedelta(days=i)
            reports = self.get_reports_for_date(target)
            for report in reports:
                for event in report.events:
                    if event_type is None or event.event_type == event_type:
                        events.append(event)

        return events

    def _dict_to_report(self, data: dict) -> HourlyReport:
        """Convert a dict back to HourlyReport."""
        observer = data.get("observer", {})
        report = HourlyReport(
            report_id=data["report_id"],
            timestamp=data["timestamp"],
            check_time_utc=data["check_time_utc"],
            observer_lat=observer.get("latitude", 0),
            observer_lon=observer.get("longitude", 0),
            observer_name=observer.get("name", "unknown"),
        )

        # Reconstruct hopi circles
        for c in data.get("hopi_circles", []):
            center_parts = c.get("center", "0,0").split(",")
            report.hopi_circles.append(HopiCircleStatus(
                circle_number=c["circle"],
                radius_miles=c["radius_miles"],
                center_lat=float(center_parts[0]),
                center_lon=float(center_parts[1]) if len(center_parts) > 1 else 0,
                events_found=c.get("events_found", 0),
                event_ids=c.get("event_ids", []),
            ))

        # Reconstruct home bases
        for b in data.get("home_bases", []):
            report.home_bases.append(HomeBaseStatus(
                name=b["name"],
                latitude=b["lat"],
                longitude=b["lon"],
                events_nearby=b.get("events_nearby", 0),
                nearest_event_distance_mi=b.get("nearest_event_mi"),
                event_ids=b.get("event_ids", []),
            ))

        # Reconstruct events
        for e in data.get("events", []):
            report.events.append(EventEntry(
                event_type=e["type"],
                event_id=e["id"],
                timestamp=e["timestamp"],
                source=e["source"],
                summary=e["summary"],
                coordinates=e.get("coordinates"),
                magnitude=e.get("magnitude"),
                distance_info=e.get("distance_info"),
                risk_level=e.get("risk_level", "NOMINAL"),
            ))

        # Summary
        summary = data.get("summary", {})
        report.fireballs_found = summary.get("fireballs", 0)
        report.neos_tracked = summary.get("neos", 0)
        report.space_weather_alerts = summary.get("space_weather_alerts", 0)
        report.active_showers = summary.get("active_showers", 0)
        report.next_shower = summary.get("next_shower")
        report.next_neo_approach = summary.get("next_neo_approach")

        return report


def create_hourly_report(
    observer_lat: float = 39.5,
    observer_lon: float = -117.0,
    observer_name: str = "Nevada",
) -> HourlyReport:
    """
    Create a new hourly report shell with standard hopi circles and home bases.

    Args:
        observer_lat: Observer latitude
        observer_lon: Observer longitude
        observer_name: Observer location name

    Returns:
        HourlyReport ready to be populated with events
    """
    now = datetime.utcnow()
    report_id = now.strftime("%Y%m%d_%H%M%S")

    report = HourlyReport(
        report_id=report_id,
        timestamp=now.isoformat(),
        check_time_utc=now.strftime("%Y-%m-%d %H:%M UTC"),
        observer_lat=observer_lat,
        observer_lon=observer_lon,
        observer_name=observer_name,
    )

    # Standard hopi circles from starting coords
    radii = [10, 20, 40, 80, 100]
    for i, radius in enumerate(radii):
        report.hopi_circles.append(HopiCircleStatus(
            circle_number=i + 1,
            radius_miles=radius,
            center_lat=observer_lat,
            center_lon=observer_lon,
        ))

    # Home bases
    home_bases = [
        ("Nevada", 39.5, -117.0),
        ("Aliso Viejo", 33.5676, -117.7256),
        ("Astoria", 46.1879, -123.8313),
        ("Phoenix", 33.4484, -112.0740),
        ("Las Vegas", 36.1699, -115.1398),
    ]

    for name, lat, lon in home_bases:
        report.home_bases.append(HomeBaseStatus(
            name=name,
            latitude=lat,
            longitude=lon,
        ))

    return report
