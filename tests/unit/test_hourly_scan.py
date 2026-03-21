"""
NIGHTWATCH Hourly Scan Orchestrator Tests
Tests for the scan pattern: starting coords → hopi circles → home bases → new days.
"""

import pytest
from datetime import datetime, timedelta, date
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.hourly_scan import (
    ObservationBase,
    DEFAULT_BASES,
    CircleEvent,
    HourlyScanResult,
    HourlyScanRunner,
)
from services.meteor_tracking.fireball_client import Fireball
from services.meteor_tracking.neo_client import CloseApproach
from services.meteor_tracking.shower_calendar import MeteorShower


class TestObservationBase:
    """Test observation base configuration."""

    def test_default_bases_exist(self):
        """Test that default bases are configured."""
        assert len(DEFAULT_BASES) == 3
        names = [b.name for b in DEFAULT_BASES]
        assert "Nevada" in names
        assert "Astoria" in names
        assert "Aliso Viejo" in names

    def test_nevada_coords(self):
        """Test Nevada base coordinates."""
        nevada = next(b for b in DEFAULT_BASES if b.name == "Nevada")
        assert nevada.latitude == 39.5
        assert nevada.longitude == -117.0

    def test_coords_str_north_west(self):
        """Test coordinate string for Northern/Western hemisphere."""
        base = ObservationBase("Test", 39.5, -117.0)
        assert base.coords_str == "39.5N 117.0W"

    def test_coords_str_south_east(self):
        """Test coordinate string for Southern/Eastern hemisphere."""
        base = ObservationBase("Sydney", -33.9, 151.2)
        assert base.coords_str == "33.9S 151.2E"


class TestCircleEvent:
    """Test circle event mapping."""

    def test_circle_event_creation(self):
        """Test creating a circle event."""
        event = CircleEvent(
            base_name="Nevada",
            circle_priority=1,
            circle_radius_miles=50,
            event_type="fireball",
            event_summary="39.5N 117.0W mag~-8",
            distance_from_base_miles=25.0,
            threat_score=0.0,
        )
        assert event.base_name == "Nevada"
        assert event.circle_priority == 1
        assert event.event_type == "fireball"


class TestHourlyScanResult:
    """Test scan result formatting."""

    def _make_result(self, **overrides):
        """Create a scan result with defaults."""
        defaults = {
            'scan_time': datetime(2026, 3, 21, 12, 0),
            'scan_id': 'scan-20260321-1',
            'fireballs': [],
            'neo_approaches': [],
            'active_showers': [],
            'upcoming_showers': [],
            'circle_events': [],
            'total_events': 0,
            'max_threat_score': 0.0,
            'alert_level': 'quiet',
        }
        defaults.update(overrides)
        return HourlyScanResult(**defaults)

    def test_to_lexicon_quiet(self):
        """Test Lexicon output for quiet scan."""
        result = self._make_result()
        lex = result.to_lexicon()

        assert "nightwatch-scan." in lex
        assert "varek:" in lex
        assert "scan-id: scan-20260321-1" in lex
        assert "alert-level: quiet" in lex
        assert "es-home-nightwatch." in lex
        assert "presa-scan-complete." in lex

    def test_to_lexicon_with_showers(self):
        """Test Lexicon output with active showers."""
        shower = MeteorShower(
            name="TestShower",
            peak_start=date.today(),
            peak_end=date.today() + timedelta(days=1),
            zhr=100,
            radiant_ra=46.0,
            radiant_dec=58.0,
            radiant_constellation="Perseus",
            velocity_km_s=59.0,
        )
        result = self._make_result(active_showers=[shower])
        lex = result.to_lexicon()

        assert "shower-active: TestShower (ZHR 100)" in lex

    def test_to_lexicon_with_neo(self):
        """Test Lexicon output with NEO approaches."""
        neo = CloseApproach(
            designation='2024 YR4', orbit_id=None, jd_close=None,
            close_date=datetime(2026, 3, 25), dist_au=0.002,
            dist_min_au=0.0018, dist_max_au=0.0022,
            v_rel_km_s=15.0, v_inf_km_s=None,
            h_mag=26.0, diameter_est_m=20.0, fullname=None,
        )
        result = self._make_result(
            neo_approaches=[neo], total_events=1, alert_level='alert'
        )
        lex = result.to_lexicon()

        assert "neo-approaches: 1" in lex
        assert "2024 YR4" in lex

    def test_to_lexicon_with_fireballs(self):
        """Test Lexicon output with fireballs."""
        fb = Fireball(
            date=datetime(2026, 3, 21, 3, 0),
            latitude=39.5, longitude=-117.2,
            altitude_km=80.0, velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.1,
        )
        result = self._make_result(
            fireballs=[fb], total_events=1, alert_level='alert'
        )
        lex = result.to_lexicon()

        assert "fireballs-detected: 1" in lex
        assert "luminara-flash:" in lex

    def test_to_lexicon_with_circle_events(self):
        """Test Lexicon output with circle-mapped events."""
        ce = CircleEvent(
            base_name="Nevada",
            circle_priority=2,
            circle_radius_miles=150,
            event_type="neo_approach",
            event_summary="2024 YR4: 0.78 LD",
        )
        result = self._make_result(circle_events=[ce])
        lex = result.to_lexicon()

        assert "circle-mapping:" in lex
        assert "Nevada circle-2" in lex


class TestHourlyScanRunner:
    """Test the hourly scan runner with mocked data sources."""

    def _make_runner(self, cneos_enabled=False, neo_enabled=False):
        """Create a runner with disabled network clients."""
        return HourlyScanRunner(
            bases=DEFAULT_BASES,
            cneos_enabled=cneos_enabled,
            neo_enabled=neo_enabled,
        )

    @pytest.mark.asyncio
    async def test_scan_no_network(self):
        """Test scan with no network clients (shower data only)."""
        runner = self._make_runner()
        result = await runner.run_scan()

        assert isinstance(result, HourlyScanResult)
        assert result.scan_id.startswith("scan-")
        assert result.scan_time is not None
        assert isinstance(result.active_showers, list)
        assert isinstance(result.upcoming_showers, list)

    @pytest.mark.asyncio
    async def test_scan_with_mocked_fireballs(self):
        """Test scan with mocked fireball data."""
        runner = self._make_runner(cneos_enabled=True)

        # Mock the CNEOS client
        mock_fireballs = [
            Fireball(
                date=datetime(2026, 3, 21, 2, 0),
                latitude=40.0, longitude=-117.5,
                altitude_km=80.0, velocity_km_s=20.0,
                total_radiated_energy_j=1e12,
                calculated_total_impact_energy_kt=0.1,
            ),
        ]
        runner._cneos.fetch_fireballs = AsyncMock(return_value=mock_fireballs)

        result = await runner.run_scan()

        assert len(result.fireballs) == 1
        assert result.fireballs[0].latitude == 40.0
        assert result.alert_level in ("alert", "urgent")

    @pytest.mark.asyncio
    async def test_scan_with_mocked_neo(self):
        """Test scan with mocked NEO data."""
        runner = self._make_runner(neo_enabled=True)

        mock_neos = [
            CloseApproach(
                designation='2024 YR4', orbit_id=None, jd_close=None,
                close_date=datetime(2026, 3, 25),
                dist_au=0.002, dist_min_au=0.0018, dist_max_au=0.0022,
                v_rel_km_s=15.0, v_inf_km_s=None,
                h_mag=26.0, diameter_est_m=20.0, fullname=None,
            ),
        ]
        runner._neo.fetch_hourly_scan = AsyncMock(return_value=mock_neos)

        result = await runner.run_scan()

        assert len(result.neo_approaches) == 1
        assert result.neo_approaches[0].designation == '2024 YR4'

    @pytest.mark.asyncio
    async def test_scan_maps_fireball_to_circles(self):
        """Test that fireballs are mapped to correct Hopi circles."""
        runner = self._make_runner(cneos_enabled=True)

        # Fireball ~30 miles from Nevada base (39.5, -117.0)
        # 30 miles ~ 0.43 degrees latitude
        mock_fireballs = [
            Fireball(
                date=datetime.now(),
                latitude=39.93, longitude=-117.0,  # ~30 miles north
                altitude_km=80.0, velocity_km_s=20.0,
                total_radiated_energy_j=1e11,
                calculated_total_impact_energy_kt=0.01,
            ),
        ]
        runner._cneos.fetch_fireballs = AsyncMock(return_value=mock_fireballs)

        result = await runner.run_scan()

        # Should have circle events for each base
        fb_events = [
            ce for ce in result.circle_events if ce.event_type == "fireball"
        ]
        assert len(fb_events) > 0

        # Nevada should see it in circle 1 (50mi radius)
        nevada_fb = [ce for ce in fb_events if ce.base_name == "Nevada"]
        assert len(nevada_fb) > 0
        assert nevada_fb[0].circle_priority == 1  # Within 50 miles

    @pytest.mark.asyncio
    async def test_scan_maps_neo_to_circles(self):
        """Test that NEO approaches are mapped to circles."""
        runner = self._make_runner(neo_enabled=True)

        mock_neos = [
            CloseApproach(
                designation='VeryClose', orbit_id=None, jd_close=None,
                close_date=datetime.now(),
                dist_au=0.001,  # < 1 LD
                dist_min_au=0.0009, dist_max_au=0.0011,
                v_rel_km_s=30.0, v_inf_km_s=None,
                h_mag=28.0, diameter_est_m=5.0, fullname=None,
            ),
        ]
        runner._neo.fetch_hourly_scan = AsyncMock(return_value=mock_neos)

        result = await runner.run_scan()

        neo_events = [
            ce for ce in result.circle_events if ce.event_type == "neo_approach"
        ]
        assert len(neo_events) > 0

        # Very close NEO should be priority 1 for all bases
        for ce in neo_events:
            assert ce.circle_priority == 1

    def test_distance_to_circle_priority(self):
        """Test distance-to-circle mapping."""
        runner = self._make_runner()
        # Default radii: [50, 150, 500, 1500, 5000]

        assert runner._distance_to_circle_priority(25) == 1   # Within 50mi
        assert runner._distance_to_circle_priority(100) == 2  # Within 150mi
        assert runner._distance_to_circle_priority(300) == 3  # Within 500mi
        assert runner._distance_to_circle_priority(1000) == 4 # Within 1500mi
        assert runner._distance_to_circle_priority(3000) == 5 # Within 5000mi
        assert runner._distance_to_circle_priority(6000) is None  # Beyond all

    def test_determine_alert_level_quiet(self):
        """Test quiet alert level."""
        runner = self._make_runner()
        result = HourlyScanResult(
            scan_time=datetime.now(), scan_id='test',
            fireballs=[], neo_approaches=[],
            active_showers=[], upcoming_showers=[],
        )
        assert runner._determine_alert_level(result) == "quiet"

    def test_determine_alert_level_watching(self):
        """Test watching alert level with active shower."""
        runner = self._make_runner()
        shower = MeteorShower(
            name="Test", peak_start=date.today(),
            peak_end=date.today() + timedelta(days=1),
            zhr=50, radiant_ra=0, radiant_dec=0,
            radiant_constellation="Test", velocity_km_s=30,
        )
        result = HourlyScanResult(
            scan_time=datetime.now(), scan_id='test',
            fireballs=[], neo_approaches=[],
            active_showers=[shower], upcoming_showers=[],
        )
        assert runner._determine_alert_level(result) == "watching"

    def test_determine_alert_level_alert(self):
        """Test alert level with fireballs."""
        runner = self._make_runner()
        fb = Fireball(
            date=datetime.now(), latitude=39.5, longitude=-117.0,
            altitude_km=80, velocity_km_s=20,
            total_radiated_energy_j=1e10,
            calculated_total_impact_energy_kt=0.01,
        )
        result = HourlyScanResult(
            scan_time=datetime.now(), scan_id='test',
            fireballs=[fb], neo_approaches=[],
            active_showers=[], upcoming_showers=[],
        )
        assert runner._determine_alert_level(result) == "alert"

    def test_determine_alert_level_urgent_neo(self):
        """Test urgent alert level with very close NEO."""
        runner = self._make_runner()
        neo = CloseApproach(
            designation='Danger', orbit_id=None, jd_close=None,
            close_date=datetime.now(), dist_au=0.001,
            dist_min_au=0.0009, dist_max_au=0.0011,
            v_rel_km_s=30.0, v_inf_km_s=None,
            h_mag=26.0, diameter_est_m=20.0, fullname=None,
        )
        result = HourlyScanResult(
            scan_time=datetime.now(), scan_id='test',
            fireballs=[], neo_approaches=[neo],
            active_showers=[], upcoming_showers=[],
        )
        assert runner._determine_alert_level(result) == "urgent"

    def test_determine_alert_level_urgent_bright_fireball(self):
        """Test urgent alert level with very bright fireball."""
        runner = self._make_runner()
        fb = Fireball(
            date=datetime.now(), latitude=39.5, longitude=-117.0,
            altitude_km=80, velocity_km_s=20,
            total_radiated_energy_j=1e15,  # Extremely bright
            calculated_total_impact_energy_kt=1.0,
        )
        # Magnitude should be < -10
        assert fb.magnitude_estimate is not None
        assert fb.magnitude_estimate < -10

        result = HourlyScanResult(
            scan_time=datetime.now(), scan_id='test',
            fireballs=[fb], neo_approaches=[],
            active_showers=[], upcoming_showers=[],
        )
        assert runner._determine_alert_level(result) == "urgent"

    @pytest.mark.asyncio
    async def test_scan_count_increments(self):
        """Test that scan count increments."""
        runner = self._make_runner()
        assert runner._scan_count == 0

        await runner.run_scan()
        assert runner._scan_count == 1

        await runner.run_scan()
        assert runner._scan_count == 2

    @pytest.mark.asyncio
    async def test_scan_handles_fetch_errors(self):
        """Test that scan handles API errors gracefully."""
        runner = self._make_runner(cneos_enabled=True, neo_enabled=True)
        runner._cneos.fetch_fireballs = AsyncMock(
            side_effect=Exception("Network error")
        )
        runner._neo.fetch_hourly_scan = AsyncMock(
            side_effect=Exception("Timeout")
        )

        # Should not raise
        result = await runner.run_scan()
        assert isinstance(result, HourlyScanResult)
        assert result.fireballs == []
        assert result.neo_approaches == []

    @pytest.mark.asyncio
    async def test_close_cleanup(self):
        """Test resource cleanup."""
        runner = self._make_runner(cneos_enabled=True, neo_enabled=True)
        runner._cneos.close = AsyncMock()
        runner._neo.close = AsyncMock()

        await runner.close()

        runner._cneos.close.assert_called_once()
        runner._neo.close.assert_called_once()


class TestScanPatternIntegration:
    """Integration tests for the full scan pattern flow."""

    @pytest.mark.asyncio
    async def test_full_scan_pattern(self):
        """
        Test the complete scan pattern:
        starting coords → hopi circles → home bases → new days
        """
        runner = HourlyScanRunner(
            bases=DEFAULT_BASES,
            cneos_enabled=True,
            neo_enabled=True,
        )

        # Mock both data sources
        mock_fireballs = [
            Fireball(
                date=datetime.now(),
                latitude=40.0, longitude=-117.5,  # Near Nevada
                altitude_km=80.0, velocity_km_s=20.0,
                total_radiated_energy_j=1e11,
                calculated_total_impact_energy_kt=0.01,
            ),
            Fireball(
                date=datetime.now(),
                latitude=46.0, longitude=-123.5,  # Near Astoria
                altitude_km=70.0, velocity_km_s=25.0,
                total_radiated_energy_j=1e10,
                calculated_total_impact_energy_kt=0.005,
            ),
        ]
        mock_neos = [
            CloseApproach(
                designation='2026 TEST', orbit_id=None, jd_close=None,
                close_date=datetime.now() + timedelta(days=3),
                dist_au=0.005, dist_min_au=0.004, dist_max_au=0.006,
                v_rel_km_s=18.0, v_inf_km_s=None,
                h_mag=27.0, diameter_est_m=10.0, fullname=None,
            ),
        ]

        runner._cneos.fetch_fireballs = AsyncMock(return_value=mock_fireballs)
        runner._neo.fetch_hourly_scan = AsyncMock(return_value=mock_neos)

        result = await runner.run_scan()

        # Verify all components present
        assert len(result.fireballs) == 2
        assert len(result.neo_approaches) == 1
        assert result.total_events >= 3

        # Verify circle mapping covers all bases
        base_names = {ce.base_name for ce in result.circle_events}
        assert "Nevada" in base_names
        assert "Astoria" in base_names
        assert "Aliso Viejo" in base_names

        # Verify the fireball near Nevada maps to inner circle for Nevada
        nevada_fb = [
            ce for ce in result.circle_events
            if ce.base_name == "Nevada" and ce.event_type == "fireball"
        ]
        assert len(nevada_fb) >= 1
        # The one at 40.0, -117.5 is ~35 miles from Nevada base
        close_fb = [ce for ce in nevada_fb if ce.distance_from_base_miles and ce.distance_from_base_miles < 50]
        assert len(close_fb) >= 1
        assert close_fb[0].circle_priority == 1

        # Verify Lexicon output is well-formed
        lex = result.to_lexicon()
        assert "nightwatch-scan." in lex
        assert "presa-scan-complete." in lex
        assert "circle-mapping:" in lex

        await runner.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
