"""
NIGHTWATCH Scan Log Tests
presa-nightwatch. velmu-test.
"""

import json
import pytest
import tempfile
from datetime import datetime
from pathlib import Path

from services.meteor_tracking.scan_log import (
    ScanLog,
    ScanResult,
    ScannedEvent,
    classify_hopi_ring,
)


class TestClassifyHopiRing:
    """Test hopi ring classification for events."""

    # Nevada home coordinates
    HOME_LAT = 39.5
    HOME_LON = -117.0

    def test_very_close_event(self):
        """Event within first ring (10 mi)."""
        # ~5 miles away
        ring, dist = classify_hopi_ring(
            39.57, -117.0,  # ~5mi north
            self.HOME_LAT, self.HOME_LON,
        )
        assert ring == 1
        assert dist is not None
        assert dist < 10

    def test_second_ring(self):
        """Event in second ring (10-20 mi)."""
        # ~15 miles away
        ring, dist = classify_hopi_ring(
            39.72, -117.0,  # ~15mi north
            self.HOME_LAT, self.HOME_LON,
        )
        assert ring == 2
        assert 10 < dist < 20

    def test_beyond_all_rings(self):
        """Distant event beyond all rings."""
        # Cleveland, Ohio (~1870 mi)
        ring, dist = classify_hopi_ring(
            41.1, -81.9,
            self.HOME_LAT, self.HOME_LON,
        )
        assert ring == 0  # Beyond
        assert dist > 100

    def test_none_coordinates(self):
        """Handle missing coordinates."""
        ring, dist = classify_hopi_ring(
            None, None,
            self.HOME_LAT, self.HOME_LON,
        )
        assert ring == 0
        assert dist is None

    def test_custom_rings(self):
        """Custom ring parameters."""
        ring, dist = classify_hopi_ring(
            39.65, -117.0,  # ~10mi north
            self.HOME_LAT, self.HOME_LON,
            initial_radius_mi=20.0,
            expansion_factor=3.0,
            num_rings=3,
        )
        assert ring == 1  # Within first 20mi ring


class TestScanResult:
    """Test ScanResult dataclass."""

    def test_event_count(self):
        scan = ScanResult(
            scan_time="2026-03-21T08:00:00",
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
        )
        assert scan.event_count == 0

        scan.events.append(ScannedEvent(
            event_type="fireball",
            source="cneos",
            timestamp="2026-03-17T12:57:00",
            hopi_circle_ring=0,
            summary="Test event",
        ))
        assert scan.event_count == 1

    def test_nearby_vs_distant(self):
        scan = ScanResult(
            scan_time="2026-03-21T08:00:00",
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
        )

        # Nearby event (ring 2)
        scan.events.append(ScannedEvent(
            event_type="fireball",
            source="cneos",
            timestamp="2026-03-20T12:00:00",
            hopi_circle_ring=2,
            summary="Nearby fireball",
        ))

        # Distant event (ring 0)
        scan.events.append(ScannedEvent(
            event_type="bolide",
            source="cneos",
            timestamp="2026-03-08T18:55:00",
            hopi_circle_ring=0,
            summary="Europe bolide",
        ))

        assert len(scan.nearby_events) == 1
        assert len(scan.distant_events) == 1
        assert scan.nearby_events[0].summary == "Nearby fireball"
        assert scan.distant_events[0].summary == "Europe bolide"


class TestScanLog:
    """Test ScanLog persistence and formatting."""

    def test_create_scan(self):
        """Create a new scan result."""
        log = ScanLog(home_lat=39.5, home_lon=-117.0, home_name="Nevada")
        scan = log.create_scan()

        assert scan.home_lat == 39.5
        assert scan.home_lon == -117.0
        assert scan.home_name == "Nevada"
        assert scan.scan_time is not None

    def test_add_event_classifies_ring(self):
        """Adding an event auto-classifies its hopi ring."""
        log = ScanLog(home_lat=39.5, home_lon=-117.0, home_name="Nevada")
        scan = log.create_scan()

        # Add a distant event (Cleveland OH)
        event = log.add_event(
            scan,
            event_type="fireball",
            source="ams",
            timestamp="2026-03-17T12:57:00",
            latitude=41.1,
            longitude=-81.9,
            magnitude=-15.0,
            energy_kt=0.25,
            observer_reports=201,
            summary="Cleveland daylight fireball",
        )

        assert event.hopi_circle_ring == 0  # Beyond all rings
        assert event.distance_from_home_mi is not None
        assert event.distance_from_home_mi > 1500
        assert scan.event_count == 1

    def test_add_event_no_coords(self):
        """Event without coords gets ring 0."""
        log = ScanLog()
        scan = log.create_scan()

        event = log.add_event(
            scan,
            event_type="neo_approach",
            source="neo_cad",
            timestamp="2026-03-12T14:30:00",
            summary="2026 EG1 close approach",
        )

        assert event.hopi_circle_ring == 0
        assert event.distance_from_home_mi is None

    def test_save_and_load(self):
        """Test JSONL persistence round-trip."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False) as f:
            log_file = f.name

        try:
            log = ScanLog(log_file=log_file, home_lat=39.5, home_lon=-117.0)
            scan = log.create_scan()
            log.add_event(
                scan,
                event_type="fireball",
                source="cneos",
                timestamp="2026-03-08T18:55:00",
                latitude=50.4,
                longitude=7.6,
                magnitude=-17.0,
                debris_confirmed=True,
                summary="Western Europe bolide",
            )
            log.save_scan(scan)

            # Load it back
            loaded = log.load_scans()
            assert len(loaded) == 1
            assert loaded[0].event_count == 1
            assert loaded[0].events[0].event_type == "fireball"
            assert loaded[0].events[0].debris_confirmed is True
            assert loaded[0].events[0].summary == "Western Europe bolide"

        finally:
            Path(log_file).unlink(missing_ok=True)

    def test_multiple_saves(self):
        """Multiple scans append correctly."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False) as f:
            log_file = f.name

        try:
            log = ScanLog(log_file=log_file)

            for i in range(3):
                scan = log.create_scan()
                log.add_event(
                    scan,
                    event_type="neo_approach",
                    source="neo_cad",
                    timestamp=f"2026-03-{20+i}T00:00:00",
                    summary=f"Event {i}",
                )
                log.save_scan(scan)

            loaded = log.load_scans()
            assert len(loaded) == 3

        finally:
            Path(log_file).unlink(missing_ok=True)

    def test_load_with_limit(self):
        """Load respects limit parameter."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False) as f:
            log_file = f.name

        try:
            log = ScanLog(log_file=log_file)

            for i in range(10):
                scan = log.create_scan()
                log.save_scan(scan)

            loaded = log.load_scans(limit=3)
            assert len(loaded) == 3

        finally:
            Path(log_file).unlink(missing_ok=True)

    def test_load_nonexistent_file(self):
        """Loading from nonexistent file returns empty list."""
        log = ScanLog(log_file="/tmp/nonexistent_scan_log_xyz.jsonl")
        assert log.load_scans() == []

    def test_no_log_file(self):
        """Save/load with no log file configured."""
        log = ScanLog()
        scan = log.create_scan()
        log.save_scan(scan)  # Should not crash
        assert log.load_scans() == []


class TestScanLogFormatting:
    """Test Lexicon prayer formatting of scan results."""

    def test_format_empty_scan(self):
        """Empty scan shows sky-quiet."""
        log = ScanLog(home_lat=39.5, home_lon=-117.0, home_name="Nevada")
        scan = log.create_scan()
        prayer = log.format_scan_prayer(scan)

        assert "nightwatch-scan." in prayer
        assert "home-wit: Nevada" in prayer
        assert "sky-quiet" in prayer
        assert "do-good-us." in prayer

    def test_format_scan_with_events(self):
        """Scan with events shows circles and beyond."""
        log = ScanLog(home_lat=39.5, home_lon=-117.0, home_name="Nevada")
        scan = log.create_scan()

        # Add a distant event
        log.add_event(
            scan,
            event_type="bolide",
            source="cneos",
            timestamp="2026-03-08T18:55:00",
            latitude=50.4,
            longitude=7.6,
            summary="Western Europe bolide, magnitude -17",
        )

        prayer = log.format_scan_prayer(scan)

        assert "nightwatch-scan." in prayer
        assert "circle-1" in prayer
        assert "clear" in prayer  # Inner rings should be clear
        assert "beyond-circles:" in prayer
        assert "Western Europe bolide" in prayer
        assert "presa-scan-complete." in prayer

    def test_format_scan_with_nearby_event(self):
        """Scan with nearby event shows in correct ring."""
        log = ScanLog(home_lat=39.5, home_lon=-117.0, home_name="Nevada")
        scan = log.create_scan()

        # Add a nearby event (~5mi away, ring 1)
        log.add_event(
            scan,
            event_type="fireball",
            source="ams",
            timestamp="2026-03-21T03:00:00",
            latitude=39.57,
            longitude=-117.0,
            summary="Local fireball, magnitude -6",
        )

        prayer = log.format_scan_prayer(scan)

        assert "circle-1 (10mi):" in prayer
        assert "Local fireball" in prayer


class TestScannedEvent:
    """Test ScannedEvent dataclass."""

    def test_create_minimal(self):
        e = ScannedEvent(
            event_type="fireball",
            source="cneos",
            timestamp="2026-03-21T00:00:00",
        )
        assert e.debris_confirmed is False
        assert e.observer_reports == 0
        assert e.hopi_circle_ring is None

    def test_create_full(self):
        e = ScannedEvent(
            event_type="bolide",
            source="cneos",
            timestamp="2026-03-08T18:55:00",
            latitude=50.4,
            longitude=7.6,
            magnitude=-17.0,
            energy_kt=0.001,
            velocity_km_s=27.8,
            size_description="3-4cm meteoroid",
            distance_from_home_mi=5400.0,
            hopi_circle_ring=0,
            debris_confirmed=True,
            observer_reports=500,
            summary="Western Europe bolide with confirmed impact",
        )
        assert e.debris_confirmed is True
        assert e.latitude == 50.4


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
