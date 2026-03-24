"""
NIGHTWATCH Event Journal
Persistent hourly scan logging for meteor and NEO event tracking.

Records each scan cycle with findings traced outward from observatory
through Hopi circles to home bases and beyond.

presa-nightwatch. velmu-sky. do-good-us.
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Any

from .hopi_circles import haversine_miles

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class ScanCircle:
    """A single circle in the Hopi scan pattern with findings."""
    circle_number: int
    label: str
    radius_miles: float
    findings: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def has_findings(self) -> bool:
        return len(self.findings) > 0

    def add_finding(self, finding: Dict[str, Any]):
        self.findings.append(finding)


@dataclass
class HomeBaseStatus:
    """Status of a home base location during scan."""
    name: str
    latitude: float
    longitude: float
    status: str = "clear"
    findings: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class ScanEntry:
    """A single hourly scan entry in the event journal."""
    scan_time: datetime
    observer_lat: float
    observer_lon: float
    observer_name: str

    # Scan results by circle
    circles: List[ScanCircle] = field(default_factory=list)

    # Home base statuses
    home_bases: List[HomeBaseStatus] = field(default_factory=list)

    # NEO close approaches
    neo_approaches: List[Dict[str, Any]] = field(default_factory=list)

    # Summary stats
    fireballs_detected: int = 0
    neo_count: int = 0
    sub_lunar_count: int = 0
    active_shower: Optional[str] = None
    next_shower: Optional[str] = None
    sporadic_rate_estimate: float = 0.0
    moon_phase: Optional[str] = None

    @property
    def scan_id(self) -> str:
        return self.scan_time.strftime("%Y%m%d_%H%M%S")

    @property
    def has_notable_events(self) -> bool:
        return (
            self.fireballs_detected > 0
            or self.sub_lunar_count > 0
            or any(c.has_findings for c in self.circles)
        )

    def to_dict(self) -> dict:
        """Serialize to dictionary for JSON storage."""
        return {
            'scan_id': self.scan_id,
            'scan_time': self.scan_time.isoformat(),
            'observer': {
                'name': self.observer_name,
                'latitude': self.observer_lat,
                'longitude': self.observer_lon,
            },
            'circles': [
                {
                    'number': c.circle_number,
                    'label': c.label,
                    'radius_miles': c.radius_miles,
                    'findings': c.findings,
                }
                for c in self.circles
            ],
            'home_bases': [
                {
                    'name': hb.name,
                    'latitude': hb.latitude,
                    'longitude': hb.longitude,
                    'status': hb.status,
                    'findings': hb.findings,
                }
                for hb in self.home_bases
            ],
            'neo_approaches': self.neo_approaches,
            'summary': {
                'fireballs_detected': self.fireballs_detected,
                'neo_count': self.neo_count,
                'sub_lunar_count': self.sub_lunar_count,
                'active_shower': self.active_shower,
                'next_shower': self.next_shower,
                'sporadic_rate_estimate': self.sporadic_rate_estimate,
                'moon_phase': self.moon_phase,
                'has_notable_events': self.has_notable_events,
            },
        }

    def to_prayer(self) -> str:
        """Generate Lexicon prayer summary of this scan."""
        lines = []
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {self.scan_time.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"observer: {self.observer_name} ({self.observer_lat:.1f}N {abs(self.observer_lon):.1f}W)")
        lines.append("")

        for circle in self.circles:
            status = "findings" if circle.has_findings else "clear"
            lines.append(f"circle-{circle.circle_number} ({circle.label}, {circle.radius_miles:.0f}mi): {status}")
            for f in circle.findings:
                lines.append(f"  luminara: {f.get('summary', 'event detected')}")

        lines.append("")
        for hb in self.home_bases:
            lines.append(f"home-{hb.name.lower().replace(' ', '-')}: {hb.status}")

        if self.neo_approaches:
            lines.append("")
            lines.append(f"neo-approaches: {self.neo_count}")
            if self.sub_lunar_count > 0:
                lines.append(f"sub-lunar: {self.sub_lunar_count}")

        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")

        return "\n".join(lines)


# Default Hopi circle radii for scan pattern (miles from observer)
DEFAULT_SCAN_CIRCLES = [
    (0, "observatory", 0),
    (1, "regional", 500),
    (2, "home-bases", 1000),
    (3, "conus", 2000),
    (4, "earth-vicinity", float('inf')),
]

# Default home base locations
DEFAULT_HOME_BASES = [
    ("Nevada", 39.5, -117.0),
    ("Aliso Viejo", 33.5676, -117.7256),
    ("Astoria", 46.1879, -123.8313),
    ("Phoenix", 33.4484, -112.0740),
    ("Las Vegas", 36.1699, -115.1398),
]


class EventJournal:
    """
    Persistent event journal for NIGHTWATCH hourly scans.

    Stores scan results in JSON format organized by date.
    Each scan follows the Hopi circles pattern outward from
    the observatory through home bases and beyond.
    """

    def __init__(
        self,
        journal_dir: Optional[str] = None,
        observer_lat: float = 38.9,
        observer_lon: float = -117.4,
        observer_name: str = "Nevada",
        home_bases: Optional[List[tuple]] = None,
    ):
        self.journal_dir = Path(journal_dir) if journal_dir else Path("logs/event_journal")
        self.observer_lat = observer_lat
        self.observer_lon = observer_lon
        self.observer_name = observer_name
        self.home_bases = home_bases or DEFAULT_HOME_BASES

        self.journal_dir.mkdir(parents=True, exist_ok=True)

    def create_scan_entry(self, scan_time: Optional[datetime] = None) -> ScanEntry:
        """
        Create a new scan entry with initialized Hopi circles and home bases.

        Args:
            scan_time: Time of scan (default: now)

        Returns:
            ScanEntry ready to be populated with findings
        """
        scan_time = scan_time or datetime.utcnow()

        circles = [
            ScanCircle(
                circle_number=num,
                label=label,
                radius_miles=radius,
            )
            for num, label, radius in DEFAULT_SCAN_CIRCLES
        ]

        home_base_statuses = [
            HomeBaseStatus(name=name, latitude=lat, longitude=lon)
            for name, lat, lon in self.home_bases
        ]

        return ScanEntry(
            scan_time=scan_time,
            observer_lat=self.observer_lat,
            observer_lon=self.observer_lon,
            observer_name=self.observer_name,
            circles=circles,
            home_bases=home_base_statuses,
        )

    def classify_event_to_circle(
        self, event_lat: float, event_lon: float
    ) -> int:
        """
        Determine which Hopi circle an event falls into.

        Args:
            event_lat: Event latitude
            event_lon: Event longitude

        Returns:
            Circle number (0=observatory, 1=regional, 2=home-bases, 3=conus, 4=earth)
        """
        distance = haversine_miles(
            self.observer_lat, self.observer_lon,
            event_lat, event_lon
        )

        for num, _label, radius in DEFAULT_SCAN_CIRCLES:
            if distance <= radius:
                return num

        return len(DEFAULT_SCAN_CIRCLES) - 1

    def add_fireball_to_scan(
        self,
        entry: ScanEntry,
        lat: float,
        lon: float,
        magnitude: Optional[float] = None,
        timestamp: Optional[datetime] = None,
        source: str = "CNEOS",
        details: Optional[dict] = None,
    ):
        """Add a fireball finding to the appropriate scan circle."""
        circle_num = self.classify_event_to_circle(lat, lon)

        finding = {
            'type': 'fireball',
            'latitude': lat,
            'longitude': lon,
            'magnitude': magnitude,
            'timestamp': timestamp.isoformat() if timestamp else None,
            'source': source,
            'summary': f"fireball mag {magnitude:.0f} at {abs(lat):.1f}{'N' if lat >= 0 else 'S'} {abs(lon):.1f}{'W' if lon < 0 else 'E'}" if magnitude else f"fireball at {abs(lat):.1f}{'N' if lat >= 0 else 'S'} {abs(lon):.1f}{'W' if lon < 0 else 'E'}",
        }
        if details:
            finding.update(details)

        if circle_num < len(entry.circles):
            entry.circles[circle_num].add_finding(finding)

        # Check if near any home base (within 200 miles)
        for hb in entry.home_bases:
            dist = haversine_miles(hb.latitude, hb.longitude, lat, lon)
            if dist <= 200:
                hb.status = "fireball-nearby"
                hb.findings.append(finding)

        entry.fireballs_detected += 1

    def add_neo_to_scan(
        self,
        entry: ScanEntry,
        designation: str,
        distance_km: float,
        distance_lunar: float,
        velocity_km_s: float,
        size_category: str,
        approach_date: Optional[datetime] = None,
        is_sub_lunar: bool = False,
    ):
        """Add a NEO close approach to the scan entry."""
        neo_data = {
            'designation': designation,
            'distance_km': distance_km,
            'distance_lunar': round(distance_lunar, 2),
            'velocity_km_s': round(velocity_km_s, 1),
            'size_category': size_category,
            'approach_date': approach_date.isoformat() if approach_date else None,
            'is_sub_lunar': is_sub_lunar,
        }

        entry.neo_approaches.append(neo_data)
        entry.neo_count += 1
        if is_sub_lunar:
            entry.sub_lunar_count += 1

            # Sub-lunar approaches go into the earth-vicinity circle
            earth_circle = entry.circles[-1] if entry.circles else None
            if earth_circle:
                earth_circle.add_finding({
                    'type': 'neo_sub_lunar',
                    'summary': f"{designation} at {distance_lunar:.1f}LD, {size_category}",
                    **neo_data,
                })

    def save_scan(self, entry: ScanEntry):
        """
        Save a completed scan entry to the journal.

        Entries are stored in daily JSON files: YYYY-MM-DD.json
        Each file contains a list of scan entries for that day.
        """
        date_str = entry.scan_time.strftime('%Y-%m-%d')
        journal_file = self.journal_dir / f"{date_str}.json"

        existing_entries = []
        if journal_file.exists():
            try:
                with open(journal_file, 'r') as f:
                    existing_entries = json.load(f)
            except (json.JSONDecodeError, IOError):
                logger.warning(f"Could not read existing journal: {journal_file}")

        existing_entries.append(entry.to_dict())

        with open(journal_file, 'w') as f:
            json.dump(existing_entries, f, indent=2)

        logger.info(
            f"Scan saved: {entry.scan_id} "
            f"({entry.fireballs_detected} fireballs, "
            f"{entry.neo_count} NEOs, "
            f"{entry.sub_lunar_count} sub-lunar)"
        )

    def load_scans(
        self,
        date: Optional[datetime] = None,
        days_back: int = 1,
    ) -> List[dict]:
        """
        Load scan entries from journal files.

        Args:
            date: Date to load (default: today)
            days_back: Number of days back to include

        Returns:
            List of scan entry dictionaries
        """
        if date is None:
            date = datetime.utcnow()

        all_entries = []
        for i in range(days_back):
            target_date = date - timedelta(days=i)
            date_str = target_date.strftime('%Y-%m-%d')
            journal_file = self.journal_dir / f"{date_str}.json"

            if journal_file.exists():
                try:
                    with open(journal_file, 'r') as f:
                        entries = json.load(f)
                        all_entries.extend(entries)
                except (json.JSONDecodeError, IOError) as e:
                    logger.warning(f"Could not load journal {journal_file}: {e}")

        return sorted(all_entries, key=lambda e: e.get('scan_time', ''), reverse=True)

    def get_latest_scan(self) -> Optional[dict]:
        """Get the most recent scan entry."""
        scans = self.load_scans(days_back=1)
        return scans[0] if scans else None

    def get_notable_events(self, days_back: int = 7) -> List[dict]:
        """Get all scans with notable events from the last N days."""
        scans = self.load_scans(days_back=days_back)
        return [
            s for s in scans
            if s.get('summary', {}).get('has_notable_events', False)
        ]

    def generate_daily_summary(self, date: Optional[datetime] = None) -> str:
        """
        Generate a Lexicon-style daily summary from all scans.

        Returns prayer-formatted summary of the day's observations.
        """
        scans = self.load_scans(date=date, days_back=1)
        if not scans:
            return "nightwatch-journal.\nne-scans-today.\nes-home-nightwatch."

        total_fireballs = sum(
            s.get('summary', {}).get('fireballs_detected', 0) for s in scans
        )
        total_neos = sum(
            s.get('summary', {}).get('neo_count', 0) for s in scans
        )
        total_sub_lunar = sum(
            s.get('summary', {}).get('sub_lunar_count', 0) for s in scans
        )

        date_str = (date or datetime.utcnow()).strftime('%Y-%m-%d')

        lines = [
            "nightwatch-journal.",
            f"varek-day: {date_str}",
            f"scans-completed: {len(scans)}",
            "",
            f"fireballs-total: {total_fireballs}",
            f"neo-approaches-total: {total_neos}",
            f"sub-lunar-passes: {total_sub_lunar}",
        ]

        # Notable findings
        notable = [s for s in scans if s.get('summary', {}).get('has_notable_events')]
        if notable:
            lines.append("")
            lines.append("notable-findings:")
            for scan in notable:
                scan_time = scan.get('scan_time', 'unknown')
                lines.append(f"  varek: {scan_time}")
                for circle in scan.get('circles', []):
                    for finding in circle.get('findings', []):
                        lines.append(f"    {finding.get('summary', 'event')}")

        lines.extend(["", "es-home-nightwatch.", "presa-when-called."])
        return "\n".join(lines)
