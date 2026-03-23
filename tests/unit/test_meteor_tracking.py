"""
NIGHTWATCH Meteor Tracking Service Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

# Import meteor tracking components
from services.meteor_tracking.fireball_client import Fireball, CNEOSClient, AMSFireball, AMSClient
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
from services.meteor_tracking.meteor_service import (
    MeteorTrackingService,
    MeteorConfig,
    MeteorAlert,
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


class TestAMSFireball:
    """Test AMSFireball dataclass."""

    def test_coordinates_str(self):
        """Test coordinate formatting for AMS fireballs."""
        fb = AMSFireball(
            event_id="20260321",
            date=datetime.now(),
            latitude=29.97,
            longitude=-95.46,
            magnitude=-10,
            duration_seconds=4.0,
            num_reports=149,
            direction="NW to SE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True
        )
        assert fb.coordinates_str == "30.0N 95.5W"

    def test_debris_likely_bright_with_flash(self):
        """Test debris_likely for bright fireball with terminal flash."""
        fb = AMSFireball(
            event_id="test1",
            date=datetime.now(),
            latitude=39.5,
            longitude=-117.0,
            magnitude=-10,  # Very bright
            duration_seconds=5.0,
            num_reports=50,
            direction="N to S",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True
        )
        assert fb.debris_likely is True

    def test_debris_unlikely_dim(self):
        """Test debris_likely for dim fireball."""
        fb = AMSFireball(
            event_id="test2",
            date=datetime.now(),
            latitude=39.5,
            longitude=-117.0,
            magnitude=-3,  # Not bright enough
            duration_seconds=1.0,  # Too short
            num_reports=5,
            direction=None,
            terminal_flash=False,
            fragmentation=False,
            sound_reported=False
        )
        assert fb.debris_likely is False

    def test_debris_likely_slow_with_fragmentation(self):
        """Test debris_likely for slow fireball with fragmentation."""
        fb = AMSFireball(
            event_id="test3",
            date=datetime.now(),
            latitude=39.5,
            longitude=-117.0,
            magnitude=-5,  # Not bright enough by magnitude alone
            duration_seconds=5.0,  # But slow (> 3s)
            num_reports=20,
            direction="W to E",
            terminal_flash=False,
            fragmentation=True,  # With fragmentation
            sound_reported=True
        )
        assert fb.debris_likely is True


class TestMeteorConfig:
    """Test MeteorConfig defaults."""

    def test_default_poll_interval(self):
        """Poll interval should match nightwatch.yaml (300s / 5 min)."""
        config = MeteorConfig()
        assert config.poll_interval_seconds == 300.0

    def test_default_location(self):
        """Default location should be Nevada home base."""
        config = MeteorConfig()
        assert config.default_latitude == 39.5
        assert config.default_longitude == -117.0
        assert config.default_location_name == "Nevada"

    def test_both_sources_enabled(self):
        """Both CNEOS and AMS should be enabled by default."""
        config = MeteorConfig()
        assert config.cneos_enabled is True
        assert config.ams_enabled is True


class TestMeteorTrackingServiceAMS:
    """Test AMS integration in the meteor tracking service."""

    def _make_ams_fireball(self, **overrides) -> AMSFireball:
        """Helper to create a test AMSFireball."""
        defaults = dict(
            event_id="test_houston_20260321",
            date=datetime(2026, 3, 21, 21, 40),
            latitude=29.97,
            longitude=-95.46,
            magnitude=-10,
            duration_seconds=4.0,
            num_reports=149,
            direction="NW to SE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True
        )
        defaults.update(overrides)
        return AMSFireball(**defaults)

    def _make_watch_window(self) -> WatchWindow:
        """Helper to create a test WatchWindow near Houston."""
        now = datetime.now()
        return WatchWindow(
            id="test_window",
            start_time=now - timedelta(hours=2),
            end_time=now + timedelta(hours=10),
            location_name="Houston",
            latitude=29.76,
            longitude=-95.37,
            shower_name=None,
            intensity=WatchIntensity.ALERT,
            created_at=now,
            notes=[]
        )

    @pytest.mark.asyncio
    async def test_process_ams_fireball_visible(self):
        """AMS fireball near watch location should generate alert."""
        callback = AsyncMock()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config, alert_callback=callback)

        window = self._make_watch_window()
        fireball = self._make_ams_fireball()

        await service._process_ams_fireball(window, fireball)

        assert "ams_test_houston_20260321" in service._known_fireballs
        callback.assert_called_once()
        alert = callback.call_args[0][0]
        assert isinstance(alert, MeteorAlert)
        assert "nightwatch-find." in alert.prayer

    @pytest.mark.asyncio
    async def test_process_ams_fireball_already_seen(self):
        """Already-seen AMS fireball should be skipped."""
        callback = AsyncMock()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config, alert_callback=callback)
        service._known_fireballs.add("ams_test_houston_20260321")

        window = self._make_watch_window()
        fireball = self._make_ams_fireball()

        await service._process_ams_fireball(window, fireball)

        callback.assert_not_called()

    @pytest.mark.asyncio
    async def test_process_ams_fireball_no_coordinates(self):
        """AMS fireball without coordinates should be skipped."""
        callback = AsyncMock()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config, alert_callback=callback)

        window = self._make_watch_window()
        fireball = self._make_ams_fireball(latitude=None, longitude=None)

        await service._process_ams_fireball(window, fireball)

        callback.assert_not_called()

    @pytest.mark.asyncio
    async def test_process_ams_fireball_too_dim(self):
        """AMS fireball dimmer than threshold should be skipped."""
        callback = AsyncMock()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False, min_magnitude=-4)
        service = MeteorTrackingService(config=config, alert_callback=callback)

        window = self._make_watch_window()
        fireball = self._make_ams_fireball(magnitude=-2)  # Dimmer than -4 threshold

        await service._process_ams_fireball(window, fireball)

        callback.assert_not_called()

    @pytest.mark.asyncio
    async def test_process_ams_fireball_not_visible(self):
        """AMS fireball too far from observer should be skipped."""
        callback = AsyncMock()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config, alert_callback=callback)

        # Window in Nevada, fireball in Germany — not visible
        window = WatchWindow(
            id="nevada_window",
            start_time=datetime.now() - timedelta(hours=2),
            end_time=datetime.now() + timedelta(hours=10),
            location_name="Nevada",
            latitude=39.5,
            longitude=-117.0,
            shower_name=None,
            intensity=WatchIntensity.NORMAL,
            created_at=datetime.now(),
            notes=[]
        )
        fireball = self._make_ams_fireball(
            event_id="koblenz_20260308",
            latitude=50.344,
            longitude=7.548
        )

        await service._process_ams_fireball(window, fireball)

        callback.assert_not_called()

    @pytest.mark.asyncio
    async def test_ams_alert_debris_search_pattern(self):
        """AMS fireball with debris_likely should generate Hopi circles."""
        callback = AsyncMock()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config, alert_callback=callback)

        window = self._make_watch_window()
        fireball = self._make_ams_fireball(
            magnitude=-10,
            duration_seconds=5.0,
            terminal_flash=True,
            fragmentation=True
        )
        assert fireball.debris_likely  # Verify precondition

        await service._process_ams_fireball(window, fireball)

        alert = callback.call_args[0][0]
        assert alert.search_pattern is not None
        assert len(alert.search_pattern.circles) > 0
        assert "possible-debris" in alert.prayer

    @pytest.mark.asyncio
    async def test_ams_alert_no_trajectory(self):
        """AMS alerts should have no trajectory (insufficient data)."""
        callback = AsyncMock()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config, alert_callback=callback)

        window = self._make_watch_window()
        fireball = self._make_ams_fireball()

        await service._process_ams_fireball(window, fireball)

        alert = callback.call_args[0][0]
        assert alert.trajectory is None

    def test_ams_disabled(self):
        """Service with AMS disabled should not create AMS client."""
        config = MeteorConfig(ams_enabled=False)
        service = MeteorTrackingService(config=config)
        assert service._ams is None

    @pytest.mark.asyncio
    async def test_check_for_fireballs_calls_ams(self):
        """_check_for_fireballs should query AMS when enabled."""
        config = MeteorConfig(cneos_enabled=False, ams_enabled=True)
        service = MeteorTrackingService(config=config)

        # Mock the AMS client
        service._ams = AsyncMock()
        service._ams.fetch_fireballs = AsyncMock(return_value=[])

        # Add an active watch window
        now = datetime.now()
        window = WatchWindow(
            id="test",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=10),
            location_name="Nevada",
            latitude=39.5,
            longitude=-117.0,
            shower_name=None,
            intensity=WatchIntensity.NORMAL,
            created_at=now,
            notes=[]
        )
        service._watch_manager.watch_windows.append(window)

        await service._check_for_fireballs()

        service._ams.fetch_fireballs.assert_called_once()


class TestCNEOSAlertTrajectoryFix:
    """Test that CNEOS alerts no longer compute degenerate trajectories."""

    @pytest.mark.asyncio
    async def test_cneos_alert_no_trajectory(self):
        """CNEOS alerts should have trajectory=None (single point data)."""
        callback = AsyncMock()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config, alert_callback=callback)

        now = datetime.now()
        window = WatchWindow(
            id="test",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=10),
            location_name="Nevada",
            latitude=39.5,
            longitude=-117.0,
            shower_name=None,
            intensity=WatchIntensity.NORMAL,
            created_at=now,
            notes=[]
        )

        fireball = Fireball(
            date=datetime(2026, 3, 17, 12, 57),
            latitude=40.0,
            longitude=-117.5,  # Near Nevada — visible from watch location
            altitude_km=55.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e13,  # Very bright
            calculated_total_impact_energy_kt=1.0
        )

        await service._process_fireball(window, fireball)

        alert = callback.call_args[0][0]
        assert alert.trajectory is None

    @pytest.mark.asyncio
    async def test_cneos_bright_fireball_gets_search_pattern(self):
        """Very bright CNEOS fireball should get Hopi circles search pattern."""
        callback = AsyncMock()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config=config, alert_callback=callback)

        now = datetime.now()
        window = WatchWindow(
            id="test",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=10),
            location_name="Nevada",
            latitude=39.5,
            longitude=-117.0,
            shower_name=None,
            intensity=WatchIntensity.NORMAL,
            created_at=now,
            notes=[]
        )

        fireball = Fireball(
            date=datetime(2026, 3, 17, 12, 57),
            latitude=40.0,
            longitude=-117.5,
            altitude_km=55.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e13,  # Very bright = mag < -8
            calculated_total_impact_energy_kt=1.0
        )

        await service._process_fireball(window, fireball)

        alert = callback.call_args[0][0]
        assert alert.search_pattern is not None
        assert "possible-debris" in alert.prayer


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
