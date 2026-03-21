"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    NEOClient,
    CloseApproach,
    _size_category,
    fetch_upcoming_approaches,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs):
        """Helper to create a CloseApproach with defaults."""
        defaults = dict(
            designation="2026 EG1",
            orbit_id="123",
            close_approach_date=datetime(2026, 3, 12, 14, 30),
            distance_au=0.002128,
            distance_lunar=0.828,
            distance_km=318_345.0,
            velocity_km_s=9.6,
            velocity_km_h=34_560.0,
            h_magnitude=26.5,
            estimated_diameter_min_m=10.0,
            estimated_diameter_max_m=22.0,
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_is_closer_than_moon(self):
        """Approach within lunar distance is flagged."""
        close = self._make_approach(distance_lunar=0.83)
        assert close.is_closer_than_moon is True

        far = self._make_approach(distance_lunar=1.5)
        assert far.is_closer_than_moon is False

    def test_distance_miles(self):
        """KM to miles conversion."""
        a = self._make_approach(distance_km=100_000.0)
        assert abs(a.distance_miles - 62137.1) < 1.0

    def test_size_description_from_diameter(self):
        """Size description from estimated diameter."""
        bus = self._make_approach(estimated_diameter_min_m=10.0, estimated_diameter_max_m=22.0)
        desc = bus.size_description
        assert "bus" in desc or "m" in desc

    def test_size_description_from_h_mag(self):
        """Size description derived from H magnitude when no diameter given."""
        a = self._make_approach(
            h_magnitude=26.0,
            estimated_diameter_min_m=None,
            estimated_diameter_max_m=None,
        )
        desc = a.size_description
        assert "m" in desc or "cm" in desc or "size" in desc

    def test_size_description_unknown(self):
        """Unknown size when no data available."""
        a = self._make_approach(
            h_magnitude=None,
            estimated_diameter_min_m=None,
            estimated_diameter_max_m=None,
        )
        assert a.size_description == "size unknown"

    def test_threat_level(self):
        """Threat classification by distance."""
        assert self._make_approach(distance_lunar=0.05).threat_level == "very_close"
        assert self._make_approach(distance_lunar=0.5).threat_level == "close"
        assert self._make_approach(distance_lunar=5.0).threat_level == "notable"
        assert self._make_approach(distance_lunar=15.0).threat_level == "routine"

    def test_approach_summary(self):
        """Summary string includes key info."""
        a = self._make_approach()
        s = a.approach_summary
        assert "2026 EG1" in s
        assert "LD" in s or "AU" in s
        assert "km/s" in s

    def test_approach_summary_far(self):
        """Far approaches use AU instead of LD."""
        a = self._make_approach(distance_lunar=15.0, distance_au=0.04)
        assert "AU" in a.approach_summary


class TestSizeCategory:
    """Test the _size_category helper."""

    def test_sub_meter(self):
        assert "cm" in _size_category(0.5)

    def test_car_sized(self):
        assert "car" in _size_category(3.0)

    def test_bus_sized(self):
        assert "bus" in _size_category(12.0)

    def test_house_sized(self):
        assert "house" in _size_category(30.0)

    def test_building_sized(self):
        assert "building" in _size_category(100.0)

    def test_stadium_sized(self):
        assert "stadium" in _size_category(300.0)

    def test_large_asteroid(self):
        assert "large" in _size_category(800.0)

    def test_potentially_hazardous(self):
        result = _size_category(1500.0)
        assert "km" in result or "hazardous" in result


class TestNEOClientParsing:
    """Test NEO client data parsing (no network required)."""

    def test_parse_cad_response(self):
        """Test parsing a real-format CAD API response."""
        client = NEOClient()

        mock_response = {
            "signature": {"source": "NASA/JPL SBDB Close-Approach Data API", "version": "1.5"},
            "count": "2",
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "dist_min", "dist_max",
                       "v_rel", "v_inf", "t_sigma_f", "h", "diameter", "diameter_sigma",
                       "fullname"],
            "data": [
                ["2026 EG1", "8", "2460815.104", "2026-Mar-12 14:30",
                 "0.00212843", "0.00210", "0.00215", "9.612", "9.5",
                 "< 00:01", "26.5", None, None, "(2026 EG1)"],
                ["2026 FQ3", "5", "2460820.500", "2026-Mar-18 00:00",
                 "0.03500", "0.03400", "0.03600", "15.2", "15.0",
                 "00:05", "22.1", None, None, "(2026 FQ3)"],
            ]
        }

        approaches = client._parse_approaches(mock_response)

        assert len(approaches) == 2

        # First approach (2026 EG1 - close)
        eg1 = approaches[0]
        assert eg1.designation == "2026 EG1"
        assert eg1.orbit_id == "8"
        assert abs(eg1.distance_au - 0.00212843) < 1e-6
        assert abs(eg1.velocity_km_s - 9.612) < 0.01
        assert eg1.h_magnitude == 26.5
        assert eg1.is_closer_than_moon  # < 1 LD

        # Second approach (2026 FQ3 - farther)
        fq3 = approaches[1]
        assert fq3.designation == "2026 FQ3"
        assert not fq3.is_closer_than_moon

    def test_parse_empty_response(self):
        """Handle empty API response."""
        client = NEOClient()
        assert client._parse_approaches({}) == []
        assert client._parse_approaches({"fields": [], "data": []}) == []

    def test_parse_malformed_row(self):
        """Skip rows with missing required fields."""
        client = NEOClient()
        mock = {
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "v_rel"],
            "data": [
                ["2026 AB1", "1", "2460800.5", "2026-Mar-01", None, "10.0"],  # None dist
                ["2026 CD2", "2", "2460801.5", "2026-Mar-02", "0.01", ""],    # empty v_rel
            ]
        }
        approaches = client._parse_approaches(mock)
        # Both should be skipped due to None/empty required fields
        assert len(approaches) == 0

    def test_parse_cad_date_formats(self):
        """Test various date formats the API might return."""
        client = NEOClient()

        dt = client._parse_cad_date("2026-Mar-12 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12
        assert dt.hour == 14

        dt2 = client._parse_cad_date("2026-Mar-12")
        assert dt2.month == 3

        dt3 = client._parse_cad_date("2026-03-12 14:30")
        assert dt3.month == 3

    def test_diameter_from_h_magnitude(self):
        """Test diameter estimation from H magnitude."""
        client = NEOClient()

        # H=26 should give small object (few meters)
        d = client._diameter_from_h(26.0, albedo_high=0.14)
        assert d is not None
        assert 5 < d < 50  # meters

        # H=22 should give larger object (tens to hundreds of meters)
        d2 = client._diameter_from_h(22.0, albedo_high=0.14)
        assert d2 is not None
        assert d2 > d

        # None input
        assert client._diameter_from_h(None) is None


class TestNEOClientConstants:
    """Test physical constants and conversions."""

    def test_au_to_km(self):
        """1 AU should be ~149.6M km."""
        assert abs(NEOClient.AU_TO_KM - 149_597_870.7) < 1.0

    def test_au_to_lunar(self):
        """1 AU should be ~389 lunar distances."""
        assert 380 < NEOClient.AU_TO_LUNAR < 400


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
