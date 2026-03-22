"""
NIGHTWATCH Close Approach Data Client Tests
presa-nightwatch. velmu-sky.
"""

import math
import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.cad_client import (
    CADClient,
    CloseApproach,
    estimate_diameter_from_h,
    AU_KM,
    AU_MILES,
    LUNAR_DISTANCE_KM,
    LUNAR_DISTANCE_MILES,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs) -> CloseApproach:
        defaults = dict(
            designation="2026 EG1",
            orbit_id="12",
            jd_close=2461234.5,
            approach_date=datetime(2026, 3, 12, 22, 0),
            distance_au=0.00135,
            distance_min_au=0.00130,
            distance_max_au=0.00140,
            velocity_km_s=9.6,
            velocity_inf_km_s=8.2,
            absolute_magnitude=26.5,
            estimated_diameter_m=15.0,
            body="Earth",
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_km(self):
        ca = self._make_approach(distance_au=0.001)
        expected = 0.001 * AU_KM
        assert abs(ca.distance_km - expected) < 1

    def test_distance_miles(self):
        ca = self._make_approach(distance_au=0.001)
        expected = 0.001 * AU_MILES
        assert abs(ca.distance_miles - expected) < 1

    def test_distance_lunar(self):
        ca = self._make_approach(distance_au=0.00257)
        # 0.00257 AU ≈ 1 lunar distance
        assert abs(ca.distance_lunar - 1.0) < 0.1

    def test_is_sub_lunar_true(self):
        ca = self._make_approach(distance_au=0.00135)
        # ~0.53 LD
        assert ca.is_sub_lunar

    def test_is_sub_lunar_false(self):
        ca = self._make_approach(distance_au=0.01)
        # ~3.9 LD
        assert not ca.is_sub_lunar

    def test_threat_level_high(self):
        ca = self._make_approach(distance_au=0.001, estimated_diameter_m=60)
        assert ca.threat_level == "HIGH"

    def test_threat_level_elevated(self):
        ca = self._make_approach(distance_au=0.002, estimated_diameter_m=25)
        assert ca.threat_level == "ELEVATED"

    def test_threat_level_watch(self):
        ca = self._make_approach(distance_au=0.005, estimated_diameter_m=5)
        assert ca.threat_level == "WATCH"

    def test_threat_level_nominal(self):
        ca = self._make_approach(distance_au=0.02, estimated_diameter_m=5)
        assert ca.threat_level == "NOMINAL"

    def test_threat_level_routine(self):
        ca = self._make_approach(distance_au=0.1, estimated_diameter_m=5)
        assert ca.threat_level == "ROUTINE"

    def test_size_category_small(self):
        ca = self._make_approach(estimated_diameter_m=3)
        assert ca.size_category == "small (< car)"

    def test_size_category_bus(self):
        ca = self._make_approach(estimated_diameter_m=10)
        assert ca.size_category == "bus-sized"

    def test_size_category_house(self):
        ca = self._make_approach(estimated_diameter_m=30)
        assert ca.size_category == "house-sized"

    def test_size_category_building(self):
        ca = self._make_approach(estimated_diameter_m=100)
        assert ca.size_category == "building-sized"

    def test_size_category_unknown(self):
        ca = self._make_approach(estimated_diameter_m=None)
        assert ca.size_category == "unknown"

    def test_summary(self):
        ca = self._make_approach()
        s = ca.summary
        assert "2026 EG1" in s
        assert "LD" in s
        assert "km/s" in s

    def test_to_lexicon(self):
        ca = self._make_approach()
        lex = ca.to_lexicon()
        assert "neo-approach:" in lex
        assert "varek:" in lex
        assert "distance:" in lex
        assert "lunar-distances" in lex
        assert "watch-level:" in lex


class TestEstimateDiameter:
    """Test asteroid diameter estimation from H magnitude."""

    def test_bright_asteroid_large(self):
        # H=22 should give a decent-sized asteroid
        d = estimate_diameter_from_h(22.0)
        assert 100 < d < 500  # meters

    def test_faint_asteroid_small(self):
        # H=30 should be a small object
        d = estimate_diameter_from_h(30.0)
        assert d < 10  # meters

    def test_very_bright_large(self):
        # H=15 should be very large
        d = estimate_diameter_from_h(15.0)
        assert d > 1000  # > 1km

    def test_albedo_effect(self):
        # Higher albedo = smaller diameter for same H
        d_low = estimate_diameter_from_h(25.0, albedo=0.05)
        d_high = estimate_diameter_from_h(25.0, albedo=0.25)
        assert d_low > d_high


class TestCADClientParsing:
    """Test CAD API response parsing."""

    def test_parse_approaches_valid(self):
        client = CADClient()
        data = {
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "dist_min",
                        "dist_max", "v_rel", "v_inf", "h", "fullname"],
            "data": [
                ["2026 EG1", "12", "2461234.5", "2026-Mar-12 22:00",
                 "0.00135", "0.00130", "0.00140", "9.6", "8.2", "26.5",
                 "  2026 EG1  "],
            ],
            "count": "1",
        }
        results = client._parse_approaches(data)
        assert len(results) == 1
        assert results[0].designation == "2026 EG1"
        assert results[0].distance_au == 0.00135
        assert results[0].velocity_km_s == 9.6
        assert results[0].estimated_diameter_m is not None

    def test_parse_approaches_empty(self):
        client = CADClient()
        data = {"fields": ["des"], "data": [], "count": "0"}
        results = client._parse_approaches(data)
        assert results == []

    def test_parse_approaches_no_data_key(self):
        client = CADClient()
        data = {"signature": {"source": "NASA/JPL"}, "count": "0"}
        results = client._parse_approaches(data)
        assert results == []

    def test_parse_approaches_missing_h(self):
        """Test that missing H magnitude results in None diameter."""
        client = CADClient()
        data = {
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "dist_min",
                        "dist_max", "v_rel", "v_inf", "fullname"],
            "data": [
                ["2026 XX", "1", "2461234.5", "2026-Mar-20 10:00",
                 "0.01", "0.009", "0.011", "12.0", "10.0",
                 "  2026 XX  "],
            ],
            "count": "1",
        }
        results = client._parse_approaches(data)
        assert len(results) == 1
        assert results[0].estimated_diameter_m is None

    def test_parse_datetime_cad_format(self):
        client = CADClient()
        dt = client._parse_datetime("2026-Mar-22 09:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22
        assert dt.hour == 9
        assert dt.minute == 30

    def test_parse_datetime_iso_format(self):
        client = CADClient()
        dt = client._parse_datetime("2026-03-22 09:30:00")
        assert dt.year == 2026
        assert dt.month == 3

    def test_parse_datetime_fallback(self):
        client = CADClient()
        dt = client._parse_datetime("invalid-date")
        # Should return current time as fallback
        assert isinstance(dt, datetime)


class TestCADClientConstants:
    """Test astronomical constants."""

    def test_au_km(self):
        assert abs(AU_KM - 149_597_870.7) < 1

    def test_au_miles(self):
        assert abs(AU_MILES - 92_955_807.3) < 1

    def test_lunar_distance_km(self):
        assert abs(LUNAR_DISTANCE_KM - 384_400.0) < 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
