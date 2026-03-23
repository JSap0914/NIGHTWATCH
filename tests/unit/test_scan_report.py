"""
NIGHTWATCH Scan Report Tests
presa-nightwatch. velmu-test.
"""

import os
import pytest
import tempfile
from datetime import datetime, timedelta

from services.meteor_tracking.event_journal import EventJournal
from services.meteor_tracking.scan_report import (
    ScanReport,
    HopiCircleScan,
    HourlyScanReporter,
    SPORADIC_BACKGROUND_RATE,
)
from services.meteor_tracking.fireball_client import Fireball
from services.meteor_tracking.hopi_circles import generate_hopi_circles


@pytest.fixture
def tmp_db():
    """Create a temporary database file."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield path
    os.unlink(path)


@pytest.fixture
def journal(tmp_db):
    """Create a fresh EventJournal instance."""
    j = EventJournal(db_path=tmp_db)
    yield j
    j.close()


@pytest.fixture
def reporter(journal):
    """Create a HourlyScanReporter with test journal."""
    return HourlyScanReporter(
        journal=journal,
        home_lat=39.5,
        home_lon=-117.0,
        home_name="Nevada",
    )


def make_fireball(
    lat=39.5,
    lon=-117.0,
    date=None,
    velocity=20.0,
    energy=1e12,
    altitude=80.0,
    impact_energy=0.05,
) -> Fireball:
    """Helper to create test fireballs."""
    return Fireball(
        date=date or datetime(2026, 3, 23, 5, 30, 0),
        latitude=lat,
        longitude=lon,
        altitude_km=altitude,
        velocity_km_s=velocity,
        total_radiated_energy_j=energy,
        calculated_total_impact_energy_kt=impact_energy,
    )


class TestHourlyScanReporter:
    """Test the hourly scan report generator."""

    def test_generate_empty_report(self, reporter):
        """Test generating a report with no fireballs."""
        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=[],
        )

        assert isinstance(report, ScanReport)
        assert report.total_fireballs_found == 0
        assert report.new_fireballs == 0
        assert report.brightest_magnitude is None
        assert report.home_lat == 39.5
        assert report.home_lon == -117.0
        assert report.home_name == "Nevada"
        # Default: 10, 20, 40, 80 (160 exceeds max_radius=100)
        assert len(report.hopi_circles) == 4

    def test_generate_report_with_fireballs(self, reporter):
        """Test generating a report with fireball detections."""
        fireballs = [
            make_fireball(lat=39.6, lon=-117.1),  # Close to home
            make_fireball(lat=40.5, lon=-118.0),  # ~80mi away
        ]

        report = reporter.generate_report(
            fireballs=fireballs,
            known_ids=set(),
            sources_checked=["cneos", "ams"],
            errors=[],
        )

        assert report.total_fireballs_found == 2
        assert report.new_fireballs == 2
        assert report.brightest_magnitude is not None
        assert "cneos" in report.sources_checked
        assert "ams" in report.sources_checked

    def test_known_fireballs_not_counted_as_new(self, reporter):
        """Test that previously known fireballs aren't counted as new."""
        fb = make_fireball(lat=39.6, lon=-117.1)
        known = {fb.fireball_id}

        report = reporter.generate_report(
            fireballs=[fb],
            known_ids=known,
            sources_checked=["cneos"],
            errors=[],
        )

        assert report.total_fireballs_found == 1
        assert report.new_fireballs == 0

    def test_hopi_circles_populated(self, reporter):
        """Test that Hopi circles are generated with correct structure."""
        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=[],
        )

        assert len(report.hopi_circles) == 4  # 10, 20, 40, 80

        # Check circle ordering (inner to outer)
        radii = [hc.radius_miles for hc in report.hopi_circles]
        assert radii == sorted(radii)

        # Check priorities (1 = innermost)
        assert report.hopi_circles[0].priority == 1
        assert report.hopi_circles[-1].priority == 4

        # Each circle should have waypoints
        for hc in report.hopi_circles:
            assert len(hc.waypoints) == 8  # Default 8 waypoints per ring
            assert hc.notes  # Should have notes

    def test_fireballs_distributed_to_rings(self, reporter):
        """Test that fireballs are placed in correct Hopi circle rings."""
        fireballs = [
            make_fireball(lat=39.55, lon=-117.05),  # Very close (~5mi)
            make_fireball(
                lat=40.0, lon=-117.5,
                date=datetime(2026, 3, 23, 4, 0),
            ),  # ~40mi away
        ]

        report = reporter.generate_report(
            fireballs=fireballs,
            known_ids=set(),
            sources_checked=["cneos"],
            errors=[],
        )

        # Count total events across rings
        total_ring_events = sum(
            len(hc.events_in_ring) for hc in report.hopi_circles
        )
        assert total_ring_events == 2

    def test_errors_recorded(self, reporter):
        """Test that errors are captured in the report."""
        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=["CNEOS timeout", "AMS 503"],
        )

        assert len(report.errors) == 2
        assert "CNEOS timeout" in report.errors

    def test_scan_recorded_in_journal(self, reporter, journal):
        """Test that each scan is recorded in the journal."""
        assert journal.get_scan_count() == 0

        reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=[],
        )

        assert journal.get_scan_count() == 1

    def test_new_fireballs_recorded_in_journal(self, reporter, journal):
        """Test that new fireballs are recorded in the journal."""
        assert journal.get_entry_count() == 0

        fb = make_fireball(lat=39.6, lon=-117.1)
        reporter.generate_report(
            fireballs=[fb],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=[],
        )

        assert journal.get_entry_count() == 1
        entries = journal.get_entries()
        assert entries[0].entry_type == "fireball"

    def test_known_fireballs_not_rerecorded(self, reporter, journal):
        """Test that known fireballs aren't re-recorded."""
        fb = make_fireball(lat=39.6, lon=-117.1)

        # First scan - should record
        reporter.generate_report(
            fireballs=[fb],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=[],
        )
        assert journal.get_entry_count() == 1

        # Second scan - same FB now known
        reporter.generate_report(
            fireballs=[fb],
            known_ids={fb.fireball_id},
            sources_checked=["cneos"],
            errors=[],
        )
        # Should still be 1 (not re-recorded)
        assert journal.get_entry_count() == 1

    def test_estimated_rate_default(self, reporter):
        """Test that estimated rate defaults to sporadic background."""
        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=[],
            errors=[],
        )

        # No active showers in late March, so should be background rate
        assert report.estimated_rate == SPORADIC_BACKGROUND_RATE

    def test_total_search_area(self, reporter):
        """Test that total search area is calculated."""
        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=[],
            errors=[],
        )

        assert report.total_search_area_sq_miles > 0


class TestScanReportLexicon:
    """Test Lexicon-formatted report output."""

    def test_lexicon_format_basic(self, reporter):
        """Test basic Lexicon report formatting."""
        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=[],
        )

        text = report.to_lexicon()

        # Check key Lexicon elements
        assert "nightwatch-scan-report." in text
        assert "varek:" in text
        assert "starting-coords:" in text
        assert "39.5N 117.0W" in text
        assert "Nevada" in text
        assert "hopi-circles:" in text
        assert "home-bases:" in text
        assert "new-days:" in text
        assert "scan-results:" in text
        assert "journal:" in text
        assert "es-home-nightwatch." in text
        assert "presa-scan-complete." in text

    def test_lexicon_with_events(self, reporter):
        """Test Lexicon report with fireball events."""
        fb = make_fireball(lat=39.6, lon=-117.1)

        report = reporter.generate_report(
            fireballs=[fb],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=[],
        )

        text = report.to_lexicon()
        assert "fireballs-found: 1" in text
        assert "new-detections: 1" in text

    def test_lexicon_with_errors(self, reporter):
        """Test Lexicon report with errors."""
        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=["CNEOS timeout"],
        )

        text = report.to_lexicon()
        assert "errors: 1" in text
        assert "CNEOS timeout" in text

    def test_lexicon_hopi_circles_listed(self, reporter):
        """Test that all Hopi circles appear in Lexicon output."""
        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=[],
            errors=[],
        )

        text = report.to_lexicon()
        for i in range(1, len(report.hopi_circles) + 1):
            assert f"circle-{i} P{i}:" in text

    def test_lexicon_event_markers_on_circles(self, reporter):
        """Test that events are marked on Hopi circles in Lexicon."""
        # Fireball very close to home base
        fb = make_fireball(lat=39.55, lon=-117.05)

        report = reporter.generate_report(
            fireballs=[fb],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=[],
        )

        text = report.to_lexicon()
        assert "event(s)" in text


class TestScanReportDict:
    """Test dictionary serialization of reports."""

    def test_to_dict_structure(self, reporter):
        """Test that to_dict produces correct structure."""
        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=["cneos"],
            errors=[],
        )

        d = report.to_dict()
        assert 'report_id' in d
        assert 'timestamp' in d
        assert 'home' in d
        assert d['home']['lat'] == 39.5
        assert 'events' in d
        assert 'hopi_circles' in d
        assert 'showers' in d
        assert 'journal' in d

    def test_to_dict_hopi_circles(self, reporter):
        """Test Hopi circles in dict output."""
        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=[],
            errors=[],
        )

        d = report.to_dict()
        circles = d['hopi_circles']
        assert len(circles) == 4  # 10, 20, 40, 80
        assert circles[0]['circle'] == 1
        assert circles[0]['radius_miles'] == 10.0


class TestReporterConfiguration:
    """Test reporter with different configurations."""

    def test_custom_home_base(self, journal):
        """Test reporter with custom home coordinates."""
        reporter = HourlyScanReporter(
            journal=journal,
            home_lat=33.5676,
            home_lon=-117.7256,
            home_name="Aliso Viejo",
        )

        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=[],
            errors=[],
        )

        assert report.home_name == "Aliso Viejo"
        assert report.home_lat == 33.5676
        text = report.to_lexicon()
        assert "Aliso Viejo" in text

    def test_custom_hopi_parameters(self, journal):
        """Test reporter with custom Hopi circle parameters."""
        reporter = HourlyScanReporter(
            journal=journal,
            hopi_initial_radius=5.0,
            hopi_expansion=3.0,
            hopi_max_radius=200.0,
            hopi_num_circles=3,
        )

        report = reporter.generate_report(
            fireballs=[],
            known_ids=set(),
            sources_checked=[],
            errors=[],
        )

        assert len(report.hopi_circles) == 3
        assert report.hopi_circles[0].radius_miles == 5.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
