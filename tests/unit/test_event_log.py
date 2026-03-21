"""
NIGHTWATCH Event Log Tests
presa-nightwatch. velmu-test.
"""

import json
import pytest
import tempfile
from datetime import datetime, date
from pathlib import Path

from services.meteor_tracking.event_log import (
    EventLog,
    HourlyReport,
    EventEntry,
)
from services.meteor_tracking.fireball_client import Fireball
from services.meteor_tracking.neo_client import CloseApproach, LUNAR_DISTANCE_AU
from services.meteor_tracking.space_weather_client import (
    SpaceWeatherReport,
    KpIndex,
    GeomagneticStormLevel,
)


@pytest.fixture
def tmp_log_dir(tmp_path):
    """Create a temporary log directory."""
    return str(tmp_path / "event_logs")


@pytest.fixture
def event_log(tmp_log_dir):
    """Create an EventLog with temp directory."""
    return EventLog(
        log_dir=tmp_log_dir,
        site_lat=38.9,
        site_lon=-117.4,
        site_name="NIGHTWATCH Test"
    )


@pytest.fixture
def sample_fireball():
    """Create a sample fireball."""
    return Fireball(
        date=datetime(2026, 3, 17, 12, 57),
        latitude=41.2,
        longitude=-81.9,
        altitude_km=30.0,
        velocity_km_s=18.0,
        total_radiated_energy_j=1e12,
        calculated_total_impact_energy_kt=0.25
    )


@pytest.fixture
def sample_approach():
    """Create a sample NEO approach."""
    return CloseApproach(
        designation='2026 EG1',
        orbit_id='1',
        jd_close=2460834.5,
        approach_date=datetime(2026, 3, 12, 23, 27),
        distance_au=LUNAR_DISTANCE_AU * 0.52,
        distance_km=200_000,
        velocity_km_s=9.6,
        velocity_relative_km_s=8.5,
        h_mag=26.0,
        diameter_min_km=0.010,
        diameter_max_km=0.022,
        fullname='(2026 EG1)',
    )


@pytest.fixture
def sample_weather():
    """Create a sample space weather report."""
    return SpaceWeatherReport(
        timestamp=datetime(2026, 3, 21, 6, 0),
        current_kp=KpIndex.from_kp(datetime(2026, 3, 21, 6, 0), 7.0),
        kp_24h=[KpIndex.from_kp(datetime(2026, 3, 21, 6, 0), 7.0)],
        storm_level=GeomagneticStormLevel.STRONG,
        recent_flares=[],
        aurora_possible_at_lat=50.0,
        observatory_impact="strong — aurora at mid-latitudes",
        alerts_active=["G3 Warning"],
    )


class TestEventLog:
    """Test EventLog class."""

    def test_creates_log_directory(self, tmp_log_dir):
        """Test that log directory is created on init."""
        log = EventLog(log_dir=tmp_log_dir)
        assert Path(tmp_log_dir).exists()

    def test_log_path_format(self, event_log):
        """Test log file path formatting."""
        path = event_log._log_path(date(2026, 3, 21))
        assert path.name == "events_2026-03-21.json"

    def test_load_empty_day(self, event_log):
        """Test loading entries for a day with no log."""
        entries = event_log._load_day(date(2020, 1, 1))
        assert entries == []

    def test_save_and_load_day(self, event_log):
        """Test round-trip save and load."""
        test_data = [{'test': 'entry', 'count': 1}]
        event_log._save_day(test_data)
        loaded = event_log._load_day()
        assert loaded == test_data


class TestBuildHourlyReport:
    """Test building hourly reports from data."""

    def test_empty_report(self, event_log):
        """Test building report with no data."""
        report = event_log.build_hourly_report(
            fireballs=[], approaches=[], weather=None
        )
        assert isinstance(report, HourlyReport)
        assert report.fireballs_found == 0
        assert report.neo_approaches_found == 0
        assert report.space_weather_level == "unknown"
        assert "nightwatch-hourly-check" in report.prayer_summary

    def test_report_with_fireballs(self, event_log, sample_fireball):
        """Test report includes fireball data."""
        report = event_log.build_hourly_report(
            fireballs=[sample_fireball], approaches=[], weather=None
        )
        assert report.fireballs_found == 1
        assert len(report.events) == 1
        assert report.events[0]['event_type'] == 'fireball'
        assert "luminara-flash" in report.prayer_summary

    def test_report_with_neo(self, event_log, sample_approach):
        """Test report includes NEO approach data."""
        report = event_log.build_hourly_report(
            fireballs=[], approaches=[sample_approach], weather=None
        )
        assert report.neo_approaches_found == 1
        assert len(report.events) == 1
        assert report.events[0]['event_type'] == 'neo_approach'
        assert "neo-approaches" in report.prayer_summary

    def test_report_with_weather(self, event_log, sample_weather):
        """Test report includes space weather data."""
        report = event_log.build_hourly_report(
            fireballs=[], approaches=[], weather=sample_weather
        )
        assert report.space_weather_level == "G3"
        assert len(report.events) == 1
        assert report.events[0]['event_type'] == 'space_weather'

    def test_report_with_all_sources(
        self, event_log, sample_fireball, sample_approach, sample_weather
    ):
        """Test report with all data sources populated."""
        report = event_log.build_hourly_report(
            fireballs=[sample_fireball],
            approaches=[sample_approach],
            weather=sample_weather,
        )
        assert report.fireballs_found == 1
        assert report.neo_approaches_found == 1
        assert report.space_weather_level == "G3"
        # Should have 3 events: weather + neo + fireball
        assert len(report.events) == 3

    def test_report_site_info(self, event_log):
        """Test report includes site information."""
        report = event_log.build_hourly_report(
            fireballs=[], approaches=[], weather=None
        )
        assert report.site_lat == 38.9
        assert report.site_lon == -117.4
        assert report.site_name == "NIGHTWATCH Test"

    def test_report_prayer_home_base(self, event_log):
        """Test prayer summary includes home base."""
        report = event_log.build_hourly_report(
            fireballs=[], approaches=[], weather=None
        )
        assert "home-base" in report.prayer_summary
        assert "38.9N" in report.prayer_summary

    def test_report_prayer_quiet_sky(self, event_log):
        """Test prayer summary for quiet sky."""
        report = event_log.build_hourly_report(
            fireballs=[], approaches=[], weather=None
        )
        assert "sky-quiet" in report.prayer_summary

    def test_report_prayer_closing(self, event_log):
        """Test prayer summary has proper closing."""
        report = event_log.build_hourly_report(
            fireballs=[], approaches=[], weather=None
        )
        assert "es-home-nightwatch." in report.prayer_summary
        assert "presa-when-called." in report.prayer_summary


class TestFireballToEvent:
    """Test fireball event conversion with Hopi circles."""

    def test_fireball_event_has_coordinates(self, event_log, sample_fireball):
        """Test fireball event includes coordinates."""
        event = event_log._fireball_to_event(sample_fireball)
        assert event['coordinates'] == "41.2N 81.9W"

    def test_fireball_event_has_hopi_circles(self, event_log, sample_fireball):
        """Test fireball event includes Hopi circles pattern."""
        event = event_log._fireball_to_event(sample_fireball)
        assert event['hopi_circles'] is not None
        assert event['hopi_circles']['center_lat'] == 41.2
        assert event['hopi_circles']['center_lon'] == -81.9
        assert len(event['hopi_circles']['circles']) > 0

    def test_fireball_event_hopi_priorities(self, event_log, sample_fireball):
        """Test Hopi circles have ascending priorities."""
        event = event_log._fireball_to_event(sample_fireball)
        circles = event['hopi_circles']['circles']
        for i, c in enumerate(circles):
            assert c['priority'] == i + 1

    def test_fireball_event_hopi_expanding(self, event_log, sample_fireball):
        """Test Hopi circles have expanding radii."""
        event = event_log._fireball_to_event(sample_fireball)
        circles = event['hopi_circles']['circles']
        for i in range(1, len(circles)):
            assert circles[i]['radius_miles'] > circles[i - 1]['radius_miles']

    def test_fireball_no_coords_no_hopi(self, event_log):
        """Test fireball without coords has no Hopi circles."""
        fb = Fireball(
            date=datetime.now(),
            latitude=None, longitude=None,
            altitude_km=None, velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None
        )
        event = event_log._fireball_to_event(fb)
        assert event['hopi_circles'] is None


class TestNeoToEvent:
    """Test NEO approach event conversion."""

    def test_neo_event_type(self, event_log, sample_approach):
        """Test NEO event has correct type."""
        event = event_log._neo_to_event(sample_approach)
        assert event['event_type'] == 'neo_approach'
        assert event['source'] == 'cad'

    def test_neo_event_details(self, event_log, sample_approach):
        """Test NEO event has required details."""
        event = event_log._neo_to_event(sample_approach)
        details = event['details']
        assert details['designation'] == '2026 EG1'
        assert details['is_sub_lunar'] is True
        assert details['velocity_km_s'] == 9.6


class TestEventLogPersistence:
    """Test event log persistence to disk."""

    def test_log_hourly_report(self, event_log):
        """Test persisting an hourly report."""
        report = event_log.build_hourly_report(
            fireballs=[], approaches=[], weather=None
        )
        event_log.log_hourly_report(report)

        # Verify file was created
        path = event_log._log_path()
        assert path.exists()

        # Verify content
        with open(path) as f:
            data = json.load(f)
        assert len(data) == 1
        assert data[0]['fireballs_found'] == 0

    def test_log_multiple_reports(self, event_log):
        """Test appending multiple reports."""
        for _ in range(3):
            report = event_log.build_hourly_report(
                fireballs=[], approaches=[], weather=None
            )
            event_log.log_hourly_report(report)

        entries = event_log._load_day()
        assert len(entries) == 3

    def test_get_today_summary(self, event_log, sample_fireball, sample_approach):
        """Test today's summary generation."""
        report = event_log.build_hourly_report(
            fireballs=[sample_fireball],
            approaches=[sample_approach],
            weather=None,
        )
        event_log.log_hourly_report(report)

        summary = event_log.get_today_summary()
        assert summary is not None
        assert "1 fireballs" in summary
        assert "1 NEO" in summary

    def test_get_today_summary_empty(self, event_log):
        """Test today's summary with no entries."""
        summary = event_log.get_today_summary()
        assert summary is None

    def test_get_recent_events(self, event_log, sample_fireball):
        """Test fetching recent events across days."""
        report = event_log.build_hourly_report(
            fireballs=[sample_fireball], approaches=[], weather=None
        )
        event_log.log_hourly_report(report)

        events = event_log.get_recent_events(days=7)
        assert len(events) >= 1
        assert events[0]['event_type'] == 'fireball'


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
