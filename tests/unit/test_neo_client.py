"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.

Tests for the NASA CNEOS Close Approach Data (CAD) API client.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOClient,
    fetch_upcoming_approaches,
    LUNAR_DISTANCE_AU,
    AU_TO_KM,
    AU_TO_MILES,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def _make_approach(self, **kwargs):
        defaults = {
            'designation': '2026 EG1',
            'close_approach_date': datetime(2026, 3, 12, 23, 27),
            'distance_au': 0.00213,
            'distance_km': 318_500.0,
            'velocity_km_s': 9.62,
            'estimated_diameter_min_m': 9.7,
            'estimated_diameter_max_m': 21.7,
            'absolute_magnitude_h': 26.0,
        }
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_miles(self):
        """Test AU to miles conversion."""
        a = self._make_approach(distance_au=1.0)
        assert abs(a.distance_miles - AU_TO_MILES) < 1.0

    def test_distance_lunar(self):
        """Test distance in lunar distances."""
        a = self._make_approach(distance_au=LUNAR_DISTANCE_AU)
        assert abs(a.distance_lunar - 1.0) < 0.01

    def test_is_sub_lunar_true(self):
        """Test sub-lunar detection for close object."""
        a = self._make_approach(distance_au=0.002)  # ~0.78 LD
        assert a.is_sub_lunar

    def test_is_sub_lunar_false(self):
        """Test sub-lunar detection for distant object."""
        a = self._make_approach(distance_au=0.01)  # ~3.9 LD
        assert not a.is_sub_lunar

    def test_size_category_small(self):
        """Test small asteroid classification."""
        a = self._make_approach(estimated_diameter_max_m=5.0)
        assert "car" in a.size_category

    def test_size_category_bus(self):
        """Test bus-sized asteroid classification."""
        a = self._make_approach(estimated_diameter_max_m=15.0)
        assert "bus" in a.size_category

    def test_size_category_building(self):
        """Test building-sized asteroid classification."""
        a = self._make_approach(estimated_diameter_max_m=60.0)
        assert "building" in a.size_category

    def test_size_category_stadium(self):
        """Test stadium-sized asteroid classification."""
        a = self._make_approach(estimated_diameter_max_m=200.0)
        assert "stadium" in a.size_category

    def test_size_category_massive(self):
        """Test massive asteroid classification."""
        a = self._make_approach(estimated_diameter_max_m=600.0)
        assert "city" in a.size_category

    def test_size_category_unknown(self):
        """Test unknown size when no diameter estimate."""
        a = self._make_approach(estimated_diameter_max_m=None)
        assert a.size_category == "unknown"

    def test_threat_level_potentially_hazardous(self):
        """Test PHA classification."""
        a = self._make_approach(
            estimated_diameter_max_m=200.0,
            distance_au=0.01,  # ~3.9 LD
        )
        assert a.threat_level == "potentially hazardous"

    def test_threat_level_notable(self):
        """Test notable classification."""
        a = self._make_approach(
            estimated_diameter_max_m=60.0,
            distance_au=0.005,  # ~1.9 LD
        )
        assert a.threat_level == "notable"

    def test_threat_level_close_pass(self):
        """Test close pass classification for sub-lunar."""
        a = self._make_approach(
            estimated_diameter_max_m=10.0,
            distance_au=0.002,  # ~0.78 LD
        )
        assert a.threat_level == "close pass"

    def test_threat_level_routine(self):
        """Test routine classification for distant small object."""
        a = self._make_approach(
            estimated_diameter_max_m=10.0,
            distance_au=0.04,  # ~15.6 LD
        )
        assert a.threat_level == "routine"

    def test_coordinates_str(self):
        """Test distance string formatting."""
        a = self._make_approach(distance_au=0.00213)
        coords = a.coordinates_str
        assert "LD" in coords
        assert "km" in coords

    def test_speed_mph(self):
        """Test km/s to mph conversion."""
        a = self._make_approach(velocity_km_s=10.0)
        assert abs(a.speed_mph - 22369.36) < 1.0

    def test_to_summary(self):
        """Test summary string generation."""
        a = self._make_approach()
        summary = a.to_summary()
        assert "2026 EG1" in summary
        assert "LD" in summary
        assert "km/s" in summary

    def test_to_summary_with_size(self):
        """Test summary includes size when available."""
        a = self._make_approach(
            estimated_diameter_min_m=10.0,
            estimated_diameter_max_m=22.0,
        )
        summary = a.to_summary()
        assert "10-22m" in summary

    def test_to_summary_without_size(self):
        """Test summary works without size data."""
        a = self._make_approach(
            estimated_diameter_min_m=None,
            estimated_diameter_max_m=None,
        )
        summary = a.to_summary()
        assert "2026 EG1" in summary


class TestNEOClientParsing:
    """Test NEO client data parsing without network calls."""

    def test_parse_approaches_valid_data(self):
        """Test parsing valid CAD API response."""
        client = NEOClient()
        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel', 'h', 'orbit_id'],
            'data': [
                ['2026 EG1', '2026-Mar-12 23:27', '0.00213', '9.62', '26.0', '42'],
                ['2026 CC3', '2026-Mar-11 10:00', '0.00654', '12.3', '27.5', '15'],
            ],
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) == 2
        assert approaches[0].designation == '2026 EG1'
        assert abs(approaches[0].distance_au - 0.00213) < 1e-6
        assert abs(approaches[0].velocity_km_s - 9.62) < 0.01

    def test_parse_approaches_empty_data(self):
        """Test parsing empty response."""
        client = NEOClient()
        data = {'fields': ['des', 'cd', 'dist'], 'data': []}
        approaches = client._parse_approaches(data)
        assert len(approaches) == 0

    def test_parse_approaches_missing_fields(self):
        """Test parsing response with missing fields key."""
        client = NEOClient()
        data = {'count': 0}
        approaches = client._parse_approaches(data)
        assert len(approaches) == 0

    def test_parse_approaches_bad_row(self):
        """Test parsing gracefully handles bad data rows."""
        client = NEOClient()
        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel', 'h'],
            'data': [
                ['2026 EG1', '2026-Mar-12 23:27', '0.00213', '9.62', '26.0'],
                ['BadObj', 'not-a-date', 'not-a-number', None, None],
            ],
        }
        approaches = client._parse_approaches(data)
        # First row should parse, second should be skipped or have defaults
        assert len(approaches) >= 1
        assert approaches[0].designation == '2026 EG1'

    def test_parse_datetime_formats(self):
        """Test various CAD API datetime formats."""
        client = NEOClient()

        # Standard CAD format
        dt = client._parse_datetime('2026-Mar-12 23:27')
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12

        # ISO-ish format
        dt = client._parse_datetime('2026-03-12 23:27')
        assert dt.year == 2026

        # Date only
        dt = client._parse_datetime('2026-03-12')
        assert dt.year == 2026

    def test_diameter_from_h(self):
        """Test diameter estimation from absolute magnitude."""
        # H=26 with average albedo should give ~20-40m
        d = NEOClient._diameter_from_h(26.0, albedo=0.14)
        assert d is not None
        assert 10 < d < 100

        # Brighter = larger
        d_bright = NEOClient._diameter_from_h(20.0, albedo=0.14)
        d_faint = NEOClient._diameter_from_h(30.0, albedo=0.14)
        assert d_bright > d_faint

        # Dark albedo = larger estimated diameter
        d_dark = NEOClient._diameter_from_h(26.0, albedo=0.05)
        d_light = NEOClient._diameter_from_h(26.0, albedo=0.25)
        assert d_dark > d_light

    def test_diameter_from_h_none(self):
        """Test diameter estimation returns None for None input."""
        assert NEOClient._diameter_from_h(None) is None

    def test_parse_float(self):
        """Test float parsing edge cases."""
        client = NEOClient()
        assert client._parse_float('3.14') == pytest.approx(3.14)
        assert client._parse_float('') is None
        assert client._parse_float(None) is None
        assert client._parse_float('not_a_number') is None


class TestNEOClientConstants:
    """Test physical constants used in calculations."""

    def test_lunar_distance(self):
        """Test lunar distance constant is reasonable."""
        # Moon is ~384,400 km away
        ld_km = LUNAR_DISTANCE_AU * AU_TO_KM
        assert 380_000 < ld_km < 390_000

    def test_au_to_km(self):
        """Test AU to km conversion constant."""
        # 1 AU is approximately 149.6 million km
        assert 149_500_000 < AU_TO_KM < 149_700_000


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
