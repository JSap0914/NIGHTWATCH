"""
NIGHTWATCH Hourly Scan Report Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.hourly_scan import (
    HourlyScanner,
    HourlyScanReport,
    ScanEvent,
    ScanSite,
    PRIMARY_SITE,
    HOME_BASES,
)
from services.meteor_tracking.neo_client import CloseApproach
from services.meteor_tracking.fireball_client import Fireball


class TestScanSite:
    """Test ScanSite dataclass."""

    def test_coords_str_north_west(self):
        site = ScanSite("Test", 39.5, -117.0, "primary")
        assert site.coords_str == "39.5N 117.0W"

    def test_coords_str_south_east(self):
        site = ScanSite("Test", -33.5, 151.2, "home_base")
        assert site.coords_str == "33.5S 151.2E"

    def test_primary_site_exists(self):
        assert PRIMARY_SITE.name == "Nevada Dark Sky"
        assert PRIMARY_SITE.latitude == 39.5
        assert PRIMARY_SITE.longitude == -117.0
        assert PRIMARY_SITE.role == "primary"

    def test_home_bases_exist(self):
        assert len(HOME_BASES) == 4
        names = [hb.name for hb in HOME_BASES]
        assert "Aliso Viejo" in names
        assert "Astoria" in names
        assert "Phoenix" in names
        assert "Las Vegas" in names


class TestScanEvent:
    """Test ScanEvent dataclass."""

    def test_priority_ordering(self):
        """Fireballs should have highest priority."""
        fireball = ScanEvent(
            event_type="fireball", source="CNEOS",
            timestamp=datetime.now(), title="Test", description="Test"
        )
        neo = ScanEvent(
            event_type="neo_approach", source="NASA-NEO",
            timestamp=datetime.now(), title="Test", description="Test"
        )
        shower = ScanEvent(
            event_type="shower", source="calendar",
            timestamp=None, title="Test", description="Test"
        )
        historic = ScanEvent(
            event_type="historic", source="manual",
            timestamp=None, title="Test", description="Test"
        )

        assert fireball.priority < neo.priority
        assert neo.priority < shower.priority
        assert shower.priority < historic.priority


class TestHourlyScanReport:
    """Test HourlyScanReport formatting."""

    def _make_report(self, events=None) -> HourlyScanReport:
        return HourlyScanReport(
            scan_time=datetime(2026, 3, 21, 9, 0),
            scan_date=date(2026, 3, 21),
            primary_site=PRIMARY_SITE,
            events=events or [],
            circles_searched=5,
            sites_checked=5,
            sources_queried=["CNEOS", "NASA-NEO", "ShowerCalendar"],
        )

    def test_empty_report_prayer(self):
        report = self._make_report()
        prayer = report.to_prayer()

        assert "nightwatch-scan." in prayer
        assert "sky-quiet:" in prayer
        assert "velmu-sky-gift." in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer

    def test_empty_report_markdown(self):
        report = self._make_report()
        md = report.to_markdown()

        assert "# NIGHTWATCH Hourly Scan Report" in md
        assert "Sky Status: Quiet" in md
        assert "Nevada Dark Sky" in md

    def test_report_with_fireball(self):
        events = [
            ScanEvent(
                event_type="fireball",
                source="CNEOS",
                timestamp=datetime(2026, 3, 21, 3, 15),
                title="Fireball at 35.0N 110.0W",
                description="Estimated magnitude -6.0. Velocity 18.0 km/s.",
                coordinates="35.0N 110.0W",
                magnitude=-6.0,
                distance_from_primary_mi=500.0,
                visibility_from_primary=True,
                circle_number=1,
            )
        ]
        report = self._make_report(events)

        assert report.event_count == 1
        assert report.has_fireballs
        assert not report.has_neo_approaches

        prayer = report.to_prayer()
        assert "events-found: 1" in prayer
        assert "fireball:" in prayer
        assert "Fireball at 35.0N 110.0W" in prayer

        md = report.to_markdown()
        assert "### Fireball Events" in md
        assert "CNEOS" in md

    def test_report_with_neo(self):
        events = [
            ScanEvent(
                event_type="neo_approach",
                source="NASA-NEO",
                timestamp=datetime(2026, 3, 21, 14, 30),
                title="NEO (2010 PK9) close approach",
                description="Estimated diameter 50-120m. Miss distance 5000000 km (13.00 lunar distances).",
                magnitude=22.5,
                circle_number=0,
            )
        ]
        report = self._make_report(events)

        assert report.has_neo_approaches
        assert not report.has_fireballs

        md = report.to_markdown()
        assert "### Near-Earth Object Close Approaches" in md
        assert "(2010 PK9)" in md

    def test_report_with_shower(self):
        events = [
            ScanEvent(
                event_type="shower",
                source="calendar",
                timestamp=None,
                title="Lyrids (in 31 days)",
                description="ZHR 18/hour expected. Peak: 2026-04-21 to 2026-04-22.",
                circle_number=0,
            )
        ]
        report = self._make_report(events)

        assert len(report.active_showers) == 1

        md = report.to_markdown()
        assert "### Active/Upcoming Meteor Showers" in md
        assert "Lyrids" in md

    def test_events_by_circle(self):
        events = [
            ScanEvent(
                event_type="fireball", source="CNEOS",
                timestamp=datetime.now(), title="FB1", description="d1",
                circle_number=1,
            ),
            ScanEvent(
                event_type="fireball", source="CNEOS",
                timestamp=datetime.now(), title="FB2", description="d2",
                circle_number=2,
            ),
            ScanEvent(
                event_type="neo_approach", source="NASA-NEO",
                timestamp=datetime.now(), title="NEO1", description="d3",
                circle_number=0,
            ),
        ]
        report = self._make_report(events)

        by_circle = report.events_by_circle()
        assert 0 in by_circle
        assert 1 in by_circle
        assert 2 in by_circle
        assert len(by_circle[0]) == 1
        assert len(by_circle[1]) == 1
        assert len(by_circle[2]) == 1

    def test_report_with_errors(self):
        report = self._make_report()
        report.errors = ["CNEOS fetch error: timeout", "AMS API unreachable"]

        prayer = report.to_prayer()
        assert "scan-errors:" in prayer
        assert "CNEOS fetch error" in prayer

        md = report.to_markdown()
        assert "### Scan Errors" in md


class TestHourlyScanner:
    """Test HourlyScanner configuration and circle assignment."""

    def test_default_initialization(self):
        scanner = HourlyScanner()
        assert scanner.primary.name == "Nevada Dark Sky"
        assert len(scanner.home_bases) == 4

    def test_custom_primary_site(self):
        custom = ScanSite("Custom Site", 40.0, -110.0, "primary")
        scanner = HourlyScanner(primary_site=custom)
        assert scanner.primary.name == "Custom Site"

    def test_get_scan_sites(self):
        scanner = HourlyScanner()
        sites = scanner.get_scan_sites()
        assert len(sites) == 5  # primary + 4 home bases
        assert sites[0].role == "primary"

    def test_circle_assignment(self):
        """Test that events get assigned to correct Hopi circles."""
        scanner = HourlyScanner()

        report = HourlyScanReport(
            scan_time=datetime.utcnow(),
            scan_date=date.today(),
            primary_site=scanner.primary,
        )

        # Event close to primary (within first circle ~100mi)
        report.events.append(ScanEvent(
            event_type="fireball", source="CNEOS",
            timestamp=datetime.now(), title="Close FB", description="Close",
            distance_from_primary_mi=50.0,
        ))

        # Event far from primary
        report.events.append(ScanEvent(
            event_type="fireball", source="CNEOS",
            timestamp=datetime.now(), title="Far FB", description="Far",
            distance_from_primary_mi=500.0,
        ))

        # Event with no distance (global/overhead)
        report.events.append(ScanEvent(
            event_type="neo_approach", source="NASA-NEO",
            timestamp=datetime.now(), title="NEO", description="NEO",
        ))

        scanner._assign_circles(report)

        # Close event should be circle 1
        assert report.events[0].circle_number == 1

        # Far event should be in a higher circle
        assert report.events[1].circle_number > 1

        # No-distance event should be circle 0
        assert report.events[2].circle_number == 0

    def test_get_circle_waypoints(self):
        scanner = HourlyScanner()
        waypoints = scanner.get_circle_waypoints(circle_index=0, num_points=8)
        assert len(waypoints) == 8
        # Each waypoint should be a (lat, lon) tuple
        for wp in waypoints:
            assert len(wp) == 2
            lat, lon = wp
            assert isinstance(lat, float)
            assert isinstance(lon, float)


class TestHourlyScannerAsync:
    """Test async scan with mocked clients."""

    @pytest.mark.asyncio
    async def test_scan_with_mocked_cneos(self):
        """Test scan with mocked CNEOS client returning fireballs."""
        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(return_value=[
            Fireball(
                date=datetime(2026, 3, 21, 3, 15),
                latitude=35.0,
                longitude=-110.0,
                altitude_km=40.0,
                velocity_km_s=18.0,
                total_radiated_energy_j=5e11,
                calculated_total_impact_energy_kt=0.02,
            )
        ])

        mock_neo = AsyncMock()
        mock_neo.fetch_close_approaches = AsyncMock(return_value=[
            CloseApproach(
                neo_id="12345",
                name="(2026 AB)",
                close_approach_datetime=datetime(2026, 3, 21, 14, 30),
                relative_velocity_km_s=15.0,
                miss_distance_km=3_000_000,
                miss_distance_lunar=7.8,
                miss_distance_au=0.02,
                orbiting_body="Earth",
                is_potentially_hazardous=False,
                absolute_magnitude_h=24.0,
                estimated_diameter_min_m=40.0,
                estimated_diameter_max_m=90.0,
                is_sentry_object=False,
            )
        ])

        scanner = HourlyScanner(
            cneos_client=mock_cneos,
            neo_client=mock_neo,
        )

        report = await scanner.scan()

        assert report.event_count >= 2  # At least fireball + NEO
        assert report.has_fireballs
        assert report.has_neo_approaches
        assert "CNEOS" in report.sources_queried
        assert "NASA-NEO" in report.sources_queried
        assert report.circles_searched >= 1
        assert report.sites_checked == 5

        # Verify prayer output
        prayer = report.to_prayer()
        assert "nightwatch-scan." in prayer
        assert "events-found:" in prayer

        # Verify markdown output
        md = report.to_markdown()
        assert "# NIGHTWATCH Hourly Scan Report" in md

    @pytest.mark.asyncio
    async def test_scan_with_empty_results(self):
        """Test scan when no events are returned."""
        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(return_value=[])

        mock_neo = AsyncMock()
        mock_neo.fetch_close_approaches = AsyncMock(return_value=[])

        scanner = HourlyScanner(
            cneos_client=mock_cneos,
            neo_client=mock_neo,
        )

        report = await scanner.scan()

        # Should still have shower calendar events potentially
        assert report.circles_searched >= 1
        prayer = report.to_prayer()
        assert "nightwatch-scan." in prayer

    @pytest.mark.asyncio
    async def test_scan_handles_client_errors(self):
        """Test scan gracefully handles API errors."""
        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(side_effect=Exception("API timeout"))

        mock_neo = AsyncMock()
        mock_neo.fetch_close_approaches = AsyncMock(side_effect=Exception("Network error"))

        scanner = HourlyScanner(
            cneos_client=mock_cneos,
            neo_client=mock_neo,
        )

        report = await scanner.scan()

        # Should complete without crashing
        assert len(report.errors) >= 1
        prayer = report.to_prayer()
        assert "scan-errors:" in prayer

    @pytest.mark.asyncio
    async def test_scan_with_ams_fireballs(self):
        """Test scan with AMS fireball data."""
        from services.meteor_tracking.fireball_client import AMSFireball

        mock_ams = AsyncMock()
        mock_ams.fetch_fireballs = AsyncMock(return_value=[
            AMSFireball(
                event_id="AMS-2026-1234",
                date=datetime(2026, 3, 21, 2, 45),
                latitude=38.0,
                longitude=-115.0,
                magnitude=-7.0,
                duration_seconds=4.5,
                num_reports=12,
                direction="NW to SE",
                terminal_flash=True,
                fragmentation=True,
                sound_reported=True,
            )
        ])

        scanner = HourlyScanner(ams_client=mock_ams)

        report = await scanner.scan()

        ams_events = [e for e in report.events if e.source == "AMS"]
        assert len(ams_events) == 1
        assert "DEBRIS LIKELY" in ams_events[0].description
        assert "terminal flash" in ams_events[0].description.lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
