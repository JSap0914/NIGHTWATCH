"""
NIGHTWATCH Hourly Scanner Tests
presa-nightwatch. velmu-test.
"""

import pytest
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.hourly_scanner import (
    HourlyScanner,
    ScanResult,
    ScanPhase,
    CircleMark,
    CircleScanResult,
    HomeBaseScan,
    NewDaysScan,
    DEFAULT_HOME_BASES,
    run_single_scan,
)
from services.meteor_tracking.fireball_client import Fireball, AMSFireball
from services.meteor_tracking.neo_client import CloseApproach


class TestScanResult:
    """Test ScanResult dataclass."""

    def test_to_lexicon(self):
        """Test Lexicon prayer formatting."""
        result = ScanResult(
            scan_id="test_001",
            timestamp=datetime(2026, 3, 23, 16, 0),
            origin_lat=38.9,
            origin_lon=-117.4,
            circle_results=[
                CircleScanResult(priority=1, radius_miles=10, mark=CircleMark.CLEAR),
                CircleScanResult(priority=2, radius_miles=20, mark=CircleMark.CLEAR),
            ],
            home_base_results=[
                HomeBaseScan(name="Nevada", latitude=38.9, longitude=-117.4,
                           sky_quality_bortle=2, assessment="primary"),
            ],
            new_days=NewDaysScan(
                upcoming_neos=[],
                next_shower_name="Lyrids",
                next_shower_days=29,
            ),
            total_events_detected=0,
        )

        lexicon = result.to_lexicon()
        assert "nightwatch-scan-complete." in lexicon
        assert "circles-scanned: 2" in lexicon
        assert "home-bases-checked: 1" in lexicon
        assert "events-detected: 0" in lexicon
        assert "next-shower: Lyrids (29 days)" in lexicon
        assert "es-home-nightwatch." in lexicon
        assert "velmu-sky." in lexicon

    def test_to_lexicon_with_neos(self):
        """Test Lexicon prayer includes NEO count."""
        neo = CloseApproach(
            designation="2026 TEST",
            orbit_id="1",
            fullname="(2026 TEST)",
            date=datetime(2026, 3, 24),
            distance_au=0.01,
            distance_ld=3.9,
            distance_km=1495979.0,
            velocity_km_s=15.0,
            velocity_km_h=54000.0,
            h_mag=24.0,
            diameter_m_min=30.0,
            diameter_m_max=130.0,
            is_pha=False,
        )

        result = ScanResult(
            scan_id="test_002",
            timestamp=datetime(2026, 3, 23),
            origin_lat=38.9,
            origin_lon=-117.4,
            new_days=NewDaysScan(upcoming_neos=[neo]),
        )

        lexicon = result.to_lexicon()
        assert "neos-approaching: 1" in lexicon

    def test_to_dict(self):
        """Test JSON serialization."""
        result = ScanResult(
            scan_id="test_003",
            timestamp=datetime(2026, 3, 23, 16, 0),
            origin_lat=38.9,
            origin_lon=-117.4,
            circle_results=[
                CircleScanResult(priority=1, radius_miles=10, mark=CircleMark.CLEAR),
            ],
            home_base_results=[],
            new_days=NewDaysScan(),
            total_events_detected=0,
            scan_duration_seconds=1.5,
        )

        d = result.to_dict()
        assert d['scan_id'] == 'test_003'
        assert d['origin']['lat'] == 38.9
        assert len(d['circles']) == 1
        assert d['circles'][0]['mark'] == 'CLEAR'
        assert d['duration_seconds'] == 1.5

        # Should be JSON serializable
        json_str = json.dumps(d)
        assert 'test_003' in json_str


class TestCircleScanResult:
    """Test circle scan results."""

    def test_clear_circle(self):
        """Test a clear circle result."""
        result = CircleScanResult(
            priority=1,
            radius_miles=10.0,
            mark=CircleMark.CLEAR,
        )
        assert result.mark == CircleMark.CLEAR
        assert len(result.fireballs_found) == 0
        assert len(result.ams_reports_found) == 0

    def test_event_detected(self):
        """Test circle with detected event."""
        fb = Fireball(
            date=datetime(2026, 3, 23, 10, 0),
            latitude=38.95,
            longitude=-117.35,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )
        result = CircleScanResult(
            priority=1,
            radius_miles=10.0,
            mark=CircleMark.EVENT_DETECTED,
            fireballs_found=[fb],
            notes=["CNEOS fireball at 39.0N 117.4W (5mi from origin)"],
        )
        assert result.mark == CircleMark.EVENT_DETECTED
        assert len(result.fireballs_found) == 1


class TestDefaultHomeBases:
    """Test default home base configuration."""

    def test_three_default_bases(self):
        """Test that three default home bases are defined."""
        assert len(DEFAULT_HOME_BASES) == 3

    def test_nevada_is_primary(self):
        """Test Nevada is the primary base."""
        nevada = DEFAULT_HOME_BASES[0]
        assert nevada.name == "Nevada Observatory"
        assert nevada.assessment == "primary"
        assert abs(nevada.latitude - 38.9) < 0.1
        assert nevada.sky_quality_bortle == 2


class TestHourlyScanner:
    """Test the HourlyScanner class."""

    def _make_scanner(self, **kwargs):
        """Create scanner with mocked clients."""
        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(return_value=[])
        mock_cneos.close = AsyncMock()

        mock_ams = AsyncMock()
        mock_ams.fetch_fireballs = AsyncMock(return_value=[])
        mock_ams.close = AsyncMock()

        mock_neo = AsyncMock()
        mock_neo.fetch_close_approaches = AsyncMock(return_value=[])
        mock_neo.close = AsyncMock()

        return HourlyScanner(
            cneos_client=mock_cneos,
            ams_client=mock_ams,
            neo_client=mock_neo,
            **kwargs,
        )

    @pytest.mark.asyncio
    async def test_run_scan_returns_result(self):
        """Test that run_scan returns a complete ScanResult."""
        scanner = self._make_scanner()
        result = await scanner.run_scan()

        assert isinstance(result, ScanResult)
        assert result.scan_id.startswith("scan_")
        assert result.origin_lat == 38.9
        assert result.origin_lon == -117.4
        assert len(result.circle_results) == 5  # 5 hopi circles
        assert len(result.home_base_results) == 3  # 3 default bases
        assert result.new_days is not None
        assert result.scan_duration_seconds >= 0

    @pytest.mark.asyncio
    async def test_scan_with_no_events(self):
        """Test clean scan with no events detected."""
        scanner = self._make_scanner()
        result = await scanner.run_scan()

        assert result.total_events_detected == 0
        for circle in result.circle_results:
            assert circle.mark == CircleMark.CLEAR

    @pytest.mark.asyncio
    async def test_scan_with_fireball_in_circle(self):
        """Test scan detecting a fireball in a circle ring."""
        scanner = self._make_scanner()

        # Place a fireball 15 miles from origin (should be in circle 2: 10-20mi)
        fireball = Fireball(
            date=datetime.utcnow(),
            latitude=39.12,  # ~15 miles north of 38.9
            longitude=-117.4,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )
        scanner._cneos.fetch_fireballs = AsyncMock(return_value=[fireball])

        result = await scanner.run_scan()

        assert result.total_events_detected >= 1
        # Check that some circle has the event
        event_circles = [c for c in result.circle_results if c.mark == CircleMark.EVENT_DETECTED]
        assert len(event_circles) >= 1

    @pytest.mark.asyncio
    async def test_scan_circle_assignment(self):
        """Test that events are assigned to correct circle rings."""
        scanner = self._make_scanner()

        # Fireball very close to origin (< 10mi = circle 1)
        near = Fireball(
            date=datetime.utcnow(),
            latitude=38.95,
            longitude=-117.4,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )
        scanner._cneos.fetch_fireballs = AsyncMock(return_value=[near])

        result = await scanner.run_scan()

        # Circle 1 (0-10mi) should have the event
        assert result.circle_results[0].mark == CircleMark.EVENT_DETECTED

    @pytest.mark.asyncio
    async def test_scan_home_base_visibility(self):
        """Test that home base visibility checks work."""
        scanner = self._make_scanner()

        # Fireball near Nevada base
        fireball = Fireball(
            date=datetime.utcnow(),
            latitude=39.0,
            longitude=-117.5,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )
        scanner._cneos.fetch_fireballs = AsyncMock(return_value=[fireball])

        result = await scanner.run_scan()

        # Nevada base should see the event
        nevada = result.home_base_results[0]
        assert nevada.name == "Nevada Observatory"
        assert nevada.events_visible >= 1

    @pytest.mark.asyncio
    async def test_scan_new_days(self):
        """Test forward-looking scan phase."""
        scanner = self._make_scanner()

        neo = CloseApproach(
            designation="2026 TEST",
            orbit_id="1",
            fullname="(2026 TEST)",
            date=datetime(2026, 3, 25),
            distance_au=0.005,
            distance_ld=1.9,
            distance_km=747989.0,
            velocity_km_s=18.0,
            velocity_km_h=64800.0,
            h_mag=22.0,
            diameter_m_min=80.0,
            diameter_m_max=350.0,
            is_pha=False,
        )
        scanner._neo.fetch_close_approaches = AsyncMock(return_value=[neo])

        result = await scanner.run_scan()

        assert result.new_days is not None
        assert len(result.new_days.upcoming_neos) == 1
        assert result.new_days.upcoming_neos[0].designation == "2026 TEST"

    @pytest.mark.asyncio
    async def test_scan_with_api_failure(self):
        """Test graceful handling when an API fails."""
        scanner = self._make_scanner()

        # Make CNEOS fail
        scanner._cneos.fetch_fireballs = AsyncMock(
            side_effect=Exception("API timeout")
        )

        # Should not raise — graceful degradation
        result = await scanner.run_scan()
        assert isinstance(result, ScanResult)
        assert result.total_events_detected == 0

    @pytest.mark.asyncio
    async def test_scan_log_persistence(self):
        """Test scan log saves to file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            scanner = self._make_scanner(scan_log_dir=tmpdir)
            result = await scanner.run_scan()

            # Check log file exists
            log_files = list(Path(tmpdir).glob("*_scans.jsonl"))
            assert len(log_files) == 1

            # Check log content is valid JSON
            with open(log_files[0]) as f:
                line = f.readline()
                data = json.loads(line)
                assert data['scan_id'] == result.scan_id
                assert data['total_events'] == 0

    @pytest.mark.asyncio
    async def test_scan_increments_count(self):
        """Test scan count increments."""
        scanner = self._make_scanner()

        r1 = await scanner.run_scan()
        r2 = await scanner.run_scan()

        assert r1.scan_id != r2.scan_id
        assert "_1" in r1.scan_id
        assert "_2" in r2.scan_id

    @pytest.mark.asyncio
    async def test_custom_origin(self):
        """Test scanner with custom origin coordinates."""
        scanner = self._make_scanner(
            origin_lat=33.57,
            origin_lon=-117.73,
        )
        result = await scanner.run_scan()

        assert result.origin_lat == 33.57
        assert result.origin_lon == -117.73

    @pytest.mark.asyncio
    async def test_custom_home_bases(self):
        """Test scanner with custom home bases."""
        custom_bases = [
            HomeBaseScan(
                name="Test Base",
                latitude=40.0,
                longitude=-110.0,
                sky_quality_bortle=3,
                assessment="test",
            ),
        ]
        scanner = self._make_scanner(home_bases=custom_bases)
        result = await scanner.run_scan()

        assert len(result.home_base_results) == 1
        assert result.home_base_results[0].name == "Test Base"


class TestRunSingleScan:
    """Test the convenience function."""

    @pytest.mark.asyncio
    async def test_run_single_scan(self):
        """Test single scan convenience function with mocked clients."""
        with patch('services.meteor_tracking.hourly_scanner.CNEOSClient') as mock_cneos_cls, \
             patch('services.meteor_tracking.hourly_scanner.AMSClient') as mock_ams_cls, \
             patch('services.meteor_tracking.hourly_scanner.SBDBCloseApproachClient') as mock_neo_cls:

            mock_cneos = AsyncMock()
            mock_cneos.fetch_fireballs = AsyncMock(return_value=[])
            mock_cneos.close = AsyncMock()
            mock_cneos_cls.return_value = mock_cneos

            mock_ams = AsyncMock()
            mock_ams.fetch_fireballs = AsyncMock(return_value=[])
            mock_ams.close = AsyncMock()
            mock_ams_cls.return_value = mock_ams

            mock_neo = AsyncMock()
            mock_neo.fetch_close_approaches = AsyncMock(return_value=[])
            mock_neo.close = AsyncMock()
            mock_neo_cls.return_value = mock_neo

            result = await run_single_scan()
            assert isinstance(result, ScanResult)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
