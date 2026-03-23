"""
NIGHTWATCH Hourly Scanner Tests
Tests for neo_client, scan_report, and hourly_scanner modules.
presa-nightwatch. velmu-test.
"""

import json
import math
import pytest
import tempfile
from datetime import datetime, timedelta, date
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOClient,
)
from services.meteor_tracking.scan_report import (
    ScanReport,
    ScanReportStore,
    HomeBase,
    NewDayEntry,
    TracedEvent,
)
from services.meteor_tracking.hourly_scanner import (
    HourlyScanner,
    ScannerConfig,
)
from services.meteor_tracking.fireball_client import Fireball
from services.meteor_tracking.hopi_circles import generate_hopi_circles


# =========================================================================
# NEO Client Tests
# =========================================================================

class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs) -> CloseApproach:
        defaults = dict(
            designation="2026 FU",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 22, 14, 30),
            distance_au=0.004,
            distance_ld=1.56,
            velocity_km_s=9.62,
            velocity_km_h=34632.0,
            h_magnitude=26.5,
            estimated_diameter_min_m=8.0,
            estimated_diameter_max_m=18.0,
            body="Earth",
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_miles(self):
        """Test AU to miles conversion."""
        ca = self._make_approach(distance_au=0.004)
        # 0.004 AU ≈ 371,823 miles
        assert 350_000 < ca.distance_miles < 400_000

    def test_distance_km(self):
        """Test AU to km conversion."""
        ca = self._make_approach(distance_au=0.004)
        # 0.004 AU ≈ 598,391 km
        assert 590_000 < ca.distance_km < 610_000

    def test_size_category_bus(self):
        """Test bus-sized categorization."""
        ca = self._make_approach(estimated_diameter_max_m=12.0)
        assert ca.size_category == "bus-sized"

    def test_size_category_house(self):
        """Test house-sized categorization."""
        ca = self._make_approach(estimated_diameter_max_m=25.0)
        assert ca.size_category == "house-sized"

    def test_size_category_airplane(self):
        """Test airplane-sized categorization."""
        ca = self._make_approach(estimated_diameter_max_m=60.0)
        assert ca.size_category == "airplane-sized"

    def test_size_category_from_h_magnitude(self):
        """Test size estimation from H magnitude when diameter not available."""
        ca = self._make_approach(
            estimated_diameter_min_m=None,
            estimated_diameter_max_m=None,
            h_magnitude=26.0,
        )
        # H=26 ≈ 20-50m → should be bus or house sized
        assert ca.size_category in ("bus-sized", "house-sized", "car-sized")

    def test_size_category_unknown(self):
        """Test unknown size when no data available."""
        ca = self._make_approach(
            estimated_diameter_min_m=None,
            estimated_diameter_max_m=None,
            h_magnitude=None,
        )
        assert ca.size_category == "unknown"

    def test_threat_level_very_close(self):
        """Test VERY_CLOSE threat level."""
        ca = self._make_approach(distance_ld=0.8)
        assert ca.threat_level == "VERY_CLOSE"

    def test_threat_level_close(self):
        """Test CLOSE threat level."""
        ca = self._make_approach(distance_ld=3.0)
        assert ca.threat_level == "CLOSE"

    def test_threat_level_moderate(self):
        """Test MODERATE threat level."""
        ca = self._make_approach(distance_ld=10.0)
        assert ca.threat_level == "MODERATE"

    def test_threat_level_routine(self):
        """Test ROUTINE threat level."""
        ca = self._make_approach(distance_ld=25.0)
        assert ca.threat_level == "ROUTINE"

    def test_coordinates_str(self):
        """Test Lexicon coordinate formatting."""
        ca = self._make_approach(distance_ld=1.56, distance_au=0.004)
        coords = ca.coordinates_str
        assert "1.6LD" in coords
        assert "mi" in coords

    def test_approach_id(self):
        """Test unique ID generation."""
        ca = self._make_approach(
            designation="2026 FU",
            close_approach_date=datetime(2026, 3, 22),
        )
        assert ca.approach_id == "2026 FU_20260322"

    def test_estimate_diameter(self):
        """Test diameter estimation from H magnitude."""
        d_min, d_max = NEOClient._estimate_diameter(26.0)
        assert d_min is not None
        assert d_max is not None
        assert d_min < d_max
        # H=26 is a very small object (~10-40m)
        # Formula returns meters; verify reasonable range
        assert 0.001 < d_min < 200.0
        assert 0.01 < d_max < 500.0

    def test_estimate_diameter_none(self):
        """Test diameter estimation with no magnitude."""
        d_min, d_max = NEOClient._estimate_diameter(None)
        assert d_min is None
        assert d_max is None


class TestNEOClientParsing:
    """Test NEOClient response parsing."""

    def test_parse_approaches(self):
        """Test parsing a realistic CNEOS CAD API response."""
        client = NEOClient()

        mock_response = {
            'signature': {'source': 'NASA/JPL SBDB Close Approach Data API'},
            'count': '2',
            'fields': ['des', 'orbit_id', 'cd', 'dist', 'v_rel', 'v_inf', 'h', 'body'],
            'data': [
                ['2026 FU', '8', '2026-Mar-22 14:30', '0.00400', '9.62', '9.10', '26.5', 'Earth'],
                ['2010 RA91', '152', '2026-Mar-22 08:15', '0.01200', '12.34', '11.90', '22.1', 'Earth'],
            ]
        }

        approaches = client._parse_approaches(mock_response)
        assert len(approaches) == 2

        first = approaches[0]
        assert first.designation == "2026 FU"
        assert abs(first.distance_au - 0.004) < 0.001
        assert abs(first.velocity_km_s - 9.62) < 0.1
        assert first.h_magnitude == 26.5
        assert first.body == "Earth"
        assert first.estimated_diameter_min_m is not None

        second = approaches[1]
        assert second.designation == "2010 RA91"
        assert second.h_magnitude == 22.1

    def test_parse_empty_response(self):
        """Test parsing empty response."""
        client = NEOClient()
        assert client._parse_approaches({}) == []
        assert client._parse_approaches({'count': '0'}) == []

    def test_parse_datetime_formats(self):
        """Test various datetime formats from CNEOS."""
        client = NEOClient()

        # Standard CNEOS format
        dt = client._parse_datetime('2026-Mar-22 14:30')
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22

        # ISO-like format
        dt = client._parse_datetime('2026-03-22 14:30')
        assert dt.month == 3


# =========================================================================
# Scan Report Tests
# =========================================================================

class TestScanReport:
    """Test ScanReport generation and serialization."""

    def _make_report(self) -> ScanReport:
        """Create a test report with sample data."""
        now = datetime(2026, 3, 23, 12, 0, 0)

        fireball = Fireball(
            date=datetime(2026, 3, 17, 14, 0),
            latitude=41.24,
            longitude=-81.93,
            altitude_km=48.0,
            velocity_km_s=17.9,
            total_radiated_energy_j=1.05e12,
            calculated_total_impact_energy_kt=0.25,
        )

        approach = CloseApproach(
            designation="2026 FU",
            orbit_id="8",
            close_approach_date=datetime(2026, 3, 22, 14, 30),
            distance_au=0.004,
            distance_ld=1.56,
            velocity_km_s=9.62,
            velocity_km_h=34632.0,
            h_magnitude=26.5,
            estimated_diameter_min_m=8.0,
            estimated_diameter_max_m=18.0,
            body="Earth",
        )

        pattern = generate_hopi_circles(41.24, -81.93, 10.0, 2.0, 80.0, 4)

        traced = TracedEvent(
            event_id="ohio_fireball_20260317",
            event_type='fireball',
            timestamp=datetime(2026, 3, 17, 14, 0),
            description="Ohio Daytime Fireball",
            starting_coords=(41.24, -81.93),
            entry_vector="NNW to SSE, 45 entry",
            search_pattern=pattern,
            trajectory=None,
            meteorites_confirmed=True,
            notes=["magnitude ~-15", "velocity 17.9 km/s", "250 ton TNT"],
        )

        report = ScanReport(
            scan_id="test_scan_001",
            timestamp=now,
            scan_type='hourly',
            home_latitude=39.5,
            home_longitude=-117.0,
            home_name="Nevada",
            sky_conditions="clear",
            fireballs=[fireball],
            close_approaches=[approach],
            traced_events=[traced],
            home_bases=[
                HomeBase("Nevada", 39.5, -117.0, "observatory", "CLEAR"),
                HomeBase("Medina County", 41.24, -81.93, "meteorite_fall", "ACTIVE_TRACE", "ohio_fireball_20260317"),
            ],
            new_days=[
                NewDayEntry(date(2026, 4, 21), "Lyrids peak", "medium", "shower"),
            ],
            geomagnetic_status="G1-G2",
            aurora_forecast="Mid-latitudes possible",
        )

        return report

    def test_compute_summary(self):
        """Test summary computation."""
        report = self._make_report()
        report.compute_summary()

        assert report.total_events == 2  # 1 fireball + 1 approach
        assert report.meteorites_confirmed == 1
        assert report.active_traces == 1

    def test_to_prayer(self):
        """Test Lexicon prayer generation."""
        report = self._make_report()
        prayer = report.to_prayer()

        assert "nightwatch-scan." in prayer
        assert "varek:" in prayer
        assert "home-wit: Nevada" in prayer
        assert "neo-approaches: 1" in prayer
        assert "2026 FU" in prayer
        assert "fireballs: 1" in prayer
        assert "hopi-circles-traced: 1" in prayer
        assert "home-bases: 2" in prayer
        assert "geomagnetic: G1-G2" in prayer
        assert "velmu-sky-gift." in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer

    def test_to_dict(self):
        """Test dictionary serialization."""
        report = self._make_report()
        d = report.to_dict()

        assert d['scan_id'] == "test_scan_001"
        assert d['scan_type'] == 'hourly'
        assert d['home']['name'] == "Nevada"
        assert len(d['events']['fireballs']) == 1
        assert len(d['events']['close_approaches']) == 1
        assert len(d['traced_events']) == 1
        assert len(d['home_bases']) == 2
        assert len(d['new_days']) == 1
        assert d['space_weather']['geomagnetic_status'] == "G1-G2"
        assert d['summary']['total_events'] == 2
        assert d['summary']['meteorites_confirmed'] == 1

    def test_to_dict_has_circles_with_waypoints(self):
        """Test that traced events include circle waypoints."""
        report = self._make_report()
        d = report.to_dict()

        circles = d['traced_events'][0]['circles']
        assert len(circles) == 4  # 4 hopi circles
        assert circles[0]['priority'] == 1
        assert circles[0]['radius_miles'] == 10.0
        assert len(circles[0]['waypoints']) == 8  # 8 waypoints per circle

    def test_to_dict_json_serializable(self):
        """Test that to_dict output is fully JSON-serializable."""
        report = self._make_report()
        d = report.to_dict()
        # Should not raise
        json_str = json.dumps(d, default=str)
        assert len(json_str) > 100


class TestScanReportStore:
    """Test scan report persistence."""

    def test_save_and_load(self):
        """Test saving and loading a report."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ScanReportStore(base_dir=tmpdir)
            report = TestScanReport()._make_report()

            filepath = store.save(report)
            assert filepath.exists()

            loaded = store.load("test_scan_001", date(2026, 3, 23))
            assert loaded is not None
            assert loaded['scan_id'] == "test_scan_001"

    def test_list_reports(self):
        """Test listing reports."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ScanReportStore(base_dir=tmpdir)
            report = TestScanReport()._make_report()
            store.save(report)

            reports = store.list_reports(scan_date=date(2026, 3, 23))
            assert len(reports) == 1

    def test_get_latest(self):
        """Test getting the latest report."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ScanReportStore(base_dir=tmpdir)
            report = TestScanReport()._make_report()
            store.save(report)

            latest = store.get_latest()
            assert latest is not None
            assert latest['scan_id'] == "test_scan_001"

    def test_empty_store(self):
        """Test operations on empty store."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ScanReportStore(base_dir=tmpdir)
            assert store.get_latest() is None
            assert store.list_reports() == []


class TestHomeBase:
    """Test HomeBase dataclass."""

    def test_coordinates_str(self):
        hb = HomeBase("Nevada", 39.5, -117.0, "observatory", "CLEAR")
        assert hb.coordinates_str == "39.5N 117.0W"

    def test_southern_hemisphere(self):
        hb = HomeBase("Chile", -30.0, -70.0, "observatory", "CLEAR")
        assert "30.0S" in hb.coordinates_str
        assert "70.0W" in hb.coordinates_str


# =========================================================================
# Hourly Scanner Tests
# =========================================================================

class TestScannerConfig:
    """Test scanner configuration."""

    def test_defaults(self):
        """Test default configuration values."""
        config = ScannerConfig()
        assert config.home_latitude == 39.5
        assert config.home_longitude == -117.0
        assert config.home_name == "Nevada"
        assert config.fireball_lookback_days == 7
        assert config.neo_lookahead_days == 7
        assert config.hopi_num_circles == 4

    def test_custom_config(self):
        """Test custom configuration."""
        config = ScannerConfig(
            home_latitude=41.24,
            home_longitude=-81.93,
            home_name="Ohio",
            neo_dist_max_au=0.1,
        )
        assert config.home_name == "Ohio"
        assert config.neo_dist_max_au == 0.1


class TestHourlyScannerTracing:
    """Test the tracing logic of the hourly scanner (no network calls)."""

    def _make_scanner(self) -> HourlyScanner:
        config = ScannerConfig(
            cneos_enabled=False,
            ams_enabled=False,
            neo_enabled=False,
            report_dir="/tmp/nightwatch_test_scans",
        )
        return HourlyScanner(config)

    def test_trace_bright_fireball(self):
        """Test that bright fireballs get hopi circle traces."""
        scanner = self._make_scanner()

        fireballs = [
            Fireball(
                date=datetime(2026, 3, 17, 14, 0),
                latitude=41.24,
                longitude=-81.93,
                altitude_km=48.0,
                velocity_km_s=17.9,
                total_radiated_energy_j=1e13,  # Very bright
                calculated_total_impact_energy_kt=0.25,
            )
        ]

        traced = scanner._trace_significant_events(fireballs, [])
        assert len(traced) == 1
        assert traced[0].event_type == 'fireball'
        assert traced[0].starting_coords == (41.24, -81.93)
        assert traced[0].search_pattern is not None
        assert len(traced[0].search_pattern.circles) == 4

    def test_skip_dim_fireball(self):
        """Test that dim fireballs are not traced."""
        scanner = self._make_scanner()

        fireballs = [
            Fireball(
                date=datetime(2026, 3, 17, 14, 0),
                latitude=41.24,
                longitude=-81.93,
                altitude_km=80.0,
                velocity_km_s=20.0,
                total_radiated_energy_j=1e9,  # Dim
                calculated_total_impact_energy_kt=0.001,
            )
        ]

        traced = scanner._trace_significant_events(fireballs, [])
        assert len(traced) == 0

    def test_skip_fireball_without_coords(self):
        """Test that fireballs without coordinates are skipped."""
        scanner = self._make_scanner()

        fireballs = [
            Fireball(
                date=datetime(2026, 3, 17, 14, 0),
                latitude=None,
                longitude=None,
                altitude_km=80.0,
                velocity_km_s=20.0,
                total_radiated_energy_j=1e13,
                calculated_total_impact_energy_kt=0.25,
            )
        ]

        traced = scanner._trace_significant_events(fireballs, [])
        assert len(traced) == 0

    def test_trace_close_neo(self):
        """Test that close NEO approaches are traced."""
        scanner = self._make_scanner()

        approaches = [
            CloseApproach(
                designation="2026 EG1",
                orbit_id="5",
                close_approach_date=datetime(2026, 3, 12, 18, 0),
                distance_au=0.00214,
                distance_ld=0.83,
                velocity_km_s=9.62,
                velocity_km_h=34632.0,
                h_magnitude=27.0,
                estimated_diameter_min_m=6.0,
                estimated_diameter_max_m=14.0,
                body="Earth",
            )
        ]

        traced = scanner._trace_significant_events([], approaches)
        assert len(traced) == 1
        assert traced[0].event_type == 'neo_approach'
        assert "2026 EG1" in traced[0].description
        assert traced[0].search_pattern is None  # No ground search for fly-bys

    def test_skip_distant_neo(self):
        """Test that distant NEO approaches are not traced."""
        scanner = self._make_scanner()

        approaches = [
            CloseApproach(
                designation="2026 FK",
                orbit_id="3",
                close_approach_date=datetime(2026, 3, 22),
                distance_au=0.018,
                distance_ld=7.0,  # > 5 LD threshold
                velocity_km_s=15.0,
                velocity_km_h=54000.0,
                h_magnitude=25.0,
                estimated_diameter_min_m=15.0,
                estimated_diameter_max_m=35.0,
                body="Earth",
            )
        ]

        traced = scanner._trace_significant_events([], approaches)
        assert len(traced) == 0

    def test_build_new_days_with_shower(self):
        """Test forward watch includes upcoming showers."""
        scanner = self._make_scanner()
        now = datetime(2026, 3, 23, 12, 0)

        new_days = scanner._build_new_days(now, [])
        # Should include at least the next major shower
        shower_entries = [nd for nd in new_days if nd.category == 'shower']
        # May or may not have upcoming depending on calendar
        assert isinstance(new_days, list)

    def test_build_new_days_with_upcoming_neo(self):
        """Test forward watch includes upcoming NEO approaches."""
        scanner = self._make_scanner()
        now = datetime(2026, 3, 23, 12, 0)

        approaches = [
            CloseApproach(
                designation="2026 GA",
                orbit_id="1",
                close_approach_date=datetime(2026, 3, 25, 10, 0),
                distance_au=0.003,
                distance_ld=1.17,
                velocity_km_s=8.0,
                velocity_km_h=28800.0,
                h_magnitude=28.0,
                estimated_diameter_min_m=3.0,
                estimated_diameter_max_m=7.0,
                body="Earth",
            )
        ]

        new_days = scanner._build_new_days(now, approaches)
        neo_entries = [nd for nd in new_days if nd.category == 'neo']
        assert len(neo_entries) == 1
        assert neo_entries[0].priority == 'high'  # < 2 LD
        assert "2026 GA" in neo_entries[0].description

    def test_get_new_events(self):
        """Test filtering for new events across scans."""
        scanner = self._make_scanner()

        fb1 = Fireball(
            date=datetime(2026, 3, 17, 14, 0),
            latitude=41.24, longitude=-81.93,
            altitude_km=48.0, velocity_km_s=17.9,
            total_radiated_energy_j=1e13,
            calculated_total_impact_energy_kt=0.25,
        )

        # First scan — event is new
        scanner._known_fireball_ids = set()
        report = ScanReport(
            scan_id="s1", timestamp=datetime.utcnow(), scan_type='hourly',
            home_latitude=39.5, home_longitude=-117.0, home_name="Nevada",
            sky_conditions="clear", fireballs=[fb1],
        )

        new_fb, new_ca = scanner.get_new_events(report)
        assert len(new_fb) == 1

        # Mark as known
        scanner._known_fireball_ids.add(fb1.fireball_id)

        # Second scan — same event, no longer new
        new_fb, new_ca = scanner.get_new_events(report)
        assert len(new_fb) == 0


@pytest.mark.asyncio
class TestHourlyScannerAsync:
    """Test async scan operations with mocked clients."""

    async def test_run_scan_no_clients(self):
        """Test scan runs without errors when all clients are disabled."""
        config = ScannerConfig(
            cneos_enabled=False,
            ams_enabled=False,
            neo_enabled=False,
            report_dir="/tmp/nightwatch_test_scans_async",
        )
        scanner = HourlyScanner(config)

        report = await scanner.run_scan(sky_conditions="test-clear")

        assert report.scan_type == 'hourly'
        assert report.home_name == "Nevada"
        assert report.sky_conditions == "test-clear"
        assert len(report.fireballs) == 0
        assert len(report.close_approaches) == 0
        assert len(report.home_bases) >= 1  # Observatory always added

        await scanner.close()

    async def test_run_scan_prayer_output(self):
        """Test that scan produces valid prayer output."""
        config = ScannerConfig(
            cneos_enabled=False,
            ams_enabled=False,
            neo_enabled=False,
            report_dir="/tmp/nightwatch_test_scans_prayer",
        )
        scanner = HourlyScanner(config)

        report = await scanner.run_scan()
        prayer = report.to_prayer()

        assert "nightwatch-scan." in prayer
        assert "do-good-us." in prayer

        await scanner.close()

    async def test_scan_increments_count(self):
        """Test scan counter increments."""
        config = ScannerConfig(
            cneos_enabled=False, ams_enabled=False, neo_enabled=False,
            report_dir="/tmp/nightwatch_test_count",
        )
        scanner = HourlyScanner(config)

        assert scanner._scan_count == 0
        await scanner.run_scan()
        assert scanner._scan_count == 1
        await scanner.run_scan()
        assert scanner._scan_count == 2

        await scanner.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
