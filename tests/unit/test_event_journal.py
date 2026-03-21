"""
NIGHTWATCH Event Journal Tests
presa-nightwatch. velmu-test.
"""

import json
import pytest
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from services.meteor_tracking.event_journal import (
    EventJournal,
    ScanRecord,
    SkyEvent,
    EventType,
    EventSource,
    ScanZone,
)


def _make_event(
    event_id: str = "test_001",
    event_type: EventType = EventType.FIREBALL,
    source: EventSource = EventSource.NASA_CNEOS,
    scan_zone: ScanZone = ScanZone.CIRCLE_1,
    significance: str = "routine",
    lat: float = 39.5,
    lon: float = -117.0,
    description: str = "Test fireball",
) -> SkyEvent:
    return SkyEvent(
        event_id=event_id,
        event_type=event_type,
        source=source,
        timestamp=datetime(2026, 3, 21, 2, 30),
        scan_zone=scan_zone,
        latitude=lat,
        longitude=lon,
        significance=significance,
        description=description,
    )


def _make_scan(
    scan_id: str = "20260321023000",
    events: list = None,
) -> ScanRecord:
    return ScanRecord(
        scan_id=scan_id,
        scan_time=datetime(2026, 3, 21, 2, 30),
        center_lat=39.5,
        center_lon=-117.0,
        center_name="Nevada",
        events=events or [],
        zones_scanned=["starting_coords", "circle_1"],
        home_bases_checked=["Nevada"],
        space_weather_summary="nominal",
    )


class TestSkyEvent:
    """Test SkyEvent dataclass."""

    def test_create_event(self):
        event = _make_event()
        assert event.event_id == "test_001"
        assert event.event_type == EventType.FIREBALL
        assert event.source == EventSource.NASA_CNEOS
        assert event.scan_zone == ScanZone.CIRCLE_1

    def test_serialize_deserialize(self):
        event = _make_event(
            significance="major",
            description="Bright fireball over Nevada",
        )
        event.distance_from_center_mi = 15.3
        event.bearing_from_center_deg = 45.0
        event.details = {"num_reports": 50}

        d = event.to_dict()
        assert d['event_id'] == "test_001"
        assert d['event_type'] == "fireball"
        assert d['source'] == "nasa_cneos"
        assert d['scan_zone'] == "circle_1"
        assert d['significance'] == "major"
        assert d['distance_from_center_mi'] == 15.3
        assert d['details'] == {"num_reports": 50}

        restored = SkyEvent.from_dict(d)
        assert restored.event_id == event.event_id
        assert restored.event_type == event.event_type
        assert restored.source == event.source
        assert restored.significance == "major"
        assert restored.distance_from_center_mi == 15.3

    def test_all_event_types(self):
        for et in EventType:
            event = _make_event(event_type=et)
            d = event.to_dict()
            restored = SkyEvent.from_dict(d)
            assert restored.event_type == et

    def test_all_sources(self):
        for src in EventSource:
            event = _make_event(source=src)
            d = event.to_dict()
            restored = SkyEvent.from_dict(d)
            assert restored.source == src

    def test_all_zones(self):
        for zone in ScanZone:
            event = _make_event(scan_zone=zone)
            d = event.to_dict()
            restored = SkyEvent.from_dict(d)
            assert restored.scan_zone == zone


class TestScanRecord:
    """Test ScanRecord dataclass."""

    def test_create_scan(self):
        scan = _make_scan()
        assert scan.scan_id == "20260321023000"
        assert scan.event_count == 0
        assert not scan.has_significant_events

    def test_event_count(self):
        events = [_make_event(event_id=f"ev_{i}") for i in range(3)]
        scan = _make_scan(events=events)
        assert scan.event_count == 3

    def test_has_significant_events(self):
        events = [
            _make_event(event_id="routine", significance="routine"),
            _make_event(event_id="major", significance="major"),
        ]
        scan = _make_scan(events=events)
        assert scan.has_significant_events

    def test_no_significant_events(self):
        events = [
            _make_event(event_id="r1", significance="routine"),
            _make_event(event_id="r2", significance="notable"),
        ]
        scan = _make_scan(events=events)
        assert not scan.has_significant_events

    def test_serialize_deserialize(self):
        events = [_make_event(event_id="ev_1"), _make_event(event_id="ev_2")]
        scan = _make_scan(events=events)
        scan.notes = ["Test note"]
        scan.active_showers = ["Lyrids"]
        scan.scan_duration_seconds = 2.5

        d = scan.to_dict()
        assert d['scan_id'] == "20260321023000"
        assert len(d['events']) == 2
        assert d['notes'] == ["Test note"]

        restored = ScanRecord.from_dict(d)
        assert restored.scan_id == scan.scan_id
        assert restored.event_count == 2
        assert restored.notes == ["Test note"]
        assert restored.active_showers == ["Lyrids"]
        assert restored.scan_duration_seconds == 2.5

    def test_lexicon_summary_with_events(self):
        events = [_make_event(description="Fireball at 39.5N")]
        scan = _make_scan(events=events)
        scan.space_weather_summary = "G3 storm"
        summary = scan.to_lexicon_summary()

        assert "nightwatch-scan-complete." in summary
        assert "varek:" in summary
        assert "center-wit:" in summary
        assert "events-found: 1" in summary
        assert "space-weather: G3 storm" in summary
        assert "es-home-nightwatch." in summary

    def test_lexicon_summary_quiet(self):
        scan = _make_scan()
        summary = scan.to_lexicon_summary()

        assert "events-found: 0" in summary
        assert "sky-quiet. presa-watching." in summary


class TestEventJournal:
    """Test EventJournal persistence."""

    def test_create_journal(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            assert journal.journal_dir == Path(tmpdir)

    def test_record_and_retrieve_scan(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            events = [_make_event(event_id="fb_001")]
            scan = _make_scan(events=events)
            journal.record_scan(scan)

            # Retrieve
            scans = journal.get_scans_for_date(datetime(2026, 3, 21))
            assert len(scans) == 1
            assert scans[0].scan_id == "20260321023000"
            assert scans[0].event_count == 1

    def test_persistence_across_instances(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Write with one instance
            j1 = EventJournal(journal_dir=tmpdir)
            scan = _make_scan(events=[_make_event()])
            j1.record_scan(scan)

            # Read with another instance
            j2 = EventJournal(journal_dir=tmpdir)
            scans = j2.get_scans_for_date(datetime(2026, 3, 21))
            assert len(scans) == 1

    def test_multiple_scans_same_day(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            scan1 = _make_scan(scan_id="20260321010000")
            scan2 = _make_scan(scan_id="20260321020000")
            journal.record_scan(scan1)
            journal.record_scan(scan2)

            scans = journal.get_scans_for_date(datetime(2026, 3, 21))
            assert len(scans) == 2

    def test_get_recent_scans(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            for i in range(5):
                scan = _make_scan(scan_id=f"2026032102300{i}")
                journal.record_scan(scan)

            recent = journal.get_recent_scans(count=3)
            assert len(recent) == 3

    def test_get_significant_events(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            events = [
                _make_event(event_id="routine_1", significance="routine"),
                _make_event(event_id="major_1", significance="major"),
                _make_event(event_id="exceptional_1", significance="exceptional"),
            ]
            scan = _make_scan(events=events)
            journal.record_scan(scan)

            significant = journal.get_significant_events(days=1)
            assert len(significant) == 2
            ids = {e.event_id for e in significant}
            assert "major_1" in ids
            assert "exceptional_1" in ids

    def test_get_events_by_zone(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            events = [
                _make_event(event_id="c1", scan_zone=ScanZone.CIRCLE_1),
                _make_event(event_id="c2", scan_zone=ScanZone.CIRCLE_2),
                _make_event(event_id="hb", scan_zone=ScanZone.HOME_BASE),
            ]
            scan = _make_scan(events=events)
            journal.record_scan(scan)

            c1_events = journal.get_events_by_zone(ScanZone.CIRCLE_1)
            assert len(c1_events) == 1
            assert c1_events[0].event_id == "c1"

    def test_event_count_by_type(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            events = [
                _make_event(event_id="fb1", event_type=EventType.FIREBALL),
                _make_event(event_id="fb2", event_type=EventType.FIREBALL),
                _make_event(event_id="bo1", event_type=EventType.BOLIDE),
            ]
            scan = _make_scan(events=events)
            journal.record_scan(scan)

            counts = journal.get_event_count_by_type(days=1)
            assert counts.get("fireball") == 2
            assert counts.get("bolide") == 1

    def test_lexicon_journal_output(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            events = [_make_event(significance="major", description="Bright fireball")]
            scan = _make_scan(events=events)
            journal.record_scan(scan)

            output = journal.to_lexicon_journal(days=1)
            assert "nightwatch-journal." in output
            assert "total-scans: 1" in output
            assert "significant-events:" in output

    def test_lexicon_journal_empty(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            output = journal.to_lexicon_journal()
            assert "ne-scans-yet" in output

    def test_journal_file_format(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            scan = _make_scan()
            journal.record_scan(scan)

            filepath = Path(tmpdir) / "scan_20260321.json"
            assert filepath.exists()

            with open(filepath) as f:
                data = json.load(f)
            assert data['date'] == '2026-03-21'
            assert data['scan_count'] == 1

    def test_corrupt_file_handling(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Write corrupt data
            filepath = Path(tmpdir) / "scan_20260321.json"
            filepath.write_text("not valid json")

            journal = EventJournal(journal_dir=tmpdir)
            scans = journal.get_scans_for_date(datetime(2026, 3, 21))
            assert scans == []


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
