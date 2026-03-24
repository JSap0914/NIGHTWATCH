"""
NIGHTWATCH Meteor Tracking Service Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

# Import meteor tracking components
from services.meteor_tracking.fireball_client import Fireball, CNEOSClient
from services.meteor_tracking.shower_calendar import (
    ShowerCalendar,
    MeteorShower,
    get_next_major_shower,
)
from services.meteor_tracking.trajectory import (
    calculate_trajectory,
    estimate_trajectory_from_single_point,
    is_visible_from,
    get_visibility_radius_km,
    TrajectoryResult,
)
from services.meteor_tracking.hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    generate_spiral_search_path,
    spiral_path_total_distance,
    haversine_miles,
    SearchPattern,
    SpiralWaypoint,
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


class TestHopiCirclesWaypoints:
    """Test waypoint generation and containment checking."""

    def test_generate_waypoints_count(self):
        """Test that correct number of waypoints are generated."""
        waypoints = generate_waypoints_on_circle(38.9, -117.4, 10.0, num_points=8)
        assert len(waypoints) == 8

    def test_generate_waypoints_distance(self):
        """Test that waypoints are approximately the correct distance from center."""
        center_lat, center_lon = 38.9, -117.4
        radius = 10.0
        waypoints = generate_waypoints_on_circle(center_lat, center_lon, radius, num_points=8)

        for lat, lon in waypoints:
            dist = haversine_miles(center_lat, center_lon, lat, lon)
            # Allow 5% tolerance for flat-earth approximation
            assert abs(dist - radius) / radius < 0.05, f"Waypoint at {dist:.1f} mi, expected ~{radius} mi"

    def test_generate_waypoints_single_point(self):
        """Test generating a single waypoint (north)."""
        waypoints = generate_waypoints_on_circle(38.9, -117.4, 10.0, num_points=1)
        assert len(waypoints) == 1
        # Single waypoint should be to the north
        assert waypoints[0][0] > 38.9  # Higher latitude = north

    def test_contains_point_inside(self):
        """Test SearchCircle.contains_point for a point inside."""
        pattern = generate_hopi_circles(38.9, -117.4, initial_radius_miles=10)
        circle = pattern.circles[0]
        # Point at center should be inside
        assert circle.contains_point(38.9, -117.4)

    def test_contains_point_outside(self):
        """Test SearchCircle.contains_point for a point outside."""
        pattern = generate_hopi_circles(38.9, -117.4, initial_radius_miles=10)
        circle = pattern.circles[0]
        # Point 100 miles north should be outside a 10-mile circle
        assert not circle.contains_point(40.4, -117.4)

    def test_circle_radius_km_conversion(self):
        """Test miles to km conversion."""
        pattern = generate_hopi_circles(38.9, -117.4, initial_radius_miles=10)
        circle = pattern.circles[0]
        assert abs(circle.radius_km - 16.0934) < 0.01

    def test_circle_area_calculation(self):
        """Test area calculation."""
        import math
        pattern = generate_hopi_circles(38.9, -117.4, initial_radius_miles=10)
        circle = pattern.circles[0]
        expected_area = math.pi * 10.0 ** 2
        assert abs(circle.area_sq_miles - expected_area) < 0.01


class TestHaversine:
    """Test haversine distance calculations."""

    def test_same_point(self):
        """Test distance from a point to itself is zero."""
        assert haversine_miles(38.9, -117.4, 38.9, -117.4) == 0.0

    def test_known_distance(self):
        """Test a known distance (Nevada to Aliso Viejo ~369 mi)."""
        dist = haversine_miles(38.9, -117.4, 33.5676, -117.7256)
        assert 360 < dist < 380  # Approximate

    def test_symmetry(self):
        """Test that distance A->B equals B->A."""
        d1 = haversine_miles(38.9, -117.4, 33.5676, -117.7256)
        d2 = haversine_miles(33.5676, -117.7256, 38.9, -117.4)
        assert abs(d1 - d2) < 0.001


class TestSpiralSearch:
    """Test spiral search path generation."""

    def test_spiral_path_starts_at_center(self):
        """Test that spiral path starts at center."""
        pattern = generate_hopi_circles(38.9, -117.4, num_circles=3)
        path = generate_spiral_search_path(pattern)

        assert len(path) > 0
        assert path[0].ring == 0
        assert path[0].segment == "CENTER"
        assert path[0].lat == 38.9
        assert path[0].lon == -117.4

    def test_spiral_path_waypoint_count(self):
        """Test correct number of waypoints: 1 center + circles * points_per_circle."""
        pattern = generate_hopi_circles(38.9, -117.4, num_circles=3)
        path = generate_spiral_search_path(pattern, points_per_circle=8)

        # 1 center + 3 circles * 8 points = 25
        assert len(path) == 1 + len(pattern.circles) * 8

    def test_spiral_path_rings_increase(self):
        """Test that ring numbers increase outward."""
        pattern = generate_hopi_circles(38.9, -117.4, num_circles=4)
        path = generate_spiral_search_path(pattern)

        rings = [wp.ring for wp in path]
        # Rings should be non-decreasing (center=0, then 1,1,1..., 2,2,2..., etc.)
        for i in range(1, len(rings)):
            assert rings[i] >= rings[i-1] or rings[i] == rings[i-1]

    def test_spiral_path_distances_increase(self):
        """Test that distances from center generally increase across rings."""
        pattern = generate_hopi_circles(38.9, -117.4, num_circles=3)
        path = generate_spiral_search_path(pattern)

        # Average distance per ring should increase
        ring_dists = {}
        for wp in path:
            if wp.ring not in ring_dists:
                ring_dists[wp.ring] = []
            ring_dists[wp.ring].append(wp.distance_miles)

        avg_dists = {r: sum(d)/len(d) for r, d in ring_dists.items()}
        rings = sorted(avg_dists.keys())
        for i in range(1, len(rings)):
            assert avg_dists[rings[i]] > avg_dists[rings[i-1]]

    def test_spiral_total_distance(self):
        """Test total distance calculation."""
        pattern = generate_hopi_circles(38.9, -117.4, num_circles=3)
        path = generate_spiral_search_path(pattern)
        total = spiral_path_total_distance(path)

        assert total > 0
        # Should be reasonable (not astronomical)
        assert total < 10000  # Less than 10k miles for 3 rings

    def test_spiral_empty_pattern(self):
        """Test spiral path with empty pattern."""
        pattern = SearchPattern(
            center_lat=38.9,
            center_lon=-117.4,
            circles=[],
            total_area_sq_miles=0,
            max_radius_miles=0
        )
        path = generate_spiral_search_path(pattern)
        assert len(path) == 0

    def test_spiral_total_distance_single_point(self):
        """Test total distance with single waypoint."""
        assert spiral_path_total_distance([]) == 0.0
        wp = SpiralWaypoint(38.9, -117.4, 0, "CENTER", 0.0)
        assert spiral_path_total_distance([wp]) == 0.0


class TestTrajectoryExtended:
    """Test additional trajectory functions."""

    def test_estimate_from_single_point(self):
        """Test trajectory estimation from single point."""
        result = estimate_trajectory_from_single_point(
            lat=39.5, lon=-117.0, velocity_km_s=25.0
        )
        assert isinstance(result, TrajectoryResult)
        assert result.entry_direction == "unknown"
        assert result.travel_direction == "unknown"
        assert result.entry_angle_deg == 45.0
        assert result.velocity_km_s == 25.0
        assert result.last_seen_lat == 39.5
        assert result.last_seen_lon == -117.0
        assert result.debris_field_center is None

    def test_estimate_from_single_point_default_velocity(self):
        """Test default velocity when none provided."""
        result = estimate_trajectory_from_single_point(lat=39.5, lon=-117.0)
        assert result.velocity_km_s == 20.0

    def test_get_visibility_radius(self):
        """Test visibility radius calculation."""
        radius = get_visibility_radius_km(80.0, min_elevation_deg=10.0)
        # At 80km altitude, 10 deg elevation: r = 80 / tan(10) ≈ 454 km
        assert 450 < radius < 460

    def test_get_visibility_radius_low_altitude(self):
        """Test visibility radius at low altitude."""
        radius_low = get_visibility_radius_km(20.0)
        radius_high = get_visibility_radius_km(80.0)
        assert radius_low < radius_high

    def test_trajectory_vector_trace_str(self):
        """Test vector trace string formatting."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
            velocity_km_s=25
        )
        trace = result.vector_trace_str
        assert "to" in trace
        assert "entry" in trace

    def test_trajectory_no_altitude_defaults(self):
        """Test trajectory with no altitude data defaults entry angle to 45."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
        )
        assert result.entry_angle_deg == 45.0
        assert result.debris_field_center is None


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


class TestMeteorServiceAMSIntegration:
    """Test that MeteorTrackingService queries both CNEOS and AMS."""

    def test_service_initializes_both_clients(self):
        """Test that both CNEOS and AMS clients are initialized by default."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig
        config = MeteorConfig(cneos_enabled=True, ams_enabled=True)
        service = MeteorTrackingService(config=config)
        assert service._cneos is not None
        assert service._ams is not None

    def test_service_can_disable_ams(self):
        """Test that AMS client can be disabled."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig
        config = MeteorConfig(ams_enabled=False)
        service = MeteorTrackingService(config=config)
        assert service._ams is None

    def test_ams_fireball_conversion(self):
        """Test that AMS fireballs can be converted to common Fireball format."""
        from services.meteor_tracking.fireball_client import AMSFireball
        ams_fb = AMSFireball(
            event_id="2026-1828",
            date=datetime(2026, 3, 17, 12, 57),
            latitude=41.5,
            longitude=-81.7,
            magnitude=-14,
            duration_seconds=4.5,
            num_reports=222,
            direction="NW to SE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True
        )

        # Convert as the service would
        converted = Fireball(
            date=ams_fb.date,
            latitude=ams_fb.latitude,
            longitude=ams_fb.longitude,
            altitude_km=None,
            velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None,
        )

        assert converted.latitude == 41.5
        assert converted.longitude == -81.7
        assert converted.coordinates_str == "41.5N 81.7W"

    def test_ams_debris_likely(self):
        """Test AMS debris likelihood assessment."""
        from services.meteor_tracking.fireball_client import AMSFireball
        # Ohio fireball: bright, long duration, terminal flash + fragmentation
        ams_fb = AMSFireball(
            event_id="2026-1828",
            date=datetime(2026, 3, 17, 12, 57),
            latitude=41.5,
            longitude=-81.7,
            magnitude=-14,
            duration_seconds=4.5,
            num_reports=222,
            direction="NW to SE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True
        )
        assert ams_fb.debris_likely  # Bright + terminal flash + fragmentation

    def test_ams_no_debris(self):
        """Test AMS debris unlikely for faint/fast meteors."""
        from services.meteor_tracking.fireball_client import AMSFireball
        ams_fb = AMSFireball(
            event_id="2026-1000",
            date=datetime(2026, 3, 1),
            latitude=35.0,
            longitude=-100.0,
            magnitude=-3,  # Not bright enough
            duration_seconds=1.0,  # Short
            num_reports=5,
            direction=None,
            terminal_flash=False,
            fragmentation=False,
            sound_reported=False
        )
        assert not ams_fb.debris_likely


class TestSpiralSearchIntegration:
    """Integration test: spiral search from real fireball scenario."""

    def test_houston_fireball_spiral_search(self):
        """Simulate spiral search for Houston Mar 21 fireball debris."""
        # Houston fireball estimated impact zone
        impact_lat, impact_lon = 30.0, -95.5

        pattern = generate_hopi_circles(
            impact_lat, impact_lon,
            initial_radius_miles=5,
            expansion_factor=2,
            max_radius_miles=50,
            num_circles=4
        )

        path = generate_spiral_search_path(pattern)
        total_dist = spiral_path_total_distance(path)

        assert len(path) > 0
        assert path[0].lat == impact_lat
        assert path[0].lon == impact_lon

        # Verify all waypoints have valid coordinates
        for wp in path:
            assert -90 <= wp.lat <= 90
            assert -180 <= wp.lon <= 180

        # Total distance should be reasonable for 4 rings up to ~40mi
        assert 50 < total_dist < 1000

        # Generate prayer with search pattern
        prayer = generate_prayer_of_finding(
            timestamp=datetime(2026, 3, 21, 21, 40),
            lat=impact_lat,
            lon=impact_lon,
            magnitude=-10,
            search_pattern=pattern,
            sky_conditions="houston-sky"
        )
        assert "circles-search" in prayer
        assert "nightwatch-find." in prayer


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
