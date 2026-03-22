"""
NIGHTWATCH Event Log Tests
Tests for the event logging and Hopi circles classification system.
"""

import json
import os
import pytest
import tempfile
from datetime import datetime, date
from pathlib import Path

from services.meteor_tracking.event_log import (
    EventLog,
    EventType,
    SpatialZone,
    SkyEvent,
    ScanZoneResult,
    HourlyScanResult,
    classify_event_zone,
    is_near_home_base,
    HOME_BASES,
    format_scan_report,
)
from services.meteor_tracking.hopi_circles import generate_hopi_circles


class TestEventType:
    """Test event type enum."""

    def test_all_types_exist(self):
        assert EventType.FIREBALL.value == "fireball"
        assert EventType.NEO_APPROACH.value == "neo_approach"
        assert EventType.METEOR_SHOWER.value == "meteor_shower"
        assert EventType.SPACE_WEATHER.value == "space_weather"
        assert EventType.BOLIDE.value == "bolide"
        assert EventType.HISTORIC_TRACE.value == "historic_trace"
        assert EventType.NO_EVENTS.value == "no_events"


class TestSkyEvent:
    """Test SkyEvent dataclass."""

    def test_has_coordinates(self):
        event = SkyEvent(
            event_type=EventType.FIREBALL,
            timestamp=datetime.now(),
            title="Test",
            description="Test event",
            latitude=39.5,
            longitude=-117.0,
        )
        assert event.has_coordinates is True

    def test_no_coordinates(self):
        event = SkyEvent(
            event_type=EventType.SPACE_WEATHER,
            timestamp=datetime.now(),
            title="Solar flare",
            description="B-class flare",
        )
        assert event.has_coordinates is False

    def test_to_dict(self):
        event = SkyEvent(
            event_type=EventType.NEO_APPROACH,
            timestamp=datetime(2026, 3, 22, 14, 0),
            title="NEO (2026 FZ1)",
            description="Bus-sized asteroid",
            latitude=None,
            longitude=None,
            distance_km=500000,
            velocity_km_s=12.5,
            source="NeoWs",
        )
        d = event.to_dict()
        assert d['event_type'] == "neo_approach"
        assert d['source'] == "NeoWs"
        assert d['distance_km'] == 500000


class TestClassifyEventZone:
    """Test spatial zone classification using Hopi circles."""

    def setup_method(self):
        """Set up common test fixtures."""
        self.center_lat = 39.5
        self.center_lon = -117.0
        self.pattern = generate_hopi_circles(
            self.center_lat, self.center_lon,
            initial_radius_miles=10.0,
            expansion_factor=2.0,
            max_radius_miles=160.0,
            num_circles=5,
        )

    def test_event_at_center(self):
        """Event at observatory = STARTING_COORDS."""
        zone = classify_event_zone(
            39.5, -117.0,
            self.center_lat, self.center_lon,
            self.pattern,
        )
        assert zone == SpatialZone.STARTING_COORDS

    def test_event_in_circle_1(self):
        """Event within 10 miles = CIRCLE_1."""
        # ~5 miles north
        zone = classify_event_zone(
            39.57, -117.0,
            self.center_lat, self.center_lon,
            self.pattern,
        )
        assert zone == SpatialZone.CIRCLE_1

    def test_event_in_circle_2(self):
        """Event at ~15 miles = CIRCLE_2."""
        zone = classify_event_zone(
            39.72, -117.0,
            self.center_lat, self.center_lon,
            self.pattern,
        )
        assert zone == SpatialZone.CIRCLE_2

    def test_event_beyond_all_circles(self):
        """Distant event = BEYOND_CIRCLES."""
        zone = classify_event_zone(
            50.0, -100.0,
            self.center_lat, self.center_lon,
            self.pattern,
        )
        assert zone == SpatialZone.BEYOND_CIRCLES

    def test_no_coordinates_is_global(self):
        """Event without coordinates = GLOBAL."""
        zone = classify_event_zone(
            None, None,
            self.center_lat, self.center_lon,
            self.pattern,
        )
        assert zone == SpatialZone.GLOBAL


class TestIsNearHomeBase:
    """Test home base proximity detection."""

    def test_near_nevada(self):
        name = is_near_home_base(39.5, -117.0)
        assert name == "Nevada"

    def test_near_aliso_viejo(self):
        name = is_near_home_base(33.57, -117.73)
        assert name == "Aliso Viejo"

    def test_near_astoria(self):
        name = is_near_home_base(46.19, -123.83)
        assert name == "Astoria"

    def test_not_near_any_base(self):
        name = is_near_home_base(0.0, 0.0)
        assert name is None

    def test_custom_threshold(self):
        # Just outside default 50 mile threshold
        name = is_near_home_base(40.5, -117.0, threshold_miles=10.0)
        assert name is None


class TestEventLog:
    """Test EventLog persistence."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self.log = EventLog(log_dir=self.tmpdir)

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _make_scan(self, events=None) -> HourlyScanResult:
        """Helper to create a scan result."""
        if events is None:
            events = []

        zones = []
        if events:
            zones.append(ScanZoneResult(
                zone=SpatialZone.GLOBAL,
                zone_radius_miles=None,
                events=events,
            ))

        return HourlyScanResult(
            scan_id="test_scan_001",
            scan_timestamp=datetime(2026, 3, 22, 14, 0),
            observatory_lat=39.5,
            observatory_lon=-117.0,
            observatory_name="Nevada",
            zones=zones,
            total_events=len(events),
            scan_duration_seconds=2.5,
            prayer="es-home-nightwatch.",
            notes="test scan",
        )

    def test_append_and_read_scan(self):
        """Test writing and reading a scan."""
        event = SkyEvent(
            event_type=EventType.NEO_APPROACH,
            timestamp=datetime(2026, 3, 22, 14, 0),
            title="Test NEO",
            description="Test description",
            source="test",
        )
        scan = self._make_scan(events=[event])

        self.log.append_scan(scan)

        scans = self.log.read_scans(datetime(2026, 3, 22))
        assert len(scans) == 1
        assert scans[0].scan_id == "test_scan_001"
        assert scans[0].total_events == 1
        assert len(scans[0].zones) == 1
        assert scans[0].zones[0].events[0].title == "Test NEO"

    def test_append_multiple_scans(self):
        """Test appending multiple scans to the same day."""
        for i in range(3):
            scan = self._make_scan()
            scan.scan_id = f"scan_{i}"
            self.log.append_scan(scan)

        scans = self.log.read_scans(datetime(2026, 3, 22))
        assert len(scans) == 3

    def test_read_empty_day(self):
        """Reading a day with no scans returns empty list."""
        scans = self.log.read_scans(datetime(2026, 1, 1))
        assert scans == []

    def test_get_total_events_today(self):
        """Test counting today's events."""
        event = SkyEvent(
            event_type=EventType.FIREBALL,
            timestamp=datetime.now(),
            title="FB",
            description="test",
        )
        scan = self._make_scan(events=[event])
        scan.scan_timestamp = datetime.now()  # Must be today
        self.log.append_scan(scan)

        total = self.log.get_total_events_today()
        assert total == 1

    def test_log_file_is_jsonl(self):
        """Verify log file format is line-delimited JSON."""
        scan = self._make_scan()
        self.log.append_scan(scan)

        log_file = self.log._log_file_for_date(scan.scan_timestamp)
        with open(log_file, 'r') as f:
            lines = f.readlines()

        assert len(lines) == 1
        data = json.loads(lines[0])
        assert data['scan_id'] == "test_scan_001"


class TestScanZoneResult:
    """Test ScanZoneResult."""

    def test_event_count(self):
        zone = ScanZoneResult(
            zone=SpatialZone.CIRCLE_1,
            zone_radius_miles=10,
            events=[
                SkyEvent(EventType.FIREBALL, datetime.now(), "A", "a"),
                SkyEvent(EventType.FIREBALL, datetime.now(), "B", "b"),
            ],
        )
        assert zone.event_count == 2

    def test_to_dict(self):
        zone = ScanZoneResult(
            zone=SpatialZone.GLOBAL,
            zone_radius_miles=None,
            notes="test",
        )
        d = zone.to_dict()
        assert d['zone'] == "global"
        assert d['event_count'] == 0


class TestFormatScanReport:
    """Test human-readable scan report formatting."""

    def test_format_empty_scan(self):
        scan = HourlyScanResult(
            scan_id="test",
            scan_timestamp=datetime(2026, 3, 22, 14, 0),
            observatory_lat=39.5,
            observatory_lon=-117.0,
            observatory_name="Nevada",
            zones=[
                ScanZoneResult(
                    zone=SpatialZone.STARTING_COORDS,
                    zone_radius_miles=0,
                ),
            ],
            total_events=0,
            scan_duration_seconds=1.5,
        )

        report = format_scan_report(scan)
        assert "NIGHTWATCH HOURLY SCAN" in report
        assert "Nevada" in report
        assert "(clear)" in report

    def test_format_with_events(self):
        scan = HourlyScanResult(
            scan_id="test",
            scan_timestamp=datetime(2026, 3, 22, 14, 0),
            observatory_lat=39.5,
            observatory_lon=-117.0,
            observatory_name="Nevada",
            zones=[
                ScanZoneResult(
                    zone=SpatialZone.STARTING_COORDS,
                    zone_radius_miles=0,
                ),
                ScanZoneResult(
                    zone=SpatialZone.GLOBAL,
                    zone_radius_miles=None,
                    events=[
                        SkyEvent(
                            EventType.NEO_APPROACH,
                            datetime.now(),
                            "NEO (2026 FZ1)",
                            "Bus-sized, 2.1 LD",
                        ),
                    ],
                ),
            ],
            total_events=1,
            scan_duration_seconds=2.0,
            prayer="es-home-nightwatch.",
        )

        report = format_scan_report(scan)
        assert "NEO (2026 FZ1)" in report
        assert "GLOBAL" in report
        assert "Total events: 1" in report
        assert "es-home-nightwatch." in report


class TestHomeBases:
    """Test home bases configuration."""

    def test_all_bases_defined(self):
        assert "Nevada" in HOME_BASES
        assert "Aliso Viejo" in HOME_BASES
        assert "Astoria" in HOME_BASES
        assert "Phoenix" in HOME_BASES
        assert "Las Vegas" in HOME_BASES

    def test_coordinates_reasonable(self):
        """All home bases should be in reasonable lat/lon range."""
        for name, (lat, lon) in HOME_BASES.items():
            assert -90 <= lat <= 90, f"{name} lat out of range"
            assert -180 <= lon <= 180, f"{name} lon out of range"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
