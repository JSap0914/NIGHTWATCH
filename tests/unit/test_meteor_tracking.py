"""
NIGHTWATCH Meteor Tracking Service Tests
presa-nightwatch. velmu-test.
"""

import pytest
import math
from datetime import datetime, date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

# Import meteor tracking components
from services.meteor_tracking.fireball_client import Fireball, CNEOSClient
from services.meteor_tracking.shower_calendar import (
    ShowerCalendar,
    MeteorShower,
    get_next_major_shower,
    METEOR_SHOWERS_2026,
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
    generate_status_prayer,
    LexiconFormatter,
)
from services.meteor_tracking.neo_tracker import (
    NEOCloseApproach,
    NEOClient,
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


# =========================================================================
# NEW TESTS: Minor showers, active date ranges, NEO tracker
# =========================================================================


class TestMinorShowers:
    """Test the newly added minor meteor showers."""

    def test_gamma_normids_exists(self):
        """Test Gamma Normids is in the calendar."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Gamma Normids")
        assert shower is not None
        assert shower.iau_code == "GNO"
        assert shower.velocity_km_s == 56.0
        assert shower.radiant_constellation == "Norma"

    def test_eta_virginids_exists(self):
        """Test Eta Virginids is in the calendar."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Eta Virginids")
        assert shower is not None
        assert shower.iau_code == "EVI"
        assert shower.radiant_constellation == "Virgo"
        assert "4-year" in shower.notes

    def test_xi_herculids_exists(self):
        """Test Xi Herculids is in the calendar."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Xi Herculids")
        assert shower is not None
        assert shower.iau_code == "XHE"
        assert shower.radiant_constellation == "Hercules"

    def test_alpha_centaurids_exists(self):
        """Test Alpha Centaurids is in the calendar."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Alpha Centaurids")
        assert shower is not None
        assert shower.iau_code == "ACE"
        assert shower.radiant_dec < 0  # Southern hemisphere

    def test_total_shower_count(self):
        """Test we now have more showers than before."""
        assert len(METEOR_SHOWERS_2026) >= 13  # 9 major + 4 minor minimum

    def test_all_showers_have_iau_codes(self):
        """All showers should have IAU codes."""
        for shower in METEOR_SHOWERS_2026:
            assert shower.iau_code is not None, f"{shower.name} missing IAU code"
            assert len(shower.iau_code) == 3, f"{shower.name} IAU code should be 3 chars"


class TestActiveDateRanges:
    """Test the active date range functionality."""

    def test_all_showers_have_active_ranges(self):
        """All showers should have active start/end dates."""
        for shower in METEOR_SHOWERS_2026:
            assert shower.active_start is not None, f"{shower.name} missing active_start"
            assert shower.active_end is not None, f"{shower.name} missing active_end"
            assert shower.active_start <= shower.peak_start, \
                f"{shower.name}: active_start should be before peak_start"
            assert shower.active_end >= shower.peak_end, \
                f"{shower.name}: active_end should be after peak_end"

    def test_is_active_uses_activity_window(self):
        """is_active should use the broader activity window."""
        shower = MeteorShower(
            name="Test",
            peak_start=date(2026, 3, 14),
            peak_end=date(2026, 3, 15),
            zhr=6,
            radiant_ra=249.0,
            radiant_dec=-50.0,
            radiant_constellation="Norma",
            velocity_km_s=56.0,
            active_start=date(2026, 2, 25),
            active_end=date(2026, 3, 28),
        )
        # If today is in March, this should be active
        today = date.today()
        if date(2026, 2, 25) <= today <= date(2026, 3, 28):
            assert shower.is_active

    def test_is_at_peak(self):
        """is_at_peak should only use peak dates."""
        shower = MeteorShower(
            name="Test",
            peak_start=date(2026, 8, 11),
            peak_end=date(2026, 8, 13),
            zhr=100,
            radiant_ra=46.0,
            radiant_dec=58.0,
            radiant_constellation="Perseus",
            velocity_km_s=59.0,
            active_start=date(2026, 7, 17),
            active_end=date(2026, 8, 24),
        )
        # is_at_peak should be a separate check from is_active
        assert hasattr(shower, 'is_at_peak')

    def test_current_zhr_estimate_at_peak(self):
        """ZHR estimate should be full value at peak."""
        today = date.today()
        shower = MeteorShower(
            name="Test",
            peak_start=today,
            peak_end=today,
            zhr=100,
            radiant_ra=46.0,
            radiant_dec=58.0,
            radiant_constellation="Test",
            velocity_km_s=59.0,
            active_start=today - timedelta(days=20),
            active_end=today + timedelta(days=20),
        )
        assert shower.current_zhr_estimate() == 100.0

    def test_current_zhr_estimate_outside_window(self):
        """ZHR should be 0 outside activity window."""
        shower = MeteorShower(
            name="Test",
            peak_start=date(2025, 1, 1),
            peak_end=date(2025, 1, 2),
            zhr=100,
            radiant_ra=46.0,
            radiant_dec=58.0,
            radiant_constellation="Test",
            velocity_km_s=59.0,
            active_start=date(2025, 1, 1),
            active_end=date(2025, 1, 10),
        )
        assert shower.current_zhr_estimate() == 0.0

    def test_current_zhr_estimate_during_activity(self):
        """ZHR should be between 0 and max during activity window."""
        today = date.today()
        shower = MeteorShower(
            name="Test",
            peak_start=today + timedelta(days=10),
            peak_end=today + timedelta(days=11),
            zhr=100,
            radiant_ra=46.0,
            radiant_dec=58.0,
            radiant_constellation="Test",
            velocity_km_s=59.0,
            active_start=today - timedelta(days=5),
            active_end=today + timedelta(days=25),
        )
        zhr = shower.current_zhr_estimate()
        assert 0 < zhr < 100, f"ZHR should be partial during activity: {zhr}"


class TestVisibilityFromLatitude:
    """Test latitude-based visibility checking."""

    def test_gamma_normids_not_visible_from_nevada(self):
        """Gamma Normids (dec -50) should not be well visible from 39.5N."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Gamma Normids")
        # Culmination altitude = 90 - |39.5 - (-50)| = 90 - 89.5 = 0.5
        assert not shower.is_visible_from_latitude(39.5)

    def test_perseids_visible_from_nevada(self):
        """Perseids (dec +58) should be visible from Nevada."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Perseids")
        assert shower.is_visible_from_latitude(39.5)

    def test_eta_virginids_visible_from_nevada(self):
        """Eta Virginids (dec -4) should be visible from Nevada."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Eta Virginids")
        assert shower.is_visible_from_latitude(39.5)

    def test_get_active_showers_visible_from(self):
        """Test filtered active shower list by latitude."""
        calendar = ShowerCalendar()
        visible = calendar.get_active_showers_visible_from(39.5)
        # All returned showers should be visible
        for s in visible:
            assert s.is_visible_from_latitude(39.5)


class TestIAUCodeLookup:
    """Test IAU code-based shower lookup."""

    def test_lookup_by_iau_code(self):
        """Find shower by IAU three-letter code."""
        calendar = ShowerCalendar()
        per = calendar.get_shower_by_iau_code("PER")
        assert per is not None
        assert per.name == "Perseids"

    def test_lookup_case_insensitive(self):
        """IAU code lookup should be case-insensitive."""
        calendar = ShowerCalendar()
        gem = calendar.get_shower_by_iau_code("gem")
        assert gem is not None
        assert gem.name == "Geminids"

    def test_lookup_invalid_code(self):
        """Unknown IAU code should return None."""
        calendar = ShowerCalendar()
        assert calendar.get_shower_by_iau_code("ZZZ") is None


class TestTonightSummary:
    """Test the tonight summary generation."""

    def test_tonight_summary_returns_string(self):
        """Should return a non-empty string."""
        calendar = ShowerCalendar()
        summary = calendar.get_tonight_summary(39.5)
        assert isinstance(summary, str)
        assert len(summary) > 0

    def test_tonight_summary_includes_sporadic(self):
        """Summary should mention sporadic background rate."""
        calendar = ShowerCalendar()
        summary = calendar.get_tonight_summary()
        assert "poradic" in summary.lower()

    def test_tonight_summary_default_latitude(self):
        """Should use Nevada latitude by default."""
        calendar = ShowerCalendar()
        summary = calendar.get_tonight_summary()
        assert isinstance(summary, str)


class TestMonthBasedShowerParsing:
    """Test month-based shower reference parsing improvements."""

    def test_march_returns_highest_zhr(self):
        """March reference should return highest ZHR shower in March."""
        calendar = ShowerCalendar()
        shower = calendar.parse_shower_reference("what's happening in march")
        assert shower is not None
        # Should pick the highest ZHR shower peaking in March
        march_showers = [s for s in METEOR_SHOWERS_2026 if s.peak_start.month == 3]
        if march_showers:
            expected = max(march_showers, key=lambda s: s.zhr)
            assert shower.name == expected.name


class TestNEOCloseApproach:
    """Test NEO close approach dataclass."""

    def _make_neo(self, **kwargs):
        """Helper to create NEO with defaults."""
        defaults = {
            'designation': '2026 EG1',
            'close_approach_date': datetime(2026, 3, 12, 14, 30),
            'distance_au': 0.00215,
            'distance_ld': 0.84,
            'velocity_km_s': 9.6,
            'diameter_min_m': 8.0,
            'diameter_max_m': 12.0,
            'absolute_magnitude': 27.5,
        }
        defaults.update(kwargs)
        return NEOCloseApproach(**defaults)

    def test_distance_km(self):
        """Test AU to km conversion."""
        neo = self._make_neo(distance_au=0.01)
        assert neo.distance_km == pytest.approx(1_495_978.7, rel=1e-3)

    def test_distance_miles(self):
        """Test km to miles conversion."""
        neo = self._make_neo(distance_au=0.01)
        assert neo.distance_miles > 0

    def test_size_category_bus(self):
        """Test bus-sized classification."""
        neo = self._make_neo(diameter_max_m=12.0)
        assert neo.size_category == "bus-sized"

    def test_size_category_house(self):
        """Test house-sized classification."""
        neo = self._make_neo(diameter_max_m=25.0)
        assert neo.size_category == "house-sized"

    def test_size_category_airplane(self):
        """Test airplane-sized classification."""
        neo = self._make_neo(diameter_max_m=60.0)
        assert neo.size_category == "airplane-sized"

    def test_size_category_boulder(self):
        """Test boulder classification."""
        neo = self._make_neo(diameter_max_m=3.0)
        assert neo.size_category == "boulder"

    def test_size_category_unknown(self):
        """Test unknown size when diameter not available."""
        neo = self._make_neo(diameter_max_m=None)
        assert neo.size_category == "unknown size"

    def test_threat_level_nominal(self):
        """Test nominal threat level for distant objects."""
        neo = self._make_neo(distance_ld=25.0, diameter_max_m=10.0)
        assert neo.threat_level == "NOMINAL"

    def test_threat_level_close(self):
        """Test close threat level for sub-lunar objects."""
        neo = self._make_neo(distance_ld=0.5, diameter_max_m=10.0)
        assert neo.threat_level == "CLOSE"

    def test_threat_level_attention(self):
        """Test attention threat level for large close objects."""
        neo = self._make_neo(distance_ld=3.0, diameter_max_m=200.0)
        assert neo.threat_level == "ATTENTION"

    def test_is_closer_than_moon(self):
        """Test sub-lunar distance detection."""
        neo = self._make_neo(distance_ld=0.5)
        assert neo.is_closer_than_moon
        neo2 = self._make_neo(distance_ld=1.5)
        assert not neo2.is_closer_than_moon

    def test_prayer_string(self):
        """Test Lexicon prayer string output."""
        neo = self._make_neo()
        prayer = neo.to_prayer_string()
        assert "neo-pass:" in prayer
        assert "2026 EG1" in prayer
        assert "LD" in prayer

    def test_summary(self):
        """Test human-readable summary."""
        neo = self._make_neo(distance_ld=0.5)
        summary = neo.to_summary()
        assert "2026 EG1" in summary
        assert "CLOSER THAN MOON" in summary
        assert "km" in summary


class TestNEOClientParsing:
    """Test NEO client response parsing."""

    def test_parse_empty_response(self):
        """Parser handles empty response gracefully."""
        client = NEOClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_valid_response(self):
        """Parser handles valid CAD API response."""
        client = NEOClient()
        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel', 'h'],
            'data': [
                ['2026 EG1', '2026-Mar-12 14:30', '0.00215', '9.6', '27.5'],
                ['2026 FU', '2026-Mar-22 08:15', '0.01050', '12.3', '25.0'],
            ]
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) == 2
        assert approaches[0].designation == '2026 EG1'
        assert approaches[0].distance_au == pytest.approx(0.00215)
        assert approaches[1].designation == '2026 FU'

    def test_parse_missing_fields(self):
        """Parser handles rows with missing fields gracefully."""
        client = NEOClient()
        data = {
            'fields': ['des', 'cd', 'dist'],
            'data': [
                ['2026 XX', '2026-Mar-20', '0.005'],
            ]
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) == 1
        assert approaches[0].designation == '2026 XX'
        assert approaches[0].velocity_km_s == 0.0  # default

    def test_parse_bad_row_skipped(self):
        """Parser skips malformed rows."""
        client = NEOClient()
        data = {
            'fields': ['des', 'cd', 'dist'],
            'data': [
                ['2026 OK', '2026-Mar-20', '0.005'],
                ['bad', '', ''],  # Missing dist
            ]
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) >= 1


class TestWaypointGeneration:
    """Test waypoint generation on circles."""

    def test_generates_correct_count(self):
        """Should generate requested number of waypoints."""
        waypoints = generate_waypoints_on_circle(39.5, -117.0, 10.0, num_points=8)
        assert len(waypoints) == 8

    def test_waypoints_are_on_circle(self):
        """All waypoints should be approximately at the specified radius."""
        from services.meteor_tracking.hopi_circles import haversine_miles
        center_lat, center_lon = 39.5, -117.0
        radius = 10.0
        waypoints = generate_waypoints_on_circle(center_lat, center_lon, radius, num_points=8)
        for lat, lon in waypoints:
            dist = haversine_miles(center_lat, center_lon, lat, lon)
            assert dist == pytest.approx(radius, rel=0.05), \
                f"Waypoint ({lat}, {lon}) at {dist:.1f} mi, expected {radius} mi"


class TestStatusPrayer:
    """Test status prayer generation."""

    def test_status_prayer_with_fireballs(self):
        """Status prayer with active monitoring."""
        prayer = generate_status_prayer(
            active_windows=2,
            last_check=datetime(2026, 3, 23, 19, 0),
            known_fireballs=3,
            next_shower_name="Lyrids",
            next_shower_date="2026-04-21"
        )
        assert "nightwatch-status." in prayer
        assert "watch-windows-active: 2" in prayer
        assert "fireballs-known: 3" in prayer
        assert "Lyrids" in prayer

    def test_status_prayer_no_activity(self):
        """Status prayer with no active monitoring."""
        prayer = generate_status_prayer(
            active_windows=0,
            last_check=None,
            known_fireballs=0,
        )
        assert "ne (none)" in prayer
        assert "ne-yet" in prayer
        assert "es-home-nightwatch." in prayer


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
