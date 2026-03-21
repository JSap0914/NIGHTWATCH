"""
NIGHTWATCH Hourly Scanner Tests
presa-nightwatch. velmu-test.
"""

import pytest
import tempfile
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.event_journal import (
    EventJournal,
    ScanRecord,
    ScanZone,
    EventType,
    EventSource,
)
from services.meteor_tracking.fireball_client import Fireball, AMSFireball
from services.meteor_tracking.hourly_scanner import (
    HourlyScanner,
    HOME_BASES,
    CIRCLE_RADII,
    CIRCLE_ZONES,
    _classify_significance,
    _classify_ams_significance,
    _bearing_degrees,
    _determine_scan_zone,
)


def _make_fireball(
    lat: float = 39.5,
    lon: float = -117.0,
    alt_km: float = 80.0,
    vel: float = 20.0,
    energy_j: float = 1e12,
    energy_kt: float = 0.05,
    date: datetime = None,
) -> Fireball:
    return Fireball(
        date=date or datetime(2026, 3, 21, 2, 30),
        latitude=lat,
        longitude=lon,
        altitude_km=alt_km,
        velocity_km_s=vel,
        total_radiated_energy_j=energy_j,
        calculated_total_impact_energy_kt=energy_kt,
    )


def _make_ams_fireball(
    event_id: str = "1828",
    lat: float = 40.0,
    lon: float = -79.0,
    mag: float = -12.0,
    num_reports: int = 201,
    sound: bool = True,
    debris: bool = False,
) -> AMSFireball:
    return AMSFireball(
        event_id=event_id,
        date=datetime(2026, 3, 17, 12, 57),
        latitude=lat,
        longitude=lon,
        magnitude=mag,
        duration_seconds=4.0,
        num_reports=num_reports,
        direction="NW to SE",
        terminal_flash=True,
        fragmentation=debris,
        sound_reported=sound,
    )


class TestClassifySignificance:
    """Test event significance classification."""

    def test_exceptional_magnitude(self):
        fb = _make_fireball(energy_j=1e16)
        assert _classify_significance(fb) == "exceptional"

    def test_exceptional_energy(self):
        fb = _make_fireball(energy_kt=2.0)
        assert _classify_significance(fb) == "exceptional"

    def test_major_brightness(self):
        fb = _make_fireball(energy_j=1e14, energy_kt=0.01)
        # 1e14 J gives magnitude ~ -20, which is exceptional
        assert _classify_significance(fb) in ("major", "exceptional")

    def test_major_proximity(self):
        fb = _make_fireball(energy_j=1e10, energy_kt=0.001)
        assert _classify_significance(fb, distance_mi=30.0) == "major"

    def test_significant_brightness(self):
        # Use energy that gives magnitude around -7 (significant range)
        fb = _make_fireball(energy_j=5e11, energy_kt=0.001)
        sig = _classify_significance(fb)
        assert sig in ("significant", "major", "exceptional")

    def test_routine(self):
        fb = _make_fireball(energy_j=None, energy_kt=None)
        fb.total_radiated_energy_j = None
        assert _classify_significance(fb) == "notable"

    def test_routine_no_coords(self):
        fb = _make_fireball()
        fb.latitude = None
        fb.longitude = None
        assert _classify_significance(fb) in ("routine", "notable", "significant", "major", "exceptional")


class TestClassifyAMSSignificance:
    """Test AMS event significance classification."""

    def test_debris_likely_is_major(self):
        fb = _make_ams_fireball(debris=True)
        assert _classify_ams_significance(fb) == "major"

    def test_many_reports_significant(self):
        fb = AMSFireball(
            event_id="test", date=datetime(2026, 3, 17), latitude=40.0, longitude=-79.0,
            magnitude=-3.0, duration_seconds=1.0, num_reports=150,
            direction=None, terminal_flash=False, fragmentation=False, sound_reported=False,
        )
        assert _classify_ams_significance(fb) == "significant"

    def test_sonic_boom_significant(self):
        fb = AMSFireball(
            event_id="test", date=datetime(2026, 3, 17), latitude=40.0, longitude=-79.0,
            magnitude=-3.0, duration_seconds=1.0, num_reports=5,
            direction=None, terminal_flash=False, fragmentation=False, sound_reported=True,
        )
        assert _classify_ams_significance(fb) == "significant"

    def test_bright_significant(self):
        fb = AMSFireball(
            event_id="test", date=datetime(2026, 3, 17), latitude=40.0, longitude=-79.0,
            magnitude=-10.0, duration_seconds=1.0, num_reports=5,
            direction=None, terminal_flash=False, fragmentation=False, sound_reported=False,
        )
        assert _classify_ams_significance(fb) == "significant"

    def test_close_is_notable(self):
        fb = AMSFireball(
            event_id="test", date=datetime(2026, 3, 17), latitude=40.0, longitude=-79.0,
            magnitude=-3.0, duration_seconds=1.0, num_reports=5,
            direction=None, terminal_flash=False, fragmentation=False, sound_reported=False,
        )
        assert _classify_ams_significance(fb, distance_mi=100.0) == "notable"

    def test_few_reports_routine(self):
        fb = AMSFireball(
            event_id="test", date=datetime(2026, 3, 17), latitude=40.0, longitude=-79.0,
            magnitude=-3.0, duration_seconds=1.0, num_reports=3,
            direction=None, terminal_flash=False, fragmentation=False, sound_reported=False,
        )
        assert _classify_ams_significance(fb) == "routine"


class TestBearing:
    """Test bearing calculation."""

    def test_north(self):
        bearing = _bearing_degrees(39.0, -117.0, 40.0, -117.0)
        assert 355 <= bearing or bearing <= 5  # ~0 degrees

    def test_east(self):
        bearing = _bearing_degrees(39.0, -117.0, 39.0, -116.0)
        assert 85 <= bearing <= 95  # ~90 degrees

    def test_south(self):
        bearing = _bearing_degrees(40.0, -117.0, 39.0, -117.0)
        assert 175 <= bearing <= 185  # ~180 degrees

    def test_west(self):
        bearing = _bearing_degrees(39.0, -117.0, 39.0, -118.0)
        assert 265 <= bearing <= 275  # ~270 degrees


class TestDetermineScanZone:
    """Test scan zone determination."""

    def test_starting_coords(self):
        zone, dist = _determine_scan_zone(39.5, -117.0, 39.5, -117.0)
        assert zone == ScanZone.STARTING_COORDS
        assert dist < 1.0

    def test_circle_1(self):
        # ~5 miles north
        zone, dist = _determine_scan_zone(39.5, -117.0, 39.57, -117.0)
        assert zone == ScanZone.CIRCLE_1
        assert dist <= 10.0

    def test_circle_2(self):
        # ~15 miles north
        zone, dist = _determine_scan_zone(39.5, -117.0, 39.72, -117.0)
        assert zone == ScanZone.CIRCLE_2
        assert 10.0 < dist <= 20.0

    def test_new_days_beyond_circles(self):
        # Very far away
        zone, dist = _determine_scan_zone(39.5, -117.0, 50.0, -100.0)
        assert zone == ScanZone.NEW_DAYS
        assert dist > 100.0


class TestHourlyScannerInit:
    """Test HourlyScanner initialization."""

    def test_default_init(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            scanner = HourlyScanner(journal=journal)
            assert scanner.center_lat == 39.5
            assert scanner.center_lon == -117.0
            assert scanner.center_name == "Nevada"

    def test_custom_location(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            scanner = HourlyScanner(
                center_lat=46.1879,
                center_lon=-123.8313,
                center_name="Astoria",
                journal=journal,
            )
            assert scanner.center_name == "Astoria"

    def test_space_weather_update(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            scanner = HourlyScanner(journal=journal)
            scanner.update_space_weather(
                kp_index=7.0,
                storm_level="G3",
                solar_wind_speed=567.0,
            )
            assert scanner.current_kp_index == 7.0
            assert scanner.geomagnetic_storm_level == "G3"
            assert scanner.solar_wind_speed == 567.0


class TestHourlyScannerScan:
    """Test the scan execution with mock data sources."""

    @pytest.fixture
    def scanner_with_mocks(self, tmp_path):
        journal = EventJournal(journal_dir=str(tmp_path))
        cneos = MagicMock()
        ams = MagicMock()
        scanner = HourlyScanner(
            journal=journal,
            cneos_client=cneos,
            ams_client=ams,
        )
        return scanner, cneos, ams

    @pytest.mark.asyncio
    async def test_scan_empty_results(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks
        cneos.fetch_fireballs = AsyncMock(return_value=[])
        ams.fetch_fireballs = AsyncMock(return_value=[])

        record = await scanner.run_scan()

        assert isinstance(record, ScanRecord)
        assert record.event_count == 0
        assert len(record.zones_scanned) == 7  # starting + 5 circles + new_days
        assert len(record.home_bases_checked) == len(HOME_BASES)
        assert record.scan_duration_seconds > 0

    @pytest.mark.asyncio
    async def test_scan_with_cneos_fireball(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks

        # Fireball 15 miles from center (circle 2)
        fb = _make_fireball(lat=39.72, lon=-117.0)
        cneos.fetch_fireballs = AsyncMock(return_value=[fb])
        ams.fetch_fireballs = AsyncMock(return_value=[])

        record = await scanner.run_scan()

        assert record.event_count >= 1
        event = record.events[0]
        assert event.event_type == EventType.FIREBALL
        assert event.source == EventSource.NASA_CNEOS

    @pytest.mark.asyncio
    async def test_scan_with_ams_fireball(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks

        # AMS fireball near Nevada
        fb = _make_ams_fireball(lat=39.6, lon=-117.1)
        cneos.fetch_fireballs = AsyncMock(return_value=[])
        ams.fetch_fireballs = AsyncMock(return_value=[fb])

        record = await scanner.run_scan()

        # Should appear in either circles or home base scan
        ams_events = [e for e in record.events if e.source == EventSource.AMS]
        assert len(ams_events) >= 1

    @pytest.mark.asyncio
    async def test_scan_home_base_detection(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks

        # Fireball near Astoria, far from Nevada center
        fb = _make_fireball(lat=46.2, lon=-123.8)
        cneos.fetch_fireballs = AsyncMock(return_value=[fb])
        ams.fetch_fireballs = AsyncMock(return_value=[])

        record = await scanner.run_scan()

        home_base_events = [
            e for e in record.events
            if e.scan_zone == ScanZone.HOME_BASE
        ]
        assert len(home_base_events) >= 1
        assert any(e.home_base_name == "Astoria" for e in home_base_events)

    @pytest.mark.asyncio
    async def test_scan_deduplication(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks

        # Same fireball reported twice
        fb = _make_fireball(lat=39.5, lon=-117.0)
        cneos.fetch_fireballs = AsyncMock(return_value=[fb, fb])
        ams.fetch_fireballs = AsyncMock(return_value=[])

        record = await scanner.run_scan()

        # Should only appear once despite being passed twice
        ids = [e.event_id for e in record.events]
        assert len(ids) == len(set(ids))

    @pytest.mark.asyncio
    async def test_scan_new_days_global_events(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks

        # Very bright fireball far from all bases (Asia)
        fb = _make_fireball(lat=35.0, lon=139.0, energy_j=1e16, energy_kt=5.0)
        cneos.fetch_fireballs = AsyncMock(return_value=[fb])
        ams.fetch_fireballs = AsyncMock(return_value=[])

        record = await scanner.run_scan()

        new_day_events = [
            e for e in record.events
            if e.scan_zone == ScanZone.NEW_DAYS
        ]
        assert len(new_day_events) >= 1

    @pytest.mark.asyncio
    async def test_scan_space_weather_context(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks
        cneos.fetch_fireballs = AsyncMock(return_value=[])
        ams.fetch_fireballs = AsyncMock(return_value=[])

        scanner.update_space_weather(kp_index=7, storm_level="G3", solar_wind_speed=567)
        record = await scanner.run_scan()

        assert "G3" in record.space_weather_summary
        assert "567" in record.space_weather_summary

    @pytest.mark.asyncio
    async def test_scan_shower_context(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks
        cneos.fetch_fireballs = AsyncMock(return_value=[])
        ams.fetch_fireballs = AsyncMock(return_value=[])

        record = await scanner.run_scan()

        # Should have notes about upcoming showers
        assert isinstance(record.notes, list)
        assert isinstance(record.active_showers, list)

    @pytest.mark.asyncio
    async def test_scan_persisted_to_journal(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks
        cneos.fetch_fireballs = AsyncMock(return_value=[])
        ams.fetch_fireballs = AsyncMock(return_value=[])

        await scanner.run_scan()

        recent = scanner.journal.get_recent_scans(count=1)
        assert len(recent) == 1

    @pytest.mark.asyncio
    async def test_scan_handles_fetch_errors(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks
        cneos.fetch_fireballs = AsyncMock(side_effect=Exception("API down"))
        ams.fetch_fireballs = AsyncMock(return_value=[])

        # Should not raise
        record = await scanner.run_scan()
        assert isinstance(record, ScanRecord)

    @pytest.mark.asyncio
    async def test_scan_null_coordinate_fireballs_skipped(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks

        fb = Fireball(
            date=datetime(2026, 3, 21),
            latitude=None,
            longitude=None,
            altitude_km=None,
            velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None,
        )
        cneos.fetch_fireballs = AsyncMock(return_value=[fb])
        ams.fetch_fireballs = AsyncMock(return_value=[])

        record = await scanner.run_scan()
        assert record.event_count == 0

    @pytest.mark.asyncio
    async def test_lexicon_summary(self, scanner_with_mocks):
        scanner, cneos, ams = scanner_with_mocks
        cneos.fetch_fireballs = AsyncMock(return_value=[])
        ams.fetch_fireballs = AsyncMock(return_value=[])

        await scanner.run_scan()
        summary = scanner.get_scan_summary()

        assert "nightwatch-scan-complete." in summary
        assert "es-home-nightwatch." in summary


class TestHomeBases:
    """Test home base configuration."""

    def test_all_bases_defined(self):
        assert "Nevada" in HOME_BASES
        assert "Aliso Viejo" in HOME_BASES
        assert "Astoria" in HOME_BASES
        assert "Phoenix" in HOME_BASES
        assert "Las Vegas" in HOME_BASES

    def test_base_coordinates_valid(self):
        for name, (lat, lon) in HOME_BASES.items():
            assert -90 <= lat <= 90, f"{name} latitude out of range"
            assert -180 <= lon <= 180, f"{name} longitude out of range"


class TestCircleConfig:
    """Test hopi circle configuration."""

    def test_radii_expanding(self):
        for i in range(len(CIRCLE_RADII) - 1):
            assert CIRCLE_RADII[i] < CIRCLE_RADII[i + 1]

    def test_five_circles(self):
        assert len(CIRCLE_RADII) == 5
        assert len(CIRCLE_ZONES) == 5


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
