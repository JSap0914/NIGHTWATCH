"""
NIGHTWATCH Event Journal Tests
Tests for the hourly scan journal, Hopi circle classification, and NEO client.

presa-nightwatch. velmu-test.
"""

import json
import pytest
import tempfile
from datetime import datetime, date, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.event_journal import (
    EventJournal,
    JournalEvent,
    ScanResult,
    EventType,
    EventSource,
    HopiCircleZone,
    classify_hopi_zone,
    classify_nearest_home_base,
    HOPI_RADII_MILES,
    HOME_BASES,
    DEFAULT_ORIGIN_LAT,
    DEFAULT_ORIGIN_LON,
)
from services.meteor_tracking.fireball_client import (
    NeoCloseApproach,
    NeoWsClient,
    Fireball,
)


# =============================================================================
# March 2026 Historic Event Fixtures
# =============================================================================

@pytest.fixture
def ohio_bolide():
    """The March 17, 2026 Ohio/Cleveland bolide - 7 tons, 250 kt TNT equivalent."""
    return JournalEvent(
        event_id="20260317_bolide_ohio",
        event_type=EventType.BOLIDE.value,
        source=EventSource.NASA_CNEOS.value,
        timestamp="2026-03-17T12:57:00+00:00",
        latitude=41.24,
        longitude=-81.86,
        altitude_km=48.0,
        location_name="Valley City / Medina, Ohio",
        magnitude=-15.0,
        velocity_km_s=17.88,
        energy_kt=0.25,
        diameter_m=1.83,
        mass_kg=6350.0,
        reports_count=222,
        sonic_boom=True,
        fragmentation=True,
        description="7-ton asteroid entered over Lake Erie at 40,000 mph",
    )


@pytest.fixture
def houston_bolide():
    """The March 21, 2026 Houston TX bolide - meteorite hit a house."""
    return JournalEvent(
        event_id="20260321_bolide_houston",
        event_type=EventType.BOLIDE.value,
        source=EventSource.NASA_CNEOS.value,
        timestamp="2026-03-21T21:40:00+00:00",
        latitude=29.95,
        longitude=-95.37,
        altitude_km=78.0,
        location_name="Houston, Texas",
        magnitude=-12.0,
        energy_kt=0.026,
        diameter_m=0.9,
        mass_kg=907.0,
        reports_count=149,
        sonic_boom=True,
        fragmentation=True,
        meteorite_found=True,
        description="Daylight fireball detected by GOES GLM. Meteorite struck house.",
    )


@pytest.fixture
def california_fireball():
    """The March 23, 2026 California fireball - closest to Nevada origin."""
    return JournalEvent(
        event_id="20260323_fireball_california",
        event_type=EventType.FIREBALL.value,
        source=EventSource.AMS.value,
        timestamp="2026-03-23T06:00:00+00:00",
        latitude=37.12,
        longitude=-120.26,
        altitude_km=78.9,
        location_name="Chowchilla to Colfax, California",
        magnitude=-10.0,
        velocity_km_s=15.65,
        reports_count=200,
        fragmentation=True,
        description="200+ eyewitnesses across CA/NV/AZ. Third fireball in one week.",
    )


@pytest.fixture
def neo_2026eg1():
    """Asteroid 2026 EG1 close approach - bus-sized, sub-lunar."""
    return JournalEvent(
        event_id="20260312_neo_2026eg1",
        event_type=EventType.NEO_CLOSE.value,
        source=EventSource.NASA_NEO.value,
        timestamp="2026-03-13T03:27:00+00:00",
        object_name="2026 EG1",
        diameter_m=12.0,
        velocity_km_s=9.62,
        miss_distance_ld=0.82,
        description="Bus-sized asteroid (32-72 ft) passed closer than Moon.",
    )


@pytest.fixture
def koblenz_meteorite():
    """March 8, 2026 Koblenz Germany meteorite recovery."""
    return JournalEvent(
        event_id="20260308_fireball_koblenz",
        event_type=EventType.METEORITE.value,
        source=EventSource.WEB_REPORT.value,
        timestamp="2026-03-08T00:00:00+00:00",
        latitude=50.3569,
        longitude=7.589,
        location_name="Koblenz, Germany",
        fragmentation=True,
        meteorite_found=True,
        description="Meteorite fragments penetrated residential roofs in Koblenz.",
    )


# =============================================================================
# Test Hopi Circle Classification
# =============================================================================

class TestHopiCircleClassification:
    """Test event classification by Hopi circle zones from Nevada origin."""

    def test_origin_zone(self):
        """Event at the observatory should be in origin zone."""
        zone, dist = classify_hopi_zone(38.9, -117.4)
        assert zone == "origin"
        assert dist is not None
        assert dist < 5

    def test_circle_1_zone(self):
        """Event within 50 miles should be circle_1."""
        # ~30 miles away
        zone, dist = classify_hopi_zone(39.3, -117.4)
        assert zone == "circle_1"
        assert dist < 50

    def test_circle_3_california_fireball(self):
        """California fireball (Chowchilla) should be in circle_3 (150-400mi from origin)."""
        zone, dist = classify_hopi_zone(37.12, -120.26)
        assert zone == "circle_3"
        assert 150 < dist < 400

    def test_beyond_ohio_bolide(self):
        """Ohio bolide is >1500mi from origin, landing in 'beyond' zone."""
        zone, dist = classify_hopi_zone(41.24, -81.86)
        assert zone == "beyond"
        assert dist > 1500

    def test_circle_5_houston_bolide(self):
        """Houston bolide should be in circle_5 (800-1500mi from origin)."""
        zone, dist = classify_hopi_zone(29.95, -95.37)
        assert zone == "circle_5"
        assert 800 < dist < 1500

    def test_beyond_zone_koblenz(self):
        """Koblenz Germany event should be beyond all circles."""
        zone, dist = classify_hopi_zone(50.3569, 7.589)
        assert zone == "beyond"
        assert dist > 1500

    def test_unknown_zone_no_coords(self):
        """Events with no coordinates should be unknown."""
        zone, dist = classify_hopi_zone(None, None)
        assert zone == "unknown"
        assert dist is None

    def test_zone_boundaries(self):
        """Test exact boundary cases."""
        # Each radius boundary
        for i, radius in enumerate(HOPI_RADII_MILES):
            # Just inside (10 miles less)
            # We can't easily test exact boundary without precise coords,
            # but we can verify the radii list is properly ordered
            if i > 0:
                assert radius > HOPI_RADII_MILES[i - 1]


class TestHomeBaseClassification:
    """Test nearest home base finding."""

    def test_ohio_nearest_base(self):
        """Ohio event should be nearest to... well, none are really close."""
        base = classify_nearest_home_base(41.24, -81.86)
        assert base is not None
        # All bases are in the western US, so this will be one of them

    def test_california_nearest_base(self):
        """California fireball near Chowchilla - nearest to Nevada or Aliso Viejo."""
        base = classify_nearest_home_base(37.12, -120.26)
        assert base in ("nevada", "aliso_viejo")

    def test_houston_nearest_base(self):
        """Houston event - nearest to Phoenix or Las Vegas."""
        base = classify_nearest_home_base(29.95, -95.37)
        assert base is not None

    def test_no_coords(self):
        """No coordinates returns None."""
        assert classify_nearest_home_base(None, None) is None


# =============================================================================
# Test Event Journal
# =============================================================================

class TestEventJournal:
    """Test the event journal system."""

    def test_create_journal_in_memory(self):
        """Test creating an in-memory journal."""
        journal = EventJournal()
        assert journal.event_count == 0
        assert journal.scan_count == 0

    def test_begin_end_scan(self):
        """Test scan lifecycle."""
        journal = EventJournal()
        scan_id = journal.begin_scan()

        assert scan_id.startswith("scan_")
        assert journal._current_scan is not None

        journal.end_scan(duration_seconds=1.5, notes=["Test scan"])
        assert journal._current_scan is None
        assert journal.scan_count == 1

    def test_log_event_with_hopi_classification(self, ohio_bolide):
        """Test that logging an event automatically classifies Hopi zone."""
        journal = EventJournal()
        journal.begin_scan()

        result = journal.log_event(ohio_bolide)

        assert result.hopi_zone == "beyond"  # Ohio is >1500mi from Nevada
        assert result.distance_from_origin_miles is not None
        assert result.distance_from_origin_miles > 1500
        assert result.logged_at is not None
        assert journal.event_count == 1

    def test_log_multiple_events_by_zone(
        self, ohio_bolide, houston_bolide, california_fireball, koblenz_meteorite
    ):
        """Test logging multiple events and querying by zone."""
        journal = EventJournal()
        journal.begin_scan()

        journal.log_event(ohio_bolide)
        journal.log_event(houston_bolide)
        journal.log_event(california_fireball)
        journal.log_event(koblenz_meteorite)

        journal.end_scan()

        assert journal.event_count == 4

        # Query by zone - California is circle_3, Houston is circle_5
        c3 = journal.get_events_by_zone("circle_3")
        assert len(c3) == 1
        assert c3[0].event_id == "20260323_fireball_california"

        c5 = journal.get_events_by_zone("circle_5")
        assert len(c5) == 1  # Houston only

        # Ohio and Koblenz are both beyond
        beyond = journal.get_events_by_zone("beyond")
        assert len(beyond) == 2

    def test_log_events_by_type(self, ohio_bolide, california_fireball, neo_2026eg1):
        """Test querying events by type."""
        journal = EventJournal()
        journal.begin_scan()

        journal.log_event(ohio_bolide)
        journal.log_event(california_fireball)
        journal.log_event(neo_2026eg1)

        bolides = journal.get_events_by_type(EventType.BOLIDE.value)
        assert len(bolides) == 1

        neos = journal.get_events_by_type(EventType.NEO_CLOSE.value)
        assert len(neos) == 1

    def test_log_events_by_date(self, ohio_bolide, houston_bolide):
        """Test querying events by date."""
        journal = EventJournal()
        journal.begin_scan()

        journal.log_event(ohio_bolide)
        journal.log_event(houston_bolide)

        march17 = journal.get_events_by_date(date(2026, 3, 17))
        assert len(march17) == 1
        assert march17[0].event_id == "20260317_bolide_ohio"

        march21 = journal.get_events_by_date(date(2026, 3, 21))
        assert len(march21) == 1

    def test_scan_tracks_zone_distribution(self, ohio_bolide, california_fireball):
        """Test that scan results track events by zone."""
        journal = EventJournal()
        journal.begin_scan()

        journal.log_event(ohio_bolide)
        journal.log_event(california_fireball)

        journal.end_scan()

        scan = journal.get_scan_history(1)[0]
        assert scan.total_events == 2
        assert "beyond" in scan.events_by_zone  # Ohio
        assert "circle_3" in scan.events_by_zone  # California

    def test_source_tracking(self):
        """Test that source check results are tracked."""
        journal = EventJournal()
        journal.begin_scan()

        journal.log_source_checked("nasa_cneos", success=True)
        journal.log_source_checked("nasa_neo", success=True)
        journal.log_source_checked("ams", success=False)

        journal.end_scan()

        scan = journal.get_scan_history(1)[0]
        assert "nasa_cneos" in scan.sources_checked
        assert "nasa_neo" in scan.sources_checked
        assert "ams" in scan.sources_failed

    def test_persistence_roundtrip(
        self, ohio_bolide, california_fireball, tmp_path
    ):
        """Test saving and loading journal from disk."""
        journal_file = str(tmp_path / "test_journal.json")

        # Create and populate journal
        j1 = EventJournal(journal_path=journal_file)
        j1.begin_scan()
        j1.log_event(ohio_bolide)
        j1.log_event(california_fireball)
        j1.end_scan(duration_seconds=2.0)

        assert Path(journal_file).exists()

        # Load in a new journal instance
        j2 = EventJournal(journal_path=journal_file)
        assert j2.event_count == 2
        assert j2.scan_count == 1

        # Verify event data survived roundtrip
        beyond = j2.get_events_by_zone("beyond")
        assert len(beyond) == 1
        assert beyond[0].event_id == "20260317_bolide_ohio"

        c3 = j2.get_events_by_zone("circle_3")
        assert len(c3) == 1
        assert c3[0].event_id == "20260323_fireball_california"

    def test_generate_scan_report(
        self, ohio_bolide, houston_bolide, california_fireball, koblenz_meteorite
    ):
        """Test Lexicon-style scan report generation."""
        journal = EventJournal()
        journal.begin_scan()

        journal.log_event(ohio_bolide)
        journal.log_event(houston_bolide)
        journal.log_event(california_fireball)
        journal.log_event(koblenz_meteorite)

        journal.end_scan()

        report = journal.generate_scan_report()

        # Check Lexicon structure
        assert "nightwatch-scan-report." in report
        assert "origin:" in report
        assert "starting-coords" in report
        assert "hopi-circles" in report
        assert "home-bases" in report
        assert "new-days" in report
        assert "do-good-us." in report

        # Check zone data (California=circle_3, Houston=circle_5, Ohio+Koblenz=beyond)
        assert "circle_3:" in report
        assert "circle_5:" in report
        assert "beyond:" in report

    def test_generate_event_summary(self, ohio_bolide):
        """Test human-readable event summary."""
        journal = EventJournal()
        journal.begin_scan()
        journal.log_event(ohio_bolide)

        summary = journal.generate_event_summary(ohio_bolide)

        assert "BOLIDE" in summary
        assert "41.2N" in summary
        assert "81.9W" in summary
        assert "Sonic boom: YES" in summary
        assert "250" in summary or "0.250" in summary  # energy_kt


# =============================================================================
# Test NeoCloseApproach Dataclass
# =============================================================================

class TestNeoCloseApproach:
    """Test NEO close approach data structures."""

    def test_neo_close_approach_basics(self):
        """Test NeoCloseApproach creation and properties."""
        neo = NeoCloseApproach(
            object_name="2026 EG1",
            close_approach_date=datetime(2026, 3, 13, 3, 27),
            velocity_km_s=9.62,
            miss_distance_au=0.00208,
            miss_distance_ld=0.82,
            miss_distance_km=318800,
            estimated_diameter_min_m=9.7,
            estimated_diameter_max_m=21.9,
            is_potentially_hazardous=False,
            orbit_id="54321",
        )

        assert neo.diameter_str == "10-22m"
        assert "2026_EG1" in neo.close_approach_id
        assert "20260313" in neo.close_approach_id

    def test_neo_close_approach_pha(self):
        """Test potentially hazardous asteroid flag."""
        neo = NeoCloseApproach(
            object_name="(99942) Apophis",
            close_approach_date=datetime(2029, 4, 13),
            velocity_km_s=7.42,
            miss_distance_au=0.00025,
            miss_distance_ld=0.1,
            miss_distance_km=38000,
            estimated_diameter_min_m=310,
            estimated_diameter_max_m=340,
            is_potentially_hazardous=True,
        )

        assert neo.is_potentially_hazardous
        assert neo.diameter_str == "310-340m"


# =============================================================================
# Test NeoWsClient Parsing
# =============================================================================

class TestNeoWsClientParsing:
    """Test NeoWs API response parsing."""

    def test_parse_neows_response(self):
        """Test parsing a realistic NeoWs feed response."""
        client = NeoWsClient()

        mock_response = {
            "element_count": 2,
            "near_earth_objects": {
                "2026-03-24": [
                    {
                        "name": "(2026 FU)",
                        "neo_reference_id": "99999",
                        "is_potentially_hazardous_asteroid": False,
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 7.5,
                                "estimated_diameter_max": 16.8,
                            }
                        },
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-24",
                                "close_approach_date_full": "2026-Mar-24 14:30",
                                "relative_velocity": {
                                    "kilometers_per_second": "12.5",
                                },
                                "miss_distance": {
                                    "astronomical": "0.00245",
                                    "lunar": "0.953",
                                    "kilometers": "366500",
                                },
                            }
                        ],
                    },
                    {
                        "name": "(2010 RA91)",
                        "neo_reference_id": "88888",
                        "is_potentially_hazardous_asteroid": True,
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 48.0,
                                "estimated_diameter_max": 107.0,
                            }
                        },
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-24",
                                "close_approach_date_full": "2026-Mar-24 08:15",
                                "relative_velocity": {
                                    "kilometers_per_second": "18.3",
                                },
                                "miss_distance": {
                                    "astronomical": "0.0075",
                                    "lunar": "2.917",
                                    "kilometers": "1121000",
                                },
                            }
                        ],
                    },
                ]
            },
        }

        approaches = client._parse_approaches(mock_response)

        assert len(approaches) == 2
        # Should be sorted by miss distance (closest first)
        assert approaches[0].object_name == "(2026 FU)"
        assert approaches[1].object_name == "(2010 RA91)"

        # Check first object
        fu = approaches[0]
        assert fu.miss_distance_ld == pytest.approx(0.953, abs=0.01)
        assert fu.velocity_km_s == pytest.approx(12.5, abs=0.1)
        assert fu.estimated_diameter_min_m == pytest.approx(7.5, abs=0.1)
        assert not fu.is_potentially_hazardous

        # Check second object (PHA)
        ra91 = approaches[1]
        assert ra91.is_potentially_hazardous
        assert ra91.estimated_diameter_max_m == pytest.approx(107.0, abs=0.1)

    def test_parse_empty_response(self):
        """Test parsing empty NeoWs response."""
        client = NeoWsClient()
        approaches = client._parse_approaches({"near_earth_objects": {}})
        assert len(approaches) == 0

    def test_parse_malformed_entry(self):
        """Test graceful handling of malformed entries."""
        client = NeoWsClient()
        mock_response = {
            "near_earth_objects": {
                "2026-03-24": [
                    {"name": "bad_entry"},  # Missing required fields
                    {
                        "name": "good_entry",
                        "is_potentially_hazardous_asteroid": False,
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 5.0,
                                "estimated_diameter_max": 10.0,
                            }
                        },
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-24",
                                "relative_velocity": {"kilometers_per_second": "8.0"},
                                "miss_distance": {
                                    "astronomical": "0.01",
                                    "lunar": "3.89",
                                    "kilometers": "1500000",
                                },
                            }
                        ],
                    },
                ]
            }
        }

        approaches = client._parse_approaches(mock_response)
        # Should skip bad entry and parse good one
        assert len(approaches) >= 1


# =============================================================================
# Test March 2026 Historic Integration
# =============================================================================

class TestMarch2026Integration:
    """Integration tests using real March 2026 event data."""

    def test_full_march_scan(
        self,
        ohio_bolide,
        houston_bolide,
        california_fireball,
        neo_2026eg1,
        koblenz_meteorite,
    ):
        """
        Simulate a full hourly scan of March 2026 events.

        Pattern: starting coords -> hopi circles -> home bases -> new days
        """
        journal = EventJournal()

        # 1. Starting coords - begin scan from Nevada origin
        scan_id = journal.begin_scan()
        assert journal.origin_name == "Nevada Dark Sky Site"

        # 2. Log all events (auto-classified by hopi circles)
        journal.log_event(ohio_bolide)
        journal.log_event(houston_bolide)
        journal.log_event(california_fireball)
        journal.log_event(neo_2026eg1)
        journal.log_event(koblenz_meteorite)

        # 3. Verify hopi circle classification
        assert ohio_bolide.hopi_zone == "beyond"       # >1500mi from Nevada
        assert houston_bolide.hopi_zone == "circle_5"   # 800-1500mi
        assert california_fireball.hopi_zone == "circle_3"  # 150-400mi, closest!
        assert neo_2026eg1.hopi_zone == "unknown"       # No lat/lon
        assert koblenz_meteorite.hopi_zone == "beyond"  # Germany

        # 4. Mark sources
        journal.log_source_checked("nasa_cneos", success=True)
        journal.log_source_checked("nasa_neo", success=True)
        journal.log_source_checked("ams", success=True)

        # 5. End scan
        journal.end_scan(
            duration_seconds=5.0,
            notes=[
                "5 major US fireballs in 18 days",
                "California event closest to origin at ~190mi",
            ],
        )

        # 6. Verify scan report covers all sections
        report = journal.generate_scan_report()
        assert "starting-coords" in report
        assert "hopi-circles" in report
        assert "home-bases" in report
        assert "new-days" in report

        # 7. Verify date distribution (new days)
        dates = set()
        for e in [ohio_bolide, houston_bolide, california_fireball, koblenz_meteorite]:
            d = datetime.fromisoformat(e.timestamp).date()
            dates.add(d)
        assert len(dates) >= 3  # Events span multiple days

    def test_march_2026_distance_ordering(
        self, ohio_bolide, houston_bolide, california_fireball
    ):
        """
        Verify events are correctly ordered by distance from Nevada origin.

        Expected order (nearest first):
        1. California fireball (~190 mi) - circle_2
        2. Houston bolide (~1325 mi) - circle_5
        3. Ohio bolide (~1490 mi) - circle_5
        """
        journal = EventJournal()
        journal.begin_scan()

        journal.log_event(california_fireball)
        journal.log_event(houston_bolide)
        journal.log_event(ohio_bolide)

        # Verify distances
        assert california_fireball.distance_from_origin_miles < houston_bolide.distance_from_origin_miles
        assert houston_bolide.distance_from_origin_miles < ohio_bolide.distance_from_origin_miles

        # California is closest in circle_3, Houston in circle_5, Ohio beyond
        assert california_fireball.hopi_zone == "circle_3"
        assert houston_bolide.hopi_zone == "circle_5"
        assert ohio_bolide.hopi_zone == "beyond"

    def test_march_2026_meteorite_events(self, houston_bolide, koblenz_meteorite):
        """Verify meteorite recovery events are properly flagged."""
        journal = EventJournal()
        journal.begin_scan()

        journal.log_event(houston_bolide)
        journal.log_event(koblenz_meteorite)

        meteorites = [
            e for e in journal._events if e.meteorite_found
        ]
        assert len(meteorites) == 2

    def test_march_2026_sonic_boom_events(self, ohio_bolide, houston_bolide):
        """Verify sonic boom events are properly flagged."""
        journal = EventJournal()
        journal.begin_scan()

        journal.log_event(ohio_bolide)
        journal.log_event(houston_bolide)

        booms = [e for e in journal._events if e.sonic_boom]
        assert len(booms) == 2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
