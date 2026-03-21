"""
NIGHTWATCH Event Log Tests
presa-nightwatch. velmu-test.
"""

import json
import pytest
import tempfile
from datetime import datetime, date, timedelta
from pathlib import Path

from services.meteor_tracking.event_log import (
    EventEntry,
    HopiCircleStatus,
    HomeBaseStatus,
    HourlyReport,
    EventLog,
    create_hourly_report,
)


class TestEventEntry:
    """Test EventEntry dataclass."""

    def test_create_fireball_entry(self):
        entry = EventEntry(
            event_type="fireball",
            event_id="20260317125700_41.5_-82.2",
            timestamp="2026-03-17T12:57:00",
            source="CNEOS",
            summary="Fireball at 41.5N 82.2W, mag ~-12",
            coordinates="41.5,-82.2",
            magnitude=-12.0,
            risk_level="ELEVATED",
        )
        assert entry.event_type == "fireball"
        assert entry.source == "CNEOS"
        assert entry.magnitude == -12.0

    def test_create_neo_entry(self):
        entry = EventEntry(
            event_type="neo",
            event_id="2026 FS_2026-03-21",
            timestamp="2026-03-21",
            source="CAD",
            summary="neo-pass: 2026 FS at 2.1 LD",
            distance_info="2.1 LD (503000 mi)",
            risk_level="NOMINAL",
        )
        assert entry.event_type == "neo"
        assert entry.risk_level == "NOMINAL"


class TestHopiCircleStatus:
    """Test HopiCircleStatus."""

    def test_create(self):
        circle = HopiCircleStatus(
            circle_number=1,
            radius_miles=10.0,
            center_lat=39.5,
            center_lon=-117.0,
        )
        assert circle.events_found == 0
        assert circle.event_ids == []

    def test_with_events(self):
        circle = HopiCircleStatus(
            circle_number=1,
            radius_miles=10.0,
            center_lat=39.5,
            center_lon=-117.0,
            events_found=2,
            event_ids=["fb_001", "fb_002"],
        )
        assert circle.events_found == 2
        assert len(circle.event_ids) == 2


class TestHomeBaseStatus:
    """Test HomeBaseStatus."""

    def test_create(self):
        base = HomeBaseStatus(
            name="Nevada",
            latitude=39.5,
            longitude=-117.0,
        )
        assert base.events_nearby == 0
        assert base.nearest_event_distance_mi is None

    def test_with_nearby_event(self):
        base = HomeBaseStatus(
            name="Astoria",
            latitude=46.1879,
            longitude=-123.8313,
            events_nearby=1,
            nearest_event_distance_mi=195.5,
            event_ids=["vancouver_bolide"],
        )
        assert base.events_nearby == 1
        assert base.nearest_event_distance_mi == pytest.approx(195.5)


class TestCreateHourlyReport:
    """Test the create_hourly_report factory function."""

    def test_default_report(self):
        report = create_hourly_report()
        assert report.observer_lat == 39.5
        assert report.observer_lon == -117.0
        assert report.observer_name == "Nevada"
        assert len(report.hopi_circles) == 5
        assert len(report.home_bases) == 5

    def test_hopi_circles_radii(self):
        report = create_hourly_report()
        radii = [c.radius_miles for c in report.hopi_circles]
        assert radii == [10, 20, 40, 80, 100]

    def test_hopi_circles_priority(self):
        report = create_hourly_report()
        for i, circle in enumerate(report.hopi_circles):
            assert circle.circle_number == i + 1

    def test_home_bases(self):
        report = create_hourly_report()
        names = [b.name for b in report.home_bases]
        assert "Nevada" in names
        assert "Aliso Viejo" in names
        assert "Astoria" in names
        assert "Phoenix" in names
        assert "Las Vegas" in names

    def test_custom_observer(self):
        report = create_hourly_report(
            observer_lat=33.5676,
            observer_lon=-117.7256,
            observer_name="Aliso Viejo",
        )
        assert report.observer_lat == 33.5676
        assert report.observer_name == "Aliso Viejo"

    def test_report_id_format(self):
        report = create_hourly_report()
        # Should be YYYYMMDD_HHMMSS
        assert len(report.report_id) == 15
        assert "_" in report.report_id


class TestHourlyReport:
    """Test HourlyReport serialization and reporting."""

    def _make_report(self):
        report = create_hourly_report()
        report.events.append(EventEntry(
            event_type="fireball",
            event_id="test_fb_001",
            timestamp="2026-03-17T12:57:00",
            source="CNEOS",
            summary="Test fireball at 41.5N 82.2W",
            coordinates="41.5,-82.2",
            magnitude=-12.0,
            risk_level="ELEVATED",
        ))
        report.events.append(EventEntry(
            event_type="neo",
            event_id="2026 FS_2026-03-21",
            timestamp="2026-03-21",
            source="CAD",
            summary="neo-pass: 2026 FS at 2.1 LD",
            risk_level="NOMINAL",
        ))
        report.fireballs_found = 1
        report.neos_tracked = 1
        report.next_shower = "Lyrids (2026-04-21)"
        return report

    def test_to_dict(self):
        report = self._make_report()
        d = report.to_dict()
        assert d["observer"]["latitude"] == 39.5
        assert len(d["events"]) == 2
        assert d["summary"]["fireballs"] == 1
        assert d["summary"]["neos"] == 1

    def test_to_dict_roundtrip_json(self):
        report = self._make_report()
        d = report.to_dict()
        json_str = json.dumps(d, default=str)
        parsed = json.loads(json_str)
        assert parsed["observer"]["name"] == "Nevada"
        assert len(parsed["hopi_circles"]) == 5

    def test_to_lexicon_report(self):
        report = self._make_report()
        lexicon = report.to_lexicon_report()
        assert "nightwatch-report." in lexicon
        assert "varek:" in lexicon
        assert "presa-from:" in lexicon
        assert "hopi-circle-1" in lexicon
        assert "hopi-circle-5" in lexicon
        assert "home-nevada:" in lexicon
        assert "home-astoria:" in lexicon
        assert "events-total:" in lexicon
        assert "es-home-nightwatch." in lexicon

    def test_to_lexicon_report_no_events(self):
        report = create_hourly_report()
        lexicon = report.to_lexicon_report()
        assert "events-total: ne (none)" in lexicon

    def test_to_lexicon_report_with_shower(self):
        report = self._make_report()
        lexicon = report.to_lexicon_report()
        assert "next-shower: Lyrids" in lexicon


class TestEventLog:
    """Test EventLog persistence."""

    def test_save_and_load_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log = EventLog(base_dir=tmpdir)
            report = create_hourly_report()
            report.events.append(EventEntry(
                event_type="fireball",
                event_id="test_001",
                timestamp="2026-03-17T12:57:00",
                source="CNEOS",
                summary="Test fireball",
            ))
            report.fireballs_found = 1

            filepath = log.save_report(report)
            assert filepath.exists()

            loaded = log.load_report(filepath)
            assert loaded is not None
            assert loaded.report_id == report.report_id
            assert loaded.observer_lat == report.observer_lat
            assert len(loaded.events) == 1
            assert loaded.events[0].event_id == "test_001"
            assert loaded.fireballs_found == 1

    def test_save_creates_date_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log = EventLog(base_dir=tmpdir)
            report = create_hourly_report()

            filepath = log.save_report(report)
            assert filepath.parent.exists()
            # Directory should be named with today's date
            today_str = datetime.utcnow().strftime("%Y-%m-%d")
            assert today_str in str(filepath.parent)

    def test_get_reports_for_date_empty(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log = EventLog(base_dir=tmpdir)
            reports = log.get_reports_for_date(date(2026, 1, 1))
            assert reports == []

    def test_get_reports_for_date_with_data(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log = EventLog(base_dir=tmpdir)

            # Save two reports
            r1 = create_hourly_report()
            r2 = create_hourly_report()
            log.save_report(r1)
            log.save_report(r2)

            reports = log.get_today_reports()
            # Both should be loadable (they might have same timestamp)
            assert len(reports) >= 1

    def test_load_nonexistent_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log = EventLog(base_dir=tmpdir)
            result = log.load_report(Path(tmpdir) / "nonexistent.json")
            assert result is None

    def test_load_corrupt_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log = EventLog(base_dir=tmpdir)
            bad_file = Path(tmpdir) / "bad.json"
            bad_file.write_text("not valid json{{{")
            result = log.load_report(bad_file)
            assert result is None

    def test_hopi_circles_roundtrip(self):
        """Test that hopi circle data survives save/load."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log = EventLog(base_dir=tmpdir)
            report = create_hourly_report()
            report.hopi_circles[0].events_found = 2
            report.hopi_circles[0].event_ids = ["fb_001", "fb_002"]

            filepath = log.save_report(report)
            loaded = log.load_report(filepath)

            assert loaded.hopi_circles[0].events_found == 2
            assert loaded.hopi_circles[0].event_ids == ["fb_001", "fb_002"]

    def test_home_bases_roundtrip(self):
        """Test that home base data survives save/load."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log = EventLog(base_dir=tmpdir)
            report = create_hourly_report()

            # Simulate Astoria base having a nearby event
            astoria = next(b for b in report.home_bases if b.name == "Astoria")
            astoria.events_nearby = 1
            astoria.nearest_event_distance_mi = 195.5
            astoria.event_ids = ["vancouver_bolide"]

            filepath = log.save_report(report)
            loaded = log.load_report(filepath)

            loaded_astoria = next(b for b in loaded.home_bases if b.name == "Astoria")
            assert loaded_astoria.events_nearby == 1
            assert loaded_astoria.nearest_event_distance_mi == pytest.approx(195.5)

    def test_default_base_dir(self):
        """Test default base directory path."""
        log = EventLog()
        assert "nightwatch" in str(log.base_dir).lower()
        assert "event_logs" in str(log.base_dir)


class TestEventLogIntegration:
    """Integration tests for the event log system."""

    def test_full_report_cycle(self):
        """Test creating, populating, saving, and loading a complete report."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log = EventLog(base_dir=tmpdir)

            # Create report
            report = create_hourly_report()

            # Add a fireball event
            report.events.append(EventEntry(
                event_type="fireball",
                event_id="cleveland_meteor",
                timestamp="2026-03-17T12:57:00",
                source="CNEOS",
                summary="7-ton fireball over Cleveland, 250 tons TNT",
                coordinates="41.5,-82.2",
                magnitude=-16.0,
                risk_level="ELEVATED",
            ))

            # Add NEO approach
            report.events.append(EventEntry(
                event_type="neo",
                event_id="2026 FS_2026-03-21",
                timestamp="2026-03-21",
                source="CAD",
                summary="neo-pass: 2026 FS at 2.1 LD",
                distance_info="2.1 LD",
                risk_level="NOMINAL",
            ))

            # Update summary
            report.fireballs_found = 1
            report.neos_tracked = 1
            report.next_shower = "Lyrids (2026-04-21)"

            # Save
            filepath = log.save_report(report)
            assert filepath.exists()

            # Load and verify
            loaded = log.load_report(filepath)
            assert loaded.fireballs_found == 1
            assert loaded.neos_tracked == 1
            assert len(loaded.events) == 2
            assert loaded.events[0].event_id == "cleveland_meteor"
            assert loaded.events[1].event_id == "2026 FS_2026-03-21"

            # Generate lexicon report
            lexicon = loaded.to_lexicon_report()
            assert "nightwatch-report." in lexicon
            assert "next-shower: Lyrids" in lexicon


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
