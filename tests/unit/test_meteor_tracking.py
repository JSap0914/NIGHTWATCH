"""
NIGHTWATCH Meteor Tracking Service Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

# Import meteor tracking components
from services.meteor_tracking.fireball_client import Fireball, CNEOSClient, CloseApproach, CADClient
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
    haversine_miles,
    SearchPattern,
)
from services.meteor_tracking.event_log import (
    EventLogWriter,
    HourlyScan,
    ScanEvent,
    classify_event_circle,
    create_scan_event_from_fireball,
    SCAN_CIRCLE_RADII,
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


class TestCNEOSLatLonParsing:
    """Test CNEOS lat-dir/lon-dir sign handling."""

    def test_parse_southern_hemisphere(self):
        """Verify S latitude gets negative sign."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lat-dir', 'lon', 'lon-dir', 'alt', 'energy', 'impact-e'],
            'data': [
                ['2026-03-17 12:57:00', '8.0', 'S', '52.5', 'W', None, '2.3', '0.082'],
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude == -8.0
        assert fireballs[0].longitude == -52.5

    def test_parse_northern_eastern(self):
        """Verify N/E coordinates stay positive."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lat-dir', 'lon', 'lon-dir', 'energy', 'impact-e'],
            'data': [
                ['2026-03-17 12:57:00', '41.4', 'N', '82.2', 'E', '5.0', '0.25'],
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude == 41.4
        assert fireballs[0].longitude == 82.2

    def test_parse_western_longitude(self):
        """Verify W longitude gets negative sign (Ohio fireball case)."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lat-dir', 'lon', 'lon-dir', 'energy', 'impact-e'],
            'data': [
                ['2026-03-17 12:57:00', '41.4', 'N', '82.2', 'W', '250.0', '0.25'],
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude == 41.4
        assert fireballs[0].longitude == -82.2

    def test_parse_null_location(self):
        """Verify null lat/lon handled gracefully."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lat-dir', 'lon', 'lon-dir', 'energy', 'impact-e'],
            'data': [
                ['2026-03-17 12:57:00', None, None, None, None, '2.3', '0.082'],
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude is None
        assert fireballs[0].longitude is None

    def test_parse_multiple_fireballs_mixed_hemispheres(self):
        """Parse multiple fireballs across different hemispheres."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lat-dir', 'lon', 'lon-dir', 'energy', 'impact-e'],
            'data': [
                ['2026-03-01 10:00:00', '35.0', 'N', '117.0', 'W', '1.0', '0.01'],
                ['2026-03-02 12:00:00', '33.5', 'S', '151.2', 'E', '2.0', '0.02'],
                ['2026-03-03 14:00:00', '55.4', 'S', '18.8', 'W', '3.0', '0.1'],
            ]
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 3
        # Nevada area
        assert fireballs[0].latitude == 35.0
        assert fireballs[0].longitude == -117.0
        # Sydney area
        assert fireballs[1].latitude == -33.5
        assert fireballs[1].longitude == 151.2
        # South Atlantic
        assert fireballs[2].latitude == -55.4
        assert fireballs[2].longitude == -18.8


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def test_distance_properties(self):
        """Test distance conversion properties."""
        approach = CloseApproach(
            designation="2026 FS",
            close_approach_date=datetime(2026, 3, 21, 14, 0),
            distance_au=0.005,
            distance_km=0.005 * 149597870.7,
            velocity_km_s=10.0,
            absolute_magnitude=25.0,
            estimated_diameter_m=30.0,
        )
        assert approach.distance_lunar == pytest.approx(0.005 * 149597870.7 / 384400.0, rel=0.01)
        assert approach.distance_miles == pytest.approx(approach.distance_km * 0.621371, rel=0.01)

    def test_inside_moon_orbit(self):
        """Test Moon orbit proximity check."""
        # Close approach inside Moon orbit
        close = CloseApproach(
            designation="2026 EG1",
            close_approach_date=datetime(2026, 3, 12, 3, 27),
            distance_au=0.002,
            distance_km=0.002 * 149597870.7,  # ~299,196 km < 384,400
            velocity_km_s=9.6,
            absolute_magnitude=27.0,
            estimated_diameter_m=12.0,
        )
        assert close.is_inside_moon_orbit

        # Far approach
        far = CloseApproach(
            designation="2026 CC3",
            close_approach_date=datetime(2026, 3, 11, 5, 0),
            distance_au=0.01,
            distance_km=0.01 * 149597870.7,  # ~1.5M km > 384,400
            velocity_km_s=5.0,
            absolute_magnitude=26.0,
            estimated_diameter_m=20.0,
        )
        assert not far.is_inside_moon_orbit

    def test_size_descriptions(self):
        """Test human-readable size descriptions."""
        cases = [
            (5.0, "car-sized"),
            (15.0, "bus-sized"),
            (40.0, "house-sized"),
            (100.0, "building-sized"),
            (200.0, "potentially hazardous"),
            (2000.0, "extinction-class"),
        ]
        for diameter, expected_phrase in cases:
            approach = CloseApproach(
                designation="test",
                close_approach_date=datetime.now(),
                distance_au=0.01,
                distance_km=1000000,
                velocity_km_s=10,
                absolute_magnitude=25,
                estimated_diameter_m=diameter,
            )
            assert expected_phrase in approach.size_description


class TestCADClient:
    """Test CAD API client parsing."""

    def test_parse_approaches(self):
        """Test parsing CAD API response."""
        client = CADClient()
        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel', 'h'],
            'data': [
                ['2026 FS', '2026-Mar-21 14:00', '0.00337', '9.5', '25.2'],
                ['2026 EG1', '2026-Mar-12 03:27', '0.00132', '9.6', '27.1'],
            ]
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) == 2
        assert approaches[0].designation == '2026 FS'
        assert approaches[0].distance_au == pytest.approx(0.00337, rel=0.01)
        assert approaches[1].designation == '2026 EG1'
        assert approaches[1].velocity_km_s == pytest.approx(9.6, rel=0.01)

    def test_estimate_diameter(self):
        """Test asteroid diameter estimation from absolute magnitude."""
        # H=25 should give roughly 20-40m for typical albedo
        d = CADClient._estimate_diameter(25.0, albedo=0.14)
        assert 20 < d < 50

        # Brighter (lower H) = larger
        d_bright = CADClient._estimate_diameter(20.0, albedo=0.14)
        d_dim = CADClient._estimate_diameter(30.0, albedo=0.14)
        assert d_bright > d_dim

    def test_parse_empty_response(self):
        """Test parsing empty CAD response."""
        client = CADClient()
        assert client._parse_approaches({}) == []
        assert client._parse_approaches({'data': [], 'fields': []}) == []


class TestClassifyEventCircle:
    """Test Hopi circle classification."""

    def test_home_base_event(self):
        """Event at home base should be circle 0."""
        idx, dist = classify_event_circle(38.9, -117.4, 38.9, -117.4)
        assert idx == 0
        assert dist < 1

    def test_circle_1_event(self):
        """Event 50 miles away should be in circle 1 (100mi radius)."""
        # ~50 miles north of home
        idx, dist = classify_event_circle(39.6, -117.4, 38.9, -117.4)
        assert idx == 1
        assert 40 < dist < 60

    def test_distant_event(self):
        """Event 1800 miles away should be in circle 5 or beyond."""
        # Ohio (1800mi from Nevada)
        idx, dist = classify_event_circle(41.4, -82.2, 38.9, -117.4)
        assert dist > 1500
        # Should be in circle 5 (2000mi) or beyond
        assert idx in [5, -1]

    def test_beyond_all_circles(self):
        """Event very far away should be -1."""
        # Tokyo
        idx, dist = classify_event_circle(35.6, 139.7, 38.9, -117.4)
        assert idx == -1
        assert dist > 5000


class TestEventLogWriter:
    """Test the event log writer."""

    def test_build_scan_empty(self):
        """Build scan with no events."""
        writer = EventLogWriter(log_dir="/tmp/nightwatch_test_logs")
        scan = writer.build_scan(fireballs=[], close_approaches=[])
        assert isinstance(scan, HourlyScan)
        assert len(scan.events) == 0
        assert scan.home_lat == 38.9

    def test_build_scan_with_fireballs(self):
        """Build scan with fireball events."""
        writer = EventLogWriter(log_dir="/tmp/nightwatch_test_logs")
        fireballs = [
            Fireball(
                date=datetime(2026, 3, 17, 12, 57),
                latitude=41.4,
                longitude=-82.2,
                altitude_km=80.0,
                velocity_km_s=17.9,
                total_radiated_energy_j=1e14,
                calculated_total_impact_energy_kt=0.25,
            ),
            Fireball(
                date=datetime(2026, 3, 2, 1, 19),
                latitude=32.5,
                longitude=-91.5,
                altitude_km=77.0,
                velocity_km_s=13.4,
                total_radiated_energy_j=1e11,
                calculated_total_impact_energy_kt=0.01,
            ),
        ]
        scan = writer.build_scan(fireballs=fireballs, close_approaches=[])
        assert len(scan.events) == 2
        # Events should be classified into circles
        for event in scan.events:
            assert event.circle_index is not None
            assert event.distance_from_home_mi > 0
            assert event.prayer is not None

    def test_build_scan_with_approaches(self):
        """Build scan with NEO close approaches."""
        writer = EventLogWriter(log_dir="/tmp/nightwatch_test_logs")
        approaches = [
            CloseApproach(
                designation="2026 FS",
                close_approach_date=datetime(2026, 3, 21, 14, 0),
                distance_au=0.005,
                distance_km=747989,
                velocity_km_s=9.5,
                absolute_magnitude=25.0,
                estimated_diameter_m=30.0,
            ),
        ]
        scan = writer.build_scan(fireballs=[], close_approaches=approaches)
        assert len(scan.neo_approaches) == 1

    def test_write_scan_creates_file(self, tmp_path):
        """Test that write_scan creates a markdown file."""
        writer = EventLogWriter(log_dir=str(tmp_path))
        scan = writer.build_scan(
            fireballs=[
                Fireball(
                    date=datetime(2026, 3, 17, 12, 57),
                    latitude=41.4,
                    longitude=-82.2,
                    altitude_km=80.0,
                    velocity_km_s=17.9,
                    total_radiated_energy_j=1e14,
                    calculated_total_impact_energy_kt=0.25,
                ),
            ],
            close_approaches=[
                CloseApproach(
                    designation="2026 FS",
                    close_approach_date=datetime(2026, 3, 21, 14, 0),
                    distance_au=0.005,
                    distance_km=747989,
                    velocity_km_s=9.5,
                    absolute_magnitude=25.0,
                    estimated_diameter_m=30.0,
                ),
            ],
            next_shower_name="Lyrids",
            next_shower_date="2026-04-21",
            scan_time=datetime(2026, 3, 21, 14, 0),
        )

        filepath = writer.write_scan(scan)
        assert filepath.exists()
        content = filepath.read_text()

        # Verify key sections
        assert "NIGHTWATCH Hourly Event Scan" in content
        assert "nightwatch-scan." in content
        assert "CIRCLE 0" in content
        assert "CIRCLE 1" in content
        assert "NEW DAYS" in content
        assert "nightwatch-status." in content
        assert "2026 FS" in content
        assert "Lyrids" in content
        assert "nightwatch-find." in content

    def test_scan_event_from_fireball_null_coords(self):
        """Fireball with null coords should return None."""
        fb = Fireball(
            date=datetime.now(),
            latitude=None,
            longitude=None,
            altitude_km=None,
            velocity_km_s=None,
            total_radiated_energy_j=1e10,
            calculated_total_impact_energy_kt=0.01,
        )
        event = create_scan_event_from_fireball(fb, 38.9, -117.4)
        assert event is None

    def test_events_by_circle_grouping(self):
        """Test that events_by_circle groups correctly."""
        scan = HourlyScan(
            scan_time=datetime.now(),
            home_lat=38.9,
            home_lon=-117.4,
            home_name="Test",
            search_pattern=generate_hopi_circles(38.9, -117.4),
        )
        scan.events = [
            ScanEvent("fireball", datetime.now(), 39.0, -117.0, 1, 50, "test1"),
            ScanEvent("fireball", datetime.now(), 41.0, -82.0, 5, 1800, "test2"),
            ScanEvent("fireball", datetime.now(), 39.5, -117.5, 1, 80, "test3"),
        ]
        grouped = scan.events_by_circle
        assert len(grouped[1]) == 2  # Two events in circle 1
        assert len(grouped[5]) == 1  # One event in circle 5


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
