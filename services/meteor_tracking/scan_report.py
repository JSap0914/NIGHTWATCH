"""
NIGHTWATCH Hourly Scan Report Generator
Produces structured reports from scan data, event journal, and Hopi circles.

Each hour, nightwatch scans. Each scan, a record.
Starting coords, then hopi circles, then home bases, then new days.
presa-nightwatch. velmu-scan.
"""

import logging
import time
from dataclasses import dataclass
from datetime import datetime, date, timedelta
from typing import Optional, List, Dict, Any, Tuple

from .event_journal import EventJournal, JournalEntry, ScanRecord
from .hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
)
from .shower_calendar import ShowerCalendar, get_next_major_shower
from .fireball_client import CNEOSClient, Fireball
from .trajectory import (
    calculate_trajectory,
    estimate_trajectory_from_single_point,
    is_visible_from,
    TrajectoryResult,
)

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# Background sporadic meteor rate (meteors/hour under ideal conditions)
SPORADIC_BACKGROUND_RATE = 6.0


@dataclass
class HopiCircleScan:
    """Results from scanning each Hopi circle ring."""
    circle_number: int
    radius_miles: float
    priority: int
    events_in_ring: List[JournalEntry]
    waypoints: List[Tuple[float, float]]
    notes: str


@dataclass
class ScanReport:
    """Complete hourly scan report."""
    report_id: str
    timestamp: datetime
    scan_duration_seconds: float

    # Home base
    home_lat: float
    home_lon: float
    home_name: str

    # Event summary
    total_fireballs_found: int
    new_fireballs: int
    brightest_magnitude: Optional[float]
    sources_checked: List[str]
    errors: List[str]

    # Hopi circles analysis
    hopi_circles: List[HopiCircleScan]
    total_search_area_sq_miles: float

    # Shower context
    active_showers: List[str]
    next_shower_name: Optional[str]
    next_shower_days: Optional[int]
    estimated_rate: float  # combined shower + sporadic rate

    # Journal stats
    journal_entries_24h: int
    journal_entries_7d: int
    scans_completed_24h: int

    def to_lexicon(self) -> str:
        """Format report in Lexicon style."""
        lines = []

        # Header
        lines.append("nightwatch-scan-report.")
        lines.append(f"varek: {self.timestamp.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"scan-duration: {self.scan_duration_seconds:.1f}s")
        lines.append("")

        # Starting coords
        lat_dir = "N" if self.home_lat >= 0 else "S"
        lon_dir = "W" if self.home_lon < 0 else "E"
        lines.append(f"starting-coords: {abs(self.home_lat):.1f}{lat_dir} {abs(self.home_lon):.1f}{lon_dir} ({self.home_name})")
        lines.append("")

        # Hopi circles
        lines.append("hopi-circles:")
        for hc in self.hopi_circles:
            event_count = len(hc.events_in_ring)
            marker = f" ** {event_count} event(s)" if event_count > 0 else ""
            lines.append(f"  circle-{hc.circle_number} P{hc.priority}: {hc.radius_miles:.0f}mi{marker}")
            if hc.notes:
                lines.append(f"    {hc.notes}")
        lines.append(f"  total-search-area: {self.total_search_area_sq_miles:.0f} sq mi")
        lines.append("")

        # Home bases
        lines.append("home-bases:")
        lines.append(f"  primary: {self.home_name}")
        lines.append(f"  fireballs-24h: {self.journal_entries_24h}")
        lines.append(f"  scans-24h: {self.scans_completed_24h}")
        lines.append("")

        # New days (upcoming events)
        lines.append("new-days:")
        if self.active_showers:
            for s in self.active_showers:
                lines.append(f"  active-shower: {s}")
        if self.next_shower_name:
            lines.append(f"  next-shower: {self.next_shower_name} ({self.next_shower_days}d)")
        lines.append(f"  estimated-rate: {self.estimated_rate:.1f}/hour")
        lines.append("")

        # Scan results
        lines.append("scan-results:")
        lines.append(f"  sources: {', '.join(self.sources_checked)}")
        lines.append(f"  fireballs-found: {self.total_fireballs_found}")
        lines.append(f"  new-detections: {self.new_fireballs}")
        if self.brightest_magnitude is not None:
            lines.append(f"  brightest: mag {self.brightest_magnitude:.1f}")
        if self.errors:
            lines.append(f"  errors: {len(self.errors)}")
            for e in self.errors:
                lines.append(f"    - {e}")
        lines.append("")

        # History
        lines.append("journal:")
        lines.append(f"  entries-24h: {self.journal_entries_24h}")
        lines.append(f"  entries-7d: {self.journal_entries_7d}")
        lines.append("")

        # Closing
        lines.append("es-home-nightwatch.")
        lines.append("presa-scan-complete.")

        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            'report_id': self.report_id,
            'timestamp': self.timestamp.isoformat(),
            'scan_duration_seconds': self.scan_duration_seconds,
            'home': {
                'lat': self.home_lat,
                'lon': self.home_lon,
                'name': self.home_name,
            },
            'events': {
                'total_found': self.total_fireballs_found,
                'new': self.new_fireballs,
                'brightest_magnitude': self.brightest_magnitude,
            },
            'sources_checked': self.sources_checked,
            'errors': self.errors,
            'hopi_circles': [
                {
                    'circle': hc.circle_number,
                    'radius_miles': hc.radius_miles,
                    'priority': hc.priority,
                    'events_count': len(hc.events_in_ring),
                }
                for hc in self.hopi_circles
            ],
            'showers': {
                'active': self.active_showers,
                'next_name': self.next_shower_name,
                'next_days': self.next_shower_days,
                'estimated_rate': self.estimated_rate,
            },
            'journal': {
                'entries_24h': self.journal_entries_24h,
                'entries_7d': self.journal_entries_7d,
                'scans_24h': self.scans_completed_24h,
            },
        }


class HourlyScanReporter:
    """
    Generates hourly scan reports for NIGHTWATCH.

    The scan follows the pattern:
    1. Starting coords (home base)
    2. Hopi circles (expanding outward, marking events along each ring)
    3. Home bases (status of observatory and watch windows)
    4. New days (upcoming showers, next opportunities)
    """

    def __init__(
        self,
        journal: EventJournal,
        home_lat: float = 39.5,
        home_lon: float = -117.0,
        home_name: str = "Nevada",
        hopi_initial_radius: float = 10.0,
        hopi_expansion: float = 2.0,
        hopi_max_radius: float = 100.0,
        hopi_num_circles: int = 5,
    ):
        self.journal = journal
        self.home_lat = home_lat
        self.home_lon = home_lon
        self.home_name = home_name
        self.hopi_initial_radius = hopi_initial_radius
        self.hopi_expansion = hopi_expansion
        self.hopi_max_radius = hopi_max_radius
        self.hopi_num_circles = hopi_num_circles
        self._shower_calendar = ShowerCalendar()

    def generate_report(
        self,
        fireballs: List[Fireball],
        known_ids: set,
        sources_checked: List[str],
        errors: List[str],
        scan_start_time: Optional[datetime] = None,
    ) -> ScanReport:
        """
        Generate a complete hourly scan report.

        Args:
            fireballs: Fireballs found in this scan
            known_ids: Set of previously known fireball IDs
            sources_checked: Which data sources were queried
            errors: Any errors during the scan
            scan_start_time: When the scan started (for duration calc)

        Returns:
            Complete ScanReport
        """
        now = datetime.utcnow()
        scan_start = scan_start_time or now
        duration = (now - scan_start).total_seconds()
        report_id = now.strftime("scan_%Y%m%d_%H%M%S")

        # Classify fireballs as new or known
        new_fireballs = []
        all_fireballs = []
        for fb in fireballs:
            fb_id = fb.fireball_id
            if fb_id not in known_ids:
                new_fireballs.append(fb)
            all_fireballs.append(fb)

        # Find brightest
        brightest = None
        for fb in all_fireballs:
            mag = fb.magnitude_estimate
            if mag is not None:
                if brightest is None or mag < brightest:
                    brightest = mag

        # Generate Hopi circles and distribute events
        pattern = generate_hopi_circles(
            self.home_lat, self.home_lon,
            initial_radius_miles=self.hopi_initial_radius,
            expansion_factor=self.hopi_expansion,
            max_radius_miles=self.hopi_max_radius,
            num_circles=self.hopi_num_circles,
        )

        hopi_scans = self._scan_hopi_circles(pattern, all_fireballs)

        # Shower context
        active_showers = [s.name for s in self._shower_calendar.get_active_showers()]
        next_shower = get_next_major_shower()

        # Estimate current meteor rate
        estimated_rate = SPORADIC_BACKGROUND_RATE
        for shower in self._shower_calendar.get_active_showers():
            estimated_rate += shower.zhr

        # Journal stats
        entries_24h = len(self.journal.get_entries(
            start=now - timedelta(hours=24),
            entry_type='fireball'
        ))
        entries_7d = len(self.journal.get_entries(
            start=now - timedelta(days=7),
            entry_type='fireball'
        ))
        scans_24h = len(self.journal.get_scans(
            start=now - timedelta(hours=24)
        ))

        # Record new fireballs in journal
        for fb in new_fireballs:
            self._record_fireball_to_journal(fb, report_id)

        # Record the scan itself
        scan_record = ScanRecord(
            scan_id=report_id,
            timestamp=now,
            duration_seconds=duration,
            sources_checked=sources_checked,
            fireballs_found=len(all_fireballs),
            new_fireballs=len(new_fireballs),
            active_windows=0,  # Updated by caller if needed
            errors=errors,
            next_shower=next_shower.name if next_shower else None,
            next_shower_days=next_shower.days_until_peak() if next_shower else None,
            sporadic_rate_estimate=estimated_rate,
        )
        self.journal.record_scan(scan_record)

        return ScanReport(
            report_id=report_id,
            timestamp=now,
            scan_duration_seconds=duration,
            home_lat=self.home_lat,
            home_lon=self.home_lon,
            home_name=self.home_name,
            total_fireballs_found=len(all_fireballs),
            new_fireballs=len(new_fireballs),
            brightest_magnitude=brightest,
            sources_checked=sources_checked,
            errors=errors,
            hopi_circles=hopi_scans,
            total_search_area_sq_miles=pattern.total_area_sq_miles,
            active_showers=active_showers,
            next_shower_name=next_shower.name if next_shower else None,
            next_shower_days=next_shower.days_until_peak() if next_shower else None,
            estimated_rate=estimated_rate,
            journal_entries_24h=entries_24h,
            journal_entries_7d=entries_7d,
            scans_completed_24h=scans_24h,
        )

    def _scan_hopi_circles(
        self,
        pattern: SearchPattern,
        fireballs: List[Fireball]
    ) -> List[HopiCircleScan]:
        """
        Distribute events across Hopi circle rings.

        Events are placed in the innermost ring that contains them.
        """
        hopi_scans = []

        # Track which fireballs have been assigned to inner circles
        assigned = set()

        prev_radius = 0.0
        for circle in pattern.circles:
            events_in_ring = []

            for fb in fireballs:
                if fb.fireball_id in assigned:
                    continue
                if fb.latitude is None or fb.longitude is None:
                    continue

                dist = haversine_miles(
                    self.home_lat, self.home_lon,
                    fb.latitude, fb.longitude
                )

                if dist <= circle.radius_miles and dist > prev_radius:
                    # Convert fireball to journal entry for the ring
                    entry = self._fireball_to_journal_entry(fb, "scan")
                    events_in_ring.append(entry)
                    assigned.add(fb.fireball_id)

            # Generate waypoints for this ring
            waypoints = generate_waypoints_on_circle(
                self.home_lat, self.home_lon,
                circle.radius_miles,
                num_points=8
            )

            # Generate notes
            notes = self._circle_notes(circle.priority, circle.radius_miles)

            hopi_scans.append(HopiCircleScan(
                circle_number=circle.priority,
                radius_miles=circle.radius_miles,
                priority=circle.priority,
                events_in_ring=events_in_ring,
                waypoints=waypoints,
                notes=notes,
            ))

            prev_radius = circle.radius_miles

        return hopi_scans

    def _circle_notes(self, priority: int, radius_miles: float) -> str:
        """Generate contextual notes for each circle."""
        if priority == 1:
            return "Observatory immediate sky - dark sky zone"
        elif priority == 2:
            return f"Inner watch zone - {radius_miles:.0f}mi radius"
        elif priority == 3:
            return f"Mid-range coverage - mountain ranges, valleys"
        elif priority == 4:
            return f"Extended coverage - regional fireball visibility"
        elif priority == 5:
            return f"Maximum range - horizon-to-horizon coverage"
        return f"Circle {priority} - {radius_miles:.0f}mi"

    def _fireball_to_journal_entry(
        self,
        fb: Fireball,
        scan_id: str
    ) -> JournalEntry:
        """Convert a Fireball to a JournalEntry."""
        distance = None
        visible = None

        if fb.latitude is not None and fb.longitude is not None:
            distance = haversine_miles(
                self.home_lat, self.home_lon,
                fb.latitude, fb.longitude
            )
            visible = is_visible_from(
                self.home_lat, self.home_lon,
                fb.latitude, fb.longitude,
                event_alt_km=fb.altitude_km or 80.0
            )

        trajectory = None
        if fb.velocity_km_s and fb.latitude and fb.longitude:
            trajectory = estimate_trajectory_from_single_point(
                fb.latitude, fb.longitude, fb.velocity_km_s
            )

        return JournalEntry(
            entry_id=fb.fireball_id,
            entry_type='fireball',
            timestamp=fb.date,
            latitude=fb.latitude,
            longitude=fb.longitude,
            magnitude=fb.magnitude_estimate,
            velocity_km_s=fb.velocity_km_s,
            altitude_km=fb.altitude_km,
            energy_kt=fb.calculated_total_impact_energy_kt,
            entry_direction=trajectory.entry_direction if trajectory else None,
            travel_direction=trajectory.travel_direction if trajectory else None,
            entry_angle_deg=trajectory.entry_angle_deg if trajectory else None,
            source='cneos',
            watch_window_id=scan_id,
            debris_likely=(
                fb.magnitude_estimate is not None
                and fb.magnitude_estimate < -8
            ),
            search_pattern_generated=False,
            prayer_generated=False,
            distance_from_home_mi=distance,
            visible_from_home=visible,
            raw_data=None,
            notes=None,
        )

    def _record_fireball_to_journal(self, fb: Fireball, scan_id: str) -> None:
        """Record a new fireball detection in the journal."""
        entry = self._fireball_to_journal_entry(fb, scan_id)
        self.journal.record_fireball(entry)
