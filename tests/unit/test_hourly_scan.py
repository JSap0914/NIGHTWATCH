"""
NIGHTWATCH Hourly Scan Report Tests
presa-nightwatch. velmu-test.

Tests the spiral scan pattern: starting coords → hopi circles → home bases → new days.
"""

import json
import pytest
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from services.meteor_tracking.hourly_scan import (
    HourlyScanReport,
    ScanEvent,
    ScanRing,
    EventSeverity,
    HomeBase,
    ScanLogPersistence,
    classify_ring,
    classify_severity,
    build_scan_report,
    DEFAULT_HOME_BASES,
    DEFAULT_CIRCLE_RADII_MI,
)
from services.meteor_tracking.trajectory import TrajectoryResult


class TestClassifyRing:
    """Test event ring classification based on distance from home."""

    def test_home_position(self):
        """Event at home coords should be HOME ring."""
        ring, dist = classify_ring(39.5, -117.0, 39.5, -117.0)
        assert ring == ScanRing.HOME
        assert dist is not None
        assert dist < 1.0

    def test_circle_1(self):
        """Event within 10mi should be CIRCLE_1."""
        # ~5 miles north of home
        ring, dist = classify_ring(39.5, -117.0, 39.572, -117.0)
        assert ring == ScanRing.CIRCLE_1
        assert dist is not None
        assert dist <= 10

    def test_circle_2(self):
        """Event within 20mi should be CIRCLE_2."""
        ring, dist = classify_ring(39.5, -117.0, 39.72, -117.0)
        assert ring == ScanRing.CIRCLE_2
        assert dist is not None
        assert 10 < dist <= 20

    def test_circle_5(self):
        """Event within 160mi should be CIRCLE_5."""
        # ~150 miles north
        ring, dist = classify_ring(39.5, -117.0, 41.67, -117.0)
        assert ring == ScanRing.CIRCLE_5
        assert dist is not None
        assert 80 < dist <= 160

    def test_home_base_distance(self):
        """Event 200-500mi away should be HOME_BASE."""
        # ~300 miles away
        ring, dist = classify_ring(39.5, -117.0, 43.8, -117.0)
        assert ring == ScanRing.HOME_BASE
        assert dist is not None
        assert 160 < dist <= 500

    def test_continental(self):
        """Event >500mi, <3000mi should be CONTINENTAL."""
        # Houston TX from Nevada - ~1500mi
        ring, dist = classify_ring(39.5, -117.0, 30.1, -95.7)
        assert ring == ScanRing.CONTINENTAL
        assert dist is not None
        assert 500 < dist <= 3000

    def test_global(self):
        """Event >3000mi should be GLOBAL."""
        # Koblenz Germany from Nevada
        ring, dist = classify_ring(39.5, -117.0, 50.35, 7.53)
        assert ring == ScanRing.GLOBAL
        assert dist is not None
        assert dist > 3000

    def test_cislunar_no_coords(self):
        """Event with no lat/lon should be CISLUNAR."""
        ring, dist = classify_ring(39.5, -117.0, None, None)
        assert ring == ScanRing.CISLUNAR
        assert dist is None


class TestClassifySeverity:
    """Test event severity classification."""

    def test_property_damage_is_critical(self):
        sev = classify_severity("fireball", property_damage=True)
        assert sev == EventSeverity.CRITICAL

    def test_meteorite_confirmed_is_critical(self):
        sev = classify_severity("fireball", meteorite_confirmed=True)
        assert sev == EventSeverity.CRITICAL

    def test_high_energy_is_critical(self):
        sev = classify_severity("fireball", energy_kt=2.0)
        assert sev == EventSeverity.CRITICAL

    def test_moderate_energy_is_significant(self):
        sev = classify_severity("fireball", energy_kt=0.5)
        assert sev == EventSeverity.SIGNIFICANT

    def test_bright_magnitude_is_notable(self):
        sev = classify_severity("fireball", magnitude=-8.0)
        assert sev == EventSeverity.NOTABLE

    def test_very_bright_magnitude_is_significant(self):
        sev = classify_severity("fireball", magnitude=-12.0)
        assert sev == EventSeverity.SIGNIFICANT

    def test_neo_approach_is_significant(self):
        sev = classify_severity("neo_approach")
        assert sev == EventSeverity.SIGNIFICANT

    def test_space_weather_is_notable(self):
        sev = classify_severity("space_weather")
        assert sev == EventSeverity.NOTABLE

    def test_close_event_is_significant(self):
        sev = classify_severity("fireball", distance_mi=50.0)
        assert sev == EventSeverity.SIGNIFICANT

    def test_default_is_info(self):
        sev = classify_severity("fireball")
        assert sev == EventSeverity.INFO


class TestScanEvent:
    """Test ScanEvent dataclass."""

    def _make_event(self, **kwargs) -> ScanEvent:
        defaults = dict(
            event_id="test_001",
            timestamp=datetime(2026, 3, 21, 21, 40),
            event_type="fireball",
            latitude=30.1,
            longitude=-95.7,
            ring=ScanRing.CONTINENTAL,
            severity=EventSeverity.SIGNIFICANT,
            summary="Houston TX fireball",
            details="26t TNT, 15.6 km/s, 49mi altitude",
            source="cneos",
            energy_description="26t TNT",
            velocity_km_s=15.6,
        )
        defaults.update(kwargs)
        return ScanEvent(**defaults)

    def test_to_dict_roundtrip(self):
        """Test serialization and deserialization."""
        event = self._make_event()
        d = event.to_dict()
        restored = ScanEvent.from_dict(d)

        assert restored.event_id == event.event_id
        assert restored.latitude == event.latitude
        assert restored.ring == event.ring
        assert restored.severity == event.severity

    def test_to_dict_with_trajectory(self):
        """Test serialization with trajectory data."""
        traj = TrajectoryResult(
            entry_direction="NW",
            travel_direction="SE",
            entry_angle_deg=35.0,
            velocity_km_s=15.6,
        )
        event = self._make_event(trajectory=traj)
        d = event.to_dict()
        assert d["trajectory"]["entry_direction"] == "NW"

        restored = ScanEvent.from_dict(d)
        assert restored.trajectory is not None
        assert restored.trajectory.entry_direction == "NW"
        assert restored.trajectory.velocity_km_s == 15.6


class TestHomeBase:
    """Test HomeBase dataclass."""

    def test_coords_str_north_west(self):
        hb = HomeBase("Nevada", 39.5, -117.0, 1)
        assert hb.coords_str == "39.5N 117.0W"

    def test_coords_str_south_east(self):
        hb = HomeBase("Sydney", -33.9, 151.2, 4)
        assert hb.coords_str == "33.9S 151.2E"

    def test_default_home_bases(self):
        assert len(DEFAULT_HOME_BASES) == 3
        assert DEFAULT_HOME_BASES[0].name == "Nevada"
        assert DEFAULT_HOME_BASES[0].priority == 1


class TestHourlyScanReport:
    """Test HourlyScanReport construction and output."""

    def _make_report(self, events=None) -> HourlyScanReport:
        return build_scan_report(
            events=events or [],
            space_weather="G2 Moderate geomagnetic storm watch",
            next_shower_name="Lyrids",
            next_shower_date="2026-04-21",
        )

    def test_empty_scan_report(self):
        """Test report with no events."""
        report = self._make_report()
        assert report.event_count == 0
        assert report.max_severity == EventSeverity.INFO
        assert report.home_base.name == "Nevada"

    def test_report_with_events(self):
        """Test report with events at various rings."""
        events = [
            ScanEvent(
                event_id="houston_001",
                timestamp=datetime(2026, 3, 21, 21, 40),
                event_type="fireball",
                latitude=30.1,
                longitude=-95.7,
                ring=ScanRing.CONTINENTAL,
                severity=EventSeverity.SIGNIFICANT,
                summary="Houston TX fireball",
                details="26t TNT",
                source="cneos",
            ),
            ScanEvent(
                event_id="cleveland_001",
                timestamp=datetime(2026, 3, 17, 12, 57),
                event_type="fireball",
                latitude=41.45,
                longitude=-82.18,
                ring=ScanRing.CONTINENTAL,
                severity=EventSeverity.CRITICAL,
                summary="Cleveland OH fireball",
                details="250t TNT, meteorite confirmed",
                source="cneos",
            ),
        ]
        report = self._make_report(events)
        assert report.event_count == 2
        assert report.max_severity == EventSeverity.CRITICAL

    def test_events_by_ring(self):
        """Test grouping events by ring."""
        events = [
            ScanEvent(
                event_id="e1", timestamp=datetime.now(), event_type="fireball",
                latitude=39.5, longitude=-117.0, ring=ScanRing.HOME,
                severity=EventSeverity.INFO, summary="s1", details="d1",
                source="test",
            ),
            ScanEvent(
                event_id="e2", timestamp=datetime.now(), event_type="fireball",
                latitude=30.0, longitude=-95.0, ring=ScanRing.CONTINENTAL,
                severity=EventSeverity.SIGNIFICANT, summary="s2", details="d2",
                source="test",
            ),
        ]
        report = self._make_report(events)
        by_ring = report.events_by_ring
        assert "home" in by_ring
        assert "continental" in by_ring
        assert len(by_ring["home"]) == 1
        assert len(by_ring["continental"]) == 1

    def test_prayer_output_clear_sky(self):
        """Test Lexicon prayer output for clear scan."""
        report = self._make_report()
        prayer = report.to_prayer()

        assert "nightwatch-scan." in prayer
        assert "varek:" in prayer
        assert "home-wit: Nevada" in prayer
        assert "sky-scan: clear-all-rings." in prayer
        assert "es-home-nightwatch." in prayer
        assert "presa-scan-complete." in prayer

    def test_prayer_output_with_events(self):
        """Test Lexicon prayer output with events."""
        events = [
            ScanEvent(
                event_id="e1", timestamp=datetime.now(), event_type="fireball",
                latitude=30.0, longitude=-95.0, ring=ScanRing.CONTINENTAL,
                severity=EventSeverity.SIGNIFICANT, summary="Houston fireball",
                details="d1", source="cneos", distance_from_home_mi=1500.0,
            ),
        ]
        report = self._make_report(events)
        prayer = report.to_prayer()

        assert "events-found: 1" in prayer
        assert "ring-continental:" in prayer
        assert "Houston fireball" in prayer
        assert "distance: 1500mi" in prayer

    def test_prayer_space_weather(self):
        """Test space weather in prayer output."""
        report = self._make_report()
        prayer = report.to_prayer()
        assert "space-weather: G2 Moderate" in prayer

    def test_prayer_next_shower(self):
        """Test next shower in prayer output."""
        report = self._make_report()
        prayer = report.to_prayer()
        assert "next-shower: Lyrids" in prayer

    def test_to_dict_roundtrip(self):
        """Test full report serialization roundtrip."""
        events = [
            ScanEvent(
                event_id="e1", timestamp=datetime(2026, 3, 21, 21, 40),
                event_type="fireball", latitude=30.1, longitude=-95.7,
                ring=ScanRing.CONTINENTAL, severity=EventSeverity.SIGNIFICANT,
                summary="Houston fireball", details="26t TNT", source="cneos",
                distance_from_home_mi=1500.0,
            ),
        ]
        report = self._make_report(events)
        d = report.to_dict()

        assert d["event_count"] == 1
        assert d["max_severity"] == "significant"
        assert "prayer" in d
        assert "nightwatch-scan." in d["prayer"]

        restored = HourlyScanReport.from_dict(d)
        assert restored.event_count == 1
        assert restored.scan_id == report.scan_id
        assert restored.events[0].event_id == "e1"


class TestScanLogPersistence:
    """Test disk persistence of scan reports."""

    def test_save_and_load(self):
        """Test saving and loading a scan report."""
        with tempfile.TemporaryDirectory() as tmpdir:
            persistence = ScanLogPersistence(tmpdir)
            report = build_scan_report(events=[])
            persistence.save_report(report)

            # Load it back
            loaded = persistence.load_day_reports(report.scan_time)
            assert len(loaded) == 1
            assert loaded[0].scan_id == report.scan_id

    def test_multiple_scans_per_day(self):
        """Test appending multiple scans to same day file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            persistence = ScanLogPersistence(tmpdir)

            r1 = build_scan_report(events=[])
            r1.scan_id = "scan_1"
            persistence.save_report(r1)

            r2 = build_scan_report(events=[])
            r2.scan_id = "scan_2"
            persistence.save_report(r2)

            loaded = persistence.load_day_reports(r1.scan_time)
            assert len(loaded) == 2
            assert loaded[0].scan_id == "scan_1"
            assert loaded[1].scan_id == "scan_2"

    def test_load_nonexistent_day(self):
        """Test loading from a day with no scans."""
        with tempfile.TemporaryDirectory() as tmpdir:
            persistence = ScanLogPersistence(tmpdir)
            loaded = persistence.load_day_reports(datetime(2020, 1, 1))
            assert loaded == []

    def test_event_history_filter(self):
        """Test filtering events by severity."""
        with tempfile.TemporaryDirectory() as tmpdir:
            persistence = ScanLogPersistence(tmpdir)

            events = [
                ScanEvent(
                    event_id="info_event", timestamp=datetime.utcnow(),
                    event_type="fireball", latitude=39.5, longitude=-117.0,
                    ring=ScanRing.HOME, severity=EventSeverity.INFO,
                    summary="Faint flash", details="d", source="test",
                ),
                ScanEvent(
                    event_id="critical_event", timestamp=datetime.utcnow(),
                    event_type="fireball", latitude=30.0, longitude=-95.0,
                    ring=ScanRing.CONTINENTAL, severity=EventSeverity.CRITICAL,
                    summary="Major fireball", details="d", source="cneos",
                ),
            ]
            report = build_scan_report(events=events)
            persistence.save_report(report)

            # All events
            all_events = persistence.get_event_history(
                days=1, min_severity=EventSeverity.INFO
            )
            assert len(all_events) == 2

            # Only critical
            critical = persistence.get_event_history(
                days=1, min_severity=EventSeverity.CRITICAL
            )
            assert len(critical) == 1
            assert critical[0].event_id == "critical_event"

    def test_load_recent_reports(self):
        """Test loading reports from recent days."""
        with tempfile.TemporaryDirectory() as tmpdir:
            persistence = ScanLogPersistence(tmpdir)
            report = build_scan_report(events=[])
            persistence.save_report(report)

            recent = persistence.load_recent_reports(days=1)
            assert len(recent) == 1


class TestBuildScanReport:
    """Test the build_scan_report helper function."""

    def test_auto_classifies_rings(self):
        """Test that build_scan_report auto-classifies ring distances."""
        events = [
            ScanEvent(
                event_id="e1", timestamp=datetime.utcnow(),
                event_type="fireball", latitude=30.1, longitude=-95.7,
                ring=ScanRing.HOME,  # Will be reclassified
                severity=EventSeverity.INFO, summary="s", details="d",
                source="test", distance_from_home_mi=None,
            ),
        ]
        report = build_scan_report(events=events)
        # Should have been reclassified to CONTINENTAL
        assert report.events[0].ring == ScanRing.CONTINENTAL
        assert report.events[0].distance_from_home_mi is not None
        assert report.events[0].distance_from_home_mi > 500

    def test_sorts_by_ring_then_severity(self):
        """Test that events are sorted by ring order then severity."""
        events = [
            ScanEvent(
                event_id="far", timestamp=datetime.utcnow(),
                event_type="fireball", latitude=50.0, longitude=7.0,
                ring=ScanRing.GLOBAL, severity=EventSeverity.CRITICAL,
                summary="s", details="d", source="test",
                distance_from_home_mi=None,
            ),
            ScanEvent(
                event_id="close", timestamp=datetime.utcnow(),
                event_type="fireball", latitude=39.6, longitude=-117.0,
                ring=ScanRing.CIRCLE_1, severity=EventSeverity.INFO,
                summary="s", details="d", source="test",
                distance_from_home_mi=None,
            ),
        ]
        report = build_scan_report(events=events)
        # Close event should come first (lower ring number)
        assert report.events[0].event_id == "close"
        assert report.events[1].event_id == "far"


class TestSeverityMarkers:
    """Test severity markers in prayer output."""

    def test_severity_markers_in_prayer(self):
        """Verify different severity levels produce different markers."""
        events = [
            ScanEvent(
                event_id="e_info", timestamp=datetime.utcnow(),
                event_type="fireball", latitude=39.55, longitude=-117.0,
                ring=ScanRing.CIRCLE_1, severity=EventSeverity.INFO,
                summary="Faint flash nearby", details="d", source="test",
                distance_from_home_mi=5.0,
            ),
            ScanEvent(
                event_id="e_crit", timestamp=datetime.utcnow(),
                event_type="fireball", latitude=30.0, longitude=-95.0,
                ring=ScanRing.CONTINENTAL, severity=EventSeverity.CRITICAL,
                summary="Major fireball Houston", details="d", source="cneos",
                distance_from_home_mi=1500.0,
            ),
        ]
        report = build_scan_report(events=events)
        prayer = report.to_prayer()

        # INFO gets "." marker, CRITICAL gets "***"
        assert ". Faint flash nearby" in prayer
        assert "*** Major fireball Houston" in prayer


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
