"""
NIGHTWATCH Hourly Scan Report Tests
Tests for the Hopi circle sweep pattern and scan report generation.
"""

import pytest
from datetime import datetime, date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.hourly_scan import (
    ScanEvent,
    HourlyScanReport,
    HourlyScanRunner,
)
from services.meteor_tracking.hopi_circles import (
    generate_hopi_circles,
    SearchPattern,
    SearchCircle,
    haversine_miles,
)
from services.meteor_tracking.fireball_client import Fireball
from services.meteor_tracking.neo_client import CloseApproach, AU_KM
from services.meteor_tracking.space_weather import (
    SpaceWeatherSummary,
    GeomagneticLevel,
    KpReading,
)
from services.meteor_tracking.shower_calendar import MeteorShower


class TestScanEvent:
    """Test ScanEvent dataclass."""

    def test_priority_labels(self):
        """Test priority level labels."""
        assert ScanEvent("FIREBALL", 1, "test", "", None, None).priority_label == "ALERT"
        assert ScanEvent("NEO", 2, "test", "", None, None).priority_label == "HIGH"
        assert ScanEvent("SHOWER", 3, "test", "", None, None).priority_label == "MEDIUM"
        assert ScanEvent("SHOWER", 4, "test", "", None, None).priority_label == "LOW"
        assert ScanEvent("SHOWER", 5, "test", "", None, None).priority_label == "INFO"

    def test_to_lexicon_line_with_distance(self):
        """Test Lexicon line format with distance."""
        event = ScanEvent(
            category="FIREBALL",
            priority=2,
            name="Fireball 41.2N 81.9W",
            description="mag -12",
            distance_miles=1850,
            circle_number=None,
        )
        line = event.to_lexicon_line()

        assert "scan-fireball:" in line
        assert "1850mi" in line
        assert "HIGH" in line

    def test_to_lexicon_line_overhead(self):
        """Test Lexicon line format for overhead events."""
        event = ScanEvent(
            category="NEO",
            priority=3,
            name="Asteroid 2026 FS",
            description="2.1 LD",
            distance_miles=None,
            circle_number=None,
        )
        line = event.to_lexicon_line()

        assert "scan-neo:" in line
        assert "overhead" in line

    def test_to_lexicon_line_in_circle(self):
        """Test Lexicon line format for event in a circle."""
        event = ScanEvent(
            category="FIREBALL",
            priority=1,
            name="Local fireball",
            description="bright",
            distance_miles=15,
            circle_number=2,
        )
        line = event.to_lexicon_line()

        assert "circle-2" in line
        assert "15mi" in line


class TestHourlyScanReport:
    """Test HourlyScanReport."""

    def _make_report(self):
        """Create a test report with sample events."""
        pattern = generate_hopi_circles(38.9, -117.4)
        report = HourlyScanReport(
            timestamp=datetime(2026, 3, 21, 12, 0),
            home_lat=38.9,
            home_lon=-117.4,
            home_name="Nevada",
            scan_pattern=pattern,
        )

        # Add events at different distances
        report.events = [
            ScanEvent("SPACE_WEATHER", 2, "G3 Strong Storm", "tracking affected",
                      None, None),
            ScanEvent("NEO", 3, "Asteroid 2026 FS", "2.1 LD",
                      None, None),
            ScanEvent("FIREBALL", 2, "Cleveland Bolide", "7-ton, 250kt TNT",
                      1850, None, latitude=41.2, longitude=-81.9),
        ]

        return report

    def test_event_count(self):
        """Test event counting."""
        report = self._make_report()
        assert report.event_count == 3

    def test_alert_count(self):
        """Test alert counting (priority <= 2)."""
        report = self._make_report()
        assert report.alert_count == 2  # G3 storm + Cleveland bolide

    def test_events_in_circle(self):
        """Test filtering events by circle."""
        pattern = generate_hopi_circles(38.9, -117.4)
        report = HourlyScanReport(
            timestamp=datetime.utcnow(),
            home_lat=38.9,
            home_lon=-117.4,
            home_name="Nevada",
            scan_pattern=pattern,
        )

        report.events = [
            ScanEvent("FIREBALL", 1, "Close fireball", "bright",
                      5, 1),
            ScanEvent("FIREBALL", 3, "Medium fireball", "dim",
                      35, 3),
        ]

        assert len(report.events_in_circle(1)) == 1
        assert len(report.events_in_circle(3)) == 1
        assert len(report.events_in_circle(2)) == 0

    def test_global_events(self):
        """Test filtering global events."""
        report = self._make_report()
        global_events = report.global_events()

        assert len(global_events) == 2  # Space weather + NEO

    def test_events_beyond_circles(self):
        """Test filtering beyond-circle events."""
        report = self._make_report()
        beyond = report.events_beyond_circles()

        assert len(beyond) == 1  # Cleveland bolide at 1850mi

    def test_to_lexicon_structure(self):
        """Test full Lexicon report structure."""
        report = self._make_report()
        lexicon = report.to_lexicon()

        # Check required sections
        assert "nightwatch-scan." in lexicon
        assert "varek:" in lexicon
        assert "home-base: Nevada" in lexicon
        assert "events-found:" in lexicon
        assert "scan-complete." in lexicon
        assert "es-home-nightwatch." in lexicon
        assert "presa-when-called." in lexicon

    def test_to_lexicon_has_circles(self):
        """Test that Lexicon report has circle sections."""
        report = self._make_report()
        lexicon = report.to_lexicon()

        assert "circle-1" in lexicon
        assert "scan-clear." in lexicon  # Empty circles show clear

    def test_to_lexicon_beyond_section(self):
        """Test beyond-circles section in Lexicon."""
        report = self._make_report()
        lexicon = report.to_lexicon()

        assert "beyond-circles" in lexicon

    def test_to_summary(self):
        """Test voice summary output."""
        report = self._make_report()
        summary = report.to_summary()

        assert "3 events" in summary
        assert "2 alerts" in summary

    def test_to_summary_with_storm(self):
        """Test voice summary includes space weather."""
        report = self._make_report()
        report.space_weather = SpaceWeatherSummary(
            timestamp=datetime.utcnow(),
            current_kp=KpReading(datetime.utcnow(), 7.0, True),
            geomagnetic_level=GeomagneticLevel.G3_STRONG,
        )

        summary = report.to_summary()
        assert "G3" in summary

    def test_to_summary_with_upcoming_shower(self):
        """Test voice summary includes upcoming shower when within 7 days."""
        from datetime import date as date_type
        report = self._make_report()

        # Use a shower date within 7 days so it appears in summary
        today = date_type.today()
        near_peak = today + timedelta(days=3)

        report.upcoming_showers = [
            MeteorShower(
                name="TestShower",
                peak_start=near_peak,
                peak_end=near_peak + timedelta(days=1),
                zhr=100,
                radiant_ra=271.0,
                radiant_dec=34.0,
                radiant_constellation="Lyra",
                velocity_km_s=49.0,
                parent_body="Test Parent",
            )
        ]

        summary = report.to_summary()
        assert "TestShower" in summary


class TestHourlyScanRunner:
    """Test the scan runner logic."""

    def test_assign_circle_innermost(self):
        """Test event assignment to innermost circle."""
        runner = HourlyScanRunner()
        pattern = generate_hopi_circles(38.9, -117.4)

        # 5 miles from home -> circle 1 (10mi radius)
        circle = runner._assign_circle(5.0, pattern)
        assert circle == 1

    def test_assign_circle_middle(self):
        """Test event assignment to middle circle."""
        runner = HourlyScanRunner()
        pattern = generate_hopi_circles(38.9, -117.4)

        # 30 miles from home -> circle 3 (40mi radius)
        circle = runner._assign_circle(30.0, pattern)
        assert circle == 3

    def test_assign_circle_beyond(self):
        """Test event assignment beyond all circles."""
        runner = HourlyScanRunner()
        pattern = generate_hopi_circles(38.9, -117.4)

        # 500 miles from home -> beyond all circles
        circle = runner._assign_circle(500.0, pattern)
        assert circle is None

    def test_fireball_to_event_close(self):
        """Test fireball event creation for close event."""
        runner = HourlyScanRunner()
        pattern = generate_hopi_circles(38.9, -117.4)

        fb = Fireball(
            date=datetime(2026, 3, 21, 5, 0),
            latitude=39.0,
            longitude=-117.5,
            altitude_km=80,
            velocity_km_s=20,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )

        event = runner._fireball_to_event(fb, pattern)
        assert event is not None
        assert event.category == "FIREBALL"
        assert event.priority == 1  # Very close = ALERT
        assert event.circle_number is not None
        assert event.distance_miles < 20

    def test_fireball_to_event_distant(self):
        """Test fireball event creation for distant event."""
        runner = HourlyScanRunner()
        pattern = generate_hopi_circles(38.9, -117.4)

        # Cleveland bolide
        fb = Fireball(
            date=datetime(2026, 3, 17, 12, 57),
            latitude=41.2,
            longitude=-81.9,
            altitude_km=50,
            velocity_km_s=20,
            total_radiated_energy_j=1e14,
            calculated_total_impact_energy_kt=0.25,
        )

        event = runner._fireball_to_event(fb, pattern)
        assert event is not None
        assert event.category == "FIREBALL"
        assert event.distance_miles > 1000
        assert event.circle_number is None  # Beyond circles

    def test_fireball_to_event_no_coords(self):
        """Test fireball without coordinates returns None."""
        runner = HourlyScanRunner()
        pattern = generate_hopi_circles(38.9, -117.4)

        fb = Fireball(
            date=datetime.utcnow(),
            latitude=None,
            longitude=None,
            altitude_km=None,
            velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None,
        )

        event = runner._fireball_to_event(fb, pattern)
        assert event is None

    def test_neo_to_event_routine(self):
        """Test NEO event creation for routine approach."""
        runner = HourlyScanRunner()

        neo = CloseApproach(
            designation="2026 FS",
            close_approach_date=datetime(2026, 3, 21),
            distance_au=0.0034,
            distance_km=0.0034 * AU_KM,
            velocity_km_s=9.6,
            diameter_min_m=10,
            diameter_max_m=22,
            absolute_magnitude=26.5,
        )

        event = runner._neo_to_event(neo)
        assert event.category == "NEO"
        assert event.distance_miles is None  # Orbital
        assert event.circle_number is None  # All circles

    def test_neo_to_event_pha(self):
        """Test NEO event creation for PHA."""
        runner = HourlyScanRunner()

        neo = CloseApproach(
            designation="99942 Apophis",
            close_approach_date=datetime(2029, 4, 13),
            distance_au=0.000254,
            distance_km=0.000254 * AU_KM,
            velocity_km_s=7.42,
            diameter_min_m=310,
            diameter_max_m=340,
            absolute_magnitude=19.7,
        )

        event = runner._neo_to_event(neo)
        assert event.priority == 1  # ALERT for PHA

    def test_space_weather_to_events_quiet(self):
        """Test space weather events during quiet conditions."""
        runner = HourlyScanRunner()

        summary = SpaceWeatherSummary(
            timestamp=datetime.utcnow(),
            geomagnetic_level=GeomagneticLevel.QUIET,
        )

        events = runner._space_weather_to_events(summary)
        assert len(events) == 0  # No events during quiet

    def test_space_weather_to_events_storm(self):
        """Test space weather events during G3 storm."""
        runner = HourlyScanRunner()

        summary = SpaceWeatherSummary(
            timestamp=datetime.utcnow(),
            current_kp=KpReading(datetime.utcnow(), 7.0, True),
            geomagnetic_level=GeomagneticLevel.G3_STRONG,
            aurora_possible_at_site=True,
            tracking_affected=True,
            alerts=["G3 Strong Storm Watch"],
        )

        events = runner._space_weather_to_events(summary)
        assert len(events) >= 3  # Storm + aurora + tracking + alert

        categories = [e.category for e in events]
        assert "SPACE_WEATHER" in categories
        assert "AURORA" in categories

    def test_shower_to_event(self):
        """Test active shower event creation."""
        runner = HourlyScanRunner()

        shower = MeteorShower(
            name="Perseids",
            peak_start=date(2026, 8, 11),
            peak_end=date(2026, 8, 13),
            zhr=100,
            radiant_ra=46.0,
            radiant_dec=58.0,
            radiant_constellation="Perseus",
            velocity_km_s=59.0,
            parent_body="Comet 109P/Swift-Tuttle",
        )

        event = runner._shower_to_event(shower)
        assert event.category == "SHOWER"
        assert event.priority == 3  # Major shower (ZHR >= 50)
        assert "Perseids" in event.name

    def test_shower_to_event_minor(self):
        """Test minor shower gets lower priority."""
        runner = HourlyScanRunner()

        shower = MeteorShower(
            name="Ursids",
            peak_start=date(2026, 12, 21),
            peak_end=date(2026, 12, 22),
            zhr=10,
            radiant_ra=217.0,
            radiant_dec=76.0,
            radiant_constellation="Ursa Minor",
            velocity_km_s=33.0,
        )

        event = runner._shower_to_event(shower)
        assert event.priority == 4  # Minor shower (ZHR < 50)


class TestHopiCircleDistances:
    """Test distance calculations for circle assignment."""

    def test_nevada_to_cleveland(self):
        """Test distance from Nevada home to Cleveland OH."""
        distance = haversine_miles(38.9, -117.4, 41.4, -81.7)
        # Should be roughly 1800-2000 miles
        assert 1700 < distance < 2100

    def test_nevada_to_local(self):
        """Test distance to a local Nevada point."""
        distance = haversine_miles(38.9, -117.4, 39.0, -117.3)
        # Should be < 10 miles
        assert distance < 15

    def test_same_point(self):
        """Test zero distance."""
        distance = haversine_miles(38.9, -117.4, 38.9, -117.4)
        assert distance < 0.01


class TestMarch2026ScanScenario:
    """
    Full scenario test for March 21, 2026 hourly scan.
    Based on actual events found during research.
    """

    def test_march_21_2026_scan_events(self):
        """Test that a scan on March 21, 2026 would capture key events."""
        runner = HourlyScanRunner(
            home_lat=38.9,
            home_lon=-117.4,
            home_name="Nevada",
        )
        pattern = generate_hopi_circles(38.9, -117.4)

        # Cleveland Bolide (March 17, ~41.2N 81.9W)
        cleveland_fb = Fireball(
            date=datetime(2026, 3, 17, 12, 57),
            latitude=41.2,
            longitude=-81.9,
            altitude_km=50,
            velocity_km_s=20,
            total_radiated_energy_j=1e14,  # Very bright
            calculated_total_impact_energy_kt=0.25,
        )
        cleveland_event = runner._fireball_to_event(cleveland_fb, pattern)
        assert cleveland_event is not None
        assert cleveland_event.distance_miles > 1500
        assert cleveland_event.circle_number is None  # Beyond all circles

        # Asteroid 2026 FS (today, ~2.1 LD)
        neo_2026fs = CloseApproach(
            designation="2026 FS",
            close_approach_date=datetime(2026, 3, 21, 14, 0),
            distance_au=0.0054,  # ~2.1 LD
            distance_km=0.0054 * AU_KM,
            velocity_km_s=8.0,
            diameter_min_m=5,
            diameter_max_m=12,
            absolute_magnitude=28.0,
        )
        neo_event = runner._neo_to_event(neo_2026fs)
        assert neo_event.category == "NEO"
        assert neo_event.distance_miles is None  # Orbital

        # G3 Geomagnetic Storm
        g3_summary = SpaceWeatherSummary(
            timestamp=datetime(2026, 3, 21, 2, 0),
            current_kp=KpReading(datetime(2026, 3, 21, 1, 54), 7.0, True),
            geomagnetic_level=GeomagneticLevel.G3_STRONG,
            aurora_possible_at_site=True,
            tracking_affected=True,
            alerts=["G3 Strong Geomagnetic Storm Alert"],
        )
        sw_events = runner._space_weather_to_events(g3_summary)
        assert len(sw_events) >= 3

        # Verify all events would make it into report
        all_events = [cleveland_event, neo_event] + sw_events
        alert_count = sum(1 for e in all_events if e.priority <= 2)
        assert alert_count >= 2  # At least G3 tracking + 1 other


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
