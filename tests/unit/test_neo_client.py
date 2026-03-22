"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-neo.

Tests CloseApproach dataclass, size classification,
threat scoring, and CAD API parsing.
"""

import pytest
import math
from datetime import datetime, timedelta

from services.meteor_tracking.neo_client import (
    CloseApproach,
    CADClient,
)


# =========================================================================
# Test Data Fixtures
# =========================================================================

def make_approach(
    designation="2026 EG1",
    date=None,
    dist_au=0.002,
    velocity=9.6,
    diameter_min_m=8.0,
    diameter_max_m=18.0,
    h_mag=26.5,
):
    """Create a test CloseApproach."""
    dist_km = dist_au * 149597870.7
    return CloseApproach(
        designation=designation,
        close_approach_date=date or datetime(2026, 3, 12, 3, 27),
        miss_distance_au=dist_au,
        miss_distance_km=dist_km,
        relative_velocity_km_s=velocity,
        estimated_diameter_min_m=diameter_min_m,
        estimated_diameter_max_m=diameter_max_m,
        absolute_magnitude_h=h_mag,
    )


# =========================================================================
# CloseApproach Property Tests
# =========================================================================

class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def test_miss_distance_lunar(self):
        """Test lunar distance calculation."""
        # 1 LD = 384,400 km = 0.00257 AU
        approach = make_approach(dist_au=0.00257)
        assert 0.9 < approach.miss_distance_lunar < 1.1

    def test_closer_than_moon(self):
        """Test sub-lunar distance detection."""
        close = make_approach(dist_au=0.001)
        assert close.is_closer_than_moon is True

        far = make_approach(dist_au=0.01)
        assert far.is_closer_than_moon is False

    def test_estimated_diameter_geometric_mean(self):
        """Test diameter estimation (geometric mean of min/max)."""
        approach = make_approach(diameter_min_m=8.0, diameter_max_m=18.0)
        d = approach.estimated_diameter_m
        assert d is not None
        assert 11 < d < 13  # sqrt(8*18) = 12.0

    def test_estimated_diameter_single_value(self):
        """Test diameter when only one bound is available."""
        approach = make_approach(diameter_min_m=10.0, diameter_max_m=None)
        assert approach.estimated_diameter_m == 10.0

        approach = make_approach(diameter_min_m=None, diameter_max_m=15.0)
        assert approach.estimated_diameter_m == 15.0

    def test_estimated_diameter_none(self):
        """Test diameter when no data available."""
        approach = make_approach(diameter_min_m=None, diameter_max_m=None)
        assert approach.estimated_diameter_m is None


# =========================================================================
# Size Category Tests
# =========================================================================

class TestSizeCategory:
    """Test human-readable size categorization."""

    def test_car_sized(self):
        """Objects < 5m should be car-sized."""
        approach = make_approach(diameter_min_m=2.0, diameter_max_m=4.0)
        assert approach.size_category == "car-sized"

    def test_bus_sized(self):
        """Objects 5-15m should be bus-sized."""
        approach = make_approach(diameter_min_m=8.0, diameter_max_m=12.0)
        assert approach.size_category == "bus-sized"

    def test_house_sized(self):
        """Objects 15-50m should be house-sized."""
        approach = make_approach(diameter_min_m=20.0, diameter_max_m=30.0)
        assert approach.size_category == "house-sized"

    def test_building_sized(self):
        """Objects 50-150m should be building-sized."""
        approach = make_approach(diameter_min_m=80.0, diameter_max_m=120.0)
        assert approach.size_category == "building-sized"

    def test_stadium_sized(self):
        """Objects 150-500m should be stadium-sized."""
        approach = make_approach(diameter_min_m=200.0, diameter_max_m=400.0)
        assert approach.size_category == "stadium-sized"

    def test_mountain_sized(self):
        """Objects 500-1000m should be mountain-sized."""
        approach = make_approach(diameter_min_m=600.0, diameter_max_m=900.0)
        assert approach.size_category == "mountain-sized"

    def test_city_killer(self):
        """Objects > 1000m should be city-killer."""
        approach = make_approach(diameter_min_m=1200.0, diameter_max_m=1800.0)
        assert approach.size_category == "city-killer"

    def test_unknown_size(self):
        """No diameter data should return unknown-size."""
        approach = make_approach(diameter_min_m=None, diameter_max_m=None)
        assert approach.size_category == "unknown-size"


# =========================================================================
# Threat Score Tests
# =========================================================================

class TestThreatScore:
    """Test threat scoring system."""

    def test_threat_score_range(self):
        """Threat score should be between 0 and 10."""
        approach = make_approach()
        assert 0 <= approach.threat_score <= 10

    def test_closer_is_higher_threat(self):
        """Closer objects should have higher threat scores."""
        close = make_approach(dist_au=0.001)
        far = make_approach(dist_au=0.05)
        assert close.threat_score > far.threat_score

    def test_larger_is_higher_threat(self):
        """Larger objects should have higher threat scores."""
        big = make_approach(diameter_min_m=500.0, diameter_max_m=700.0)
        small = make_approach(diameter_min_m=2.0, diameter_max_m=4.0)
        assert big.threat_score > small.threat_score

    def test_threat_score_maximum(self):
        """Very close, very large objects should max at 10."""
        dangerous = make_approach(
            dist_au=0.0001, diameter_min_m=5000.0, diameter_max_m=8000.0
        )
        assert dangerous.threat_score == 10


# =========================================================================
# Approach Summary Tests
# =========================================================================

class TestApproachSummary:
    """Test approach summary formatting."""

    def test_summary_format(self):
        """Summary should include designation, size, distance, date."""
        approach = make_approach(
            designation="2026 EG1",
            date=datetime(2026, 3, 12),
        )
        summary = approach.approach_summary

        assert "2026 EG1" in summary
        assert "bus-sized" in summary
        assert "LD" in summary
        assert "2026-03-12" in summary

    def test_summary_unknown_size(self):
        """Summary should handle unknown size gracefully."""
        approach = make_approach(
            designation="2026 XX",
            diameter_min_m=None,
            diameter_max_m=None,
        )
        summary = approach.approach_summary
        assert "unknown-size" in summary


# =========================================================================
# CAD API Parser Tests
# =========================================================================

class TestCADParser:
    """Test CAD API response parsing."""

    def test_parse_valid_response(self):
        """Test parsing a well-formed CAD API response."""
        client = CADClient()

        data = {
            "fields": ["des", "cd", "dist", "v_rel", "h"],
            "data": [
                ["2026 EG1", "2026-Mar-12 03:27", "0.00213", "9.62", "26.5"],
                ["2026 FE2", "2026-Mar-20 14:00", "0.00398", "12.3", "27.1"],
            ],
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 2
        assert approaches[0].designation == "2026 EG1"
        assert approaches[1].designation == "2026 FE2"

    def test_parse_empty_response(self):
        """Test parsing empty response."""
        client = CADClient()
        data = {}
        approaches = client._parse_approaches(data)
        assert len(approaches) == 0

    def test_parse_missing_fields(self):
        """Test parsing response with missing fields key."""
        client = CADClient()
        data = {"data": [["test"]]}
        approaches = client._parse_approaches(data)
        assert len(approaches) == 0

    def test_parse_missing_data(self):
        """Test parsing response with missing data key."""
        client = CADClient()
        data = {"fields": ["des"]}
        approaches = client._parse_approaches(data)
        assert len(approaches) == 0

    def test_parse_malformed_row(self):
        """Test parsing with malformed rows (should skip gracefully)."""
        client = CADClient()
        data = {
            "fields": ["des", "cd", "dist", "v_rel", "h"],
            "data": [
                ["2026 EG1", "2026-Mar-12 03:27", "0.00213", "9.62", "26.5"],
                ["bad", "invalid-date", "not-a-number", "", ""],
            ],
        }
        approaches = client._parse_approaches(data)
        # First row should parse, second may or may not depending on error handling
        assert len(approaches) >= 1

    def test_parse_au_to_km_conversion(self):
        """Test that AU distances are converted to km correctly."""
        client = CADClient()
        data = {
            "fields": ["des", "cd", "dist", "v_rel", "h"],
            "data": [
                ["test", "2026-Mar-12 03:27", "1.0", "10.0", "26.0"],
            ],
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) == 1
        # 1 AU should be ~149.6 million km
        assert 149000000 < approaches[0].miss_distance_km < 150000000


# =========================================================================
# Diameter Estimation Tests
# =========================================================================

class TestDiameterEstimation:
    """Test diameter estimation from absolute magnitude H."""

    def test_estimate_from_h_magnitude(self):
        """Test diameter estimation when only H magnitude is available."""
        client = CADClient()

        # H = 22 should give ~100-200m range
        d_min = client._parse_diameter(None, "22.0", is_min=True)
        d_max = client._parse_diameter(None, "22.0", is_min=False)

        assert d_min is not None
        assert d_max is not None
        assert d_min < d_max  # min should use high albedo, max should use low

    def test_estimate_from_direct_diameter(self):
        """Test when diameter is directly available."""
        client = CADClient()

        d_min = client._parse_diameter("0.015", None, is_min=True)  # 15m in km
        d_max = client._parse_diameter("0.015", None, is_min=False)

        assert d_min is not None
        assert d_max is not None
        # ±30% uncertainty
        assert d_min < d_max

    def test_no_diameter_data(self):
        """Test when no diameter data is available."""
        client = CADClient()
        assert client._parse_diameter(None, None) is None
        assert client._parse_diameter("", "") is None


# =========================================================================
# Date Parsing Tests
# =========================================================================

class TestDateParsing:
    """Test CAD API date format parsing."""

    def test_parse_standard_format(self):
        """Test standard CAD date format."""
        client = CADClient()
        dt = client._parse_datetime("2026-Mar-12 03:27")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12

    def test_parse_iso_format(self):
        """Test ISO date format."""
        client = CADClient()
        dt = client._parse_datetime("2026-03-12")
        assert dt.year == 2026
        assert dt.month == 3

    def test_parse_invalid_returns_now(self):
        """Invalid date should fallback to current time."""
        client = CADClient()
        dt = client._parse_datetime("not-a-date")
        assert isinstance(dt, datetime)


# =========================================================================
# Simulated Real-World NEO Tests
# =========================================================================

class TestRealWorldNEOs:
    """Test with simulated versions of real March 2026 NEO approaches."""

    def test_2026_eg1(self):
        """Simulate asteroid 2026 EG1 (March 12, 2026 close approach)."""
        eg1 = CloseApproach(
            designation="2026 EG1",
            close_approach_date=datetime(2026, 3, 12, 3, 27),
            miss_distance_au=0.00213,
            miss_distance_km=0.00213 * 149597870.7,
            relative_velocity_km_s=9.62,
            estimated_diameter_min_m=8.0,
            estimated_diameter_max_m=18.0,
            absolute_magnitude_h=26.5,
        )

        # Bus-sized
        assert eg1.size_category == "bus-sized"

        # Closer than moon (0.83 LD)
        assert eg1.is_closer_than_moon

        # Should have meaningful threat score
        assert eg1.threat_score > 0

        # Summary should be informative
        summary = eg1.approach_summary
        assert "2026 EG1" in summary
        assert "bus-sized" in summary

    def test_2026_fe2(self):
        """Simulate asteroid 2026 FE2 (March 20, 2026)."""
        fe2 = CloseApproach(
            designation="2026 FE2",
            close_approach_date=datetime(2026, 3, 20),
            miss_distance_au=0.00398,
            miss_distance_km=0.00398 * 149597870.7,
            relative_velocity_km_s=12.3,
            estimated_diameter_min_m=6.0,
            estimated_diameter_max_m=12.0,
            absolute_magnitude_h=27.1,
        )

        assert fe2.size_category == "bus-sized"
        # Further than EG1 but still relatively close
        assert fe2.miss_distance_lunar > 1.0

    def test_comparison_closer_more_threatening(self):
        """Closer approach should score higher threat."""
        eg1 = make_approach(designation="2026 EG1", dist_au=0.00213)
        fe2 = make_approach(designation="2026 FE2", dist_au=0.00398)

        assert eg1.threat_score > fe2.threat_score


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
