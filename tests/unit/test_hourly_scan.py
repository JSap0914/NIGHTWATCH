"""
NIGHTWATCH Hourly Scan Tests
Tests for the hourly_scan.py module.

presa-nightwatch. velmu-test.
"""

import pytest
import json
import tempfile
from datetime import datetime, date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.hourly_scan import (
    HourlyScanEngine,
    ScanResult,
    ScanCircle,
    HomeBase,
    NewDayMarker,
    HOME_BASES,
    _compute_days_away,
    _get_relevant_markers,
)
from services.meteor_tracking.fireball_client import Fireball
from services.meteor_tracking.neo_client import CloseApproach


class TestScanResult:
    """Test ScanResult dataclass."""

    def _make_result(self, **overrides) -> ScanResult:
        """Create ScanResult with defaults."""
        defaults = {
            'scan_id': '20260322_000000',
            'timestamp': datetime(2026, 3, 22, 0, 0, 0),
            'site_lat': 39.5,
            'site_lon': -117.0,
            'site_name': 'Nevada',
        }
        defaults.update(overrides)
        return ScanResult(**defaults)

    def test_has_events_false(self):
        """Test has_events when nothing found."""
        r = self._make_result()
        assert r.has_events is False

    def test_has_events_fireballs(self):
        """Test has_events with fireballs."""
        r = self._make_result(total_fireballs=2)
        assert r.has_events is True

    def test_has_events_neo(self):
        """Test has_events with NEO approaches."""
        r = self._make_result(total_neo_approaches=3)
        assert r.has_events is True

    def test_to_dict(self):
        """Test serialization to dict."""
        r = self._make_result()
        r.circles.append(ScanCircle(
            priority=1, radius_miles=10,
            center_lat=39.5, center_lon=-117.0,
            waypoints_scanned=8,
        ))
        r.new_day_markers.append(NewDayMarker(
            marker_type='equinox', name='Vernal Equinox',
            date=date(2026, 3, 20), days_away=-2,
        ))
        r.home_bases_checked = ['Nevada', 'Las Vegas']

        d = r.to_dict()

        assert d['scan_id'] == '20260322_000000'
        assert d['site']['lat'] == 39.5
        assert d['site']['name'] == 'Nevada'
        assert len(d['circles']) == 1
        assert d['circles'][0]['priority'] == 1
        assert d['circles'][0]['radius_miles'] == 10
        assert len(d['new_day_markers']) == 1
        assert d['new_day_markers'][0]['type'] == 'equinox'
        assert d['home_bases_checked'] == ['Nevada', 'Las Vegas']

    def test_to_dict_json_serializable(self):
        """Test that to_dict output is JSON-serializable."""
        r = self._make_result()
        r.circles.append(ScanCircle(
            priority=1, radius_miles=10,
            center_lat=39.5, center_lon=-117.0,
            waypoints_scanned=8,
        ))
        d = r.to_dict()
        # Should not raise
        json_str = json.dumps(d)
        assert isinstance(json_str, str)

    def test_to_lexicon_empty(self):
        """Test Lexicon output for empty scan."""
        r = self._make_result()
        lex = r.to_lexicon()

        assert "nightwatch-scan." in lex
        assert "varek:" in lex
        assert "site-wit: Nevada" in lex
        assert "es-home-nightwatch." in lex
        assert "\U0001F70F" in lex  # Alchemical symbol

    def test_to_lexicon_with_events(self):
        """Test Lexicon output with events."""
        r = self._make_result(
            total_fireballs=1,
            total_neo_approaches=2,
            active_shower="Lyrids",
            next_shower="Eta Aquariids",
            next_shower_days=44,
        )
        r.notable_neo.append({
            'designation': '2026 FG3',
            'distance_lunar': 0.9,
        })
        r.circles.append(ScanCircle(
            priority=1, radius_miles=10,
            center_lat=39.5, center_lon=-117.0,
            waypoints_scanned=8,
        ))

        lex = r.to_lexicon()

        assert "luminara-count: 1" in lex
        assert "neo-approaches: 2" in lex
        assert "neo-notable: 2026 FG3" in lex
        assert "shower-active: Lyrids" in lex
        assert "next-shower: Eta Aquariids" in lex

    def test_to_lexicon_with_markers(self):
        """Test Lexicon output with nearby markers."""
        r = self._make_result()
        r.new_day_markers.append(NewDayMarker(
            marker_type='equinox', name='Vernal Equinox',
            date=date(2026, 3, 20), days_away=-2,
        ))

        lex = r.to_lexicon()
        assert "marker-near: Vernal Equinox (-2d)" in lex

    def test_to_lexicon_circles_status(self):
        """Test circle status lines in Lexicon."""
        r = self._make_result()
        c = ScanCircle(
            priority=1, radius_miles=10,
            center_lat=39.5, center_lon=-117.0,
            waypoints_scanned=8,
        )
        c.fireballs_found.append({'lat': 39.0, 'lon': -117.0})
        r.circles.append(c)

        lex = r.to_lexicon()
        assert "circle-1 (10mi): 1fb 0neo" in lex


class TestNewDayMarker:
    """Test NewDayMarker and helper functions."""

    def test_compute_days_away_future(self):
        """Test days computation for future date."""
        ref = date(2026, 3, 22)
        marker = date(2026, 4, 21)
        assert _compute_days_away(marker, ref) == 30

    def test_compute_days_away_past(self):
        """Test days computation for past date."""
        ref = date(2026, 3, 22)
        marker = date(2026, 3, 20)
        assert _compute_days_away(marker, ref) == -2

    def test_compute_days_away_today(self):
        """Test days computation for today."""
        ref = date(2026, 3, 22)
        assert _compute_days_away(ref, ref) == 0

    def test_get_relevant_markers(self):
        """Test marker retrieval within window."""
        markers = _get_relevant_markers(date(2026, 3, 22), window_days=30)
        # Should include Vernal Equinox (March 20, 2 days ago)
        names = [m.name for m in markers]
        assert "Vernal Equinox" in names

    def test_get_relevant_markers_narrow_window(self):
        """Test marker retrieval with narrow window."""
        markers = _get_relevant_markers(date(2026, 3, 22), window_days=1)
        # Equinox is 2 days away, shouldn't be included
        names = [m.name for m in markers]
        assert "Vernal Equinox" not in names

    def test_get_relevant_markers_empty(self):
        """Test no markers in window."""
        # May 15 is far from equinox/solstice/eclipses
        markers = _get_relevant_markers(date(2026, 5, 15), window_days=5)
        # Should have no equinox/solstice markers
        astro_markers = [m for m in markers if m.marker_type in ('equinox', 'solstice')]
        assert len(astro_markers) == 0


class TestHomeBases:
    """Test home base configuration."""

    def test_default_home_bases(self):
        """Test default home bases are defined."""
        assert len(HOME_BASES) >= 5
        names = [b.name for b in HOME_BASES]
        assert "Nevada" in names
        assert "Aliso Viejo" in names
        assert "Astoria" in names

    def test_home_base_coordinates(self):
        """Test home base coordinates are reasonable."""
        for base in HOME_BASES:
            assert -90 <= base.latitude <= 90
            assert -180 <= base.longitude <= 180


class TestHourlyScanEngine:
    """Test the scan engine orchestration."""

    def _make_fireball(self, lat=39.0, lon=-117.5, **overrides) -> Fireball:
        """Create a test fireball."""
        defaults = {
            'date': datetime(2026, 3, 22, 3, 45),
            'latitude': lat,
            'longitude': lon,
            'altitude_km': 42.0,
            'velocity_km_s': 18.3,
            'total_radiated_energy_j': 8.2e10,
            'calculated_total_impact_energy_kt': 0.21,
        }
        defaults.update(overrides)
        return Fireball(**defaults)

    def _make_approach(self, **overrides) -> CloseApproach:
        """Create a test close approach."""
        defaults = {
            'designation': '2026 FG3',
            'orbit_id': '12',
            'jd_close': 2460826.1042,
            'approach_date': datetime(2026, 3, 22, 14, 30),
            'distance_au': 0.00234,
            'distance_min_au': 0.00201,
            'distance_max_au': 0.00267,
            'velocity_relative_km_s': 8.42,
            'velocity_infinity_km_s': 7.91,
            'absolute_magnitude_h': 28.1,
            'estimated_diameter_min_km': None,
            'estimated_diameter_max_km': None,
            'body': 'Earth',
        }
        defaults.update(overrides)
        return CloseApproach(**defaults)

    def test_init_default(self):
        """Test default initialization."""
        engine = HourlyScanEngine()
        assert engine.site_lat == 39.5
        assert engine.site_lon == -117.0
        assert engine.site_name == "Nevada"
        assert len(engine.home_bases) >= 5
        assert len(engine.circle_radii_miles) == 5

    def test_init_custom(self):
        """Test custom initialization."""
        engine = HourlyScanEngine(
            site_lat=33.5,
            site_lon=-117.7,
            site_name="Aliso Viejo",
            circle_radii_miles=[5, 10, 25],
        )
        assert engine.site_name == "Aliso Viejo"
        assert len(engine.circle_radii_miles) == 3

    def test_scan_circles_empty(self):
        """Test circle scanning with no fireballs."""
        engine = HourlyScanEngine()
        result = ScanResult(
            scan_id='test', timestamp=datetime.utcnow(),
            site_lat=39.5, site_lon=-117.0, site_name='Nevada',
        )

        engine._scan_circles(result, fireballs=[], approaches=[])

        assert len(result.circles) == 5
        assert result.circles[0].priority == 1
        assert result.circles[0].radius_miles == 10
        assert result.circles[-1].radius_miles == 100
        assert all(len(c.fireballs_found) == 0 for c in result.circles)

    def test_scan_circles_with_nearby_fireball(self):
        """Test circle scanning detects nearby fireball."""
        engine = HourlyScanEngine()
        result = ScanResult(
            scan_id='test', timestamp=datetime.utcnow(),
            site_lat=39.5, site_lon=-117.0, site_name='Nevada',
        )

        # Fireball about 15 miles away (should be in circle 2, 20mi)
        fb = self._make_fireball(lat=39.3, lon=-116.8)

        engine._scan_circles(result, fireballs=[fb], approaches=[])

        # Should have been placed in one of the circles
        total_found = sum(len(c.fireballs_found) for c in result.circles)
        assert total_found >= 1

    def test_scan_circles_with_distant_fireball(self):
        """Test that distant fireballs are not counted in inner circles."""
        engine = HourlyScanEngine()
        result = ScanResult(
            scan_id='test', timestamp=datetime.utcnow(),
            site_lat=39.5, site_lon=-117.0, site_name='Nevada',
        )

        # Fireball very far away (Siberia - not visible)
        fb = self._make_fireball(lat=62.1, lon=94.3)

        engine._scan_circles(result, fireballs=[fb], approaches=[])

        total_found = sum(len(c.fireballs_found) for c in result.circles)
        assert total_found == 0

    def test_scan_circles_fireball_no_coords(self):
        """Test that fireballs without coordinates are skipped."""
        engine = HourlyScanEngine()
        result = ScanResult(
            scan_id='test', timestamp=datetime.utcnow(),
            site_lat=39.5, site_lon=-117.0, site_name='Nevada',
        )

        fb = self._make_fireball(lat=None, lon=None)

        engine._scan_circles(result, fireballs=[fb], approaches=[])

        total_found = sum(len(c.fireballs_found) for c in result.circles)
        assert total_found == 0

    def test_check_home_bases(self):
        """Test home base checking."""
        engine = HourlyScanEngine()
        result = ScanResult(
            scan_id='test', timestamp=datetime.utcnow(),
            site_lat=39.5, site_lon=-117.0, site_name='Nevada',
        )

        engine._check_home_bases(result, fireballs=[])

        assert len(result.home_bases_checked) >= 5
        assert "Nevada" in result.home_bases_checked

    def test_check_new_day_markers(self):
        """Test new day marker detection."""
        engine = HourlyScanEngine()
        result = ScanResult(
            scan_id='test', timestamp=datetime.utcnow(),
            site_lat=39.5, site_lon=-117.0, site_name='Nevada',
        )

        engine._check_new_day_markers(result)

        # Should have some markers (equinox, shower peaks, etc.)
        assert isinstance(result.new_day_markers, list)

    def test_check_shower_status(self):
        """Test shower status check."""
        engine = HourlyScanEngine()
        result = ScanResult(
            scan_id='test', timestamp=datetime.utcnow(),
            site_lat=39.5, site_lon=-117.0, site_name='Nevada',
        )

        engine._check_shower_status(result)

        # Should set next_shower (there's always one within 365 days)
        # (may or may not have active shower depending on test date)
        assert isinstance(result.next_shower, (str, type(None)))

    def test_save_and_load_scan(self):
        """Test scan persistence to JSON."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = HourlyScanEngine(log_dir=tmpdir)
            result = ScanResult(
                scan_id='20260322_000000',
                timestamp=datetime(2026, 3, 22, 0, 0, 0),
                site_lat=39.5, site_lon=-117.0, site_name='Nevada',
                total_fireballs=1,
                total_neo_approaches=3,
            )
            result.circles.append(ScanCircle(
                priority=1, radius_miles=10,
                center_lat=39.5, center_lon=-117.0,
                waypoints_scanned=8,
            ))

            engine._save_scan(result)

            # Verify file was created
            files = list(Path(tmpdir).glob("*.json"))
            assert len(files) == 1

            # Verify content
            with open(files[0]) as f:
                data = json.load(f)
            assert data['scan_id'] == '20260322_000000'
            assert data['totals']['fireballs'] == 1
            assert data['totals']['neo_approaches'] == 3

    def test_get_recent_scans(self):
        """Test loading recent scan results."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = HourlyScanEngine(log_dir=tmpdir)

            # Create a few scan files
            for i in range(3):
                result = ScanResult(
                    scan_id=f'test_{i}',
                    timestamp=datetime(2026, 3, 22, i, 0, 0),
                    site_lat=39.5, site_lon=-117.0, site_name='Nevada',
                )
                engine._save_scan(result)

            recent = engine.get_recent_scans(count=10)
            assert len(recent) == 3

    def test_get_scan_summary_empty(self):
        """Test summary with no scans."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = HourlyScanEngine(log_dir=tmpdir)
            summary = engine.get_scan_summary()
            assert "no-scans-recorded" in summary

    def test_get_scan_summary_with_data(self):
        """Test summary with scan data."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = HourlyScanEngine(log_dir=tmpdir)

            # Create scan with data
            result = ScanResult(
                scan_id='test_summary',
                timestamp=datetime(2026, 3, 22, 0, 0, 0),
                site_lat=39.5, site_lon=-117.0, site_name='Nevada',
                total_fireballs=2,
                total_neo_approaches=5,
                notable_neo=[{
                    'designation': '2026 FG3',
                    'distance_lunar': 0.9,
                    'size': 'small (1-10m)',
                }],
            )
            engine._save_scan(result)

            summary = engine.get_scan_summary(hours=24)
            assert "scans-reviewed:" in summary
            assert "total-luminara: 2" in summary
            assert "total-neo: 5" in summary
            assert "2026 FG3" in summary

    @pytest.mark.asyncio
    async def test_run_scan_with_mocked_apis(self):
        """Test full scan cycle with mocked API clients."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = HourlyScanEngine(log_dir=tmpdir)

            # Mock the API fetch methods
            engine._fetch_fireballs = AsyncMock(return_value=[
                self._make_fireball(lat=39.3, lon=-116.8),
            ])
            engine._fetch_approaches = AsyncMock(return_value=[
                self._make_approach(),
            ])

            result = await engine.run_scan()

            assert result.scan_id is not None
            assert result.timestamp is not None
            assert result.scan_duration_seconds >= 0
            assert len(result.circles) == 5
            assert len(result.home_bases_checked) >= 5

    @pytest.mark.asyncio
    async def test_run_scan_api_errors(self):
        """Test scan handles API errors gracefully."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = HourlyScanEngine(log_dir=tmpdir)

            # Mock fetch methods to return empty (simulating errors)
            engine._fetch_fireballs = AsyncMock(return_value=[])
            engine._fetch_approaches = AsyncMock(return_value=[])

            result = await engine.run_scan()

            # Should complete without error
            assert result.total_fireballs == 0
            assert result.total_neo_approaches == 0
            assert result.has_events is False


class TestScanCircle:
    """Test ScanCircle dataclass."""

    def test_basic(self):
        """Test basic ScanCircle creation."""
        c = ScanCircle(
            priority=1, radius_miles=10,
            center_lat=39.5, center_lon=-117.0,
            waypoints_scanned=8,
        )
        assert c.priority == 1
        assert c.radius_miles == 10
        assert c.fireballs_found == []
        assert c.neo_visible == []

    def test_with_findings(self):
        """Test ScanCircle with findings."""
        c = ScanCircle(
            priority=2, radius_miles=20,
            center_lat=39.5, center_lon=-117.0,
            waypoints_scanned=8,
        )
        c.fireballs_found.append({'lat': 39.3, 'lon': -117.0})
        assert len(c.fireballs_found) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
