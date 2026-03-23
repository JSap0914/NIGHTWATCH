"""
NIGHTWATCH Hourly Scan Report Tests
presa-nightwatch. velmu-scan.

Tests the hourly scan report system including:
- Event enrichment with distance and hopi circles
- Scan report generation and formatting
- CNEOS lat/lon direction parsing
- Lexicon prayer output
- Report serialization
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.fireball_client import Fireball, CNEOSClient
from services.meteor_tracking.hourly_scan import (
    HourlyScanService,
    HourlyScanConfig,
    ScanReport,
    ScanEvent,
    generate_scan_report_from_events,
)
from services.meteor_tracking.hopi_circles import haversine_miles


# =========================================================================
# Test fixtures — real-world events from March 2026
# =========================================================================

def make_koblenz_fireball() -> Fireball:
    """March 8, 2026 Koblenz meteor — magnitude ~-17, debris confirmed."""
    return Fireball(
        date=datetime(2026, 3, 8, 17, 55, 2),
        latitude=50.3439,  # 50°20'37.8"N
        longitude=7.5477,  # 7°32'51.8"E
        altitude_km=50.0,
        velocity_km_s=27.8,
        total_radiated_energy_j=5e13,  # very bright
        calculated_total_impact_energy_kt=0.001,
    )


def make_akron_fireball() -> Fireball:
    """March 17, 2026 Eastern US fireball — AMS Event 1828-2026."""
    return Fireball(
        date=datetime(2026, 3, 17, 12, 57, 0),
        latitude=41.2,  # Valley City near Akron, OH
        longitude=-81.5,
        altitude_km=48.0,
        velocity_km_s=17.9,
        total_radiated_energy_j=1e12,
        calculated_total_impact_energy_kt=0.25,
    )


def make_nevada_nearby_fireball() -> Fireball:
    """Hypothetical fireball near Nevada observatory."""
    return Fireball(
        date=datetime(2026, 3, 23, 4, 0, 0),
        latitude=39.5,
        longitude=-117.0,
        altitude_km=80.0,
        velocity_km_s=20.0,
        total_radiated_energy_j=1e11,
        calculated_total_impact_energy_kt=0.01,
    )


def make_far_south_fireball() -> Fireball:
    """Fireball in southern hemisphere — should be far from home."""
    return Fireball(
        date=datetime(2026, 3, 20, 10, 0, 0),
        latitude=-33.5,
        longitude=151.2,
        altitude_km=70.0,
        velocity_km_s=30.0,
        total_radiated_energy_j=5e10,
        calculated_total_impact_energy_kt=0.005,
    )


# =========================================================================
# Test ScanEvent
# =========================================================================

class TestScanEvent:
    """Test ScanEvent data class."""

    def test_event_id_from_fireball(self):
        event = ScanEvent(source="cneos", fireball=make_koblenz_fireball())
        assert "20260308" in event.event_id

    def test_event_id_from_ams(self):
        from services.meteor_tracking.fireball_client import AMSFireball
        ams = AMSFireball(
            event_id="1828",
            date=datetime(2026, 3, 17, 12, 57),
            latitude=41.2,
            longitude=-81.5,
            magnitude=-12,
            duration_seconds=7.0,
            num_reports=222,
            direction="SW-NE",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True,
        )
        event = ScanEvent(source="ams", ams_fireball=ams)
        assert event.event_id == "ams_1828"

    def test_coordinates(self):
        event = ScanEvent(source="cneos", fireball=make_koblenz_fireball())
        assert event.latitude == pytest.approx(50.3439)
        assert event.longitude == pytest.approx(7.5477)
        assert "50.3N" in event.coordinates_str

    def test_none_coordinates(self):
        fb = Fireball(
            date=datetime.now(),
            latitude=None, longitude=None,
            altitude_km=None, velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None,
        )
        event = ScanEvent(source="cneos", fireball=fb)
        assert event.latitude is None
        assert event.coordinates_str == "coordinates-unknown"


# =========================================================================
# Test HourlyScanService enrichment
# =========================================================================

class TestEventEnrichment:
    """Test event enrichment with distance, visibility, circles."""

    def setup_method(self):
        self.config = HourlyScanConfig(
            home_lat=38.9,
            home_lon=-117.4,
            home_name="Nevada",
            cneos_enabled=False,
            ams_enabled=False,
        )
        self.scanner = HourlyScanService(self.config)

    def test_nearby_event_distance(self):
        """Nevada-nearby fireball should be within ~50 miles."""
        event = ScanEvent(source="cneos", fireball=make_nevada_nearby_fireball())
        self.scanner._enrich_event(event)

        assert event.distance_from_home_miles is not None
        assert event.distance_from_home_miles < 50

    def test_nearby_event_visible(self):
        """Nearby fireball should be visible from home."""
        event = ScanEvent(source="cneos", fireball=make_nevada_nearby_fireball())
        self.scanner._enrich_event(event)
        assert event.visible_from_home is True

    def test_nearby_event_in_circle(self):
        """Nearby fireball should be in first hopi circle."""
        event = ScanEvent(source="cneos", fireball=make_nevada_nearby_fireball())
        self.scanner._enrich_event(event)
        assert event.hopi_circle_index == 1  # innermost circle

    def test_akron_event_distance(self):
        """Akron OH fireball should be ~1700-2000 miles from Nevada."""
        event = ScanEvent(source="cneos", fireball=make_akron_fireball())
        self.scanner._enrich_event(event)

        assert event.distance_from_home_miles is not None
        assert 1500 < event.distance_from_home_miles < 2200

    def test_akron_event_not_visible(self):
        """Akron fireball at 48km should not be visible from Nevada."""
        event = ScanEvent(source="cneos", fireball=make_akron_fireball())
        self.scanner._enrich_event(event)
        assert event.visible_from_home is False

    def test_koblenz_event_far(self):
        """Koblenz fireball should be very far from Nevada (~5000+ miles)."""
        event = ScanEvent(source="cneos", fireball=make_koblenz_fireball())
        self.scanner._enrich_event(event)

        assert event.distance_from_home_miles is not None
        assert event.distance_from_home_miles > 4000

    def test_koblenz_event_outside_circles(self):
        """Koblenz should be outside all hopi circles (max 5000mi)."""
        event = ScanEvent(source="cneos", fireball=make_koblenz_fireball())
        self.scanner._enrich_event(event)
        assert event.hopi_circle_index is None

    def test_bright_event_gets_search_pattern(self):
        """Very bright fireball should get a debris search pattern."""
        event = ScanEvent(source="cneos", fireball=make_koblenz_fireball())
        self.scanner._enrich_event(event)
        assert event.search_pattern is not None

    def test_dim_event_no_search_pattern(self):
        """Dim fireball should not get a debris search pattern."""
        fb = Fireball(
            date=datetime.now(),
            latitude=40.0, longitude=-117.0,
            altitude_km=80.0, velocity_km_s=20.0,
            total_radiated_energy_j=1e8,  # dim
            calculated_total_impact_energy_kt=0.0001,
        )
        event = ScanEvent(source="cneos", fireball=fb)
        self.scanner._enrich_event(event)
        assert event.search_pattern is None

    def test_null_coordinates_skipped(self):
        """Events without coordinates should be gracefully skipped."""
        fb = Fireball(
            date=datetime.now(),
            latitude=None, longitude=None,
            altitude_km=None, velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None,
        )
        event = ScanEvent(source="cneos", fireball=fb)
        self.scanner._enrich_event(event)
        assert event.distance_from_home_miles is None
        assert event.hopi_circle_index is None
        assert event.visible_from_home is False

    def test_trajectory_for_event_with_velocity(self):
        """Events with velocity should get trajectory estimate."""
        event = ScanEvent(source="cneos", fireball=make_akron_fireball())
        self.scanner._enrich_event(event)
        assert event.trajectory is not None
        assert event.trajectory.velocity_km_s == 17.9


# =========================================================================
# Test generate_scan_report_from_events
# =========================================================================

class TestScanReportGeneration:
    """Test scan report generation from pre-fetched events."""

    def test_empty_report(self):
        """Empty event list should produce valid report."""
        report = generate_scan_report_from_events([])
        assert report.event_count == 0
        assert len(report.events_in_circles) == 0
        assert len(report.events_at_home) == 0

    def test_report_with_real_events(self):
        """Report with March 2026 events should categorize correctly."""
        events = [
            make_koblenz_fireball(),
            make_akron_fireball(),
            make_nevada_nearby_fireball(),
            make_far_south_fireball(),
        ]
        report = generate_scan_report_from_events(events)

        assert report.event_count == 4
        assert report.home_name == "Nevada"
        assert report.home_lat == 38.9

        # Nevada-nearby should be in circles and visible
        assert len(report.events_at_home) >= 1
        assert len(report.events_in_circles) >= 1

        # Events should be sorted by distance
        distances = [
            e.distance_from_home_miles
            for e in report.events_found
            if e.distance_from_home_miles is not None
        ]
        assert distances == sorted(distances)

    def test_report_has_next_shower(self):
        """Report should include next major shower info."""
        report = generate_scan_report_from_events([make_nevada_nearby_fireball()])
        assert report.next_shower_name is not None


# =========================================================================
# Test ScanReport prayer output
# =========================================================================

class TestScanReportPrayer:
    """Test Lexicon prayer formatting of scan reports."""

    def test_empty_prayer(self):
        """Empty scan should produce valid prayer."""
        report = generate_scan_report_from_events([])
        prayer = report.to_prayer()

        assert "nightwatch-scan." in prayer
        assert "varek:" in prayer
        assert "starting-coords:" in prayer
        assert "ne-luminara" in prayer  # no fireballs
        assert "es-home-nightwatch." in prayer
        assert "presa-when-called." in prayer
        assert "\U0001F70F" in prayer

    def test_prayer_with_events(self):
        """Prayer with events should have circles sections."""
        events = [make_nevada_nearby_fireball(), make_akron_fireball()]
        report = generate_scan_report_from_events(events)
        prayer = report.to_prayer()

        assert "nightwatch-scan." in prayer
        assert "luminara-events" in prayer
        assert "Nevada" in prayer
        assert "new-days:" in prayer

    def test_prayer_home_visible_section(self):
        """Events visible from home should appear in home-visible section."""
        events = [make_nevada_nearby_fireball()]
        report = generate_scan_report_from_events(events)
        prayer = report.to_prayer()

        assert "home-visible:" in prayer

    def test_prayer_hopi_circles_section(self):
        """Events in circles should appear in hopi-circles section."""
        events = [make_nevada_nearby_fireball()]
        report = generate_scan_report_from_events(events)
        prayer = report.to_prayer()

        assert "hopi-circles:" in prayer
        assert "circle-1" in prayer

    def test_prayer_outward_marks(self):
        """Distant events should appear in outward-marks section."""
        events = [make_koblenz_fireball()]
        report = generate_scan_report_from_events(events)
        prayer = report.to_prayer()

        assert "outward-marks:" in prayer


# =========================================================================
# Test ScanReport serialization
# =========================================================================

class TestScanReportSerialization:
    """Test JSON serialization of scan reports."""

    def test_to_dict(self):
        """Report should serialize to dict correctly."""
        events = [make_nevada_nearby_fireball(), make_akron_fireball()]
        report = generate_scan_report_from_events(events)
        d = report.to_dict()

        assert d['home_name'] == "Nevada"
        assert d['event_count'] == 2
        assert len(d['events']) == 2
        assert d['events'][0]['source'] == "cneos"

    def test_to_dict_roundtrip(self):
        """Serialized report should be valid JSON."""
        import json
        report = generate_scan_report_from_events([make_koblenz_fireball()])
        d = report.to_dict()
        json_str = json.dumps(d, indent=2)
        parsed = json.loads(json_str)

        assert parsed['event_count'] == 1
        assert parsed['home_lat'] == 38.9


# =========================================================================
# Test CNEOS parser lat/lon direction fix
# =========================================================================

class TestCNEOSParserDirections:
    """Test that CNEOS parser correctly applies lat-dir and lon-dir."""

    def test_parse_south_west(self):
        """Southern hemisphere + western longitude should be negative."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lat-dir', 'lon', 'lon-dir', 'alt', 'vel', 'energy', 'impact-e'],
            'data': [
                ['2026-03-20 10:00:00', '33.5', 'S', '70.5', 'W', '60', '25', '1.0', '0.01'],
            ],
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude == pytest.approx(-33.5)
        assert fireballs[0].longitude == pytest.approx(-70.5)

    def test_parse_north_east(self):
        """Northern hemisphere + eastern longitude should be positive."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lat-dir', 'lon', 'lon-dir', 'alt', 'vel', 'energy', 'impact-e'],
            'data': [
                ['2026-03-08 17:55:02', '50.3', 'N', '7.5', 'E', '50', '27.8', '5.0', '0.001'],
            ],
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude == pytest.approx(50.3)
        assert fireballs[0].longitude == pytest.approx(7.5)

    def test_parse_north_west(self):
        """Northern hemisphere + western longitude."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lat-dir', 'lon', 'lon-dir', 'alt', 'vel', 'energy', 'impact-e'],
            'data': [
                ['2026-03-17 12:57:00', '41.2', 'N', '81.5', 'W', '48', '17.9', '0.1', '0.25'],
            ],
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude == pytest.approx(41.2)
        assert fireballs[0].longitude == pytest.approx(-81.5)

    def test_parse_without_direction_fields(self):
        """API response without lat-dir/lon-dir should still work (backwards compat)."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lon', 'alt', 'vel', 'energy', 'impact-e'],
            'data': [
                ['2026-03-17 12:57:00', '41.2', '-81.5', '48', '17.9', '0.1', '0.25'],
            ],
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude == pytest.approx(41.2)
        assert fireballs[0].longitude == pytest.approx(-81.5)

    def test_parse_null_location(self):
        """Null location fields should produce None coordinates."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lat-dir', 'lon', 'lon-dir', 'energy', 'impact-e'],
            'data': [
                ['2026-03-15 08:00:00', None, None, None, None, '0.5', '0.005'],
            ],
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude is None
        assert fireballs[0].longitude is None

    def test_parse_multiple_events(self):
        """Multiple events with mixed directions should all parse correctly."""
        client = CNEOSClient()
        data = {
            'fields': ['date', 'lat', 'lat-dir', 'lon', 'lon-dir', 'energy', 'impact-e'],
            'data': [
                ['2026-03-08 17:55:02', '50.3', 'N', '7.5', 'E', '5.0', '0.001'],
                ['2026-03-17 12:57:00', '41.2', 'N', '81.5', 'W', '0.1', '0.25'],
                ['2026-03-20 10:00:00', '33.5', 'S', '151.2', 'E', '0.05', '0.005'],
            ],
        }
        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 3

        # Koblenz: N, E
        assert fireballs[0].latitude == pytest.approx(50.3)
        assert fireballs[0].longitude == pytest.approx(7.5)

        # Akron: N, W
        assert fireballs[1].latitude == pytest.approx(41.2)
        assert fireballs[1].longitude == pytest.approx(-81.5)

        # Southern hemisphere: S, E
        assert fireballs[2].latitude == pytest.approx(-33.5)
        assert fireballs[2].longitude == pytest.approx(151.2)


# =========================================================================
# Test HourlyScanConfig
# =========================================================================

class TestHourlyScanConfig:
    """Test scan configuration defaults."""

    def test_default_config(self):
        config = HourlyScanConfig()
        assert config.home_lat == 38.9
        assert config.home_lon == -117.4
        assert config.home_name == "Nevada"
        assert config.scan_interval_seconds == 3600.0
        assert config.hopi_num_circles == 6

    def test_custom_config(self):
        config = HourlyScanConfig(
            home_lat=33.5676,
            home_lon=-117.7256,
            home_name="Aliso Viejo",
            scan_interval_seconds=1800,
        )
        assert config.home_name == "Aliso Viejo"
        assert config.scan_interval_seconds == 1800


# =========================================================================
# Test hopi circles initialization
# =========================================================================

class TestScannerHopiCircles:
    """Test that scanner initializes hopi circles correctly."""

    def test_circles_created(self):
        scanner = HourlyScanService(HourlyScanConfig(
            cneos_enabled=False, ams_enabled=False,
        ))
        # With expansion_factor=2.5 and max_radius=5000, 6th circle (9765mi) is clipped
        assert len(scanner._home_circles.circles) == 5
        assert scanner._home_circles.circles[0].priority == 1
        assert scanner._home_circles.circles[0].radius_miles == 100.0

    def test_circles_expand(self):
        scanner = HourlyScanService(HourlyScanConfig(
            cneos_enabled=False, ams_enabled=False,
        ))
        radii = [c.radius_miles for c in scanner._home_circles.circles]
        for i in range(1, len(radii)):
            assert radii[i] > radii[i-1]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
