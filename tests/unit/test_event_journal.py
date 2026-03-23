"""
NIGHTWATCH Event Journal Tests
presa-nightwatch. velmu-test.
"""

import os
import pytest
import tempfile
from datetime import datetime, timedelta

from services.meteor_tracking.event_journal import (
    EventJournal,
    JournalEntry,
    ScanRecord,
)


@pytest.fixture
def tmp_db():
    """Create a temporary database file."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield path
    os.unlink(path)


@pytest.fixture
def journal(tmp_db):
    """Create a fresh EventJournal instance."""
    j = EventJournal(db_path=tmp_db)
    yield j
    j.close()


def make_entry(
    entry_id="fb_test_001",
    timestamp=None,
    lat=39.5,
    lon=-117.0,
    magnitude=-6.0,
    source="cneos",
    **kwargs
) -> JournalEntry:
    """Helper to create test journal entries."""
    return JournalEntry(
        entry_id=entry_id,
        entry_type=kwargs.get("entry_type", "fireball"),
        timestamp=timestamp or datetime(2026, 3, 23, 7, 0, 0),
        latitude=lat,
        longitude=lon,
        magnitude=magnitude,
        velocity_km_s=kwargs.get("velocity_km_s", 20.0),
        altitude_km=kwargs.get("altitude_km", 80.0),
        energy_kt=kwargs.get("energy_kt", 0.05),
        entry_direction=kwargs.get("entry_direction", "NW"),
        travel_direction=kwargs.get("travel_direction", "SE"),
        entry_angle_deg=kwargs.get("entry_angle_deg", 45.0),
        source=source,
        watch_window_id=kwargs.get("watch_window_id"),
        debris_likely=kwargs.get("debris_likely", False),
        search_pattern_generated=kwargs.get("search_pattern_generated", False),
        prayer_generated=kwargs.get("prayer_generated", False),
        distance_from_home_mi=kwargs.get("distance_from_home_mi", 50.0),
        visible_from_home=kwargs.get("visible_from_home", True),
        raw_data=kwargs.get("raw_data"),
        notes=kwargs.get("notes"),
    )


def make_scan(scan_id="scan_test_001", timestamp=None) -> ScanRecord:
    """Helper to create test scan records."""
    return ScanRecord(
        scan_id=scan_id,
        timestamp=timestamp or datetime(2026, 3, 23, 7, 0, 0),
        duration_seconds=2.5,
        sources_checked=["cneos", "ams"],
        fireballs_found=3,
        new_fireballs=1,
        active_windows=2,
        errors=[],
        next_shower="Lyrids",
        next_shower_days=29,
        sporadic_rate_estimate=6.0,
    )


class TestEventJournal:
    """Test EventJournal database operations."""

    def test_init_creates_db(self, tmp_db):
        """Test that initialization creates the database."""
        journal = EventJournal(db_path=tmp_db)
        assert os.path.exists(tmp_db)
        journal.close()

    def test_record_and_retrieve_fireball(self, journal):
        """Test recording and querying a fireball entry."""
        entry = make_entry()
        journal.record_fireball(entry)

        entries = journal.get_entries()
        assert len(entries) == 1
        assert entries[0].entry_id == "fb_test_001"
        assert entries[0].latitude == 39.5
        assert entries[0].longitude == -117.0
        assert entries[0].magnitude == -6.0
        assert entries[0].source == "cneos"

    def test_record_multiple_fireballs(self, journal):
        """Test recording multiple fireballs."""
        for i in range(5):
            entry = make_entry(
                entry_id=f"fb_test_{i:03d}",
                timestamp=datetime(2026, 3, 23, 7, i, 0),
                magnitude=-4.0 - i,
            )
            journal.record_fireball(entry)

        entries = journal.get_entries()
        assert len(entries) == 5

    def test_query_by_date_range(self, journal):
        """Test filtering entries by date range."""
        # Old entry
        journal.record_fireball(make_entry(
            entry_id="fb_old",
            timestamp=datetime(2026, 3, 1, 0, 0),
        ))
        # Recent entry
        journal.record_fireball(make_entry(
            entry_id="fb_recent",
            timestamp=datetime(2026, 3, 23, 6, 0),
        ))

        recent = journal.get_entries(
            start=datetime(2026, 3, 20),
        )
        assert len(recent) == 1
        assert recent[0].entry_id == "fb_recent"

    def test_query_by_type(self, journal):
        """Test filtering entries by type."""
        journal.record_fireball(make_entry(entry_id="fb_1"))
        journal.record_fireball(make_entry(
            entry_id="scan_1",
            entry_type="scan",
        ))

        fireballs = journal.get_entries(entry_type="fireball")
        assert len(fireballs) == 1
        assert fireballs[0].entry_id == "fb_1"

    def test_query_by_source(self, journal):
        """Test filtering entries by source."""
        journal.record_fireball(make_entry(entry_id="fb_cneos", source="cneos"))
        journal.record_fireball(make_entry(entry_id="fb_ams", source="ams"))

        cneos_only = journal.get_entries(source="cneos")
        assert len(cneos_only) == 1
        assert cneos_only[0].source == "cneos"

    def test_query_by_magnitude(self, journal):
        """Test filtering entries by minimum brightness."""
        journal.record_fireball(make_entry(entry_id="fb_dim", magnitude=-3.0))
        journal.record_fireball(make_entry(entry_id="fb_bright", magnitude=-10.0))

        bright = journal.get_entries(min_magnitude=-8.0)
        assert len(bright) == 1
        assert bright[0].entry_id == "fb_bright"

    def test_upsert_on_duplicate(self, journal):
        """Test that recording the same ID updates the entry."""
        entry1 = make_entry(entry_id="fb_dup", magnitude=-5.0)
        journal.record_fireball(entry1)

        entry2 = make_entry(entry_id="fb_dup", magnitude=-8.0)
        journal.record_fireball(entry2)

        entries = journal.get_entries()
        assert len(entries) == 1
        assert entries[0].magnitude == -8.0

    def test_record_and_retrieve_scan(self, journal):
        """Test recording and querying scan records."""
        record = make_scan()
        journal.record_scan(record)

        scans = journal.get_scans()
        assert len(scans) == 1
        assert scans[0].scan_id == "scan_test_001"
        assert scans[0].fireballs_found == 3
        assert scans[0].new_fireballs == 1
        assert scans[0].sources_checked == ["cneos", "ams"]

    def test_scan_date_filtering(self, journal):
        """Test filtering scans by date."""
        journal.record_scan(make_scan(
            scan_id="scan_old",
            timestamp=datetime(2026, 3, 1, 0, 0),
        ))
        journal.record_scan(make_scan(
            scan_id="scan_new",
            timestamp=datetime(2026, 3, 23, 7, 0),
        ))

        recent = journal.get_scans(start=datetime(2026, 3, 20))
        assert len(recent) == 1
        assert recent[0].scan_id == "scan_new"

    def test_get_stats(self, journal):
        """Test aggregate statistics."""
        now = datetime.utcnow()

        # Add some recent fireballs
        for i in range(3):
            journal.record_fireball(make_entry(
                entry_id=f"fb_stat_{i}",
                timestamp=now - timedelta(hours=i),
                magnitude=-5.0 - i,
                visible_from_home=i < 2,
                debris_likely=i == 0,
            ))

        # Add a scan
        journal.record_scan(ScanRecord(
            scan_id="scan_stat",
            timestamp=now,
            duration_seconds=3.0,
            sources_checked=["cneos"],
            fireballs_found=3,
            new_fireballs=2,
            active_windows=1,
            errors=[],
            next_shower="Lyrids",
            next_shower_days=29,
            sporadic_rate_estimate=6.0,
        ))

        stats = journal.get_stats(days=7)
        assert stats['fireballs']['total'] == 3
        assert stats['scans']['total_scans'] == 1

    def test_entry_count(self, journal):
        """Test entry counting."""
        assert journal.get_entry_count() == 0

        journal.record_fireball(make_entry(entry_id="fb_count_1"))
        journal.record_fireball(make_entry(entry_id="fb_count_2"))

        assert journal.get_entry_count() == 2

    def test_scan_count(self, journal):
        """Test scan counting."""
        assert journal.get_scan_count() == 0

        journal.record_scan(make_scan(scan_id="s1"))
        assert journal.get_scan_count() == 1

    def test_cleanup_old_entries(self, journal):
        """Test retention cleanup."""
        old_time = datetime.utcnow() - timedelta(days=400)
        recent_time = datetime.utcnow() - timedelta(hours=1)

        journal.record_fireball(make_entry(
            entry_id="fb_old",
            timestamp=old_time,
        ))
        journal.record_fireball(make_entry(
            entry_id="fb_recent",
            timestamp=recent_time,
        ))

        deleted = journal.cleanup_old_entries(retention_days=365)
        assert deleted == 1
        assert journal.get_entry_count() == 1

    def test_limit_parameter(self, journal):
        """Test query result limiting."""
        for i in range(10):
            journal.record_fireball(make_entry(
                entry_id=f"fb_lim_{i}",
                timestamp=datetime(2026, 3, 23, 7, i, 0),
            ))

        limited = journal.get_entries(limit=3)
        assert len(limited) == 3


class TestJournalEntry:
    """Test JournalEntry dataclass."""

    def test_to_dict(self):
        """Test dictionary serialization."""
        entry = make_entry()
        d = entry.to_dict()

        assert d['entry_id'] == "fb_test_001"
        assert d['latitude'] == 39.5
        assert isinstance(d['timestamp'], str)  # ISO format string

    def test_from_dict(self):
        """Test dictionary deserialization."""
        entry = make_entry()
        d = entry.to_dict()

        restored = JournalEntry.from_dict(d)
        assert restored.entry_id == entry.entry_id
        assert restored.latitude == entry.latitude
        assert restored.timestamp == entry.timestamp

    def test_roundtrip(self):
        """Test dict roundtrip preserves all fields."""
        entry = make_entry(
            notes="test note",
            raw_data='{"test": true}',
            debris_likely=True,
        )

        restored = JournalEntry.from_dict(entry.to_dict())

        assert restored.notes == "test note"
        assert restored.raw_data == '{"test": true}'
        assert restored.debris_likely is True


class TestScanRecord:
    """Test ScanRecord dataclass."""

    def test_to_dict(self):
        """Test scan record serialization."""
        record = make_scan()
        d = record.to_dict()

        assert d['scan_id'] == "scan_test_001"
        assert d['sources_checked'] == ["cneos", "ams"]
        assert isinstance(d['timestamp'], str)

    def test_errors_preserved(self):
        """Test that errors list is preserved."""
        record = ScanRecord(
            scan_id="scan_err",
            timestamp=datetime(2026, 3, 23, 7, 0),
            duration_seconds=1.0,
            sources_checked=["cneos"],
            fireballs_found=0,
            new_fireballs=0,
            active_windows=0,
            errors=["CNEOS timeout", "AMS 503"],
            next_shower=None,
            next_shower_days=None,
            sporadic_rate_estimate=6.0,
        )
        d = record.to_dict()
        assert len(d['errors']) == 2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
