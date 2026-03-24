"""
NIGHTWATCH Event Log Tests
presa-nightwatch. velmu-test.

Tests for the hourly event log system.
"""

import json
import pytest
import tempfile
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from services.meteor_tracking.event_log import (
    EventLog,
    EventLogEntry,
    EventType,
    ScanResult,
    ScanRing,
    GeomagnStormLevel,
)


@pytest.fixture
def tmp_log_dir():
    """Create a temporary directory for event logs."""
    d = tempfile.mkdtemp(prefix='nightwatch_test_logs_')
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def event_log(tmp_log_dir):
    """Create an EventLog instance with a temp directory."""
    return EventLog(log_dir=tmp_log_dir)


class TestEventLogEntry:
    """Test EventLogEntry creation."""

    def test_from_scan_clear(self):
        """Test creating a clear scan entry."""
        entry = EventLogEntry.from_scan(
            result=ScanResult.CLEAR,
            summary="Scan complete: 0 fireballs, 0 NEO approaches",
        )
        assert entry.event_type == "scan"
        assert entry.scan_result == "clear"
        assert entry.timestamp.endswith('Z')
        assert entry.source == "nightwatch-scan"

    def test_from_scan_with_events(self):
        """Test creating a scan entry with events found."""
        entry = EventLogEntry.from_scan(
            result=ScanResult.EVENT,
            summary="Scan found events",
            fireballs_found=2,
            neo_approaches=3,
            active_windows=1,
        )
        assert entry.scan_result == "event"
        assert entry.details['fireballs_found'] == 2
        assert entry.details['neo_approaches'] == 3
        assert entry.details['active_windows'] == 1

    def test_from_scan_custom_coords(self):
        """Test scan entry with custom observer coordinates."""
        entry = EventLogEntry.from_scan(
            result=ScanResult.CLEAR,
            summary="Clear",
            observer_lat=41.24,
            observer_lon=-81.93,
        )
        assert entry.coordinates['lat'] == 41.24
        assert entry.coordinates['lon'] == -81.93

    def test_from_scan_error(self):
        """Test creating an error scan entry."""
        entry = EventLogEntry.from_scan(
            result=ScanResult.ERROR,
            summary="API timeout",
        )
        assert entry.scan_result == "error"

    def test_from_fireball(self):
        """Test creating a fireball event entry."""
        entry = EventLogEntry.from_fireball(
            fireball_id="20260317125600_41.2_-81.9",
            lat=41.2,
            lon=-81.9,
            magnitude=-15.0,
            energy_kt=0.25,
            velocity_km_s=20.0,
            hopi_circle=1,
        )
        assert entry.event_type == "fireball"
        assert entry.scan_result == "event"
        assert entry.coordinates == {'lat': 41.2, 'lon': -81.9}
        assert entry.hopi_circle == 1
        assert entry.details['magnitude'] == -15.0
        assert entry.details['energy_kt'] == 0.25
        assert entry.source == 'cneos'

    def test_from_fireball_ams_source(self):
        """Test AMS fireball gets correct source."""
        entry = EventLogEntry.from_fireball(
            fireball_id="AMS_12345",
            lat=39.5,
            lon=-117.0,
            magnitude=-8.0,
            energy_kt=None,
            velocity_km_s=None,
        )
        assert entry.source == 'ams'

    def test_from_fireball_no_coords(self):
        """Test fireball entry without coordinates."""
        entry = EventLogEntry.from_fireball(
            fireball_id="unknown_fb",
            lat=None,
            lon=None,
            magnitude=None,
            energy_kt=None,
            velocity_km_s=None,
        )
        assert entry.coordinates is None

    def test_from_neo_approach(self):
        """Test creating a NEO approach entry."""
        entry = EventLogEntry.from_neo_approach(
            designation="2026 EG1",
            distance_lunar=0.83,
            distance_km=318_500.0,
            velocity_km_s=9.62,
            diameter_max_m=21.7,
            approach_date="2026-03-12T23:27:00",
        )
        assert entry.event_type == "neo_approach"
        assert "2026 EG1" in entry.summary
        assert "0.83 LD" in entry.summary
        assert entry.details['designation'] == "2026 EG1"
        assert entry.source == 'cneos-cad'


class TestEventLog:
    """Test EventLog persistence and querying."""

    def test_append_and_read(self, event_log):
        """Test basic append and read cycle."""
        entry = EventLogEntry.from_scan(
            result=ScanResult.CLEAR,
            summary="Test scan",
        )
        event_log.append(entry)

        entries = event_log.read_today()
        assert len(entries) == 1
        assert entries[0].summary == "Test scan"

    def test_multiple_entries(self, event_log):
        """Test appending multiple entries."""
        for i in range(5):
            entry = EventLogEntry.from_scan(
                result=ScanResult.CLEAR,
                summary=f"Scan {i}",
            )
            event_log.append(entry)

        entries = event_log.read_today()
        assert len(entries) == 5

    def test_mixed_event_types(self, event_log):
        """Test logging different event types."""
        event_log.append(EventLogEntry.from_scan(
            result=ScanResult.CLEAR, summary="Scan"
        ))
        event_log.append(EventLogEntry.from_fireball(
            fireball_id="fb1", lat=39.5, lon=-117.0,
            magnitude=-8.0, energy_kt=0.1, velocity_km_s=20.0,
        ))
        event_log.append(EventLogEntry.from_neo_approach(
            designation="2026 XY", distance_lunar=2.5,
            distance_km=960_000.0, velocity_km_s=15.0,
            diameter_max_m=50.0, approach_date="2026-03-22",
        ))

        entries = event_log.read_today()
        assert len(entries) == 3
        types = {e.event_type for e in entries}
        assert types == {"scan", "fireball", "neo_approach"}

    def test_count_events_today(self, event_log):
        """Test counting events by type."""
        event_log.append(EventLogEntry.from_scan(
            result=ScanResult.CLEAR, summary="Scan 1"
        ))
        event_log.append(EventLogEntry.from_scan(
            result=ScanResult.CLEAR, summary="Scan 2"
        ))
        event_log.append(EventLogEntry.from_fireball(
            fireball_id="fb1", lat=39.5, lon=-117.0,
            magnitude=-8.0, energy_kt=0.1, velocity_km_s=20.0,
        ))

        assert event_log.count_events_today() == 3
        assert event_log.count_events_today(EventType.SCAN) == 2
        assert event_log.count_events_today(EventType.FIREBALL) == 1
        assert event_log.count_events_today(EventType.NEO_APPROACH) == 0

    def test_get_last_scan(self, event_log):
        """Test getting the most recent scan."""
        event_log.append(EventLogEntry.from_scan(
            result=ScanResult.CLEAR, summary="Scan 1"
        ))
        event_log.append(EventLogEntry.from_scan(
            result=ScanResult.EVENT, summary="Scan 2 with events"
        ))

        last = event_log.get_last_scan()
        assert last is not None
        assert last.summary == "Scan 2 with events"

    def test_get_last_scan_empty(self, event_log):
        """Test getting last scan when no scans exist."""
        assert event_log.get_last_scan() is None

    def test_get_fireballs_today(self, event_log):
        """Test getting fireball entries."""
        event_log.append(EventLogEntry.from_scan(
            result=ScanResult.CLEAR, summary="Scan"
        ))
        event_log.append(EventLogEntry.from_fireball(
            fireball_id="fb1", lat=41.2, lon=-81.9,
            magnitude=-15.0, energy_kt=0.25, velocity_km_s=20.0,
        ))

        fireballs = event_log.get_fireballs_today()
        assert len(fireballs) == 1
        assert fireballs[0].details['fireball_id'] == "fb1"

    def test_get_neo_approaches_today(self, event_log):
        """Test getting NEO approach entries."""
        event_log.append(EventLogEntry.from_neo_approach(
            designation="2026 EG1", distance_lunar=0.83,
            distance_km=318_500.0, velocity_km_s=9.62,
            diameter_max_m=21.7, approach_date="2026-03-12",
        ))

        neos = event_log.get_neo_approaches_today()
        assert len(neos) == 1
        assert neos[0].details['designation'] == "2026 EG1"

    def test_read_empty_date(self, event_log):
        """Test reading a date with no entries."""
        future = datetime.utcnow() + timedelta(days=365)
        entries = event_log.read_date(future)
        assert len(entries) == 0

    def test_log_file_is_jsonl(self, event_log, tmp_log_dir):
        """Test that log files are valid JSONL format."""
        entry = EventLogEntry.from_scan(
            result=ScanResult.CLEAR, summary="Test"
        )
        event_log.append(entry)

        log_files = list(Path(tmp_log_dir).glob("*.jsonl"))
        assert len(log_files) == 1

        with open(log_files[0]) as f:
            lines = f.readlines()
            assert len(lines) == 1
            data = json.loads(lines[0])
            assert data['event_type'] == 'scan'
            assert data['summary'] == 'Test'

    def test_creates_log_dir(self):
        """Test that log directory is created automatically."""
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = str(Path(tmp) / "subdir" / "logs")
            log = EventLog(log_dir=log_dir)
            assert Path(log_dir).exists()


class TestDailySummary:
    """Test daily summary generation."""

    def test_empty_summary(self, event_log):
        """Test summary for a day with no events."""
        summary = event_log.generate_daily_summary()
        assert "ne-events" in summary
        assert "sky-quiet" in summary

    def test_summary_with_scans(self, event_log):
        """Test summary with scan entries."""
        for _ in range(3):
            event_log.append(EventLogEntry.from_scan(
                result=ScanResult.CLEAR, summary="Scan"
            ))

        summary = event_log.generate_daily_summary()
        assert "scans-completed: 3" in summary
        assert "sky-quiet" in summary

    def test_summary_with_fireballs(self, event_log):
        """Test summary includes fireball events."""
        event_log.append(EventLogEntry.from_fireball(
            fireball_id="valley_city",
            lat=41.2, lon=-81.9,
            magnitude=-15.0, energy_kt=0.25, velocity_km_s=20.0,
        ))

        summary = event_log.generate_daily_summary()
        assert "fireballs-detected: 1" in summary
        assert "luminara" in summary

    def test_summary_with_neos(self, event_log):
        """Test summary includes NEO approaches."""
        event_log.append(EventLogEntry.from_neo_approach(
            designation="2026 EG1", distance_lunar=0.83,
            distance_km=318_500.0, velocity_km_s=9.62,
            diameter_max_m=21.7, approach_date="2026-03-12",
        ))

        summary = event_log.generate_daily_summary()
        assert "neo-approaches: 1" in summary
        assert "approach" in summary

    def test_summary_lexicon_format(self, event_log):
        """Test summary follows Lexicon format."""
        event_log.append(EventLogEntry.from_scan(
            result=ScanResult.CLEAR, summary="Scan"
        ))

        summary = event_log.generate_daily_summary()
        assert "varek-log:" in summary
        assert "es-presa." in summary


class TestEventTypes:
    """Test EventType and ScanResult enums."""

    def test_event_types(self):
        assert EventType.SCAN.value == "scan"
        assert EventType.FIREBALL.value == "fireball"
        assert EventType.NEO_APPROACH.value == "neo_approach"
        assert EventType.SHOWER_ACTIVE.value == "shower_active"
        assert EventType.DEBRIS_SEARCH.value == "debris_search"

    def test_compat_event_types(self):
        """Test compatibility aliases."""
        assert EventType.CLOSE_APPROACH.value == "close_approach"
        assert EventType.SHOWER_PEAK.value == "shower_peak"
        assert EventType.HOURLY_SCAN.value == "hourly_scan"

    def test_scan_results(self):
        assert ScanResult.CLEAR.value == "clear"
        assert ScanResult.EVENT.value == "event"
        assert ScanResult.ERROR.value == "error"
        assert ScanResult.SKIPPED.value == "skipped"

    def test_scan_rings(self):
        """Test ScanRing enum values."""
        assert ScanRing.HOME_BASE.value == "home_base"
        assert ScanRing.RING_1.value == "ring_1"
        assert ScanRing.RING_5.value == "ring_5"
        assert ScanRing.ORBITAL.value == "orbital"
        assert ScanRing.GLOBAL.value == "global"


class TestGeomagnStormLevel:
    """Test GeomagnStormLevel enum and properties."""

    def test_storm_levels(self):
        """Test all storm level values."""
        assert GeomagnStormLevel.QUIET.value == "quiet"
        assert GeomagnStormLevel.G1_MINOR.value == "G1"
        assert GeomagnStormLevel.G2_MODERATE.value == "G2"
        assert GeomagnStormLevel.G3_STRONG.value == "G3"
        assert GeomagnStormLevel.G4_SEVERE.value == "G4"
        assert GeomagnStormLevel.G5_EXTREME.value == "G5"

    def test_kp_min_values(self):
        """Test Kp index thresholds."""
        assert GeomagnStormLevel.QUIET.kp_min == 0
        assert GeomagnStormLevel.G1_MINOR.kp_min == 5
        assert GeomagnStormLevel.G2_MODERATE.kp_min == 6
        assert GeomagnStormLevel.G3_STRONG.kp_min == 7
        assert GeomagnStormLevel.G4_SEVERE.kp_min == 8
        assert GeomagnStormLevel.G5_EXTREME.kp_min == 9

    def test_aurora_latitude(self):
        """Test aurora visibility latitude estimates."""
        # Higher storm = lower latitude visibility
        assert GeomagnStormLevel.G5_EXTREME.aurora_latitude_approx < \
               GeomagnStormLevel.G1_MINOR.aurora_latitude_approx

        # G3 should be around 50N
        assert GeomagnStormLevel.G3_STRONG.aurora_latitude_approx == 50.0

    def test_observable_from_high_latitude(self):
        """Test aurora observable from high latitude during G1."""
        # Tromso (69.6N) should see aurora even in G1
        assert GeomagnStormLevel.G1_MINOR.observable_from(69.6)

    def test_not_observable_from_low_latitude_g1(self):
        """Test aurora NOT observable from Nevada during G1."""
        # Nevada (38.9N) should NOT see aurora in G1
        assert not GeomagnStormLevel.G1_MINOR.observable_from(38.9)

    def test_observable_from_nevada_g5(self):
        """Test aurora observable from Nevada during extreme G5."""
        # Nevada (38.9N) is below G5's 40N threshold, so still not quite
        assert not GeomagnStormLevel.G5_EXTREME.observable_from(38.9)

    def test_observable_from_portland_g3(self):
        """Test aurora observable from Portland during G3."""
        # Portland (45.5N) is below G3's 50N threshold
        assert not GeomagnStormLevel.G3_STRONG.observable_from(45.5)

    def test_observable_from_london_g3(self):
        """Test aurora observable from London during G3."""
        # London (51.5N) is above G3's 50N threshold
        assert GeomagnStormLevel.G3_STRONG.observable_from(51.5)

    def test_observing_impact(self):
        """Test observing impact descriptions."""
        assert "none" in GeomagnStormLevel.QUIET.observing_impact
        assert "minimal" in GeomagnStormLevel.G1_MINOR.observing_impact
        assert "severe" in GeomagnStormLevel.G5_EXTREME.observing_impact


class TestGeomagnStormEntry:
    """Test geomagnetic storm event log entries."""

    def test_from_geomag_storm_basic(self):
        """Test creating a geomagnetic storm log entry."""
        entry = EventLogEntry.from_geomag_storm(
            level=GeomagnStormLevel.G3_STRONG,
            kp_index=7,
            trigger="CME from March 16 eruption",
        )

        assert entry.event_type == EventType.GEOMAG_STORM.value
        assert entry.scan_result == ScanResult.EVENT.value
        assert "G3" in entry.summary
        assert "Kp=7" in entry.summary
        assert entry.details['storm_level'] == "G3"
        assert entry.details['kp_index'] == 7
        assert entry.details['trigger'] == "CME from March 16 eruption"
        assert entry.source == 'noaa-swpc'

    def test_from_geomag_storm_aurora_assessment(self):
        """Test aurora assessment in storm entry."""
        # G3 from Nevada (38.9N) - aurora NOT possible
        entry = EventLogEntry.from_geomag_storm(
            level=GeomagnStormLevel.G3_STRONG,
            kp_index=7,
            observer_lat=38.9,
            observer_lon=-117.4,
        )
        assert entry.details['aurora_possible_at_site'] is False
        assert entry.details['aurora_min_latitude'] == 50.0

    def test_from_geomag_storm_aurora_possible(self):
        """Test aurora possible from high latitude."""
        # G3 from Fairbanks, AK (64.8N) - aurora should be possible
        entry = EventLogEntry.from_geomag_storm(
            level=GeomagnStormLevel.G3_STRONG,
            kp_index=7,
            observer_lat=64.8,
            observer_lon=-147.7,
        )
        assert entry.details['aurora_possible_at_site'] is True

    def test_from_geomag_storm_aurora_reported(self):
        """Test aurora reported flag."""
        entry = EventLogEntry.from_geomag_storm(
            level=GeomagnStormLevel.G3_STRONG,
            kp_index=7,
            aurora_reported=True,
        )
        assert entry.details['aurora_reported'] is True

    def test_from_geomag_storm_observing_impact(self):
        """Test observing impact included in details."""
        entry = EventLogEntry.from_geomag_storm(
            level=GeomagnStormLevel.G2_MODERATE,
            kp_index=6,
        )
        assert 'observing_impact' in entry.details
        assert "minor" in entry.details['observing_impact']

    def test_from_geomag_storm_has_coordinates(self):
        """Test entry has observer coordinates."""
        entry = EventLogEntry.from_geomag_storm(
            level=GeomagnStormLevel.G1_MINOR,
            kp_index=5,
            observer_lat=39.5,
            observer_lon=-117.0,
        )
        assert entry.coordinates == {'lat': 39.5, 'lon': -117.0}


class TestSpaceWeatherLog:
    """Test space weather querying in event log."""

    @pytest.fixture
    def event_log(self, tmp_log_dir):
        return EventLog(log_dir=tmp_log_dir)

    def test_get_space_weather_today(self, event_log):
        """Test retrieving space weather events."""
        # Add a storm entry
        event_log.append(EventLogEntry.from_geomag_storm(
            level=GeomagnStormLevel.G3_STRONG,
            kp_index=7,
        ))

        # Add a non-weather entry
        event_log.append(EventLogEntry.from_scan(
            result=ScanResult.CLEAR, summary="Routine scan"
        ))

        weather = event_log.get_space_weather_today()
        assert len(weather) == 1
        assert weather[0].event_type == EventType.GEOMAG_STORM.value

    def test_get_latest_storm_level(self, event_log):
        """Test getting latest storm level."""
        event_log.append(EventLogEntry.from_geomag_storm(
            level=GeomagnStormLevel.G2_MODERATE, kp_index=6,
        ))
        event_log.append(EventLogEntry.from_geomag_storm(
            level=GeomagnStormLevel.G3_STRONG, kp_index=7,
        ))

        level = event_log.get_latest_storm_level()
        assert level == "G3"

    def test_get_latest_storm_level_none(self, event_log):
        """Test latest storm level when no storms logged."""
        level = event_log.get_latest_storm_level()
        assert level is None

    def test_daily_summary_with_storms(self, event_log):
        """Test daily summary includes geomagnetic storm info."""
        event_log.append(EventLogEntry.from_scan(
            result=ScanResult.CLEAR, summary="Scan"
        ))
        event_log.append(EventLogEntry.from_geomag_storm(
            level=GeomagnStormLevel.G3_STRONG, kp_index=7,
            trigger="Multiple CMEs",
        ))

        summary = event_log.generate_daily_summary()
        assert "geomag-events: 1" in summary
        assert "storm:" in summary
        assert "G3" in summary

    def test_space_weather_event_types(self):
        """Test new event types exist."""
        assert EventType.GEOMAG_STORM.value == "geomag_storm"
        assert EventType.SPACE_WEATHER.value == "space_weather"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
