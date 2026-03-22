"""
NIGHTWATCH Meteor Tracking Service Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

# Import meteor tracking components
from services.meteor_tracking.fireball_client import (
    Fireball, CNEOSClient,
    CloseApproach, CNEOSCloseApproachClient,
)
from services.meteor_tracking.shower_calendar import (
    ShowerCalendar,
    MeteorShower,
    get_next_major_shower,
)
from services.meteor_tracking.trajectory import (
    calculate_trajectory,
    is_visible_from,
    TrajectoryResult,
)
from services.meteor_tracking.hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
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
    generate_prayer_of_approach,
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


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs) -> CloseApproach:
        """Helper to create a CloseApproach with defaults."""
        defaults = dict(
            designation="2026 AB1",
            orbit_id="42",
            jd_close=2461234.5,
            close_date=datetime(2026, 3, 25, 14, 30),
            distance_au=0.01,
            distance_ld=3.89,
            distance_km=1495978.7,
            velocity_km_s=12.5,
            velocity_km_h=45000.0,
            h_magnitude=24.0,
            estimated_diameter_m=50.0,
            body="Earth",
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_coordinates_str(self):
        """Test approach string formatting."""
        approach = self._make_approach()
        s = approach.coordinates_str
        assert "2026 AB1" in s
        assert "3.9" in s  # distance_ld

    def test_is_potentially_hazardous_true(self):
        """Test PHA detection for large close object."""
        approach = self._make_approach(h_magnitude=20.0, distance_au=0.03)
        assert approach.is_potentially_hazardous

    def test_is_potentially_hazardous_false_too_small(self):
        """Small objects (H > 22) are not PHAs."""
        approach = self._make_approach(h_magnitude=26.0, distance_au=0.03)
        assert not approach.is_potentially_hazardous

    def test_is_potentially_hazardous_false_too_far(self):
        """Distant objects are not PHAs."""
        approach = self._make_approach(h_magnitude=20.0, distance_au=0.1)
        assert not approach.is_potentially_hazardous

    def test_is_potentially_hazardous_no_magnitude(self):
        """Objects without magnitude data are not PHA."""
        approach = self._make_approach(h_magnitude=None, distance_au=0.01)
        assert not approach.is_potentially_hazardous

    def test_distance_earth_radii(self):
        """Test Earth radii conversion."""
        approach = self._make_approach(distance_km=6371.0)
        assert abs(approach.distance_earth_radii - 1.0) < 0.001

    def test_threat_level_close_large(self):
        """Large object within 1 LD = CLOSE threat."""
        approach = self._make_approach(distance_ld=0.5, estimated_diameter_m=100)
        assert approach.threat_level == "CLOSE"

    def test_threat_level_close_small(self):
        """Small object within 1 LD = close (lowercase)."""
        approach = self._make_approach(distance_ld=0.5, estimated_diameter_m=5)
        assert approach.threat_level == "close"

    def test_threat_level_near(self):
        """Object between 1-5 LD = near."""
        approach = self._make_approach(distance_ld=3.0)
        assert approach.threat_level == "near"

    def test_threat_level_passing(self):
        """Object between 5-20 LD = passing."""
        approach = self._make_approach(distance_ld=10.0)
        assert approach.threat_level == "passing"

    def test_threat_level_distant(self):
        """Object beyond 20 LD = distant."""
        approach = self._make_approach(distance_ld=25.0)
        assert approach.threat_level == "distant"

    def test_size_estimate_str_meters(self):
        """Test size formatting for meter-scale objects."""
        approach = self._make_approach(estimated_diameter_m=50.0)
        assert approach.size_estimate_str == "50m"

    def test_size_estimate_str_kilometers(self):
        """Test size formatting for km-scale objects."""
        approach = self._make_approach(estimated_diameter_m=1500.0)
        assert approach.size_estimate_str == "1.5km"

    def test_size_estimate_str_centimeters(self):
        """Test size formatting for sub-meter objects."""
        approach = self._make_approach(estimated_diameter_m=0.3)
        assert approach.size_estimate_str == "30cm"

    def test_size_estimate_str_unknown(self):
        """Test size formatting when unknown."""
        approach = self._make_approach(estimated_diameter_m=None)
        assert approach.size_estimate_str == "size-unknown"


class TestCNEOSCloseApproachClient:
    """Test the Close Approach Data API client."""

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing a valid CAD API response."""
        client = CNEOSCloseApproachClient()
        # Simulated CAD API response format
        data = {
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "v_rel", "h", "body"],
            "data": [
                ["2026 AB1", "42", "2461234.5", "2026-Mar-25 14:30", "0.01", "12.5", "24.0", "Earth"],
                ["2026 CD2", "7", "2461236.0", "2026-Mar-27 08:15", "0.03", "8.2", "28.5", "Earth"],
            ]
        }
        result = client._parse_approaches(data)
        assert len(result) == 2

        a1 = result[0]
        assert a1.designation == "2026 AB1"
        assert a1.orbit_id == "42"
        assert abs(a1.distance_au - 0.01) < 0.001
        assert abs(a1.velocity_km_s - 12.5) < 0.1
        assert a1.h_magnitude == 24.0
        assert a1.body == "Earth"
        assert a1.estimated_diameter_m is not None
        assert a1.estimated_diameter_m > 0

    def test_parse_approaches_missing_fields(self):
        """Test parsing with partial data."""
        client = CNEOSCloseApproachClient()
        data = {
            "fields": ["des", "cd", "dist", "v_rel"],
            "data": [
                ["2026 XY", "2026-Mar-22 10:00", "0.005", "15.0"],
            ]
        }
        result = client._parse_approaches(data)
        assert len(result) == 1
        assert result[0].designation == "2026 XY"
        assert result[0].h_magnitude is None
        assert result[0].estimated_diameter_m is None

    def test_parse_approaches_bad_row(self):
        """Test that bad rows are skipped gracefully."""
        client = CNEOSCloseApproachClient()
        data = {
            "fields": ["des", "cd", "dist", "v_rel"],
            "data": [
                ["good", "2026-Mar-22 10:00", "0.005", "15.0"],
                [],  # Bad row
                ["also-good", "2026-Mar-23 12:00", "0.02", "10.0"],
            ]
        }
        result = client._parse_approaches(data)
        assert len(result) == 2

    def test_parse_datetime_formats(self):
        """Test various CAD API datetime formats."""
        client = CNEOSCloseApproachClient()

        dt = client._parse_datetime("2026-Mar-22 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22
        assert dt.hour == 14

        dt2 = client._parse_datetime("2026-03-22 14:30")
        assert dt2.month == 3

    def test_diameter_estimation(self):
        """Test that diameter estimation from H magnitude is reasonable."""
        client = CNEOSCloseApproachClient()
        data = {
            "fields": ["des", "cd", "dist", "v_rel", "h"],
            "data": [
                # H=22 should be ~140m (typical PHA threshold)
                ["test-140m", "2026-Mar-22 10:00", "0.01", "10.0", "22.0"],
                # H=30 should be very small (~5m)
                ["test-5m", "2026-Mar-22 10:00", "0.01", "10.0", "30.0"],
                # H=17 should be ~1km+
                ["test-1km", "2026-Mar-22 10:00", "0.01", "10.0", "17.0"],
            ]
        }
        result = client._parse_approaches(data)

        # H=22 ~ 100-200m
        assert 50 < result[0].estimated_diameter_m < 300

        # H=30 ~ 3-10m
        assert 1 < result[1].estimated_diameter_m < 20

        # H=17 ~ 1-3km
        assert 500 < result[2].estimated_diameter_m < 5000


class TestPrayerOfApproach:
    """Test the Prayer of Approach generation."""

    def test_basic_approach_prayer(self):
        """Test generating a basic approach prayer."""
        prayer = generate_prayer_of_approach(
            designation="2026 AB1",
            close_date=datetime(2026, 3, 25, 14, 30),
            distance_ld=3.9,
            distance_km=1495978.7,
            velocity_km_s=12.5,
            h_magnitude=24.0,
            diameter_estimate="50m",
            threat_level="near",
        )

        assert "nightwatch-approach." in prayer
        assert "object-name: 2026 AB1" in prayer
        assert "varek-approach:" in prayer
        assert "distance-passage:" in prayer
        assert "3.9 lunar-distances" in prayer
        assert "velocity-incoming:" in prayer
        assert "12.5 km/s" in prayer
        assert "H=24.0" in prayer
        assert "size-estimate: 50m" in prayer
        assert "near-passage" in prayer
        assert "velmu-sky-vigil." in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer

    def test_close_threat_prayer(self):
        """Test prayer with CLOSE threat level."""
        prayer = generate_prayer_of_approach(
            designation="2026 DANGER",
            close_date=datetime(2026, 3, 22, 6, 0),
            distance_ld=0.5,
            distance_km=192000,
            velocity_km_s=25.0,
            h_magnitude=20.0,
            diameter_estimate="200m",
            threat_level="CLOSE",
        )

        assert "presa-alert" in prayer
        assert "close-passage, large-body" in prayer

    def test_distant_threat_prayer(self):
        """Test prayer with distant threat level."""
        prayer = generate_prayer_of_approach(
            designation="2026 FAR",
            close_date=datetime(2026, 4, 1, 12, 0),
            distance_ld=25.0,
            distance_km=9600000,
            velocity_km_s=5.0,
            threat_level="distant",
        )

        assert "distant-passage" in prayer

    def test_approach_prayer_no_magnitude(self):
        """Test prayer when H magnitude is unknown."""
        prayer = generate_prayer_of_approach(
            designation="2026 UNKNOWN",
            close_date=datetime(2026, 3, 22),
            distance_ld=10.0,
            distance_km=3840000,
            velocity_km_s=8.0,
            h_magnitude=None,
            diameter_estimate="size-unknown",
            threat_level="passing",
        )

        assert "absolute-magnitude" not in prayer
        assert "size-estimate: size-unknown" in prayer


class TestUpdatedStatusPrayer:
    """Test the updated status prayer with NEO approach count."""

    def test_status_includes_approaches(self):
        """Test that status prayer includes NEO approach count."""
        from services.meteor_tracking.lexicon_prayers import generate_status_prayer
        status = generate_status_prayer(
            active_windows=1,
            last_check=datetime(2026, 3, 22, 12, 0),
            known_fireballs=3,
            known_approaches=5,
        )
        assert "neo-approaches-tracked: 5" in status
        assert "fireballs-known: 3" in status

    def test_status_zero_approaches(self):
        """Test status with zero approaches (backwards compatible)."""
        from services.meteor_tracking.lexicon_prayers import generate_status_prayer
        status = generate_status_prayer(
            active_windows=0,
            last_check=None,
            known_fireballs=0,
        )
        assert "neo-approaches-tracked: 0" in status
        assert "ne-yet" in status


class TestHopiCirclesWaypoints:
    """Test waypoint generation for ground search."""

    def test_generate_waypoints(self):
        """Test that waypoints are generated on circle perimeter."""
        waypoints = generate_waypoints_on_circle(
            center_lat=39.5,
            center_lon=-117.0,
            radius_miles=10.0,
            num_points=8
        )
        assert len(waypoints) == 8
        for lat, lon in waypoints:
            assert isinstance(lat, float)
            assert isinstance(lon, float)

    def test_waypoints_are_at_correct_distance(self):
        """Test that waypoints are approximately at the specified radius."""
        from services.meteor_tracking.hopi_circles import haversine_miles
        center_lat, center_lon = 39.5, -117.0
        radius = 10.0
        waypoints = generate_waypoints_on_circle(center_lat, center_lon, radius, 8)

        for lat, lon in waypoints:
            dist = haversine_miles(center_lat, center_lon, lat, lon)
            # Should be within ~5% of radius (small approximation error at edges)
            assert abs(dist - radius) / radius < 0.05

    def test_circle_contains_point(self):
        """Test SearchCircle.contains_point method."""
        from services.meteor_tracking.hopi_circles import SearchCircle
        circle = SearchCircle(
            center_lat=39.5,
            center_lon=-117.0,
            radius_miles=10.0,
            priority=1
        )
        # Center should be contained
        assert circle.contains_point(39.5, -117.0)
        # Far point should not
        assert not circle.contains_point(40.5, -117.0)

    def test_circle_radius_km(self):
        """Test mile to km conversion."""
        from services.meteor_tracking.hopi_circles import SearchCircle
        circle = SearchCircle(39.5, -117.0, 10.0, 1)
        assert abs(circle.radius_km - 16.0934) < 0.01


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


class TestNEOIntegration:
    """Integration tests for NEO close approach tracking."""

    def test_approach_to_prayer_flow(self):
        """Test full flow: CloseApproach → Prayer of Approach."""
        # 1. Simulate parsed close approach data
        approach = CloseApproach(
            designation="2026 QR7",
            orbit_id="15",
            jd_close=2461234.5,
            close_date=datetime(2026, 3, 25, 14, 30),
            distance_au=0.008,
            distance_ld=3.11,
            distance_km=1196782.9,
            velocity_km_s=18.7,
            velocity_km_h=67320.0,
            h_magnitude=25.5,
            estimated_diameter_m=25.0,
            body="Earth",
        )

        # 2. Check threat level
        assert approach.threat_level == "near"
        assert not approach.is_potentially_hazardous  # H > 22

        # 3. Generate prayer
        prayer = generate_prayer_of_approach(
            designation=approach.designation,
            close_date=approach.close_date,
            distance_ld=approach.distance_ld,
            distance_km=approach.distance_km,
            velocity_km_s=approach.velocity_km_s,
            h_magnitude=approach.h_magnitude,
            diameter_estimate=approach.size_estimate_str,
            threat_level=approach.threat_level,
        )

        # 4. Verify prayer structure
        assert "nightwatch-approach." in prayer
        assert "2026 QR7" in prayer
        assert "near-passage" in prayer
        assert "velmu-sky-vigil." in prayer

    def test_hazardous_approach_flow(self):
        """Test flow for a potentially hazardous asteroid."""
        approach = CloseApproach(
            designation="2026 HAZARD",
            orbit_id="1",
            jd_close=2461234.5,
            close_date=datetime(2026, 3, 22, 3, 0),
            distance_au=0.002,
            distance_ld=0.78,
            distance_km=299195.7,
            velocity_km_s=28.0,
            velocity_km_h=100800.0,
            h_magnitude=20.0,  # Large (~200m)
            estimated_diameter_m=200.0,
            body="Earth",
        )

        assert approach.is_potentially_hazardous
        assert approach.threat_level == "CLOSE"

        prayer = generate_prayer_of_approach(
            designation=approach.designation,
            close_date=approach.close_date,
            distance_ld=approach.distance_ld,
            distance_km=approach.distance_km,
            velocity_km_s=approach.velocity_km_s,
            h_magnitude=approach.h_magnitude,
            diameter_estimate=approach.size_estimate_str,
            threat_level=approach.threat_level,
        )

        assert "presa-alert" in prayer
        assert "close-passage, large-body" in prayer

    def test_approach_combined_with_fireball_flow(self):
        """Test that both fireballs and approaches work together in prayer system."""
        # Generate a fireball prayer
        fireball_prayer = generate_prayer_of_finding(
            timestamp=datetime(2026, 3, 22, 2, 15),
            lat=39.5,
            lon=-117.2,
            magnitude=-10,
            sky_conditions="nevada-sky-clear"
        )

        # Generate an approach prayer
        approach_prayer = generate_prayer_of_approach(
            designation="2026 TEST",
            close_date=datetime(2026, 3, 23, 8, 0),
            distance_ld=2.5,
            distance_km=960000,
            velocity_km_s=15.0,
            h_magnitude=26.0,
            diameter_estimate="15m",
            threat_level="near",
        )

        # Both should have the closing alchemical symbol
        assert "\U0001F70F" in fireball_prayer
        assert "\U0001F70F" in approach_prayer

        # Both should have do-good-us
        assert "do-good-us." in fireball_prayer
        assert "do-good-us." in approach_prayer

        # But different opening declarations
        assert "nightwatch-find." in fireball_prayer
        assert "nightwatch-approach." in approach_prayer


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
