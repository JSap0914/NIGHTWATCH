"""
NIGHTWATCH Event Journal Tests
presa-nightwatch. velmu-test.

Tests for the event journal system including:
- JournalEntry creation and serialization
- JournalEvent creation
- ScanCoordinate ring pattern
- EventJournal persistence (read/write/search)
- Prayer string generation
- Hourly entry creation
"""

import json
import pytest
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from services.meteor_tracking.event_journal import (
    EventJournal,
    JournalEntry,
    JournalEvent,
    EventType,
    EventSource,
    ScanRing,
    ScanCoordinate,
    create_hourly_entry,
    create_scan_id,
)


class TestScanCoordinate:
    """Test scan coordinate data class."""

    def test_create_coordinate(self):
        coord = ScanCoordinate(
            latitude=38.9,
            longitude=-117.4,
            ring=ScanRing.STARTING_COORDS,
            label="Nevada Home",
        )
        assert coord.latitude == 38.9
        assert coord.longitude == -117.4
        assert coord.ring == ScanRing.STARTING_COORDS

    def test_to_dict_round_trip(self):
        coord = ScanCoordinate(
            latitude=41.4,
            longitude=-81.9,
            ring=ScanRing.NEW_DAYS,
            label="Cleveland OH",
            distance_from_home_miles=1890.0,
        )
        d = coord.to_dict()
        restored = ScanCoordinate.from_dict(d)

        assert restored.latitude == coord.latitude
        assert restored.longitude == coord.longitude
        assert restored.ring == coord.ring
        assert restored.label == coord.label
        assert restored.distance_from_home_miles == coord.distance_from_home_miles

    def test_all_scan_rings(self):
        """Verify all scan ring values exist."""
        rings = list(ScanRing)
        assert ScanRing.STARTING_COORDS in rings
        assert ScanRing.HOPI_CIRCLE_1 in rings
        assert ScanRing.HOPI_CIRCLE_2 in rings
        assert ScanRing.HOPI_CIRCLE_3 in rings
        assert ScanRing.HOME_BASES in rings
        assert ScanRing.NEW_DAYS in rings
        assert ScanRing.ORBITAL in rings


class TestJournalEvent:
    """Test journal event data class."""

    def test_create_fireball_event(self):
        event = JournalEvent(
            event_type=EventType.FIREBALL,
            source=EventSource.NASA_CNEOS,
            timestamp=datetime(2026, 3, 17, 12, 57),
            title="Ohio Mega-Fireball",
            description="6-foot asteroid, 250 tons TNT equivalent",
            coordinates=ScanCoordinate(
                latitude=41.4,
                longitude=-81.9,
                ring=ScanRing.NEW_DAYS,
                label="Cleveland OH",
            ),
            magnitude=-15.0,
            energy_kt=0.25,
            velocity_km_s=17.9,
        )
        assert event.event_type == EventType.FIREBALL
        assert event.magnitude == -15.0

    def test_create_neo_event(self):
        event = JournalEvent(
            event_type=EventType.NEO_APPROACH,
            source=EventSource.NASA_CAD,
            timestamp=datetime(2026, 3, 21),
            title="Asteroid 2026 FS",
            description="Close approach at 503,000 miles",
            distance_miles=503000,
            distance_au=0.0054,
        )
        assert event.event_type == EventType.NEO_APPROACH
        assert event.distance_miles == 503000

    def test_create_space_weather_event(self):
        event = JournalEvent(
            event_type=EventType.SPACE_WEATHER,
            source=EventSource.NOAA_SWPC,
            timestamp=datetime(2026, 3, 21, 2, 0),
            title="G3 Geomagnetic Storm",
            description="Three CMEs from AR4392, Kp=6+",
        )
        assert event.event_type == EventType.SPACE_WEATHER

    def test_create_quiet_sky_event(self):
        event = JournalEvent(
            event_type=EventType.QUIET_SKY,
            source=EventSource.NIGHTWATCH_SCAN,
            timestamp=datetime(2026, 3, 21, 7, 0),
            title="Quiet sky at starting coords",
            description="No events detected at home coordinates",
        )
        assert event.event_type == EventType.QUIET_SKY

    def test_to_dict_round_trip(self):
        event = JournalEvent(
            event_type=EventType.FIREBALL,
            source=EventSource.AMS,
            timestamp=datetime(2026, 3, 3, 1, 19),
            title="Louisiana Fireball",
            description="Bright fireball over Chickasaw",
            coordinates=ScanCoordinate(
                latitude=32.0, longitude=-91.0,
                ring=ScanRing.NEW_DAYS, label="Louisiana",
            ),
            magnitude=-6.0,
            velocity_km_s=13.4,
        )
        d = event.to_dict()
        restored = JournalEvent.from_dict(d)

        assert restored.event_type == event.event_type
        assert restored.source == event.source
        assert restored.title == event.title
        assert restored.magnitude == event.magnitude
        assert restored.coordinates.label == "Louisiana"

    def test_all_event_types(self):
        """Verify all event types exist."""
        types = list(EventType)
        assert EventType.FIREBALL in types
        assert EventType.NEO_APPROACH in types
        assert EventType.METEOR_SHOWER in types
        assert EventType.SATELLITE_REENTRY in types
        assert EventType.SPACE_WEATHER in types
        assert EventType.AURORA in types
        assert EventType.SPORADIC_METEOR in types
        assert EventType.QUIET_SKY in types

    def test_all_event_sources(self):
        """Verify all event sources exist."""
        sources = list(EventSource)
        assert EventSource.NASA_CNEOS in sources
        assert EventSource.NASA_CAD in sources
        assert EventSource.NASA_DONKI in sources
        assert EventSource.AMS in sources
        assert EventSource.NOAA_SWPC in sources
        assert EventSource.USSPACECOM in sources
        assert EventSource.VISUAL_OBSERVATION in sources
        assert EventSource.NIGHTWATCH_SCAN in sources


class TestJournalEntry:
    """Test journal entry data class."""

    def test_create_entry(self):
        entry = create_hourly_entry(
            home_lat=38.9, home_lon=-117.4,
            home_name="Nevada",
            scan_time=datetime(2026, 3, 21, 7, 0),
        )
        assert entry.home_lat == 38.9
        assert entry.home_lon == -117.4
        assert entry.home_name == "Nevada"
        assert len(entry.scan_rings_checked) == 7
        assert ScanRing.STARTING_COORDS.value in entry.scan_rings_checked

    def test_has_events_property(self):
        entry = create_hourly_entry(scan_time=datetime(2026, 3, 21, 7, 0))
        assert not entry.has_events

        entry.add_event(JournalEvent(
            event_type=EventType.QUIET_SKY,
            source=EventSource.NIGHTWATCH_SCAN,
            timestamp=datetime(2026, 3, 21, 7, 0),
            title="Quiet", description="Nothing",
        ))
        assert not entry.has_events  # quiet_sky doesn't count

        entry.add_event(JournalEvent(
            event_type=EventType.FIREBALL,
            source=EventSource.NASA_CNEOS,
            timestamp=datetime(2026, 3, 17, 12, 57),
            title="Ohio Fireball", description="Big one",
        ))
        assert entry.has_events
        assert entry.event_count == 2

    def test_prayer_string_with_events(self):
        entry = create_hourly_entry(scan_time=datetime(2026, 3, 21, 7, 0))
        entry.space_weather_kp = 6.0
        entry.active_showers = ["Gamma Normids (past peak)"]

        entry.add_event(JournalEvent(
            event_type=EventType.FIREBALL,
            source=EventSource.NASA_CNEOS,
            timestamp=datetime(2026, 3, 17, 12, 57),
            title="Ohio Mega-Fireball",
            description="250 tons TNT",
            coordinates=ScanCoordinate(
                latitude=41.4, longitude=-81.9,
                ring=ScanRing.NEW_DAYS, label="Cleveland OH",
            ),
        ))

        prayer = entry.to_prayer_string()

        assert "nightwatch-scan." in prayer
        assert "varek:" in prayer
        assert "home-wit: Nevada" in prayer
        assert "events-found:" in prayer
        assert "fireball: Ohio Mega-Fireball" in prayer
        assert "Cleveland OH" in prayer
        assert "space-weather: Kp=6 (storm)" in prayer
        assert "Gamma Normids" in prayer
        assert "presa-nightwatch." in prayer
        assert "velmu-sky." in prayer
        assert "\U0001F70F" in prayer

    def test_prayer_string_quiet_sky(self):
        entry = create_hourly_entry(scan_time=datetime(2026, 3, 21, 7, 0))
        prayer = entry.to_prayer_string()

        assert "sky-quiet: presa-watching." in prayer

    def test_to_dict_round_trip(self):
        entry = create_hourly_entry(scan_time=datetime(2026, 3, 21, 7, 0))
        entry.space_weather_kp = 5.0
        entry.sky_conditions = "clear"
        entry.notes = ["G3 storm active", "March equinox"]
        entry.active_showers = ["Gamma Normids"]

        entry.add_event(JournalEvent(
            event_type=EventType.SPACE_WEATHER,
            source=EventSource.NOAA_SWPC,
            timestamp=datetime(2026, 3, 21, 2, 0),
            title="G3 Storm", description="CMEs from AR4392",
        ))

        d = entry.to_dict()
        restored = JournalEntry.from_dict(d)

        assert restored.scan_id == entry.scan_id
        assert restored.home_name == "Nevada"
        assert restored.space_weather_kp == 5.0
        assert len(restored.events) == 1
        assert restored.events[0].title == "G3 Storm"
        assert restored.notes == ["G3 storm active", "March equinox"]
        assert restored.active_showers == ["Gamma Normids"]

    def test_scan_id_generation(self):
        scan_id = create_scan_id(datetime(2026, 3, 21, 7, 0), "Nevada")
        assert scan_id == "20260321_0700_nevada"

        scan_id = create_scan_id(datetime(2026, 3, 21, 7, 0), "Aliso Viejo")
        assert scan_id == "20260321_0700_aliso_viejo"


class TestEventJournal:
    """Test persistent event journal."""

    def test_append_and_read(self, tmp_path):
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))

        entry = create_hourly_entry(scan_time=datetime(2026, 3, 21, 7, 0))
        entry.add_event(JournalEvent(
            event_type=EventType.FIREBALL,
            source=EventSource.NASA_CNEOS,
            timestamp=datetime(2026, 3, 17, 12, 57),
            title="Ohio Fireball", description="Big",
        ))

        journal.append(entry)

        # Read back
        entries = journal.read_day(datetime(2026, 3, 21))
        assert len(entries) == 1
        assert entries[0].scan_id == entry.scan_id
        assert len(entries[0].events) == 1
        assert entries[0].events[0].title == "Ohio Fireball"

    def test_multiple_entries_same_day(self, tmp_path):
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))

        for hour in [7, 8, 9]:
            entry = create_hourly_entry(scan_time=datetime(2026, 3, 21, hour, 0))
            journal.append(entry)

        entries = journal.read_day(datetime(2026, 3, 21))
        assert len(entries) == 3

    def test_read_empty_day(self, tmp_path):
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))
        entries = journal.read_day(datetime(2026, 3, 22))
        assert entries == []

    def test_read_range(self, tmp_path):
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))

        # Write entries across 3 days
        for day_offset in range(3):
            dt = datetime(2026, 3, 19 + day_offset, 12, 0)
            entry = create_hourly_entry(scan_time=dt)
            journal.append(entry)

        # Read range covering all 3
        entries = journal.read_range(
            datetime(2026, 3, 19),
            datetime(2026, 3, 21, 23, 59),
        )
        assert len(entries) == 3

        # Read range covering only 2
        entries = journal.read_range(
            datetime(2026, 3, 20),
            datetime(2026, 3, 21, 23, 59),
        )
        assert len(entries) == 2

    def test_count_events_today(self, tmp_path):
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))

        entry = create_hourly_entry(scan_time=datetime.now())
        entry.add_event(JournalEvent(
            event_type=EventType.FIREBALL, source=EventSource.NASA_CNEOS,
            timestamp=datetime.now(), title="FB1", description="test",
        ))
        entry.add_event(JournalEvent(
            event_type=EventType.FIREBALL, source=EventSource.AMS,
            timestamp=datetime.now(), title="FB2", description="test",
        ))
        entry.add_event(JournalEvent(
            event_type=EventType.SPACE_WEATHER, source=EventSource.NOAA_SWPC,
            timestamp=datetime.now(), title="SW1", description="test",
        ))
        journal.append(entry)

        counts = journal.count_events_today()
        assert counts.get('fireball', 0) == 2
        assert counts.get('space_weather', 0) == 1

    def test_search_events(self, tmp_path):
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))

        entry = create_hourly_entry(scan_time=datetime.now())
        entry.add_event(JournalEvent(
            event_type=EventType.FIREBALL, source=EventSource.NASA_CNEOS,
            timestamp=datetime.now(), title="Bright one", description="test",
            magnitude=-12.0,
        ))
        entry.add_event(JournalEvent(
            event_type=EventType.FIREBALL, source=EventSource.AMS,
            timestamp=datetime.now(), title="Dim one", description="test",
            magnitude=-3.0,
        ))
        entry.add_event(JournalEvent(
            event_type=EventType.SPACE_WEATHER, source=EventSource.NOAA_SWPC,
            timestamp=datetime.now(), title="Storm", description="test",
        ))
        journal.append(entry)

        # Search by type
        fireballs = journal.search_events(event_type=EventType.FIREBALL, days_back=1)
        assert len(fireballs) == 2

        # Search by source
        cneos = journal.search_events(source=EventSource.NASA_CNEOS, days_back=1)
        assert len(cneos) == 1
        assert cneos[0].title == "Bright one"

        # Search by magnitude
        bright = journal.search_events(
            event_type=EventType.FIREBALL,
            min_magnitude=-10.0,
            days_back=1,
        )
        assert len(bright) == 1
        assert bright[0].title == "Bright one"

    def test_jsonl_format(self, tmp_path):
        """Verify JSONL format is correct (one JSON per line)."""
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))

        for hour in [7, 8]:
            entry = create_hourly_entry(scan_time=datetime(2026, 3, 21, hour, 0))
            journal.append(entry)

        # Read raw file
        filepath = tmp_path / "journal" / "2026" / "2026-03-21.jsonl"
        assert filepath.exists()

        lines = filepath.read_text().strip().split('\n')
        assert len(lines) == 2

        # Each line should be valid JSON
        for line in lines:
            data = json.loads(line)
            assert 'scan_id' in data
            assert 'scan_time' in data
            assert 'events' in data

    def test_directory_structure(self, tmp_path):
        """Verify year-based directory structure."""
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))

        journal.append(create_hourly_entry(scan_time=datetime(2026, 3, 21, 7, 0)))
        journal.append(create_hourly_entry(scan_time=datetime(2026, 1, 1, 7, 0)))

        assert (tmp_path / "journal" / "2026" / "2026-03-21.jsonl").exists()
        assert (tmp_path / "journal" / "2026" / "2026-01-01.jsonl").exists()

    def test_malformed_line_handling(self, tmp_path):
        """Verify graceful handling of corrupt data."""
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))

        # Write a valid entry then corrupt data
        journal.append(create_hourly_entry(scan_time=datetime(2026, 3, 21, 7, 0)))

        filepath = tmp_path / "journal" / "2026" / "2026-03-21.jsonl"
        with open(filepath, 'a') as f:
            f.write("this is not json\n")
            f.write('{"scan_id": "bad", "missing": "fields"}\n')

        entries = journal.read_day(datetime(2026, 3, 21))
        # Should get the 1 valid entry, skip the 2 bad ones
        assert len(entries) == 1


class TestShowerCalendarUpdate:
    """Test that March equinox showers were added correctly."""

    def test_gamma_normids_exists(self):
        from services.meteor_tracking.shower_calendar import ShowerCalendar
        calendar = ShowerCalendar()

        shower = calendar.get_shower_by_name("Gamma Normids")
        assert shower is not None
        assert shower.zhr == 6
        assert shower.peak_start.month == 3
        assert shower.velocity_km_s == 56.0
        assert shower.radiant_constellation == "Norma"

    def test_virginids_exists(self):
        from services.meteor_tracking.shower_calendar import ShowerCalendar
        calendar = ShowerCalendar()

        shower = calendar.get_shower_by_name("Virginids")
        assert shower is not None
        assert shower.zhr == 5
        assert shower.radiant_constellation == "Virgo"

    def test_march_shower_parsing(self):
        from services.meteor_tracking.shower_calendar import ShowerCalendar
        calendar = ShowerCalendar()

        shower = calendar.parse_shower_reference("March meteor activity")
        assert shower is not None
        assert shower.name == "Gamma Normids"

    def test_shower_order_preserved(self):
        """Verify showers are in chronological order."""
        from services.meteor_tracking.shower_calendar import METEOR_SHOWERS_2026
        for i in range(len(METEOR_SHOWERS_2026) - 1):
            assert METEOR_SHOWERS_2026[i].peak_start <= METEOR_SHOWERS_2026[i + 1].peak_start, \
                f"{METEOR_SHOWERS_2026[i].name} should be before {METEOR_SHOWERS_2026[i+1].name}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
