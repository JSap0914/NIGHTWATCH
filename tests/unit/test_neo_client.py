"""
NIGHTWATCH NEO Close Approach Client Tests
Tests for near-Earth object tracking via NASA SBDB CAD API.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOClient,
    fetch_close_approaches_today,
    fetch_close_approaches_week,
    fetch_notable_approaches,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs) -> CloseApproach:
        """Helper to create a CloseApproach with defaults."""
        defaults = {
            "designation": "2026 FU",
            "approach_date": datetime(2026, 3, 22, 12, 0),
            "distance_au": 0.00246,
            "distance_km": 368_000,
            "distance_lunar": 0.957,
            "velocity_km_s": 15.5,
            "diameter_min_m": 30.0,
            "diameter_max_m": 65.0,
            "absolute_magnitude": 24.5,
        }
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_miles(self):
        """Test km to miles conversion."""
        approach = self._make_approach(distance_km=368_000)
        assert abs(approach.distance_miles - 368_000 * 0.621371) < 1

    def test_size_description_car(self):
        approach = self._make_approach(diameter_max_m=5.0)
        assert approach.size_description == "car-sized"

    def test_size_description_bus(self):
        approach = self._make_approach(diameter_max_m=15.0)
        assert approach.size_description == "bus-sized"

    def test_size_description_house(self):
        approach = self._make_approach(diameter_max_m=40.0)
        assert approach.size_description == "house-sized"

    def test_size_description_airplane(self):
        approach = self._make_approach(diameter_max_m=65.0)
        assert approach.size_description == "airplane-sized"

    def test_size_description_stadium(self):
        approach = self._make_approach(diameter_max_m=200.0)
        assert approach.size_description == "stadium-sized"

    def test_size_description_unknown(self):
        approach = self._make_approach(diameter_max_m=None)
        assert approach.size_description == "unknown size"

    def test_size_description_large(self):
        approach = self._make_approach(diameter_max_m=1500.0)
        assert "1.5km" in approach.size_description

    def test_threat_level_close_watch(self):
        """Close + large = CLOSE_WATCH."""
        approach = self._make_approach(distance_lunar=0.5, diameter_max_m=100.0)
        assert approach.threat_level == "CLOSE_WATCH"

    def test_threat_level_notable(self):
        """Close + small = NOTABLE."""
        approach = self._make_approach(distance_lunar=0.5, diameter_max_m=10.0)
        assert approach.threat_level == "NOTABLE"

    def test_threat_level_nearby(self):
        """1-5 LD = NEARBY."""
        approach = self._make_approach(distance_lunar=3.0)
        assert approach.threat_level == "NEARBY"

    def test_threat_level_routine(self):
        """Far = ROUTINE."""
        approach = self._make_approach(distance_lunar=10.0)
        assert approach.threat_level == "ROUTINE"

    def test_approach_id(self):
        approach = self._make_approach(
            designation="2026 FU",
            approach_date=datetime(2026, 3, 22),
        )
        assert approach.approach_id == "neo_2026_FU_20260322"

    def test_to_prayer_line(self):
        approach = self._make_approach()
        line = approach.to_prayer_line()
        assert "2026 FU" in line
        assert "airplane-sized" in line
        assert "LD" in line


class TestNEOClientParsing:
    """Test NEO API response parsing."""

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = NEOClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_no_data(self):
        """Test parsing response with fields but no data."""
        client = NEOClient()
        result = client._parse_approaches({"fields": ["des"], "data": []})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing valid API response."""
        client = NEOClient()
        data = {
            "fields": ["des", "cd", "dist", "v_rel", "h"],
            "data": [
                ["2026 FU", "2026-Mar-22 14:30", "0.00246", "15.5", "24.5"],
            ],
        }
        result = client._parse_approaches(data)
        assert len(result) == 1
        assert result[0].designation == "2026 FU"
        assert abs(result[0].distance_au - 0.00246) < 0.0001
        assert abs(result[0].velocity_km_s - 15.5) < 0.1

    def test_parse_approaches_missing_dist(self):
        """Test parsing row with missing distance (should be skipped)."""
        client = NEOClient()
        data = {
            "fields": ["des", "cd", "dist", "v_rel", "h"],
            "data": [
                ["2026 FU", "2026-Mar-22 14:30", "", "15.5", "24.5"],
            ],
        }
        result = client._parse_approaches(data)
        assert len(result) == 0

    def test_diameter_from_h(self):
        """Test H magnitude to diameter conversion."""
        # H=22 with albedo=0.15 should give ~140m diameter
        d = NEOClient._diameter_from_h(22.0, albedo=0.15)
        assert 100 < d < 200  # Rough check

        # Brighter H = larger object
        d_bright = NEOClient._diameter_from_h(18.0, albedo=0.15)
        d_dim = NEOClient._diameter_from_h(26.0, albedo=0.15)
        assert d_bright > d_dim

    def test_parse_datetime_formats(self):
        """Test various date format parsing."""
        client = NEOClient()

        dt = client._parse_datetime("2026-Mar-22 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22

        dt = client._parse_datetime("2026-03-22 14:30")
        assert dt.month == 3

    def test_parse_float_edge_cases(self):
        """Test float parsing edge cases."""
        client = NEOClient()
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("None") is None
        assert client._parse_float("12.5") == 12.5
        assert client._parse_float("not_a_number") is None


class TestNEOClientDiameterEstimates:
    """Test diameter estimation from H magnitude."""

    def test_known_objects(self):
        """Test diameter estimates against known objects."""
        # Apophis: H~19.7, diameter ~370m
        d = NEOClient._diameter_from_h(19.7, albedo=0.30)
        assert 200 < d < 600  # Reasonable range

        # 2008 TC3 (Almahata Sitta): H~30.4, diameter ~4m
        d = NEOClient._diameter_from_h(30.4, albedo=0.10)
        assert 1 < d < 20

    def test_albedo_effect(self):
        """Higher albedo = smaller estimated diameter for same H."""
        d_low = NEOClient._diameter_from_h(25.0, albedo=0.05)
        d_high = NEOClient._diameter_from_h(25.0, albedo=0.30)
        assert d_low > d_high


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
