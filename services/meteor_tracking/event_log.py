"""
NIGHTWATCH Hourly Event Log
Structured logging of astronomical events with Hopi circle mapping.

Maps events from starting coordinates outward through expanding circles:
  Circle 0: Home base (observatory location)
  Circle 1: Inner watch (10 mi) - local sky conditions
  Circle 2: Regional (20 mi) - nearby activity
  Circle 3: Extended (40 mi) - regional events
  Circle 4: Continental (80 mi) - national events
  Circle 5: Global (outward) - worldwide events and space

Events are recorded with bearing and distance from home base,
assigned to the appropriate Hopi circle, and marked along
outward-going radials.
"""

import json
import logging
import math
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

from .hopi_circles import haversine_miles, generate_waypoints_on_circle

logger = logging.getLogger("NIGHTWATCH.EventLog")


class EventType(Enum):
    """Types of astronomical events tracked."""
    FIREBALL = "fireball"
    NEO_APPROACH = "neo_approach"
    METEOR_SHOWER = "meteor_shower"
    SPACE_WEATHER = "space_weather"
    SATELLITE_REENTRY = "satellite_reentry"
    AURORA = "aurora"
    SPORADIC_METEOR = "sporadic_meteor"


class HopiCircle(Enum):
    """Named Hopi circles for event classification by distance."""
    HOME_BASE = 0      # Observatory location
    INNER_WATCH = 1    # 10 mi - local sky
    REGIONAL = 2       # 20 mi - nearby
    EXTENDED = 3       # 40 mi - regional
    CONTINENTAL = 4    # 80 mi - national
    GLOBAL = 5         # Beyond 80 mi - worldwide/space

    @classmethod
    def from_distance_miles(cls, distance_miles: float) -> 'HopiCircle':
        """Assign circle based on distance from home base."""
        if distance_miles < 1:
            return cls.HOME_BASE
        elif distance_miles <= 10:
            return cls.INNER_WATCH
        elif distance_miles <= 20:
            return cls.REGIONAL
        elif distance_miles <= 40:
            return cls.EXTENDED
        elif distance_miles <= 80:
            return cls.CONTINENTAL
        else:
            return cls.GLOBAL

    @property
    def radius_miles(self) -> float:
        """Nominal radius for this circle."""
        radii = {0: 0, 1: 10, 2: 20, 3: 40, 4: 80, 5: float('inf')}
        return radii[self.value]

    @property
    def label(self) -> str:
        """Human-readable label."""
        labels = {
            0: "Home Base",
            1: "Inner Watch (10mi)",
            2: "Regional (20mi)",
            3: "Extended (40mi)",
            4: "Continental (80mi)",
            5: "Global (outward)",
        }
        return labels[self.value]


@dataclass
class EventEntry:
    """A single logged astronomical event."""
    timestamp: datetime
    event_type: EventType
    title: str
    description: str

    # Location (if applicable)
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    # Mapping relative to home base
    distance_miles: Optional[float] = None
    bearing_deg: Optional[float] = None
    hopi_circle: Optional[HopiCircle] = None

    # Event-specific data
    magnitude: Optional[float] = None
    velocity_km_s: Optional[float] = None
    energy_kt: Optional[float] = None
    source: Optional[str] = None
    source_id: Optional[str] = None

    # Additional metadata
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Serialize for JSON storage."""
        d = {
            'timestamp': self.timestamp.isoformat(),
            'event_type': self.event_type.value,
            'title': self.title,
            'description': self.description,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'distance_miles': self.distance_miles,
            'bearing_deg': self.bearing_deg,
            'hopi_circle': self.hopi_circle.value if self.hopi_circle else None,
            'hopi_circle_label': self.hopi_circle.label if self.hopi_circle else None,
            'magnitude': self.magnitude,
            'velocity_km_s': self.velocity_km_s,
            'energy_kt': self.energy_kt,
            'source': self.source,
            'source_id': self.source_id,
            'metadata': self.metadata,
        }
        return d

    @classmethod
    def from_dict(cls, d: dict) -> 'EventEntry':
        """Deserialize from JSON."""
        circle_val = d.get('hopi_circle')
        return cls(
            timestamp=datetime.fromisoformat(d['timestamp']),
            event_type=EventType(d['event_type']),
            title=d['title'],
            description=d['description'],
            latitude=d.get('latitude'),
            longitude=d.get('longitude'),
            distance_miles=d.get('distance_miles'),
            bearing_deg=d.get('bearing_deg'),
            hopi_circle=HopiCircle(circle_val) if circle_val is not None else None,
            magnitude=d.get('magnitude'),
            velocity_km_s=d.get('velocity_km_s'),
            energy_kt=d.get('energy_kt'),
            source=d.get('source'),
            source_id=d.get('source_id'),
            metadata=d.get('metadata', {}),
        )


@dataclass
class HourlyReport:
    """A complete hourly event report."""
    report_time: datetime
    home_lat: float
    home_lon: float
    home_name: str
    events: List[EventEntry] = field(default_factory=list)
    space_weather_summary: Optional[str] = None
    shower_status: Optional[str] = None
    neo_count_today: int = 0
    fireball_count_48h: int = 0

    def events_by_circle(self) -> Dict[HopiCircle, List[EventEntry]]:
        """Group events by Hopi circle."""
        grouped: Dict[HopiCircle, List[EventEntry]] = {}
        for circle in HopiCircle:
            grouped[circle] = []
        for event in self.events:
            circle = event.hopi_circle or HopiCircle.GLOBAL
            grouped[circle].append(event)
        return grouped

    def to_lexicon(self) -> str:
        """Format as Lexicon-style report."""
        lines = []
        lines.append("nightwatch-hourly-report.")
        lines.append(f"varek: {self.report_time.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"home-base: {self.home_name} ({self.home_lat:.1f}N {abs(self.home_lon):.1f}W)")
        lines.append("")

        grouped = self.events_by_circle()
        for circle in HopiCircle:
            circle_events = grouped[circle]
            lines.append(f"circle-{circle.value} ({circle.label}):")
            if not circle_events:
                lines.append("  quiet.")
            else:
                for event in circle_events:
                    bearing_str = f"bearing {event.bearing_deg:.0f}" if event.bearing_deg else ""
                    dist_str = f"{event.distance_miles:.0f}mi" if event.distance_miles else ""
                    loc = f" [{dist_str} {bearing_str}]" if dist_str else ""
                    lines.append(f"  {event.event_type.value}: {event.title}{loc}")
            lines.append("")

        if self.space_weather_summary:
            lines.append(f"space-weather: {self.space_weather_summary}")
        if self.shower_status:
            lines.append(f"shower-status: {self.shower_status}")

        lines.append("")
        lines.append(f"neo-approaches-today: {self.neo_count_today}")
        lines.append(f"fireballs-48h: {self.fireball_count_48h}")
        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")

        return "\n".join(lines)

    def to_dict(self) -> dict:
        """Serialize for JSON storage."""
        return {
            'report_time': self.report_time.isoformat(),
            'home_lat': self.home_lat,
            'home_lon': self.home_lon,
            'home_name': self.home_name,
            'events': [e.to_dict() for e in self.events],
            'space_weather_summary': self.space_weather_summary,
            'shower_status': self.shower_status,
            'neo_count_today': self.neo_count_today,
            'fireball_count_48h': self.fireball_count_48h,
        }


def calculate_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate initial bearing from point 1 to point 2.

    Returns bearing in degrees (0=N, 90=E, 180=S, 270=W).
    """
    lat1_r, lon1_r = math.radians(lat1), math.radians(lon1)
    lat2_r, lon2_r = math.radians(lat2), math.radians(lon2)

    dlon = lon2_r - lon1_r

    x = math.sin(dlon) * math.cos(lat2_r)
    y = (math.cos(lat1_r) * math.sin(lat2_r) -
         math.sin(lat1_r) * math.cos(lat2_r) * math.cos(dlon))

    bearing = math.degrees(math.atan2(x, y))
    return (bearing + 360) % 360


def bearing_to_compass(bearing: float) -> str:
    """Convert bearing degrees to 16-point compass direction."""
    directions = [
        'N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE',
        'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'
    ]
    idx = int((bearing + 11.25) / 22.5) % 16
    return directions[idx]


class EventLogger:
    """
    NIGHTWATCH hourly event logger.

    Receives events from various sources (fireball client, NEO client,
    space weather, shower calendar) and maps them to Hopi circles
    relative to the observatory home base.
    """

    def __init__(
        self,
        home_lat: float = 39.5,
        home_lon: float = -117.0,
        home_name: str = "Nevada",
        log_dir: Optional[str] = None
    ):
        self.home_lat = home_lat
        self.home_lon = home_lon
        self.home_name = home_name
        self.log_dir = Path(log_dir) if log_dir else None

        if self.log_dir:
            self.log_dir.mkdir(parents=True, exist_ok=True)

    def map_event(
        self,
        event_type: EventType,
        title: str,
        description: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        magnitude: Optional[float] = None,
        velocity_km_s: Optional[float] = None,
        energy_kt: Optional[float] = None,
        source: Optional[str] = None,
        source_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        timestamp: Optional[datetime] = None,
    ) -> EventEntry:
        """
        Create an event entry mapped to Hopi circles.

        Calculates distance and bearing from home base,
        assigns to the appropriate Hopi circle.
        """
        distance = None
        bearing = None
        circle = None

        if latitude is not None and longitude is not None:
            distance = haversine_miles(
                self.home_lat, self.home_lon, latitude, longitude
            )
            bearing = calculate_bearing(
                self.home_lat, self.home_lon, latitude, longitude
            )
            circle = HopiCircle.from_distance_miles(distance)
        else:
            # Space events (NEOs, space weather) go to GLOBAL
            circle = HopiCircle.GLOBAL

        entry = EventEntry(
            timestamp=timestamp or datetime.utcnow(),
            event_type=event_type,
            title=title,
            description=description,
            latitude=latitude,
            longitude=longitude,
            distance_miles=distance,
            bearing_deg=bearing,
            hopi_circle=circle,
            magnitude=magnitude,
            velocity_km_s=velocity_km_s,
            energy_kt=energy_kt,
            source=source,
            source_id=source_id,
            metadata=metadata or {},
        )

        logger.info(
            f"Event mapped: {title} -> Circle {circle.value} "
            f"({circle.label})"
            + (f" at {distance:.0f}mi bearing {bearing:.0f}" if distance else "")
        )

        return entry

    def create_hourly_report(
        self,
        events: List[EventEntry],
        space_weather: Optional[str] = None,
        shower_status: Optional[str] = None,
        neo_count: int = 0,
        fireball_count: int = 0,
    ) -> HourlyReport:
        """Create a complete hourly report."""
        return HourlyReport(
            report_time=datetime.utcnow(),
            home_lat=self.home_lat,
            home_lon=self.home_lon,
            home_name=self.home_name,
            events=events,
            space_weather_summary=space_weather,
            shower_status=shower_status,
            neo_count_today=neo_count,
            fireball_count_48h=fireball_count,
        )

    def save_report(self, report: HourlyReport):
        """Save hourly report to JSON log file."""
        if not self.log_dir:
            return

        filename = report.report_time.strftime('%Y%m%d_%H%M%S') + '_hourly.json'
        filepath = self.log_dir / filename

        with open(filepath, 'w') as f:
            json.dump(report.to_dict(), f, indent=2)

        logger.info(f"Hourly report saved: {filepath}")

    def load_reports(
        self,
        since: Optional[datetime] = None,
        limit: int = 24
    ) -> List[HourlyReport]:
        """Load recent hourly reports from log directory."""
        if not self.log_dir or not self.log_dir.exists():
            return []

        files = sorted(self.log_dir.glob('*_hourly.json'), reverse=True)

        reports = []
        for filepath in files[:limit]:
            try:
                with open(filepath, 'r') as f:
                    data = json.load(f)

                report_time = datetime.fromisoformat(data['report_time'])
                if since and report_time < since:
                    break

                events = [EventEntry.from_dict(e) for e in data.get('events', [])]
                report = HourlyReport(
                    report_time=report_time,
                    home_lat=data['home_lat'],
                    home_lon=data['home_lon'],
                    home_name=data['home_name'],
                    events=events,
                    space_weather_summary=data.get('space_weather_summary'),
                    shower_status=data.get('shower_status'),
                    neo_count_today=data.get('neo_count_today', 0),
                    fireball_count_48h=data.get('fireball_count_48h', 0),
                )
                reports.append(report)
            except (json.JSONDecodeError, KeyError, ValueError) as e:
                logger.warning(f"Could not load report {filepath}: {e}")
                continue

        return reports
