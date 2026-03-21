"""
NIGHTWATCH Hourly Event Scanner Tests
Tests for the navigation pattern, event journal, and waypoint marking.

presa-nightwatch. velmu-test.
"""

import json
import os
import tempfile
import pytest
from datetime import datetime, timedelta
from dataclasses import asdict
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.event_journal import (
    EventJournal,
    JournalEntry,
    NavigationState,
    SourceResult,
    WaypointMark,
    ScanSource,
)
from services.meteor_tracking.hourly_scanner import (
    HourlyEventScanner,
    ScanConfig,
    DEFAULT_STARTING_LAT,
    DEFAULT_STARTING_LON,
    SCAN_WAYPOINTS_PER_CIRCLE,
)
from services.meteor_tracking.hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
)


# =============================================================================
# Event Journal Tests
# =============================================================================


class TestEventJournal:
    """Test event journal persistence and state management."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self.journal = EventJournal(journal_dir=self.tmpdir)

    def test_initialize_navigation(self):
        """Test navigation state initialization."""
        state = self.journal.initialize_navigation(
            starting_lat=39.5,
            starting_lon=-117.0,
            starting_name="Nevada",
        )
        assert state.starting_lat == 39.5
        assert state.starting_lon == -117.0
        assert state.starting_name == "Nevada"
        assert state.scan_day == 1
        assert state.current_circle_index == 0
        assert state.current_waypoint_index == 0
        assert len(state.home_bases) == 3  # Default home bases

    def test_save_and_load_navigation(self):
        """Test state persistence round-trip."""
        state = self.journal.initialize_navigation(39.5, -117.0, "Nevada")
        state.current_circle_index = 2
        state.current_waypoint_index = 5
        state.scan_day = 3
        self.journal.save_navigation_state(state)

        # Create new journal instance to force reload
        journal2 = EventJournal(journal_dir=self.tmpdir)
        loaded = journal2.load_navigation_state()

        assert loaded is not None
        assert loaded.current_circle_index == 2
        assert loaded.current_waypoint_index == 5
        assert loaded.scan_day == 3
        assert loaded.starting_lat == 39.5

    def test_advance_navigation_within_circle(self):
        """Test advancing waypoint index within a circle."""
        state = self.journal.initialize_navigation(39.5, -117.0)
        assert state.current_waypoint_index == 0
        assert state.current_circle_index == 0

        state = self.journal.advance_navigation(state, num_waypoints_per_circle=8)
        assert state.current_waypoint_index == 1
        assert state.current_circle_index == 0
        assert state.total_scans_today == 1

    def test_advance_navigation_completes_circle(self):
        """Test that completing all waypoints advances to next circle."""
        state = self.journal.initialize_navigation(39.5, -117.0)

        # Advance through all 8 waypoints
        for _ in range(8):
            state = self.journal.advance_navigation(state, num_waypoints_per_circle=8)

        assert state.current_circle_index == 1  # Moved to circle 2
        assert state.current_waypoint_index == 0  # Reset to start
        assert state.circles_completed == 1

    def test_advance_navigation_new_day(self):
        """Test day advancement after 24 scans."""
        state = self.journal.initialize_navigation(39.5, -117.0)

        for _ in range(24):
            state = self.journal.advance_navigation(state, num_waypoints_per_circle=8)

        assert state.scan_day == 2
        assert state.total_scans_today == 0

    def test_advance_navigation_home_base_check(self):
        """Test that home bases get checked when circles complete."""
        state = self.journal.initialize_navigation(39.5, -117.0)

        # Complete first circle (8 waypoints)
        for _ in range(8):
            state = self.journal.advance_navigation(state, num_waypoints_per_circle=8)

        assert state.home_bases_checked == 1

    def test_record_and_read_scan(self):
        """Test writing and reading journal entries."""
        entry = JournalEntry(
            scan_id="SCAN_20260321_120000",
            timestamp="2026-03-21T12:00:00",
            scan_type="hourly",
            navigation={"scan_day": 1, "circle": 0},
            source_results=[{
                "source": "cneos",
                "success": True,
                "event_count": 2,
            }],
            waypoints=[{
                "latitude": 39.5,
                "longitude": -117.0,
                "finding": "clear-sky",
            }],
            summary="nightwatch-scan. clear.",
            events_found=2,
        )

        self.journal.record_scan(entry)
        entries = self.journal.get_today_entries()

        assert len(entries) == 1
        assert entries[0].scan_id == "SCAN_20260321_120000"
        assert entries[0].events_found == 2

    def test_scan_count_today(self):
        """Test scan counting."""
        assert self.journal.get_scan_count_today() == 0

        for i in range(3):
            entry = JournalEntry(
                scan_id=f"SCAN_{i}",
                timestamp=datetime.now().isoformat(),
                scan_type="hourly",
                navigation={},
                source_results=[],
                waypoints=[],
                summary="test",
                events_found=0,
            )
            self.journal.record_scan(entry)

        assert self.journal.get_scan_count_today() == 3


class TestWaypointMark:
    """Test waypoint marking dataclass."""

    def test_coords_str_north_west(self):
        mark = WaypointMark(
            latitude=39.5,
            longitude=-117.0,
            circle_index=0,
            waypoint_index=0,
            radius_miles=5.0,
            bearing_deg=0.0,
            marked_at="2026-03-21T12:00:00",
        )
        assert "39.5000N" in mark.coords_str
        assert "117.0000W" in mark.coords_str

    def test_coords_str_south_east(self):
        mark = WaypointMark(
            latitude=-33.5,
            longitude=151.2,
            circle_index=1,
            waypoint_index=3,
            radius_miles=10.0,
            bearing_deg=135.0,
            marked_at="2026-03-21T12:00:00",
        )
        assert "33.5000S" in mark.coords_str
        assert "151.2000E" in mark.coords_str


class TestSourceResult:
    """Test source result dataclass."""

    def test_success_result(self):
        result = SourceResult(
            source=ScanSource.CNEOS.value,
            queried_at="2026-03-21T12:00:00",
            success=True,
            event_count=3,
            events=[{"date": "2026-03-20", "lat": 40.0, "lon": -100.0}],
        )
        assert result.source == "cneos"
        assert result.event_count == 3
        assert len(result.events) == 1

    def test_failure_result(self):
        result = SourceResult(
            source=ScanSource.AMS.value,
            queried_at="2026-03-21T12:00:00",
            success=False,
            event_count=0,
            error="Connection timeout",
        )
        assert not result.success
        assert result.error == "Connection timeout"


# =============================================================================
# Hourly Event Scanner Tests
# =============================================================================


class TestHourlyEventScanner:
    """Test the core hourly event scanner."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self.config = ScanConfig(
            starting_lat=39.5,
            starting_lon=-117.0,
            starting_name="Nevada",
            initial_radius_miles=5.0,
            expansion_factor=2.0,
            max_radius_miles=100.0,
            num_circles=4,
            waypoints_per_circle=8,
            cneos_enabled=False,  # Disable live queries for tests
            ams_enabled=False,
            noaa_enabled=False,
            neo_cad_enabled=False,
            journal_dir=self.tmpdir,
        )
        self.scanner = HourlyEventScanner(config=self.config)

    def test_initialization(self):
        """Test scanner initializes with correct pattern."""
        assert len(self.scanner._pattern.circles) == 4
        assert len(self.scanner._circle_waypoints) == 4
        assert len(self.scanner._circle_waypoints[0]) == 8

    def test_pattern_radii(self):
        """Test that circles expand correctly."""
        radii = [c.radius_miles for c in self.scanner._pattern.circles]
        assert radii[0] == 5.0
        assert radii[1] == 10.0   # 5 * 2
        assert radii[2] == 20.0   # 10 * 2
        assert radii[3] == 40.0   # 20 * 2

    def test_get_or_init_navigation(self):
        """Test navigation state initialization."""
        state = self.scanner.get_or_init_navigation()
        assert state.starting_lat == 39.5
        assert state.starting_lon == -117.0
        assert state.scan_day == 1

    def test_get_current_waypoint(self):
        """Test getting GPS coords for current waypoint."""
        state = self.scanner.get_or_init_navigation()
        wp = self.scanner.get_current_waypoint(state)

        assert wp is not None
        lat, lon = wp
        # First waypoint on first circle should be near starting coords
        dist = haversine_miles(39.5, -117.0, lat, lon)
        assert abs(dist - 5.0) < 1.0  # Within 1 mile of 5-mile radius

    def test_get_current_bearing(self):
        """Test bearing calculation for waypoints."""
        state = self.scanner.get_or_init_navigation()

        # Waypoint 0 should be at bearing 0 (north)
        bearing = self.scanner.get_current_bearing(state)
        assert bearing == 0.0

        # Advance to waypoint 2 (should be at 90°, east)
        state.current_waypoint_index = 2
        bearing = self.scanner.get_current_bearing(state)
        assert bearing == 90.0

    def test_get_current_radius(self):
        """Test radius for current circle."""
        state = self.scanner.get_or_init_navigation()
        assert self.scanner.get_current_radius(state) == 5.0

        state.current_circle_index = 2
        assert self.scanner.get_current_radius(state) == 20.0

    def test_mark_waypoint_clear(self):
        """Test marking a waypoint with no findings."""
        state = self.scanner.get_or_init_navigation()
        mark = self.scanner.mark_waypoint(state)

        assert mark.circle_index == 0
        assert mark.waypoint_index == 0
        assert mark.finding == "clear-sky"
        assert mark.radius_miles == 5.0
        assert mark.bearing_deg == 0.0

    def test_mark_waypoint_with_finding(self):
        """Test marking a waypoint with event data."""
        state = self.scanner.get_or_init_navigation()
        mark = self.scanner.mark_waypoint(
            state,
            finding="Fireball detected 150mi NE",
            event_id="FB_20260321_001",
        )

        assert "Fireball" in mark.finding
        assert mark.event_id == "FB_20260321_001"
        assert len(state.waypoints_marked) == 1

    def test_check_events_near_waypoint(self):
        """Test finding events within radius of waypoint."""
        events = [
            {"lat": 40.0, "lon": -117.5, "coords_str": "40.0N 117.5W"},
            {"lat": 50.0, "lon": -100.0, "coords_str": "50.0N 100.0W"},
            {"lat": 39.6, "lon": -117.1, "coords_str": "39.6N 117.1W"},
        ]

        nearby = self.scanner.check_events_near_waypoint(
            39.5, -117.0, events, radius_miles=50.0
        )

        # First and third events are close, second is far
        assert len(nearby) == 2
        assert all("distance_miles" in ev for ev in nearby)

    def test_check_events_near_home_bases(self):
        """Test event proximity to home bases."""
        state = self.scanner.get_or_init_navigation()
        events = [
            {"lat": 39.5, "lon": -117.0, "coords_str": "39.5N 117.0W"},  # Near Nevada
            {"lat": 33.6, "lon": -117.7, "coords_str": "33.6N 117.7W"},  # Near Aliso Viejo
        ]

        results = self.scanner.check_events_near_home_bases(state, events)
        assert "Nevada Home" in results
        assert "Aliso Viejo" in results

    def test_historic_fallback(self):
        """Test Chelyabinsk historic event fallback."""
        result = self.scanner.query_historic_fallback()

        assert result.success
        assert result.source == "historic"
        assert result.event_count == 1

        event = result.events[0]
        assert event["event_name"] == "Chelyabinsk Superbolide"
        assert event["lat"] == 54.8
        assert event["lon"] == 61.1
        assert event["energy_kt"] == 440.0
        assert event["velocity_km_s"] == 19.16
        assert event["diameter_m"] == 20.0
        assert "debris_field" in event
        assert event["debris_field"]["lake_chebarkul_lat"] == 54.965

    def test_get_scan_status(self):
        """Test status report generation."""
        status = self.scanner.get_scan_status()

        assert "nightwatch-scanner-status." in status
        assert "scan-day:" in status
        assert "current-position:" in status
        assert "es-home-nightwatch." in status

    def test_get_pattern_overview(self):
        """Test pattern overview generation."""
        overview = self.scanner.get_pattern_overview()

        assert "nightwatch-pattern-overview." in overview
        assert "starting-coords:" in overview
        assert "39.5N" in overview
        assert "117.0W" in overview
        assert "total-circles: 4" in overview
        assert "circle-1:" in overview
        assert "circle-4:" in overview


class TestHourlyEventScannerAsync:
    """Test async scan execution with mocked API calls."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self.config = ScanConfig(
            starting_lat=39.5,
            starting_lon=-117.0,
            starting_name="Nevada",
            initial_radius_miles=5.0,
            expansion_factor=2.0,
            max_radius_miles=100.0,
            num_circles=4,
            waypoints_per_circle=8,
            cneos_enabled=False,
            ams_enabled=False,
            noaa_enabled=False,
            neo_cad_enabled=False,
            journal_dir=self.tmpdir,
        )
        self.scanner = HourlyEventScanner(config=self.config)

    @pytest.mark.asyncio
    async def test_execute_hourly_scan_no_live_sources(self):
        """Test scan with all live sources disabled (historic fallback)."""
        entry = await self.scanner.execute_hourly_scan()

        assert entry.scan_id.startswith("SCAN_")
        assert entry.scan_type == "hourly"
        assert entry.events_found >= 1  # At least the historic fallback
        assert len(entry.waypoints) == 1
        assert "nightwatch-scan." in entry.summary

    @pytest.mark.asyncio
    async def test_execute_multiple_scans_advances_state(self):
        """Test that sequential scans advance navigation."""
        entry1 = await self.scanner.execute_hourly_scan()
        entry2 = await self.scanner.execute_hourly_scan()

        nav1 = entry1.navigation
        nav2 = entry2.navigation

        # Navigation should advance between scans - second scan records
        # a different waypoint position than the first
        wp1 = entry1.waypoints[0]
        wp2 = entry2.waypoints[0]
        assert wp1["waypoint_index"] != wp2["waypoint_index"] or wp1["circle_index"] != wp2["circle_index"]

    @pytest.mark.asyncio
    async def test_scan_records_to_journal(self):
        """Test that scans are recorded in the journal."""
        await self.scanner.execute_hourly_scan()
        await self.scanner.execute_hourly_scan()

        count = self.scanner._journal.get_scan_count_today()
        assert count == 2

    @pytest.mark.asyncio
    async def test_scan_with_nearby_events(self):
        """Test scan where events are near the current waypoint."""
        # Pre-populate a fireball near Nevada
        mock_fireball = MagicMock()
        mock_fireball.date = datetime(2026, 3, 21, 3, 0, 0)
        mock_fireball.latitude = 39.6
        mock_fireball.longitude = -117.1
        mock_fireball.altitude_km = 80.0
        mock_fireball.velocity_km_s = 20.0
        mock_fireball.total_radiated_energy_j = 1e12
        mock_fireball.calculated_total_impact_energy_kt = 0.1
        mock_fireball.magnitude_estimate = -8.0
        mock_fireball.coordinates_str = "39.6N 117.1W"

        async def mock_cneos_query(lookback_hours=24):
            return SourceResult(
                source="cneos",
                queried_at=datetime.utcnow().isoformat(),
                success=True,
                event_count=1,
                events=[{
                    "date": "2026-03-21T03:00:00",
                    "lat": 39.6,
                    "lon": -117.1,
                    "alt_km": 80.0,
                    "velocity_km_s": 20.0,
                    "magnitude_est": -8.0,
                    "coords_str": "39.6N 117.1W",
                }],
            )

        # Enable CNEOS and mock the query
        self.scanner.config.cneos_enabled = True
        self.scanner.query_cneos = mock_cneos_query

        entry = await self.scanner.execute_hourly_scan()

        assert entry.events_found >= 1
        # The waypoint should note nearby events
        waypoint = entry.waypoints[0]
        assert waypoint.get("finding") is not None


# =============================================================================
# Navigation Pattern Integration Tests
# =============================================================================


class TestNavigationPattern:
    """Integration tests for the full navigation pattern.

    starting_coords → hopi_circles → home_bases → new_days
    """

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self.config = ScanConfig(
            starting_lat=39.5,
            starting_lon=-117.0,
            starting_name="Nevada",
            initial_radius_miles=5.0,
            expansion_factor=2.0,
            max_radius_miles=100.0,
            num_circles=4,
            waypoints_per_circle=8,
            journal_dir=self.tmpdir,
            cneos_enabled=False,
            ams_enabled=False,
        )
        self.scanner = HourlyEventScanner(config=self.config)

    def test_starting_coords_are_center(self):
        """Starting coords should be the center of all circles."""
        for circle in self.scanner._pattern.circles:
            assert circle.center_lat == 39.5
            assert circle.center_lon == -117.0

    def test_waypoints_expand_outward(self):
        """Waypoints on successive circles should be farther from center."""
        distances = []
        for circle_idx, waypoints in enumerate(self.scanner._circle_waypoints):
            # Check first waypoint on each circle
            lat, lon = waypoints[0]
            dist = haversine_miles(39.5, -117.0, lat, lon)
            distances.append(dist)

        # Each circle should be farther than the previous
        for i in range(1, len(distances)):
            assert distances[i] > distances[i - 1]

    def test_full_circle_sweep_visits_all_directions(self):
        """Sweeping a full circle should visit all cardinal directions."""
        state = self.scanner.get_or_init_navigation()
        bearings = []

        for i in range(8):
            state.current_waypoint_index = i
            bearing = self.scanner.get_current_bearing(state)
            bearings.append(bearing)

        # Should cover 0, 45, 90, 135, 180, 225, 270, 315
        expected = [0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0]
        assert bearings == expected

    def test_home_bases_exist_in_default_config(self):
        """Default config should include Nevada, Aliso Viejo, Astoria."""
        state = self.scanner.get_or_init_navigation()
        base_names = [b["name"] for b in state.home_bases]

        assert "Nevada Home" in base_names
        assert "Aliso Viejo" in base_names
        assert "Astoria" in base_names

    def test_multi_day_progression(self):
        """Test that days advance after 24 scan cycles."""
        journal = EventJournal(journal_dir=self.tmpdir)
        state = journal.initialize_navigation(39.5, -117.0)

        # Simulate 48 scans (2 days)
        for _ in range(48):
            state = journal.advance_navigation(state, num_waypoints_per_circle=8)

        assert state.scan_day == 3  # Started at 1, advanced twice
        assert state.total_scans_today == 0  # Reset for new day

    def test_circle_completion_tracks(self):
        """Test that circle completions are tracked."""
        journal = EventJournal(journal_dir=self.tmpdir)
        state = journal.initialize_navigation(39.5, -117.0)

        # Complete 3 full circles (24 waypoints)
        for _ in range(24):
            state = journal.advance_navigation(state, num_waypoints_per_circle=8)

        assert state.circles_completed == 3
        assert state.current_circle_index == 3

    def test_waypoint_marks_accumulate(self):
        """Test that waypoint marks are accumulated in navigation state."""
        state = self.scanner.get_or_init_navigation()

        self.scanner.mark_waypoint(state, finding="clear-sky")
        self.scanner.mark_waypoint(state, finding="Fireball 200mi E")
        self.scanner.mark_waypoint(state, finding="clear-sky")

        assert len(state.waypoints_marked) == 3

    def test_golden_ratio_expansion(self):
        """Test that default config uses golden ratio for circle expansion."""
        golden_config = ScanConfig(
            expansion_factor=1.618,
            initial_radius_miles=5.0,
            num_circles=5,
            max_radius_miles=500.0,
            journal_dir=self.tmpdir,
        )
        scanner = HourlyEventScanner(config=golden_config)
        radii = [c.radius_miles for c in scanner._pattern.circles]

        # Verify golden ratio expansion
        for i in range(1, len(radii)):
            ratio = radii[i] / radii[i - 1]
            assert abs(ratio - 1.618) < 0.01


# =============================================================================
# Haversine and Geometry Tests
# =============================================================================


class TestScanGeometry:
    """Test geometric calculations used in scanning."""

    def test_waypoints_on_circle_count(self):
        """Test correct number of waypoints generated."""
        waypoints = generate_waypoints_on_circle(39.5, -117.0, 10.0, num_points=8)
        assert len(waypoints) == 8

    def test_waypoints_are_equidistant(self):
        """Test that waypoints are roughly equidistant from center."""
        waypoints = generate_waypoints_on_circle(39.5, -117.0, 10.0, num_points=8)

        distances = [
            haversine_miles(39.5, -117.0, lat, lon)
            for lat, lon in waypoints
        ]

        # All should be approximately 10 miles from center
        for d in distances:
            assert abs(d - 10.0) < 1.0

    def test_nearby_event_detection(self):
        """Test that events within radius are detected."""
        scanner = HourlyEventScanner(config=ScanConfig(
            journal_dir=tempfile.mkdtemp(),
            cneos_enabled=False,
            ams_enabled=False,
        ))

        events = [
            {"lat": 39.5, "lon": -117.0, "coords_str": "39.5N 117.0W"},  # 0 mi
            {"lat": 40.0, "lon": -117.0, "coords_str": "40.0N 117.0W"},  # ~35 mi
            {"lat": 45.0, "lon": -117.0, "coords_str": "45.0N 117.0W"},  # ~380 mi
        ]

        nearby_50 = scanner.check_events_near_waypoint(39.5, -117.0, events, 50.0)
        assert len(nearby_50) == 2

        nearby_500 = scanner.check_events_near_waypoint(39.5, -117.0, events, 500.0)
        assert len(nearby_500) == 3

    def test_events_with_missing_coords_skipped(self):
        """Test that events without coordinates are ignored."""
        scanner = HourlyEventScanner(config=ScanConfig(
            journal_dir=tempfile.mkdtemp(),
            cneos_enabled=False,
            ams_enabled=False,
        ))

        events = [
            {"lat": None, "lon": None, "coords_str": "unknown"},
            {"lat": 39.5, "lon": -117.0, "coords_str": "39.5N 117.0W"},
        ]

        nearby = scanner.check_events_near_waypoint(39.5, -117.0, events, 500.0)
        assert len(nearby) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
