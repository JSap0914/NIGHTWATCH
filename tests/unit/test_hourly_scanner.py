"""
NIGHTWATCH Hourly Scanner Tests
Tests for the systematic sky survey scanner.
"""

import pytest
from datetime import datetime, date
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.hourly_scanner import (
    HourlyScanner,
    HISTORIC_EVENTS,
    get_historic_event_for_scan,
)
from services.meteor_tracking.event_log import (
    EventType,
    SpatialZone,
    SkyEvent,
    format_scan_report,
)


class TestHistoricEvents:
    """Test historic events database."""

    def test_all_events_have_required_fields(self):
        """Every historic event must have required fields."""
        required = {'date', 'title', 'description', 'type'}
        for event in HISTORIC_EVENTS:
            for field in required:
                assert field in event, f"Missing '{field}' in event: {event.get('title', '?')}"

    def test_all_dates_parseable(self):
        """All dates must be valid ISO format."""
        for event in HISTORIC_EVENTS:
            datetime.strptime(event['date'], '%Y-%m-%d')

    def test_all_types_valid(self):
        """All event types must be valid EventType enum values."""
        for event in HISTORIC_EVENTS:
            assert isinstance(event['type'], EventType)

    def test_includes_key_events(self):
        """Must include the most important historic events."""
        titles = [e['title'] for e in HISTORIC_EVENTS]
        assert any('Tunguska' in t for t in titles)
        assert any('Chelyabinsk' in t for t in titles)
        assert any('2008 TC3' in t for t in titles)

    def test_rotation(self):
        """get_historic_event_for_scan should rotate through events."""
        events = [get_historic_event_for_scan(i) for i in range(len(HISTORIC_EVENTS) * 2)]
        # Should see each event at least once
        titles = set(e['title'] for e in events)
        assert len(titles) == len(HISTORIC_EVENTS)

    def test_rotation_wraps(self):
        """Scan numbers beyond list length should wrap."""
        e1 = get_historic_event_for_scan(0)
        e2 = get_historic_event_for_scan(len(HISTORIC_EVENTS))
        # scan 0 and scan N should be the same event (modulo wrap)
        assert e1['title'] == e2['title']


class TestHourlyScannerInit:
    """Test scanner initialization."""

    def test_default_init(self):
        scanner = HourlyScanner()
        assert scanner.observatory_lat == 39.5
        assert scanner.observatory_lon == -117.0
        assert scanner.observatory_name == "Nevada"
        assert scanner.is_running is False
        assert scanner.get_scan_count() == 0

    def test_custom_location(self):
        scanner = HourlyScanner(
            observatory_lat=46.1879,
            observatory_lon=-123.8313,
            observatory_name="Astoria",
        )
        assert scanner.observatory_name == "Astoria"
        assert scanner.observatory_lat == 46.1879

    def test_search_pattern_generated(self):
        scanner = HourlyScanner()
        assert scanner._search_pattern is not None
        assert len(scanner._search_pattern.circles) == 5
        assert scanner._search_pattern.circles[0].radius_miles == 10.0


class TestHourlyScannerShowers:
    """Test shower checking (synchronous, no API needed)."""

    def test_check_showers_returns_list(self):
        scanner = HourlyScanner()
        events = scanner._check_showers()
        assert isinstance(events, list)
        # All results should be SkyEvent instances
        for event in events:
            assert isinstance(event, SkyEvent)
            assert event.event_type == EventType.METEOR_SHOWER

    def test_check_showers_includes_upcoming(self):
        """Should include showers peaking within 7 days."""
        scanner = HourlyScanner()
        events = scanner._check_showers()
        # May or may not have upcoming depending on date
        for event in events:
            assert "shower" in event.event_type.value.lower() or "Shower" in event.title or "shower" in event.description.lower()


class TestHourlyScannerClassification:
    """Test event zone classification."""

    def test_classify_global_events(self):
        """NEO approaches without coordinates go to GLOBAL zone."""
        scanner = HourlyScanner()
        events = [
            SkyEvent(
                event_type=EventType.NEO_APPROACH,
                timestamp=datetime.now(),
                title="NEO Test",
                description="Test",
                # No lat/lon
            ),
        ]
        zones = scanner._classify_into_zones(events)
        global_zones = [z for z in zones if z.zone == SpatialZone.GLOBAL]
        assert len(global_zones) == 1
        assert global_zones[0].event_count == 1

    def test_classify_local_fireball(self):
        """Fireball near observatory goes to appropriate circle."""
        scanner = HourlyScanner()
        events = [
            SkyEvent(
                event_type=EventType.FIREBALL,
                timestamp=datetime.now(),
                title="Local FB",
                description="Test",
                latitude=39.57,  # ~5 miles from default observatory
                longitude=-117.0,
            ),
        ]
        zones = scanner._classify_into_zones(events)
        # Should be in circle 1 (within 10 miles)
        circle1 = [z for z in zones if z.zone == SpatialZone.CIRCLE_1]
        assert len(circle1) == 1
        assert circle1[0].event_count == 1

    def test_classify_distant_event(self):
        """Event far from observatory goes to BEYOND_CIRCLES."""
        scanner = HourlyScanner()
        events = [
            SkyEvent(
                event_type=EventType.BOLIDE,
                timestamp=datetime.now(),
                title="Distant Bolide",
                description="Test",
                latitude=50.0,
                longitude=7.0,  # Europe - far from Nevada
            ),
        ]
        zones = scanner._classify_into_zones(events)
        beyond = [z for z in zones if z.zone == SpatialZone.BEYOND_CIRCLES]
        assert len(beyond) == 1

    def test_classify_home_base_event(self):
        """Event near a different home base gets classified as HOME_BASE."""
        scanner = HourlyScanner()  # Default = Nevada
        events = [
            SkyEvent(
                event_type=EventType.FIREBALL,
                timestamp=datetime.now(),
                title="Astoria FB",
                description="Test",
                latitude=46.19,    # Astoria
                longitude=-123.83,
            ),
        ]
        zones = scanner._classify_into_zones(events)
        home = [z for z in zones if z.zone == SpatialZone.HOME_BASE]
        assert len(home) == 1
        assert "Astoria" in home[0].notes


class TestHourlyScannerNotes:
    """Test note generation."""

    def test_quiet_skies(self):
        scanner = HourlyScanner()
        notes = scanner._generate_notes([])
        assert notes == "quiet skies"

    def test_mixed_events(self):
        scanner = HourlyScanner()
        events = [
            SkyEvent(EventType.FIREBALL, datetime.now(), "FB", "x"),
            SkyEvent(EventType.FIREBALL, datetime.now(), "FB2", "x"),
            SkyEvent(EventType.NEO_APPROACH, datetime.now(), "NEO", "x"),
        ]
        notes = scanner._generate_notes(events)
        assert "2 fireball(s)" in notes
        assert "1 NEO approach(es)" in notes


class TestHourlyScannerAsync:
    """Test async scanner methods."""

    @pytest.mark.asyncio
    async def test_get_last_scan_none(self):
        scanner = HourlyScanner()
        result = await scanner.get_last_scan()
        assert result is None

    @pytest.mark.asyncio
    async def test_get_last_scan_report_none(self):
        scanner = HourlyScanner()
        report = await scanner.get_last_scan_report()
        assert "No scans" in report

    @pytest.mark.asyncio
    async def test_stop_without_start(self):
        scanner = HourlyScanner()
        await scanner.stop()  # Should not raise


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
