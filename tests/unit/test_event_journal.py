"""
NIGHTWATCH Event Journal Tests
Tests for persistent event journal and hourly scan results.
"""

import json
import pytest
import tempfile
from datetime import datetime, date
from pathlib import Path

from services.meteor_tracking.event_journal import (
    EventJournal,
    EventType,
    ScanRegion,
    JournalEntry,
    HourlyScanResult,
)


@pytest.fixture
def journal_dir(tmp_path):
    """Create a temporary journal directory."""
    return str(tmp_path / "journal")


@pytest.fixture
def journal(journal_dir):
    """Create a journal instance with temp directory."""
    return EventJournal(journal_dir=journal_dir)


@pytest.fixture
def sample_entry():
    """Create a sample journal entry."""
    return JournalEntry(
        timestamp="2026-03-24T12:00:00",
        event_type=EventType.FIREBALL.value,
        scan_region=ScanRegion.CIRCLE_1.value,
        title="luminara-flash at 39.5N 117.0W",
        coordinates_lat=39.5,
        coordinates_lon=-117.0,
        details={"velocity_km_s": 20.0, "altitude_km": 80.0},
        prayer_fragment="luminara: 39.5N 117.0W",
        source="cneos",
    )


class TestJournalEntry:
    """Test JournalEntry dataclass."""

    def test_to_dict(self, sample_entry):
        """Test serialization to dict."""
        d = sample_entry.to_dict()
        assert d["event_type"] == "fireball"
        assert d["scan_region"] == "circle_1"
        assert d["coordinates_lat"] == 39.5
        assert d["details"]["velocity_km_s"] == 20.0

    def test_from_dict(self, sample_entry):
        """Test deserialization from dict."""
        d = sample_entry.to_dict()
        restored = JournalEntry.from_dict(d)
        assert restored.timestamp == sample_entry.timestamp
        assert restored.event_type == sample_entry.event_type
        assert restored.coordinates_lat == sample_entry.coordinates_lat

    def test_roundtrip(self, sample_entry):
        """Test serialization roundtrip."""
        d = sample_entry.to_dict()
        restored = JournalEntry.from_dict(d)
        assert restored.to_dict() == d


class TestHourlyScanResult:
    """Test HourlyScanResult dataclass."""

    def test_total_events(self):
        """Test total events calculation."""
        scan = HourlyScanResult(
            scan_time=datetime(2026, 3, 24, 12, 0),
            observer_lat=39.5,
            observer_lon=-117.0,
            location_name="Nevada",
            fireballs_found=3,
            neo_approaches_found=5,
        )
        assert scan.total_events == 8

    def test_scan_id_format(self):
        """Test scan ID format."""
        scan = HourlyScanResult(
            scan_time=datetime(2026, 3, 24, 14, 30),
            observer_lat=39.5,
            observer_lon=-117.0,
            location_name="Nevada",
        )
        assert scan.scan_id == "20260324_1430"

    def test_to_lexicon_empty(self):
        """Test Lexicon output with no events."""
        scan = HourlyScanResult(
            scan_time=datetime(2026, 3, 24, 12, 0),
            observer_lat=39.5,
            observer_lon=-117.0,
            location_name="Nevada",
        )
        lexicon = scan.to_lexicon()
        assert "nightwatch-scan." in lexicon
        assert "varek:" in lexicon
        assert "origin: Nevada" in lexicon
        assert "sky-quiet" in lexicon
        assert "es-home-nightwatch." in lexicon

    def test_to_lexicon_with_events(self, sample_entry):
        """Test Lexicon output with events."""
        scan = HourlyScanResult(
            scan_time=datetime(2026, 3, 24, 12, 0),
            observer_lat=39.5,
            observer_lon=-117.0,
            location_name="Nevada",
            entries=[sample_entry],
            fireballs_found=1,
        )
        lexicon = scan.to_lexicon()
        assert "nightwatch-scan." in lexicon
        assert "luminara-count: 1" in lexicon
        assert "scan-circle_1:" in lexicon

    def test_to_lexicon_with_neo(self):
        """Test Lexicon output with NEO approaches."""
        neo_entry = JournalEntry(
            timestamp="2026-03-24T12:00:00",
            event_type=EventType.NEO_APPROACH.value,
            scan_region=ScanRegion.HOME_BASE.value,
            title="neo-passing: 2026 FA3 at 3.2 LD",
            coordinates_lat=39.5,
            coordinates_lon=-117.0,
            details={"designation": "2026 FA3"},
            prayer_fragment="neo-wit: 2026 FA3",
            source="cneos-cad",
        )
        scan = HourlyScanResult(
            scan_time=datetime(2026, 3, 24, 12, 0),
            observer_lat=39.5,
            observer_lon=-117.0,
            location_name="Nevada",
            entries=[neo_entry],
            neo_approaches_found=1,
        )
        lexicon = scan.to_lexicon()
        assert "neo-passing: 1" in lexicon

    def test_to_lexicon_with_api_errors(self):
        """Test Lexicon output noting API errors."""
        scan = HourlyScanResult(
            scan_time=datetime(2026, 3, 24, 12, 0),
            observer_lat=39.5,
            observer_lon=-117.0,
            location_name="Nevada",
            api_errors=["CNEOS: timeout", "CAD: 403"],
        )
        lexicon = scan.to_lexicon()
        assert "api-ne-reach: 2" in lexicon


class TestEventJournal:
    """Test EventJournal persistence."""

    def test_creates_directory(self, journal_dir):
        """Test journal directory creation."""
        journal = EventJournal(journal_dir=journal_dir)
        assert Path(journal_dir).exists()

    def test_record_entry(self, journal, sample_entry):
        """Test recording a single entry."""
        journal.record_entry(sample_entry)
        entries = journal.get_today_entries()
        assert len(entries) == 1
        assert entries[0].title == sample_entry.title

    def test_record_multiple_entries(self, journal, sample_entry):
        """Test recording multiple entries."""
        journal.record_entry(sample_entry)

        entry2 = JournalEntry(
            timestamp="2026-03-24T13:00:00",
            event_type=EventType.NEO_APPROACH.value,
            scan_region=ScanRegion.HOME_BASE.value,
            title="neo-passing: 2026 FA3",
            coordinates_lat=39.5,
            coordinates_lon=-117.0,
            details={},
            source="cneos-cad",
        )
        journal.record_entry(entry2)

        entries = journal.get_today_entries()
        assert len(entries) == 2

    def test_record_scan(self, journal, sample_entry):
        """Test recording a full scan."""
        scan = HourlyScanResult(
            scan_time=datetime(2026, 3, 24, 12, 0),
            observer_lat=39.5,
            observer_lon=-117.0,
            location_name="Nevada",
            entries=[sample_entry],
            fireballs_found=1,
        )
        journal.record_scan(scan)

        # Check day entries
        entries = journal.get_today_entries()
        assert len(entries) >= 2  # Scan marker + event entry

        # Check latest scan
        latest = journal.get_latest_scan()
        assert latest is not None
        assert latest["scan_id"] == "20260324_1200"
        assert "lexicon_report" in latest

    def test_get_latest_scan_none(self, journal):
        """Test getting latest scan when none exists."""
        assert journal.get_latest_scan() is None

    def test_get_event_count(self, journal, sample_entry):
        """Test event counting."""
        journal.record_entry(sample_entry)
        counts = journal.get_event_count(days=7)
        assert counts.get("fireball", 0) == 1

    def test_search_entries_by_type(self, journal, sample_entry):
        """Test searching entries by event type."""
        journal.record_entry(sample_entry)

        neo_entry = JournalEntry(
            timestamp="2026-03-24T13:00:00",
            event_type=EventType.NEO_APPROACH.value,
            scan_region=ScanRegion.HOME_BASE.value,
            title="neo-passing: test",
            coordinates_lat=39.5,
            coordinates_lon=-117.0,
            details={},
        )
        journal.record_entry(neo_entry)

        fireballs = journal.search_entries(
            event_type=EventType.FIREBALL.value, days=1
        )
        assert len(fireballs) == 1
        assert fireballs[0].event_type == "fireball"

    def test_search_entries_by_coords(self, journal):
        """Test searching entries by coordinate bounds."""
        entry_north = JournalEntry(
            timestamp="2026-03-24T12:00:00",
            event_type=EventType.FIREBALL.value,
            scan_region=ScanRegion.CIRCLE_1.value,
            title="northern event",
            coordinates_lat=50.0,
            coordinates_lon=-100.0,
            details={},
        )
        entry_south = JournalEntry(
            timestamp="2026-03-24T12:00:00",
            event_type=EventType.FIREBALL.value,
            scan_region=ScanRegion.CIRCLE_2.value,
            title="southern event",
            coordinates_lat=30.0,
            coordinates_lon=-100.0,
            details={},
        )
        journal.record_entry(entry_north)
        journal.record_entry(entry_south)

        # Search for northern events only
        results = journal.search_entries(min_lat=45.0, days=1)
        assert len(results) == 1
        assert results[0].title == "northern event"

    def test_file_corruption_handling(self, journal_dir):
        """Test graceful handling of corrupted journal files."""
        journal = EventJournal(journal_dir=journal_dir)
        day_file = journal._day_file(date.today())

        # Write corrupted data
        day_file.parent.mkdir(parents=True, exist_ok=True)
        with open(day_file, "w") as f:
            f.write("not valid json{{{")

        # Should return empty list, not crash
        entries = journal.get_today_entries()
        assert entries == []


class TestEnumValues:
    """Test enum value consistency."""

    def test_event_types(self):
        """Test all event types have string values."""
        for et in EventType:
            assert isinstance(et.value, str)

    def test_scan_regions(self):
        """Test all scan regions have string values."""
        for sr in ScanRegion:
            assert isinstance(sr.value, str)

    def test_scan_region_ordering(self):
        """Test scan regions follow the expected pattern."""
        regions = [sr.value for sr in ScanRegion]
        assert "starting_coords" in regions
        assert "circle_1" in regions
        assert "home_base" in regions
        assert "new_day" in regions
