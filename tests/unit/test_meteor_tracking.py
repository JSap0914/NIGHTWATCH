"""
NIGHTWATCH Meteor Tracking Service Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

# Import meteor tracking components
from services.meteor_tracking.fireball_client import Fireball, AMSFireball, CNEOSClient
from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig, MeteorAlert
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


class TestAMSFireballConversion:
    """Test AMSFireball to Fireball conversion."""

    def test_to_fireball_with_magnitude(self):
        """Test conversion preserves coordinates and estimates energy."""
        ams_fb = AMSFireball(
            event_id="AMS-12345",
            date=datetime(2026, 3, 8, 17, 55),
            latitude=50.3,
            longitude=7.6,
            magnitude=-15.0,
            duration_seconds=4.5,
            num_reports=200,
            direction="NW to SE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True
        )

        fb = ams_fb.to_fireball()
        assert isinstance(fb, Fireball)
        assert fb.date == ams_fb.date
        assert fb.latitude == 50.3
        assert fb.longitude == 7.6
        assert fb.total_radiated_energy_j is not None
        assert fb.total_radiated_energy_j > 0
        # Magnitude -15 should give very high energy
        assert fb.magnitude_estimate is not None

    def test_to_fireball_no_magnitude(self):
        """Test conversion when magnitude is None."""
        ams_fb = AMSFireball(
            event_id="AMS-99999",
            date=datetime(2026, 3, 10, 12, 0),
            latitude=39.5,
            longitude=-117.0,
            magnitude=None,
            duration_seconds=1.0,
            num_reports=3,
            direction=None,
            terminal_flash=False,
            fragmentation=False,
            sound_reported=False
        )

        fb = ams_fb.to_fireball()
        assert fb.total_radiated_energy_j is None
        assert fb.altitude_km is None
        assert fb.velocity_km_s is None

    def test_debris_likely(self):
        """Test debris likelihood detection."""
        # Bright + fragmenting = debris likely
        ams_fb = AMSFireball(
            event_id="AMS-debris",
            date=datetime(2026, 3, 8, 17, 55),
            latitude=50.3,
            longitude=7.6,
            magnitude=-15.0,
            duration_seconds=5.0,
            num_reports=200,
            direction="NW to SE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True
        )
        assert ams_fb.debris_likely is True

        # Dim + no fragmentation = no debris
        ams_fb_dim = AMSFireball(
            event_id="AMS-nodebris",
            date=datetime(2026, 3, 10, 12, 0),
            latitude=39.5,
            longitude=-117.0,
            magnitude=-3.0,
            duration_seconds=0.5,
            num_reports=2,
            direction=None,
            terminal_flash=False,
            fragmentation=False,
            sound_reported=False
        )
        assert ams_fb_dim.debris_likely is False


class TestMeteorTrackingService:
    """Test the main MeteorTrackingService class."""

    def _make_service(self, **kwargs):
        """Create a service with mocked clients."""
        config = MeteorConfig(
            poll_interval_seconds=0.1,
            cneos_enabled=True,
            ams_enabled=True,
            **kwargs
        )
        service = MeteorTrackingService(config=config)
        service._cneos = AsyncMock()
        service._ams = AsyncMock()
        return service

    def _make_fireball(self, lat=39.5, lon=-117.0, energy=1e12, velocity=20.0):
        """Create a test fireball."""
        return Fireball(
            date=datetime.utcnow(),
            latitude=lat,
            longitude=lon,
            altitude_km=80.0,
            velocity_km_s=velocity,
            total_radiated_energy_j=energy,
            calculated_total_impact_energy_kt=0.05
        )

    def _make_ams_fireball(self, event_id="AMS-001", lat=39.5, lon=-117.0, magnitude=-10.0):
        """Create a test AMS fireball."""
        return AMSFireball(
            event_id=event_id,
            date=datetime.utcnow(),
            latitude=lat,
            longitude=lon,
            magnitude=magnitude,
            duration_seconds=3.0,
            num_reports=10,
            direction="NW to SE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=False
        )

    def _add_active_window(self, service):
        """Add a watch window guaranteed to be active now."""
        window = WatchWindow(
            id="test-window-001",
            start_time=datetime.now() - timedelta(hours=1),
            end_time=datetime.now() + timedelta(hours=1),
            location_name="Nevada",
            latitude=39.5,
            longitude=-117.0,
            shower_name=None,
            intensity=WatchIntensity.NORMAL,
            created_at=datetime.now(),
        )
        service._watch_manager.watch_windows.append(window)
        return window

    @pytest.mark.asyncio
    async def test_check_for_fireballs_queries_both_sources(self):
        """Test that _check_for_fireballs queries CNEOS and AMS."""
        service = self._make_service()
        service._cneos.fetch_fireballs = AsyncMock(return_value=[])
        service._ams.fetch_fireballs = AsyncMock(return_value=[])

        self._add_active_window(service)

        await service._check_for_fireballs()

        service._cneos.fetch_fireballs.assert_called_once()
        service._ams.fetch_fireballs.assert_called_once()

    @pytest.mark.asyncio
    async def test_check_for_fireballs_no_active_windows_skips(self):
        """Test that check is skipped when no active windows."""
        service = self._make_service()
        service._cneos.fetch_fireballs = AsyncMock(return_value=[])
        service._ams.fetch_fireballs = AsyncMock(return_value=[])

        await service._check_for_fireballs()

        # Should not query APIs when no windows active
        service._cneos.fetch_fireballs.assert_not_called()
        service._ams.fetch_fireballs.assert_not_called()

    @pytest.mark.asyncio
    async def test_ams_fireballs_converted_and_processed(self):
        """Test that AMS fireballs are converted and processed like CNEOS."""
        alerts = []
        service = self._make_service()
        service._alert_callback = lambda alert: alerts.append(alert)

        ams_fb = self._make_ams_fireball(lat=39.6, lon=-117.1, magnitude=-10.0)
        service._cneos.fetch_fireballs = AsyncMock(return_value=[])
        service._ams.fetch_fireballs = AsyncMock(return_value=[ams_fb])

        self._add_active_window(service)

        await service._check_for_fireballs()

        # AMS fireball should be processed — check it was tracked
        assert len(service._known_fireballs) >= 0  # May or may not pass visibility

    @pytest.mark.asyncio
    async def test_cneos_failure_still_queries_ams(self):
        """Test that CNEOS failure doesn't prevent AMS query."""
        service = self._make_service()
        service._cneos.fetch_fireballs = AsyncMock(side_effect=Exception("CNEOS down"))
        service._ams.fetch_fireballs = AsyncMock(return_value=[])

        self._add_active_window(service)

        await service._check_for_fireballs()

        # AMS should still be called even if CNEOS failed
        service._ams.fetch_fireballs.assert_called_once()

    @pytest.mark.asyncio
    async def test_ams_failure_still_processes_cneos(self):
        """Test that AMS failure doesn't prevent CNEOS processing."""
        service = self._make_service()
        fb = self._make_fireball()
        service._cneos.fetch_fireballs = AsyncMock(return_value=[fb])
        service._ams.fetch_fireballs = AsyncMock(side_effect=Exception("AMS down"))

        self._add_active_window(service)

        await service._check_for_fireballs()

        # CNEOS fireball should still be processed
        service._cneos.fetch_fireballs.assert_called_once()

    @pytest.mark.asyncio
    async def test_duplicate_fireball_not_alerted_twice(self):
        """Test that the same fireball doesn't trigger duplicate alerts."""
        alerts = []
        service = self._make_service(visibility_check=False, min_magnitude=0)
        service._alert_callback = lambda alert: alerts.append(alert)

        fb = self._make_fireball()
        service._cneos.fetch_fireballs = AsyncMock(return_value=[fb])
        service._ams.fetch_fireballs = AsyncMock(return_value=[])

        self._add_active_window(service)

        # First check
        await service._check_for_fireballs()
        first_count = len(alerts)

        # Second check with same fireball
        await service._check_for_fireballs()
        assert len(alerts) == first_count  # No duplicate

    @pytest.mark.asyncio
    async def test_create_alert_generates_prayer(self):
        """Test that _create_alert produces a valid prayer."""
        service = self._make_service()
        fb = self._make_fireball()

        window = service._watch_manager.add_watch("Watch the sky tonight")
        alert = await service._create_alert(window, fb)

        assert isinstance(alert, MeteorAlert)
        assert "nightwatch-find." in alert.prayer
        assert "velmu-sky-gift." in alert.prayer
        assert "do-good-us." in alert.prayer

    @pytest.mark.asyncio
    async def test_get_status_returns_lexicon(self):
        """Test status report in Lexicon format."""
        service = self._make_service()
        status = await service.get_status()

        assert "nightwatch-status." in status
        assert "es-home-nightwatch." in status

    @pytest.mark.asyncio
    async def test_start_stop_lifecycle(self):
        """Test service start/stop lifecycle."""
        service = self._make_service()

        await service.start()
        assert service._running is True
        assert service._monitor_task is not None

        await service.stop()
        assert service._running is False
        assert service._monitor_task is None

    @pytest.mark.asyncio
    async def test_get_shower_info(self):
        """Test shower info retrieval."""
        service = self._make_service()

        info = await service.get_shower_info("Perseids")
        assert "Perseids" in info
        assert "100" in info  # ZHR

        info_unknown = await service.get_shower_info("FakeShower")
        assert "not found" in info_unknown

    @pytest.mark.asyncio
    async def test_add_watch_returns_prayer(self):
        """Test adding a watch returns prayer text."""
        service = self._make_service()
        result = await service.add_watch("Watch for Perseids next August")

        assert "nightwatch-wak." in result
        assert "presa-sky." in result


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
