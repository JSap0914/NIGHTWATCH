"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.

Tests for the NEO close approach tracking system that monitors
near-Earth objects making close passes, complementing the
fireball detection system.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_approach_client import (
    NEOApproach,
    NEOApproachClient,
    LUNAR_DISTANCE_AU,
    estimate_diameter_from_h,
    fetch_upcoming_approaches,
)


class TestNEOApproach:
    """Test NEOApproach dataclass properties."""

    def _make_approach(self, **kwargs) -> NEOApproach:
        """Helper to create NEOApproach with defaults."""
        defaults = {
            'designation': '2026 EG1',
            'close_approach_date': datetime(2026, 3, 12, 3, 27),
            'nominal_distance_au': 0.00213,  # ~0.83 LD
            'minimum_distance_au': 0.00210,
            'relative_velocity_km_s': 9.6,
            'estimated_diameter_min_m': 10.0,
            'estimated_diameter_max_m': 22.0,
            'absolute_magnitude_h': 26.5,
            'orbit_id': '12',
        }
        defaults.update(kwargs)
        return NEOApproach(**defaults)

    def test_distance_lunar(self):
        """Test lunar distance calculation."""
        approach = self._make_approach(nominal_distance_au=LUNAR_DISTANCE_AU)
        assert abs(approach.distance_lunar - 1.0) < 0.01

    def test_distance_lunar_sub(self):
        """Test sub-lunar detection for 2026 EG1-like approach."""
        approach = self._make_approach(nominal_distance_au=0.00213)
        assert approach.distance_lunar < 1.0
        assert approach.is_sub_lunar

    def test_distance_lunar_beyond(self):
        """Test non-sub-lunar approach."""
        approach = self._make_approach(nominal_distance_au=0.01)
        assert approach.distance_lunar > 1.0
        assert not approach.is_sub_lunar

    def test_distance_km(self):
        """Test km conversion."""
        approach = self._make_approach(nominal_distance_au=0.01)
        # 0.01 AU ~= 1,496,000 km
        assert 1_400_000 < approach.distance_km < 1_600_000

    def test_size_category_pebble(self):
        """Test pebble size category."""
        approach = self._make_approach(estimated_diameter_max_m=0.5)
        assert approach.size_category == "pebble"

    def test_size_category_car(self):
        """Test car-sized category."""
        approach = self._make_approach(estimated_diameter_max_m=5.0)
        assert approach.size_category == "car-sized"

    def test_size_category_bus(self):
        """Test bus-sized category (like 2026 EG1)."""
        approach = self._make_approach(estimated_diameter_max_m=22.0)
        assert approach.size_category == "bus-sized"

    def test_size_category_house(self):
        """Test house-sized category."""
        approach = self._make_approach(estimated_diameter_max_m=40.0)
        assert approach.size_category == "house-sized"

    def test_size_category_stadium(self):
        """Test stadium-sized category."""
        approach = self._make_approach(estimated_diameter_max_m=100.0)
        assert approach.size_category == "stadium-sized"

    def test_size_category_city_threatening(self):
        """Test city-threatening category."""
        approach = self._make_approach(estimated_diameter_max_m=500.0)
        assert approach.size_category == "city-threatening"

    def test_size_category_extinction(self):
        """Test extinction-class category."""
        approach = self._make_approach(estimated_diameter_max_m=2000.0)
        assert approach.size_category == "extinction-class"

    def test_size_category_unknown(self):
        """Test unknown size category."""
        approach = self._make_approach(estimated_diameter_max_m=None)
        assert approach.size_category == "unknown"

    def test_threat_level_notable_sub_lunar(self):
        """Test threat level for sub-lunar small object."""
        approach = self._make_approach(
            nominal_distance_au=0.002, estimated_diameter_max_m=20.0
        )
        assert approach.threat_level == "notable"

    def test_threat_level_close_watch(self):
        """Test close-watch for larger sub-lunar objects."""
        approach = self._make_approach(
            nominal_distance_au=0.002, estimated_diameter_max_m=60.0
        )
        assert approach.threat_level == "close-watch"

    def test_threat_level_elevated(self):
        """Test elevated threat for potentially hazardous objects."""
        approach = self._make_approach(
            nominal_distance_au=0.005, estimated_diameter_max_m=200.0
        )
        assert approach.threat_level == "elevated"

    def test_threat_level_routine(self):
        """Test routine threat level."""
        approach = self._make_approach(
            nominal_distance_au=0.005, estimated_diameter_max_m=20.0
        )
        assert approach.threat_level == "routine"

    def test_threat_level_distant(self):
        """Test distant threat level."""
        approach = self._make_approach(
            nominal_distance_au=0.04, estimated_diameter_max_m=20.0
        )
        assert approach.threat_level == "distant"

    def test_threat_level_unknown_size(self):
        """Test unknown threat level when size is unknown."""
        approach = self._make_approach(estimated_diameter_max_m=None)
        assert approach.threat_level == "unknown"

    def test_approach_str_sub_lunar(self):
        """Test approach string for sub-lunar object."""
        approach = self._make_approach()
        s = approach.approach_str
        assert "2026 EG1" in s
        assert "bus-sized" in s
        assert "sub-lunar" in s

    def test_approach_str_normal(self):
        """Test approach string for normal-distance object."""
        approach = self._make_approach(nominal_distance_au=0.03)
        s = approach.approach_str
        assert "2026 EG1" in s
        assert "sub-lunar" not in s

    def test_coordinates_str(self):
        """Test compact coordinate string."""
        approach = self._make_approach()
        s = approach.coordinates_str
        assert "2026 EG1" in s
        assert "LD" in s
        assert "km/s" in s


class TestNEOApproachClientParsing:
    """Test API response parsing without network calls."""

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = NEOApproachClient.__new__(NEOApproachClient)
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_no_data(self):
        """Test parsing response with fields but no data."""
        client = NEOApproachClient.__new__(NEOApproachClient)
        result = client._parse_approaches({'fields': ['des'], 'data': []})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing a valid CAD API response."""
        client = NEOApproachClient.__new__(NEOApproachClient)

        # Simulated CAD API response structure
        data = {
            'signature': {'source': 'NASA/JPL SBDB Close Approach Data API', 'version': '1.5'},
            'count': '2',
            'fields': ['des', 'orbit_id', 'jd', 'cd', 'dist', 'dist_min', 'dist_max',
                       'v_rel', 'v_inf', 'h', 'diameter', 'diameter_sigma'],
            'data': [
                ['2026 EG1', '12', '2460781.643', '2026-Mar-12 03:27',
                 '0.00213', '0.00210', '0.00220',
                 '9.6', '9.5', '26.5', '0.022', '0.005'],
                ['2024 YR4', '45', '2460783.500', '2026-Mar-14 00:00',
                 '0.04500', '0.04000', '0.05000',
                 '15.2', '15.0', '22.0', '0.150', '0.030'],
            ]
        }

        result = client._parse_approaches(data)
        assert len(result) == 2

        # Check first approach (2026 EG1)
        eg1 = result[0]
        assert eg1.designation == '2026 EG1'
        assert eg1.nominal_distance_au == pytest.approx(0.00213)
        assert eg1.minimum_distance_au == pytest.approx(0.00210)
        assert eg1.relative_velocity_km_s == pytest.approx(9.6)
        assert eg1.absolute_magnitude_h == pytest.approx(26.5)
        assert eg1.orbit_id == '12'
        assert eg1.is_sub_lunar

        # Check second approach
        yr4 = result[1]
        assert yr4.designation == '2024 YR4'
        assert not yr4.is_sub_lunar

    def test_parse_approaches_missing_fields(self):
        """Test parsing with minimal fields."""
        client = NEOApproachClient.__new__(NEOApproachClient)

        data = {
            'fields': ['des', 'cd', 'dist', 'dist_min', 'v_rel'],
            'data': [
                ['TestObj', '2026-Mar-20 12:00', '0.01', '0.009', '12.5'],
            ]
        }

        result = client._parse_approaches(data)
        assert len(result) == 1
        assert result[0].designation == 'TestObj'
        assert result[0].estimated_diameter_min_m is None
        assert result[0].estimated_diameter_max_m is None
        assert result[0].absolute_magnitude_h is None

    def test_parse_approaches_bad_row(self):
        """Test that bad rows are skipped gracefully."""
        client = NEOApproachClient.__new__(NEOApproachClient)

        data = {
            'fields': ['des', 'cd', 'dist', 'dist_min', 'v_rel'],
            'data': [
                ['GoodObj', '2026-Mar-20 12:00', '0.01', '0.009', '12.5'],
                [],  # Empty row
                ['AnotherGood', '2026-Mar-21 06:00', '0.02', '0.018', '8.0'],
            ]
        }

        result = client._parse_approaches(data)
        assert len(result) == 2

    def test_parse_datetime_formats(self):
        """Test parsing various date formats."""
        client = NEOApproachClient.__new__(NEOApproachClient)

        # Standard CAD format
        dt = client._parse_datetime('2026-Mar-12 03:27')
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12
        assert dt.hour == 3
        assert dt.minute == 27

        # ISO format
        dt = client._parse_datetime('2026-03-12 03:27:00')
        assert dt.month == 3

        # Date only
        dt = client._parse_datetime('2026-03-12')
        assert dt.day == 12

    def test_parse_float(self):
        """Test float parsing edge cases."""
        client = NEOApproachClient.__new__(NEOApproachClient)

        assert client._parse_float('3.14') == pytest.approx(3.14)
        assert client._parse_float(None) is None
        assert client._parse_float('') is None
        assert client._parse_float('not_a_number') is None

    def test_diameter_to_meters(self):
        """Test diameter conversion from API km to meters."""
        client = NEOApproachClient.__new__(NEOApproachClient)

        # 0.022 km diameter = 22 meters (factor 1.0)
        result = client._diameter_to_meters('0.022', factor=1.0)
        assert result == pytest.approx(22.0)

        # With min factor
        result = client._diameter_to_meters('0.022', factor=0.5)
        assert result == pytest.approx(11.0)

        # With max factor
        result = client._diameter_to_meters('0.022', factor=1.5)
        assert result == pytest.approx(33.0)

        # None input
        assert client._diameter_to_meters(None) is None


class TestEstimateDiameter:
    """Test diameter estimation from H magnitude."""

    def test_bright_large_asteroid(self):
        """Test diameter for bright (large) asteroid."""
        # H=22 should be ~100-200m
        d = estimate_diameter_from_h(22.0)
        assert 100 < d < 250

    def test_faint_small_asteroid(self):
        """Test diameter for faint (small) asteroid."""
        # H=26 should be ~10-30m (like 2026 EG1)
        d = estimate_diameter_from_h(26.5)
        assert 5 < d < 40

    def test_very_bright(self):
        """Test diameter for very bright (large) asteroid."""
        # H=18 should be ~500m-2km
        d = estimate_diameter_from_h(18.0)
        assert 400 < d < 2500

    def test_albedo_effect(self):
        """Test that higher albedo gives smaller diameter estimate."""
        d_low = estimate_diameter_from_h(22.0, albedo=0.05)
        d_high = estimate_diameter_from_h(22.0, albedo=0.50)
        assert d_low > d_high


class TestNEOApproachClientAsync:
    """Test async client methods with mocked network."""

    @pytest.fixture
    def mock_session(self):
        """Create a mock aiohttp session."""
        session = AsyncMock()
        return session

    @pytest.fixture
    def client(self, mock_session):
        """Create client with mock session."""
        c = NEOApproachClient(session=mock_session)
        return c

    def test_client_init_default(self):
        """Test default client initialization."""
        client = NEOApproachClient()
        assert client._session is None
        assert client._owns_session is True

    def test_client_init_with_session(self):
        """Test client initialization with provided session."""
        session = MagicMock()
        client = NEOApproachClient(session=session)
        assert client._session is session
        assert client._owns_session is False


class TestLunarDistanceConstant:
    """Test the lunar distance constant is reasonable."""

    def test_lunar_distance_au(self):
        """Test LUNAR_DISTANCE_AU is approximately correct."""
        # Average Earth-Moon distance is ~384,400 km = 0.00257 AU
        assert 0.0025 < LUNAR_DISTANCE_AU < 0.0027

    def test_lunar_distance_km(self):
        """Test that 1 LD converts to ~384,400 km."""
        ld_km = LUNAR_DISTANCE_AU * 1.496e8
        assert 380_000 < ld_km < 390_000


class TestNEOApproachIntegration:
    """Integration tests for NEO approach + meteor tracking."""

    def test_2026_eg1_scenario(self):
        """Test modeling the real 2026 EG1 close approach."""
        approach = NEOApproach(
            designation='2026 EG1',
            close_approach_date=datetime(2026, 3, 12, 3, 27),
            nominal_distance_au=0.00213,
            minimum_distance_au=0.00210,
            relative_velocity_km_s=9.6,
            estimated_diameter_min_m=10.0,
            estimated_diameter_max_m=22.0,
            absolute_magnitude_h=26.5,
            orbit_id='12',
        )

        # Verify it matches known data
        assert approach.is_sub_lunar
        assert 0.8 < approach.distance_lunar < 0.9  # ~0.83 LD
        assert approach.size_category == "bus-sized"
        assert approach.threat_level == "notable"

        # Verify approach string is informative
        s = approach.approach_str
        assert "2026 EG1" in s
        assert "bus-sized" in s
        assert "sub-lunar" in s

    def test_hypothetical_hazardous_approach(self):
        """Test modeling a hypothetical potentially hazardous object."""
        approach = NEOApproach(
            designation='99942 Apophis',
            close_approach_date=datetime(2029, 4, 13, 21, 46),
            nominal_distance_au=0.000254,  # ~0.1 LD
            minimum_distance_au=0.000250,
            relative_velocity_km_s=7.4,
            estimated_diameter_min_m=310.0,
            estimated_diameter_max_m=370.0,
            absolute_magnitude_h=19.7,
            orbit_id='999',
        )

        assert approach.is_sub_lunar
        assert approach.size_category == "city-threatening"
        assert approach.threat_level == "elevated"
        assert approach.distance_lunar < 0.15

    def test_routine_distant_approach(self):
        """Test modeling a routine distant approach."""
        approach = NEOApproach(
            designation='2024 ABC',
            close_approach_date=datetime(2026, 4, 1, 12, 0),
            nominal_distance_au=0.04,
            minimum_distance_au=0.038,
            relative_velocity_km_s=15.0,
            estimated_diameter_min_m=5.0,
            estimated_diameter_max_m=12.0,
            absolute_magnitude_h=28.0,
            orbit_id='5',
        )

        assert not approach.is_sub_lunar
        assert approach.size_category == "bus-sized"
        assert approach.threat_level == "distant"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
