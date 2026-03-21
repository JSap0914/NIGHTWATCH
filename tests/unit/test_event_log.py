"""
NIGHTWATCH Event Log Tests
Tests for Hopi circle event mapping and hourly reporting.
"""

import pytest
import math
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from services.meteor_tracking.event_log import (
    EventType,
    HopiCircle,
    EventEntry,
    HourlyReport,
    EventLogger,
    calculate_bearing,
    bearing_to_compass,
)


class TestHopiCircle:
    """Test Hopi circle classification."""

    def test_from_distance_home(self):
        """Test home base classification."""
        assert HopiCircle.from_distance_miles(0) == HopiCircle.HOME_BASE
        assert HopiCircle.from_distance_miles(0.5) == HopiCircle.HOME_BASE

    def test_from_distance_inner(self):
        """Test inner watch circle."""
        assert HopiCircle.from_distance_miles(5) == HopiCircle.INNER_WATCH
        assert HopiCircle.from_distance_miles(10) == HopiCircle.INNER_WATCH

    def test_from_distance_regional(self):
        """Test regional circle."""
        assert HopiCircle.from_distance_miles(15) == HopiCircle.REGIONAL
        assert HopiCircle.from_distance_miles(20) == HopiCircle.REGIONAL

    def test_from_distance_extended(self):
        """Test extended circle."""
        assert HopiCircle.from_distance_miles(30) == HopiCircle.EXTENDED
        assert HopiCircle.from_distance_miles(40) == HopiCircle.EXTENDED

    def test_from_distance_continental(self):
        """Test continental circle."""
        assert HopiCircle.from_distance_miles(60) == HopiCircle.CONTINENTAL
        assert HopiCircle.from_distance_miles(80) == HopiCircle.CONTINENTAL

    def test_from_distance_global(self):
        """Test global circle."""
        assert HopiCircle.from_distance_miles(100) == HopiCircle.GLOBAL
        assert HopiCircle.from_distance_miles(5000) == HopiCircle.GLOBAL

    def test_radius_values(self):
        """Test nominal radius for each circle."""
        assert HopiCircle.HOME_BASE.radius_miles == 0
        assert HopiCircle.INNER_WATCH.radius_miles == 10
        assert HopiCircle.REGIONAL.radius_miles == 20
        assert HopiCircle.EXTENDED.radius_miles == 40
        assert HopiCircle.CONTINENTAL.radius_miles == 80
        assert HopiCircle.GLOBAL.radius_miles == float('inf')

    def test_labels(self):
        """Test human-readable labels."""
        assert "Home" in HopiCircle.HOME_BASE.label
        assert "Inner" in HopiCircle.INNER_WATCH.label
        assert "Global" in HopiCircle.GLOBAL.label


class TestBearing:
    """Test bearing calculations."""

    def test_bearing_north(self):
        """Test bearing due north."""
        bearing = calculate_bearing(39.0, -117.0, 40.0, -117.0)
        assert abs(bearing - 0) < 2  # Should be ~0 (north)

    def test_bearing_east(self):
        """Test bearing due east."""
        bearing = calculate_bearing(39.0, -117.0, 39.0, -116.0)
        assert abs(bearing - 90) < 2  # Should be ~90 (east)

    def test_bearing_south(self):
        """Test bearing due south."""
        bearing = calculate_bearing(39.0, -117.0, 38.0, -117.0)
        assert abs(bearing - 180) < 2  # Should be ~180 (south)

    def test_bearing_west(self):
        """Test bearing due west."""
        bearing = calculate_bearing(39.0, -117.0, 39.0, -118.0)
        assert abs(bearing - 270) < 2  # Should be ~270 (west)

    def test_bearing_northeast(self):
        """Test bearing northeast."""
        bearing = calculate_bearing(39.0, -117.0, 40.0, -116.0)
        assert 30 < bearing < 60  # Should be ~NE

    def test_bearing_to_compass_cardinal(self):
        """Test compass conversion for cardinal directions."""
        assert bearing_to_compass(0) == 'N'
        assert bearing_to_compass(90) == 'E'
        assert bearing_to_compass(180) == 'S'
        assert bearing_to_compass(270) == 'W'

    def test_bearing_to_compass_intercardinal(self):
        """Test compass conversion for intercardinal directions."""
        assert bearing_to_compass(45) == 'NE'
        assert bearing_to_compass(135) == 'SE'
        assert bearing_to_compass(225) == 'SW'
        assert bearing_to_compass(315) == 'NW'

    def test_bearing_to_compass_16point(self):
        """Test 16-point compass."""
        assert bearing_to_compass(22) == 'NNE'
        assert bearing_to_compass(67) == 'ENE'
        assert bearing_to_compass(112) == 'ESE'
        assert bearing_to_compass(337) == 'NNW'

    def test_bearing_wraps(self):
        """Test bearing wrapping at 360."""
        assert bearing_to_compass(359) == 'N'
        assert bearing_to_compass(1) == 'N'


class TestEventEntry:
    """Test EventEntry creation and serialization."""

    def test_create_entry(self):
        """Test basic entry creation."""
        entry = EventEntry(
            timestamp=datetime(2026, 3, 21, 4, 0),
            event_type=EventType.FIREBALL,
            title="Ohio Fireball",
            description="Large fireball over Cleveland",
            latitude=41.45,
            longitude=-82.18,
            distance_miles=1787,
            bearing_deg=75,
            hopi_circle=HopiCircle.GLOBAL,
            magnitude=-15,
            velocity_km_s=18.0,
            source="NASA_CNEOS",
        )
        assert entry.title == "Ohio Fireball"
        assert entry.hopi_circle == HopiCircle.GLOBAL

    def test_serialization_roundtrip(self):
        """Test to_dict and from_dict roundtrip."""
        entry = EventEntry(
            timestamp=datetime(2026, 3, 21, 4, 0),
            event_type=EventType.NEO_APPROACH,
            title="2026 FS",
            description="Bus-sized NEO at 1.3 LD",
            distance_miles=None,
            bearing_deg=None,
            hopi_circle=HopiCircle.GLOBAL,
            velocity_km_s=12.5,
            metadata={'distance_ld': 1.3, 'size_category': 'bus-sized'},
        )

        d = entry.to_dict()
        restored = EventEntry.from_dict(d)

        assert restored.title == entry.title
        assert restored.event_type == entry.event_type
        assert restored.hopi_circle == entry.hopi_circle
        assert restored.metadata['distance_ld'] == 1.3

    def test_all_event_types(self):
        """Test all event types are valid."""
        types = [
            EventType.FIREBALL,
            EventType.NEO_APPROACH,
            EventType.METEOR_SHOWER,
            EventType.SPACE_WEATHER,
            EventType.SATELLITE_REENTRY,
            EventType.AURORA,
            EventType.SPORADIC_METEOR,
        ]
        for t in types:
            entry = EventEntry(
                timestamp=datetime.utcnow(),
                event_type=t,
                title=f"Test {t.value}",
                description="Test",
            )
            d = entry.to_dict()
            assert d['event_type'] == t.value


class TestEventLogger:
    """Test EventLogger with Hopi circle mapping."""

    def setup_method(self):
        """Create logger with Nevada home base."""
        self.logger = EventLogger(
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada"
        )

    def test_map_local_event(self):
        """Test mapping a nearby event."""
        entry = self.logger.map_event(
            event_type=EventType.SPORADIC_METEOR,
            title="Local sporadic",
            description="Sporadic meteor overhead",
            latitude=39.5,
            longitude=-117.0,  # Same as home
        )
        assert entry.hopi_circle == HopiCircle.HOME_BASE
        assert entry.distance_miles is not None
        assert entry.distance_miles < 1

    def test_map_regional_event(self):
        """Test mapping an event ~15 miles away."""
        # About 15 miles north
        entry = self.logger.map_event(
            event_type=EventType.FIREBALL,
            title="Regional fireball",
            description="Fireball spotted",
            latitude=39.72,  # ~15mi north
            longitude=-117.0,
        )
        assert entry.hopi_circle in (HopiCircle.INNER_WATCH, HopiCircle.REGIONAL)
        assert entry.distance_miles is not None
        assert 10 < entry.distance_miles < 25

    def test_map_distant_event(self):
        """Test mapping the Ohio fireball (cross-country)."""
        entry = self.logger.map_event(
            event_type=EventType.FIREBALL,
            title="Ohio/Cleveland Meteor",
            description="6ft object, 7 tons, 250T TNT",
            latitude=41.45,
            longitude=-82.18,
            magnitude=-15,
            velocity_km_s=18.0,
            energy_kt=0.25,
            source="NASA_CNEOS",
            source_id="20260317-125642",
        )
        assert entry.hopi_circle == HopiCircle.GLOBAL
        assert entry.distance_miles is not None
        assert entry.distance_miles > 1000  # Cross-country
        assert entry.bearing_deg is not None
        assert 50 < entry.bearing_deg < 100  # ENE-ish

    def test_map_space_event(self):
        """Test mapping a space event (no coordinates)."""
        entry = self.logger.map_event(
            event_type=EventType.NEO_APPROACH,
            title="2026 FS",
            description="Bus-sized NEO at 1.3 LD",
            source="NASA_CAD",
        )
        assert entry.hopi_circle == HopiCircle.GLOBAL
        assert entry.distance_miles is None
        assert entry.bearing_deg is None

    def test_map_koblenz_meteor(self):
        """Test mapping the Koblenz meteor (transatlantic)."""
        entry = self.logger.map_event(
            event_type=EventType.FIREBALL,
            title="Koblenz Meteor",
            description="Chondrite meteorite recovered from roof",
            latitude=50.35,
            longitude=7.55,
            source="IMO",
            timestamp=datetime(2026, 3, 8, 17, 55),
        )
        assert entry.hopi_circle == HopiCircle.GLOBAL
        assert entry.distance_miles > 5000  # Transatlantic
        # Bearing should be roughly NE
        assert 20 < entry.bearing_deg < 60


class TestHourlyReport:
    """Test HourlyReport generation and formatting."""

    def _make_report(self):
        """Create a sample hourly report."""
        events = [
            EventEntry(
                timestamp=datetime(2026, 3, 21, 4, 0),
                event_type=EventType.SPACE_WEATHER,
                title="G3 Geomagnetic Storm",
                description="Kp=7.33, aurora possible",
                hopi_circle=HopiCircle.HOME_BASE,
            ),
            EventEntry(
                timestamp=datetime(2026, 3, 21, 4, 0),
                event_type=EventType.NEO_APPROACH,
                title="2026 FS",
                description="503,000 mi approach",
                hopi_circle=HopiCircle.GLOBAL,
                metadata={'distance_ld': 2.1},
            ),
            EventEntry(
                timestamp=datetime(2026, 3, 17, 12, 57),
                event_type=EventType.FIREBALL,
                title="Ohio/Cleveland Meteor",
                description="6ft object, 250T TNT",
                latitude=41.45,
                longitude=-82.18,
                distance_miles=1787,
                bearing_deg=75,
                hopi_circle=HopiCircle.GLOBAL,
                magnitude=-15,
            ),
        ]

        return HourlyReport(
            report_time=datetime(2026, 3, 21, 4, 0),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
            events=events,
            space_weather_summary="G3 storm, Kp=7.33",
            shower_status="quiet-period, Next: Lyrids (2026-04-21)",
            neo_count_today=1,
            fireball_count_48h=0,
        )

    def test_events_by_circle(self):
        """Test grouping events by Hopi circle."""
        report = self._make_report()
        grouped = report.events_by_circle()

        assert len(grouped[HopiCircle.HOME_BASE]) == 1
        assert grouped[HopiCircle.HOME_BASE][0].title == "G3 Geomagnetic Storm"
        assert len(grouped[HopiCircle.GLOBAL]) == 2

    def test_to_lexicon(self):
        """Test Lexicon-style output."""
        report = self._make_report()
        lexicon = report.to_lexicon()

        assert "nightwatch-hourly-report." in lexicon
        assert "varek:" in lexicon
        assert "home-base: Nevada" in lexicon
        assert "circle-0" in lexicon
        assert "circle-5" in lexicon
        assert "G3 Geomagnetic Storm" in lexicon
        assert "Ohio/Cleveland Meteor" in lexicon
        assert "es-home-nightwatch." in lexicon
        assert "presa-when-called." in lexicon

    def test_to_dict_serialization(self):
        """Test JSON serialization."""
        report = self._make_report()
        d = report.to_dict()

        assert d['home_name'] == "Nevada"
        assert len(d['events']) == 3
        assert d['neo_count_today'] == 1

        # Verify JSON-safe
        json_str = json.dumps(d)
        restored = json.loads(json_str)
        assert restored['home_name'] == "Nevada"

    def test_empty_report(self):
        """Test report with no events."""
        report = HourlyReport(
            report_time=datetime.utcnow(),
            home_lat=39.5,
            home_lon=-117.0,
            home_name="Nevada",
        )
        lexicon = report.to_lexicon()
        assert "quiet." in lexicon


class TestEventLoggerPersistence:
    """Test event log file persistence."""

    def test_save_and_load_report(self):
        """Test saving and loading reports to disk."""
        with tempfile.TemporaryDirectory() as tmpdir:
            logger = EventLogger(
                home_lat=39.5,
                home_lon=-117.0,
                home_name="Nevada",
                log_dir=tmpdir,
            )

            # Create and save a report
            entry = logger.map_event(
                event_type=EventType.FIREBALL,
                title="Test Fireball",
                description="Test event",
                latitude=40.0,
                longitude=-116.0,
            )

            report = logger.create_hourly_report(
                events=[entry],
                neo_count=0,
                fireball_count=1,
            )

            logger.save_report(report)

            # Verify file exists
            files = list(Path(tmpdir).glob('*_hourly.json'))
            assert len(files) == 1

            # Load and verify
            loaded = logger.load_reports()
            assert len(loaded) == 1
            assert loaded[0].home_name == "Nevada"
            assert len(loaded[0].events) == 1
            assert loaded[0].events[0].title == "Test Fireball"

    def test_no_log_dir_no_crash(self):
        """Test that save/load work gracefully without log_dir."""
        logger = EventLogger(home_lat=39.5, home_lon=-117.0)
        report = logger.create_hourly_report(events=[])
        logger.save_report(report)  # Should not crash
        loaded = logger.load_reports()
        assert loaded == []


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
