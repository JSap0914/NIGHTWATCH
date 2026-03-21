"""
NIGHTWATCH Event Log
Persistent event logging for meteor tracking, NEO approaches, and space weather.

Events are stored as JSON files organized by date in a configurable directory.
Each hourly check appends to the day's log, building a running record.
"""

import json
import logging
from dataclasses import dataclass, asdict
from datetime import datetime, date
from pathlib import Path
from typing import Optional, List, Any

from .fireball_client import Fireball
from .neo_client import CloseApproach
from .space_weather_client import SpaceWeatherReport, GeomagneticStormLevel
from .hopi_circles import generate_hopi_circles, SearchPattern

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class EventEntry:
    """A single event log entry."""
    timestamp: str
    event_type: str  # "fireball", "neo_approach", "space_weather", "shower_alert"
    source: str  # "cneos", "ams", "cad", "swpc", "calendar"
    summary: str
    details: dict
    coordinates: Optional[str] = None
    prayer_text: Optional[str] = None
    hopi_circles: Optional[dict] = None


@dataclass
class HourlyReport:
    """A complete hourly check report."""
    check_time: str
    site_lat: float
    site_lon: float
    site_name: str
    fireballs_found: int
    neo_approaches_found: int
    space_weather_level: str
    events: List[dict]
    prayer_summary: str


class EventLog:
    """
    Persistent event log manager.

    Stores events as daily JSON files:
        {log_dir}/events_2026-03-21.json

    Each file contains a list of HourlyReport objects appended throughout the day.
    """

    def __init__(
        self,
        log_dir: str = "~/.nightwatch/event_logs",
        site_lat: float = 38.9,
        site_lon: float = -117.4,
        site_name: str = "NIGHTWATCH Observatory"
    ):
        self.log_dir = Path(log_dir).expanduser()
        self.site_lat = site_lat
        self.site_lon = site_lon
        self.site_name = site_name

        self.log_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"Event log directory: {self.log_dir}")

    def _log_path(self, for_date: Optional[date] = None) -> Path:
        """Get log file path for a given date."""
        d = for_date or date.today()
        return self.log_dir / f"events_{d.isoformat()}.json"

    def _load_day(self, for_date: Optional[date] = None) -> List[dict]:
        """Load existing entries for a day."""
        path = self._log_path(for_date)
        if path.exists():
            try:
                with open(path, 'r') as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError) as e:
                logger.warning(f"Could not load event log {path}: {e}")
        return []

    def _save_day(self, entries: List[dict], for_date: Optional[date] = None):
        """Save entries for a day."""
        path = self._log_path(for_date)
        try:
            with open(path, 'w') as f:
                json.dump(entries, f, indent=2, default=str)
        except IOError as e:
            logger.error(f"Could not save event log {path}: {e}")

    def log_hourly_report(self, report: HourlyReport):
        """Append an hourly report to today's log."""
        entries = self._load_day()
        entries.append({
            'check_time': report.check_time,
            'site_lat': report.site_lat,
            'site_lon': report.site_lon,
            'site_name': report.site_name,
            'fireballs_found': report.fireballs_found,
            'neo_approaches_found': report.neo_approaches_found,
            'space_weather_level': report.space_weather_level,
            'events': report.events,
            'prayer_summary': report.prayer_summary,
        })
        self._save_day(entries)
        logger.info(
            f"Hourly report logged: {report.fireballs_found} fireballs, "
            f"{report.neo_approaches_found} NEOs, weather={report.space_weather_level}"
        )

    def build_hourly_report(
        self,
        fireballs: List[Fireball],
        approaches: List[CloseApproach],
        weather: Optional[SpaceWeatherReport],
    ) -> HourlyReport:
        """
        Build a complete hourly report from collected data.

        Traces events from starting coords through Hopi circles outward.

        Args:
            fireballs: Recent fireball detections
            approaches: NEO close approach data
            weather: Current space weather conditions

        Returns:
            HourlyReport ready for persistence
        """
        now = datetime.utcnow()
        events: List[dict] = []

        # Space weather event
        if weather:
            events.append(self._weather_to_event(weather))

        # NEO approaches (sorted by distance)
        for neo in sorted(approaches, key=lambda a: a.distance_au):
            events.append(self._neo_to_event(neo))

        # Fireballs with Hopi circles
        for fb in fireballs:
            events.append(self._fireball_to_event(fb))

        # Build prayer summary
        prayer = self._build_prayer_summary(fireballs, approaches, weather)

        # Storm level
        storm = weather.storm_level.value if weather else "unknown"

        return HourlyReport(
            check_time=now.isoformat(),
            site_lat=self.site_lat,
            site_lon=self.site_lon,
            site_name=self.site_name,
            fireballs_found=len(fireballs),
            neo_approaches_found=len(approaches),
            space_weather_level=storm,
            events=events,
            prayer_summary=prayer,
        )

    def _weather_to_event(self, weather: SpaceWeatherReport) -> dict:
        """Convert space weather to event entry."""
        return {
            'timestamp': weather.timestamp.isoformat(),
            'event_type': 'space_weather',
            'source': 'swpc',
            'summary': f"Space weather: {weather.storm_level.value} — {weather.observatory_impact}",
            'details': {
                'storm_level': weather.storm_level.value,
                'kp_value': weather.current_kp.kp_value if weather.current_kp else None,
                'aurora_lat': weather.aurora_possible_at_lat,
                'flare_count': len(weather.recent_flares),
                'alerts': weather.alerts_active[:5],
            },
            'prayer_text': weather.to_prayer_string(),
        }

    def _neo_to_event(self, neo: CloseApproach) -> dict:
        """Convert NEO approach to event entry."""
        return {
            'timestamp': neo.approach_date.isoformat(),
            'event_type': 'neo_approach',
            'source': 'cad',
            'summary': (
                f"NEO {neo.designation}: {neo.size_description}, "
                f"{neo.distance_lunar:.1f} LD, {neo.velocity_km_s:.1f} km/s"
            ),
            'details': {
                'designation': neo.designation,
                'fullname': neo.fullname,
                'distance_au': neo.distance_au,
                'distance_km': neo.distance_km,
                'distance_lunar': neo.distance_lunar,
                'is_sub_lunar': neo.is_sub_lunar,
                'velocity_km_s': neo.velocity_km_s,
                'h_mag': neo.h_mag,
                'diameter_min_km': neo.diameter_min_km,
                'diameter_max_km': neo.diameter_max_km,
                'threat_level': neo.threat_level,
            },
            'coordinates': neo.coordinates_str,
        }

    def _fireball_to_event(self, fb: Fireball) -> dict:
        """Convert fireball to event entry with Hopi circles."""
        hopi = None
        if fb.latitude is not None and fb.longitude is not None:
            pattern = generate_hopi_circles(
                fb.latitude, fb.longitude,
                initial_radius_miles=10,
                max_radius_miles=100
            )
            hopi = {
                'center_lat': pattern.center_lat,
                'center_lon': pattern.center_lon,
                'circles': [
                    {
                        'priority': c.priority,
                        'radius_miles': c.radius_miles,
                        'radius_km': c.radius_km,
                    }
                    for c in pattern.circles
                ],
                'prayer_string': pattern.to_prayer_string(),
            }

        return {
            'timestamp': fb.date.isoformat(),
            'event_type': 'fireball',
            'source': 'cneos',
            'summary': (
                f"Fireball at {fb.coordinates_str}, "
                f"mag ~{fb.magnitude_estimate:.0f}" if fb.magnitude_estimate else
                f"Fireball at {fb.coordinates_str}"
            ),
            'details': {
                'latitude': fb.latitude,
                'longitude': fb.longitude,
                'altitude_km': fb.altitude_km,
                'velocity_km_s': fb.velocity_km_s,
                'energy_j': fb.total_radiated_energy_j,
                'impact_energy_kt': fb.calculated_total_impact_energy_kt,
                'magnitude_estimate': fb.magnitude_estimate,
            },
            'coordinates': fb.coordinates_str,
            'hopi_circles': hopi,
        }

    def _build_prayer_summary(
        self,
        fireballs: List[Fireball],
        approaches: List[CloseApproach],
        weather: Optional[SpaceWeatherReport],
    ) -> str:
        """Build Lexicon prayer summary for the hourly check."""
        lines = [
            "nightwatch-hourly-check.",
            f"varek: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC",
            f"home-base: {self.site_lat:.1f}N {abs(self.site_lon):.1f}W",
            "",
        ]

        # Space weather
        if weather:
            lines.append(weather.to_prayer_string())
            lines.append("")

        # NEO approaches
        if approaches:
            lines.append(f"neo-approaches: {len(approaches)} tracked")
            sub_lunar = [a for a in approaches if a.is_sub_lunar]
            if sub_lunar:
                lines.append(f"sub-lunar: {len(sub_lunar)} objects closer than Moon")
            for neo in approaches[:3]:  # Top 3
                lines.append(
                    f"  {neo.designation}: {neo.distance_lunar:.1f}LD, "
                    f"{neo.size_description}"
                )
            lines.append("")

        # Fireballs
        if fireballs:
            lines.append(f"fireballs-detected: {len(fireballs)}")
            for fb in fireballs[:3]:
                lines.append(f"  luminara-flash: {fb.coordinates_str}")
            lines.append("")
        else:
            lines.append("fireballs-detected: ne (none)")
            lines.append("")

        # Closing
        if not fireballs and not approaches:
            lines.append("sky-quiet: no events this hour")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")

        return "\n".join(lines)

    def get_today_summary(self) -> Optional[str]:
        """Get summary of today's events."""
        entries = self._load_day()
        if not entries:
            return None

        total_fireballs = sum(e.get('fireballs_found', 0) for e in entries)
        total_neos = sum(e.get('neo_approaches_found', 0) for e in entries)
        checks = len(entries)

        return (
            f"Today's watch: {checks} hourly checks, "
            f"{total_fireballs} fireballs, {total_neos} NEO approaches"
        )

    def get_recent_events(self, days: int = 7) -> List[dict]:
        """Get all events from the last N days."""
        all_events = []
        today = date.today()
        for i in range(days):
            d = date.fromordinal(today.toordinal() - i)
            entries = self._load_day(d)
            for report in entries:
                for event in report.get('events', []):
                    event['_report_date'] = d.isoformat()
                    all_events.append(event)
        return all_events
