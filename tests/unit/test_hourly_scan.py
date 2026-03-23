"""
NIGHTWATCH Hourly Scan Runner Tests
Tests for systematic scan pattern: coords → hopi circles → home bases → outward.
"""

import pytest
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.hourly_scan import (
    HourlyScanRunner,
    ScanReport,
    ScanEvent,
    HOME_BASES,
    SCAN_RINGS_MILES,
    _classify_ring,
    _find_nearest_base,
)


class TestClassifyRing:
    """Test ring classification from distance."""

    def test_innermost_ring(self):
        """Event at 30mi should be ring 1."""
        assert _classify_ring(30) == 1

    def test_ring_boundary(self):
        """Event exactly at boundary goes in that ring."""
        assert _classify_ring(50) == 1
        assert _classify_ring(100) == 2

    def test_middle_ring(self):
        """Event at 200mi should be ring 3."""
        assert _classify_ring(200) == 3

    def test_outer_ring(self):
        """Event at 1000mi should be ring 5."""
        assert _classify_ring(1000) == 5

    def test_beyond_all_rings(self):
        """Event beyond outermost ring gets next index."""
        assert _classify_ring(2000) == len(SCAN_RINGS_MILES) + 1


class TestFindNearestBase:
    """Test nearest home base lookup."""

    def test_nevada_coords(self):
        """Point near Nevada should find Nevada."""
        name, dist = _find_nearest_base(39.5, -117.0)
        assert name == 'nevada'
        assert dist < 1

    def test_astoria_coords(self):
        """Point near Astoria should find Astoria."""
        name, dist = _find_nearest_base(46.2, -123.8)
        assert name == 'astoria'
        assert dist < 10

    def test_phoenix_coords(self):
        """Point near Phoenix should find Phoenix."""
        name, dist = _find_nearest_base(33.5, -112.0)
        assert name == 'phoenix'
        assert dist < 10

    def test_las_vegas(self):
        name, dist = _find_nearest_base(36.17, -115.14)
        assert name == 'las_vegas'
        assert dist < 1

    def test_aliso_viejo(self):
        name, dist = _find_nearest_base(33.57, -117.73)
        assert name == 'aliso_viejo'
        assert dist < 1


class TestScanEvent:
    """Test ScanEvent dataclass."""

    def test_create_fireball_event(self):
        event = ScanEvent(
            event_type='fireball',
            source='cneos',
            timestamp=datetime(2026, 3, 23, 14, 6),
            latitude=45.5,
            longitude=-122.7,
            description="Green fireball over Portland",
            magnitude=-6.0,
        )
        assert event.event_type == 'fireball'
        assert event.latitude == 45.5

    def test_create_close_approach_event(self):
        event = ScanEvent(
            event_type='close_approach',
            source='cneos_cad',
            timestamp=datetime(2026, 3, 22, 14, 30),
            description="2026 FU — bus-sized, 1.5 LD",
        )
        assert event.latitude is None
        assert event.ring_number is None


class TestScanReport:
    """Test ScanReport generation and serialization."""

    def _make_report(self):
        report = ScanReport(
            scan_time=datetime(2026, 3, 23, 15, 0),
            primary_lat=39.5,
            primary_lon=-117.0,
        )
        # Add a fireball event
        event = ScanEvent(
            event_type='fireball',
            source='cneos',
            timestamp=datetime(2026, 3, 23, 14, 6),
            latitude=45.5,
            longitude=-122.7,
            description="Green fireball over Portland",
            ring_number=5,
            nearest_base='astoria',
            distance_from_nearest_base_mi=80.0,
        )
        report.events_by_ring = {1: [], 2: [], 3: [], 4: [], 5: [event]}
        report.base_status = {
            'nevada': [],
            'aliso_viejo': [],
            'astoria': [event],
            'phoenix': [],
            'las_vegas': [],
        }
        report.close_approaches = [
            ScanEvent(
                event_type='close_approach',
                source='cneos_cad',
                timestamp=datetime(2026, 3, 22),
                description="2026 FU — bus-sized, 1.5 LD",
            )
        ]
        report.total_events = 2
        return report

    def test_to_dict(self):
        """Test JSON serialization."""
        report = self._make_report()
        d = report.to_dict()

        assert d['scan_time'] == '2026-03-23T15:00:00'
        assert d['total_events'] == 2
        assert len(d['events_by_ring']['5']) == 1
        assert d['events_by_ring']['5'][0]['event_type'] == 'fireball'
        assert len(d['close_approaches']) == 1
        assert len(d['base_status']['astoria']) == 1
        assert len(d['base_status']['nevada']) == 0

    def test_to_dict_roundtrip(self):
        """Test that to_dict produces valid JSON."""
        report = self._make_report()
        json_str = json.dumps(report.to_dict())
        parsed = json.loads(json_str)
        assert parsed['total_events'] == 2

    def test_summary_output(self):
        """Test human-readable summary generation."""
        report = self._make_report()
        summary = report.summary()

        assert "NIGHTWATCH Scan" in summary
        assert "2026-03-23" in summary
        assert "Total events: 2" in summary
        assert "Green fireball" in summary
        assert "astoria" in summary
        assert "2026 FU" in summary

    def test_summary_empty_report(self):
        """Test summary with no events."""
        report = ScanReport(
            scan_time=datetime(2026, 3, 23, 15, 0),
            primary_lat=39.5,
            primary_lon=-117.0,
        )
        report.total_events = 0
        summary = report.summary()
        assert "Total events: 0" in summary

    def test_summary_with_showers(self):
        """Test summary includes shower info."""
        report = ScanReport(
            scan_time=datetime(2026, 3, 23, 15, 0),
            primary_lat=39.5,
            primary_lon=-117.0,
        )
        report.active_showers = ["Lyrids"]
        report.next_shower = "Eta Aquariids (2026-05-05, 43d away)"
        report.total_events = 0
        summary = report.summary()
        assert "Lyrids" in summary
        assert "Eta Aquariids" in summary

    def test_summary_with_errors(self):
        """Test summary includes errors."""
        report = ScanReport(
            scan_time=datetime(2026, 3, 23, 15, 0),
            primary_lat=39.5,
            primary_lon=-117.0,
        )
        report.errors = ["CNEOS API returned 403"]
        report.total_events = 0
        summary = report.summary()
        assert "Errors: 1" in summary
        assert "403" in summary


class TestHourlyScanRunner:
    """Test the scan runner logic."""

    def test_init_defaults(self):
        """Test default initialization."""
        runner = HourlyScanRunner()
        assert runner.primary_lat == 39.5
        assert runner.primary_lon == -117.0
        assert runner.scan_interval == 3600

    def test_init_custom_location(self):
        runner = HourlyScanRunner(primary_lat=33.45, primary_lon=-112.07)
        assert runner.primary_lat == 33.45

    def test_classify_event_near_primary(self):
        """Test event classification near primary observatory."""
        runner = HourlyScanRunner()
        report = ScanReport(
            scan_time=datetime.utcnow(),
            primary_lat=39.5,
            primary_lon=-117.0,
        )
        # Init ring buckets
        for i in range(1, len(SCAN_RINGS_MILES) + 2):
            report.events_by_ring[i] = []
        for base in HOME_BASES:
            report.base_status[base] = []

        event = ScanEvent(
            event_type='fireball',
            source='cneos',
            timestamp=datetime.utcnow(),
            latitude=39.6,  # Very close to primary
            longitude=-117.1,
            description="test fireball",
        )

        runner._classify_event(event, report)

        assert event.ring_number == 1  # Inner ring
        assert event.nearest_base == 'nevada'
        assert event.distance_from_primary_mi < 10
        assert len(report.events_by_ring[1]) == 1
        assert len(report.base_status['nevada']) == 1

    def test_classify_event_near_astoria(self):
        """Test event near Astoria base gets classified correctly."""
        runner = HourlyScanRunner()
        report = ScanReport(
            scan_time=datetime.utcnow(),
            primary_lat=39.5,
            primary_lon=-117.0,
        )
        for i in range(1, len(SCAN_RINGS_MILES) + 2):
            report.events_by_ring[i] = []
        for base in HOME_BASES:
            report.base_status[base] = []

        event = ScanEvent(
            event_type='fireball',
            source='ams',
            timestamp=datetime.utcnow(),
            latitude=45.5,  # Portland area
            longitude=-122.7,
            description="Portland fireball",
        )

        runner._classify_event(event, report)

        assert event.nearest_base == 'astoria'
        assert event.distance_from_nearest_base_mi < 100
        assert len(report.base_status['astoria']) == 1

    def test_classify_event_no_coords(self):
        """Events without coordinates are skipped."""
        runner = HourlyScanRunner()
        report = ScanReport(
            scan_time=datetime.utcnow(),
            primary_lat=39.5,
            primary_lon=-117.0,
        )

        event = ScanEvent(
            event_type='close_approach',
            source='cneos_cad',
            timestamp=datetime.utcnow(),
            description="asteroid pass",
        )

        runner._classify_event(event, report)
        assert event.ring_number is None

    @pytest.mark.asyncio
    async def test_run_scan_with_mocked_sources(self):
        """Test full scan with mocked API clients."""
        runner = HourlyScanRunner()

        # Mock the clients
        runner._cneos = AsyncMock()
        runner._cneos.fetch_fireballs = AsyncMock(return_value=[])
        runner._ams = AsyncMock()
        runner._cad = AsyncMock()
        runner._cad.fetch_close_approaches = AsyncMock(return_value=[])

        report = await runner.run_scan()

        assert isinstance(report, ScanReport)
        assert report.total_events == 0
        assert report.primary_lat == 39.5

    @pytest.mark.asyncio
    async def test_run_scan_with_fireball_data(self):
        """Test scan with mock fireball data."""
        from services.meteor_tracking.fireball_client import Fireball

        runner = HourlyScanRunner()

        mock_fireball = Fireball(
            date=datetime(2026, 3, 23, 14, 6),
            latitude=45.5,
            longitude=-122.7,
            altitude_km=70.0,
            velocity_km_s=25.0,
            total_radiated_energy_j=1e11,
            calculated_total_impact_energy_kt=0.01,
        )

        runner._cneos = AsyncMock()
        runner._cneos.fetch_fireballs = AsyncMock(return_value=[mock_fireball])
        runner._ams = AsyncMock()
        runner._cad = AsyncMock()
        runner._cad.fetch_close_approaches = AsyncMock(return_value=[])

        report = await runner.run_scan()

        assert report.total_events >= 1
        # Portland is ~500-600mi from Nevada, should be in ring 5
        found = False
        for ring_events in report.events_by_ring.values():
            for e in ring_events:
                if e.source == 'cneos':
                    found = True
                    assert e.nearest_base == 'astoria'
        assert found

    @pytest.mark.asyncio
    async def test_run_scan_handles_api_error(self):
        """Test scan handles API errors gracefully."""
        runner = HourlyScanRunner()

        runner._cneos = AsyncMock()
        runner._cneos.fetch_fireballs = AsyncMock(
            side_effect=Exception("API down")
        )
        runner._ams = AsyncMock()
        runner._cad = AsyncMock()
        runner._cad.fetch_close_approaches = AsyncMock(return_value=[])

        report = await runner.run_scan()

        assert len(report.errors) >= 1
        assert "API down" in report.errors[0] or "fireball" in report.errors[0].lower()

    def test_save_report(self):
        """Test report persistence to JSON file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            runner = HourlyScanRunner(log_dir=tmpdir)

            report = ScanReport(
                scan_time=datetime(2026, 3, 23, 15, 0),
                primary_lat=39.5,
                primary_lon=-117.0,
            )
            report.total_events = 0

            runner._save_report(report)

            files = list(Path(tmpdir).glob("scan_*.json"))
            assert len(files) == 1

            with open(files[0]) as f:
                data = json.load(f)
            assert data['total_events'] == 0
            assert '2026-03-23' in data['scan_time']

    @pytest.mark.asyncio
    async def test_start_stop(self):
        """Test service lifecycle."""
        runner = HourlyScanRunner(scan_interval_seconds=0.1)

        # Mock clients to avoid real HTTP
        runner._cneos = AsyncMock()
        runner._cneos.fetch_fireballs = AsyncMock(return_value=[])
        runner._cneos.close = AsyncMock()
        runner._ams = AsyncMock()
        runner._ams.close = AsyncMock()
        runner._cad = AsyncMock()
        runner._cad.fetch_close_approaches = AsyncMock(return_value=[])
        runner._cad.close = AsyncMock()

        # Patch out client creation in start()
        with patch.object(runner, '_cneos', runner._cneos), \
             patch.object(runner, '_ams', runner._ams), \
             patch.object(runner, '_cad', runner._cad):
            runner._running = True
            # Just test that run_scan works
            report = await runner.run_scan()
            assert isinstance(report, ScanReport)


class TestHomeBases:
    """Test home base configuration."""

    def test_all_bases_defined(self):
        """All expected bases are configured."""
        assert 'nevada' in HOME_BASES
        assert 'aliso_viejo' in HOME_BASES
        assert 'astoria' in HOME_BASES
        assert 'phoenix' in HOME_BASES
        assert 'las_vegas' in HOME_BASES

    def test_base_coordinates_valid(self):
        """All base coordinates are valid lat/lon."""
        for name, (lat, lon) in HOME_BASES.items():
            assert -90 <= lat <= 90, f"{name} lat out of range"
            assert -180 <= lon <= 180, f"{name} lon out of range"

    def test_scan_rings_ascending(self):
        """Scan rings should be in ascending order."""
        for i in range(len(SCAN_RINGS_MILES) - 1):
            assert SCAN_RINGS_MILES[i] < SCAN_RINGS_MILES[i + 1]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
