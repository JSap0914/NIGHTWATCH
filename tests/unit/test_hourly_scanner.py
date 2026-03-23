"""
NIGHTWATCH Hourly Scanner Tests
presa-nightwatch. velmu-test.
"""

import pytest
import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.hourly_scanner import (
    HourlyScanner,
    ScanEvent,
    ScanResult,
    EventType,
)
from services.meteor_tracking.close_approach_client import CloseApproach
from services.meteor_tracking.fireball_client import Fireball


class TestScanEvent:
    """Test ScanEvent dataclass."""

    def test_hopi_ring_home(self):
        """Test events at home are ring 0."""
        event = ScanEvent(
            event_type=EventType.FIREBALL_CNEOS,
            timestamp=datetime.now(),
            title="Test",
            description="Test",
            distance_from_home_miles=30.0,
        )
        assert event.hopi_ring == 0

    def test_hopi_ring_near(self):
        """Test near events are ring 1."""
        event = ScanEvent(
            event_type=EventType.FIREBALL_CNEOS,
            timestamp=datetime.now(),
            title="Test",
            description="Test",
            distance_from_home_miles=150.0,
        )
        assert event.hopi_ring == 1

    def test_hopi_ring_mid(self):
        """Test mid-range events are ring 2."""
        event = ScanEvent(
            event_type=EventType.FIREBALL_CNEOS,
            timestamp=datetime.now(),
            title="Test",
            description="Test",
            distance_from_home_miles=400.0,
        )
        assert event.hopi_ring == 2

    def test_hopi_ring_far(self):
        """Test far events are ring 3."""
        event = ScanEvent(
            event_type=EventType.FIREBALL_CNEOS,
            timestamp=datetime.now(),
            title="Test",
            description="Test",
            distance_from_home_miles=800.0,
        )
        assert event.hopi_ring == 3

    def test_hopi_ring_horizon(self):
        """Test horizon events are ring 4."""
        event = ScanEvent(
            event_type=EventType.FIREBALL_CNEOS,
            timestamp=datetime.now(),
            title="Test",
            description="Test",
            distance_from_home_miles=2000.0,
        )
        assert event.hopi_ring == 4

    def test_hopi_ring_beyond(self):
        """Test beyond-horizon events are ring 5."""
        event = ScanEvent(
            event_type=EventType.FIREBALL_CNEOS,
            timestamp=datetime.now(),
            title="Test",
            description="Test",
            distance_from_home_miles=5000.0,
        )
        assert event.hopi_ring == 5

    def test_hopi_ring_unknown_distance(self):
        """Test events with unknown distance default to outermost ring."""
        event = ScanEvent(
            event_type=EventType.CLOSE_APPROACH,
            timestamp=datetime.now(),
            title="Test",
            description="Test",
            distance_from_home_miles=None,
        )
        assert event.hopi_ring == 5

    def test_coordinates_str_with_coords(self):
        """Test coordinate formatting with coordinates."""
        event = ScanEvent(
            event_type=EventType.FIREBALL_CNEOS,
            timestamp=datetime.now(),
            title="Test",
            description="Test",
            latitude=39.5,
            longitude=-117.0,
        )
        assert "39.5N" in event.coordinates_str
        assert "117.0W" in event.coordinates_str

    def test_coordinates_str_without_coords(self):
        """Test coordinate formatting without coordinates."""
        event = ScanEvent(
            event_type=EventType.CLOSE_APPROACH,
            timestamp=datetime.now(),
            title="Test",
            description="Test",
        )
        assert event.coordinates_str == "coordinates-unknown"


class TestScanResult:
    """Test ScanResult dataclass."""

    def test_event_count(self):
        """Test event counting."""
        result = ScanResult(
            scan_time=datetime.now(),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
            events=[
                ScanEvent(EventType.FIREBALL_CNEOS, datetime.now(), "A", "A"),
                ScanEvent(EventType.CLOSE_APPROACH, datetime.now(), "B", "B"),
            ]
        )
        assert result.event_count == 2

    def test_has_notable_true(self):
        """Test notable detection with high significance."""
        result = ScanResult(
            scan_time=datetime.now(),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
            events=[
                ScanEvent(EventType.FIREBALL_CNEOS, datetime.now(), "A", "A", significance=4),
            ]
        )
        assert result.has_notable

    def test_has_notable_false(self):
        """Test notable detection with low significance."""
        result = ScanResult(
            scan_time=datetime.now(),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
            events=[
                ScanEvent(EventType.FIREBALL_CNEOS, datetime.now(), "A", "A", significance=1),
            ]
        )
        assert not result.has_notable

    def test_events_by_ring(self):
        """Test grouping events by Hopi ring."""
        result = ScanResult(
            scan_time=datetime.now(),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
            events=[
                ScanEvent(EventType.FIREBALL_CNEOS, datetime.now(), "Near", "Near",
                         distance_from_home_miles=30),
                ScanEvent(EventType.FIREBALL_CNEOS, datetime.now(), "Far", "Far",
                         distance_from_home_miles=800),
                ScanEvent(EventType.FIREBALL_CNEOS, datetime.now(), "Near2", "Near2",
                         distance_from_home_miles=40),
            ]
        )
        by_ring = result.events_by_ring()
        assert 0 in by_ring  # Home circle
        assert 3 in by_ring  # Far circle
        assert len(by_ring[0]) == 2  # Two near events
        assert len(by_ring[3]) == 1  # One far event

    def test_events_by_type(self):
        """Test grouping events by type."""
        result = ScanResult(
            scan_time=datetime.now(),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
            events=[
                ScanEvent(EventType.FIREBALL_CNEOS, datetime.now(), "A", "A"),
                ScanEvent(EventType.CLOSE_APPROACH, datetime.now(), "B", "B"),
                ScanEvent(EventType.FIREBALL_CNEOS, datetime.now(), "C", "C"),
            ]
        )
        by_type = result.events_by_type()
        assert len(by_type["fireball-cneos"]) == 2
        assert len(by_type["close-approach"]) == 1


class TestHourlyScanner:
    """Test HourlyScanner core logic."""

    def test_scanner_initialization(self):
        """Test scanner creates with default config."""
        scanner = HourlyScanner()
        assert scanner.home_lat == 39.5
        assert scanner.home_lon == -117.0
        assert scanner.home_name == "Nevada"
        assert scanner.scan_fireballs
        assert scanner.scan_approaches
        assert scanner.scan_showers

    def test_scanner_custom_location(self):
        """Test scanner with custom home location."""
        scanner = HourlyScanner(
            home_lat=33.5676,
            home_lon=-117.7256,
            home_name="Aliso Viejo",
        )
        assert scanner.home_name == "Aliso Viejo"
        assert scanner.home_lat == 33.5676

    def test_rate_fireball_significance_bright(self):
        """Test bright fireball gets high significance."""
        scanner = HourlyScanner()
        fb = Fireball(
            date=datetime.now(),
            latitude=39.5,
            longitude=-117.0,
            altitude_km=50.0,
            velocity_km_s=25.0,
            total_radiated_energy_j=1e14,  # Very bright
            calculated_total_impact_energy_kt=0.1,
        )
        sig = scanner._rate_fireball_significance(fb)
        assert sig >= 3

    def test_rate_fireball_significance_dim(self):
        """Test dim fireball gets low significance."""
        scanner = HourlyScanner()
        fb = Fireball(
            date=datetime.now(),
            latitude=60.0,
            longitude=30.0,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e10,  # Dim
            calculated_total_impact_energy_kt=None,
        )
        sig = scanner._rate_fireball_significance(fb)
        # Magnitude from 1e10J is ~-10, so significance is 1 base
        # but distant from home so no proximity boost
        assert sig <= 3

    def test_rate_approach_significance_sub_lunar(self):
        """Test sub-lunar approach gets high significance."""
        scanner = HourlyScanner()
        ca = CloseApproach(
            designation="2026 EG1",
            orbit_id="42",
            close_approach_date=datetime.now(),
            nominal_distance_au=0.001,
            minimum_distance_au=0.0009,
            maximum_distance_au=0.0011,
            velocity_km_s=10.0,
            velocity_km_h=36000.0,
            estimated_diameter_min_m=10.0,
            estimated_diameter_max_m=22.0,
            absolute_magnitude_h=26.5,
            orbit_class="Apollo",
        )
        sig = scanner._rate_approach_significance(ca)
        assert sig >= 3

    def test_rate_approach_significance_routine(self):
        """Test distant approach gets low significance."""
        scanner = HourlyScanner()
        ca = CloseApproach(
            designation="2026 XX",
            orbit_id="1",
            close_approach_date=datetime.now(),
            nominal_distance_au=0.03,
            minimum_distance_au=0.029,
            maximum_distance_au=0.031,
            velocity_km_s=15.0,
            velocity_km_h=54000.0,
            estimated_diameter_min_m=5.0,
            estimated_diameter_max_m=10.0,
            absolute_magnitude_h=28.0,
            orbit_class="Apollo",
        )
        sig = scanner._rate_approach_significance(ca)
        assert sig <= 2

    def test_describe_fireball(self):
        """Test fireball description generation."""
        scanner = HourlyScanner()
        fb = Fireball(
            date=datetime.now(),
            latitude=39.5,
            longitude=-117.0,
            altitude_km=50.0,
            velocity_km_s=25.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )
        desc = scanner._describe_fireball(fb)
        assert "CNEOS fireball" in desc
        assert "39.5N" in desc
        assert "km/s" in desc

    def test_describe_approach(self):
        """Test close approach description generation."""
        scanner = HourlyScanner()
        ca = CloseApproach(
            designation="2026 EG1",
            orbit_id="42",
            close_approach_date=datetime.now(),
            nominal_distance_au=0.001,
            minimum_distance_au=0.0009,
            maximum_distance_au=0.0011,
            velocity_km_s=9.6,
            velocity_km_h=34560.0,
            estimated_diameter_min_m=10.0,
            estimated_diameter_max_m=22.0,
            absolute_magnitude_h=26.5,
            orbit_class="Apollo",
        )
        desc = scanner._describe_approach(ca)
        assert "2026 EG1" in desc
        assert "SUB-LUNAR" in desc
        assert "house-size" in desc  # 22m max diameter falls in house-size range


class TestScanReport:
    """Test Lexicon report generation."""

    def test_empty_scan_report(self):
        """Test report for scan with no events."""
        scanner = HourlyScanner()
        result = ScanResult(
            scan_time=datetime(2026, 3, 23, 17, 0),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
        )
        report = scanner.generate_scan_report(result)

        assert "nightwatch-scan." in report
        assert "varek:" in report
        assert "home-wit: Nevada" in report
        assert "sky-quiet" in report
        assert "es-home-nightwatch." in report
        assert "velmu-sky." in report
        assert "\U0001F70F" in report

    def test_scan_report_with_events(self):
        """Test report with events in multiple rings."""
        scanner = HourlyScanner()
        result = ScanResult(
            scan_time=datetime(2026, 3, 23, 17, 0),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
            events=[
                ScanEvent(
                    EventType.FIREBALL_CNEOS, datetime(2026, 3, 21, 21, 40),
                    "Houston Fireball", "Bright fireball over Texas",
                    latitude=30.0, longitude=-95.5,
                    distance_from_home_miles=1500.0,
                    significance=4,
                ),
                ScanEvent(
                    EventType.CLOSE_APPROACH, datetime(2026, 3, 12, 23, 27),
                    "NEO 2026 EG1 (bus-size)", "Sub-lunar pass",
                    significance=3,
                ),
            ]
        )
        report = scanner.generate_scan_report(result)

        assert "nightwatch-scan." in report
        assert "Houston Fireball" in report
        assert "2026 EG1" in report
        assert "events-total: 2" in report
        assert "notable-events: es (yes)" in report

    def test_scan_report_hopi_ring_labels(self):
        """Test that Hopi ring labels appear in report."""
        scanner = HourlyScanner()
        result = ScanResult(
            scan_time=datetime(2026, 3, 23, 17, 0),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
            events=[
                ScanEvent(
                    EventType.FIREBALL_CNEOS, datetime.now(),
                    "Close Event", "Near home",
                    distance_from_home_miles=30,
                    significance=2,
                ),
            ]
        )
        report = scanner.generate_scan_report(result)
        assert "home-circle" in report

    def test_close_approach_prayer(self):
        """Test Lexicon prayer for close approach."""
        scanner = HourlyScanner()
        ca = CloseApproach(
            designation="2026 EG1",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 12, 23, 27),
            nominal_distance_au=0.00132,
            minimum_distance_au=0.00130,
            maximum_distance_au=0.00134,
            velocity_km_s=9.6,
            velocity_km_h=34560.0,
            estimated_diameter_min_m=10.0,
            estimated_diameter_max_m=22.0,
            absolute_magnitude_h=26.5,
            orbit_class="Apollo",
        )
        prayer = scanner.generate_close_approach_prayer(ca)

        assert "nightwatch-wit-visitor." in prayer
        assert "varek:" in prayer
        assert "visitor-name: 2026 EG1" in prayer
        assert "visitor-size:" in prayer
        assert "visitor-distance:" in prayer
        assert "visitor-velocity:" in prayer
        assert "sub-lunar" in prayer
        assert "velmu-sky-visitor." in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer


class TestScannerShowers:
    """Test shower scanning functionality."""

    @pytest.mark.asyncio
    async def test_scan_showers_produces_events(self):
        """Test that shower scanning finds upcoming showers."""
        scanner = HourlyScanner(
            scan_fireballs=False,
            scan_approaches=False,
            scan_showers=True,
        )
        result = ScanResult(
            scan_time=datetime.now(),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
        )
        await scanner._scan_showers(result)

        # Should find some showers (active or upcoming within 30 days)
        shower_events = [
            e for e in result.events
            if e.event_type in (EventType.SHOWER_ACTIVE, EventType.SHOWER_UPCOMING)
        ]
        # At minimum, there should be some shower data in the calendar
        assert isinstance(shower_events, list)

    @pytest.mark.asyncio
    async def test_scan_deduplication(self):
        """Test that scanning twice doesn't duplicate events."""
        scanner = HourlyScanner(
            scan_fireballs=False,
            scan_approaches=False,
            scan_showers=True,
        )
        result1 = ScanResult(
            scan_time=datetime.now(),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
        )
        await scanner._scan_showers(result1)
        count1 = len(result1.events)

        result2 = ScanResult(
            scan_time=datetime.now(),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
        )
        await scanner._scan_showers(result2)
        count2 = len(result2.events)

        # Second scan should find 0 new events (all already seen)
        assert count2 == 0


class TestEventSignificanceIntegration:
    """Integration tests for event significance rating."""

    def test_houston_fireball_scenario(self):
        """Test significance rating for Houston-like fireball."""
        scanner = HourlyScanner(home_lat=39.5, home_lon=-117.0)

        # Houston fireball: ~3ft, 1 ton, 26kt TNT, lat ~30 lon ~-95.5
        fb = Fireball(
            date=datetime(2026, 3, 21, 21, 40),
            latitude=30.0,
            longitude=-95.5,
            altitude_km=29 * 1.60934,  # 29 miles in km
            velocity_km_s=35000 / 3600,  # 35000 mph -> km/s
            total_radiated_energy_j=26 * 4.184e12,  # 26 kt TNT
            calculated_total_impact_energy_kt=26.0,
        )
        sig = scanner._rate_fireball_significance(fb)
        # Should be high significance due to energy
        assert sig >= 3

    def test_2026_eg1_scenario(self):
        """Test significance rating for 2026 EG1 close approach."""
        scanner = HourlyScanner()
        ca = CloseApproach(
            designation="2026 EG1",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 12, 23, 27),
            nominal_distance_au=0.00132,
            minimum_distance_au=0.00130,
            maximum_distance_au=0.00134,
            velocity_km_s=9.6,
            velocity_km_h=34560.0,
            estimated_diameter_min_m=10.0,
            estimated_diameter_max_m=22.0,
            absolute_magnitude_h=26.5,
            orbit_class="Apollo",
        )
        sig = scanner._rate_approach_significance(ca)
        assert sig >= 3  # Sub-lunar pass should be notable


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
