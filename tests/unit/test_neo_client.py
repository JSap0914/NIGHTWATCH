"""
NIGHTWATCH NEO Client Tests
Tests for near-Earth object close approach tracking.
"""

import pytest
import math
from datetime import datetime, timedelta

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOClient,
    h_magnitude_to_diameter,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs):
        """Helper to create a CloseApproach with defaults."""
        defaults = {
            "designation": "2026 FA3",
            "orbit_id": "42",
            "close_approach_date": datetime(2026, 3, 24, 12, 0),
            "distance_au": 0.02,
            "distance_km": 0.02 * 149597870.7,
            "relative_velocity_km_s": 15.0,
            "absolute_magnitude_h": 26.0,
            "estimated_diameter_min_m": 15.0,
            "estimated_diameter_max_m": 35.0,
            "orbit_class": "Apollo",
        }
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_lunar(self):
        """Test lunar distance calculation."""
        neo = self._make_approach(distance_km=384400.0)
        assert abs(neo.distance_lunar - 1.0) < 0.01

    def test_distance_lunar_close(self):
        """Test very close approach lunar distance."""
        neo = self._make_approach(distance_km=192200.0)
        assert abs(neo.distance_lunar - 0.5) < 0.01

    def test_is_potentially_hazardous_true(self):
        """Test PHA classification for large close object."""
        neo = self._make_approach(
            estimated_diameter_min_m=200,
            distance_au=0.03,
        )
        assert neo.is_potentially_hazardous

    def test_is_potentially_hazardous_false_small(self):
        """Test PHA classification for small object."""
        neo = self._make_approach(
            estimated_diameter_min_m=50,
            distance_au=0.03,
        )
        assert not neo.is_potentially_hazardous

    def test_is_potentially_hazardous_false_far(self):
        """Test PHA classification for far object."""
        neo = self._make_approach(
            estimated_diameter_min_m=200,
            distance_au=0.06,
        )
        assert not neo.is_potentially_hazardous

    def test_size_category_pebble(self):
        """Test size categorization for tiny objects."""
        neo = self._make_approach(estimated_diameter_max_m=0.5)
        assert neo.size_category == "pebble"

    def test_size_category_boulder(self):
        """Test boulder categorization."""
        neo = self._make_approach(estimated_diameter_max_m=5)
        assert neo.size_category == "boulder"

    def test_size_category_house(self):
        """Test house-sized categorization."""
        neo = self._make_approach(estimated_diameter_max_m=30)
        assert neo.size_category == "house-sized"

    def test_size_category_building(self):
        """Test building-sized categorization."""
        neo = self._make_approach(estimated_diameter_max_m=100)
        assert neo.size_category == "building-sized"

    def test_size_category_stadium(self):
        """Test stadium-sized categorization."""
        neo = self._make_approach(estimated_diameter_max_m=300)
        assert neo.size_category == "stadium-sized"

    def test_size_category_mountain(self):
        """Test mountain-sized categorization."""
        neo = self._make_approach(estimated_diameter_max_m=800)
        assert neo.size_category == "mountain-sized"

    def test_size_category_extinction(self):
        """Test extinction-class categorization."""
        neo = self._make_approach(estimated_diameter_max_m=5000)
        assert neo.size_category == "extinction-class"

    def test_size_category_unknown(self):
        """Test unknown size."""
        neo = self._make_approach(estimated_diameter_max_m=None)
        assert neo.size_category == "unknown-size"

    def test_threat_level_elevated(self):
        """Test elevated threat for PHA."""
        neo = self._make_approach(
            estimated_diameter_min_m=200,
            distance_au=0.03,
        )
        assert neo.threat_level == "ELEVATED"

    def test_threat_level_notable(self):
        """Test notable threat for sub-lunar distance."""
        neo = self._make_approach(
            estimated_diameter_min_m=50,
            distance_km=200000,  # Closer than Moon
            distance_au=200000 / 149597870.7,
        )
        assert neo.threat_level == "NOTABLE"

    def test_threat_level_watch(self):
        """Test watch level for moderate distance."""
        neo = self._make_approach(
            estimated_diameter_min_m=50,
            distance_km=384400 * 3,  # 3 lunar distances
            distance_au=(384400 * 3) / 149597870.7,
        )
        assert neo.threat_level == "WATCH"

    def test_threat_level_routine(self):
        """Test routine threat for distant object."""
        neo = self._make_approach(
            estimated_diameter_min_m=50,
            distance_km=384400 * 10,  # 10 lunar distances
            distance_au=(384400 * 10) / 149597870.7,
        )
        assert neo.threat_level == "ROUTINE"

    def test_summary_str(self):
        """Test summary string format."""
        neo = self._make_approach()
        summary = neo.summary_str
        assert "2026 FA3" in summary
        assert "LD" in summary
        assert "km/s" in summary

    def test_summary_str_includes_size(self):
        """Test that summary includes size category."""
        neo = self._make_approach(estimated_diameter_max_m=30)
        assert "house-sized" in neo.summary_str


class TestHMagnitudeToDiameter:
    """Test H magnitude to diameter conversion."""

    def test_typical_small_asteroid(self):
        """Test conversion for H=30 (small, ~1-3m)."""
        d_min, d_max = h_magnitude_to_diameter(30)
        assert d_min > 0
        assert d_max > d_min
        assert d_min < 10  # Should be small

    def test_large_asteroid(self):
        """Test conversion for H=18 (large, ~500m-2km)."""
        d_min, d_max = h_magnitude_to_diameter(18)
        assert d_min > 100  # Should be substantial
        assert d_max > d_min

    def test_chelyabinsk_size(self):
        """Test conversion for H~26 (Chelyabinsk was ~20m, H~26)."""
        d_min, d_max = h_magnitude_to_diameter(26)
        # Should bracket ~20m
        assert d_min < 50
        assert d_max > 5

    def test_monotonic_with_magnitude(self):
        """Brighter H (lower number) should give larger diameter."""
        _, d_max_bright = h_magnitude_to_diameter(20)
        _, d_max_dim = h_magnitude_to_diameter(28)
        assert d_max_bright > d_max_dim


class TestNEOClientParsing:
    """Test NEO client response parsing."""

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = NEOClient()
        result = client._parse_approaches({"count": 0})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing valid API response."""
        client = NEOClient()
        data = {
            "fields": ["des", "orbit_id", "cd", "dist", "v_rel", "h"],
            "data": [
                ["2026 FA3", "42", "2026-Mar-24 12:00", "0.02", "15.5", "26.0"],
                ["2026 GB1", "15", "2026-Mar-24 18:30", "0.04", "22.1", "28.5"],
            ],
        }
        result = client._parse_approaches(data)
        assert len(result) == 2
        assert result[0].designation == "2026 FA3"
        assert abs(result[0].distance_au - 0.02) < 0.001
        assert abs(result[0].relative_velocity_km_s - 15.5) < 0.01

    def test_parse_approaches_missing_h(self):
        """Test parsing when H magnitude is missing."""
        client = NEOClient()
        data = {
            "fields": ["des", "orbit_id", "cd", "dist", "v_rel", "h"],
            "data": [
                ["2026 FA3", "42", "2026-Mar-24 12:00", "0.02", "15.5", ""],
            ],
        }
        result = client._parse_approaches(data)
        assert len(result) == 1
        assert result[0].absolute_magnitude_h is None

    def test_parse_datetime_formats(self):
        """Test various date format parsing."""
        client = NEOClient()
        dt1 = client._parse_datetime("2026-Mar-24 12:00")
        assert dt1.year == 2026
        assert dt1.month == 3
        assert dt1.day == 24

        dt2 = client._parse_datetime("2026-03-24 12:00")
        assert dt2.month == 3

    def test_parse_approaches_malformed_row(self):
        """Test graceful handling of malformed data."""
        client = NEOClient()
        data = {
            "fields": ["des", "orbit_id", "cd", "dist", "v_rel", "h"],
            "data": [
                ["2026 FA3", "42", "2026-Mar-24 12:00", "0.02", "15.5", "26.0"],
                ["bad", "data"],  # Malformed row
            ],
        }
        result = client._parse_approaches(data)
        assert len(result) == 1  # Only valid row parsed
