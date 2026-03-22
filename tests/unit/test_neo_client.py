"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    CNEOSCloseApproachClient,
    estimate_diameter_from_h,
    fetch_upcoming_approaches,
    AU_KM,
    LUNAR_DISTANCE_AU,
    LUNAR_DISTANCE_KM,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def _make_approach(self, **overrides) -> CloseApproach:
        """Helper to create test CloseApproach objects."""
        defaults = dict(
            designation="2026 FE2",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 20, 14, 30),
            close_approach_date_full="2026-Mar-20 14:30",
            distance_au=0.004,
            distance_km=0.004 * AU_KM,
            velocity_km_s=12.5,
            velocity_km_h=12.5 * 3600,
            estimated_diameter_min_m=5.0,
            estimated_diameter_max_m=12.0,
            absolute_magnitude_h=26.5,
            is_potentially_hazardous=False,
        )
        defaults.update(overrides)
        return CloseApproach(**defaults)

    def test_distance_lunar(self):
        """Test conversion to lunar distances."""
        approach = self._make_approach(distance_au=LUNAR_DISTANCE_AU)
        assert abs(approach.distance_lunar - 1.0) < 0.01

    def test_distance_lunar_half(self):
        """Test half lunar distance."""
        approach = self._make_approach(distance_au=LUNAR_DISTANCE_AU / 2)
        assert abs(approach.distance_lunar - 0.5) < 0.01

    def test_is_sub_lunar_true(self):
        """Test sub-lunar detection for close approach."""
        approach = self._make_approach(distance_au=LUNAR_DISTANCE_AU * 0.5)
        assert approach.is_sub_lunar

    def test_is_sub_lunar_false(self):
        """Test sub-lunar detection for distant approach."""
        approach = self._make_approach(distance_au=LUNAR_DISTANCE_AU * 2.0)
        assert not approach.is_sub_lunar

    def test_size_category_small_rock(self):
        approach = self._make_approach(estimated_diameter_max_m=3.0)
        assert approach.size_category == "small-rock"

    def test_size_category_car(self):
        approach = self._make_approach(estimated_diameter_max_m=10.0)
        assert approach.size_category == "car-sized"

    def test_size_category_bus(self):
        approach = self._make_approach(estimated_diameter_max_m=15.0)
        assert approach.size_category == "bus-sized"

    def test_size_category_house(self):
        approach = self._make_approach(estimated_diameter_max_m=50.0)
        assert approach.size_category == "house-sized"

    def test_size_category_building(self):
        approach = self._make_approach(estimated_diameter_max_m=200.0)
        assert approach.size_category == "building-sized"

    def test_size_category_stadium(self):
        approach = self._make_approach(estimated_diameter_max_m=700.0)
        assert approach.size_category == "stadium-sized"

    def test_size_category_mountain(self):
        approach = self._make_approach(estimated_diameter_max_m=2000.0)
        assert approach.size_category == "mountain-sized"

    def test_size_category_unknown(self):
        approach = self._make_approach(estimated_diameter_max_m=None)
        assert approach.size_category == "unknown"

    def test_size_feet(self):
        approach = self._make_approach(estimated_diameter_max_m=12.0)
        assert approach.size_feet is not None
        assert abs(approach.size_feet - 39.37) < 1.0  # ~39 feet

    def test_size_feet_none(self):
        approach = self._make_approach(estimated_diameter_max_m=None)
        assert approach.size_feet is None

    def test_threat_level_elevated(self):
        approach = self._make_approach(
            is_potentially_hazardous=True,
            distance_au=LUNAR_DISTANCE_AU * 0.5,
        )
        assert approach.threat_level == "ELEVATED"

    def test_threat_level_monitored(self):
        approach = self._make_approach(
            is_potentially_hazardous=True,
            distance_au=LUNAR_DISTANCE_AU * 5.0,
        )
        assert approach.threat_level == "MONITORED"

    def test_threat_level_notable(self):
        approach = self._make_approach(
            is_potentially_hazardous=False,
            distance_au=LUNAR_DISTANCE_AU * 0.5,
        )
        assert approach.threat_level == "NOTABLE"

    def test_threat_level_routine(self):
        approach = self._make_approach(
            is_potentially_hazardous=False,
            distance_au=LUNAR_DISTANCE_AU * 5.0,
        )
        assert approach.threat_level == "ROUTINE"

    def test_summary_str(self):
        approach = self._make_approach()
        summary = approach.summary_str
        assert "2026 FE2" in summary
        assert "car-sized" in summary
        assert "km/s" in summary
        assert "2026-03-20" in summary

    def test_summary_str_sub_lunar(self):
        approach = self._make_approach(
            distance_au=LUNAR_DISTANCE_AU * 0.5,
            distance_km=LUNAR_DISTANCE_KM * 0.5,
        )
        summary = approach.summary_str
        assert "SUB-LUNAR" in summary

    def test_prayer_str(self):
        approach = self._make_approach()
        prayer = approach.prayer_str
        assert "neo-pass: 2026 FE2" in prayer
        assert "car-sized" in prayer
        assert "lunar-distances" in prayer

    def test_distance_miles(self):
        approach = self._make_approach(distance_km=1000.0)
        assert abs(approach.distance_miles - 621.371) < 1.0


class TestEstimateDiameter:
    """Test H magnitude to diameter estimation."""

    def test_bright_object_large(self):
        """Bright H magnitude should give large diameter."""
        dmin, dmax = estimate_diameter_from_h(15.0)
        assert dmax > dmin
        assert dmax > 100  # Should be > 100 meters

    def test_faint_object_small(self):
        """Faint H magnitude should give small diameter."""
        dmin, dmax = estimate_diameter_from_h(30.0)
        assert dmax < 50  # Should be small

    def test_range_ordering(self):
        """High albedo gives smaller estimate, low albedo gives larger."""
        dmin, dmax = estimate_diameter_from_h(22.0)
        assert dmin < dmax  # dmin = high albedo = smaller

    def test_known_value(self):
        """Test against known asteroid size."""
        # H=22 with albedo 0.14 should be ~100-200m range
        dmin, dmax = estimate_diameter_from_h(22.0)
        assert 50 < dmin < 300
        assert 100 < dmax < 600


class TestCNEOSCloseApproachClientParsing:
    """Test API response parsing (without network calls)."""

    def test_parse_empty_response(self):
        """Test parsing empty API response."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_no_data(self):
        """Test parsing response with no data field."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({'count': 0})
        assert result == []

    def test_parse_valid_response(self):
        """Test parsing a realistic CNEOS CAD API response."""
        client = CNEOSCloseApproachClient()

        # Simulated CAD API response format
        data = {
            'signature': {'source': 'NASA/JPL SBDB Close Approach Data API', 'version': '1.5'},
            'count': '2',
            'fields': ['des', 'orbit_id', 'jd', 'cd', 'dist', 'dist_min', 'dist_max',
                       'v_rel', 'v_inf', 'h'],
            'data': [
                ['2026 FE2', '8', '2460725.5', '2026-Mar-20 14:30',
                 '0.00398', '0.00395', '0.00401', '8.52', '7.1', '27.3'],
                ['2026 FD2', '12', '2460725.7', '2026-Mar-20 16:00',
                 '0.00445', '0.00440', '0.00450', '10.1', '8.9', '25.8'],
            ]
        }

        result = client._parse_approaches(data)
        assert len(result) == 2

        first = result[0]
        assert first.designation == '2026 FE2'
        assert first.orbit_id == '8'
        assert abs(first.distance_au - 0.00398) < 0.0001
        assert abs(first.velocity_km_s - 8.52) < 0.01
        assert first.absolute_magnitude_h == 27.3
        assert first.estimated_diameter_max_m is not None

    def test_parse_missing_fields(self):
        """Test parsing response with missing optional fields."""
        client = CNEOSCloseApproachClient()

        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['2026 XX1', '2026-Mar-22 08:00', '0.01', '15.0'],
            ]
        }

        result = client._parse_approaches(data)
        assert len(result) == 1
        assert result[0].designation == '2026 XX1'
        assert result[0].absolute_magnitude_h is None
        assert result[0].estimated_diameter_max_m is None

    def test_parse_bad_row_skipped(self):
        """Test that malformed rows are skipped."""
        client = CNEOSCloseApproachClient()

        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['', '2026-Mar-22 08:00', '0.01', '15.0'],  # empty designation
                ['2026 XX2', '2026-Mar-22 09:00', '0.02', '12.0'],  # valid
            ]
        }

        result = client._parse_approaches(data)
        assert len(result) == 1
        assert result[0].designation == '2026 XX2'

    def test_parse_datetime_formats(self):
        """Test various datetime format parsing."""
        client = CNEOSCloseApproachClient()

        # Standard CAD format
        dt = client._parse_datetime('2026-Mar-22 09:30')
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22
        assert dt.hour == 9
        assert dt.minute == 30

        # ISO-like format
        dt = client._parse_datetime('2026-03-22 09:30')
        assert dt.month == 3

        # Date only
        dt = client._parse_datetime('2026-03-22')
        assert dt.day == 22

    def test_parse_float_edge_cases(self):
        """Test float parsing edge cases."""
        client = CNEOSCloseApproachClient()
        assert client._parse_float(None) is None
        assert client._parse_float('') is None
        assert client._parse_float('abc') is None
        assert client._parse_float('3.14') == 3.14
        assert client._parse_float(42) == 42.0

    def test_pha_detection(self):
        """Test potentially hazardous asteroid flag logic."""
        client = CNEOSCloseApproachClient()

        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel', 'h'],
            'data': [
                # H < 22 and dist < 0.05 AU -> PHA
                ['2026 PHA1', '2026-Mar-22 08:00', '0.03', '15.0', '20.5'],
                # H >= 22 -> not PHA
                ['2026 SAFE', '2026-Mar-22 08:00', '0.03', '15.0', '25.0'],
            ]
        }

        result = client._parse_approaches(data)
        assert len(result) == 2
        assert result[0].is_potentially_hazardous is True
        assert result[1].is_potentially_hazardous is False


class TestConstants:
    """Test physical constants."""

    def test_au_km(self):
        """AU should be approximately 149.6 million km."""
        assert 149_500_000 < AU_KM < 149_700_000

    def test_lunar_distance_km(self):
        """Lunar distance should be approximately 384,400 km."""
        assert 384_000 < LUNAR_DISTANCE_KM < 385_000

    def test_lunar_distance_au(self):
        """Lunar distance in AU should be approximately 0.00257."""
        assert 0.0025 < LUNAR_DISTANCE_AU < 0.0027


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
