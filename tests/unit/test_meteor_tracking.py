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


# =========================================================================
# MARCH 2026 EVENT FIXTURES
# Real-world fireballs for realistic testing
# =========================================================================

def _houston_fireball() -> Fireball:
    """Houston TX fireball, March 21 2026, 21:40 UTC.

    Entry: 49mi (79km) altitude above Stagecoach TX (30.1N, 95.7W)
    Termination: 29mi (47km) altitude above Bammel TX (30.0N, 95.5W)
    Mass: ~1 ton, 3ft diameter. Energy: 26 tons TNT.
    Confirmed meteorite strike in Willowbrook area.
    """
    return Fireball(
        date=datetime(2026, 3, 21, 21, 40, 0),
        latitude=30.1,
        longitude=-95.7,
        altitude_km=79.0,
        velocity_km_s=15.6,  # 35,000 mph ~ 15.6 km/s
        total_radiated_energy_j=1.09e11,  # 26 tons TNT equivalent
        calculated_total_impact_energy_kt=0.026,
    )


def _koblenz_fireball() -> Fireball:
    """Koblenz Germany fireball, March 8 2026, 17:55 UTC.

    SW to NE trajectory over Western Europe.
    Meteorite fragments penetrated roofs in Koblenz-Güls.
    ESA estimated few meters diameter.
    """
    return Fireball(
        date=datetime(2026, 3, 8, 17, 55, 0),
        latitude=50.35,
        longitude=7.6,
        altitude_km=40.0,
        velocity_km_s=18.0,
        total_radiated_energy_j=5e11,
        calculated_total_impact_energy_kt=0.05,
    )


class TestHourlyScan:
    """Test the hourly scan report feature."""

    def test_classify_by_ring_houston_from_nevada(self):
        """Houston fireball should fall in Continental US ring from Nevada."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig

        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config)

        houston = _houston_fireball()
        rings = service._classify_by_ring([houston], 39.5, -117.0)

        # Houston is ~1400mi from Nevada — should be in ring 2 (500-1500mi)
        assert len(rings[2]) == 1  # Continental US ring
        assert rings[2][0].latitude == 30.1
        assert len(rings[0]) == 0  # Not in home base ring
        assert len(rings[1]) == 0  # Not in Western US ring

    def test_classify_by_ring_koblenz_from_nevada(self):
        """Koblenz fireball should fall in Global ring from Nevada."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig

        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config)

        koblenz = _koblenz_fireball()
        rings = service._classify_by_ring([koblenz], 39.5, -117.0)

        # Koblenz is ~5700mi from Nevada — should be in ring 4 (Global, 3000+mi)
        assert len(rings[4]) == 1
        assert rings[4][0].latitude == 50.35

    def test_classify_by_ring_empty(self):
        """Empty fireball list should produce empty rings."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig

        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config)

        rings = service._classify_by_ring([], 39.5, -117.0)
        assert all(len(r) == 0 for r in rings)

    def test_classify_by_ring_multiple_events(self):
        """Multiple fireballs should sort into correct rings."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig

        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config)

        houston = _houston_fireball()
        koblenz = _koblenz_fireball()

        # Nevada home base fireball (very close)
        local_fb = Fireball(
            date=datetime(2026, 3, 22, 3, 0, 0),
            latitude=39.6,
            longitude=-117.1,
            altitude_km=80.0,
            velocity_km_s=25.0,
            total_radiated_energy_j=1e10,
            calculated_total_impact_energy_kt=None,
        )

        rings = service._classify_by_ring([houston, koblenz, local_fb], 39.5, -117.0)
        assert len(rings[0]) == 1  # Local in home base ring
        assert len(rings[2]) == 1  # Houston in Continental US
        assert len(rings[4]) == 1  # Koblenz in Global

    def test_format_hourly_report_structure(self):
        """Test report format has all expected Lexicon elements."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig

        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config)

        houston = _houston_fireball()
        rings = service._classify_by_ring([houston], 39.5, -117.0)

        report = service._format_hourly_report(
            observer_lat=39.5,
            observer_lon=-117.0,
            rings=rings,
            total_events=1,
            active_showers=[],
            next_shower=None,
            lookback_hours=24,
            scan_time=datetime(2026, 3, 23, 14, 0, 0),
        )

        # Verify Lexicon structure
        assert "nightwatch-scan." in report
        assert "varek:" in report
        assert "home-base:" in report
        assert "circle-1" in report
        assert "circle-5" in report
        assert "ne-events (clear)" in report  # Most rings empty
        assert "luminara:" in report  # Houston event in a ring
        assert "total-events: 1" in report
        assert "presa-scan-complete." in report
        assert "do-good-us." in report

    def test_format_hourly_report_no_events(self):
        """Test report with no events shows all clear."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig

        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config)

        rings = service._classify_by_ring([], 39.5, -117.0)

        report = service._format_hourly_report(
            observer_lat=39.5,
            observer_lon=-117.0,
            rings=rings,
            total_events=0,
            active_showers=[],
            next_shower=None,
            lookback_hours=24,
            scan_time=datetime(2026, 3, 23, 14, 0, 0),
        )

        assert "total-events: 0" in report
        assert report.count("ne-events (clear)") == 5  # All rings clear


class TestAMSIntegration:
    """Test that AMS data flows through the monitoring pipeline."""

    @pytest.mark.asyncio
    async def test_check_for_fireballs_uses_ams(self):
        """Verify _check_for_fireballs polls both CNEOS and AMS."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig
        from services.meteor_tracking.fireball_client import AMSFireball

        config = MeteorConfig(cneos_enabled=True, ams_enabled=True)
        service = MeteorTrackingService(config=config)

        # Create an explicitly active watch window (now ± 2 hours)
        now = datetime.now()
        window = WatchWindow(
            id="test-ams-window",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=1),
            location_name="Nevada",
            latitude=39.5,
            longitude=-117.0,
            shower_name=None,
            intensity=WatchIntensity.NORMAL,
            created_at=now,
        )
        service._watch_manager.watch_windows.append(window)

        # Mock both clients
        service._cneos = AsyncMock()
        service._cneos.fetch_fireballs = AsyncMock(return_value=[])

        ams_fb = AMSFireball(
            event_id="AMS-2026-TEST",
            date=datetime.now(),
            latitude=39.5,
            longitude=-117.0,
            magnitude=-6.0,
            duration_seconds=2.0,
            num_reports=5,
            direction="NW",
            terminal_flash=False,
            fragmentation=False,
            sound_reported=False,
        )
        service._ams = AsyncMock()
        service._ams.fetch_fireballs = AsyncMock(return_value=[ams_fb])

        await service._check_for_fireballs()

        # Both clients should have been called
        service._cneos.fetch_fireballs.assert_called_once()
        service._ams.fetch_fireballs.assert_called_once()


class TestTrajectoryBugFix:
    """Test that single-point trajectory uses the correct estimator."""

    @pytest.mark.asyncio
    async def test_create_alert_uses_single_point_estimator(self):
        """Verify _create_alert uses estimate_trajectory_from_single_point."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig

        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config)

        window = service._watch_manager.add_watch("Watch the sky tonight from Nevada")
        houston = _houston_fireball()

        alert = await service._create_alert(window, houston)

        # With only a single point, trajectory should use the single-point estimator
        # which sets entry_direction to "unknown" (no two-point vector available)
        assert alert.trajectory is not None
        assert alert.trajectory.entry_direction == "unknown"
        assert alert.trajectory.velocity_km_s == houston.velocity_km_s

    @pytest.mark.asyncio
    async def test_create_alert_no_trajectory_without_velocity(self):
        """Fireball without velocity should produce no trajectory."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig

        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config)

        window = service._watch_manager.add_watch("Watch tonight")
        fb = Fireball(
            date=datetime(2026, 3, 22, 3, 0, 0),
            latitude=39.5,
            longitude=-117.0,
            altitude_km=80.0,
            velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None,
        )

        alert = await service._create_alert(window, fb)
        assert alert.trajectory is None


class TestGammaNormids:
    """Test the new Gamma Normids shower in the calendar."""

    def test_gamma_normids_exists(self):
        """Gamma Normids should be in the 2026 calendar."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Gamma Normids")
        assert shower is not None
        assert shower.zhr == 6
        assert shower.velocity_km_s == 56.0
        assert shower.radiant_constellation == "Norma"

    def test_march_shower_reference(self):
        """March should match Gamma Normids."""
        calendar = ShowerCalendar()
        shower = calendar.parse_shower_reference("March meteor shower")
        assert shower is not None
        assert shower.name == "Gamma Normids"


class TestHoustonFireballFixture:
    """Validate the Houston fireball test fixture against known data."""

    def test_houston_coordinates(self):
        """Houston fireball coordinates match known entry point."""
        fb = _houston_fireball()
        assert fb.coordinates_str == "30.1N 95.7W"

    def test_houston_magnitude_bright(self):
        """Houston fireball should be bright (negative magnitude)."""
        fb = _houston_fireball()
        assert fb.magnitude_estimate is not None
        assert fb.magnitude_estimate < -4

    def test_houston_distance_from_nevada(self):
        """Houston should be ~1400mi from Nevada home base."""
        from services.meteor_tracking.hopi_circles import haversine_miles
        dist = haversine_miles(39.5, -117.0, 30.1, -95.7)
        assert 1200 < dist < 1600

    def test_koblenz_distance_from_nevada(self):
        """Koblenz should be ~5500-6000mi from Nevada home base."""
        from services.meteor_tracking.hopi_circles import haversine_miles
        dist = haversine_miles(39.5, -117.0, 50.35, 7.6)
        assert 5000 < dist < 6500


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
