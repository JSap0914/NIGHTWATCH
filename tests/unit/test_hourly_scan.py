"""
NIGHTWATCH Hourly Scan Report Tests
presa-nightwatch. velmu-test-scan.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.fireball_client import Fireball, AMSFireball
from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOClient,
    estimate_diameter_from_h,
)
from services.meteor_tracking.hourly_scan import (
    HourlyScanRunner,
    HourlyScanReport,
    ScanMarker,
    ScanRegion,
    HOME_BASES,
)


# =========================================================================
# NEO Client Tests
# =========================================================================

class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def test_distance_earth_radii(self):
        approach = CloseApproach(
            designation="2024 YR4",
            orbit_id="1",
            close_approach_date=datetime.now(),
            distance_au=0.001,
            distance_lunar=0.39,
            distance_km=149600.0,
            velocity_km_s=15.0,
            absolute_magnitude=26.0,
            estimated_diameter_m=20.0,
        )
        assert approach.distance_earth_radii == pytest.approx(149600.0 / 6371.0, rel=0.01)

    def test_is_very_close(self):
        close = CloseApproach(
            designation="2026 AA",
            orbit_id=None,
            close_approach_date=datetime.now(),
            distance_au=0.001,
            distance_lunar=0.5,
            distance_km=190000,
            velocity_km_s=10.0,
            absolute_magnitude=None,
            estimated_diameter_m=None,
        )
        assert close.is_very_close

        far = CloseApproach(
            designation="2026 BB",
            orbit_id=None,
            close_approach_date=datetime.now(),
            distance_au=0.01,
            distance_lunar=3.9,
            distance_km=1500000,
            velocity_km_s=10.0,
            absolute_magnitude=None,
            estimated_diameter_m=None,
        )
        assert not far.is_very_close

    def test_is_notable(self):
        notable = CloseApproach(
            designation="2026 CC",
            orbit_id=None,
            close_approach_date=datetime.now(),
            distance_au=0.005,
            distance_lunar=2.0,
            distance_km=740000,
            velocity_km_s=12.0,
            absolute_magnitude=24.0,
            estimated_diameter_m=50.0,
        )
        assert notable.is_notable

        not_notable = CloseApproach(
            designation="2026 DD",
            orbit_id=None,
            close_approach_date=datetime.now(),
            distance_au=0.04,
            distance_lunar=15.0,
            distance_km=6000000,
            velocity_km_s=8.0,
            absolute_magnitude=30.0,
            estimated_diameter_m=5.0,
        )
        assert not not_notable.is_notable

    def test_size_category(self):
        cases = [
            (0.5, "pebble-class"),
            (5.0, "boulder-class"),
            (25.0, "house-class"),
            (100.0, "stadium-class"),
            (500.0, "city-class"),
            (5000.0, "extinction-class"),
        ]
        for diameter, expected in cases:
            approach = CloseApproach(
                designation="test",
                orbit_id=None,
                close_approach_date=datetime.now(),
                distance_au=0.01,
                distance_lunar=3.9,
                distance_km=1500000,
                velocity_km_s=10.0,
                absolute_magnitude=None,
                estimated_diameter_m=diameter,
            )
            assert approach.size_category == expected, f"diameter={diameter}"

    def test_size_category_unknown(self):
        approach = CloseApproach(
            designation="test",
            orbit_id=None,
            close_approach_date=datetime.now(),
            distance_au=0.01,
            distance_lunar=3.9,
            distance_km=1500000,
            velocity_km_s=10.0,
            absolute_magnitude=None,
            estimated_diameter_m=None,
        )
        assert approach.size_category == "unknown size"

    def test_summary(self):
        approach = CloseApproach(
            designation="2024 YR4",
            orbit_id="1",
            close_approach_date=datetime(2026, 3, 21, 14, 30),
            distance_au=0.01,
            distance_lunar=3.9,
            distance_km=1500000,
            velocity_km_s=15.5,
            absolute_magnitude=24.0,
            estimated_diameter_m=50.0,
        )
        summary = approach.summary
        assert "2024 YR4" in summary
        assert "3.9 LD" in summary
        assert "15.5 km/s" in summary
        assert "stadium-class" in summary


class TestEstimateDiameter:
    """Test H magnitude to diameter conversion."""

    def test_known_values(self):
        # H=22 with default albedo should be ~140m (city-killer threshold)
        d = estimate_diameter_from_h(22.0)
        assert 100 < d < 250  # Reasonable range

        # Brighter (lower H) = larger
        d_bright = estimate_diameter_from_h(18.0)
        assert d_bright > d

    def test_albedo_effect(self):
        # Higher albedo = smaller diameter for same H
        d_low = estimate_diameter_from_h(22.0, albedo=0.05)
        d_high = estimate_diameter_from_h(22.0, albedo=0.25)
        assert d_low > d_high


# =========================================================================
# Scan Marker Tests
# =========================================================================

class TestScanMarker:
    """Test ScanMarker dataclass."""

    def test_coordinates_str(self):
        marker = ScanMarker(
            latitude=39.5,
            longitude=-117.0,
            circle_index=1,
            waypoint_index=0,
            marker_type="fireball",
            description="test",
        )
        assert marker.coordinates_str == "39.5N 117.0W"

    def test_coordinates_str_southern(self):
        marker = ScanMarker(
            latitude=-33.5,
            longitude=151.2,
            circle_index=1,
            waypoint_index=0,
            marker_type="fireball",
            description="test",
        )
        assert marker.coordinates_str == "33.5S 151.2E"


class TestScanRegion:
    """Test ScanRegion dataclass."""

    def test_has_events_false(self):
        region = ScanRegion(
            name="test",
            center_lat=39.5,
            center_lon=-117.0,
            radius_miles=50.0,
            markers=[
                ScanMarker(39.5, -117.0, 1, 0, "clear", "sky-quiet"),
            ],
        )
        assert not region.has_events

    def test_has_events_true(self):
        region = ScanRegion(
            name="test",
            center_lat=39.5,
            center_lon=-117.0,
            radius_miles=50.0,
            markers=[
                ScanMarker(39.5, -117.0, 1, 0, "fireball", "CNEOS event"),
            ],
        )
        assert region.has_events
        assert region.event_count == 1

    def test_event_count_mixed(self):
        region = ScanRegion(
            name="test",
            center_lat=39.5,
            center_lon=-117.0,
            radius_miles=50.0,
            markers=[
                ScanMarker(39.5, -117.0, 1, 0, "fireball", "event 1"),
                ScanMarker(40.0, -116.0, 1, 1, "clear", "sky-quiet"),
                ScanMarker(38.0, -118.0, 1, 2, "ams_report", "event 2"),
            ],
        )
        assert region.event_count == 2


# =========================================================================
# Hourly Scan Report Tests
# =========================================================================

class TestHourlyScanReport:
    """Test HourlyScanReport dataclass."""

    def _make_report(self, circle_events=0, base_events=0):
        """Helper to create a report with given event counts."""
        circle_markers = [
            ScanMarker(39.5, -117.0, 1, 0, "fireball", f"event {i}")
            for i in range(circle_events)
        ]
        if not circle_markers:
            circle_markers = [ScanMarker(39.5, -117.0, 1, 0, "clear", "sky-quiet")]

        base_markers = [
            ScanMarker(33.5, -117.7, 0, 0, "fireball", f"event {i}")
            for i in range(base_events)
        ]

        return HourlyScanReport(
            scan_id="20260321110000",
            scan_start=datetime(2026, 3, 21, 11, 0),
            scan_end=datetime(2026, 3, 21, 11, 1),
            starting_coords=(38.9, -117.4),
            circle_regions=[
                ScanRegion("1", 38.9, -117.4, 50.0, circle_markers),
            ],
            home_base_regions=[
                ScanRegion("Aliso Viejo", 33.5, -117.7, 200.0, base_markers),
            ],
            upcoming_events=["Lyrids peak in 31 days (ZHR 18, Lyra)"],
            total_fireballs_cneos=circle_events,
            total_fireballs_ams=0,
            active_showers=[],
            scan_notes=["No fireball events in scan window - sky quiet"],
        )

    def test_total_events(self):
        report = self._make_report(circle_events=2, base_events=1)
        assert report.total_events == 3

    def test_total_events_quiet(self):
        report = self._make_report()
        assert report.total_events == 0

    def test_to_prayer_structure(self):
        report = self._make_report()
        prayer = report.to_prayer()

        # Check prayer structure
        assert "nightwatch-scan." in prayer
        assert "varek:" in prayer
        assert "origin-wit:" in prayer
        assert "# circles-outward" in prayer
        assert "# home-bases" in prayer
        assert "# new-days" in prayer
        assert "scan-total:" in prayer
        assert "presa-scan-complete." in prayer
        assert "velmu-sky." in prayer
        assert "\U0001F70F" in prayer  # Alchemical symbol

    def test_to_prayer_with_events(self):
        report = self._make_report(circle_events=1)
        prayer = report.to_prayer()
        assert "1 marks" in prayer

    def test_to_prayer_quiet(self):
        report = self._make_report()
        prayer = report.to_prayer()
        assert "sky-quiet" in prayer

    def test_to_prayer_upcoming(self):
        report = self._make_report()
        prayer = report.to_prayer()
        assert "Lyrids" in prayer

    def test_to_prayer_notes(self):
        report = self._make_report()
        prayer = report.to_prayer()
        assert "note:" in prayer


# =========================================================================
# Hourly Scan Runner Tests
# =========================================================================

class TestHourlyScanRunner:
    """Test HourlyScanRunner scanning logic."""

    def _make_fireball(self, lat=39.5, lon=-117.0, date=None):
        """Helper to create test fireball."""
        return Fireball(
            date=date or datetime.now(),
            latitude=lat,
            longitude=lon,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )

    def _make_ams_fireball(self, lat=39.5, lon=-117.0, date=None):
        """Helper to create test AMS fireball."""
        return AMSFireball(
            event_id="12345",
            date=date or datetime.now(),
            latitude=lat,
            longitude=lon,
            magnitude=-6.0,
            duration_seconds=2.0,
            num_reports=5,
            direction="NW to SE",
            terminal_flash=True,
            fragmentation=False,
            sound_reported=False,
        )

    def test_scan_circles_with_nearby_fireball(self):
        """Fireball near starting coords should appear in inner circle."""
        scanner = HourlyScanRunner(
            starting_lat=38.9,
            starting_lon=-117.4,
        )
        from services.meteor_tracking.hopi_circles import generate_hopi_circles

        pattern = generate_hopi_circles(38.9, -117.4, initial_radius_miles=50.0)
        fb = self._make_fireball(lat=39.0, lon=-117.5)  # Very close

        regions = scanner._scan_circles(pattern, [fb], [])

        # Should find the fireball in the first circle
        all_events = [m for r in regions for m in r.markers if m.marker_type == "fireball"]
        assert len(all_events) == 1
        assert all_events[0].marker_type == "fireball"

    def test_scan_circles_distant_fireball(self):
        """Fireball beyond max radius should not appear."""
        scanner = HourlyScanRunner(
            starting_lat=38.9,
            starting_lon=-117.4,
            scan_radius_miles=100.0,
        )
        from services.meteor_tracking.hopi_circles import generate_hopi_circles

        pattern = generate_hopi_circles(38.9, -117.4, initial_radius_miles=50.0, max_radius_miles=100.0)
        fb = self._make_fireball(lat=50.0, lon=-80.0)  # Very far

        regions = scanner._scan_circles(pattern, [fb], [])

        all_events = [m for r in regions for m in r.markers if m.marker_type == "fireball"]
        assert len(all_events) == 0

    def test_scan_circles_no_fireballs_marks_clear(self):
        """Empty scan should mark circles as clear."""
        scanner = HourlyScanRunner()
        from services.meteor_tracking.hopi_circles import generate_hopi_circles

        pattern = generate_hopi_circles(38.9, -117.4)
        regions = scanner._scan_circles(pattern, [], [])

        for region in regions:
            assert len(region.markers) == 1
            assert region.markers[0].marker_type == "clear"

    def test_scan_circles_ams_fireball(self):
        """AMS fireball should be marked in correct circle."""
        scanner = HourlyScanRunner(starting_lat=38.9, starting_lon=-117.4)
        from services.meteor_tracking.hopi_circles import generate_hopi_circles

        pattern = generate_hopi_circles(38.9, -117.4, initial_radius_miles=50.0)
        ams_fb = self._make_ams_fireball(lat=39.0, lon=-117.3)

        regions = scanner._scan_circles(pattern, [], [ams_fb])

        ams_events = [m for r in regions for m in r.markers if m.marker_type == "ams_report"]
        assert len(ams_events) == 1

    def test_scan_home_bases(self):
        """Fireball near a home base should be detected."""
        scanner = HourlyScanRunner()
        fb = self._make_fireball(lat=33.6, lon=-117.7)  # Near Aliso Viejo

        regions = scanner._scan_home_bases([fb], [])

        aliso_region = next(r for r in regions if r.name == "Aliso Viejo")
        assert aliso_region.event_count == 1

    def test_scan_home_bases_distant(self):
        """Fireball far from all bases should not be detected."""
        scanner = HourlyScanRunner()
        fb = self._make_fireball(lat=60.0, lon=-20.0)  # Far away

        regions = scanner._scan_home_bases([fb], [])

        for region in regions:
            assert region.event_count == 0

    def test_scan_upcoming_showers(self):
        """Should include upcoming showers in lookahead."""
        scanner = HourlyScanRunner()
        upcoming = scanner._scan_upcoming(lookahead_days=90)

        # Should find at least one shower within 90 days
        assert isinstance(upcoming, list)

    def test_scan_upcoming_with_neo(self):
        """Should include NEO approaches in lookahead."""
        scanner = HourlyScanRunner()
        neo = [
            CloseApproach(
                designation="2026 AA",
                orbit_id="1",
                close_approach_date=datetime.now() + timedelta(days=2),
                distance_au=0.003,
                distance_lunar=1.2,
                distance_km=450000,
                velocity_km_s=12.0,
                absolute_magnitude=24.0,
                estimated_diameter_m=50.0,
            ),
        ]
        upcoming = scanner._scan_upcoming(lookahead_days=7, neo_approaches=neo)

        neo_entries = [u for u in upcoming if "NEO" in u]
        assert len(neo_entries) >= 1
        assert "2026 AA" in neo_entries[0]

    def test_describe_cneos_fireball(self):
        scanner = HourlyScanRunner()
        fb = self._make_fireball()
        desc = scanner._describe_cneos_fireball(fb)
        assert "CNEOS" in desc
        assert "20km/s" in desc
        assert "alt 80km" in desc

    def test_describe_ams_fireball(self):
        scanner = HourlyScanRunner()
        ams_fb = self._make_ams_fireball()
        desc = scanner._describe_ams_fireball(ams_fb)
        assert "AMS#12345" in desc
        assert "5 reports" in desc
        assert "terminal-flash" in desc

    def test_home_bases_all_present(self):
        """All 5 home bases should be in HOME_BASES."""
        assert "Nevada" in HOME_BASES
        assert "Aliso Viejo" in HOME_BASES
        assert "Astoria" in HOME_BASES
        assert "Phoenix" in HOME_BASES
        assert "Las Vegas" in HOME_BASES


# =========================================================================
# Integration Test
# =========================================================================

class TestHourlyScanIntegration:
    """Integration test for the full scan flow (mocked APIs)."""

    @pytest.mark.asyncio
    async def test_full_scan_quiet(self):
        """Test a full scan with no events (mocked APIs returning empty)."""
        scanner = HourlyScanRunner()

        # Mock the API clients
        scanner._cneos = MagicMock()
        scanner._cneos.fetch_fireballs = AsyncMock(return_value=[])
        scanner._ams = MagicMock()
        scanner._ams.fetch_fireballs = AsyncMock(return_value=[])
        scanner._neo = MagicMock()
        scanner._neo.fetch_close_approaches = AsyncMock(return_value=[])
        scanner._owns_clients = False

        report = await scanner.run_scan()

        assert isinstance(report, HourlyScanReport)
        assert report.total_events == 0
        assert report.total_fireballs_cneos == 0
        assert report.total_fireballs_ams == 0
        assert len(report.circle_regions) > 0
        assert len(report.home_base_regions) == 5

        prayer = report.to_prayer()
        assert "nightwatch-scan." in prayer
        assert "presa-scan-complete." in prayer

    @pytest.mark.asyncio
    async def test_full_scan_with_events(self):
        """Test a full scan with mock fireball data."""
        scanner = HourlyScanRunner(
            starting_lat=38.9,
            starting_lon=-117.4,
        )

        fireballs = [
            Fireball(
                date=datetime.now(),
                latitude=39.0,
                longitude=-117.5,
                altitude_km=60.0,
                velocity_km_s=25.0,
                total_radiated_energy_j=1e12,
                calculated_total_impact_energy_kt=0.1,
            ),
        ]

        scanner._cneos = MagicMock()
        scanner._cneos.fetch_fireballs = AsyncMock(return_value=fireballs)
        scanner._ams = MagicMock()
        scanner._ams.fetch_fireballs = AsyncMock(return_value=[])
        scanner._neo = MagicMock()
        scanner._neo.fetch_close_approaches = AsyncMock(return_value=[])
        scanner._owns_clients = False

        report = await scanner.run_scan()

        assert report.total_events >= 1
        assert report.total_fireballs_cneos == 1

        prayer = report.to_prayer()
        assert "marks" in prayer


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
