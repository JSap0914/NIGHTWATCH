"""
NIGHTWATCH Close Approach Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.close_approach_client import (
    CloseApproach,
    CADClient,
    fetch_upcoming_approaches,
    fetch_notable_approaches,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs) -> CloseApproach:
        """Helper to create a CloseApproach with defaults."""
        defaults = dict(
            designation="2026 EG1",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 12, 23, 27),
            nominal_distance_au=0.00132,
            minimum_distance_au=0.00130,
            maximum_distance_au=0.00134,
            velocity_km_s=9.6,
            velocity_km_h=34560.0,
            estimated_diameter_min_m=10.0,
            estimated_diameter_max_m=22.0,
            absolute_magnitude_h=26.5,
            orbit_class="Apollo",
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_km(self):
        """Test AU to km conversion."""
        ca = self._make_approach(nominal_distance_au=1.0)
        assert abs(ca.distance_km - 149_597_870.7) < 1.0

    def test_distance_miles(self):
        """Test distance in miles."""
        ca = self._make_approach(nominal_distance_au=0.00257)
        assert ca.distance_miles > 200_000

    def test_distance_lunar(self):
        """Test distance in lunar distances."""
        ca = self._make_approach(nominal_distance_au=0.00257)
        # 0.00257 AU ~ 1 LD
        assert abs(ca.distance_lunar - 1.0) < 0.1

    def test_is_sub_lunar_true(self):
        """Test sub-lunar detection for close pass."""
        ca = self._make_approach(nominal_distance_au=0.00132)
        # 0.00132 AU ~ 0.51 LD
        assert ca.is_sub_lunar

    def test_is_sub_lunar_false(self):
        """Test sub-lunar detection for distant pass."""
        ca = self._make_approach(nominal_distance_au=0.01)
        assert not ca.is_sub_lunar

    def test_size_category_bus(self):
        """Test size categorization for bus-sized objects."""
        ca = self._make_approach(estimated_diameter_max_m=12.0)
        assert ca.size_category == "bus-size"

    def test_size_category_house(self):
        """Test size categorization for house-sized objects."""
        ca = self._make_approach(estimated_diameter_max_m=25.0)
        assert ca.size_category == "house-size"

    def test_size_category_airplane(self):
        """Test size categorization for airplane-sized objects."""
        ca = self._make_approach(estimated_diameter_max_m=80.0)
        assert ca.size_category == "airplane-size"

    def test_size_category_unknown(self):
        """Test size categorization when diameter unknown."""
        ca = self._make_approach(estimated_diameter_max_m=None)
        assert ca.size_category == "unknown-size"

    def test_size_categories_all_ranges(self):
        """Test all size categories."""
        sizes = [
            (0.5, "pebble"),
            (3, "boulder"),
            (10, "bus-size"),
            (30, "house-size"),
            (100, "airplane-size"),
            (300, "stadium-size"),
            (800, "skyscraper-size"),
            (2000, "mountain-size"),
        ]
        for diameter, expected in sizes:
            ca = self._make_approach(estimated_diameter_max_m=diameter)
            assert ca.size_category == expected, f"Failed for diameter={diameter}"

    def test_threat_level_significant(self):
        """Test significant threat level."""
        ca = self._make_approach(
            estimated_diameter_max_m=200.0,
            nominal_distance_au=0.001,  # sub-lunar
        )
        assert ca.threat_level == "significant"

    def test_threat_level_close_pass(self):
        """Test close-pass threat level."""
        ca = self._make_approach(
            estimated_diameter_max_m=10.0,
            nominal_distance_au=0.001,  # sub-lunar
        )
        assert ca.threat_level == "close-pass"

    def test_threat_level_routine(self):
        """Test routine threat level."""
        ca = self._make_approach(
            estimated_diameter_max_m=10.0,
            nominal_distance_au=0.02,  # well beyond lunar distance
        )
        assert ca.threat_level == "routine"

    def test_threat_level_unknown(self):
        """Test unknown threat level when no size data."""
        ca = self._make_approach(estimated_diameter_max_m=None)
        assert ca.threat_level == "unknown"

    def test_coordinates_str_sub_lunar(self):
        """Test coordinate string for sub-lunar pass."""
        ca = self._make_approach(nominal_distance_au=0.00132)
        coords = ca.coordinates_str
        assert "sub-lunar" in coords
        assert "LD" in coords

    def test_coordinates_str_normal(self):
        """Test coordinate string for normal distance."""
        ca = self._make_approach(nominal_distance_au=0.01)
        coords = ca.coordinates_str
        assert "LD" in coords
        assert "sub-lunar" not in coords

    def test_approach_id(self):
        """Test unique approach ID generation."""
        ca = self._make_approach(
            designation="2026 EG1",
            close_approach_date=datetime(2026, 3, 12),
        )
        assert ca.approach_id == "CA_2026_EG1_20260312"

    def test_size_str(self):
        """Test human-readable size string."""
        ca = self._make_approach(
            estimated_diameter_min_m=10.0,
            estimated_diameter_max_m=22.0,
        )
        assert ca.size_str == "10-22m"

    def test_size_str_small(self):
        """Test size string for sub-meter objects."""
        ca = self._make_approach(
            estimated_diameter_min_m=0.3,
            estimated_diameter_max_m=0.8,
        )
        assert "cm" in ca.size_str

    def test_size_str_unknown(self):
        """Test size string when unknown."""
        ca = self._make_approach(
            estimated_diameter_min_m=None,
            estimated_diameter_max_m=None,
        )
        assert ca.size_str == "size-unknown"

    def test_velocity_str(self):
        """Test velocity string formatting."""
        ca = self._make_approach(velocity_km_s=9.6, velocity_km_h=34560.0)
        assert "9.6km/s" in ca.velocity_str
        assert "34,560km/h" in ca.velocity_str


class TestCADClientParsing:
    """Test CAD API response parsing."""

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = CADClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_no_data(self):
        """Test parsing response with no data key."""
        client = CADClient()
        result = client._parse_approaches({"fields": ["des"], "count": "0"})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing a valid API response."""
        client = CADClient()
        data = {
            "fields": ["des", "orbit_id", "cd", "dist", "dist_min", "dist_max",
                       "v_rel", "h", "diameter"],
            "data": [
                ["2026 EG1", "42", "2026-Mar-12 23:27", "0.00132", "0.00130",
                 "0.00134", "9.6", "26.5", "0.015"],
            ]
        }
        result = client._parse_approaches(data)
        assert len(result) == 1
        ca = result[0]
        assert ca.designation == "2026 EG1"
        assert abs(ca.nominal_distance_au - 0.00132) < 0.00001
        assert abs(ca.velocity_km_s - 9.6) < 0.1
        assert ca.close_approach_date.month == 3
        assert ca.close_approach_date.day == 12

    def test_parse_approaches_missing_fields(self):
        """Test parsing with missing optional fields."""
        client = CADClient()
        data = {
            "fields": ["des", "cd", "dist", "dist_min", "dist_max", "v_rel"],
            "data": [
                ["2026 FU", "2026-Mar-22 14:00", "0.00245", "0.00240",
                 "0.00250", "12.3"],
            ]
        }
        result = client._parse_approaches(data)
        assert len(result) == 1
        ca = result[0]
        assert ca.designation == "2026 FU"
        assert ca.absolute_magnitude_h is None
        assert ca.estimated_diameter_min_m is None

    def test_parse_approaches_bad_row(self):
        """Test that bad rows are skipped gracefully."""
        client = CADClient()
        data = {
            "fields": ["des", "cd", "dist", "dist_min", "dist_max", "v_rel"],
            "data": [
                ["Good", "2026-Mar-22 14:00", "0.01", "0.009", "0.011", "15.0"],
                [],  # Empty row
                ["Also Good", "2026-Mar-23 10:00", "0.02", "0.019", "0.021", "10.0"],
            ]
        }
        result = client._parse_approaches(data)
        # Should get at least the good rows, bad row skipped
        assert len(result) >= 2

    def test_parse_datetime_formats(self):
        """Test various datetime format parsing."""
        client = CADClient()

        # CNEOS format: "2026-Mar-12 23:27"
        dt = client._parse_datetime("2026-Mar-12 23:27")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12
        assert dt.hour == 23
        assert dt.minute == 27

        # Standard format
        dt = client._parse_datetime("2026-03-22 14:00")
        assert dt.month == 3
        assert dt.day == 22

        # Date only
        dt = client._parse_datetime("2026-03-23")
        assert dt.month == 3
        assert dt.day == 23

    def test_parse_float(self):
        """Test float parsing edge cases."""
        client = CADClient()
        assert client._parse_float("1.23") == 1.23
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("not_a_number") is None

    def test_diameter_to_meters(self):
        """Test diameter conversion from km to meters."""
        client = CADClient()
        assert client._diameter_to_meters("0.015", factor=1.0) == 15.0
        assert client._diameter_to_meters("0.015", factor=1.5) == 22.5
        assert client._diameter_to_meters(None) is None
        assert client._diameter_to_meters("") is None

    def test_get_field_safe(self):
        """Test safe field extraction."""
        client = CADClient()
        row = ["val0", "val1", "val2"]
        field_map = {"a": 0, "b": 1, "c": 2}

        assert client._get_field(row, field_map, "a", None) == "val0"
        assert client._get_field(row, field_map, "missing", "default") == "default"
        assert client._get_field(row, {"a": 10}, "a", "default") == "default"  # out of range


class TestMultipleApproaches:
    """Test with multiple close approaches (realistic scenario)."""

    def test_march_2026_scenario(self):
        """Test parsing a scenario matching March 2026 actual data."""
        client = CADClient()
        data = {
            "fields": ["des", "orbit_id", "cd", "dist", "dist_min", "dist_max",
                       "v_rel", "h", "diameter"],
            "data": [
                # 2026 EG1 - sub-lunar bus-sized
                ["2026 EG1", "42", "2026-Mar-12 23:27", "0.00132", "0.00130",
                 "0.00134", "9.6", "26.5", "0.015"],
                # 2026 FU - bus-sized, moderate distance
                ["2026 FU", "15", "2026-Mar-22 14:00", "0.00245", "0.00240",
                 "0.00250", "12.3", "27.0", "0.010"],
                # 2010 RA91 - airplane-sized, far
                ["2010 RA91", "200", "2026-Mar-22 08:00", "0.00747", "0.00745",
                 "0.00749", "18.5", "22.0", "0.064"],
            ]
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) == 3

        # Check 2026 EG1 is sub-lunar
        eg1 = approaches[0]
        assert eg1.designation == "2026 EG1"
        assert eg1.is_sub_lunar
        assert eg1.size_category == "house-size"  # 22m max diameter
        assert eg1.threat_level == "close-pass"

        # Check 2010 RA91 is airplane-sized
        ra91 = approaches[2]
        assert ra91.designation == "2010 RA91"
        assert not ra91.is_sub_lunar
        assert ra91.size_category == "airplane-size"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
