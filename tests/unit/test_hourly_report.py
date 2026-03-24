"""
NIGHTWATCH Hourly Report Generator Tests
Tests for hopi circles scan pattern and report generation.
"""

import pytest
import tempfile
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.fireball_client import Fireball
from services.meteor_tracking.neo_client import CloseApproach
from services.meteor_tracking.event_journal import (
    EventJournal,
    EventType,
    ScanRegion,
    HourlyScanResult,
)
from services.meteor_tracking.hourly_report import (
    HourlyReportGenerator,
    _assign_scan_region,
    _fireball_to_entry,
    _neo_to_entry,
    _shower_to_entry,
)
from services.meteor_tracking.shower_calendar import ShowerCalendar


class TestAssignScanRegion:
    """Test scan region assignment based on distance."""

    def test_none_coordinates(self):
        """Test handling of None coordinates."""
        region = _assign_scan_region(None, None, 39.5, -117.0)
        assert region == ScanRegion.HOME_BASE.value

    def test_same_location(self):
        """Test event at observer location."""
        region = _assign_scan_region(39.5, -117.0, 39.5, -117.0)
        assert region == ScanRegion.CIRCLE_1.value

    def test_circle_1(self):
        """Test event within 10 miles."""
        # ~0.1 degrees latitude ≈ 7 miles
        region = _assign_scan_region(39.6, -117.0, 39.5, -117.0)
        assert region == ScanRegion.CIRCLE_1.value

    def test_circle_2(self):
        """Test event within 20 miles."""
        # ~0.2 degrees latitude ≈ 14 miles
        region = _assign_scan_region(39.7, -117.0, 39.5, -117.0)
        assert region == ScanRegion.CIRCLE_2.value

    def test_circle_3(self):
        """Test event within 40 miles."""
        # ~0.4 degrees latitude ≈ 28 miles
        region = _assign_scan_region(39.9, -117.0, 39.5, -117.0)
        assert region == ScanRegion.CIRCLE_3.value

    def test_beyond_circles(self):
        """Test event far from observer."""
        region = _assign_scan_region(45.0, -110.0, 39.5, -117.0)
        assert region == ScanRegion.HOME_BASE.value


class TestFireballToEntry:
    """Test fireball to journal entry conversion."""

    def test_basic_conversion(self):
        """Test basic fireball entry creation."""
        fb = Fireball(
            date=datetime(2026, 3, 24, 12, 0),
            latitude=39.5,
            longitude=-117.0,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.1,
        )
        entry = _fireball_to_entry(fb, 39.5, -117.0)
        assert entry.event_type == EventType.FIREBALL.value
        assert "luminara-flash" in entry.title
        assert entry.coordinates_lat == 39.5
        assert entry.source == "cneos"

    def test_with_no_magnitude(self):
        """Test entry when magnitude cannot be estimated."""
        fb = Fireball(
            date=datetime(2026, 3, 24, 12, 0),
            latitude=40.0,
            longitude=-118.0,
            altitude_km=None,
            velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None,
        )
        entry = _fireball_to_entry(fb, 39.5, -117.0)
        assert "mag unknown" in entry.title


class TestNEOToEntry:
    """Test NEO approach to journal entry conversion."""

    def test_basic_conversion(self):
        """Test basic NEO entry creation."""
        neo = CloseApproach(
            designation="2026 FA3",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 24, 12, 0),
            distance_au=0.02,
            distance_km=2991957.4,
            relative_velocity_km_s=15.5,
            absolute_magnitude_h=26.0,
            estimated_diameter_min_m=15.0,
            estimated_diameter_max_m=35.0,
            orbit_class="Apollo",
        )
        entry = _neo_to_entry(neo, 39.5, -117.0)
        assert entry.event_type == EventType.NEO_APPROACH.value
        assert "2026 FA3" in entry.title
        assert entry.scan_region == ScanRegion.HOME_BASE.value
        assert entry.source == "cneos-cad"
        assert entry.details["designation"] == "2026 FA3"
        assert entry.details["threat_level"] is not None


class TestShowerToEntry:
    """Test shower to journal entry conversion."""

    def test_active_shower(self):
        """Test active shower entry."""
        from services.meteor_tracking.shower_calendar import MeteorShower
        from datetime import date

        shower = MeteorShower(
            name="Perseids",
            peak_start=date.today(),
            peak_end=date.today(),
            zhr=100,
            radiant_ra=46.0,
            radiant_dec=58.0,
            radiant_constellation="Perseus",
            velocity_km_s=59.0,
            parent_body="Comet 109P/Swift-Tuttle",
        )
        entry = _shower_to_entry(shower, True, 39.5, -117.0)
        assert entry.event_type == EventType.SHOWER_ACTIVE.value
        assert "Perseids" in entry.title
        assert "raining" in entry.prayer_fragment

    def test_upcoming_shower(self):
        """Test upcoming shower entry."""
        from services.meteor_tracking.shower_calendar import MeteorShower
        from datetime import date, timedelta

        shower = MeteorShower(
            name="Lyrids",
            peak_start=date.today() + timedelta(days=28),
            peak_end=date.today() + timedelta(days=29),
            zhr=18,
            radiant_ra=271.0,
            radiant_dec=34.0,
            radiant_constellation="Lyra",
            velocity_km_s=49.0,
        )
        entry = _shower_to_entry(shower, False, 39.5, -117.0)
        assert entry.event_type == EventType.SHOWER_UPCOMING.value
        assert "upcoming" in entry.title
        assert "coming" in entry.prayer_fragment


class TestHourlyReportGenerator:
    """Test the hourly report generator."""

    @pytest.fixture
    def reporter(self, tmp_path):
        """Create a reporter with temp journal."""
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))
        return HourlyReportGenerator(
            observer_lat=39.5,
            observer_lon=-117.0,
            location_name="Nevada",
            journal=journal,
        )

    @pytest.mark.asyncio
    async def test_generate_scan_empty(self, reporter):
        """Test scan with mocked empty API responses."""
        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(return_value=[])

        mock_neo = AsyncMock()
        mock_neo.fetch_today = AsyncMock(return_value=[])

        scan = await reporter.generate_hourly_scan(
            cneos_client=mock_cneos,
            neo_client=mock_neo,
        )

        assert isinstance(scan, HourlyScanResult)
        assert scan.fireballs_found == 0
        assert scan.neo_approaches_found == 0
        assert scan.location_name == "Nevada"

    @pytest.mark.asyncio
    async def test_generate_scan_with_fireballs(self, reporter):
        """Test scan finding fireballs."""
        fb = Fireball(
            date=datetime(2026, 3, 24, 12, 0),
            latitude=39.6,
            longitude=-117.1,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.1,
        )

        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(return_value=[fb])

        mock_neo = AsyncMock()
        mock_neo.fetch_today = AsyncMock(return_value=[])

        scan = await reporter.generate_hourly_scan(
            cneos_client=mock_cneos,
            neo_client=mock_neo,
        )

        assert scan.fireballs_found == 1
        assert len(scan.entries) >= 1

    @pytest.mark.asyncio
    async def test_generate_scan_with_neo(self, reporter):
        """Test scan finding NEO approaches."""
        neo = CloseApproach(
            designation="2026 FA3",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 24, 12, 0),
            distance_au=0.02,
            distance_km=2991957.4,
            relative_velocity_km_s=15.5,
            absolute_magnitude_h=26.0,
            estimated_diameter_min_m=15.0,
            estimated_diameter_max_m=35.0,
            orbit_class="Apollo",
        )

        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(return_value=[])

        mock_neo = AsyncMock()
        mock_neo.fetch_today = AsyncMock(return_value=[neo])

        scan = await reporter.generate_hourly_scan(
            cneos_client=mock_cneos,
            neo_client=mock_neo,
        )

        assert scan.neo_approaches_found == 1

    @pytest.mark.asyncio
    async def test_generate_scan_api_error(self, reporter):
        """Test scan gracefully handles API errors."""
        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(
            side_effect=Exception("Connection timeout")
        )

        mock_neo = AsyncMock()
        mock_neo.fetch_today = AsyncMock(return_value=[])

        scan = await reporter.generate_hourly_scan(
            cneos_client=mock_cneos,
            neo_client=mock_neo,
        )

        assert len(scan.api_errors) >= 1
        assert "CNEOS fireball" in scan.api_errors[0]

    @pytest.mark.asyncio
    async def test_scan_persists_to_journal(self, reporter):
        """Test that scan results are saved to journal."""
        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(return_value=[])

        mock_neo = AsyncMock()
        mock_neo.fetch_today = AsyncMock(return_value=[])

        await reporter.generate_hourly_scan(
            cneos_client=mock_cneos,
            neo_client=mock_neo,
        )

        latest = reporter.journal.get_latest_scan()
        assert latest is not None

    def test_hopi_circles_overlay_empty(self, reporter):
        """Test overlay with no fireballs."""
        result = reporter.generate_hopi_circles_overlay([])
        assert "hopi-circles from Nevada" in result
        assert "circle-1" in result
        assert "0 events" in result

    def test_hopi_circles_overlay_with_fireball(self, reporter):
        """Test overlay with a fireball in range."""
        fb = Fireball(
            date=datetime(2026, 3, 24, 12, 0),
            latitude=39.55,  # Very close to observer
            longitude=-117.05,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.1,
        )
        result = reporter.generate_hopi_circles_overlay([fb])
        assert "hopi-circles from Nevada" in result
        # The fireball should show up in one of the circles
        assert "luminara" in result or "1 events" in result


class TestHourlyReportIntegration:
    """Integration tests for the full hourly report flow."""

    @pytest.mark.asyncio
    async def test_full_scan_to_lexicon(self, tmp_path):
        """Test complete flow from scan to Lexicon output."""
        journal = EventJournal(journal_dir=str(tmp_path / "journal"))
        reporter = HourlyReportGenerator(
            observer_lat=39.5,
            observer_lon=-117.0,
            location_name="Nevada",
            journal=journal,
        )

        # Mock both clients returning data
        fb = Fireball(
            date=datetime(2026, 3, 24, 12, 0),
            latitude=39.6,
            longitude=-117.1,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.1,
        )
        neo = CloseApproach(
            designation="2026 FA3",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 24, 12, 0),
            distance_au=0.02,
            distance_km=2991957.4,
            relative_velocity_km_s=15.5,
            absolute_magnitude_h=26.0,
            estimated_diameter_min_m=15.0,
            estimated_diameter_max_m=35.0,
            orbit_class="Apollo",
        )

        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(return_value=[fb])

        mock_neo = AsyncMock()
        mock_neo.fetch_today = AsyncMock(return_value=[neo])

        scan = await reporter.generate_hourly_scan(
            cneos_client=mock_cneos,
            neo_client=mock_neo,
        )

        lexicon = scan.to_lexicon()

        # Verify Lexicon structure
        assert "nightwatch-scan." in lexicon
        assert "varek:" in lexicon
        assert "origin: Nevada" in lexicon
        assert "luminara-count: 1" in lexicon
        assert "neo-passing: 1" in lexicon
        assert "presa-scan-complete." in lexicon
        assert "es-home-nightwatch." in lexicon

        # Verify persistence
        latest = journal.get_latest_scan()
        assert latest is not None
        assert latest["total_events"] == 2
