"""
NIGHTWATCH Meteor Tracking Service Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, date, timedelta
from unittest.mock import AsyncMock, MagicMock

# Import meteor tracking components
from services.meteor_tracking.fireball_client import (
    Fireball,
    AMSFireball,
    CNEOSClient,
)
from services.meteor_tracking.shower_calendar import (
    ShowerCalendar,
    MeteorShower,
    get_current_shower,
    get_next_major_shower,
)
from services.meteor_tracking.trajectory import (
    calculate_trajectory,
    estimate_trajectory_from_single_point,
    is_visible_from,
    get_visibility_radius_km,
    TrajectoryResult,
    Vector,
)
from services.meteor_tracking.hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchCircle,
    SearchPattern,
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


class TestHaversineAndGeometry:
    """Test haversine distance and geometric calculations."""

    def test_haversine_same_point(self):
        """Distance from point to itself is zero."""
        assert haversine_miles(39.5, -117.0, 39.5, -117.0) == 0.0

    def test_haversine_known_distance(self):
        """Test known distance: LA to Vegas ~228 miles."""
        distance = haversine_miles(34.05, -118.24, 36.17, -115.14)
        assert 220 < distance < 240

    def test_haversine_symmetric(self):
        """Distance A->B equals B->A."""
        d1 = haversine_miles(39.5, -117.0, 40.0, -116.5)
        d2 = haversine_miles(40.0, -116.5, 39.5, -117.0)
        assert abs(d1 - d2) < 0.001

    def test_search_circle_contains_point(self):
        """Test point containment in search circle."""
        circle = SearchCircle(
            center_lat=39.5, center_lon=-117.0,
            radius_miles=50.0, priority=1
        )
        # Center point should be contained
        assert circle.contains_point(39.5, -117.0)
        # Nearby point should be contained
        assert circle.contains_point(39.6, -117.1)
        # Far point should not be contained
        assert not circle.contains_point(42.0, -110.0)

    def test_search_circle_radius_km(self):
        """Test mile to km conversion."""
        circle = SearchCircle(
            center_lat=0, center_lon=0,
            radius_miles=10.0, priority=1
        )
        assert abs(circle.radius_km - 16.0934) < 0.001

    def test_search_circle_area(self):
        """Test area calculation."""
        import math
        circle = SearchCircle(
            center_lat=0, center_lon=0,
            radius_miles=10.0, priority=1
        )
        expected = math.pi * 100  # pi * r^2
        assert abs(circle.area_sq_miles - expected) < 0.01


class TestWaypoints:
    """Test waypoint generation on circles."""

    def test_generate_waypoints_count(self):
        """Correct number of waypoints generated."""
        waypoints = generate_waypoints_on_circle(39.5, -117.0, 10.0, num_points=8)
        assert len(waypoints) == 8

    def test_waypoints_are_tuples(self):
        """Waypoints are (lat, lon) tuples."""
        waypoints = generate_waypoints_on_circle(39.5, -117.0, 10.0, num_points=4)
        for wp in waypoints:
            assert len(wp) == 2
            lat, lon = wp
            assert isinstance(lat, float)
            assert isinstance(lon, float)

    def test_waypoints_roughly_on_circle(self):
        """All waypoints should be roughly the specified radius from center."""
        center_lat, center_lon = 39.5, -117.0
        radius = 20.0
        waypoints = generate_waypoints_on_circle(center_lat, center_lon, radius, num_points=8)
        for lat, lon in waypoints:
            dist = haversine_miles(center_lat, center_lon, lat, lon)
            # Allow 5% tolerance for flat-earth approximation
            assert abs(dist - radius) / radius < 0.05

    def test_search_circle_get_waypoints(self):
        """Test SearchCircle.get_waypoints integration."""
        circle = SearchCircle(
            center_lat=30.0, center_lon=-95.5,
            radius_miles=10.0, priority=1
        )
        waypoints = circle.get_waypoints(num_points=6)
        assert len(waypoints) == 6

    def test_search_pattern_get_all_waypoints(self):
        """Test SearchPattern.get_all_waypoints across all circles."""
        pattern = generate_hopi_circles(30.0, -95.5, num_circles=3)
        all_wp = pattern.get_all_waypoints(points_per_circle=4)
        assert len(all_wp) == 12  # 3 circles * 4 points each

    def test_search_pattern_find_circle_for_point(self):
        """Test finding which circle contains a point."""
        pattern = generate_hopi_circles(
            30.0, -95.5,
            initial_radius_miles=10.0,
            expansion_factor=2.0,
            num_circles=3
        )
        # Center should be in innermost circle
        circle = pattern.find_circle_for_point(30.0, -95.5)
        assert circle is not None
        assert circle.priority == 1

        # Point outside all circles
        circle = pattern.find_circle_for_point(0.0, 0.0)
        assert circle is None


class TestAMSFireball:
    """Test AMSFireball dataclass."""

    def test_debris_likely_bright_and_fragmented(self):
        """Bright, fragmented fireball should predict debris."""
        fb = AMSFireball(
            event_id="2026-001",
            date=datetime(2026, 3, 21),
            latitude=30.0,
            longitude=-95.5,
            magnitude=-12.0,
            duration_seconds=5.0,
            num_reports=149,
            direction="NW to SE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True,
        )
        assert fb.debris_likely

    def test_debris_unlikely_dim(self):
        """Dim, brief fireball should not predict debris."""
        fb = AMSFireball(
            event_id="2026-002",
            date=datetime(2026, 3, 17),
            latitude=41.5,
            longitude=-81.7,
            magnitude=-3.0,
            duration_seconds=1.0,
            num_reports=10,
            direction="N to S",
            terminal_flash=False,
            fragmentation=False,
            sound_reported=False,
        )
        assert not fb.debris_likely

    def test_coordinates_str(self):
        """Test AMS coordinate formatting."""
        fb = AMSFireball(
            event_id="test",
            date=datetime.now(),
            latitude=30.0,
            longitude=-95.5,
            magnitude=None,
            duration_seconds=None,
            num_reports=1,
            direction=None,
            terminal_flash=False,
            fragmentation=False,
            sound_reported=False,
        )
        assert fb.coordinates_str == "30.0N 95.5W"

    def test_coordinates_unknown(self):
        """Test unknown coordinates."""
        fb = AMSFireball(
            event_id="test",
            date=datetime.now(),
            latitude=None,
            longitude=None,
            magnitude=None,
            duration_seconds=None,
            num_reports=1,
            direction=None,
            terminal_flash=False,
            fragmentation=False,
            sound_reported=False,
        )
        assert fb.coordinates_str == "coordinates-unknown"


class TestTrajectoryExtended:
    """Extended trajectory calculation tests."""

    def test_single_point_trajectory(self):
        """Test trajectory estimation from single point."""
        result = estimate_trajectory_from_single_point(39.5, -117.0, velocity_km_s=25.0)
        assert result.entry_direction == "unknown"
        assert result.velocity_km_s == 25.0
        assert result.last_seen_lat == 39.5
        assert result.debris_field_center is None

    def test_single_point_default_velocity(self):
        """Test default velocity for single-point trajectory."""
        result = estimate_trajectory_from_single_point(39.5, -117.0)
        assert result.velocity_km_s == 20.0

    def test_visibility_radius(self):
        """Test visibility radius calculation."""
        radius = get_visibility_radius_km(80.0, min_elevation_deg=10.0)
        # At 80km altitude, 10 degree elevation -> ~454 km
        assert 400 < radius < 500

    def test_vector_compass_directions(self):
        """Test Vector.to_compass for all 8 directions."""
        # North
        assert Vector(0, 1, 0).normalize().to_compass() == "N"
        # East
        assert Vector(1, 0, 0).normalize().to_compass() == "E"
        # South
        assert Vector(0, -1, 0).normalize().to_compass() == "S"
        # West
        assert Vector(-1, 0, 0).normalize().to_compass() == "W"

    def test_vector_magnitude(self):
        """Test Vector magnitude calculation."""
        v = Vector(3, 4, 0)
        assert abs(v.magnitude() - 5.0) < 0.001

    def test_vector_normalize_zero(self):
        """Test normalizing zero vector."""
        v = Vector(0, 0, 0).normalize()
        assert v.x == 0 and v.y == 0 and v.z == 0

    def test_trajectory_no_altitude_default_angle(self):
        """Trajectory without altitude data defaults to 45 degree entry."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
        )
        assert result.entry_angle_deg == 45.0

    def test_trajectory_high_terminal_no_debris(self):
        """High terminal altitude should not predict debris."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
            start_alt_km=80, end_alt_km=50,
            velocity_km_s=25
        )
        assert result.debris_field_center is None

    def test_vector_trace_str(self):
        """Test trajectory string representation."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
            start_alt_km=80, end_alt_km=20,
            velocity_km_s=25
        )
        trace = result.vector_trace_str
        assert "to" in trace
        assert "entry" in trace


class TestShowerCalendarExtended:
    """Extended shower calendar tests."""

    def test_draconids_present(self):
        """Draconids should be in 2026 calendar."""
        calendar = ShowerCalendar()
        draconids = calendar.get_shower_by_name("Draconids")
        assert draconids is not None
        assert draconids.peak_start == date(2026, 10, 8)
        assert draconids.parent_body == "Comet 21P/Giacobini-Zinner"

    def test_south_taurids_present(self):
        """South Taurids should be in 2026 calendar."""
        calendar = ShowerCalendar()
        taurids = calendar.get_shower_by_name("South Taurids")
        assert taurids is not None
        assert taurids.parent_body == "Comet 2P/Encke"

    def test_north_taurids_present(self):
        """North Taurids should be in 2026 calendar."""
        calendar = ShowerCalendar()
        taurids = calendar.get_shower_by_name("North Taurids")
        assert taurids is not None
        assert taurids.peak_start.month == 11

    def test_total_shower_count(self):
        """Calendar should have 12 showers after additions."""
        calendar = ShowerCalendar()
        assert len(calendar.showers) == 12

    def test_showers_chronological(self):
        """Showers should be in approximate chronological order."""
        calendar = ShowerCalendar()
        for i in range(len(calendar.showers) - 1):
            assert calendar.showers[i].peak_start <= calendar.showers[i + 1].peak_start

    def test_parse_taurids_reference(self):
        """Test parsing Taurids by name."""
        calendar = ShowerCalendar()
        shower = calendar.parse_shower_reference("Watch for Taurids fireballs")
        assert shower is not None
        assert "Taurids" in shower.name

    def test_november_month_reference(self):
        """Test parsing November shower by month."""
        calendar = ShowerCalendar()
        shower = calendar.parse_shower_reference("What's active in november?")
        assert shower is not None
        # Should match South Taurids (first November shower)
        assert shower.peak_start.month == 11


class TestStatusPrayer:
    """Test status prayer generation."""

    def test_status_with_active_windows(self):
        """Status prayer with active windows."""
        prayer = generate_status_prayer(
            active_windows=2,
            last_check=datetime(2026, 3, 23, 14, 30),
            known_fireballs=3,
            next_shower_name="Lyrids",
            next_shower_date="2026-04-21"
        )
        assert "nightwatch-status." in prayer
        assert "watch-windows-active: 2" in prayer
        assert "fireballs-known: 3" in prayer
        assert "next-major-shower: Lyrids" in prayer
        assert "es-home-nightwatch." in prayer

    def test_status_no_windows(self):
        """Status prayer with no active windows."""
        prayer = generate_status_prayer(
            active_windows=0,
            last_check=None,
            known_fireballs=0,
        )
        assert "ne (none)" in prayer
        assert "ne-yet" in prayer

    def test_status_no_shower(self):
        """Status prayer without upcoming shower."""
        prayer = generate_status_prayer(
            active_windows=1,
            last_check=datetime.now(),
            known_fireballs=0,
        )
        assert "next-major-shower" not in prayer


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


class TestTexasFireball20260321:
    """
    Integration test using the real Texas fireball event of 2026-03-21.
    149 AMS reports, meteorites confirmed near Willowbrook/Northgate Crossing TX.
    """

    def _make_texas_fireball(self) -> Fireball:
        return Fireball(
            date=datetime(2026, 3, 21, 3, 15, 0),
            latitude=30.0,
            longitude=-95.5,
            altitude_km=22.0,
            velocity_km_s=18.0,
            total_radiated_energy_j=5e13,
            calculated_total_impact_energy_kt=0.026,  # 26 tons TNT
        )

    def _make_texas_ams_report(self) -> AMSFireball:
        return AMSFireball(
            event_id="2026-TX-001",
            date=datetime(2026, 3, 21, 3, 15, 0),
            latitude=30.0,
            longitude=-95.5,
            magnitude=-14.0,
            duration_seconds=6.0,
            num_reports=149,
            direction="NW to SE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True,
        )

    def test_texas_fireball_magnitude(self):
        """Texas fireball should register as exceptionally bright."""
        fb = self._make_texas_fireball()
        mag = fb.magnitude_estimate
        assert mag is not None
        assert mag < -10  # Exceptionally bright

    def test_texas_ams_debris_likely(self):
        """AMS report should indicate debris is likely."""
        report = self._make_texas_ams_report()
        assert report.debris_likely

    def test_texas_visible_from_nevada(self):
        """Texas fireball should NOT be visible from Nevada (too far)."""
        visible = is_visible_from(
            observer_lat=38.9, observer_lon=-117.4,
            event_lat=30.0, event_lon=-95.5,
            event_alt_km=80.0
        )
        # ~1400 miles away, 80km altitude - should not be visible
        assert not visible

    def test_texas_visible_from_houston(self):
        """Texas fireball should be visible from Houston."""
        visible = is_visible_from(
            observer_lat=29.76, observer_lon=-95.37,
            event_lat=30.0, event_lon=-95.5,
            event_alt_km=80.0
        )
        assert visible

    def test_texas_trajectory_and_debris(self):
        """Full trajectory calculation for Texas event."""
        result = calculate_trajectory(
            start_lat=30.5, start_lon=-96.0,
            end_lat=30.0, end_lon=-95.5,
            start_alt_km=80, end_alt_km=22,
            velocity_km_s=18.0
        )
        assert result.entry_direction in ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
        # Low terminal altitude should predict debris
        assert result.debris_field_center is not None
        debris_lat, debris_lon = result.debris_field_center
        # Debris should be roughly near the terminal point
        assert 29.0 < debris_lat < 31.0
        assert -97.0 < debris_lon < -94.0

    def test_texas_hopi_circles_search(self):
        """Generate Hopi circles search pattern for Texas debris field."""
        # Debris estimated near Willowbrook TX
        pattern = generate_hopi_circles(
            center_lat=30.0,
            center_lon=-95.5,
            initial_radius_miles=5.0,
            expansion_factor=2.0,
            max_radius_miles=80.0,
            num_circles=5
        )

        assert len(pattern.circles) == 5
        assert pattern.circles[0].radius_miles == 5.0
        assert pattern.circles[1].radius_miles == 10.0
        assert pattern.circles[2].radius_miles == 20.0
        assert pattern.circles[3].radius_miles == 40.0
        assert pattern.circles[4].radius_miles == 80.0

        # Willowbrook should be in inner circles
        assert pattern.circles[0].contains_point(30.0, -95.5)

        # Generate waypoints for ground search
        all_waypoints = pattern.get_all_waypoints(points_per_circle=8)
        assert len(all_waypoints) == 40  # 5 circles * 8 points

        # Prayer string should reference Texas coordinates
        prayer_str = pattern.to_prayer_string()
        assert "30.0N" in prayer_str
        assert "95.5W" in prayer_str

    def test_texas_full_prayer(self):
        """Full Prayer of Finding for the Texas event."""
        fb = self._make_texas_fireball()

        trajectory = calculate_trajectory(
            start_lat=30.5, start_lon=-96.0,
            end_lat=30.0, end_lon=-95.5,
            start_alt_km=80, end_alt_km=22,
            velocity_km_s=18.0
        )

        search_pattern = None
        if trajectory.debris_field_center:
            search_pattern = generate_hopi_circles(
                trajectory.debris_field_center[0],
                trajectory.debris_field_center[1],
                initial_radius_miles=5.0,
                max_radius_miles=80.0
            )

        prayer = generate_prayer_of_finding(
            timestamp=fb.date,
            lat=fb.latitude,
            lon=fb.longitude,
            magnitude=fb.magnitude_estimate,
            trajectory=trajectory,
            search_pattern=search_pattern,
            sky_conditions="texas-sky-clear"
        )

        # Verify complete prayer structure
        assert "nightwatch-find." in prayer
        assert "varek: 2026-03-21" in prayer
        assert "luminara-flash: 30.0N 95.5W" in prayer
        assert "vector-trace:" in prayer
        assert "magnitude:" in prayer
        assert "exceptional" in prayer or "extremely bright" in prayer
        assert "presa-witness: texas-sky-clear" in prayer
        assert "possible-debris:" in prayer
        assert "velmu-sky-gift." in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
