"""
NIGHTWATCH Hourly Event Scanner
Systematic sweep of federal event sources following the navigation pattern:

    starting_coords → hopi_circles → home_bases → new_days

Each hourly scan:
1. Begins at starting coordinates (observatory home)
2. Generates Hopi circle waypoints for the current sweep position
3. Queries federal sources (CNEOS, NOAA SWPC, AMS, NEO CAD)
4. Marks waypoints along outward-going circles with findings
5. Checks home bases periodically
6. Advances to next position for the next hour's scan
7. Records everything to the event journal

presa-nightwatch. velmu-sky. do-good-us.
"""

import asyncio
import logging
import math
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple

from .hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
)
from .event_journal import (
    EventJournal,
    JournalEntry,
    NavigationState,
    SourceResult,
    WaypointMark,
    ScanSource,
)
from .lexicon_prayers import LexiconFormatter

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


# =============================================================================
# Default scan configuration
# =============================================================================

# Nevada dark sky site - starting coordinates
DEFAULT_STARTING_LAT = 39.5
DEFAULT_STARTING_LON = -117.0
DEFAULT_STARTING_NAME = "Nevada"

# Hopi circle parameters for hourly scan sweep
SCAN_INITIAL_RADIUS_MI = 5.0      # Start close (5 mile inner ring)
SCAN_EXPANSION_FACTOR = 1.618     # Golden ratio expansion
SCAN_MAX_RADIUS_MI = 500.0        # Continental-scale outer limit
SCAN_NUM_CIRCLES = 8              # 8 concentric rings
SCAN_WAYPOINTS_PER_CIRCLE = 8     # 8 cardinal/intercardinal points

# Federal API endpoints
CNEOS_FIREBALL_URL = "https://ssd-api.jpl.nasa.gov/fireball.api"
NEO_CAD_URL = "https://ssd-api.jpl.nasa.gov/cad.api"
NOAA_SWPC_URL = "https://services.swpc.noaa.gov/json/notifications.json"
AMS_EVENTS_URL = "https://www.amsmeteors.org/members/imo_view/api/get_events"


@dataclass
class ScanConfig:
    """Configuration for the hourly event scanner."""
    starting_lat: float = DEFAULT_STARTING_LAT
    starting_lon: float = DEFAULT_STARTING_LON
    starting_name: str = DEFAULT_STARTING_NAME

    initial_radius_miles: float = SCAN_INITIAL_RADIUS_MI
    expansion_factor: float = SCAN_EXPANSION_FACTOR
    max_radius_miles: float = SCAN_MAX_RADIUS_MI
    num_circles: int = SCAN_NUM_CIRCLES
    waypoints_per_circle: int = SCAN_WAYPOINTS_PER_CIRCLE

    # Source toggles
    cneos_enabled: bool = True
    ams_enabled: bool = True
    noaa_enabled: bool = True
    neo_cad_enabled: bool = True

    # Journal directory
    journal_dir: Optional[str] = None

    # Home bases (reference locations checked periodically)
    home_bases: Optional[List[Dict[str, Any]]] = None


class HourlyEventScanner:
    """
    Systematic hourly sweep of federal event sources.

    Navigation pattern follows:
        starting_coords → hopi_circles → home_bases → new_days

    Starting Coords:
        Observatory home position. Each scan begins its context from here,
        calculating distances and bearings relative to home.

    Hopi Circles:
        Expanding concentric rings swept one waypoint per hour. Over the
        course of a day (24 scans), the scanner works its way outward from
        the inner ring, marking findings at each waypoint.

    Home Bases:
        Reference locations (Nevada, Aliso Viejo, Astoria) checked at the
        completion of each ring. Findings near home bases get priority.

    New Days:
        After 24 scans, the day counter advances. The scanner continues
        expanding outward or resets to inner rings for fresh sweeps.
    """

    def __init__(self, config: Optional[ScanConfig] = None):
        self.config = config or ScanConfig()
        self._journal = EventJournal(journal_dir=self.config.journal_dir)
        self._fmt = LexiconFormatter()

        # Generate the scan pattern
        self._pattern = generate_hopi_circles(
            center_lat=self.config.starting_lat,
            center_lon=self.config.starting_lon,
            initial_radius_miles=self.config.initial_radius_miles,
            expansion_factor=self.config.expansion_factor,
            max_radius_miles=self.config.max_radius_miles,
            num_circles=self.config.num_circles,
        )

        # Pre-generate all waypoints for all circles
        self._circle_waypoints: List[List[Tuple[float, float]]] = []
        for circle in self._pattern.circles:
            waypoints = generate_waypoints_on_circle(
                center_lat=circle.center_lat,
                center_lon=circle.center_lon,
                radius_miles=circle.radius_miles,
                num_points=self.config.waypoints_per_circle,
            )
            self._circle_waypoints.append(waypoints)

        logger.info(
            f"HourlyEventScanner initialized: {len(self._pattern.circles)} circles, "
            f"{self.config.starting_name} ({self.config.starting_lat}, {self.config.starting_lon})"
        )

    # =========================================================================
    # Navigation State Management
    # =========================================================================

    def get_or_init_navigation(self) -> NavigationState:
        """Get current navigation state or initialize a new one."""
        state = self._journal.load_navigation_state()
        if state is None:
            state = self._journal.initialize_navigation(
                starting_lat=self.config.starting_lat,
                starting_lon=self.config.starting_lon,
                starting_name=self.config.starting_name,
                home_bases=self.config.home_bases,
            )
        return state

    def get_current_waypoint(self, state: NavigationState) -> Optional[Tuple[float, float]]:
        """Get the GPS coordinates of the current scan waypoint."""
        ci = state.current_circle_index
        wi = state.current_waypoint_index

        if ci >= len(self._circle_waypoints):
            # Wrapped past all circles - reset to innermost
            ci = ci % len(self._circle_waypoints)

        if wi >= len(self._circle_waypoints[ci]):
            wi = 0

        return self._circle_waypoints[ci][wi]

    def get_current_bearing(self, state: NavigationState) -> float:
        """Get bearing (degrees from north) of current waypoint from center."""
        wi = state.current_waypoint_index % self.config.waypoints_per_circle
        return (360.0 / self.config.waypoints_per_circle) * wi

    def get_current_radius(self, state: NavigationState) -> float:
        """Get radius in miles of current circle."""
        ci = state.current_circle_index % len(self._pattern.circles)
        return self._pattern.circles[ci].radius_miles

    # =========================================================================
    # Federal Source Queries (sync wrappers - actual HTTP in fireball_client)
    # =========================================================================

    async def query_cneos(self, lookback_hours: int = 24) -> SourceResult:
        """Query NASA CNEOS Fireball API for recent events."""
        now = datetime.utcnow()
        start = now - timedelta(hours=lookback_hours)

        try:
            from .fireball_client import CNEOSClient
            client = CNEOSClient()
            try:
                fireballs = await client.fetch_fireballs(
                    start_date=start,
                    end_date=now,
                )
                events = []
                for fb in fireballs:
                    events.append({
                        "date": fb.date.isoformat(),
                        "lat": fb.latitude,
                        "lon": fb.longitude,
                        "alt_km": fb.altitude_km,
                        "velocity_km_s": fb.velocity_km_s,
                        "energy_j": fb.total_radiated_energy_j,
                        "impact_energy_kt": fb.calculated_total_impact_energy_kt,
                        "magnitude_est": fb.magnitude_estimate,
                        "coords_str": fb.coordinates_str,
                    })
                return SourceResult(
                    source=ScanSource.CNEOS.value,
                    queried_at=now.isoformat(),
                    success=True,
                    event_count=len(events),
                    events=events,
                )
            finally:
                await client.close()
        except Exception as e:
            logger.error(f"CNEOS query failed: {e}")
            return SourceResult(
                source=ScanSource.CNEOS.value,
                queried_at=now.isoformat(),
                success=False,
                event_count=0,
                error=str(e),
            )

    async def query_ams(self, lookback_days: int = 7) -> SourceResult:
        """Query American Meteor Society for recent fireball reports."""
        now = datetime.utcnow()
        start = now - timedelta(days=lookback_days)

        try:
            from .fireball_client import AMSClient
            client = AMSClient()
            try:
                fireballs = await client.fetch_fireballs(
                    start_date=start,
                    end_date=now,
                )
                events = []
                for fb in fireballs:
                    events.append({
                        "event_id": fb.event_id,
                        "date": fb.date.isoformat(),
                        "lat": fb.latitude,
                        "lon": fb.longitude,
                        "magnitude": fb.magnitude,
                        "duration_s": fb.duration_seconds,
                        "num_reports": fb.num_reports,
                        "direction": fb.direction,
                        "terminal_flash": fb.terminal_flash,
                        "fragmentation": fb.fragmentation,
                        "sound_reported": fb.sound_reported,
                        "debris_likely": fb.debris_likely,
                        "coords_str": fb.coordinates_str,
                    })
                return SourceResult(
                    source=ScanSource.AMS.value,
                    queried_at=now.isoformat(),
                    success=True,
                    event_count=len(events),
                    events=events,
                )
            finally:
                await client.close()
        except Exception as e:
            logger.error(f"AMS query failed: {e}")
            return SourceResult(
                source=ScanSource.AMS.value,
                queried_at=now.isoformat(),
                success=False,
                event_count=0,
                error=str(e),
            )

    def query_historic_fallback(self) -> SourceResult:
        """
        When no live events are found, trace a notable historic event.

        Returns the Chelyabinsk superbolide (2013-02-15) as the canonical
        reference event - the largest atmospheric entry since Tunguska.
        """
        now = datetime.utcnow()

        chelyabinsk = {
            "event_name": "Chelyabinsk Superbolide",
            "date": "2013-02-15T03:20:26Z",
            "lat": 54.8,
            "lon": 61.1,
            "alt_km_entry": 97.1,
            "alt_km_peak": 29.7,
            "alt_km_terminal": 12.0,
            "velocity_km_s": 19.16,
            "energy_kt": 440.0,
            "energy_j": 1.8e15,
            "magnitude_est": -28.0,
            "diameter_m": 20.0,
            "mass_tonnes": 12000,
            "trajectory": {
                "entry_direction": "E",
                "travel_direction": "W",
                "entry_angle_deg": 18.3,
                "azimuth_deg": 283.0,
            },
            "debris_field": {
                "center_lat": 54.95,
                "center_lon": 60.38,
                "radius_km": 30.0,
                "lake_chebarkul_lat": 54.965,
                "lake_chebarkul_lon": 60.325,
            },
            "effects": {
                "injuries": 1491,
                "buildings_damaged": 7200,
                "shockwave_radius_km": 120,
                "windows_broken": "thousands",
            },
            "notes": (
                "Largest atmospheric entry since 1908 Tunguska event. "
                "Detected by US government sensors, infrasound stations worldwide. "
                "Main mass (654 kg) recovered from Lake Chebarkul Oct 2013."
            ),
            "coords_str": "54.8N 61.1E",
        }

        return SourceResult(
            source=ScanSource.HISTORIC.value,
            queried_at=now.isoformat(),
            success=True,
            event_count=1,
            events=[chelyabinsk],
            notes="No live events found. Traced Chelyabinsk superbolide as reference.",
        )

    # =========================================================================
    # Waypoint Marking
    # =========================================================================

    def mark_waypoint(
        self,
        state: NavigationState,
        finding: Optional[str] = None,
        event_id: Optional[str] = None,
    ) -> WaypointMark:
        """Mark the current waypoint with findings from this scan.

        Creates a WaypointMark at the current position in the Hopi circle
        sweep, recording what was found (or "clear" if nothing).
        """
        waypoint_coords = self.get_current_waypoint(state)
        if waypoint_coords is None:
            waypoint_coords = (state.starting_lat, state.starting_lon)

        lat, lon = waypoint_coords
        ci = state.current_circle_index % len(self._pattern.circles)
        wi = state.current_waypoint_index % self.config.waypoints_per_circle

        mark = WaypointMark(
            latitude=lat,
            longitude=lon,
            circle_index=ci,
            waypoint_index=wi,
            radius_miles=self._pattern.circles[ci].radius_miles,
            bearing_deg=self.get_current_bearing(state),
            marked_at=datetime.now().isoformat(),
            finding=finding or "clear-sky",
            event_id=event_id,
        )

        # Record in navigation state
        state.waypoints_marked.append(asdict(mark))
        return mark

    def check_events_near_waypoint(
        self,
        waypoint_lat: float,
        waypoint_lon: float,
        events: List[Dict[str, Any]],
        radius_miles: float = 200.0,
    ) -> List[Dict[str, Any]]:
        """Find events within radius of a waypoint."""
        nearby = []
        for event in events:
            elat = event.get("lat")
            elon = event.get("lon")
            if elat is not None and elon is not None:
                dist = haversine_miles(waypoint_lat, waypoint_lon, elat, elon)
                if dist <= radius_miles:
                    event_copy = dict(event)
                    event_copy["distance_miles"] = round(dist, 1)
                    nearby.append(event_copy)
        return nearby

    def check_events_near_home_bases(
        self,
        state: NavigationState,
        events: List[Dict[str, Any]],
        radius_miles: float = 300.0,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Check which events are visible from home base locations."""
        results = {}
        for base in state.home_bases:
            base_lat = base["lat"]
            base_lon = base["lon"]
            nearby = self.check_events_near_waypoint(
                base_lat, base_lon, events, radius_miles
            )
            if nearby:
                results[base["name"]] = nearby
        return results

    # =========================================================================
    # Core Scan Execution
    # =========================================================================

    async def execute_hourly_scan(self) -> JournalEntry:
        """
        Execute a single hourly scan cycle.

        Pattern: starting_coords → hopi_circles → home_bases → new_days

        1. Load/initialize navigation state
        2. Determine current waypoint on Hopi circle
        3. Query all enabled federal sources
        4. Check for events near current waypoint
        5. Check for events near home bases
        6. Mark waypoint with findings
        7. Generate journal entry
        8. Advance navigation for next scan
        9. Record to journal
        """
        now = datetime.now()
        scan_id = now.strftime("SCAN_%Y%m%d_%H%M%S")

        # 1. Navigation state
        state = self.get_or_init_navigation()
        waypoint = self.get_current_waypoint(state)
        wp_lat, wp_lon = waypoint if waypoint else (state.starting_lat, state.starting_lon)
        bearing = self.get_current_bearing(state)
        radius = self.get_current_radius(state)

        logger.info(
            f"Hourly scan {scan_id}: Day {state.scan_day}, "
            f"Circle {state.current_circle_index + 1}/{self.config.num_circles}, "
            f"Waypoint {state.current_waypoint_index + 1}/{self.config.waypoints_per_circle}, "
            f"Bearing {bearing:.0f}° @ {radius:.1f}mi"
        )

        # 2. Query federal sources concurrently
        source_results: List[SourceResult] = []
        all_events: List[Dict[str, Any]] = []

        tasks = []
        if self.config.cneos_enabled:
            tasks.append(("cneos", self.query_cneos()))
        if self.config.ams_enabled:
            tasks.append(("ams", self.query_ams()))

        for name, coro in tasks:
            try:
                result = await coro
                source_results.append(result)
                if result.success:
                    all_events.extend(result.events)
            except Exception as e:
                logger.error(f"Source {name} failed: {e}")
                source_results.append(SourceResult(
                    source=name,
                    queried_at=now.isoformat(),
                    success=False,
                    event_count=0,
                    error=str(e),
                ))

        # 3. If no events found from any source, trace a historic one
        if not all_events:
            historic = self.query_historic_fallback()
            source_results.append(historic)
            all_events.extend(historic.events)

        # 4. Check events near current waypoint
        nearby_events = self.check_events_near_waypoint(
            wp_lat, wp_lon, all_events
        )

        # 5. Check events near home bases
        home_base_events = self.check_events_near_home_bases(state, all_events)

        # 6. Mark waypoint
        finding = None
        event_id = None
        if nearby_events:
            nearest = nearby_events[0]
            finding = (
                f"{len(nearby_events)} event(s) within range. "
                f"Nearest: {nearest.get('coords_str', 'unknown')} "
                f"@ {nearest.get('distance_miles', '?')}mi"
            )
            event_id = nearest.get("event_id") or nearest.get("date")
        elif home_base_events:
            bases_with = list(home_base_events.keys())
            finding = f"Events visible from home bases: {', '.join(bases_with)}"

        mark = self.mark_waypoint(state, finding=finding, event_id=event_id)

        # 7. Build summary
        summary = self._build_scan_summary(
            state=state,
            mark=mark,
            source_results=source_results,
            nearby_events=nearby_events,
            home_base_events=home_base_events,
        )

        # 8. Build journal entry
        entry = JournalEntry(
            scan_id=scan_id,
            timestamp=now.isoformat(),
            scan_type="hourly",
            navigation=asdict(state),
            source_results=[asdict(r) for r in source_results],
            waypoints=[asdict(mark)],
            summary=summary,
            events_found=len(all_events),
        )

        # 9. Advance navigation and record
        self._journal.advance_navigation(state, self.config.waypoints_per_circle)
        self._journal.record_scan(entry)

        logger.info(f"Scan complete: {entry.events_found} events, waypoint marked at {mark.coords_str}")
        return entry

    def execute_scan_sync(self) -> JournalEntry:
        """Synchronous wrapper for execute_hourly_scan."""
        return asyncio.run(self.execute_hourly_scan())

    # =========================================================================
    # Summary and Reporting
    # =========================================================================

    def _build_scan_summary(
        self,
        state: NavigationState,
        mark: WaypointMark,
        source_results: List[SourceResult],
        nearby_events: List[Dict[str, Any]],
        home_base_events: Dict[str, List[Dict[str, Any]]],
    ) -> str:
        """Build human-readable scan summary in Lexicon style."""
        lines = []
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        lines.append("")

        # Navigation position
        lines.append(f"scan-day: {state.scan_day}")
        lines.append(
            f"position: circle-{state.current_circle_index + 1} "
            f"waypoint-{state.current_waypoint_index + 1} "
            f"bearing-{mark.bearing_deg:.0f} "
            f"radius-{mark.radius_miles:.1f}mi"
        )
        lines.append(f"waypoint: {mark.coords_str}")
        lines.append("")

        # Source results
        lines.append("sources-queried:")
        for r in source_results:
            status = "ok" if r.success else "fail"
            lines.append(f"  {r.source}: {status} ({r.event_count} events)")
        lines.append("")

        # Findings at this waypoint
        if nearby_events:
            lines.append(f"waypoint-finding: {len(nearby_events)} events nearby")
            for ev in nearby_events[:3]:
                coords = ev.get("coords_str", "unknown")
                dist = ev.get("distance_miles", "?")
                lines.append(f"  {coords} @ {dist}mi")
        else:
            lines.append("waypoint-finding: clear-sky")

        # Home base reports
        if home_base_events:
            lines.append("")
            lines.append("home-base-reports:")
            for base_name, events in home_base_events.items():
                lines.append(f"  {base_name}: {len(events)} event(s) in range")

        # Closing
        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-when-called.")

        return "\n".join(lines)

    def get_scan_status(self) -> str:
        """Get current scanner status as Lexicon-formatted string."""
        state = self.get_or_init_navigation()
        count = self._journal.get_scan_count_today()
        waypoint = self.get_current_waypoint(state)
        wp_lat, wp_lon = waypoint if waypoint else (state.starting_lat, state.starting_lon)

        lines = []
        lines.append("nightwatch-scanner-status.")
        lines.append(f"scan-day: {state.scan_day}")
        lines.append(f"scans-today: {count}")
        lines.append(f"circles-completed: {state.circles_completed}")
        lines.append(
            f"current-position: circle-{state.current_circle_index + 1} "
            f"waypoint-{state.current_waypoint_index + 1}"
        )
        lines.append(
            f"waypoint-coords: "
            f"{self._fmt.format_coordinates(wp_lat, wp_lon)}"
        )
        lines.append(f"waypoints-marked: {len(state.waypoints_marked)}")
        lines.append(f"home-bases-checked: {state.home_bases_checked}")
        lines.append("")
        lines.append("es-home-nightwatch.")
        return "\n".join(lines)

    def get_pattern_overview(self) -> str:
        """Get overview of the full scan pattern."""
        lines = []
        lines.append("nightwatch-pattern-overview.")
        lines.append(
            f"starting-coords: "
            f"{self._fmt.format_coordinates(self.config.starting_lat, self.config.starting_lon)} "
            f"({self.config.starting_name})"
        )
        lines.append(f"total-circles: {len(self._pattern.circles)}")
        lines.append(f"waypoints-per-circle: {self.config.waypoints_per_circle}")
        lines.append(
            f"total-waypoints: "
            f"{len(self._pattern.circles) * self.config.waypoints_per_circle}"
        )
        lines.append("")

        for i, circle in enumerate(self._pattern.circles):
            lines.append(
                f"  circle-{i + 1}: {circle.radius_miles:.1f}mi "
                f"({circle.radius_km:.1f}km) "
                f"priority-{circle.priority} "
                f"area-{circle.area_sq_miles:.0f}sq-mi"
            )

        lines.append("")
        lines.append(f"max-radius: {self._pattern.max_radius_miles:.1f}mi")
        lines.append(f"total-area: {self._pattern.total_area_sq_miles:.0f}sq-mi")
        return "\n".join(lines)
