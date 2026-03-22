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
    is_visible_from,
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
from services.meteor_tracking.close_approach_client import (
    CADClient,
    CloseApproach,
    ThreatLevel,
    estimate_diameter_from_h,
    generate_approach_prayer,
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


class TestCloseApproach:
    """Test CloseApproach dataclass and threat classification."""

    def _make_approach(self, **kwargs) -> CloseApproach:
        """Helper to create CloseApproach with defaults."""
        defaults = dict(
            designation="2024 BX1",
            close_approach_date=datetime.utcnow() + timedelta(hours=12),
            distance_au=0.001,
            distance_ld=0.389,
            distance_km=149597.87,
            relative_velocity_km_s=15.2,
            absolute_magnitude_h=30.0,
            estimated_diameter_m_min=1.0,
            estimated_diameter_m_max=3.0,
            is_potentially_hazardous=False,
            orbit_id="123",
            fullname="(2024 BX1)",
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_threat_level_alert_pha(self):
        """PHA objects should be ALERT level."""
        approach = self._make_approach(is_potentially_hazardous=True, distance_ld=5.0)
        assert approach.threat_level == ThreatLevel.ALERT

    def test_threat_level_alert_close(self):
        """Objects closer than 1 LD should be ALERT."""
        approach = self._make_approach(distance_ld=0.5)
        assert approach.threat_level == ThreatLevel.ALERT

    def test_threat_level_watch(self):
        """Objects at 1-2 LD should be WATCH."""
        approach = self._make_approach(distance_ld=1.5)
        assert approach.threat_level == ThreatLevel.WATCH

    def test_threat_level_significant(self):
        """Objects at <5 LD and >10m should be SIGNIFICANT."""
        approach = self._make_approach(
            distance_ld=3.5,
            estimated_diameter_m_max=25.0
        )
        assert approach.threat_level == ThreatLevel.SIGNIFICANT

    def test_threat_level_notable(self):
        """Objects at <10 LD should be NOTABLE."""
        approach = self._make_approach(
            distance_ld=7.0,
            estimated_diameter_m_max=5.0
        )
        assert approach.threat_level == ThreatLevel.NOTABLE

    def test_threat_level_routine(self):
        """Distant small objects should be ROUTINE."""
        approach = self._make_approach(
            distance_ld=15.0,
            estimated_diameter_m_max=3.0
        )
        assert approach.threat_level == ThreatLevel.ROUTINE

    def test_diameter_str_meters(self):
        """Test diameter formatting in meters."""
        approach = self._make_approach(
            estimated_diameter_m_min=5.0,
            estimated_diameter_m_max=12.0
        )
        assert approach.estimated_diameter_str == "5-12 m"

    def test_diameter_str_km(self):
        """Test diameter formatting in km for large objects."""
        approach = self._make_approach(
            estimated_diameter_m_min=1200.0,
            estimated_diameter_m_max=2500.0
        )
        assert "km" in approach.estimated_diameter_str

    def test_diameter_str_unknown(self):
        """Test diameter formatting when unknown."""
        approach = self._make_approach(
            estimated_diameter_m_min=None,
            estimated_diameter_m_max=None
        )
        assert approach.estimated_diameter_str == "unknown"

    def test_approach_id(self):
        """Test unique approach ID generation."""
        approach = self._make_approach(
            designation="2026 AB3",
            close_approach_date=datetime(2026, 3, 21, 14, 30)
        )
        assert approach.approach_id == "cad_2026_AB3_20260321"

    def test_lexicon_str(self):
        """Test Lexicon-style output formatting."""
        approach = self._make_approach(
            designation="2026 XY",
            distance_ld=3.2,
            relative_velocity_km_s=22.5
        )
        lexicon = approach.lexicon_str
        assert "2026 XY" in lexicon
        assert "3.2LD" in lexicon
        assert "22.5km/s" in lexicon

    def test_hours_until_approach_future(self):
        """Test hours calculation for future approach."""
        approach = self._make_approach(
            close_approach_date=datetime.utcnow() + timedelta(hours=6)
        )
        hours = approach.hours_until_approach()
        assert 5.5 < hours < 6.5

    def test_hours_until_approach_past(self):
        """Test hours calculation for past approach."""
        approach = self._make_approach(
            close_approach_date=datetime.utcnow() - timedelta(hours=3)
        )
        hours = approach.hours_until_approach()
        assert hours < 0


class TestEstimateDiameter:
    """Test H-magnitude to diameter conversion."""

    def test_bright_object_large(self):
        """Bright H magnitude should give large diameter."""
        d_min, d_max = estimate_diameter_from_h(15.0)
        # H=15 is roughly 2-5 km diameter
        assert d_min > 1000  # > 1 km
        assert d_max > d_min

    def test_faint_object_small(self):
        """Faint H magnitude should give small diameter."""
        d_min, d_max = estimate_diameter_from_h(30.0)
        # H=30 is roughly 1-5 m diameter
        assert d_min < 10  # < 10 m
        assert d_max > d_min

    def test_medium_object(self):
        """Medium H magnitude check."""
        d_min, d_max = estimate_diameter_from_h(22.0)
        # H=22 is roughly 100-200 m
        assert 50 < d_min < 500
        assert d_max > d_min

    def test_albedo_range(self):
        """Dark albedo should give larger diameter than bright."""
        d_min, d_max = estimate_diameter_from_h(25.0)
        assert d_max > d_min * 2  # sqrt(0.25/0.05) ~ 2.24x


class TestCADClientParsing:
    """Test CAD API response parsing."""

    def test_parse_approaches_valid(self):
        """Test parsing a valid CAD API response."""
        client = CADClient()
        mock_data = {
            'fields': ['des', 'orbit_id', 'jd', 'cd', 'dist', 'dist_min',
                        'dist_max', 'v_rel', 'v_inf', 'h', 'fullname'],
            'data': [
                ['2024 BX1', '8', '2460330.5', '2024-Jan-21 00:32',
                 '0.00001', '0.000005', '0.00002', '15.2', '14.8', '32.0',
                 '    (2024 BX1)'],
                ['2026 AB3', '12', '2461234.5', '2026-Mar-22 14:00',
                 '0.005', '0.004', '0.006', '22.1', '21.5', '26.0',
                 '    (2026 AB3)'],
            ]
        }

        approaches = client._parse_approaches(mock_data)
        assert len(approaches) == 2

        # First approach
        assert approaches[0].designation == "2024 BX1"
        assert approaches[0].relative_velocity_km_s == 15.2
        assert approaches[0].absolute_magnitude_h == 32.0
        assert approaches[0].fullname == "(2024 BX1)"

        # Second approach
        assert approaches[1].designation == "2026 AB3"
        assert approaches[1].distance_au == 0.005

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = CADClient()
        approaches = client._parse_approaches({'count': 0})
        assert approaches == []

    def test_parse_approaches_missing_fields(self):
        """Test graceful handling of missing fields."""
        client = CADClient()
        mock_data = {
            'fields': ['des', 'cd', 'dist'],
            'data': [
                ['2026 ZZ', '2026-Mar-21', '0.01'],
            ]
        }
        approaches = client._parse_approaches(mock_data)
        assert len(approaches) == 1
        assert approaches[0].designation == "2026 ZZ"
        assert approaches[0].relative_velocity_km_s == 0.0  # Default

    def test_parse_cad_datetime_formats(self):
        """Test various date formats from CAD API."""
        client = CADClient()

        dt = client._parse_cad_datetime("2026-Mar-21 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 21
        assert dt.hour == 14

        dt = client._parse_cad_datetime("2026-03-21 14:30")
        assert dt.month == 3

        dt = client._parse_cad_datetime("2026-Mar-21")
        assert dt.day == 21


class TestApproachPrayer:
    """Test Lexicon-style close approach report generation."""

    def _make_approach(self, **kwargs) -> CloseApproach:
        defaults = dict(
            designation="2026 AB3",
            close_approach_date=datetime.utcnow() + timedelta(hours=12),
            distance_au=0.005,
            distance_ld=1.95,
            distance_km=747989.0,
            relative_velocity_km_s=22.1,
            absolute_magnitude_h=26.0,
            estimated_diameter_m_min=15.0,
            estimated_diameter_m_max=35.0,
            is_potentially_hazardous=False,
            orbit_id="12",
            fullname="(2026 AB3)",
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_empty_prayer(self):
        """Test prayer with no approaches."""
        prayer = generate_approach_prayer([])
        assert "nightwatch-approach-scan." in prayer
        assert "neo-clear" in prayer
        assert "velmu-sky-quiet." in prayer

    def test_prayer_with_watch_level(self):
        """Test prayer with WATCH-level approach."""
        approach = self._make_approach(distance_ld=1.5)
        prayer = generate_approach_prayer([approach])
        assert "nightwatch-approach-scan." in prayer
        assert "WATCH" in prayer
        assert "2026 AB3" in prayer
        assert "presa-sky-aware." in prayer
        assert "do-good-us." in prayer

    def test_prayer_with_mixed_levels(self):
        """Test prayer with multiple threat levels."""
        approaches = [
            self._make_approach(designation="2026 CLOSE", distance_ld=0.8),
            self._make_approach(designation="2026 FAR", distance_ld=12.0,
                                estimated_diameter_m_max=3.0),
        ]
        prayer = generate_approach_prayer(approaches)
        assert "ALERT" in prayer
        assert "2026 CLOSE" in prayer
        # 2026 FAR is routine, should show in count
        assert "routine-passes: 1" in prayer


class TestHopiCirclesExtended:
    """Extended tests for Hopi circles functionality."""

    def test_haversine_miles_same_point(self):
        """Distance from a point to itself should be zero."""
        d = haversine_miles(39.5, -117.0, 39.5, -117.0)
        assert d == pytest.approx(0.0, abs=0.01)

    def test_haversine_miles_known_distance(self):
        """Test haversine with roughly known distance (Reno to Las Vegas ~340mi)."""
        d = haversine_miles(39.53, -119.81, 36.17, -115.14)
        assert 300 < d < 400

    def test_search_circle_contains_point(self):
        """Test point containment within a search circle."""
        circle = SearchCircle(
            center_lat=39.5,
            center_lon=-117.0,
            radius_miles=50.0,
            priority=1
        )
        # Point at center should be contained
        assert circle.contains_point(39.5, -117.0)
        # Point far away should not
        assert not circle.contains_point(45.0, -117.0)

    def test_search_circle_radius_km(self):
        """Test miles to km conversion."""
        circle = SearchCircle(center_lat=0, center_lon=0, radius_miles=10.0, priority=1)
        assert circle.radius_km == pytest.approx(16.0934, rel=0.01)

    def test_generate_waypoints_count(self):
        """Test waypoint generation produces correct count."""
        waypoints = generate_waypoints_on_circle(39.5, -117.0, 10.0, num_points=8)
        assert len(waypoints) == 8

    def test_generate_waypoints_distance(self):
        """Test waypoints are approximately at the correct radius."""
        center_lat, center_lon = 39.5, -117.0
        radius_miles = 10.0
        waypoints = generate_waypoints_on_circle(center_lat, center_lon, radius_miles, num_points=8)

        for lat, lon in waypoints:
            d = haversine_miles(center_lat, center_lon, lat, lon)
            assert d == pytest.approx(radius_miles, rel=0.05)

    def test_hopi_circles_max_radius_clamp(self):
        """Test that circles respect max_radius_miles."""
        pattern = generate_hopi_circles(
            center_lat=39.5, center_lon=-117.0,
            initial_radius_miles=10,
            expansion_factor=3,
            max_radius_miles=50,
            num_circles=10
        )
        for circle in pattern.circles:
            assert circle.radius_miles <= 50


class TestStatusPrayer:
    """Test status prayer generation."""

    def test_status_with_active_windows(self):
        """Test status prayer when windows are active."""
        prayer = generate_status_prayer(
            active_windows=2,
            last_check=datetime(2026, 3, 21, 10, 0),
            known_fireballs=5,
            next_shower_name="Lyrids",
            next_shower_date="2026-04-21"
        )
        assert "nightwatch-status." in prayer
        assert "watch-windows-active: 2" in prayer
        assert "fireballs-known: 5" in prayer
        assert "Lyrids" in prayer
        assert "es-home-nightwatch." in prayer

    def test_status_no_windows(self):
        """Test status prayer with no active windows."""
        prayer = generate_status_prayer(
            active_windows=0,
            last_check=None,
            known_fireballs=0,
        )
        assert "ne (none)" in prayer
        assert "ne-yet" in prayer


class TestTrajectoryExtended:
    """Tests for previously untested trajectory functions."""

    def test_estimate_trajectory_from_single_point(self):
        """Test single-point trajectory estimation."""
        from services.meteor_tracking.trajectory import estimate_trajectory_from_single_point

        result = estimate_trajectory_from_single_point(39.5, -117.0, velocity_km_s=25.0)

        assert result.entry_direction == "unknown"
        assert result.travel_direction == "unknown"
        assert result.entry_angle_deg == 45.0
        assert result.velocity_km_s == 25.0
        assert result.last_seen_lat == 39.5
        assert result.last_seen_lon == -117.0
        assert result.debris_field_center is None

    def test_estimate_trajectory_default_velocity(self):
        """Test single-point with default velocity."""
        from services.meteor_tracking.trajectory import estimate_trajectory_from_single_point

        result = estimate_trajectory_from_single_point(39.5, -117.0)
        assert result.velocity_km_s == 20.0

    def test_get_visibility_radius_km(self):
        """Test visibility radius calculation."""
        from services.meteor_tracking.trajectory import get_visibility_radius_km
        import math

        # At 80km altitude, 10 degree elevation
        radius = get_visibility_radius_km(80.0, min_elevation_deg=10.0)
        assert radius > 0
        assert radius == pytest.approx(80.0 / math.tan(math.radians(10.0)), rel=0.01)

        # Higher altitude = greater visibility
        radius_high = get_visibility_radius_km(120.0, min_elevation_deg=10.0)
        assert radius_high > radius

        # Lower minimum elevation = greater visibility
        radius_low_elev = get_visibility_radius_km(80.0, min_elevation_deg=5.0)
        assert radius_low_elev > radius

    def test_trajectory_vector_trace_str(self):
        """Test TrajectoryResult.vector_trace_str property."""
        result = TrajectoryResult(
            entry_direction="NE",
            travel_direction="SW",
            entry_angle_deg=35.7,
            velocity_km_s=25.0,
        )
        assert result.vector_trace_str == "NE to SW, 36 entry"

    def test_trajectory_no_altitude_defaults(self):
        """Test trajectory calculation without altitude data."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
        )
        assert result.entry_angle_deg == 45.0  # Default when no altitude
        assert result.debris_field_center is None  # No debris without altitude

    def test_trajectory_high_terminal_altitude_no_debris(self):
        """Test that high terminal altitude produces no debris prediction."""
        result = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
            start_alt_km=80, end_alt_km=40,  # High terminal = burned up
        )
        assert result.debris_field_center is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
