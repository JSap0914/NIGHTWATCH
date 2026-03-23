"""
NIGHTWATCH Hourly Scan System Tests
Tests for scan traversal, event detection, and report generation.

presa-nightwatch. velmu-test.
"""

import json
import pytest
import tempfile
from datetime import datetime, date, timedelta
from pathlib import Path

from services.meteor_tracking.fireball_client import Fireball
from services.meteor_tracking.hourly_scan import (
    ScanLocation,
    ScanEvent,
    ScanCircleReport,
    HourlyScanReport,
    generate_scan_traversal,
    execute_local_scan,
    save_scan_report,
    load_scan_report,
    STARTING_COORDS,
    HOME_BASES,
    NEW_DAY_MARKERS,
)
from services.meteor_tracking.hopi_circles import haversine_miles


# ============================================================================
# Test ScanLocation
# ============================================================================

class TestScanLocation:
    """Test scan location data structure."""

    def test_starting_coords(self):
        """Test default starting coordinates (Nevada observatory)."""
        assert STARTING_COORDS.latitude == 38.9
        assert STARTING_COORDS.longitude == -117.4
        assert STARTING_COORDS.scan_level == "starting"
        assert STARTING_COORDS.distance_from_start_miles == 0.0

    def test_lexicon_str_north_west(self):
        """Test Lexicon formatting for N/W coordinates."""
        loc = ScanLocation(
            name="test", latitude=39.5, longitude=-117.0,
            scan_level="starting"
        )
        assert "39.5N" in loc.lexicon_str
        assert "117.0W" in loc.lexicon_str

    def test_lexicon_str_south_east(self):
        """Test Lexicon formatting for S/E coordinates."""
        loc = ScanLocation(
            name="southern", latitude=-33.5, longitude=151.2,
            scan_level="home_base"
        )
        assert "33.5S" in loc.lexicon_str
        assert "151.2E" in loc.lexicon_str

    def test_home_bases_defined(self):
        """Test that all home bases are defined."""
        assert len(HOME_BASES) >= 4
        names = [b.name for b in HOME_BASES]
        assert "astoria" in names
        assert "aliso-viejo" in names
        assert "phoenix" in names
        assert "las-vegas" in names

    def test_home_bases_are_home_base_level(self):
        """Test that all home bases have correct scan level."""
        for base in HOME_BASES:
            assert base.scan_level == "home_base"

    def test_new_day_markers(self):
        """Test date boundary markers exist."""
        assert len(NEW_DAY_MARKERS) >= 2
        for marker in NEW_DAY_MARKERS:
            assert marker.scan_level == "new_day"


# ============================================================================
# Test Scan Traversal Generation
# ============================================================================

class TestScanTraversal:
    """Test scan traversal order generation."""

    def test_traversal_starts_at_home(self):
        """Traversal must begin at starting coordinates."""
        traversal = generate_scan_traversal()
        assert traversal[0].scan_level == "starting"
        assert traversal[0].latitude == STARTING_COORDS.latitude
        assert traversal[0].longitude == STARTING_COORDS.longitude

    def test_traversal_order(self):
        """Test traversal follows: starting → hopi → home_base → new_day."""
        traversal = generate_scan_traversal()

        levels_seen = []
        for loc in traversal:
            if not levels_seen or levels_seen[-1] != loc.scan_level:
                levels_seen.append(loc.scan_level)

        # Starting must come first
        assert levels_seen[0] == "starting"
        # Hopi circles must come before home bases
        assert "hopi_circle" in levels_seen
        hopi_idx = levels_seen.index("hopi_circle")
        home_idx = levels_seen.index("home_base")
        assert hopi_idx < home_idx

    def test_hopi_circles_expand_outward(self):
        """Hopi circles must expand outward (increasing distance)."""
        traversal = generate_scan_traversal()

        hopi_points = [
            loc for loc in traversal
            if loc.scan_level == "hopi_circle"
        ]

        # Group by circle number
        circles = {}
        for pt in hopi_points:
            circles.setdefault(pt.circle_number, []).append(pt)

        # Each successive circle should have larger average distance
        prev_avg_dist = 0
        for circle_num in sorted(circles.keys()):
            pts = circles[circle_num]
            avg_dist = sum(p.distance_from_start_miles for p in pts) / len(pts)
            assert avg_dist > prev_avg_dist, (
                f"Circle {circle_num} avg dist {avg_dist:.1f} "
                f"not > previous {prev_avg_dist:.1f}"
            )
            prev_avg_dist = avg_dist

    def test_waypoints_per_circle(self):
        """Each circle should have the expected number of waypoints."""
        waypoints_per = 8
        traversal = generate_scan_traversal(waypoints_per_circle=waypoints_per)

        hopi_points = [
            loc for loc in traversal
            if loc.scan_level == "hopi_circle"
        ]

        circles = {}
        for pt in hopi_points:
            circles.setdefault(pt.circle_number, []).append(pt)

        for circle_num, pts in circles.items():
            assert len(pts) == waypoints_per, (
                f"Circle {circle_num} has {len(pts)} waypoints, expected {waypoints_per}"
            )

    def test_home_bases_sorted_by_distance(self):
        """Home bases should be sorted by distance from start."""
        traversal = generate_scan_traversal()

        bases = [loc for loc in traversal if loc.scan_level == "home_base"]
        distances = [b.distance_from_start_miles for b in bases]

        assert distances == sorted(distances), "Home bases not sorted by distance"

    def test_custom_start_location(self):
        """Test traversal with custom starting coordinates."""
        custom = ScanLocation(
            name="custom-start",
            latitude=46.0,
            longitude=-123.0,
            scan_level="starting",
        )
        traversal = generate_scan_traversal(start=custom)

        assert traversal[0].name == "custom-start"
        assert traversal[0].latitude == 46.0

    def test_custom_circle_parameters(self):
        """Test traversal with custom Hopi circle parameters."""
        traversal = generate_scan_traversal(
            hopi_initial_radius=25.0,
            hopi_num_circles=2,
            waypoints_per_circle=4,
        )

        hopi_points = [
            loc for loc in traversal
            if loc.scan_level == "hopi_circle"
        ]
        # 2 circles * 4 waypoints = 8 hopi points
        assert len(hopi_points) == 8

    def test_total_traversal_count(self):
        """Test total number of locations in traversal."""
        traversal = generate_scan_traversal(
            hopi_num_circles=4,
            waypoints_per_circle=8,
        )

        # 1 starting + (4 circles * 8 waypoints) + 4 home bases + 2 new day
        expected_min = 1 + 8 + 4 + 2  # At least this many (some circles may be capped)
        assert len(traversal) >= expected_min


# ============================================================================
# Test Local Scan Execution
# ============================================================================

class TestLocalScan:
    """Test local scan execution with provided data."""

    def test_empty_scan(self):
        """Test scan with no fireballs produces clean report."""
        report = execute_local_scan(
            fireballs=[],
            scan_time=datetime(2026, 3, 23, 16, 0, 0),
        )

        assert isinstance(report, HourlyScanReport)
        assert report.scan_id == "SCAN-20260323-1600"
        assert report.fireballs_detected == 0
        assert report.total_locations_checked > 0
        assert len(report.circle_reports) > 0

    def test_scan_with_visible_fireball(self):
        """Test scan detects a fireball visible from starting coords."""
        # Fireball near Nevada
        fb = Fireball(
            date=datetime(2026, 3, 23, 14, 0, 0),
            latitude=39.0,
            longitude=-117.0,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )

        report = execute_local_scan(
            fireballs=[fb],
            scan_time=datetime(2026, 3, 23, 16, 0, 0),
        )

        assert report.fireballs_detected > 0
        # Should be visible from starting coords at minimum
        starting_report = report.circle_reports[0]
        assert starting_report.scan_level == "starting"

    def test_scan_with_distant_fireball(self):
        """Test scan handles fireball too far to see."""
        # Fireball in Australia - not visible from Nevada
        fb = Fireball(
            date=datetime(2026, 3, 23, 14, 0, 0),
            latitude=-33.0,
            longitude=151.0,
            altitude_km=30.0,  # Low altitude, far away
            velocity_km_s=15.0,
            total_radiated_energy_j=1e10,
            calculated_total_impact_energy_kt=0.01,
        )

        report = execute_local_scan(
            fireballs=[fb],
            scan_time=datetime(2026, 3, 23, 16, 0, 0),
        )

        # Should not be visible from Nevada
        starting_report = report.circle_reports[0]
        fb_events = [
            e for e in starting_report.events_found
            if e.event_type == "fireball"
        ]
        assert len(fb_events) == 0

    def test_scan_with_null_coords_fireball(self):
        """Test scan handles fireball with missing coordinates."""
        fb = Fireball(
            date=datetime(2026, 3, 23, 14, 0, 0),
            latitude=None,
            longitude=None,
            altitude_km=None,
            velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None,
        )

        # Should not crash
        report = execute_local_scan(
            fireballs=[fb],
            scan_time=datetime(2026, 3, 23, 16, 0, 0),
        )
        assert report.fireballs_detected == 0

    def test_scan_neo_tracking(self):
        """Test NEO count appears in report."""
        report = execute_local_scan(
            fireballs=[],
            neo_count=15,
            hazardous_neo_count=3,
        )

        assert report.neos_tracked == 15

    def test_scan_reports_circle_structure(self):
        """Test that circle reports follow scan order."""
        report = execute_local_scan(fireballs=[])

        levels = [cr.scan_level for cr in report.circle_reports]
        # Starting must come first
        assert levels[0] == "starting"
        # Should have hopi circles
        assert "hopi_circle" in levels

    def test_multiple_fireballs(self):
        """Test scan with multiple fireballs."""
        fireballs = [
            Fireball(
                date=datetime(2026, 3, 23, 10 + i, 0, 0),
                latitude=38.0 + i,
                longitude=-116.0 - i,
                altitude_km=80.0,
                velocity_km_s=20.0,
                total_radiated_energy_j=1e11 * (i + 1),
                calculated_total_impact_energy_kt=0.01 * (i + 1),
            )
            for i in range(3)
        ]

        report = execute_local_scan(
            fireballs=fireballs,
            scan_time=datetime(2026, 3, 23, 16, 0, 0),
        )

        # At least some should be detected
        assert report.fireballs_detected > 0


# ============================================================================
# Test Scan Report Output
# ============================================================================

class TestScanReport:
    """Test scan report generation and serialization."""

    def _make_report(self, **kwargs) -> HourlyScanReport:
        """Helper to create a test report."""
        defaults = dict(
            fireballs=[],
            scan_time=datetime(2026, 3, 23, 16, 0, 0),
        )
        defaults.update(kwargs)
        return execute_local_scan(**defaults)

    def test_prayer_output(self):
        """Test Lexicon prayer generation."""
        report = self._make_report()
        prayer = report.to_prayer()

        assert "nightwatch-scan." in prayer
        assert "varek:" in prayer
        assert "scan-id: SCAN-20260323-1600" in prayer
        assert "starting-coords:" in prayer
        assert "presa-nightwatch." in prayer
        assert "velmu-sky." in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer

    def test_prayer_includes_events(self):
        """Test prayer includes detected events."""
        fb = Fireball(
            date=datetime(2026, 3, 23, 14, 0, 0),
            latitude=39.0,
            longitude=-117.0,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )
        report = self._make_report(fireballs=[fb])
        prayer = report.to_prayer()

        assert "fireball" in prayer.lower()

    def test_to_dict_serializable(self):
        """Test report serializes to valid JSON-compatible dict."""
        report = self._make_report()
        d = report.to_dict()

        # Should be JSON-serializable
        json_str = json.dumps(d)
        assert len(json_str) > 0

        # Key fields
        assert d['scan_id'] == "SCAN-20260323-1600"
        assert 'circle_reports' in d
        assert 'total_locations_checked' in d

    def test_save_and_load_report(self):
        """Test saving and loading scan report."""
        report = self._make_report()

        with tempfile.TemporaryDirectory() as tmpdir:
            filepath = save_scan_report(report, directory=tmpdir)
            assert Path(filepath).exists()

            loaded = load_scan_report(filepath)
            assert loaded['scan_id'] == report.scan_id
            assert loaded['total_locations_checked'] == report.total_locations_checked

    def test_scan_id_format(self):
        """Test scan ID format."""
        report = self._make_report()
        assert report.scan_id.startswith("SCAN-")
        assert "20260323" in report.scan_id

    def test_shower_info_in_report(self):
        """Test that shower calendar data appears in report."""
        report = self._make_report()
        # Should have shower data (either active or next)
        assert report.active_showers is not None
        # Next shower should be identified
        # (depends on current date, but should not crash)


# ============================================================================
# Test ScanEvent
# ============================================================================

class TestScanEvent:
    """Test scan event data structure."""

    def test_event_lexicon_str(self):
        """Test event Lexicon formatting."""
        loc = ScanLocation(
            name="test-loc", latitude=39.0, longitude=-117.0,
            scan_level="starting"
        )
        event = ScanEvent(
            event_type="fireball",
            timestamp=datetime(2026, 3, 23, 14, 0),
            location=loc,
            summary="Bright fireball detected",
            details="Magnitude -8",
            severity="notable",
        )

        lex = event.lexicon_str
        assert "fireball" in lex
        assert "notable" in lex.lower()
        assert "Bright fireball detected" in lex

    def test_info_severity_no_bracket(self):
        """Test that info severity doesn't add brackets."""
        loc = ScanLocation(
            name="test", latitude=0, longitude=0, scan_level="starting"
        )
        event = ScanEvent(
            event_type="clear_sky",
            timestamp=datetime.now(),
            location=loc,
            summary="All clear",
            details="No events",
            severity="info",
        )

        lex = event.lexicon_str
        assert "[info]" not in lex


# ============================================================================
# Test CNEOS Coordinate Parsing Fix
# ============================================================================

class TestCNEOSCoordinateParsing:
    """Test the fixed CNEOS lat/lon direction parsing."""

    def test_parse_coordinate_north(self):
        """N direction should give positive latitude."""
        from services.meteor_tracking.fireball_client import CNEOSClient
        client = CNEOSClient.__new__(CNEOSClient)
        result = client._parse_coordinate("28.3", "N", negative_direction="S")
        assert result == 28.3

    def test_parse_coordinate_south(self):
        """S direction should give negative latitude."""
        from services.meteor_tracking.fireball_client import CNEOSClient
        client = CNEOSClient.__new__(CNEOSClient)
        result = client._parse_coordinate("28.3", "S", negative_direction="S")
        assert result == -28.3

    def test_parse_coordinate_east(self):
        """E direction should give positive longitude."""
        from services.meteor_tracking.fireball_client import CNEOSClient
        client = CNEOSClient.__new__(CNEOSClient)
        result = client._parse_coordinate("163.5", "E", negative_direction="W")
        assert result == 163.5

    def test_parse_coordinate_west(self):
        """W direction should give negative longitude."""
        from services.meteor_tracking.fireball_client import CNEOSClient
        client = CNEOSClient.__new__(CNEOSClient)
        result = client._parse_coordinate("117.0", "W", negative_direction="W")
        assert result == -117.0

    def test_parse_coordinate_none_value(self):
        """None value should return None."""
        from services.meteor_tracking.fireball_client import CNEOSClient
        client = CNEOSClient.__new__(CNEOSClient)
        result = client._parse_coordinate(None, "N", negative_direction="S")
        assert result is None

    def test_parse_coordinate_none_direction(self):
        """None direction should return absolute value."""
        from services.meteor_tracking.fireball_client import CNEOSClient
        client = CNEOSClient.__new__(CNEOSClient)
        result = client._parse_coordinate("39.5", None, negative_direction="S")
        assert result == 39.5

    def test_parse_full_cneos_row(self):
        """Test parsing a complete CNEOS API row with direction fields."""
        from services.meteor_tracking.fireball_client import CNEOSClient
        client = CNEOSClient.__new__(CNEOSClient)

        # Simulate CNEOS API response format
        data = {
            'fields': ['date', 'energy', 'impact-e', 'lat', 'lat-dir',
                       'lon', 'lon-dir', 'alt', 'vel'],
            'data': [
                ['2026-03-20 14:30:00', '2.1', '0.058', '28.3', 'N',
                 '117.0', 'W', '31.2', '15.6'],
            ]
        }

        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1

        fb = fireballs[0]
        assert fb.latitude == 28.3  # N = positive
        assert fb.longitude == -117.0  # W = negative
        assert fb.altitude_km == 31.2
        assert fb.velocity_km_s == 15.6

    def test_parse_southern_hemisphere(self):
        """Test parsing coordinates in Southern hemisphere."""
        from services.meteor_tracking.fireball_client import CNEOSClient
        client = CNEOSClient.__new__(CNEOSClient)

        data = {
            'fields': ['date', 'energy', 'impact-e', 'lat', 'lat-dir',
                       'lon', 'lon-dir', 'alt', 'vel'],
            'data': [
                ['2026-03-20 08:00:00', '1.5', '0.03', '33.5', 'S',
                 '151.2', 'E', '45.0', '22.0'],
            ]
        }

        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1

        fb = fireballs[0]
        assert fb.latitude == -33.5  # S = negative
        assert fb.longitude == 151.2  # E = positive


# ============================================================================
# Test NEO Client Data Structures
# ============================================================================

class TestNEODataStructures:
    """Test NEO client data structures (no network calls)."""

    def test_neo_size_class(self):
        """Test NEO size classification."""
        from services.meteor_tracking.neo_client import NearEarthObject

        small = NearEarthObject(
            neo_id="1", name="Test", absolute_magnitude_h=25,
            estimated_diameter_min_m=3, estimated_diameter_max_m=7,
            is_potentially_hazardous=False,
            close_approach_date=datetime.now(),
            relative_velocity_km_s=10,
            miss_distance_km=1e6, miss_distance_lunar=2.6,
            orbiting_body="Earth"
        )
        assert small.size_class == "small"

        large = NearEarthObject(
            neo_id="2", name="Big", absolute_magnitude_h=20,
            estimated_diameter_min_m=300, estimated_diameter_max_m=500,
            is_potentially_hazardous=True,
            close_approach_date=datetime.now(),
            relative_velocity_km_s=15,
            miss_distance_km=1e6, miss_distance_lunar=2.6,
            orbiting_body="Earth"
        )
        assert large.size_class == "large"

    def test_neo_threat_description(self):
        """Test NEO threat level description."""
        from services.meteor_tracking.neo_client import NearEarthObject

        close = NearEarthObject(
            neo_id="1", name="Close", absolute_magnitude_h=25,
            estimated_diameter_min_m=5, estimated_diameter_max_m=10,
            is_potentially_hazardous=False,
            close_approach_date=datetime.now(),
            relative_velocity_km_s=10,
            miss_distance_km=300000, miss_distance_lunar=0.8,
            orbiting_body="Earth"
        )
        assert "sub-lunar" in close.threat_description

        distant = NearEarthObject(
            neo_id="2", name="Far", absolute_magnitude_h=25,
            estimated_diameter_min_m=5, estimated_diameter_max_m=10,
            is_potentially_hazardous=False,
            close_approach_date=datetime.now(),
            relative_velocity_km_s=10,
            miss_distance_km=1e7, miss_distance_lunar=25,
            orbiting_body="Earth"
        )
        assert "distant" in distant.threat_description

    def test_neo_energy_estimate(self):
        """Test kinetic energy estimation."""
        from services.meteor_tracking.neo_client import NearEarthObject

        neo = NearEarthObject(
            neo_id="1", name="Test", absolute_magnitude_h=25,
            estimated_diameter_min_m=10, estimated_diameter_max_m=10,
            is_potentially_hazardous=False,
            close_approach_date=datetime.now(),
            relative_velocity_km_s=20,
            miss_distance_km=1e6, miss_distance_lunar=2.6,
            orbiting_body="Earth"
        )
        energy = neo.energy_estimate_kt
        assert energy is not None
        assert energy > 0

    def test_neo_lexicon_str(self):
        """Test NEO Lexicon formatting."""
        from services.meteor_tracking.neo_client import NearEarthObject

        neo = NearEarthObject(
            neo_id="1", name="(2026 AB1)", absolute_magnitude_h=25,
            estimated_diameter_min_m=50, estimated_diameter_max_m=100,
            is_potentially_hazardous=True,
            close_approach_date=datetime.now(),
            relative_velocity_km_s=15.3,
            miss_distance_km=1e6, miss_distance_lunar=2.6,
            orbiting_body="Earth"
        )
        lex = neo.lexicon_str
        assert "neo-approach" in lex
        assert "(2026 AB1)" in lex
        assert "hazardous" in lex
        assert "lunar-distances" in lex

    def test_neo_summary_lexicon(self):
        """Test NEO summary Lexicon formatting."""
        from services.meteor_tracking.neo_client import NearEarthObject, NEOSummary

        neo = NearEarthObject(
            neo_id="1", name="(2026 AB1)", absolute_magnitude_h=25,
            estimated_diameter_min_m=50, estimated_diameter_max_m=100,
            is_potentially_hazardous=True,
            close_approach_date=datetime.now(),
            relative_velocity_km_s=15,
            miss_distance_km=500000, miss_distance_lunar=1.3,
            orbiting_body="Earth"
        )

        summary = NEOSummary(
            start_date=date(2026, 3, 23),
            end_date=date(2026, 3, 24),
            total_count=12,
            hazardous_count=2,
            closest_approach=neo,
            largest_object=neo,
            objects=[neo],
        )

        lex = summary.lexicon_str
        assert "neo-scan" in lex
        assert "total-objects: 12" in lex
        assert "hazardous-count: 2" in lex
        assert "closest:" in lex


# ============================================================================
# Test Integration: Scan with Real-like Data
# ============================================================================

class TestScanIntegration:
    """Integration tests for the full hourly scan flow."""

    def test_full_scan_flow_no_events(self):
        """Test complete scan flow with no events."""
        report = execute_local_scan(
            fireballs=[],
            neo_count=0,
            scan_time=datetime(2026, 3, 23, 16, 0, 0),
        )

        # Generate prayer
        prayer = report.to_prayer()
        assert len(prayer) > 100

        # Serialize
        d = report.to_dict()
        json_str = json.dumps(d)
        assert len(json_str) > 0

    def test_full_scan_flow_with_events(self):
        """Test complete scan with fireball detection through hopi circles."""
        # Fireball ~100mi from observatory
        fb = Fireball(
            date=datetime(2026, 3, 23, 15, 30, 0),
            latitude=40.5,
            longitude=-118.0,
            altitude_km=70.0,
            velocity_km_s=25.0,
            total_radiated_energy_j=5e12,
            calculated_total_impact_energy_kt=0.1,
        )

        report = execute_local_scan(
            fireballs=[fb],
            neo_count=8,
            hazardous_neo_count=1,
            scan_time=datetime(2026, 3, 23, 16, 0, 0),
        )

        assert report.fireballs_detected > 0
        assert report.neos_tracked == 8

        # Prayer should mention the fireball
        prayer = report.to_prayer()
        assert "fireball" in prayer.lower()

    def test_scan_save_load_roundtrip(self):
        """Test complete save/load roundtrip."""
        fb = Fireball(
            date=datetime(2026, 3, 23, 14, 0, 0),
            latitude=39.0,
            longitude=-117.0,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )

        report = execute_local_scan(
            fireballs=[fb],
            scan_time=datetime(2026, 3, 23, 16, 0, 0),
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            filepath = save_scan_report(report, directory=tmpdir)
            loaded = load_scan_report(filepath)

            assert loaded['scan_id'] == report.scan_id
            assert loaded['fireballs_detected'] == report.fireballs_detected
            assert loaded['total_locations_checked'] == report.total_locations_checked

    def test_historic_fireball_quadrantids_2026(self):
        """Test scan with simulated Quadrantids 2026 fireball (historic trace)."""
        # Simulated bright Quadrantids fireball over Nevada, Jan 4 2026
        fb = Fireball(
            date=datetime(2026, 1, 4, 2, 34, 0),
            latitude=39.5,
            longitude=-117.2,
            altitude_km=25.0,
            velocity_km_s=41.0,  # Quadrantid velocity
            total_radiated_energy_j=1e13,  # Very bright
            calculated_total_impact_energy_kt=0.5,
        )

        report = execute_local_scan(
            fireballs=[fb],
            scan_time=datetime(2026, 1, 4, 3, 0, 0),
        )

        assert report.fireballs_detected > 0

        # Should be visible from starting coords (very close)
        starting_events = report.circle_reports[0].events_found
        fb_events = [e for e in starting_events if e.event_type == "fireball"]
        assert len(fb_events) > 0

        # Check severity - should be significant (magnitude < -10)
        assert any(e.severity in ("notable", "significant") for e in fb_events)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
