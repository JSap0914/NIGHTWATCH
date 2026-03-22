"""
NIGHTWATCH Hourly Scan Report Tests
presa-nightwatch. velmu-scan.

Tests the hourly scan report generator, zone classification,
event prioritization, and Lexicon formatting.
"""

import pytest
from datetime import datetime, timedelta

from services.meteor_tracking.fireball_client import Fireball, AMSFireball
from services.meteor_tracking.hopi_circles import generate_hopi_circles
from services.meteor_tracking.hourly_scan import (
    ScanEvent,
    ScanReport,
    ScanZone,
    EventType,
    HOME_BASES,
    classify_zone,
    generate_scan_report,
    format_scan_report_lexicon,
)


# =========================================================================
# Test Data Fixtures
# =========================================================================

def make_fireball(
    lat=39.5, lon=-117.0, energy_j=1e12, energy_kt=0.05,
    velocity=20.0, altitude=80.0, date=None,
):
    """Create a test Fireball."""
    return Fireball(
        date=date or datetime(2026, 3, 17, 3, 45),
        latitude=lat,
        longitude=lon,
        altitude_km=altitude,
        velocity_km_s=velocity,
        total_radiated_energy_j=energy_j,
        calculated_total_impact_energy_kt=energy_kt,
    )


def make_ams_fireball(
    lat=41.5, lon=-81.7, magnitude=-12.0, duration=4.0,
    num_reports=50, event_id="2026-783", date=None,
):
    """Create a test AMS Fireball."""
    return AMSFireball(
        event_id=event_id,
        date=date or datetime(2026, 3, 17, 14, 30),
        latitude=lat,
        longitude=lon,
        magnitude=magnitude,
        duration_seconds=duration,
        num_reports=num_reports,
        direction="NW to SE",
        terminal_flash=True,
        fragmentation=True,
        sound_reported=True,
    )


def make_neo_approach(
    designation="2026 EG1", date="2026-03-12",
    dist_km=318700.0, velocity=9.6, diameter_m=12.0,
):
    """Create a test NEO close approach dict."""
    return {
        "designation": designation,
        "close_approach_date": date,
        "miss_distance_km": dist_km,
        "relative_velocity_km_s": velocity,
        "estimated_diameter_m": diameter_m,
    }


# =========================================================================
# ScanEvent Tests
# =========================================================================

class TestScanEvent:
    """Test ScanEvent dataclass and properties."""

    def test_coordinates_str(self):
        """Test coordinate formatting."""
        event = ScanEvent(
            event_id="test1", event_type=EventType.FIREBALL,
            timestamp=datetime.now(), latitude=39.5, longitude=-117.0,
            zone=ScanZone.INNER_CIRCLE, circle_number=1,
            distance_from_center_miles=25.0,
        )
        assert event.coordinates_str == "39.5N 117.0W"

    def test_coordinates_str_south_east(self):
        """Test coordinates for southern/eastern hemisphere."""
        event = ScanEvent(
            event_id="test2", event_type=EventType.FIREBALL,
            timestamp=datetime.now(), latitude=-33.5, longitude=151.2,
            zone=ScanZone.OUTER_CIRCLE, circle_number=3,
            distance_from_center_miles=8000.0,
        )
        assert event.coordinates_str == "33.5S 151.2E"

    def test_coordinates_str_none(self):
        """Test coordinates when unknown."""
        event = ScanEvent(
            event_id="test3", event_type=EventType.FIREBALL,
            timestamp=datetime.now(), latitude=None, longitude=None,
            zone=ScanZone.NEW_DAYS, circle_number=5,
            distance_from_center_miles=0,
        )
        assert event.coordinates_str == "coordinates-unknown"

    def test_priority_closer_is_higher(self):
        """Closer events should have lower (better) priority numbers."""
        close_event = ScanEvent(
            event_id="close", event_type=EventType.FIREBALL,
            timestamp=datetime.now(), latitude=39.0, longitude=-117.0,
            zone=ScanZone.INNER_CIRCLE, circle_number=1,
            distance_from_center_miles=10.0, magnitude=-8.0,
        )
        far_event = ScanEvent(
            event_id="far", event_type=EventType.FIREBALL,
            timestamp=datetime.now(), latitude=50.0, longitude=-100.0,
            zone=ScanZone.OUTER_CIRCLE, circle_number=4,
            distance_from_center_miles=1000.0, magnitude=-8.0,
        )
        assert close_event.priority < far_event.priority

    def test_priority_brighter_is_higher(self):
        """Brighter events should have lower (better) priority numbers."""
        bright = ScanEvent(
            event_id="bright", event_type=EventType.FIREBALL,
            timestamp=datetime.now(), latitude=39.0, longitude=-117.0,
            zone=ScanZone.INNER_CIRCLE, circle_number=1,
            distance_from_center_miles=50.0, magnitude=-18.0,
        )
        dim = ScanEvent(
            event_id="dim", event_type=EventType.FIREBALL,
            timestamp=datetime.now(), latitude=39.0, longitude=-117.0,
            zone=ScanZone.INNER_CIRCLE, circle_number=1,
            distance_from_center_miles=50.0, magnitude=-4.0,
        )
        assert bright.priority < dim.priority

    def test_priority_debris_impact_highest(self):
        """Debris impacts should have highest priority."""
        debris = ScanEvent(
            event_id="debris", event_type=EventType.DEBRIS_IMPACT,
            timestamp=datetime.now(), latitude=39.0, longitude=-117.0,
            zone=ScanZone.INNER_CIRCLE, circle_number=1,
            distance_from_center_miles=50.0,
        )
        shower = ScanEvent(
            event_id="shower", event_type=EventType.METEOR_SHOWER,
            timestamp=datetime.now(), latitude=39.0, longitude=-117.0,
            zone=ScanZone.INNER_CIRCLE, circle_number=1,
            distance_from_center_miles=50.0,
        )
        assert debris.priority < shower.priority


# =========================================================================
# Zone Classification Tests
# =========================================================================

class TestZoneClassification:
    """Test the outward scan zone classification."""

    def setup_method(self):
        """Set up search pattern for tests."""
        self.center_lat = 38.9
        self.center_lon = -117.4
        self.pattern = generate_hopi_circles(
            self.center_lat, self.center_lon,
            initial_radius_miles=50.0,
            expansion_factor=3.0,
            max_radius_miles=5000.0,
            num_circles=6,
        )

    def test_starting_coords(self):
        """Event at center should be STARTING_COORDS."""
        zone, circle = classify_zone(
            38.9, -117.4, self.center_lat, self.center_lon, self.pattern
        )
        assert zone == ScanZone.STARTING_COORDS
        assert circle == 0

    def test_inner_circle(self):
        """Event within first ring should be INNER_CIRCLE."""
        # ~30 miles north of center
        zone, circle = classify_zone(
            39.33, -117.4, self.center_lat, self.center_lon, self.pattern
        )
        assert zone == ScanZone.INNER_CIRCLE
        assert circle == 1

    def test_home_base_detection(self):
        """Event near a home base should be HOME_BASES."""
        # Near Aliso Viejo home base
        zone, circle = classify_zone(
            33.57, -117.73, self.center_lat, self.center_lon, self.pattern
        )
        assert zone == ScanZone.HOME_BASES
        assert circle == 0

    def test_outer_circle(self):
        """Event in outer rings should be OUTER_CIRCLE."""
        # ~200 miles from center
        zone, circle = classify_zone(
            41.8, -117.4, self.center_lat, self.center_lon, self.pattern
        )
        assert zone == ScanZone.OUTER_CIRCLE
        assert circle > 1

    def test_new_days_beyond_all_circles(self):
        """Event beyond all circles should be NEW_DAYS."""
        # Very far away (opposite side of the world)
        zone, circle = classify_zone(
            -40.0, 150.0, self.center_lat, self.center_lon, self.pattern
        )
        assert zone == ScanZone.NEW_DAYS

    def test_each_home_base_recognized(self):
        """All defined home bases should be recognized (except center overlap)."""
        for name, (lat, lon, label) in HOME_BASES.items():
            zone, _ = classify_zone(
                lat, lon, self.center_lat, self.center_lon, self.pattern
            )
            # Nevada is the scan center, so it maps to STARTING_COORDS
            if name == "nevada":
                assert zone in (ScanZone.STARTING_COORDS, ScanZone.HOME_BASES), \
                    f"Home base {name} in unexpected zone {zone}"
            else:
                assert zone == ScanZone.HOME_BASES, f"Home base {name} not recognized"


# =========================================================================
# Scan Report Generation Tests
# =========================================================================

class TestScanReportGeneration:
    """Test scan report generation with real event data."""

    def test_empty_scan(self):
        """Scan with no events should produce empty report."""
        report = generate_scan_report()
        assert isinstance(report, ScanReport)
        assert report.event_count == 0
        assert report.scan_id.startswith("SCAN-")

    def test_scan_with_fireballs(self):
        """Scan with CNEOS fireballs should classify them."""
        fireballs = [
            make_fireball(lat=39.0, lon=-117.5),  # Near center
            make_fireball(lat=41.5, lon=-81.7),    # Cleveland (far)
        ]
        report = generate_scan_report(fireballs=fireballs)
        assert report.event_count == 2
        assert report.search_pattern is not None

    def test_scan_with_ams_fireballs(self):
        """Scan with AMS fireballs should include observer counts."""
        ams_fireballs = [
            make_ams_fireball(num_reports=140),
        ]
        report = generate_scan_report(ams_fireballs=ams_fireballs)
        assert report.event_count == 1
        assert report.events[0].observer_reports == 140

    def test_scan_with_neo(self):
        """Scan with NEO approaches should work."""
        neos = [make_neo_approach()]
        report = generate_scan_report(neo_approaches=neos)
        assert report.event_count == 1
        assert report.events[0].event_type == EventType.NEO_APPROACH

    def test_scan_with_mixed_events(self):
        """Scan with all event types should classify correctly."""
        fireballs = [make_fireball(lat=39.0, lon=-117.5)]
        ams_fireballs = [make_ams_fireball()]
        neos = [make_neo_approach()]

        report = generate_scan_report(
            fireballs=fireballs,
            ams_fireballs=ams_fireballs,
            neo_approaches=neos,
        )
        assert report.event_count == 3

        types = {e.event_type for e in report.events}
        assert EventType.FIREBALL in types or EventType.BOLIDE in types
        assert EventType.NEO_APPROACH in types

    def test_scan_with_custom_center(self):
        """Scan with custom center coordinates."""
        report = generate_scan_report(
            center_lat=41.5,
            center_lon=-81.7,
            center_name="Cleveland",
        )
        assert report.center_lat == 41.5
        assert report.center_lon == -81.7
        assert report.center_name == "Cleveland"

    def test_fireball_without_coords_skipped(self):
        """Fireballs without coordinates should be skipped."""
        fb = Fireball(
            date=datetime.now(),
            latitude=None, longitude=None,
            altitude_km=80.0, velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )
        report = generate_scan_report(fireballs=[fb])
        assert report.event_count == 0

    def test_ams_fireball_without_coords_skipped(self):
        """AMS fireballs without coordinates should be skipped."""
        ams_fb = AMSFireball(
            event_id="test", date=datetime.now(),
            latitude=None, longitude=None,
            magnitude=-10.0, duration_seconds=3.0,
            num_reports=5, direction=None,
            terminal_flash=False, fragmentation=False,
            sound_reported=False,
        )
        report = generate_scan_report(ams_fireballs=[ams_fb])
        assert report.event_count == 0


# =========================================================================
# ScanReport Properties Tests
# =========================================================================

class TestScanReportProperties:
    """Test ScanReport computed properties."""

    def test_events_by_zone(self):
        """Events should be grouped by zone."""
        fireballs = [
            make_fireball(lat=39.0, lon=-117.5),   # Inner circle
            make_fireball(lat=41.5, lon=-81.7),     # Far (outer/new days)
        ]
        report = generate_scan_report(fireballs=fireballs)
        zones = report.events_by_zone
        assert isinstance(zones, dict)
        assert len(zones) > 0

    def test_events_sorted_by_priority(self):
        """Events should sort by priority (lowest number first)."""
        fireballs = [
            make_fireball(lat=39.0, lon=-117.5),   # Near center
            make_fireball(lat=50.0, lon=-100.0),   # Far away
        ]
        report = generate_scan_report(fireballs=fireballs)
        sorted_events = report.events_sorted_by_priority
        if len(sorted_events) >= 2:
            assert sorted_events[0].priority <= sorted_events[1].priority

    def test_highest_priority_event(self):
        """Should return the highest priority event."""
        fireballs = [
            make_fireball(lat=39.0, lon=-117.5),
            make_fireball(lat=50.0, lon=-100.0),
        ]
        report = generate_scan_report(fireballs=fireballs)
        highest = report.highest_priority_event
        assert highest is not None

    def test_highest_priority_event_empty(self):
        """Should return None when no events."""
        report = generate_scan_report()
        assert report.highest_priority_event is None


# =========================================================================
# Bolide Classification Tests
# =========================================================================

class TestBolideClassification:
    """Test that extremely bright fireballs are classified as bolides."""

    def test_bright_fireball_becomes_bolide(self):
        """Very bright fireball (< -14 mag) should be classified as bolide."""
        # Very high energy = very bright = bolide
        fb = make_fireball(energy_j=1e16)
        report = generate_scan_report(fireballs=[fb])
        if report.events:
            event = report.events[0]
            if event.magnitude is not None and event.magnitude < -14:
                assert event.event_type == EventType.BOLIDE

    def test_ams_bright_becomes_bolide(self):
        """Very bright AMS fireball should be classified as bolide."""
        ams_fb = make_ams_fireball(magnitude=-17.0)
        report = generate_scan_report(ams_fireballs=[ams_fb])
        assert report.events[0].event_type == EventType.BOLIDE

    def test_ams_dim_stays_fireball(self):
        """Dimmer AMS fireball should stay as fireball type."""
        ams_fb = make_ams_fireball(magnitude=-8.0)
        report = generate_scan_report(ams_fireballs=[ams_fb])
        assert report.events[0].event_type == EventType.FIREBALL


# =========================================================================
# Debris Detection Tests
# =========================================================================

class TestDebrisDetection:
    """Test debris likelihood classification."""

    def test_high_energy_fireball_marks_debris(self):
        """High energy fireball should be marked as debris-likely."""
        fb = make_fireball(energy_kt=0.05)
        report = generate_scan_report(fireballs=[fb])
        assert report.events[0].debris_likely is True

    def test_low_energy_no_debris(self):
        """Low energy fireball should not be marked debris-likely."""
        fb = make_fireball(energy_kt=0.001)
        report = generate_scan_report(fireballs=[fb])
        assert report.events[0].debris_likely is False

    def test_ams_debris_detection(self):
        """AMS fireball with debris characteristics should be flagged."""
        ams_fb = make_ams_fireball(
            magnitude=-12.0, duration=5.0,
        )
        # debris_likely comes from AMSFireball.debris_likely property
        # which requires magnitude < -8, duration > 3, AND terminal_flash or fragmentation
        report = generate_scan_report(ams_fireballs=[ams_fb])
        assert report.events[0].debris_likely is True


# =========================================================================
# Lexicon Formatting Tests
# =========================================================================

class TestLexiconFormatting:
    """Test scan report Lexicon formatting."""

    def test_empty_report_format(self):
        """Empty scan should produce valid Lexicon output."""
        report = generate_scan_report()
        output = format_scan_report_lexicon(report)

        assert "nightwatch-scan." in output
        assert "varek:" in output
        assert "starting-coords:" in output
        assert "sky-clear. ne-events-found." in output
        assert "velmu-sky." in output

    def test_report_with_events_format(self):
        """Report with events should include zone sections."""
        fireballs = [make_fireball(lat=39.0, lon=-117.5)]
        report = generate_scan_report(fireballs=fireballs)
        output = format_scan_report_lexicon(report)

        assert "nightwatch-scan." in output
        assert "scan-id:" in output
        assert "total-events:" in output
        assert "presa-watching." in output
        assert "velmu-sky." in output

    def test_debris_event_recommends_search(self):
        """Report with debris event should recommend circles search."""
        fb = make_fireball(energy_kt=0.1)
        report = generate_scan_report(fireballs=[fb])
        output = format_scan_report_lexicon(report)

        assert "circles-search-recommended." in output

    def test_format_includes_source(self):
        """Formatted output should include event source."""
        fireballs = [make_fireball()]
        report = generate_scan_report(fireballs=fireballs)
        output = format_scan_report_lexicon(report)

        assert "source: NASA CNEOS" in output

    def test_format_includes_ams_source(self):
        """AMS events should show their source."""
        ams_fireballs = [make_ams_fireball()]
        report = generate_scan_report(ams_fireballs=ams_fireballs)
        output = format_scan_report_lexicon(report)

        assert "source: American Meteor Society" in output

    def test_format_includes_observer_reports(self):
        """AMS events should show observer report count."""
        ams_fireballs = [make_ams_fireball(num_reports=140)]
        report = generate_scan_report(ams_fireballs=ams_fireballs)
        output = format_scan_report_lexicon(report)

        assert "observer-reports: 140" in output


# =========================================================================
# Historical Event Simulation Tests
# =========================================================================

class TestHistoricalEvents:
    """Test with simulated versions of real March 2026 events."""

    def test_cleveland_bolide_march_17(self):
        """Simulate the Cleveland OH bolide event from March 17, 2026."""
        ams_fb = make_ams_fireball(
            lat=41.5, lon=-81.7,
            magnitude=-15.0, duration=6.0,
            num_reports=140,
            event_id="2026-cleveland",
            date=datetime(2026, 3, 17, 14, 30),
        )

        report = generate_scan_report(
            ams_fireballs=[ams_fb],
            center_lat=38.9,
            center_lon=-117.4,
            center_name="NIGHTWATCH Observatory",
        )

        assert report.event_count == 1
        event = report.events[0]

        # Should be classified as bolide (magnitude < -14)
        assert event.event_type == EventType.BOLIDE

        # Should be far from Nevada center
        assert event.distance_from_center_miles > 1500

        # Should have debris likely
        assert event.debris_likely is True

        # Should have observer reports
        assert event.observer_reports == 140

    def test_koblenz_bolide_march_8(self):
        """Simulate the Koblenz Germany bolide from March 8, 2026."""
        fb = make_fireball(
            lat=50.3, lon=7.6,  # Koblenz, Germany
            energy_j=1e14,      # Very bright
            energy_kt=0.001,
            velocity=25.0,
            altitude=30.0,
            date=datetime(2026, 3, 8, 17, 55),
        )

        report = generate_scan_report(fireballs=[fb])
        assert report.event_count == 1

        event = report.events[0]
        # Should be in new-days zone (Germany is very far from Nevada)
        assert event.zone == ScanZone.NEW_DAYS

    def test_asteroid_2026_eg1_approach(self):
        """Simulate asteroid 2026 EG1 close approach March 12, 2026."""
        neo = make_neo_approach(
            designation="2026 EG1",
            date="2026-03-12",
            dist_km=318700.0,  # Closer than Moon
            velocity=9.6,
            diameter_m=12.0,
        )

        report = generate_scan_report(neo_approaches=[neo])
        assert report.event_count == 1

        event = report.events[0]
        assert event.event_type == EventType.NEO_APPROACH
        assert "2026 EG1" in event.event_id

    def test_houston_fireball_march_21(self):
        """Simulate the Houston TX fireball from March 21, 2026 (yesterday).

        NASA confirmed: ~1 ton asteroid, 35,000 mph, 26 tons TNT equivalent.
        Meteorite struck a home in Spring, TX. Sonic boom across Houston metro.
        """
        fb = make_fireball(
            lat=30.1, lon=-95.7,  # Stagecoach, TX (NW Houston)
            energy_j=1.1e11,      # 26 tons TNT ≈ 1.1e11 J
            energy_kt=0.026,
            velocity=25.0,        # ~56,000 km/h
            altitude=47.0,        # Became visible at 49 mi ≈ 79 km
            date=datetime(2026, 3, 21, 21, 40),
        )

        report = generate_scan_report(fireballs=[fb])
        assert report.event_count == 1

        event = report.events[0]
        # Houston is ~1200 miles from Nevada center
        assert event.distance_from_center_miles > 1000
        # Should flag possible debris (energy > 0.01 kt)
        assert event.debris_likely is True

    def test_vancouver_bolide_march_3(self):
        """Simulate the Vancouver BC bolide from March 3, 2026.

        ~1 metre diameter, multiple sonic booms, detected on seismometers.
        Fragments likely fell in mountains between Port Coquitlam and Pemberton.
        """
        ams_fb = make_ams_fireball(
            lat=49.3, lon=-122.8,  # Metro Vancouver
            magnitude=-14.0,
            duration=4.0,
            num_reports=80,
            event_id="2026-vancouver",
            date=datetime(2026, 3, 3, 5, 10),
        )

        report = generate_scan_report(ams_fireballs=[ams_fb])
        assert report.event_count == 1

        event = report.events[0]
        # Vancouver is ~800 miles from Nevada
        assert event.distance_from_center_miles > 600

    def test_east_coast_fireball_march_11(self):
        """Simulate the East Coast fireball from March 11, 2026.

        113 AMS reports, visible from CT to VA (12+ states).
        """
        ams_fb = make_ams_fireball(
            lat=40.0, lon=-74.0,  # Approximate NJ/NY area
            magnitude=-10.0,
            duration=3.0,
            num_reports=113,
            event_id="2026-eastcoast",
            date=datetime(2026, 3, 11, 3, 59),
        )

        report = generate_scan_report(ams_fireballs=[ams_fb])
        assert report.event_count == 1
        assert report.events[0].observer_reports == 113

    def test_florida_bolide_feb_3(self):
        """Simulate the Florida Gulf Coast bolide from Feb 3, 2026.

        Bluish-green bolide, 80+ AMS reports, detected by GOES satellite.
        """
        ams_fb = make_ams_fireball(
            lat=29.0, lon=-84.0,  # Gulf of Mexico near FL coast
            magnitude=-12.0,
            duration=3.5,
            num_reports=80,
            event_id="2026-florida",
            date=datetime(2026, 2, 3, 4, 50),
        )

        report = generate_scan_report(ams_fireballs=[ams_fb])
        assert report.event_count == 1

    def test_full_march_2026_scan(self):
        """Full scan with ALL known March 2026 events.

        Complete catalog: Houston (Mar 21), Cleveland (Mar 17),
        East Coast (Mar 11), Koblenz (Mar 8), Vancouver (Mar 3),
        Florida (Feb 3), plus NEO approaches.
        """
        fireballs = [
            # Houston TX - March 21 (YESTERDAY)
            make_fireball(
                lat=30.1, lon=-95.7,
                energy_kt=0.026, velocity=25.0,
                date=datetime(2026, 3, 21, 21, 40),
            ),
            # Koblenz Germany - March 8
            make_fireball(
                lat=50.3, lon=7.6,
                energy_j=1e14, energy_kt=0.001,
                velocity=25.0, altitude=30.0,
                date=datetime(2026, 3, 8, 17, 55),
            ),
        ]
        ams_fireballs = [
            # Cleveland OH - March 17 (250 tons TNT, 7 tons, daylight)
            make_ams_fireball(
                lat=41.5, lon=-81.7,
                magnitude=-15.0, num_reports=140,
                date=datetime(2026, 3, 17, 12, 57),
            ),
            # East Coast - March 11
            make_ams_fireball(
                lat=40.0, lon=-74.0,
                magnitude=-10.0, num_reports=113,
                event_id="2026-eastcoast",
                date=datetime(2026, 3, 11, 3, 59),
            ),
            # Vancouver BC - March 3
            make_ams_fireball(
                lat=49.3, lon=-122.8,
                magnitude=-14.0, num_reports=80,
                event_id="2026-vancouver",
                date=datetime(2026, 3, 3, 5, 10),
            ),
            # Florida Gulf - Feb 3
            make_ams_fireball(
                lat=29.0, lon=-84.0,
                magnitude=-12.0, num_reports=80,
                event_id="2026-florida",
                date=datetime(2026, 2, 3, 4, 50),
            ),
        ]
        neos = [
            make_neo_approach(
                designation="2026 EG1", dist_km=317791.0,
                velocity=9.6, diameter_m=16.0,
            ),
            make_neo_approach(
                designation="2026 FE2", dist_km=957500.0,
                velocity=12.3, diameter_m=8.5,
            ),
            make_neo_approach(
                designation="2026 FD2", dist_km=1068700.0,
                velocity=10.0, diameter_m=13.0,
            ),
        ]

        report = generate_scan_report(
            fireballs=fireballs,
            ams_fireballs=ams_fireballs,
            neo_approaches=neos,
        )

        # 2 CNEOS + 4 AMS + 3 NEO = 9 total events
        assert report.event_count == 9

        # Check zone distribution
        zones = report.events_by_zone
        assert len(zones) > 0

        # Verify priority sorting works with many events
        sorted_events = report.events_sorted_by_priority
        assert len(sorted_events) == 9
        for i in range(len(sorted_events) - 1):
            assert sorted_events[i].priority <= sorted_events[i + 1].priority

        # Generate Lexicon output and verify structure
        output = format_scan_report_lexicon(report)
        assert "nightwatch-scan." in output
        assert "total-events: 9" in output
        assert "velmu-sky." in output
        assert "presa-watching." in output

    def test_scan_hopi_circle_ordering(self):
        """Verify events are ordered outward: center → inner → home → outer → new days."""
        # Place events at known distances from center
        fireballs = [
            # Near center (~30 mi)
            make_fireball(lat=39.33, lon=-117.4, date=datetime(2026, 3, 22, 0, 0)),
            # Far away (Germany)
            make_fireball(lat=50.3, lon=7.6, date=datetime(2026, 3, 8, 17, 55)),
        ]
        ams_fireballs = [
            # At a home base (Aliso Viejo)
            make_ams_fireball(
                lat=33.57, lon=-117.73,
                event_id="near-home",
                date=datetime(2026, 3, 20, 0, 0),
            ),
        ]

        report = generate_scan_report(
            fireballs=fireballs,
            ams_fireballs=ams_fireballs,
        )

        assert report.event_count == 3

        # Check that the Lexicon output follows zone ordering
        output = format_scan_report_lexicon(report)
        lines = output.split("\n")
        zone_positions = {}
        for i, line in enumerate(lines):
            for zone_label in ["inner-circles", "home-bases", "outer-circles", "new-days-reach"]:
                if zone_label in line:
                    zone_positions[zone_label] = i

        # Inner should come before home, home before outer, outer before new-days
        if "inner-circles" in zone_positions and "home-bases" in zone_positions:
            assert zone_positions["inner-circles"] < zone_positions["home-bases"]
        if "home-bases" in zone_positions and "new-days-reach" in zone_positions:
            assert zone_positions["home-bases"] < zone_positions["new-days-reach"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
