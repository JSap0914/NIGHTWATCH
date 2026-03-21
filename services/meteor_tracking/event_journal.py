"""
NIGHTWATCH Event Journal
Persistent log of hourly scan findings, fireball events, and waypoint marks.

Each scan cycle is recorded as a JournalEntry with:
- Timestamp and scan parameters
- Federal source results (CNEOS, NOAA, AMS)
- Navigation pattern state (starting coords → circles → home bases)
- Waypoint marks along outward-going circles
"""

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, date
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


class ScanSource(Enum):
    """Federal data sources queried during hourly scans."""
    CNEOS = "cneos"           # NASA CNEOS Fireball API
    AMS = "ams"               # American Meteor Society
    NOAA_SWPC = "noaa_swpc"   # NOAA Space Weather Prediction Center
    NEO_CAD = "neo_cad"       # NASA NEO Close Approach Data
    HISTORIC = "historic"     # Traced historic event (fallback)


@dataclass
class SourceResult:
    """Result from querying a single federal source."""
    source: str
    queried_at: str
    success: bool
    event_count: int
    events: List[Dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None
    notes: Optional[str] = None


@dataclass
class WaypointMark:
    """A marked waypoint along an outward-going circle.

    Waypoints are GPS coordinates generated on Hopi circle perimeters,
    marked with findings or observations during the scan sweep.
    """
    latitude: float
    longitude: float
    circle_index: int       # Which concentric circle (0 = innermost)
    waypoint_index: int     # Position on circle (0 = north, clockwise)
    radius_miles: float     # Distance from center
    bearing_deg: float      # Bearing from center (0 = N, 90 = E)
    marked_at: str          # ISO timestamp
    finding: Optional[str] = None   # What was found/noted at this waypoint
    event_id: Optional[str] = None  # Link to a specific event

    @property
    def coords_str(self) -> str:
        lat_dir = "N" if self.latitude >= 0 else "S"
        lon_dir = "W" if self.longitude < 0 else "E"
        return f"{abs(self.latitude):.4f}{lat_dir} {abs(self.longitude):.4f}{lon_dir}"


@dataclass
class NavigationState:
    """Tracks progression through the scan navigation pattern.

    Pattern: starting_coords → hopi_circles → home_bases → new_days

    - starting_coords: Observatory home position (scan origin)
    - hopi_circles: Current circle being swept (expands outward)
    - home_bases: Known reference points checked during sweep
    - new_days: Day counter for multi-day scan campaigns
    """
    # Starting coordinates (observatory home)
    starting_lat: float
    starting_lon: float
    starting_name: str

    # Current position in hopi circle sweep
    current_circle_index: int = 0     # Which ring we're on
    current_waypoint_index: int = 0   # Position on current ring
    circles_completed: int = 0        # Total rings fully swept

    # Home bases - reference points checked during sweep
    home_bases: List[Dict[str, Any]] = field(default_factory=list)
    home_bases_checked: int = 0

    # Day tracking for multi-day campaigns
    scan_day: int = 1
    day_started: Optional[str] = None
    total_scans_today: int = 0

    # Waypoints marked during outward sweep
    waypoints_marked: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class JournalEntry:
    """A single hourly scan entry in the event journal."""
    scan_id: str
    timestamp: str
    scan_type: str          # "hourly", "manual", "alert_triggered"
    navigation: Dict[str, Any]
    source_results: List[Dict[str, Any]]
    waypoints: List[Dict[str, Any]]
    summary: str
    events_found: int
    prayer: Optional[str] = None


class EventJournal:
    """
    Persistent event journal for NIGHTWATCH hourly scans.

    Stores scan results, navigation state, and waypoint marks
    in a JSON-lines file for efficient append-only writes.
    """

    def __init__(self, journal_dir: Optional[str] = None):
        if journal_dir:
            self._dir = Path(journal_dir)
        else:
            self._dir = Path.home() / ".nightwatch" / "journal"
        self._dir.mkdir(parents=True, exist_ok=True)

        # Navigation state persistence
        self._state_file = self._dir / "navigation_state.json"
        self._navigation: Optional[NavigationState] = None

    @property
    def journal_file(self) -> Path:
        """Current day's journal file."""
        today = date.today().isoformat()
        return self._dir / f"scan_{today}.jsonl"

    def load_navigation_state(self) -> Optional[NavigationState]:
        """Load persisted navigation state."""
        if self._navigation:
            return self._navigation

        if not self._state_file.exists():
            return None

        try:
            with open(self._state_file, 'r') as f:
                data = json.load(f)
            self._navigation = NavigationState(**data)
            return self._navigation
        except (json.JSONDecodeError, TypeError, KeyError) as e:
            logger.warning(f"Could not load navigation state: {e}")
            return None

    def save_navigation_state(self, state: NavigationState):
        """Persist navigation state."""
        self._navigation = state
        with open(self._state_file, 'w') as f:
            json.dump(asdict(state), f, indent=2, default=str)

    def initialize_navigation(
        self,
        starting_lat: float,
        starting_lon: float,
        starting_name: str = "Nevada",
        home_bases: Optional[List[Dict[str, Any]]] = None
    ) -> NavigationState:
        """Initialize or reset navigation state for a new campaign."""
        now = datetime.now()

        default_home_bases = home_bases or [
            {"name": "Nevada Home", "lat": 39.5, "lon": -117.0,
             "type": "primary"},
            {"name": "Aliso Viejo", "lat": 33.5676, "lon": -117.7256,
             "type": "reference"},
            {"name": "Astoria", "lat": 46.1879, "lon": -123.8313,
             "type": "reference"},
        ]

        state = NavigationState(
            starting_lat=starting_lat,
            starting_lon=starting_lon,
            starting_name=starting_name,
            current_circle_index=0,
            current_waypoint_index=0,
            circles_completed=0,
            home_bases=default_home_bases,
            home_bases_checked=0,
            scan_day=1,
            day_started=now.isoformat(),
            total_scans_today=0,
            waypoints_marked=[],
        )
        self.save_navigation_state(state)
        return state

    def advance_navigation(self, state: NavigationState, num_waypoints_per_circle: int = 8) -> NavigationState:
        """Advance to the next position in the scan pattern.

        Progression: move along current circle's waypoints, then expand
        to next circle, check home bases periodically, advance day count.
        """
        state.current_waypoint_index += 1
        state.total_scans_today += 1

        # Completed a full circle?
        if state.current_waypoint_index >= num_waypoints_per_circle:
            state.current_waypoint_index = 0
            state.current_circle_index += 1
            state.circles_completed += 1

            # Check a home base every time we complete a circle
            if state.home_bases:
                state.home_bases_checked = min(
                    state.home_bases_checked + 1,
                    len(state.home_bases)
                )

        # New day check (24 scans = 1 day at hourly rate)
        if state.total_scans_today >= 24:
            state.scan_day += 1
            state.total_scans_today = 0
            state.day_started = datetime.now().isoformat()

        self.save_navigation_state(state)
        return state

    def record_scan(self, entry: JournalEntry):
        """Append a scan entry to today's journal."""
        with open(self.journal_file, 'a') as f:
            f.write(json.dumps(asdict(entry), default=str) + "\n")
        logger.info(
            f"Journal entry {entry.scan_id}: {entry.events_found} events, "
            f"{len(entry.waypoints)} waypoints marked"
        )

    def get_today_entries(self) -> List[JournalEntry]:
        """Read all entries from today's journal."""
        if not self.journal_file.exists():
            return []

        entries = []
        with open(self.journal_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        data = json.loads(line)
                        entries.append(JournalEntry(**data))
                    except (json.JSONDecodeError, TypeError):
                        continue
        return entries

    def get_scan_count_today(self) -> int:
        """Count scans performed today."""
        if not self.journal_file.exists():
            return 0
        count = 0
        with open(self.journal_file, 'r') as f:
            for line in f:
                if line.strip():
                    count += 1
        return count

    def get_recent_events(self, hours: int = 24) -> List[Dict[str, Any]]:
        """Get all events found in recent scans."""
        events = []
        for entry in self.get_today_entries():
            for result in entry.source_results:
                if result.get("success") and result.get("events"):
                    events.extend(result["events"])
        return events
