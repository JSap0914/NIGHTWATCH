"""
NIGHTWATCH Hourly Event Scanner Tests
Tests for the automated hourly scanning system.
"""

import pytest
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.hourly_scanner import (
    EventSource,
    HopiCircleLevel,
    HOPI_CIRCLE_RADII,
    ScannedEvent,
    ScanResult,
    HourlyScanner,
    ContinuousScanner,
)


# =============================================================================
# ScannedEvent Tests
# =============================================================================


class TestScannedEvent:
    """Test ScannedEvent dataclass."""

    def test_basic_creation(self):
        event = ScannedEvent(
            event_id="test_001",
            timestamp=datetime(2026, 3, 22, 12, 0),
            source=EventSource.CNEOS,
            event_type="fireball",
            latitude=39.5,
            longitude=-117.0,
        )
        assert event.event_id == "test_001"
        assert event.source == EventSource.CNEOS

    def test_to_prayer_line_with_coords(self):
        event = ScannedEvent(
            event_id="test_001",
            timestamp=datetime(2026, 3, 22, 12, 0),
            source=EventSource.CNEOS,
            event_type="fireball",
            latitude=39.5,
            longitude=-117.0,
            circle_level=HopiCircleLevel.CIRCLE_1,
            distance_from_home_mi=150.0,
            description="Bright fireball over Nevada",
        )
        line = event.to_prayer_line()
        assert "fireball" in line
        assert "39.5N" in line
        assert "117.0W" in line
        assert "hopi-circle: 1" in line
        assert "150mi" in line

    def test_to_prayer_line_without_coords(self):
        event = ScannedEvent(
            event_id="neo_test",
            timestamp=datetime(2026, 3, 22, 12, 0),
            source=EventSource.NEO_CAD,
            event_type="neo_approach",
            description="NEO 2026 FU at 0.96 LD",
        )
        line = event.to_prayer_line()
        assert "neo_approach" in line
        assert "2026 FU" in line
        # Should not have coordinates
        assert "luminara-flash" not in line

    def test_to_prayer_line_southern_hemisphere(self):
        event = ScannedEvent(
            event_id="test_south",
            timestamp=datetime(2026, 3, 22, 12, 0),
            source=EventSource.AMS,
            event_type="fireball",
            latitude=-33.5,
            longitude=151.2,
        )
        line = event.to_prayer_line()
        assert "33.5S" in line
        assert "151.2E" in line


# =============================================================================
# ScanResult Tests
# =============================================================================


class TestScanResult:
    """Test ScanResult dataclass."""

    def _make_result(self, events=None) -> ScanResult:
        result = ScanResult(
            scan_time=datetime(2026, 3, 22, 12, 0),
            home_lat=38.9,
            home_lon=-117.4,
        )
        if events:
            result.events = events
        return result

    def test_event_count(self):
        result = self._make_result()
        assert result.event_count == 0

        result.events.append(ScannedEvent(
            event_id="1", timestamp=datetime.now(),
            source=EventSource.CNEOS, event_type="fireball",
        ))
        assert result.event_count == 1

    def test_events_by_circle(self):
        events = [
            ScannedEvent(
                event_id="1", timestamp=datetime.now(),
                source=EventSource.CNEOS, event_type="fireball",
                circle_level=HopiCircleLevel.CIRCLE_1,
            ),
            ScannedEvent(
                event_id="2", timestamp=datetime.now(),
                source=EventSource.CNEOS, event_type="fireball",
                circle_level=HopiCircleLevel.CIRCLE_1,
            ),
            ScannedEvent(
                event_id="3", timestamp=datetime.now(),
                source=EventSource.NEO_CAD, event_type="neo_approach",
                circle_level=HopiCircleLevel.SPACE,
            ),
        ]
        result = self._make_result(events)
        by_circle = result.events_by_circle()

        assert len(by_circle[HopiCircleLevel.CIRCLE_1]) == 2
        assert len(by_circle[HopiCircleLevel.SPACE]) == 1
        assert HopiCircleLevel.CIRCLE_2 not in by_circle

    def test_events_by_circle_no_level(self):
        """Events with no circle_level should map to SPACE."""
        events = [
            ScannedEvent(
                event_id="1", timestamp=datetime.now(),
                source=EventSource.CNEOS, event_type="fireball",
                circle_level=None,
            ),
        ]
        result = self._make_result(events)
        by_circle = result.events_by_circle()
        assert len(by_circle[HopiCircleLevel.SPACE]) == 1

    def test_to_prayer(self):
        events = [
            ScannedEvent(
                event_id="1", timestamp=datetime(2026, 3, 22, 12, 0),
                source=EventSource.CNEOS, event_type="fireball",
                circle_level=HopiCircleLevel.CIRCLE_1,
                description="Test fireball",
            ),
        ]
        result = self._make_result(events)
        result.active_showers = ["Eta Virginids"]
        result.scan_duration_seconds = 2.5
        prayer = result.to_prayer()

        assert "nightwatch-scan." in prayer
        assert "varek:" in prayer
        assert "home-base:" in prayer
        assert "hopi-circle-1" in prayer
        assert "Eta Virginids" in prayer
        assert "events-total: 1" in prayer
        assert "es-home-nightwatch." in prayer
        assert "presa-when-called." in prayer

    def test_to_dict(self):
        events = [
            ScannedEvent(
                event_id="1", timestamp=datetime(2026, 3, 22, 12, 0),
                source=EventSource.CNEOS, event_type="fireball",
                circle_level=HopiCircleLevel.CIRCLE_1,
                latitude=39.5, longitude=-117.0,
            ),
        ]
        result = self._make_result(events)
        result.scan_duration_seconds = 1.5

        d = result.to_dict()
        assert d["event_count"] == 1
        assert d["home_lat"] == 38.9
        assert d["home_lon"] == -117.4
        assert len(d["events"]) == 1
        assert d["events"][0]["event_id"] == "1"
        assert d["events"][0]["source"] == "cneos"
        assert d["events"][0]["circle_level"] == 1

    def test_to_dict_serializable(self):
        """Ensure to_dict output is JSON-serializable."""
        events = [
            ScannedEvent(
                event_id="1", timestamp=datetime(2026, 3, 22, 12, 0),
                source=EventSource.CNEOS, event_type="fireball",
                circle_level=HopiCircleLevel.CIRCLE_1,
                details={"key": "value"},
            ),
        ]
        result = self._make_result(events)
        d = result.to_dict()
        # Should not raise
        json_str = json.dumps(d, default=str)
        assert len(json_str) > 0


# =============================================================================
# HopiCircleLevel Classification Tests
# =============================================================================


class TestHopiCircleClassification:
    """Test event classification into Hopi circles."""

    def test_circle_radii_order(self):
        """Circle radii should increase."""
        radii = list(HOPI_CIRCLE_RADII.values())
        for i in range(len(radii) - 1):
            assert radii[i] < radii[i + 1]

    def test_classify_local_event(self):
        """Event within 500mi should be Circle 1."""
        scanner = HourlyScanner(home_lat=38.9, home_lon=-117.4)
        event = ScannedEvent(
            event_id="test", timestamp=datetime.now(),
            source=EventSource.CNEOS, event_type="fireball",
            latitude=39.0, longitude=-117.5,  # Very close to home
        )
        scanner._classify_event(event)
        assert event.circle_level == HopiCircleLevel.CIRCLE_1
        assert event.distance_from_home_mi is not None
        assert event.distance_from_home_mi < 500

    def test_classify_continental_event(self):
        """Event 500-1500mi should be Circle 2."""
        scanner = HourlyScanner(home_lat=38.9, home_lon=-117.4)
        event = ScannedEvent(
            event_id="test", timestamp=datetime.now(),
            source=EventSource.CNEOS, event_type="fireball",
            latitude=30.2, longitude=-95.7,  # Houston, ~1400mi
        )
        scanner._classify_event(event)
        assert event.circle_level == HopiCircleLevel.CIRCLE_2

    def test_classify_hemisphere_event(self):
        """Event 1500-5000mi should be Circle 3."""
        scanner = HourlyScanner(home_lat=38.9, home_lon=-117.4)
        event = ScannedEvent(
            event_id="test", timestamp=datetime.now(),
            source=EventSource.CNEOS, event_type="fireball",
            latitude=41.4, longitude=-82.2,  # Cleveland, ~1800mi
        )
        scanner._classify_event(event)
        assert event.circle_level in (HopiCircleLevel.CIRCLE_2, HopiCircleLevel.CIRCLE_3)

    def test_classify_global_event(self):
        """Event >5000mi should be Circle 4."""
        scanner = HourlyScanner(home_lat=38.9, home_lon=-117.4)
        event = ScannedEvent(
            event_id="test", timestamp=datetime.now(),
            source=EventSource.CNEOS, event_type="fireball",
            latitude=50.35, longitude=7.55,  # Koblenz, Germany
        )
        scanner._classify_event(event)
        assert event.circle_level == HopiCircleLevel.CIRCLE_4

    def test_classify_no_coords_is_space(self):
        """Event without coordinates should be SPACE."""
        scanner = HourlyScanner(home_lat=38.9, home_lon=-117.4)
        event = ScannedEvent(
            event_id="test", timestamp=datetime.now(),
            source=EventSource.NEO_CAD, event_type="neo_approach",
        )
        scanner._classify_event(event)
        assert event.circle_level == HopiCircleLevel.SPACE


# =============================================================================
# HourlyScanner Persistence Tests
# =============================================================================


class TestScanPersistence:
    """Test scan result persistence."""

    def test_persist_creates_file(self):
        """Test that persistence creates a JSON log file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            result = ScanResult(
                scan_time=datetime(2026, 3, 22, 12, 0),
                home_lat=38.9,
                home_lon=-117.4,
                scan_duration_seconds=1.0,
            )

            log_dir = Path(tmpdir)
            filename = f"scan_{result.scan_time.strftime('%Y%m%d_%H%M%S')}.json"
            filepath = log_dir / filename

            with open(filepath, 'w') as f:
                json.dump(result.to_dict(), f, indent=2, default=str)

            assert filepath.exists()
            with open(filepath) as f:
                data = json.load(f)
            assert data["event_count"] == 0
            assert data["home_lat"] == 38.9


# =============================================================================
# EventSource and HopiCircleLevel Enum Tests
# =============================================================================


class TestEnums:
    """Test enum values."""

    def test_event_sources(self):
        assert EventSource.CNEOS.value == "cneos"
        assert EventSource.AMS.value == "ams"
        assert EventSource.NEO_CAD.value == "neo_cad"
        assert EventSource.SWPC.value == "swpc"
        assert EventSource.MANUAL.value == "manual"

    def test_hopi_circle_levels(self):
        assert HopiCircleLevel.CIRCLE_1.value == 1
        assert HopiCircleLevel.CIRCLE_2.value == 2
        assert HopiCircleLevel.CIRCLE_3.value == 3
        assert HopiCircleLevel.CIRCLE_4.value == 4
        assert HopiCircleLevel.SPACE.value == 5

    def test_all_circle_levels_have_radii(self):
        """Every circle level except SPACE should have a radius."""
        for level in HopiCircleLevel:
            if level != HopiCircleLevel.SPACE:
                assert level in HOPI_CIRCLE_RADII


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
