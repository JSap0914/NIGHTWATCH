"""
NIGHTWATCH NEO Scanner Tests
Tests for NASA CNEOS Close Approach Data client.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_scanner import (
    CADClient,
    CloseApproach,
    estimate_diameter_from_h,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs) -> CloseApproach:
        """Helper to create a CloseApproach with defaults."""
        defaults = {
            "designation": "2026 EG1",
            "orbit_id": "15",
            "jd_close": 2461234.5,
            "approach_date": datetime(2026, 3, 12),
            "distance_au": 0.00132,
            "distance_lunar": 0.514,
            "distance_km": 197466.0,
            "velocity_km_s": 9.6,
            "velocity_km_h": 34560.0,
            "diameter_min_m": 9.8,
            "diameter_max_m": 21.9,
            "absolute_magnitude": 26.0,
            "is_potentially_hazardous": False,
        }
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_size_description_car_sized(self):
        """Test size description for small asteroid."""
        approach = self._make_approach(diameter_max_m=5.0)
        assert "car-sized" in approach.size_description

    def test_size_description_bus_sized(self):
        """Test size description for bus-sized asteroid."""
        approach = self._make_approach(diameter_max_m=22.0)
        assert "bus-sized" in approach.size_description

    def test_size_description_building_sized(self):
        """Test size description for larger asteroid."""
        approach = self._make_approach(diameter_max_m=75.0)
        assert "building-sized" in approach.size_description

    def test_size_description_stadium(self):
        """Test size description for stadium-sized asteroid."""
        approach = self._make_approach(diameter_max_m=300.0)
        assert "stadium-sized" in approach.size_description

    def test_size_description_mountain(self):
        """Test size description for mountain-sized asteroid."""
        approach = self._make_approach(diameter_max_m=800.0)
        assert "mountain-sized" in approach.size_description

    def test_size_description_km(self):
        """Test size description for km-scale asteroid."""
        approach = self._make_approach(diameter_max_m=2500.0)
        assert "km" in approach.size_description

    def test_size_description_unknown(self):
        """Test size description when diameter is None."""
        approach = self._make_approach(diameter_max_m=None)
        assert "unknown" in approach.size_description

    def test_size_description_centimeter(self):
        """Test size description for sub-meter object."""
        approach = self._make_approach(diameter_max_m=0.5)
        assert "cm" in approach.size_description

    def test_threat_level_critical(self):
        """Test CRITICAL threat level."""
        approach = self._make_approach(
            distance_lunar=0.3, diameter_max_m=100.0
        )
        assert approach.threat_level == "CRITICAL"

    def test_threat_level_high(self):
        """Test HIGH threat level."""
        approach = self._make_approach(distance_lunar=0.8)
        assert approach.threat_level == "HIGH"

    def test_threat_level_moderate(self):
        """Test MODERATE threat level."""
        approach = self._make_approach(distance_lunar=3.0)
        assert approach.threat_level == "MODERATE"

    def test_threat_level_low(self):
        """Test LOW threat level."""
        approach = self._make_approach(distance_lunar=10.0)
        assert approach.threat_level == "LOW"

    def test_threat_level_minimal(self):
        """Test MINIMAL threat level."""
        approach = self._make_approach(distance_lunar=25.0)
        assert approach.threat_level == "MINIMAL"

    def test_approach_id(self):
        """Test unique ID generation."""
        approach = self._make_approach(
            designation="2026 EG1",
            approach_date=datetime(2026, 3, 12),
        )
        assert approach.approach_id == "2026 EG1_20260312"

    def test_to_scan_line(self):
        """Test scan line formatting."""
        approach = self._make_approach()
        line = approach.to_scan_line()
        assert "2026 EG1" in line
        assert "LD" in line  # Should use LD for close approaches
        assert "km/s" in line

    def test_to_scan_line_distant(self):
        """Test scan line formatting for distant object."""
        approach = self._make_approach(distance_lunar=150.0, distance_au=0.385)
        line = approach.to_scan_line()
        assert "AU" in line  # Should use AU for distant objects


class TestCADClient:
    """Test CAD API client."""

    def test_init_default(self):
        """Test default initialization."""
        client = CADClient()
        assert client._session is None
        assert client._owns_session is True

    def test_init_with_session(self):
        """Test initialization with existing session."""
        mock_session = MagicMock()
        client = CADClient(session=mock_session)
        assert client._session is mock_session
        assert client._owns_session is False

    def test_parse_cad_date_standard(self):
        """Test CAD date parsing."""
        client = CADClient()
        dt = client._parse_cad_date("2026-Mar-23 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 23
        assert dt.hour == 14
        assert dt.minute == 30

    def test_parse_cad_date_iso(self):
        """Test CAD date parsing with ISO format."""
        client = CADClient()
        dt = client._parse_cad_date("2026-03-23 14:30")
        assert dt.month == 3
        assert dt.day == 23

    def test_parse_cad_date_date_only(self):
        """Test CAD date parsing with date only."""
        client = CADClient()
        dt = client._parse_cad_date("2026-Mar-23")
        assert dt.year == 2026
        assert dt.month == 3

    def test_parse_float(self):
        """Test float parsing."""
        client = CADClient()
        assert client._parse_float("3.14") == 3.14
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("not-a-number") is None

    def test_get_field(self):
        """Test field extraction from row."""
        client = CADClient()
        field_map = {"des": 0, "dist": 1, "v_rel": 2}
        row = ["2026 EG1", "0.00132", "9.6"]

        assert client._get_field(row, field_map, "des") == "2026 EG1"
        assert client._get_field(row, field_map, "dist") == "0.00132"
        assert client._get_field(row, field_map, "missing") is None
        assert client._get_field(row, field_map, "missing", "default") == "default"

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = CADClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing valid CAD API response."""
        client = CADClient()
        data = {
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "v_rel", "h"],
            "data": [
                ["2026 EG1", "15", "2461234.5", "2026-Mar-12 08:15", "0.00132", "9.6", "26.0"],
                ["2026 CR2", "8", "2461230.5", "2026-Mar-08 14:00", "0.000567", "12.3", "28.5"],
            ],
        }
        result = client._parse_approaches(data)

        assert len(result) == 2
        assert result[0].designation == "2026 EG1"
        assert result[0].distance_au == 0.00132
        assert result[0].velocity_km_s == 9.6
        assert result[1].designation == "2026 CR2"

    def test_parse_approaches_with_diameter(self):
        """Test parsing response with diameter data."""
        client = CADClient()
        data = {
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "v_rel", "h",
                        "diameter_min", "diameter_max"],
            "data": [
                ["2026 EG1", "15", "2461234.5", "2026-Mar-12 08:15",
                 "0.00132", "9.6", "26.0", "0.0098", "0.0219"],
            ],
        }
        result = client._parse_approaches(data)

        assert len(result) == 1
        # Diameters converted from km to meters
        assert result[0].diameter_min_m == pytest.approx(9.8, abs=0.1)
        assert result[0].diameter_max_m == pytest.approx(21.9, abs=0.1)

    def test_parse_row_missing_designation(self):
        """Test that rows without designation are skipped."""
        client = CADClient()
        field_map = {"des": 0, "dist": 1}
        result = client._parse_row(["", "0.001"], field_map)
        assert result is None

    def test_parse_row_missing_distance(self):
        """Test that rows without distance are skipped."""
        client = CADClient()
        field_map = {"des": 0, "dist": 1}
        result = client._parse_row(["2026 EG1", ""], field_map)
        assert result is None

    def test_pha_detection(self):
        """Test potentially hazardous asteroid detection."""
        client = CADClient()
        data = {
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "v_rel", "h",
                        "diameter_min", "diameter_max"],
            "data": [
                # Large asteroid very close
                ["2026 PHA", "1", "2461234.5", "2026-Mar-12 08:15",
                 "0.04", "15.0", "20.0", "0.100", "0.200"],
            ],
        }
        result = client._parse_approaches(data)
        assert len(result) == 1
        assert result[0].is_potentially_hazardous is True

    def test_distance_conversions(self):
        """Test AU to LD and km conversions."""
        client = CADClient()
        data = {
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "v_rel"],
            "data": [
                ["Test", "1", "2461234.5", "2026-Mar-12", "0.00257", "10.0"],
            ],
        }
        result = client._parse_approaches(data)
        assert len(result) == 1
        # 0.00257 AU = 1 LD
        assert result[0].distance_lunar == pytest.approx(1.0, abs=0.01)
        # Distance in km should be roughly 384,400 km (1 LD)
        assert result[0].distance_km == pytest.approx(
            0.00257 * 149_597_870.7, rel=0.01
        )


class TestEstimateDiameter:
    """Test diameter estimation from H magnitude."""

    def test_bright_asteroid(self):
        """Test diameter estimate for bright (large) asteroid."""
        # H=15 is roughly 3-7 km diameter
        diameter = estimate_diameter_from_h(15.0)
        assert 2000 < diameter < 8000  # meters

    def test_faint_asteroid(self):
        """Test diameter estimate for faint (small) asteroid."""
        # H=28 is roughly 5-15 meters
        diameter = estimate_diameter_from_h(28.0)
        assert 3 < diameter < 30  # meters

    def test_medium_asteroid(self):
        """Test diameter estimate for medium asteroid."""
        # H=22 is roughly 100-200 meters
        diameter = estimate_diameter_from_h(22.0)
        assert 50 < diameter < 400  # meters

    def test_albedo_effect(self):
        """Test that higher albedo gives smaller diameter estimate."""
        d_low_albedo = estimate_diameter_from_h(22.0, albedo=0.05)
        d_high_albedo = estimate_diameter_from_h(22.0, albedo=0.30)
        assert d_low_albedo > d_high_albedo


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
