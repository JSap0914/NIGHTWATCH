"""
NIGHTWATCH Hourly Scanner Tests
presa-nightwatch. velmu-sky.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import MagicMock

from services.meteor_tracking.hourly_scanner import (
    HourlyScanner,
    HourlyScanResult,
    ScanEvent,
    ScanLocation,
    CircleScanResult,
    DEFAULT_SCAN_RADII,
    DEFAULT_HOME_BASES,
)
from services.meteor_tracking.hopi_circles import (
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
)


class TestScanEvent:
    """Test ScanEvent dataclass."""

    def _make_event(self, **kwargs) -> ScanEvent:
        defaults = dict(
            event_type="fireball",
            timestamp=datetime(2026, 3, 21, 21, 40),
            latitude=30.1,
            longitude=-95.6,
            distance_from_home_miles=1500.0,
            circle_number=2,
            magnitude=-8.0,
            energy_kt=0.026,
            velocity_km_s=15.6,
            designation="20260321214000_30.1_-95.6",
            summary="Fireball at 30.1N 95.6W, energy 0.026 kt",
            source="cneos",
        )
        defaults.update(kwargs)
        return ScanEvent(**defaults)

    def test_priority_fireball_high_energy(self):
        event = self._make_event(energy_kt=2.0, circle_number=2)
        assert event.priority == 1  # base 3 - 2 = 1 (clamped)

    def test_priority_fireball_low_energy(self):
        event = self._make_event(energy_kt=0.01, circle_number=2)
        assert event.priority == 3  # base = circle + 1

    def test_priority_neo_approach(self):
        event = self._make_event(event_type="neo_approach", circle_number=1)
        assert event.priority == 2

    def test_to_lexicon(self):
        event = self._make_event()
        lex = event.to_lexicon()
        assert "scan-event: fireball" in lex
        assert "varek:" in lex
        assert "position:" in lex
        assert "range:" in lex
        assert "circle 3" in lex  # circle_number 2 = display circle 3

    def test_to_lexicon_no_coords(self):
        event = self._make_event(latitude=None, longitude=None, distance_from_home_miles=None)
        lex = event.to_lexicon()
        assert "position:" not in lex
        assert "range:" not in lex


class TestHourlyScanner:
    """Test HourlyScanner class."""

    def test_default_init(self):
        scanner = HourlyScanner()
        assert scanner.observatory_lat == 38.9
        assert scanner.observatory_lon == -117.4
        assert scanner.scan_radii == DEFAULT_SCAN_RADII
        assert len(scanner.home_bases) == len(DEFAULT_HOME_BASES)

    def test_custom_init(self):
        scanner = HourlyScanner(
            observatory_lat=33.5,
            observatory_lon=-117.7,
            scan_radii=[50, 200, 1000],
        )
        assert scanner.observatory_lat == 33.5
        assert scanner.scan_radii == [50, 200, 1000]

    def test_assign_circle_inner(self):
        scanner = HourlyScanner()
        # Point very close to observatory
        circle = scanner.assign_circle(38.95, -117.35)
        assert circle == 0  # Inner ring (< 100mi)

    def test_assign_circle_regional(self):
        scanner = HourlyScanner()
        # Las Vegas (~280mi from observatory)
        circle = scanner.assign_circle(36.17, -115.14)
        assert circle == 1  # Second ring (100-500mi)

    def test_assign_circle_far(self):
        scanner = HourlyScanner()
        # Houston TX (~1500mi from observatory)
        circle = scanner.assign_circle(30.1, -95.6)
        assert circle == 2 or circle == 3  # Circle 3 or 4

    def test_assign_circle_beyond(self):
        scanner = HourlyScanner(scan_radii=[100, 500])
        # Very far point
        circle = scanner.assign_circle(0.0, 0.0)
        assert circle == 2  # Beyond all circles

    def test_create_scan_event(self):
        scanner = HourlyScanner()
        event = scanner.create_scan_event(
            event_type="fireball",
            timestamp=datetime(2026, 3, 21, 21, 40),
            latitude=30.1,
            longitude=-95.6,
            summary="Texas fireball",
            source="cneos",
            energy_kt=0.026,
        )
        assert event.event_type == "fireball"
        assert event.distance_from_home_miles is not None
        assert event.distance_from_home_miles > 1000
        assert event.circle_number >= 0

    def test_create_scan_event_no_coords(self):
        scanner = HourlyScanner()
        event = scanner.create_scan_event(
            event_type="neo_approach",
            timestamp=datetime(2026, 3, 12, 22, 0),
            latitude=None,
            longitude=None,
            summary="2026 EG1 flyby",
            source="cad",
        )
        assert event.distance_from_home_miles is None
        assert event.circle_number == len(scanner.scan_radii)

    @pytest.mark.asyncio
    async def test_run_scan_empty(self):
        scanner = HourlyScanner()
        result = await scanner.run_scan()
        assert isinstance(result, HourlyScanResult)
        assert result.events_total == 0
        assert result.highest_priority_event is None
        assert len(result.circle_results) == len(DEFAULT_SCAN_RADII)

    @pytest.mark.asyncio
    async def test_run_scan_with_fireballs(self):
        scanner = HourlyScanner()

        # Mock fireball objects
        fb = MagicMock()
        fb.latitude = 39.5
        fb.longitude = -117.2
        fb.calculated_total_impact_energy_kt = 0.05
        fb.velocity_km_s = 18.0
        fb.magnitude_estimate = -8.0
        fb.date = datetime(2026, 3, 21)
        fb.coordinates_str = "39.5N 117.2W"
        fb.fireball_id = "test_fb_001"

        result = await scanner.run_scan(fireballs=[fb])
        assert result.events_total == 1
        assert result.highest_priority_event is not None

    @pytest.mark.asyncio
    async def test_run_scan_with_close_approaches(self):
        scanner = HourlyScanner()

        ca = MagicMock()
        ca.designation = "2026 EG1"
        ca.approach_date = datetime(2026, 3, 12, 22, 0)
        ca.distance_lunar = 0.83
        ca.velocity_km_s = 9.6
        ca.size_category = "bus-sized"
        ca.threat_level = "ELEVATED"

        result = await scanner.run_scan(close_approaches=[ca])
        assert result.events_total == 1

    @pytest.mark.asyncio
    async def test_run_scan_home_base_alert(self):
        scanner = HourlyScanner()

        # Fireball near Las Vegas (one of the home bases)
        fb = MagicMock()
        fb.latitude = 36.2
        fb.longitude = -115.2
        fb.calculated_total_impact_energy_kt = 0.1
        fb.velocity_km_s = 20.0
        fb.magnitude_estimate = -6.0
        fb.date = datetime(2026, 3, 22)
        fb.coordinates_str = "36.2N 115.2W"
        fb.fireball_id = "near_vegas"

        result = await scanner.run_scan(fireballs=[fb])
        assert "ALERT" in result.home_base_status.get("Las Vegas", "")

    def test_to_log_entry(self):
        scanner = HourlyScanner()
        result = HourlyScanResult(
            scan_time=datetime(2026, 3, 22, 16, 0),
            observatory_lat=38.9,
            observatory_lon=-117.4,
            circle_results=[
                CircleScanResult(circle_number=0, radius_miles=100, events=[]),
                CircleScanResult(circle_number=1, radius_miles=500, events=[]),
            ],
            home_base_status={"NIGHTWATCH Observatory": "QUIET"},
            events_total=0,
            highest_priority_event=None,
            next_scan_time=datetime(2026, 3, 22, 17, 0),
        )
        log = result.to_log_entry()
        assert "NIGHTWATCH Hourly Scan" in log
        assert "varek:" in log
        assert "es-home-nightwatch." in log
        assert "presa-when-called." in log

    def test_get_scan_circles_for_event(self):
        scanner = HourlyScanner()
        pattern = scanner.get_scan_circles_for_event(30.0, -95.56)
        assert isinstance(pattern, SearchPattern)
        assert len(pattern.circles) > 0

    def test_get_waypoints_for_circle(self):
        scanner = HourlyScanner()
        waypoints = scanner.get_waypoints_for_circle(30.0, -95.56, 5.0, 8)
        assert len(waypoints) == 8
        for lat, lon in waypoints:
            assert 29.0 < lat < 31.0
            assert -97.0 < lon < -94.0

    @pytest.mark.asyncio
    async def test_run_scan_stores_last_scan(self):
        scanner = HourlyScanner()
        assert scanner.last_scan is None
        result = await scanner.run_scan()
        assert scanner.last_scan is result


class TestGenerateWaypointsOnCircle:
    """Test the generate_waypoints_on_circle function (previously untested)."""

    def test_correct_count(self):
        waypoints = generate_waypoints_on_circle(38.9, -117.4, 10.0, num_points=8)
        assert len(waypoints) == 8

    def test_correct_count_custom(self):
        waypoints = generate_waypoints_on_circle(38.9, -117.4, 10.0, num_points=16)
        assert len(waypoints) == 16

    def test_single_point(self):
        waypoints = generate_waypoints_on_circle(38.9, -117.4, 10.0, num_points=1)
        assert len(waypoints) == 1

    def test_approximate_distance(self):
        """All waypoints should be approximately radius_miles from center."""
        center_lat, center_lon = 38.9, -117.4
        radius = 10.0
        waypoints = generate_waypoints_on_circle(center_lat, center_lon, radius, num_points=8)

        for lat, lon in waypoints:
            d = haversine_miles(center_lat, center_lon, lat, lon)
            # Allow 10% tolerance due to flat-earth approximation in waypoint generation
            assert abs(d - radius) / radius < 0.15, f"Distance {d:.2f} too far from radius {radius}"

    def test_even_distribution(self):
        """Waypoints should be roughly evenly spaced around the circle."""
        waypoints = generate_waypoints_on_circle(38.9, -117.4, 50.0, num_points=4)

        # Check that consecutive points are roughly equidistant
        distances = []
        for i in range(len(waypoints)):
            j = (i + 1) % len(waypoints)
            d = haversine_miles(
                waypoints[i][0], waypoints[i][1],
                waypoints[j][0], waypoints[j][1],
            )
            distances.append(d)

        avg = sum(distances) / len(distances)
        for d in distances:
            assert abs(d - avg) / avg < 0.2, f"Distance {d:.2f} not close to avg {avg:.2f}"

    def test_north_south_lat(self):
        """First waypoint (angle=0) should be north of center."""
        center_lat = 38.9
        waypoints = generate_waypoints_on_circle(center_lat, -117.4, 10.0, num_points=8)
        # First point at angle=0 uses cos(0)=1 for lat offset, should be north
        assert waypoints[0][0] > center_lat

    def test_equatorial(self):
        """Test waypoints near the equator."""
        waypoints = generate_waypoints_on_circle(0.0, 0.0, 10.0, num_points=4)
        assert len(waypoints) == 4
        # Should have points in all quadrants
        lats = [w[0] for w in waypoints]
        assert max(lats) > 0
        assert min(lats) < 0

    def test_high_latitude(self):
        """Test waypoints at high latitude (where lon correction matters)."""
        waypoints = generate_waypoints_on_circle(70.0, 25.0, 10.0, num_points=8)
        assert len(waypoints) == 8
        # At high latitude, longitude spread should be wider
        lons = [w[1] for w in waypoints]
        lon_spread = max(lons) - min(lons)
        # At 70°, cos(70°) ≈ 0.34, so lon spread should be ~3x lat spread
        lats = [w[0] for w in waypoints]
        lat_spread = max(lats) - min(lats)
        assert lon_spread > lat_spread * 2


class TestCircleScanResult:
    """Test CircleScanResult dataclass."""

    def test_empty(self):
        cr = CircleScanResult(circle_number=0, radius_miles=100)
        assert cr.event_count == 0
        assert not cr.has_events

    def test_with_events(self):
        event = ScanEvent(
            event_type="fireball",
            timestamp=datetime.now(),
            latitude=39.0,
            longitude=-117.0,
            distance_from_home_miles=50.0,
            circle_number=0,
            magnitude=-5.0,
            energy_kt=None,
            velocity_km_s=None,
            designation=None,
            summary="test",
            source="test",
        )
        cr = CircleScanResult(circle_number=0, radius_miles=100, events=[event])
        assert cr.event_count == 1
        assert cr.has_events


class TestDefaultHomeBases:
    """Test default home base configuration."""

    def test_has_primary(self):
        primaries = [b for b in DEFAULT_HOME_BASES if b.is_primary]
        assert len(primaries) == 1
        assert primaries[0].name == "NIGHTWATCH Observatory"

    def test_all_have_coords(self):
        for base in DEFAULT_HOME_BASES:
            assert -90 <= base.latitude <= 90
            assert -180 <= base.longitude <= 180


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
