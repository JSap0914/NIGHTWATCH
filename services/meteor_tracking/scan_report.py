"""
NIGHTWATCH Scan Report Generator
Structured hourly/daily scan reports following the ritual pattern:
  starting coords → hopi circles → home bases → new days

Each scan follows the expanding awareness pattern:
1. Start from observatory home coordinates
2. Expand outward through hopi circles for active events
3. Mark home bases (active monitoring points)
4. Look forward to new days (upcoming events)
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Any

from .fireball_client import Fireball
from .neo_client import CloseApproach
from .hopi_circles import generate_hopi_circles, SearchPattern, generate_waypoints_on_circle
from .trajectory import TrajectoryResult
from .lexicon_prayers import LexiconFormatter

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class HomeBase:
    """An active monitoring point on the ground."""
    name: str
    latitude: float
    longitude: float
    role: str  # 'observatory', 'meteorite_fall', 'fireball_zone', 'corridor'
    status: str  # 'CLEAR', 'ACTIVE_TRACE', 'MONITORING', 'LOGGED'
    event_ref: Optional[str] = None  # Reference to triggering event

    @property
    def coordinates_str(self) -> str:
        fmt = LexiconFormatter()
        return fmt.format_coordinates(self.latitude, self.longitude)


@dataclass
class NewDayEntry:
    """A forward-looking watch entry."""
    date: date
    description: str
    priority: str  # 'high', 'medium', 'low'
    category: str  # 'neo', 'shower', 'storm', 'follow_up'


@dataclass
class TracedEvent:
    """A fireball or NEO event that has been traced with hopi circles."""
    event_id: str
    event_type: str  # 'fireball', 'neo_approach'
    timestamp: datetime
    description: str
    starting_coords: Optional[tuple] = None  # (lat, lon)
    entry_vector: Optional[str] = None
    search_pattern: Optional[SearchPattern] = None
    trajectory: Optional[TrajectoryResult] = None
    meteorites_confirmed: bool = False
    notes: List[str] = field(default_factory=list)


@dataclass
class ScanReport:
    """
    A complete hourly scan report.

    Follows the NIGHTWATCH ritual pattern:
    starting coords → hopi circles → home bases → new days
    """
    scan_id: str
    timestamp: datetime
    scan_type: str  # 'hourly', 'daily', 'alert'

    # Starting coords — observer home
    home_latitude: float
    home_longitude: float
    home_name: str
    sky_conditions: str

    # Events found
    fireballs: List[Fireball] = field(default_factory=list)
    close_approaches: List[CloseApproach] = field(default_factory=list)

    # Hopi circles traces for significant events
    traced_events: List[TracedEvent] = field(default_factory=list)

    # Home bases — active monitoring points
    home_bases: List[HomeBase] = field(default_factory=list)

    # New days — forward watch
    new_days: List[NewDayEntry] = field(default_factory=list)

    # Space weather
    geomagnetic_status: Optional[str] = None
    aurora_forecast: Optional[str] = None

    # Summary stats
    total_events: int = 0
    meteorites_confirmed: int = 0
    active_traces: int = 0

    def compute_summary(self):
        """Compute summary statistics."""
        self.total_events = len(self.fireballs) + len(self.close_approaches)
        self.meteorites_confirmed = sum(
            1 for t in self.traced_events if t.meteorites_confirmed
        )
        self.active_traces = len(self.traced_events)

    def to_prayer(self) -> str:
        """Generate Lexicon prayer summary of the scan."""
        fmt = LexiconFormatter()
        lines = []

        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.timestamp.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"home-wit: {self.home_name} ({fmt.format_coordinates(self.home_latitude, self.home_longitude)})")
        lines.append(f"sky: {self.sky_conditions}")
        lines.append("")

        if self.close_approaches:
            lines.append(f"neo-approaches: {len(self.close_approaches)}")
            for ca in self.close_approaches[:5]:
                lines.append(f"  {ca.designation}: {ca.coordinates_str} ({ca.size_category})")

        if self.fireballs:
            lines.append(f"fireballs: {len(self.fireballs)}")
            for fb in self.fireballs[:5]:
                lines.append(f"  {fb.coordinates_str} mag~{fb.magnitude_estimate or '?'}")

        if self.traced_events:
            lines.append("")
            lines.append(f"hopi-circles-traced: {len(self.traced_events)}")
            for te in self.traced_events:
                if te.search_pattern:
                    lines.append(f"  {te.event_id}: {te.search_pattern.to_prayer_string()}")

        if self.home_bases:
            lines.append("")
            lines.append(f"home-bases: {len(self.home_bases)}")
            for hb in self.home_bases:
                lines.append(f"  {hb.name}: {hb.status}")

        if self.geomagnetic_status:
            lines.append("")
            lines.append(f"geomagnetic: {self.geomagnetic_status}")

        lines.append("")
        lines.append("velmu-sky-gift.")
        lines.append("do-good-us.")
        lines.append(fmt.ALCHEMICAL_SYMBOL)

        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary for JSON persistence."""
        self.compute_summary()
        return {
            'scan_id': self.scan_id,
            'timestamp': self.timestamp.isoformat(),
            'scan_type': self.scan_type,
            'home': {
                'latitude': self.home_latitude,
                'longitude': self.home_longitude,
                'name': self.home_name,
                'sky_conditions': self.sky_conditions,
            },
            'events': {
                'fireballs': [
                    {
                        'date': fb.date.isoformat(),
                        'latitude': fb.latitude,
                        'longitude': fb.longitude,
                        'altitude_km': fb.altitude_km,
                        'velocity_km_s': fb.velocity_km_s,
                        'energy_j': fb.total_radiated_energy_j,
                        'impact_energy_kt': fb.calculated_total_impact_energy_kt,
                        'coordinates': fb.coordinates_str,
                    }
                    for fb in self.fireballs
                ],
                'close_approaches': [
                    {
                        'designation': ca.designation,
                        'date': ca.close_approach_date.isoformat(),
                        'distance_au': ca.distance_au,
                        'distance_ld': ca.distance_ld,
                        'distance_miles': ca.distance_miles,
                        'velocity_km_s': ca.velocity_km_s,
                        'size_category': ca.size_category,
                        'h_magnitude': ca.h_magnitude,
                        'threat_level': ca.threat_level,
                    }
                    for ca in self.close_approaches
                ],
            },
            'traced_events': [
                {
                    'event_id': te.event_id,
                    'event_type': te.event_type,
                    'timestamp': te.timestamp.isoformat(),
                    'description': te.description,
                    'starting_coords': list(te.starting_coords) if te.starting_coords else None,
                    'entry_vector': te.entry_vector,
                    'meteorites_confirmed': te.meteorites_confirmed,
                    'notes': te.notes,
                    'circles': [
                        {
                            'radius_miles': c.radius_miles,
                            'priority': c.priority,
                            'waypoints': generate_waypoints_on_circle(
                                c.center_lat, c.center_lon, c.radius_miles, 8
                            ),
                        }
                        for c in (te.search_pattern.circles if te.search_pattern else [])
                    ],
                }
                for te in self.traced_events
            ],
            'home_bases': [
                {
                    'name': hb.name,
                    'latitude': hb.latitude,
                    'longitude': hb.longitude,
                    'role': hb.role,
                    'status': hb.status,
                    'event_ref': hb.event_ref,
                }
                for hb in self.home_bases
            ],
            'new_days': [
                {
                    'date': nd.date.isoformat(),
                    'description': nd.description,
                    'priority': nd.priority,
                    'category': nd.category,
                }
                for nd in self.new_days
            ],
            'space_weather': {
                'geomagnetic_status': self.geomagnetic_status,
                'aurora_forecast': self.aurora_forecast,
            },
            'summary': {
                'total_events': self.total_events,
                'meteorites_confirmed': self.meteorites_confirmed,
                'active_traces': self.active_traces,
            },
        }


class ScanReportStore:
    """
    Persistent storage for scan reports.

    Stores reports as JSON files organized by date.
    """

    def __init__(self, base_dir: str = "data/scan_reports"):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save(self, report: ScanReport) -> Path:
        """Save a scan report to disk."""
        date_dir = self.base_dir / report.timestamp.strftime('%Y-%m-%d')
        date_dir.mkdir(parents=True, exist_ok=True)

        filename = f"{report.scan_id}.json"
        filepath = date_dir / filename

        with open(filepath, 'w') as f:
            json.dump(report.to_dict(), f, indent=2, default=str)

        logger.info(f"Scan report saved: {filepath}")
        return filepath

    def load(self, scan_id: str, scan_date: date) -> Optional[Dict]:
        """Load a scan report by ID and date."""
        date_dir = self.base_dir / scan_date.isoformat()
        filepath = date_dir / f"{scan_id}.json"

        if not filepath.exists():
            return None

        with open(filepath, 'r') as f:
            return json.load(f)

    def list_reports(self, scan_date: Optional[date] = None) -> List[Path]:
        """List all reports, optionally filtered by date."""
        if scan_date:
            date_dir = self.base_dir / scan_date.isoformat()
            if date_dir.exists():
                return sorted(date_dir.glob('*.json'))
            return []

        reports = []
        for date_dir in sorted(self.base_dir.iterdir()):
            if date_dir.is_dir():
                reports.extend(sorted(date_dir.glob('*.json')))
        return reports

    def get_latest(self) -> Optional[Dict]:
        """Get the most recent scan report."""
        all_reports = self.list_reports()
        if not all_reports:
            return None

        with open(all_reports[-1], 'r') as f:
            return json.load(f)

    def get_today_reports(self) -> List[Dict]:
        """Get all reports from today."""
        reports = []
        for filepath in self.list_reports(scan_date=date.today()):
            with open(filepath, 'r') as f:
                reports.append(json.load(f))
        return reports
