"""
NIGHTWATCH Event Log Tests
Tests for the hourly event logging system.
"""

import json
import pytest
import tempfile
from datetime import datetime
from pathlib import Path

from services.meteor_tracking.event_log import (
    EventLog,
    EventLogEntry,
    EventType,
    ScanRing,
)


class TestEventLogEntry:
    """Test EventLogEntry dataclass."""

    def test_to_dict_removes_none(self):
        """None values are stripped from dict output."""
        entry = EventLogEntry(
            timestamp="2026-03-21T03:00:00",
            event_type="fireball",
            scan_ring="global",
            summary="Test fireball",
            latitude=39.5,
            longitude=None,  # Should be removed
        )
        d = entry.to_dict()
        assert "latitude" in d
        assert "longitude" not in d

    def test_to_json_line(self):
        """JSON line output is compact single-line JSON."""
        entry = EventLogEntry(
            timestamp="2026-03-21T03:00:00",
            event_type="fireball",
            scan_ring="global",
            summary="Test fireball",
        )
        line = entry.to_json_line()
        assert "\n" not in line
        parsed = json.loads(line)
        assert parsed["event_type"] == "fireball"

    def test_from_dict(self):
        """Round-trip through dict preserves data."""
        entry = EventLogEntry(
            timestamp="2026-03-21T03:00:00",
            event_type="close_approach",
            scan_ring="orbital",
            summary="NEO 2026 AB1 at 3.89 LD",
            distance_ld=3.89,
            designation="2026 AB1",
            metadata={"approach_date": "2026-03-25"},
        )
        d = entry.to_dict()
        restored = EventLogEntry.from_dict(d)
        assert restored.event_type == entry.event_type
        assert restored.distance_ld == entry.distance_ld
        assert restored.designation == entry.designation
        assert restored.metadata == entry.metadata


class TestEventLog:
    """Test EventLog file operations."""

    def _make_log(self, tmp_path: Path) -> EventLog:
        """Create an EventLog with a temp file path."""
        log_path = tmp_path / "test_events.jsonl"
        return EventLog(log_path=log_path)

    def test_log_event_creates_file(self, tmp_path):
        """Logging an event creates the file."""
        log = self._make_log(tmp_path)
        entry = EventLogEntry(
            timestamp="2026-03-21T03:00:00",
            event_type="hourly_scan",
            scan_ring="home_base",
            summary="Test scan",
        )
        log.log_event(entry)
        assert log.log_path.exists()

    def test_log_event_appends(self, tmp_path):
        """Multiple events append to the same file."""
        log = self._make_log(tmp_path)
        for i in range(3):
            entry = EventLogEntry(
                timestamp=f"2026-03-21T0{i}:00:00",
                event_type="hourly_scan",
                scan_ring="home_base",
                summary=f"Scan {i}",
            )
            log.log_event(entry)

        lines = log.log_path.read_text().strip().split("\n")
        assert len(lines) == 3

    def test_log_fireball(self, tmp_path):
        """Test convenience fireball logging."""
        log = self._make_log(tmp_path)
        log.log_fireball(
            lat=39.5,
            lon=-117.0,
            magnitude=-8.0,
            velocity_km_s=20.0,
            source="CNEOS",
        )

        events = log.get_recent_events()
        assert len(events) == 1
        assert events[0].event_type == "fireball"
        assert events[0].latitude == 39.5
        assert "luminara-flash" in events[0].prayer_fragment

    def test_log_close_approach(self, tmp_path):
        """Test convenience close approach logging."""
        log = self._make_log(tmp_path)
        log.log_close_approach(
            designation="2026 AB1",
            distance_ld=3.89,
            velocity_km_s=15.5,
            diameter_m=25.0,
            approach_date=datetime(2026, 3, 25, 12, 0),
        )

        events = log.get_recent_events()
        assert len(events) == 1
        assert events[0].event_type == "close_approach"
        assert events[0].designation == "2026 AB1"
        assert "neo-approach" in events[0].prayer_fragment

    def test_log_hourly_scan(self, tmp_path):
        """Test hourly scan logging."""
        log = self._make_log(tmp_path)
        log.log_hourly_scan(
            location_name="Nevada",
            lat=39.5,
            lon=-117.0,
            fireballs_found=2,
            approaches_found=5,
            active_showers=0,
        )

        events = log.get_recent_events()
        assert len(events) == 1
        assert events[0].event_type == "hourly_scan"
        assert "2 fireballs" in events[0].summary
        assert "5 approaches" in events[0].summary

    def test_get_recent_events_newest_first(self, tmp_path):
        """Recent events are returned newest first."""
        log = self._make_log(tmp_path)
        for i in range(5):
            entry = EventLogEntry(
                timestamp=f"2026-03-21T0{i}:00:00",
                event_type="hourly_scan",
                scan_ring="home_base",
                summary=f"Scan {i}",
            )
            log.log_event(entry)

        events = log.get_recent_events(count=3)
        assert len(events) == 3
        assert events[0].summary == "Scan 4"  # Newest
        assert events[2].summary == "Scan 2"  # Oldest of 3

    def test_get_recent_events_filter_by_type(self, tmp_path):
        """Filter events by type."""
        log = self._make_log(tmp_path)
        log.log_fireball(39.5, -117.0, -8.0, 20.0, "CNEOS")
        log.log_hourly_scan("Nevada", 39.5, -117.0)
        log.log_close_approach("2026 AB1", 3.89, 15.5, 25.0, datetime(2026, 3, 25))

        fireballs = log.get_recent_events(event_type=EventType.FIREBALL)
        assert len(fireballs) == 1
        assert fireballs[0].event_type == "fireball"

        approaches = log.get_recent_events(event_type=EventType.CLOSE_APPROACH)
        assert len(approaches) == 1

    def test_get_event_count(self, tmp_path):
        """Test event count."""
        log = self._make_log(tmp_path)
        assert log.get_event_count() == 0

        for i in range(5):
            log.log_hourly_scan("Nevada", 39.5, -117.0)

        assert log.get_event_count() == 5

    def test_empty_log(self, tmp_path):
        """Empty log returns empty list."""
        log = self._make_log(tmp_path)
        assert log.get_recent_events() == []
        assert log.get_event_count() == 0

    def test_corrupted_line_skipped(self, tmp_path):
        """Corrupted JSON lines are skipped gracefully."""
        log = self._make_log(tmp_path)
        log.log_hourly_scan("Nevada", 39.5, -117.0)

        # Append a corrupted line
        with open(log.log_path, 'a') as f:
            f.write("this is not json\n")

        log.log_hourly_scan("Nevada", 39.5, -117.0)

        events = log.get_recent_events()
        assert len(events) == 2  # Both valid lines, corrupted skipped


class TestEventTypeEnum:
    """Test EventType enum values."""

    def test_all_types(self):
        assert EventType.FIREBALL.value == "fireball"
        assert EventType.CLOSE_APPROACH.value == "close_approach"
        assert EventType.SHOWER_PEAK.value == "shower_peak"
        assert EventType.HOURLY_SCAN.value == "hourly_scan"


class TestScanRingEnum:
    """Test ScanRing enum values."""

    def test_ring_ordering(self):
        """Verify ring names exist for home base through ring 5."""
        assert ScanRing.HOME_BASE.value == "home_base"
        assert ScanRing.RING_1.value == "ring_1"
        assert ScanRing.RING_5.value == "ring_5"
        assert ScanRing.ORBITAL.value == "orbital"
        assert ScanRing.GLOBAL.value == "global"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
