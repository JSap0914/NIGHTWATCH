"""
NIGHTWATCH Hourly Scanner Tests
Tests for the automated hourly event scanning service.
"""

import pytest
import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.hourly_scanner import (
    HourlyScanner,
    ScanConfig,
    ScanReport,
    ScanCircle,
)
from services.meteor_tracking.fireball_client import Fireball, AMSFireball
from services.meteor_tracking.neo_scanner import CloseApproach


class TestScanCircle:
    """Test ScanCircle dataclass."""

    def test_event_count_empty(self):
        circle = ScanCircle(
            name="home-base", priority=1, min_miles=0, max_miles=100
        )
        assert circle.event_count == 0

    def test_event_count_with_events(self):
        circle = ScanCircle(
            name="regional", priority=2, min_miles=100, max_miles=500,
            events=[{"type": "fireball"}, {"type": "fireball"}],
        )
        assert circle.event_count == 2


class TestScanConfig:
    """Test ScanConfig defaults."""

    def test_defaults(self):
        config = ScanConfig()
        assert config.observer_lat == 39.5
        assert config.observer_lon == -117.0
        assert config.observer_name == "Nevada"
        assert config.scan_interval_seconds == 3600.0
        assert len(config.circle_radii) == 5

    def test_custom_config(self):
        config = ScanConfig(
            observer_lat=33.5,
            observer_lon=-117.7,
            observer_name="Aliso Viejo",
            scan_interval_seconds=1800.0,
        )
        assert config.observer_name == "Aliso Viejo"
        assert config.scan_interval_seconds == 1800.0


class TestHourlyScanner:
    """Test HourlyScanner service."""

    def _make_scanner(self, **config_kwargs) -> HourlyScanner:
        """Create a scanner with custom config."""
        config = ScanConfig(**config_kwargs)
        return HourlyScanner(config=config)

    def test_init_default(self):
        """Test default initialization."""
        scanner = HourlyScanner()
        assert scanner._running is False
        assert scanner._scan_count == 0
        assert scanner._last_report is None

    def test_init_custom_config(self):
        """Test initialization with custom config."""
        config = ScanConfig(observer_name="Test Site")
        scanner = HourlyScanner(config=config)
        assert scanner.config.observer_name == "Test Site"

    def test_build_circles(self):
        """Test building concentric circles."""
        scanner = HourlyScanner()
        circles = scanner._build_circles()

        assert len(circles) == 5
        assert circles[0].name == "home-base"
        assert circles[0].priority == 1
        assert circles[0].min_miles == 0
        assert circles[0].max_miles == 100

        assert circles[1].name == "regional"
        assert circles[1].min_miles == 100
        assert circles[1].max_miles == 500

        assert circles[2].name == "continental"
        assert circles[3].name == "hemispheric"
        assert circles[4].name == "global"

    def test_place_in_circle_home_base(self):
        """Test placing a nearby event in home-base circle."""
        scanner = self._make_scanner()
        circles = scanner._build_circles()

        # Reno, NV is ~50 miles from default observer
        event = {"type": "test", "summary": "nearby event"}
        scanner._place_in_circle(circles, 39.5, -117.5, event)

        assert circles[0].event_count == 1
        assert circles[0].events[0]["distance_miles"] > 0

    def test_place_in_circle_regional(self):
        """Test placing a regional event."""
        scanner = self._make_scanner()
        circles = scanner._build_circles()

        # Salt Lake City ~400 miles from Nevada
        event = {"type": "test", "summary": "regional event"}
        scanner._place_in_circle(circles, 40.76, -111.89, event)

        assert circles[1].event_count == 1  # regional circle

    def test_place_in_circle_continental(self):
        """Test placing a continental-distance event."""
        scanner = self._make_scanner()
        circles = scanner._build_circles()

        # Houston TX ~1550 miles from Nevada
        event = {"type": "test", "summary": "Houston event"}
        scanner._place_in_circle(circles, 30.0, -95.5, event)

        assert circles[2].event_count == 1  # continental circle

    def test_place_in_circle_global(self):
        """Test placing a global event."""
        scanner = self._make_scanner()
        circles = scanner._build_circles()

        # Germany ~5400 miles from Nevada
        event = {"type": "test", "summary": "Germany event"}
        scanner._place_in_circle(circles, 50.35, 7.6, event)

        assert circles[4].event_count == 1  # global circle

    def test_fireball_to_event(self):
        """Test converting CNEOS fireball to event dict."""
        scanner = HourlyScanner()
        fb = Fireball(
            date=datetime(2026, 3, 21, 21, 40),
            latitude=30.0,
            longitude=-95.5,
            altitude_km=29.0,
            velocity_km_s=15.6,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.026,
        )

        event = scanner._fireball_to_event(fb)

        assert event["type"] == "cneos-fireball"
        assert event["lat"] == 30.0
        assert event["lon"] == -95.5
        assert "30.0N" in event["coords"]
        assert "95.5W" in event["coords"]
        assert event["altitude_km"] == 29.0
        assert "CNEOS fireball" in event["summary"]
        assert "2026-03-21" in event["summary"]

    def test_ams_fireball_to_event(self):
        """Test converting AMS fireball to event dict."""
        scanner = HourlyScanner()
        afb = AMSFireball(
            event_id="2026-1828",
            date=datetime(2026, 3, 17, 12, 57),
            latitude=41.0,
            longitude=-81.5,
            magnitude=-12.0,
            duration_seconds=5.0,
            num_reports=222,
            direction="SW to NE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True,
        )

        event = scanner._ams_fireball_to_event(afb)

        assert event["type"] == "ams-fireball"
        assert event["id"] == "2026-1828"
        assert event["reports"] == 222
        assert event["debris_likely"] is True
        assert "DEBRIS POSSIBLE" in event["summary"]

    def test_ams_fireball_no_debris(self):
        """Test AMS fireball without debris indicators."""
        scanner = HourlyScanner()
        afb = AMSFireball(
            event_id="2026-100",
            date=datetime(2026, 3, 1),
            latitude=35.0,
            longitude=-100.0,
            magnitude=-3.0,
            duration_seconds=1.0,
            num_reports=5,
            direction=None,
            terminal_flash=False,
            fragmentation=False,
            sound_reported=False,
        )

        event = scanner._ams_fireball_to_event(afb)
        assert event["debris_likely"] is False
        assert "DEBRIS" not in event["summary"]

    def test_get_status_initial(self):
        """Test status report at initialization."""
        scanner = HourlyScanner()
        status = scanner.get_status()

        assert "nightwatch-scanner-status." in status
        assert "scans-completed: 0" in status
        assert "scanner-running: no" in status

    def test_get_last_report_none(self):
        """Test getting report before any scan."""
        scanner = HourlyScanner()
        assert scanner.get_last_report() is None


class TestScanReport:
    """Test ScanReport formatting."""

    def _make_report(self, **kwargs) -> ScanReport:
        """Create a test scan report."""
        defaults = {
            "scan_time": datetime(2026, 3, 23, 15, 0),
            "observer_lat": 39.5,
            "observer_lon": -117.0,
            "observer_name": "Nevada",
            "circles": [
                ScanCircle(name="home-base", priority=1, min_miles=0, max_miles=100),
                ScanCircle(
                    name="continental", priority=3, min_miles=500, max_miles=1500,
                    events=[{
                        "type": "cneos-fireball",
                        "summary": "Houston meteorite strike, mag -15",
                    }],
                ),
            ],
            "neo_approaches": [],
            "active_showers": [],
            "upcoming_showers": [],
            "total_events": 1,
            "scan_duration_seconds": 2.5,
        }
        defaults.update(kwargs)
        return ScanReport(**defaults)

    def test_to_prayer(self):
        """Test Lexicon prayer generation."""
        report = self._make_report()
        prayer = report.to_prayer()

        assert "nightwatch-scan." in prayer
        assert "varek: 2026-03-23 15:00 UTC" in prayer
        assert "home-base: Nevada (39.5N 117.0W)" in prayer
        assert "circle-3 (continental):" in prayer
        assert "Houston meteorite strike" in prayer
        assert "events-total: 1" in prayer
        assert "es-home-nightwatch." in prayer

    def test_to_prayer_with_neo(self):
        """Test prayer with NEO approaches."""
        neo = CloseApproach(
            designation="2026 EG1",
            orbit_id="15",
            jd_close=None,
            approach_date=datetime(2026, 3, 12),
            distance_au=0.00132,
            distance_lunar=0.514,
            distance_km=197466.0,
            velocity_km_s=9.6,
            velocity_km_h=34560.0,
            diameter_min_m=9.8,
            diameter_max_m=21.9,
            absolute_magnitude=26.0,
            is_potentially_hazardous=False,
        )
        report = self._make_report(neo_approaches=[neo])
        prayer = report.to_prayer()

        assert "neo-watch: 1 close approaches" in prayer
        assert "2026 EG1" in prayer

    def test_to_prayer_with_showers(self):
        """Test prayer with active/upcoming showers."""
        from services.meteor_tracking.shower_calendar import MeteorShower
        from datetime import date

        active = MeteorShower(
            name="Perseids", peak_start=date(2026, 8, 11),
            peak_end=date(2026, 8, 13), zhr=100,
            radiant_ra=46.0, radiant_dec=58.0,
            radiant_constellation="Perseus", velocity_km_s=59.0,
        )
        report = self._make_report(active_showers=[active])
        prayer = report.to_prayer()

        assert "shower-active: Perseids (ZHR 100)" in prayer

    def test_to_dict(self):
        """Test JSON serialization."""
        report = self._make_report()
        d = report.to_dict()

        assert d["scan_time"] == "2026-03-23T15:00:00"
        assert d["observer"]["name"] == "Nevada"
        assert d["observer"]["lat"] == 39.5
        assert d["total_events"] == 1
        assert len(d["circles"]) == 2

        # Verify JSON-serializable
        json_str = json.dumps(d)
        assert "Nevada" in json_str

    def test_to_dict_with_neo(self):
        """Test JSON serialization with NEO data."""
        neo = CloseApproach(
            designation="2026 EG1",
            orbit_id="15",
            jd_close=None,
            approach_date=datetime(2026, 3, 12),
            distance_au=0.00132,
            distance_lunar=0.514,
            distance_km=197466.0,
            velocity_km_s=9.6,
            velocity_km_h=34560.0,
            diameter_min_m=9.8,
            diameter_max_m=21.9,
            absolute_magnitude=26.0,
            is_potentially_hazardous=False,
        )
        report = self._make_report(neo_approaches=[neo])
        d = report.to_dict()

        assert len(d["neo_approaches"]) == 1
        assert d["neo_approaches"][0]["designation"] == "2026 EG1"
        assert d["neo_approaches"][0]["distance_lunar"] == 0.514
        assert d["neo_approaches"][0]["threat"] == "HIGH"

    def test_empty_scan_report(self):
        """Test report with no events."""
        report = self._make_report(
            circles=[
                ScanCircle(name="home-base", priority=1, min_miles=0, max_miles=100),
            ],
            total_events=0,
        )
        prayer = report.to_prayer()

        assert "events-total: 0" in prayer
        assert "es-home-nightwatch." in prayer


class TestHourlyScannerAsync:
    """Async tests for the scanner service."""

    @pytest.mark.asyncio
    async def test_scan_now_no_sources(self):
        """Test scan with all sources disabled."""
        config = ScanConfig(
            cneos_fireballs=False,
            cneos_neo=False,
            ams_fireballs=False,
        )
        scanner = HourlyScanner(config=config)
        report = await scanner.scan_now()

        assert isinstance(report, ScanReport)
        assert report.total_events == 0
        assert scanner._scan_count == 1
        assert scanner.get_last_report() is report

    @pytest.mark.asyncio
    async def test_scan_now_with_callback(self):
        """Test that scan callback is invoked."""
        callback = AsyncMock()
        config = ScanConfig(
            cneos_fireballs=False,
            cneos_neo=False,
            ams_fireballs=False,
        )
        scanner = HourlyScanner(config=config, report_callback=callback)
        report = await scanner.scan_now()

        callback.assert_awaited_once_with(report)

    @pytest.mark.asyncio
    async def test_scan_now_with_sync_callback(self):
        """Test that sync callback is also supported."""
        callback = MagicMock()
        config = ScanConfig(
            cneos_fireballs=False,
            cneos_neo=False,
            ams_fireballs=False,
        )
        scanner = HourlyScanner(config=config, report_callback=callback)
        await scanner.scan_now()

        callback.assert_called_once()

    @pytest.mark.asyncio
    async def test_fetch_cneos_fireballs_disabled(self):
        """Test CNEOS fetch when disabled."""
        scanner = self._make_scanner_disabled()
        result = await scanner._fetch_cneos_fireballs()
        assert result == []

    @pytest.mark.asyncio
    async def test_fetch_ams_fireballs_disabled(self):
        """Test AMS fetch when disabled."""
        scanner = self._make_scanner_disabled()
        result = await scanner._fetch_ams_fireballs()
        assert result == []

    @pytest.mark.asyncio
    async def test_fetch_neo_approaches_disabled(self):
        """Test NEO fetch when disabled."""
        scanner = self._make_scanner_disabled()
        result = await scanner._fetch_neo_approaches()
        assert result == []

    @pytest.mark.asyncio
    async def test_start_stop(self):
        """Test start and stop lifecycle."""
        config = ScanConfig(
            cneos_fireballs=False,
            cneos_neo=False,
            ams_fireballs=False,
            scan_interval_seconds=86400,  # Long interval to prevent loop
        )
        scanner = HourlyScanner(config=config)

        await scanner.start()
        assert scanner._running is True
        assert scanner._scan_task is not None

        await scanner.stop()
        assert scanner._running is False
        assert scanner._scan_task is None

    @pytest.mark.asyncio
    async def test_callback_error_handled(self):
        """Test that callback errors don't crash the scanner."""
        async def bad_callback(report):
            raise RuntimeError("callback error")

        config = ScanConfig(
            cneos_fireballs=False,
            cneos_neo=False,
            ams_fireballs=False,
        )
        scanner = HourlyScanner(config=config, report_callback=bad_callback)

        # Should not raise
        report = await scanner.scan_now()
        assert report is not None

    @pytest.mark.asyncio
    async def test_multiple_scans_increment_count(self):
        """Test scan counter increments."""
        config = ScanConfig(
            cneos_fireballs=False,
            cneos_neo=False,
            ams_fireballs=False,
        )
        scanner = HourlyScanner(config=config)

        await scanner.scan_now()
        await scanner.scan_now()
        await scanner.scan_now()

        assert scanner._scan_count == 3

    @pytest.mark.asyncio
    async def test_get_status_after_scan(self):
        """Test status report after scanning."""
        config = ScanConfig(
            cneos_fireballs=False,
            cneos_neo=False,
            ams_fireballs=False,
        )
        scanner = HourlyScanner(config=config)
        await scanner.scan_now()

        status = scanner.get_status()
        assert "scans-completed: 1" in status
        assert "last-scan:" in status
        assert "last-events:" in status

    def _make_scanner_disabled(self) -> HourlyScanner:
        """Create a scanner with all sources disabled."""
        config = ScanConfig(
            cneos_fireballs=False,
            cneos_neo=False,
            ams_fireballs=False,
        )
        return HourlyScanner(config=config)


class TestScannerStateManagement:
    """Test state persistence."""

    def test_state_file_not_set(self):
        """Test that state operations are no-ops without state file."""
        scanner = HourlyScanner()
        # Should not raise
        scanner._save_state()
        scanner._load_state()

    def test_state_roundtrip(self, tmp_path):
        """Test save and load state."""
        state_file = str(tmp_path / "scanner_state.json")
        config = ScanConfig(state_file=state_file)

        # Create scanner, modify state, save
        scanner = HourlyScanner(config=config)
        scanner._scan_count = 42
        scanner._known_event_ids = {"event1", "event2"}
        scanner._save_state()

        # Load into new scanner
        scanner2 = HourlyScanner(config=config)
        assert scanner2._scan_count == 42
        assert "event1" in scanner2._known_event_ids
        assert "event2" in scanner2._known_event_ids


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
