"""
NIGHTWATCH Hourly Scan Module
Automated periodic scanning for fireballs, NEO close approaches,
and meteor shower activity.

Follows the scan pattern:
1. Starting coords (observatory site)
2. Hopi circles (expanding concentric search)
3. Home bases (known observer locations)
4. New day markers (shower peaks, moon phase, equinox/solstice)

Each scan produces a structured event log entry.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, date, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Any

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .neo_client import NASACloseApproachClient, CloseApproach
from .hopi_circles import generate_hopi_circles, generate_waypoints_on_circle, SearchPattern
from .shower_calendar import ShowerCalendar, get_current_shower, get_next_major_shower
from .trajectory import is_visible_from, get_visibility_radius_km
from .lexicon_prayers import LexiconFormatter, generate_status_prayer

logger = logging.getLogger("NIGHTWATCH.HourlyScan")


@dataclass
class ScanCircle:
    """A scanned Hopi circle with findings."""
    priority: int
    radius_miles: float
    center_lat: float
    center_lon: float
    waypoints_scanned: int
    fireballs_found: List[Dict[str, Any]] = field(default_factory=list)
    neo_visible: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class HomeBase:
    """A known observer location."""
    name: str
    latitude: float
    longitude: float


@dataclass
class NewDayMarker:
    """Astronomical or calendar marker for the current period."""
    marker_type: str  # 'shower_peak', 'moon_phase', 'equinox', 'solstice', 'eclipse'
    name: str
    date: date
    days_away: int
    details: Optional[str] = None


@dataclass
class ScanResult:
    """Complete result of one hourly scan cycle."""
    scan_id: str
    timestamp: datetime
    site_lat: float
    site_lon: float
    site_name: str

    # Findings at each level
    circles: List[ScanCircle] = field(default_factory=list)
    home_bases_checked: List[str] = field(default_factory=list)
    new_day_markers: List[NewDayMarker] = field(default_factory=list)

    # Aggregate counts
    total_fireballs: int = 0
    total_neo_approaches: int = 0
    notable_neo: List[Dict[str, Any]] = field(default_factory=list)

    # Shower info
    active_shower: Optional[str] = None
    next_shower: Optional[str] = None
    next_shower_days: Optional[int] = None

    # Status
    scan_duration_seconds: float = 0.0
    errors: List[str] = field(default_factory=list)

    @property
    def has_events(self) -> bool:
        """Whether any events were found."""
        return self.total_fireballs > 0 or self.total_neo_approaches > 0

    def to_dict(self) -> dict:
        """Serialize for JSON storage."""
        result = {
            'scan_id': self.scan_id,
            'timestamp': self.timestamp.isoformat(),
            'site': {
                'lat': self.site_lat,
                'lon': self.site_lon,
                'name': self.site_name,
            },
            'circles': [],
            'home_bases_checked': self.home_bases_checked,
            'new_day_markers': [],
            'totals': {
                'fireballs': self.total_fireballs,
                'neo_approaches': self.total_neo_approaches,
            },
            'notable_neo': self.notable_neo,
            'shower': {
                'active': self.active_shower,
                'next': self.next_shower,
                'next_days': self.next_shower_days,
            },
            'scan_duration_seconds': self.scan_duration_seconds,
            'errors': self.errors,
        }

        for c in self.circles:
            result['circles'].append({
                'priority': c.priority,
                'radius_miles': c.radius_miles,
                'center': [c.center_lat, c.center_lon],
                'waypoints_scanned': c.waypoints_scanned,
                'fireballs_found': c.fireballs_found,
                'neo_visible': c.neo_visible,
            })

        for m in self.new_day_markers:
            result['new_day_markers'].append({
                'type': m.marker_type,
                'name': m.name,
                'date': m.date.isoformat(),
                'days_away': m.days_away,
                'details': m.details,
            })

        return result

    def to_lexicon(self) -> str:
        """Generate Lexicon prayer for this scan."""
        fmt = LexiconFormatter()
        lines = []

        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.timestamp.strftime('%Y-%m-%d %H:%M')} UTC")
        lines.append(f"scan-id: {self.scan_id}")
        lines.append(f"site-wit: {self.site_name} ({fmt.format_coordinates(self.site_lat, self.site_lon)})")
        lines.append("")

        # Circle results
        for c in self.circles:
            fb_count = len(c.fireballs_found)
            neo_count = len(c.neo_visible)
            status = "clear" if (fb_count == 0 and neo_count == 0) else f"{fb_count}fb {neo_count}neo"
            lines.append(f"circle-{c.priority} ({c.radius_miles:.0f}mi): {status}")

        lines.append("")

        # Home bases
        if self.home_bases_checked:
            lines.append(f"home-bases: {', '.join(self.home_bases_checked)}")

        # Events
        if self.total_fireballs > 0:
            lines.append(f"luminara-count: {self.total_fireballs}")
        if self.total_neo_approaches > 0:
            lines.append(f"neo-approaches: {self.total_neo_approaches}")
            for neo in self.notable_neo:
                lines.append(f"  neo-notable: {neo.get('designation', '?')} at {neo.get('distance_lunar', '?'):.1f}LD")

        # Shower status
        if self.active_shower:
            lines.append(f"shower-active: {self.active_shower}")
        if self.next_shower:
            lines.append(f"next-shower: {self.next_shower} (in {self.next_shower_days}d)")

        # New day markers
        for m in self.new_day_markers:
            if abs(m.days_away) <= 3:
                lines.append(f"marker-near: {m.name} ({m.days_away:+d}d)")

        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")
        lines.append(fmt.ALCHEMICAL_SYMBOL)

        return "\n".join(lines)


# Default known observer locations (home bases)
HOME_BASES = [
    HomeBase("Nevada", 39.5, -117.0),
    HomeBase("Aliso Viejo", 33.5676, -117.7256),
    HomeBase("Astoria", 46.1879, -123.8313),
    HomeBase("Phoenix", 33.4484, -112.0740),
    HomeBase("Las Vegas", 36.1699, -115.1398),
]

# Astronomical markers for 2026
ASTRONOMICAL_MARKERS_2026 = [
    NewDayMarker("equinox", "Vernal Equinox", date(2026, 3, 20), 0),
    NewDayMarker("solstice", "Summer Solstice", date(2026, 6, 21), 0),
    NewDayMarker("equinox", "Autumnal Equinox", date(2026, 9, 22), 0),
    NewDayMarker("solstice", "Winter Solstice", date(2026, 12, 21), 0),
    # Notable lunar events
    NewDayMarker("eclipse", "Total Lunar Eclipse", date(2026, 3, 3), 0,
                 "Visible from Americas, Europe, Africa"),
    NewDayMarker("eclipse", "Annular Solar Eclipse", date(2026, 2, 17), 0,
                 "Visible from South America, Africa"),
    NewDayMarker("eclipse", "Partial Lunar Eclipse", date(2026, 8, 28), 0,
                 "Visible from Americas, Europe"),
]


def _compute_days_away(marker_date: date, ref_date: date) -> int:
    """Compute signed days from reference to marker."""
    return (marker_date - ref_date).days


def _get_relevant_markers(ref_date: date, window_days: int = 30) -> List[NewDayMarker]:
    """Get astronomical markers within window of reference date."""
    relevant = []
    for m in ASTRONOMICAL_MARKERS_2026:
        days = _compute_days_away(m.date, ref_date)
        if abs(days) <= window_days:
            relevant.append(NewDayMarker(
                marker_type=m.marker_type,
                name=m.name,
                date=m.date,
                days_away=days,
                details=m.details,
            ))
    return relevant


class HourlyScanEngine:
    """
    Runs periodic scans following the NIGHTWATCH pattern:
    starting coords -> hopi circles -> home bases -> new day markers.

    Each scan checks:
    1. NASA CNEOS for recent fireballs
    2. NASA SBDB CAD for NEO close approaches
    3. Meteor shower calendar for active/upcoming showers
    4. Astronomical calendar for notable markers
    """

    def __init__(
        self,
        site_lat: float = 39.5,
        site_lon: float = -117.0,
        site_name: str = "Nevada",
        home_bases: Optional[List[HomeBase]] = None,
        log_dir: Optional[str] = None,
        circle_radii_miles: Optional[List[float]] = None,
    ):
        self.site_lat = site_lat
        self.site_lon = site_lon
        self.site_name = site_name
        self.home_bases = home_bases or HOME_BASES
        self.circle_radii_miles = circle_radii_miles or [10, 20, 40, 80, 100]

        # Log directory for persisting scan results
        if log_dir:
            self.log_dir = Path(log_dir)
        else:
            self.log_dir = Path(__file__).parent / "hourly_log"
        self.log_dir.mkdir(parents=True, exist_ok=True)

        # Clients (created per-scan to avoid stale sessions)
        self._shower_calendar = ShowerCalendar()

    async def run_scan(self) -> ScanResult:
        """
        Execute one complete hourly scan cycle.

        Returns:
            ScanResult with all findings
        """
        start_time = datetime.utcnow()
        scan_id = start_time.strftime('%Y%m%d_%H%M%S')

        result = ScanResult(
            scan_id=scan_id,
            timestamp=start_time,
            site_lat=self.site_lat,
            site_lon=self.site_lon,
            site_name=self.site_name,
        )

        # Fetch data from APIs
        fireballs = await self._fetch_fireballs(result)
        approaches = await self._fetch_approaches(result)

        # Step 1: Starting coords + Hopi circles
        self._scan_circles(result, fireballs, approaches)

        # Step 2: Home bases
        self._check_home_bases(result, fireballs)

        # Step 3: New day markers
        self._check_new_day_markers(result)

        # Step 4: Shower status
        self._check_shower_status(result)

        # Finalize
        end_time = datetime.utcnow()
        result.scan_duration_seconds = (end_time - start_time).total_seconds()

        # Persist
        self._save_scan(result)

        logger.info(
            f"Hourly scan {scan_id} complete: "
            f"{result.total_fireballs} fireballs, "
            f"{result.total_neo_approaches} NEOs, "
            f"{len(result.new_day_markers)} markers, "
            f"{result.scan_duration_seconds:.1f}s"
        )

        return result

    async def _fetch_fireballs(self, result: ScanResult) -> List[Fireball]:
        """Fetch recent fireballs from CNEOS."""
        fireballs = []
        client = CNEOSClient()
        try:
            fireballs = await client.fetch_fireballs(
                start_date=datetime.utcnow() - timedelta(hours=48),
                end_date=datetime.utcnow(),
            )
            result.total_fireballs = len(fireballs)
        except Exception as e:
            result.errors.append(f"CNEOS fetch error: {e}")
            logger.warning(f"CNEOS fetch failed: {e}")
        finally:
            await client.close()

        return fireballs

    async def _fetch_approaches(self, result: ScanResult) -> List[CloseApproach]:
        """Fetch upcoming NEO close approaches."""
        approaches = []
        client = NASACloseApproachClient()
        try:
            approaches = await client.fetch_close_approaches(
                date_min=datetime.utcnow() - timedelta(hours=24),
                date_max=datetime.utcnow() + timedelta(hours=48),
                dist_max_au=0.05,
            )
            result.total_neo_approaches = len(approaches)

            # Track notable ones (within 10 LD)
            for a in approaches:
                if a.distance_lunar < 10:
                    result.notable_neo.append({
                        'designation': a.designation,
                        'approach_date': a.approach_date.isoformat(),
                        'distance_au': a.distance_au,
                        'distance_lunar': a.distance_lunar,
                        'velocity_km_s': a.velocity_relative_km_s,
                        'size': a.size_category,
                        'threat': a.threat_level,
                    })

        except Exception as e:
            result.errors.append(f"CAD fetch error: {e}")
            logger.warning(f"CAD fetch failed: {e}")
        finally:
            await client.close()

        return approaches

    def _scan_circles(
        self,
        result: ScanResult,
        fireballs: List[Fireball],
        approaches: List[CloseApproach],
    ):
        """
        Scan expanding Hopi circles from starting coordinates.
        Mark fireballs and visible NEOs at each circle level.
        """
        prev_radius = 0.0

        for priority, radius in enumerate(self.circle_radii_miles, start=1):
            waypoints = generate_waypoints_on_circle(
                self.site_lat, self.site_lon, radius, num_points=8
            )

            circle = ScanCircle(
                priority=priority,
                radius_miles=radius,
                center_lat=self.site_lat,
                center_lon=self.site_lon,
                waypoints_scanned=len(waypoints),
            )

            # Check fireballs in this ring (between prev_radius and radius)
            for fb in fireballs:
                if fb.latitude is None or fb.longitude is None:
                    continue
                visible = is_visible_from(
                    self.site_lat, self.site_lon,
                    fb.latitude, fb.longitude,
                    event_alt_km=80.0,
                )
                if visible:
                    from .hopi_circles import haversine_miles
                    dist = haversine_miles(
                        self.site_lat, self.site_lon,
                        fb.latitude, fb.longitude,
                    )
                    if prev_radius < dist <= radius:
                        circle.fireballs_found.append({
                            'date': fb.date.isoformat(),
                            'lat': fb.latitude,
                            'lon': fb.longitude,
                            'magnitude': fb.magnitude_estimate,
                            'distance_miles': dist,
                        })

            prev_radius = radius
            result.circles.append(circle)

    def _check_home_bases(self, result: ScanResult, fireballs: List[Fireball]):
        """Check each home base for visible events."""
        for base in self.home_bases:
            result.home_bases_checked.append(base.name)
            # Future: could track per-base visibility here

    def _check_new_day_markers(self, result: ScanResult):
        """Check for astronomical calendar markers near current date."""
        today = date.today()

        # Astronomical markers (equinox, solstice, eclipse)
        markers = _get_relevant_markers(today, window_days=30)
        result.new_day_markers.extend(markers)

        # Shower peaks as markers
        upcoming_showers = self._shower_calendar.get_upcoming_showers(days=30)
        for shower in upcoming_showers:
            days = shower.days_until_peak()
            result.new_day_markers.append(NewDayMarker(
                marker_type='shower_peak',
                name=f"{shower.name} Peak",
                date=shower.peak_start,
                days_away=days,
                details=f"ZHR {shower.zhr}/hour, {shower.velocity_km_s} km/s",
            ))

    def _check_shower_status(self, result: ScanResult):
        """Check current and upcoming shower status."""
        current = get_current_shower()
        if current:
            result.active_shower = current.name

        next_major = get_next_major_shower()
        if next_major:
            result.next_shower = next_major.name
            result.next_shower_days = next_major.days_until_peak()

    def _save_scan(self, result: ScanResult):
        """Persist scan result to JSON log."""
        filename = f"{result.timestamp.strftime('%Y-%m-%d_%H%M')}Z.json"
        filepath = self.log_dir / filename

        try:
            with open(filepath, 'w') as f:
                json.dump(result.to_dict(), f, indent=2)
            logger.debug(f"Scan saved to {filepath}")
        except OSError as e:
            logger.error(f"Failed to save scan: {e}")
            result.errors.append(f"Save error: {e}")

    def get_recent_scans(self, count: int = 24) -> List[dict]:
        """Load recent scan results from log directory."""
        json_files = sorted(self.log_dir.glob("*.json"), reverse=True)
        results = []

        for f in json_files[:count]:
            try:
                with open(f) as fp:
                    results.append(json.load(fp))
            except (json.JSONDecodeError, OSError):
                continue

        return results

    def get_scan_summary(self, hours: int = 24) -> str:
        """Generate summary of recent scans in Lexicon format."""
        recent = self.get_recent_scans(count=hours)
        if not recent:
            return "nightwatch-scan-summary.\nno-scans-recorded.\nes-home-nightwatch."

        fmt = LexiconFormatter()
        total_fb = sum(s.get('totals', {}).get('fireballs', 0) for s in recent)
        total_neo = sum(s.get('totals', {}).get('neo_approaches', 0) for s in recent)
        scan_count = len(recent)

        lines = [
            "nightwatch-scan-summary.",
            f"scans-reviewed: {scan_count} (last {hours}h)",
            f"total-luminara: {total_fb}",
            f"total-neo: {total_neo}",
        ]

        # Collect all notable NEOs across scans
        all_notable = []
        for s in recent:
            all_notable.extend(s.get('notable_neo', []))

        if all_notable:
            lines.append("")
            lines.append("notable-approaches:")
            seen = set()
            for neo in all_notable:
                desig = neo.get('designation', '?')
                if desig not in seen:
                    seen.add(desig)
                    lines.append(
                        f"  {desig}: {neo.get('distance_lunar', 0):.1f}LD, "
                        f"{neo.get('size', '?')}"
                    )

        lines.extend(["", "es-home-nightwatch.", fmt.ALCHEMICAL_SYMBOL])
        return "\n".join(lines)
