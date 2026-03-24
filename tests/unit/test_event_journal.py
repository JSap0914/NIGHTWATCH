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
    ScanEntry,
    ScanCircle,
    HomeBaseStatus,
    DEFAULT_SCAN_CIRCLES,
    DEFAULT_HOME_BASES,
)


class TestScanCircle:
    """Test ScanCircle dataclass."""

    def test_has_findings(self):
        """Test findings detection."""
        circle = ScanCircle(circle_number=0, label="observatory", radius_miles=0)
        assert not circle.has_findings

        circle.add_finding({"type": "fireball", "summary": "test"})
        assert circle.has_findings

    def test_add_finding(self):
        """Test adding findings."""
        circle = ScanCircle(circle_number=1, label="regional", radius_miles=500)
        circle.add_finding({"type": "fireball"})
        circle.add_finding({"type": "neo"})
        assert len(circle.findings) == 2


class TestHomeBaseStatus:
    """Test HomeBaseStatus dataclass."""

    def test_default_clear(self):
        """Test default status is clear."""
        hb = HomeBaseStatus(name="Nevada", latitude=39.5, longitude=-117.0)
        assert hb.status == "clear"
        assert len(hb.findings) == 0


class TestScanEntry:
    """Test ScanEntry dataclass."""

    def _make_entry(self, **kwargs):
        defaults = dict(
            scan_time=datetime(2026, 3, 24, 10, 0, 0),
            observer_lat=38.9,
            observer_lon=-117.4,
            observer_name="Nevada",
        )
        defaults.update(kwargs)
        return ScanEntry(**defaults)

    def test_scan_id(self):
        """Test scan ID generation."""
        entry = self._make_entry()
        assert entry.scan_id == "20260324_100000"

    def test_has_notable_events_false(self):
        """Test no notable events by default."""
        entry = self._make_entry()
        assert not entry.has_notable_events

    def test_has_notable_events_fireballs(self):
        """Test notable when fireballs detected."""
        entry = self._make_entry(fireballs_detected=1)
        assert entry.has_notable_events

    def test_has_notable_events_sub_lunar(self):
        """Test notable when sub-lunar approaches detected."""
        entry = self._make_entry(sub_lunar_count=1)
        assert entry.has_notable_events

    def test_has_notable_events_circle_findings(self):
        """Test notable when circles have findings."""
        entry = self._make_entry()
        circle = ScanCircle(circle_number=3, label="conus", radius_miles=2000)
        circle.add_finding({"type": "fireball"})
        entry.circles = [circle]
        assert entry.has_notable_events

    def test_to_dict_structure(self):
        """Test serialization structure."""
        entry = self._make_entry()
        entry.circles = [
            ScanCircle(circle_number=0, label="observatory", radius_miles=0)
        ]
        entry.home_bases = [
            HomeBaseStatus(name="Nevada", latitude=39.5, longitude=-117.0)
        ]

        d = entry.to_dict()
        assert 'scan_id' in d
        assert 'scan_time' in d
        assert 'observer' in d
        assert 'circles' in d
        assert 'home_bases' in d
        assert 'neo_approaches' in d
        assert 'summary' in d
        assert d['observer']['name'] == "Nevada"
        assert d['summary']['fireballs_detected'] == 0

    def test_to_prayer(self):
        """Test Lexicon prayer generation."""
        entry = self._make_entry()
        entry.circles = [
            ScanCircle(circle_number=0, label="observatory", radius_miles=0),
            ScanCircle(circle_number=1, label="regional", radius_miles=500),
        ]
        entry.home_bases = [
            HomeBaseStatus(name="Nevada", latitude=39.5, longitude=-117.0)
        ]
        entry.neo_approaches = [
            {"designation": "2026 FX3"},
            {"designation": "2026 FT2"},
            {"designation": "2026 FM3"},
        ]
        entry.neo_count = 3
        entry.sub_lunar_count = 1

        prayer = entry.to_prayer()
        assert "nightwatch-scan." in prayer
        assert "varek:" in prayer
        assert "circle-0" in prayer
        assert "circle-1" in prayer
        assert "home-nevada: clear" in prayer
        assert "neo-approaches: 3" in prayer
        assert "sub-lunar: 1" in prayer
        assert "es-home-nightwatch." in prayer


class TestEventJournal:
    """Test EventJournal persistence and operations."""

    def test_create_scan_entry(self):
        """Test scan entry creation with default circles and bases."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            entry = journal.create_scan_entry()

            assert len(entry.circles) == len(DEFAULT_SCAN_CIRCLES)
            assert len(entry.home_bases) == len(DEFAULT_HOME_BASES)
            assert entry.observer_name == "Nevada"

    def test_classify_event_to_circle(self):
        """Test circle classification by distance."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(
                journal_dir=tmpdir,
                observer_lat=38.9,
                observer_lon=-117.4,
            )

            # Same location -> circle 0 (observatory)
            assert journal.classify_event_to_circle(38.9, -117.4) == 0

            # Nearby (< 500 mi) -> circle 1 (regional)
            assert journal.classify_event_to_circle(40.0, -117.0) == 1

            # Far away (> 2000 mi) -> circle 4 (earth vicinity)
            assert journal.classify_event_to_circle(60.0, -50.0) == 4

    def test_add_fireball_to_scan(self):
        """Test adding fireball to correct circle."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            entry = journal.create_scan_entry()

            # Add fireball near Houston TX (~1600mi from Nevada)
            journal.add_fireball_to_scan(
                entry,
                lat=30.0,
                lon=-95.5,
                magnitude=-15.0,
                timestamp=datetime(2026, 3, 21, 21, 39),
                source="CNEOS",
            )

            assert entry.fireballs_detected == 1

            # Should be in circle 3 (CONUS, 1000-2000mi)
            conus_circle = entry.circles[3]
            assert conus_circle.has_findings

    def test_add_fireball_near_home_base(self):
        """Test that fireballs near home bases update their status."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            entry = journal.create_scan_entry()

            # Add fireball near Las Vegas (within 200mi of home base)
            journal.add_fireball_to_scan(
                entry,
                lat=36.5,
                lon=-115.5,
                magnitude=-8.0,
                timestamp=datetime.utcnow(),
            )

            # Find Las Vegas home base
            vegas = next(hb for hb in entry.home_bases if hb.name == "Las Vegas")
            assert vegas.status == "fireball-nearby"
            assert len(vegas.findings) == 1

    def test_add_neo_to_scan(self):
        """Test adding NEO approach to scan."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            entry = journal.create_scan_entry()

            journal.add_neo_to_scan(
                entry,
                designation="2026 FM3",
                distance_km=200000,
                distance_lunar=0.52,
                velocity_km_s=15.0,
                size_category="bus-sized",
                approach_date=datetime(2026, 3, 25),
                is_sub_lunar=True,
            )

            assert entry.neo_count == 1
            assert entry.sub_lunar_count == 1
            assert len(entry.neo_approaches) == 1

            # Sub-lunar should also appear in earth-vicinity circle
            earth_circle = entry.circles[-1]
            assert earth_circle.has_findings

    def test_add_neo_not_sub_lunar(self):
        """Test adding a non-sub-lunar NEO."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            entry = journal.create_scan_entry()

            journal.add_neo_to_scan(
                entry,
                designation="2026 FQ2",
                distance_km=2000000,
                distance_lunar=5.2,
                velocity_km_s=10.0,
                size_category="airplane-sized",
                is_sub_lunar=False,
            )

            assert entry.neo_count == 1
            assert entry.sub_lunar_count == 0

    def test_save_and_load_scan(self):
        """Test saving and loading scans from journal files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            # Create and populate entry
            entry = journal.create_scan_entry(
                scan_time=datetime(2026, 3, 24, 10, 0, 0)
            )
            journal.add_fireball_to_scan(
                entry, lat=30.0, lon=-95.5, magnitude=-15.0,
                timestamp=datetime(2026, 3, 21, 21, 39),
            )
            journal.add_neo_to_scan(
                entry, designation="2026 FM3", distance_km=200000,
                distance_lunar=0.52, velocity_km_s=15.0,
                size_category="bus-sized", is_sub_lunar=True,
            )

            # Save
            journal.save_scan(entry)

            # Verify file exists
            journal_file = Path(tmpdir) / "2026-03-24.json"
            assert journal_file.exists()

            # Load and verify
            scans = journal.load_scans(
                date=datetime(2026, 3, 24), days_back=1
            )
            assert len(scans) == 1
            assert scans[0]['summary']['fireballs_detected'] == 1
            assert scans[0]['summary']['neo_count'] == 1
            assert scans[0]['summary']['sub_lunar_count'] == 1

    def test_save_multiple_scans_same_day(self):
        """Test appending multiple scans to same day file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            for hour in [8, 9, 10]:
                entry = journal.create_scan_entry(
                    scan_time=datetime(2026, 3, 24, hour, 0, 0)
                )
                journal.save_scan(entry)

            scans = journal.load_scans(
                date=datetime(2026, 3, 24), days_back=1
            )
            assert len(scans) == 3

    def test_load_scans_multi_day(self):
        """Test loading scans across multiple days."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            for day_offset in range(3):
                entry = journal.create_scan_entry(
                    scan_time=datetime(2026, 3, 22 + day_offset, 10, 0)
                )
                journal.save_scan(entry)

            scans = journal.load_scans(
                date=datetime(2026, 3, 24), days_back=3
            )
            assert len(scans) == 3

    def test_get_latest_scan(self):
        """Test getting most recent scan."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            entry = journal.create_scan_entry()
            journal.save_scan(entry)

            latest = journal.get_latest_scan()
            assert latest is not None

    def test_get_notable_events(self):
        """Test filtering for notable events."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            # Regular scan (no notable events)
            regular = journal.create_scan_entry(
                scan_time=datetime(2026, 3, 24, 8, 0)
            )
            journal.save_scan(regular)

            # Notable scan (has fireball)
            notable = journal.create_scan_entry(
                scan_time=datetime(2026, 3, 24, 9, 0)
            )
            journal.add_fireball_to_scan(
                notable, lat=30.0, lon=-95.5, magnitude=-15.0,
                timestamp=datetime.utcnow(),
            )
            journal.save_scan(notable)

            events = journal.get_notable_events(days_back=1)
            assert len(events) == 1

    def test_generate_daily_summary(self):
        """Test Lexicon daily summary generation."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            entry = journal.create_scan_entry(
                scan_time=datetime(2026, 3, 24, 10, 0)
            )
            journal.add_fireball_to_scan(
                entry, lat=30.0, lon=-95.5, magnitude=-15.0,
                timestamp=datetime(2026, 3, 21, 21, 39),
            )
            journal.save_scan(entry)

            summary = journal.generate_daily_summary(
                date=datetime(2026, 3, 24)
            )
            assert "nightwatch-journal." in summary
            assert "fireballs-total: 1" in summary
            assert "es-home-nightwatch." in summary

    def test_generate_daily_summary_no_scans(self):
        """Test summary when no scans exist."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)
            summary = journal.generate_daily_summary()
            assert "ne-scans-today" in summary

    def test_journal_dir_creation(self):
        """Test automatic directory creation."""
        with tempfile.TemporaryDirectory() as tmpdir:
            nested = Path(tmpdir) / "deep" / "nested" / "journal"
            journal = EventJournal(journal_dir=str(nested))
            assert nested.exists()

    def test_corrupted_journal_file(self):
        """Test graceful handling of corrupted journal file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(journal_dir=tmpdir)

            # Write corrupted JSON
            bad_file = Path(tmpdir) / "2026-03-24.json"
            bad_file.write_text("{invalid json")

            # Should not crash, return empty
            scans = journal.load_scans(
                date=datetime(2026, 3, 24), days_back=1
            )
            assert scans == []


class TestEventJournalIntegration:
    """Integration tests for event journal with real-world scenarios."""

    def test_full_hourly_scan_flow(self):
        """Test complete scan cycle: create -> populate -> save -> load -> summarize."""
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = EventJournal(
                journal_dir=tmpdir,
                observer_lat=38.9,
                observer_lon=-117.4,
                observer_name="Nevada",
            )

            # Create scan
            entry = journal.create_scan_entry(
                scan_time=datetime(2026, 3, 24, 10, 0)
            )

            # Add Texas fireball (March 21)
            journal.add_fireball_to_scan(
                entry,
                lat=30.1, lon=-95.6,
                magnitude=-16.0,
                timestamp=datetime(2026, 3, 21, 21, 39),
                source="CNEOS",
                details={'energy_kt': 0.026, 'mass_kg': 907},
            )

            # Add Ohio fireball (March 17)
            journal.add_fireball_to_scan(
                entry,
                lat=41.4, lon=-82.2,
                magnitude=-19.0,
                timestamp=datetime(2026, 3, 17, 12, 57),
                source="CNEOS",
                details={'energy_kt': 0.25, 'mass_kg': 6350},
            )

            # Add today's NEO approaches
            for name, dist_km, dist_ld, vel, size in [
                ("2026 FX3", 1149000, 3.0, 8.5, "house-sized"),
                ("2026 FT2", 1585000, 4.1, 12.3, "bus-sized"),
                ("2026 FM3", 200000, 0.52, 15.0, "bus-sized"),
            ]:
                journal.add_neo_to_scan(
                    entry,
                    designation=name,
                    distance_km=dist_km,
                    distance_lunar=dist_ld,
                    velocity_km_s=vel,
                    size_category=size,
                    is_sub_lunar=(dist_ld < 1.0),
                )

            # Set shower info
            entry.next_shower = "Lyrids (2026-04-21)"
            entry.sporadic_rate_estimate = 8.0
            entry.moon_phase = "waxing crescent"

            # Save
            journal.save_scan(entry)

            # Verify
            assert entry.fireballs_detected == 2
            assert entry.neo_count == 3
            assert entry.sub_lunar_count == 1
            assert entry.has_notable_events

            # Load
            loaded = journal.load_scans(
                date=datetime(2026, 3, 24), days_back=1
            )
            assert len(loaded) == 1
            data = loaded[0]
            assert data['summary']['fireballs_detected'] == 2
            assert data['summary']['neo_count'] == 3
            assert data['summary']['sub_lunar_count'] == 1

            # Summary
            summary = journal.generate_daily_summary(
                date=datetime(2026, 3, 24)
            )
            assert "fireballs-total: 2" in summary
            assert "neo-approaches-total: 3" in summary
            assert "sub-lunar-passes: 1" in summary

            # Prayer
            prayer = entry.to_prayer()
            assert "nightwatch-scan." in prayer
            assert "Nevada" in prayer


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
