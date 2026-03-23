"""
NIGHTWATCH Meteor Tracking Service Tests
presa-nightwatch. velmu-test.

Comprehensive coverage: trajectory, hopi circles, fireball parsing,
watch management, lexicon prayers, and full integration flows.
"""

import json
import math
import pytest
import tempfile
from datetime import datetime, date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

# Import meteor tracking components
from services.meteor_tracking.fireball_client import (
    Fireball, CNEOSClient, AMSClient, AMSFireball,
)
from services.meteor_tracking.shower_calendar import (
    ShowerCalendar,
    MeteorShower,
    get_current_shower,
    get_next_major_shower,
)
from services.meteor_tracking.trajectory import (
    Vector,
    calculate_trajectory,
    estimate_trajectory_from_single_point,
    is_visible_from,
    get_visibility_radius_km,
    TrajectoryResult,
)
from services.meteor_tracking.hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
    SearchCircle,
)
from services.meteor_tracking.watch_manager import (
    WatchManager,
    WatchWindow,
    WatchIntensity,
    WatchRequestParser,
)
from services.meteor_tracking.lexicon_prayers import (
    generate_prayer_of_finding,
    generate_prayer_of_watching,
    generate_status_prayer,
    LexiconFormatter,
)


class TestFireball:
    """Test Fireball dataclass."""

    def test_magnitude_estimate(self):
        """Test magnitude estimation from energy."""
        fb = Fireball(
            date=datetime.now(),
            latitude=39.5,
            longitude=-117.0,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,  # High energy = bright
            calculated_total_impact_energy_kt=0.1
        )
        assert fb.magnitude_estimate is not None
        assert fb.magnitude_estimate < -5  # Should be bright

    def test_coordinates_str(self):
        """Test coordinate formatting."""
        fb = Fireball(
            date=datetime.now(),
            latitude=39.5,
            longitude=-117.0,
            altitude_km=None,
            velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None
        )
        assert fb.coordinates_str == "39.5N 117.0W"

    def test_fireball_id(self):
        """Test unique ID generation."""
        fb = Fireball(
            date=datetime(2026, 1, 4, 2, 34, 0),
            latitude=39.5,
            longitude=-117.0,
            altitude_km=None,
            velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None
        )
        assert "20260104" in fb.fireball_id


class TestFireballEdgeCases:
    """Test Fireball edge cases."""

    def test_magnitude_estimate_none_when_no_energy(self):
        """Magnitude should be None when no energy data."""
        fb = Fireball(
            date=datetime.now(), latitude=39.5, longitude=-117.0,
            altitude_km=80.0, velocity_km_s=20.0,
            total_radiated_energy_j=None, calculated_total_impact_energy_kt=None
        )
        assert fb.magnitude_estimate is None

    def test_coordinates_str_unknown_when_no_coords(self):
        """Coordinates string should indicate unknown when missing."""
        fb = Fireball(
            date=datetime.now(), latitude=None, longitude=None,
            altitude_km=None, velocity_km_s=None,
            total_radiated_energy_j=None, calculated_total_impact_energy_kt=None
        )
        assert fb.coordinates_str == "coordinates-unknown"

    def test_coordinates_str_southern_hemisphere(self):
        """Southern hemisphere should show S."""
        fb = Fireball(
            date=datetime.now(), latitude=-33.5, longitude=151.2,
            altitude_km=None, velocity_km_s=None,
            total_radiated_energy_j=None, calculated_total_impact_energy_kt=None
        )
        assert "33.5S" in fb.coordinates_str
        assert "151.2E" in fb.coordinates_str


class TestAMSFireball:
    """Test AMSFireball dataclass."""

    def test_debris_likely_bright_and_fragmented(self):
        """Bright, fragmented fireball should flag debris likely."""
        fb = AMSFireball(
            event_id="test1", date=datetime.now(),
            latitude=39.5, longitude=-117.0,
            magnitude=-10, duration_seconds=5.0, num_reports=15,
            direction="NE to SW", terminal_flash=True,
            fragmentation=True, sound_reported=True
        )
        assert fb.debris_likely is True

    def test_debris_unlikely_faint(self):
        """Faint fireball should not flag debris."""
        fb = AMSFireball(
            event_id="test2", date=datetime.now(),
            latitude=39.5, longitude=-117.0,
            magnitude=-2, duration_seconds=1.0, num_reports=3,
            direction="N", terminal_flash=False,
            fragmentation=False, sound_reported=False
        )
        assert fb.debris_likely is False

    def test_coordinates_str(self):
        """Test AMS coordinate formatting."""
        fb = AMSFireball(
            event_id="test3", date=datetime.now(),
            latitude=46.2, longitude=-123.8,
            magnitude=-6, duration_seconds=2.0, num_reports=5,
            direction="E", terminal_flash=False,
            fragmentation=False, sound_reported=False
        )
        assert fb.coordinates_str == "46.2N 123.8W"

    def test_coordinates_str_unknown(self):
        """Missing coords should show unknown."""
        fb = AMSFireball(
            event_id="test4", date=datetime.now(),
            latitude=None, longitude=None,
            magnitude=None, duration_seconds=None, num_reports=1,
            direction=None, terminal_flash=False,
            fragmentation=False, sound_reported=False
        )
        assert fb.coordinates_str == "coordinates-unknown"


class TestVector:
    """Test Vector class for trajectory calculations."""

    def test_magnitude_345(self):
        """3-4-5 triangle should have magnitude 5."""
        v = Vector(3.0, 4.0, 0.0)
        assert abs(v.magnitude() - 5.0) < 1e-10

    def test_magnitude_3d(self):
        """Test 3D magnitude."""
        v = Vector(1.0, 2.0, 2.0)
        assert abs(v.magnitude() - 3.0) < 1e-10

    def test_normalize_unit_vector(self):
        """Normalized vector should have magnitude ~1."""
        v = Vector(3.0, 4.0, 0.0)
        n = v.normalize()
        assert abs(n.magnitude() - 1.0) < 1e-10

    def test_normalize_zero_vector(self):
        """Zero vector should normalize to zero."""
        v = Vector(0.0, 0.0, 0.0)
        n = v.normalize()
        assert n.x == 0 and n.y == 0 and n.z == 0

    def test_to_compass_north(self):
        """Positive Y should be North."""
        v = Vector(0.0, 1.0, 0.0)
        assert v.to_compass() == "N"

    def test_to_compass_east(self):
        """Positive X should be East."""
        v = Vector(1.0, 0.0, 0.0)
        assert v.to_compass() == "E"

    def test_to_compass_south(self):
        """Negative Y should be South."""
        v = Vector(0.0, -1.0, 0.0)
        assert v.to_compass() == "S"

    def test_to_compass_west(self):
        """Negative X should be West."""
        v = Vector(-1.0, 0.0, 0.0)
        assert v.to_compass() == "W"

    def test_to_compass_northeast(self):
        """Equal positive X and Y should be NE."""
        v = Vector(1.0, 1.0, 0.0)
        assert v.to_compass() == "NE"

    def test_to_compass_southwest(self):
        """Equal negative X and Y should be SW."""
        v = Vector(-1.0, -1.0, 0.0)
        assert v.to_compass() == "SW"


class TestShowerCalendar:
    """Test meteor shower calendar."""

    def test_get_shower_by_name(self):
        """Test finding shower by name."""
        calendar = ShowerCalendar()
        perseids = calendar.get_shower_by_name("Perseids")
        assert perseids is not None
        assert perseids.name == "Perseids"
        assert perseids.zhr == 100

    def test_parse_shower_reference(self):
        """Test natural language shower parsing."""
        calendar = ShowerCalendar()

        # Direct name
        shower = calendar.parse_shower_reference("Watch for the Perseids")
        assert shower is not None
        assert shower.name == "Perseids"

        # Month reference
        shower = calendar.parse_shower_reference("August meteor shower")
        assert shower is not None
        assert shower.name == "Perseids"

    def test_get_next_major_shower(self):
        """Test finding next major shower."""
        shower = get_next_major_shower()
        assert shower is not None
        assert shower.zhr >= 50


class TestTrajectory:
    """Test trajectory calculations."""

    def test_calculate_trajectory(self):
        """Test basic trajectory calculation."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
            start_alt_km=80, end_alt_km=20,
            velocity_km_s=25
        )

        assert isinstance(result, TrajectoryResult)
        assert result.entry_direction in ["N", "NE", "E", "SE", "S", "SW", "W", "NW", "unknown"]
        assert result.travel_direction in ["N", "NE", "E", "SE", "S", "SW", "W", "NW", "unknown"]
        assert 0 <= result.entry_angle_deg <= 90

    def test_trajectory_debris_prediction(self):
        """Test debris field prediction for low-altitude fireball."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
            start_alt_km=80, end_alt_km=15,  # Low terminal altitude
            velocity_km_s=18
        )

        # Should predict debris field
        assert result.debris_field_center is not None
        assert result.debris_field_radius_km is not None

    def test_is_visible_from(self):
        """Test visibility check."""
        # Close event should be visible
        visible = is_visible_from(
            observer_lat=39.5, observer_lon=-117.0,
            event_lat=40.0, event_lon=-117.5,
            event_alt_km=80.0
        )
        assert visible

        # Very distant event should not be visible
        visible = is_visible_from(
            observer_lat=39.5, observer_lon=-117.0,
            event_lat=60.0, event_lon=-50.0,  # Far away
            event_alt_km=30.0  # Low altitude
        )
        assert not visible


class TestTrajectoryEdgeCases:
    """Test trajectory edge cases and untested functions."""

    def test_no_altitude_defaults_to_45_degrees(self):
        """Without altitude data, entry angle should default to 45."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
        )
        assert result.entry_angle_deg == 45.0

    def test_same_start_end_point(self):
        """Zero displacement should still return valid result."""
        result = calculate_trajectory(
            start_lat=39.5, start_lon=-117.0,
            end_lat=39.5, end_lon=-117.0,
            velocity_km_s=20.0
        )
        assert isinstance(result, TrajectoryResult)

    def test_high_terminal_altitude_no_debris(self):
        """Terminal altitude >= 25km should produce no debris field."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
            start_alt_km=80, end_alt_km=30,
            velocity_km_s=25
        )
        assert result.debris_field_center is None
        assert result.debris_field_radius_km is None

    def test_default_velocity_when_none(self):
        """Default velocity should be 20.0 km/s when not provided."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
        )
        assert result.velocity_km_s == 20.0

    def test_vector_trace_str_format(self):
        """TrajectoryResult.vector_trace_str should have correct format."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
            start_alt_km=80, end_alt_km=20,
            velocity_km_s=25
        )
        trace = result.vector_trace_str
        assert "to" in trace
        assert "entry" in trace


class TestEstimateTrajectoryFromSinglePoint:
    """Test single-point trajectory estimation."""

    def test_returns_unknown_directions(self):
        """Single point trajectory should have unknown directions."""
        result = estimate_trajectory_from_single_point(39.5, -117.0)
        assert result.entry_direction == "unknown"
        assert result.travel_direction == "unknown"

    def test_default_velocity(self):
        """Default velocity should be 20.0."""
        result = estimate_trajectory_from_single_point(39.5, -117.0)
        assert result.velocity_km_s == 20.0

    def test_custom_velocity(self):
        """Custom velocity should be preserved."""
        result = estimate_trajectory_from_single_point(39.5, -117.0, velocity_km_s=35.0)
        assert result.velocity_km_s == 35.0

    def test_no_debris_field(self):
        """Single point should have no debris prediction."""
        result = estimate_trajectory_from_single_point(39.5, -117.0)
        assert result.debris_field_center is None
        assert result.debris_field_radius_km is None

    def test_preserves_coordinates(self):
        """Should store the provided coordinates."""
        result = estimate_trajectory_from_single_point(37.2, -115.8, velocity_km_s=35.0)
        assert result.last_seen_lat == 37.2
        assert result.last_seen_lon == -115.8

    def test_default_entry_angle(self):
        """Default entry angle should be 45 degrees."""
        result = estimate_trajectory_from_single_point(39.5, -117.0)
        assert result.entry_angle_deg == 45.0


class TestVisibilityRadius:
    """Test get_visibility_radius_km function."""

    def test_known_value(self):
        """80km altitude at 10deg elevation -> ~453.7km radius."""
        radius = get_visibility_radius_km(80.0, min_elevation_deg=10.0)
        expected = 80.0 / math.tan(math.radians(10.0))
        assert abs(radius - expected) < 0.1

    def test_45_degree_elevation(self):
        """At 45 degrees, radius equals altitude."""
        radius = get_visibility_radius_km(100.0, min_elevation_deg=45.0)
        assert abs(radius - 100.0) < 0.1

    def test_higher_altitude_larger_radius(self):
        """Higher altitude should give larger visibility radius."""
        r1 = get_visibility_radius_km(50.0)
        r2 = get_visibility_radius_km(100.0)
        assert r2 > r1

    def test_zero_altitude(self):
        """Zero altitude should give zero radius."""
        radius = get_visibility_radius_km(0.0)
        assert radius == 0.0


class TestHopiCircles:
    """Test Hopi circles search pattern."""

    def test_generate_hopi_circles(self):
        """Test search pattern generation."""
        pattern = generate_hopi_circles(
            center_lat=38.9,
            center_lon=-116.8,
            initial_radius_miles=10,
            expansion_factor=2,
            max_radius_miles=100,
            num_circles=5
        )

        assert isinstance(pattern, SearchPattern)
        assert len(pattern.circles) > 0
        assert pattern.circles[0].priority == 1  # Innermost is highest priority
        assert pattern.circles[0].radius_miles < pattern.circles[-1].radius_miles

    def test_prayer_string_format(self):
        """Test prayer string formatting."""
        pattern = generate_hopi_circles(38.9, -116.8)
        prayer_str = pattern.to_prayer_string()

        assert "circles-search" in prayer_str
        assert "mi from" in prayer_str
        assert "38.9N" in prayer_str


class TestHaversineMiles:
    """Test haversine distance calculation."""

    def test_same_point_zero_distance(self):
        """Same point should have zero distance."""
        d = haversine_miles(39.5, -117.0, 39.5, -117.0)
        assert abs(d) < 0.01

    def test_known_distance_reno_to_vegas(self):
        """Reno (39.53, -119.81) to Las Vegas (36.17, -115.14) ~ 345 miles."""
        d = haversine_miles(39.53, -119.81, 36.17, -115.14)
        assert 330 < d < 360  # Tolerance for great-circle vs road distance

    def test_symmetric(self):
        """Distance A->B should equal B->A."""
        d1 = haversine_miles(39.5, -117.0, 36.2, -115.1)
        d2 = haversine_miles(36.2, -115.1, 39.5, -117.0)
        assert abs(d1 - d2) < 0.001


class TestSearchCircle:
    """Test SearchCircle properties and methods."""

    def test_radius_km_conversion(self):
        """10 miles should be ~16.09 km."""
        circle = SearchCircle(39.5, -117.0, radius_miles=10.0, priority=1)
        assert abs(circle.radius_km - 16.0934) < 0.001

    def test_area_sq_miles(self):
        """Area of 10-mile radius circle should be pi*100."""
        circle = SearchCircle(39.5, -117.0, radius_miles=10.0, priority=1)
        expected = math.pi * 100
        assert abs(circle.area_sq_miles - expected) < 0.001

    def test_contains_point_inside(self):
        """Point 5 miles from center should be inside 10-mile circle."""
        circle = SearchCircle(39.5, -117.0, radius_miles=10.0, priority=1)
        # ~5 miles north (approx 0.07 degrees lat)
        assert circle.contains_point(39.57, -117.0) is True

    def test_contains_point_outside(self):
        """Point far from center should be outside circle."""
        circle = SearchCircle(39.5, -117.0, radius_miles=10.0, priority=1)
        # ~100 miles away
        assert circle.contains_point(41.0, -117.0) is False


class TestGenerateWaypoints:
    """Test waypoint generation on circles."""

    def test_default_8_waypoints(self):
        """Default should generate 8 waypoints."""
        waypoints = generate_waypoints_on_circle(39.5, -117.0, radius_miles=10.0)
        assert len(waypoints) == 8

    def test_custom_num_points(self):
        """Custom number of points should be respected."""
        waypoints = generate_waypoints_on_circle(39.5, -117.0, 10.0, num_points=4)
        assert len(waypoints) == 4

    def test_single_waypoint(self):
        """Single waypoint should work."""
        waypoints = generate_waypoints_on_circle(39.5, -117.0, 10.0, num_points=1)
        assert len(waypoints) == 1

    def test_waypoints_approximate_distance(self):
        """All waypoints should be approximately radius_miles from center."""
        radius = 10.0
        waypoints = generate_waypoints_on_circle(39.5, -117.0, radius, num_points=8)
        for lat, lon in waypoints:
            d = haversine_miles(39.5, -117.0, lat, lon)
            # Allow 10% tolerance due to lat/lon approximation
            assert abs(d - radius) / radius < 0.10, f"Waypoint at ({lat}, {lon}) is {d:.1f} mi from center"

    def test_waypoints_are_tuples(self):
        """Waypoints should be (lat, lon) tuples."""
        waypoints = generate_waypoints_on_circle(39.5, -117.0, 10.0)
        for wp in waypoints:
            assert len(wp) == 2
            assert isinstance(wp[0], float)
            assert isinstance(wp[1], float)


class TestSearchPatternPrayerString:
    """Test prayer string formatting for various coordinates."""

    def test_southern_hemisphere(self):
        """Southern hemisphere should show S."""
        pattern = generate_hopi_circles(-33.5, 151.2)
        prayer = pattern.to_prayer_string()
        assert "33.5S" in prayer
        assert "151.2E" in prayer

    def test_max_radius_capping(self):
        """Circles should not exceed max_radius_miles."""
        pattern = generate_hopi_circles(
            39.5, -117.0,
            initial_radius_miles=50,
            expansion_factor=3,
            max_radius_miles=60,
            num_circles=5
        )
        for circle in pattern.circles:
            assert circle.radius_miles <= 60

    def test_expansion_factor(self):
        """Each circle should be expansion_factor times the previous."""
        pattern = generate_hopi_circles(
            39.5, -117.0,
            initial_radius_miles=5,
            expansion_factor=2,
            max_radius_miles=1000,
            num_circles=4
        )
        for i in range(1, len(pattern.circles)):
            ratio = pattern.circles[i].radius_miles / pattern.circles[i-1].radius_miles
            assert abs(ratio - 2.0) < 0.01


class TestWatchRequestParser:
    """Test natural language watch request parsing."""

    def test_parse_tonight(self):
        """Test parsing 'tonight'."""
        parser = WatchRequestParser()
        result = parser.parse("Watch the sky tonight")

        assert result['start_time'] is not None
        assert result['end_time'] is not None
        assert result['intensity'] == WatchIntensity.NORMAL

    def test_parse_shower_with_dates(self):
        """Test parsing shower and date range."""
        parser = WatchRequestParser()
        result = parser.parse("Quadrantids peak January 3-4, Nevada should be clear")

        assert result['shower_name'] == "Quadrantids"
        assert result['location_name'] == "Nevada"
        assert result['latitude'] == 39.5
        assert "Expected clear skies" in result['notes']

    def test_parse_location(self):
        """Test location parsing."""
        parser = WatchRequestParser()
        result = parser.parse("Keep an eye on the sky from Astoria")

        assert result['location_name'] == "Astoria"
        assert result['latitude'] == 46.1879
        assert result['intensity'] == WatchIntensity.CASUAL

    def test_parse_alert_intensity(self):
        """Test intensity level parsing."""
        parser = WatchRequestParser()

        result = parser.parse("Alert me if anything bright shows up")
        assert result['intensity'] == WatchIntensity.ALERT

        result = parser.parse("Watch closely for fireballs")
        assert result['intensity'] == WatchIntensity.FOCUSED


class TestLexiconPrayers:
    """Test Lexicon prayer generation."""

    def test_prayer_of_finding(self):
        """Test Prayer of Finding generation."""
        prayer = generate_prayer_of_finding(
            timestamp=datetime(2026, 1, 4, 2, 34),
            lat=39.5,
            lon=-117.2,
            magnitude=-8,
            trajectory=None,
            sky_conditions="nevada-sky-clear"
        )

        # Check key Lexicon terms are present
        assert "nightwatch-find." in prayer
        assert "varek:" in prayer
        assert "luminara-flash:" in prayer
        assert "velmu-sky-gift." in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer  # Alchemical symbol

    def test_prayer_of_watching(self):
        """Test Prayer of Watching generation."""
        prayer = generate_prayer_of_watching(
            start_time=datetime(2026, 1, 3, 22, 0),
            end_time=datetime(2026, 1, 4, 6, 0),
            location_name="Nevada",
            lat=39.5,
            lon=-117.0,
            shower_name="Quadrantids",
            zhr=120
        )

        # Check key Lexicon terms are present
        assert "nightwatch-wak." in prayer
        assert "presa-sky." in prayer
        assert "watch-window:" in prayer
        assert "location-wit:" in prayer
        assert "shower-name: Quadrantids" in prayer
        assert "zhr-expect: 120/hour" in prayer
        assert "es-home-nightwatch." in prayer
        assert "velmu-sky." in prayer

    def test_coordinate_formatting(self):
        """Test coordinate formatting."""
        fmt = LexiconFormatter()

        assert fmt.format_coordinates(39.5, -117.0) == "39.5N 117.0W"
        assert fmt.format_coordinates(-33.5, 151.2) == "33.5S 151.2E"

    def test_magnitude_descriptions(self):
        """Test magnitude descriptions."""
        fmt = LexiconFormatter()

        assert "exceptional" in fmt.magnitude_description(-16)
        assert "very bright" in fmt.magnitude_description(-8)
        assert "bright" in fmt.magnitude_description(-5)


class TestWatchManager:
    """Test watch window management."""

    def test_add_watch(self):
        """Test adding a watch window."""
        manager = WatchManager()
        window = manager.add_watch("Watch for Perseids next week")

        assert isinstance(window, WatchWindow)
        assert window.id is not None
        assert window.start_time is not None
        assert window.end_time is not None

    def test_get_active_windows(self):
        """Test getting active windows."""
        manager = WatchManager()

        # Add a window for tonight
        manager.add_watch("Watch the sky tonight")

        active = manager.get_active_windows()
        # May or may not be active depending on current time
        assert isinstance(active, list)

    def test_cleanup_expired(self):
        """Test cleanup of expired windows."""
        manager = WatchManager()

        # This should not crash even with no windows
        manager.cleanup_expired()


class TestCNEOSParsing:
    """Test CNEOS API response parsing without network calls."""

    def test_parse_valid_response(self):
        """Parse a realistic CNEOS API response."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lon', 'alt', 'vel', 'energy', 'impact-e'],
            'data': [
                ['2026-01-15 03:22:00', '39.5', '-117.0', '78.0', '35.0', '0.5', '0.02'],
                ['2026-01-14 22:10:00', '37.2', '-115.8', '65.0', '20.0', '0.1', '0.005'],
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 2
        assert fireballs[0].latitude == 39.5
        assert fireballs[0].longitude == -117.0
        assert fireballs[0].velocity_km_s == 35.0
        assert fireballs[0].altitude_km == 78.0

    def test_parse_empty_response(self):
        """Empty response should return empty list."""
        client = CNEOSClient()
        assert client._parse_fireballs({}) == []
        assert client._parse_fireballs({'other': 'stuff'}) == []

    def test_parse_missing_fields(self):
        """Rows with missing optional fields should still parse."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'energy'],
            'data': [
                ['2026-01-15 03:22:00', '0.5'],
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude is None
        assert fireballs[0].velocity_km_s is None

    def test_energy_conversion(self):
        """Energy should be multiplied by 1e10."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'energy'],
            'data': [
                ['2026-01-15 03:22:00', '2.5'],
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert fireballs[0].total_radiated_energy_j == 2.5e10

    def test_parse_malformed_row_skipped(self):
        """Malformed rows should be skipped, valid ones kept."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lon'],
            'data': [
                ['2026-01-15 03:22:00', '39.5', '-117.0'],
                [],  # Malformed - will cause IndexError
                ['2026-01-14 22:10:00', '37.2', '-115.8'],
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 2

    def test_parse_datetime_formats(self):
        """Test both datetime formats."""
        client = CNEOSClient()
        # Full datetime
        dt = client._parse_datetime('2026-01-15 03:22:00')
        assert dt.year == 2026 and dt.month == 1 and dt.day == 15
        # Date only
        dt = client._parse_datetime('2026-01-15')
        assert dt.year == 2026

    def test_parse_float_edge_cases(self):
        """Test float parsing edge cases."""
        client = CNEOSClient()
        assert client._parse_float(None) is None
        assert client._parse_float('') is None
        assert client._parse_float('not_a_number') is None
        assert client._parse_float('3.14') == 3.14
        assert client._parse_float(42) == 42.0


class TestAMSParsing:
    """Test AMS API response parsing without network calls."""

    def test_parse_events_key(self):
        """Parse AMS response with 'events' key."""
        client = AMSClient()
        data = {
            'events': [
                {
                    'id': '12345',
                    'date': '2026-01-15 03:22:00',
                    'lat': 39.5,
                    'lon': -117.0,
                    'magnitude': -8.0,
                    'duration': 3.5,
                    'reports': 12,
                    'direction': 'NE to SW',
                    'terminal_flash': True,
                    'fragmentation': True,
                    'sound': True,
                }
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].event_id == '12345'
        assert fireballs[0].magnitude == -8.0
        assert fireballs[0].terminal_flash is True
        assert fireballs[0].debris_likely is True

    def test_parse_data_key(self):
        """Parse AMS response with 'data' key (alternate format)."""
        client = AMSClient()
        data = {
            'data': [
                {
                    'event_id': '67890',
                    'event_date': '2026-01-14',
                    'latitude': 37.2,
                    'longitude': -115.8,
                    'brightness': -5.0,
                    'duration_seconds': 1.5,
                    'num_reports': 5,
                    'trajectory': 'E to W',
                    'terminal_flash': False,
                    'fragmented': False,
                    'sonic_boom': False,
                }
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].event_id == '67890'
        assert fireballs[0].magnitude == -5.0

    def test_parse_missing_optional_fields(self):
        """Events with minimal data should still parse."""
        client = AMSClient()
        data = {
            'events': [
                {
                    'id': 'minimal',
                    'date': '2026-01-15',
                    'reports': 2,
                }
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude is None
        assert fireballs[0].magnitude is None
        assert fireballs[0].duration_seconds is None

    def test_parse_empty_response(self):
        """Empty response should return empty list."""
        client = AMSClient()
        assert client._parse_fireballs({}) == []

    def test_datetime_formats(self):
        """Test various datetime format parsing."""
        client = AMSClient()
        dt = client._parse_datetime('2026-01-15 03:22:00')
        assert dt.year == 2026
        dt = client._parse_datetime('2026-01-15T03:22:00')
        assert dt.hour == 3
        dt = client._parse_datetime('2026-01-15 03:22')
        assert dt.minute == 22
        dt = client._parse_datetime('2026-01-15')
        assert dt.day == 15


class TestWatchManagerStatePersistence:
    """Test WatchManager save/load round-trip."""

    def test_save_and_load_state(self, tmp_path):
        """State should survive save/load cycle."""
        state_file = str(tmp_path / "watch_state.json")

        # Create manager and add windows
        manager = WatchManager(state_file=state_file)
        manager.add_watch("Watch for Perseids tonight from Nevada")
        manager.last_check = datetime(2026, 3, 23, 22, 0, 0)
        manager.known_fireballs = {"fb_001", "fb_002"}
        manager.save_state()

        # Verify file exists
        assert Path(state_file).exists()

        # Load into new manager
        manager2 = WatchManager(state_file=state_file)
        assert len(manager2.watch_windows) == 1
        assert manager2.watch_windows[0].location_name == "Nevada"
        assert manager2.last_check == datetime(2026, 3, 23, 22, 0, 0)
        assert "fb_001" in manager2.known_fireballs
        assert "fb_002" in manager2.known_fireballs

    def test_save_state_json_structure(self, tmp_path):
        """Saved JSON should have expected structure."""
        state_file = str(tmp_path / "watch_state.json")
        manager = WatchManager(state_file=state_file)
        manager.add_watch("Watch tonight")
        manager.save_state()

        with open(state_file) as f:
            data = json.load(f)

        assert 'watch_windows' in data
        assert 'last_check' in data
        assert 'known_fireballs' in data
        assert len(data['watch_windows']) == 1
        assert 'id' in data['watch_windows'][0]
        assert 'intensity' in data['watch_windows'][0]

    def test_load_nonexistent_file(self, tmp_path):
        """Loading from nonexistent file should not crash."""
        manager = WatchManager(state_file=str(tmp_path / "nonexistent.json"))
        assert len(manager.watch_windows) == 0

    def test_load_corrupted_json(self, tmp_path):
        """Loading corrupted JSON should not crash."""
        state_file = str(tmp_path / "bad_state.json")
        with open(state_file, 'w') as f:
            f.write("{bad json here")

        manager = WatchManager(state_file=state_file)
        assert len(manager.watch_windows) == 0

    def test_round_trip_intensity_enum(self, tmp_path):
        """WatchIntensity enum should survive round-trip."""
        state_file = str(tmp_path / "intensity_test.json")
        manager = WatchManager(state_file=state_file)
        manager.add_watch("Alert me for fireballs tonight")
        manager.save_state()

        manager2 = WatchManager(state_file=state_file)
        assert manager2.watch_windows[0].intensity == WatchIntensity.ALERT


class TestWatchWindowProperties:
    """Test WatchWindow property methods."""

    def test_duration_hours(self):
        """Duration should be calculated correctly."""
        window = WatchWindow(
            id="test", start_time=datetime(2026, 3, 23, 20, 0),
            end_time=datetime(2026, 3, 24, 6, 0),
            location_name="Nevada", latitude=39.5, longitude=-117.0,
            shower_name=None, intensity=WatchIntensity.NORMAL,
            created_at=datetime.now()
        )
        assert window.duration_hours == 10.0

    def test_is_expired(self):
        """Past window should be expired."""
        window = WatchWindow(
            id="test", start_time=datetime(2020, 1, 1, 20, 0),
            end_time=datetime(2020, 1, 2, 6, 0),
            location_name="Nevada", latitude=39.5, longitude=-117.0,
            shower_name=None, intensity=WatchIntensity.NORMAL,
            created_at=datetime(2020, 1, 1)
        )
        assert window.is_expired is True
        assert window.is_active is False


class TestStatusPrayer:
    """Test status prayer generation."""

    def test_status_with_active_windows(self):
        """Status with active windows should report count."""
        prayer = generate_status_prayer(
            active_windows=3,
            last_check=datetime(2026, 3, 23, 22, 0),
            known_fireballs=5,
            next_shower_name="Lyrids",
            next_shower_date="2026-04-21"
        )
        assert "nightwatch-status." in prayer
        assert "watch-windows-active: 3" in prayer
        assert "fireballs-known: 5" in prayer
        assert "Lyrids" in prayer
        assert "es-home-nightwatch." in prayer

    def test_status_no_active_windows(self):
        """Status with no windows should show 'ne'."""
        prayer = generate_status_prayer(
            active_windows=0,
            last_check=None,
            known_fireballs=0,
        )
        assert "ne (none)" in prayer
        assert "ne-yet" in prayer

    def test_status_presa_when_called(self):
        """Status should always end with presa-when-called."""
        prayer = generate_status_prayer(0, None, 0)
        assert "presa-when-called." in prayer


class TestShowerCalendarExtended:
    """Extended shower calendar tests."""

    def test_get_current_shower_returns_none_or_shower(self):
        """get_current_shower should return None or a MeteorShower."""
        result = get_current_shower()
        assert result is None or isinstance(result, MeteorShower)

    def test_get_upcoming_showers_ordered(self):
        """Upcoming showers should be in chronological order."""
        calendar = ShowerCalendar()
        upcoming = calendar.get_upcoming_showers(days=365)
        for i in range(1, len(upcoming)):
            assert upcoming[i].peak_start >= upcoming[i-1].peak_start

    def test_shower_days_until_peak(self):
        """days_until_peak should be negative for past showers."""
        shower = MeteorShower(
            name="Test", peak_start=date(2020, 1, 1), peak_end=date(2020, 1, 2),
            zhr=10, radiant_ra=0, radiant_dec=0,
            radiant_constellation="Test", velocity_km_s=20,
        )
        assert shower.days_until_peak() < 0

    def test_shower_is_active(self):
        """Active shower check with known dates."""
        shower = MeteorShower(
            name="Test", peak_start=date(2020, 1, 1), peak_end=date(2020, 1, 2),
            zhr=10, radiant_ra=0, radiant_dec=0,
            radiant_constellation="Test", velocity_km_s=20,
        )
        assert shower.is_active is False

    def test_case_insensitive_name_search(self):
        """Shower search should be case-insensitive."""
        calendar = ShowerCalendar()
        assert calendar.get_shower_by_name("perseids") is not None
        assert calendar.get_shower_by_name("PERSEIDS") is not None
        assert calendar.get_shower_by_name("PerSeIdS") is not None


class TestWatchRequestParserExtended:
    """Extended parser tests."""

    def test_parse_tomorrow(self):
        """Test 'tomorrow' time parsing."""
        parser = WatchRequestParser()
        result = parser.parse("Watch the sky tomorrow")
        now = datetime.now()
        assert result['start_time'].day != now.day or result['start_time'].month != now.month

    def test_parse_day_name(self):
        """Test day name parsing."""
        parser = WatchRequestParser()
        result = parser.parse("Watch for meteors on Saturday")
        assert result['start_time'] is not None
        assert result['start_time'].hour == 20

    def test_parse_month_day(self):
        """Test month + day parsing."""
        parser = WatchRequestParser()
        result = parser.parse("Watch on August 12")
        assert result['start_time'] is not None
        assert result['start_time'].month == 8
        assert result['start_time'].day == 12

    def test_parse_no_location_defaults_to_none(self):
        """Unknown location should default to None."""
        parser = WatchRequestParser()
        result = parser.parse("Watch the sky tonight")
        assert result['location_name'] is None
        assert result['latitude'] is None

    def test_parse_debris_note(self):
        """Debris interest should be noted."""
        parser = WatchRequestParser()
        result = parser.parse("Watch for meteorite debris tonight")
        assert any("debris" in n.lower() for n in result['notes'])

    def test_parse_moon_note(self):
        """Moon mention should be noted."""
        parser = WatchRequestParser()
        result = parser.parse("Watch tonight, moon is almost full")
        assert any("moon" in n.lower() for n in result['notes'])


class TestLexiconPrayerWithTrajectory:
    """Test prayer generation with trajectory data."""

    def test_prayer_includes_trajectory(self):
        """Prayer should include vector trace when trajectory provided."""
        trajectory = TrajectoryResult(
            entry_direction="NE",
            travel_direction="SW",
            entry_angle_deg=35.0,
            velocity_km_s=35.0,
        )
        prayer = generate_prayer_of_finding(
            timestamp=datetime(2026, 1, 4, 2, 34),
            lat=39.5, lon=-117.0,
            magnitude=-10, trajectory=trajectory,
        )
        assert "vector-trace:" in prayer
        assert "NE to SW" in prayer

    def test_prayer_includes_debris_from_trajectory(self):
        """Prayer should include debris info from trajectory even without search pattern."""
        trajectory = TrajectoryResult(
            entry_direction="NE", travel_direction="SW",
            entry_angle_deg=35.0, velocity_km_s=35.0,
            debris_field_center=(37.0, -115.6),
            debris_field_radius_km=10.0,
        )
        prayer = generate_prayer_of_finding(
            timestamp=datetime(2026, 1, 4, 2, 34),
            lat=39.5, lon=-117.0,
            trajectory=trajectory,
        )
        assert "possible-debris:" in prayer

    def test_prayer_watching_without_shower(self):
        """Watching prayer without shower should omit shower line."""
        prayer = generate_prayer_of_watching(
            start_time=datetime(2026, 3, 23, 22, 0),
            end_time=datetime(2026, 3, 24, 6, 0),
            location_name="Nevada", lat=39.5, lon=-117.0,
        )
        assert "shower-name:" not in prayer
        assert "zhr-expect:" not in prayer
        assert "nightwatch-wak." in prayer

    def test_magnitude_moderate(self):
        """Moderate magnitude should get correct description."""
        fmt = LexiconFormatter()
        desc = fmt.magnitude_description(-3)
        assert "moderate" in desc

    def test_magnitude_unknown(self):
        """None magnitude should return unknown."""
        fmt = LexiconFormatter()
        desc = fmt.magnitude_description(None)
        assert "unknown" in desc


# Integration test
class TestMeteorTrackingIntegration:
    """Integration tests for the full meteor tracking flow."""

    def test_full_flow(self):
        """Test the complete flow from request to prayer."""
        # 1. Parse natural language
        parser = WatchRequestParser()
        parsed = parser.parse("Quadrantids peak January 3-4, Nevada should be clear")

        assert parsed['shower_name'] == "Quadrantids"
        assert parsed['location_name'] == "Nevada"

        # 2. Create watch window
        manager = WatchManager()
        window = manager.add_watch("Quadrantids peak January 3-4, Nevada should be clear")

        assert window.shower_name == "Quadrantids"

        # 3. Simulate fireball detection
        fireball = Fireball(
            date=datetime(2026, 1, 4, 2, 34),
            latitude=39.5,
            longitude=-117.2,
            altitude_km=25.0,
            velocity_km_s=18.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05
        )

        # 4. Check visibility
        visible = is_visible_from(
            window.latitude, window.longitude,
            fireball.latitude, fireball.longitude
        )
        assert visible

        # 5. Calculate trajectory
        trajectory = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=fireball.latitude, end_lon=fireball.longitude,
            start_alt_km=80, end_alt_km=25,
            velocity_km_s=fireball.velocity_km_s
        )

        # 6. Generate search pattern if debris possible
        search_pattern = None
        if fireball.magnitude_estimate and fireball.magnitude_estimate < -8:
            if trajectory.debris_field_center:
                search_pattern = generate_hopi_circles(
                    trajectory.debris_field_center[0],
                    trajectory.debris_field_center[1]
                )

        # 7. Generate prayer
        prayer = generate_prayer_of_finding(
            timestamp=fireball.date,
            lat=fireball.latitude,
            lon=fireball.longitude,
            magnitude=fireball.magnitude_estimate,
            trajectory=trajectory,
            search_pattern=search_pattern,
            sky_conditions="nevada-sky-clear"
        )

        # Verify prayer structure
        assert "nightwatch-find." in prayer
        assert "velmu-sky-gift." in prayer
        assert "do-good-us." in prayer


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
