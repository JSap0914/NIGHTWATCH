"""
NIGHTWATCH NEO Close Approach Client Tests
Tests for asteroid tracking and close approach data parsing.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    CNEOSCloseApproachClient,
    AU_KM,
    LUNAR_DISTANCE_KM,
    AU_TO_LD,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def _make_approach(self, **kwargs):
        """Helper to create CloseApproach with defaults."""
        defaults = {
            "designation": "2026 FS",
            "close_approach_date": datetime(2026, 3, 21, 14, 30),
            "distance_au": 0.0034,
            "distance_km": 0.0034 * AU_KM,
            "velocity_km_s": 9.6,
            "diameter_min_m": 10.0,
            "diameter_max_m": 22.0,
            "absolute_magnitude": 26.5,
        }
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_lunar(self):
        """Test lunar distance calculation."""
        # 1 LD = 384,400 km
        approach = self._make_approach(distance_km=LUNAR_DISTANCE_KM * 2.1)
        assert abs(approach.distance_lunar - 2.1) < 0.01

    def test_distance_str_closer_than_moon(self):
        """Test distance string for sub-lunar distances."""
        approach = self._make_approach(distance_km=LUNAR_DISTANCE_KM * 0.8)
        assert "closer than the Moon" in approach.distance_str

    def test_distance_str_close(self):
        """Test distance string for close approaches."""
        approach = self._make_approach(distance_km=LUNAR_DISTANCE_KM * 2.1)
        assert "2.1 LD" in approach.distance_str

    def test_distance_str_far(self):
        """Test distance string for distant approaches."""
        approach = self._make_approach(
            distance_au=0.1,
            distance_km=0.1 * AU_KM,
        )
        assert "AU" in approach.distance_str

    def test_diameter_str_small(self):
        """Test diameter string for small objects."""
        approach = self._make_approach(diameter_min_m=3.5, diameter_max_m=7.2)
        assert "3.5" in approach.diameter_str
        assert "7.2" in approach.diameter_str

    def test_diameter_str_large(self):
        """Test diameter string for larger objects."""
        approach = self._make_approach(diameter_min_m=140, diameter_max_m=310)
        assert "140" in approach.diameter_str
        assert "310" in approach.diameter_str

    def test_diameter_str_unknown(self):
        """Test diameter string when size unknown."""
        approach = self._make_approach(diameter_min_m=None, diameter_max_m=None)
        assert "unknown" in approach.diameter_str

    def test_velocity_km_h(self):
        """Test velocity conversion to km/h."""
        approach = self._make_approach(velocity_km_s=9.6)
        assert approach.velocity_km_h == 9.6 * 3600

    def test_is_potentially_hazardous_true(self):
        """Test PHA detection for large close object."""
        approach = self._make_approach(
            distance_au=0.03,
            diameter_max_m=200,
        )
        assert approach.is_potentially_hazardous

    def test_is_potentially_hazardous_false_too_small(self):
        """Test PHA detection for small close object."""
        approach = self._make_approach(
            distance_au=0.03,
            diameter_max_m=50,
        )
        assert not approach.is_potentially_hazardous

    def test_is_potentially_hazardous_false_too_far(self):
        """Test PHA detection for large distant object."""
        approach = self._make_approach(
            distance_au=0.1,
            diameter_max_m=200,
        )
        assert not approach.is_potentially_hazardous

    def test_threat_level_potentially_hazardous(self):
        """Test threat level for PHA."""
        approach = self._make_approach(distance_au=0.03, diameter_max_m=200)
        assert approach.threat_level == "POTENTIALLY HAZARDOUS"

    def test_threat_level_very_close(self):
        """Test threat level for sub-lunar distance."""
        approach = self._make_approach(
            distance_km=LUNAR_DISTANCE_KM * 0.8,
            distance_au=0.002,
            diameter_max_m=20,
        )
        assert approach.threat_level == "VERY CLOSE"

    def test_threat_level_close(self):
        """Test threat level for close approach."""
        approach = self._make_approach(
            distance_km=LUNAR_DISTANCE_KM * 3.0,
            distance_au=0.008,
            diameter_max_m=20,
        )
        assert approach.threat_level == "CLOSE"

    def test_threat_level_routine(self):
        """Test threat level for distant approach."""
        approach = self._make_approach(
            distance_km=LUNAR_DISTANCE_KM * 25,
            distance_au=0.065,
            diameter_max_m=20,
        )
        assert approach.threat_level == "ROUTINE"

    def test_to_lexicon(self):
        """Test Lexicon format output."""
        approach = self._make_approach()
        lexicon = approach.to_lexicon()

        assert "neo-approach: 2026 FS" in lexicon
        assert "varek:" in lexicon
        assert "distance:" in lexicon
        assert "velocity:" in lexicon
        assert "size:" in lexicon
        assert "threat:" in lexicon

    def test_coordinates_str(self):
        """Test coordinates string format."""
        approach = self._make_approach()
        assert "2026 FS" in approach.coordinates_str
        assert "LD" in approach.coordinates_str


class TestCNEOSCloseApproachClient:
    """Test CNEOS CAD API client."""

    def test_estimate_diameter_from_h(self):
        """Test H magnitude to diameter conversion."""
        # H=22 should give ~140m (PHA threshold)
        d_min, d_max = CNEOSCloseApproachClient._estimate_diameter_from_h(22.0)
        # With albedo range 0.05-0.25, should bracket ~140m
        assert d_min < 200  # High albedo = smaller
        assert d_max > 100  # Low albedo = larger

    def test_estimate_diameter_bright(self):
        """Test diameter for bright (large) asteroid."""
        d_min, d_max = CNEOSCloseApproachClient._estimate_diameter_from_h(15.0)
        # H=15 is a ~3km asteroid
        assert d_min > 1000  # At least 1 km
        assert d_max > d_min

    def test_estimate_diameter_faint(self):
        """Test diameter for faint (small) asteroid."""
        d_min, d_max = CNEOSCloseApproachClient._estimate_diameter_from_h(30.0)
        # H=30 is very small, <10m
        assert d_min < 10
        assert d_max < 50

    def test_parse_datetime_formats(self):
        """Test various date format parsing."""
        client = CNEOSCloseApproachClient()

        # Standard CNEOS format
        dt = client._parse_datetime("2026-Mar-21 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 21

        # ISO format
        dt = client._parse_datetime("2026-03-21 14:30")
        assert dt.month == 3

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_no_data(self):
        """Test parsing response with no data key."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({"count": 0})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing a valid API response."""
        client = CNEOSCloseApproachClient()

        mock_response = {
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "dist_min",
                       "dist_max", "v_rel", "v_inf", "t_sigma_f", "h"],
            "data": [
                ["2026 FS", "8", "2460725.104", "2026-Mar-21 14:30",
                 "0.00340", "0.00338", "0.00342", "9.6", "9.5", "< 00:01", "26.5"],
            ]
        }

        result = client._parse_approaches(mock_response)
        assert len(result) == 1
        assert result[0].designation == "2026 FS"
        assert abs(result[0].distance_au - 0.0034) < 0.0001
        assert abs(result[0].velocity_km_s - 9.6) < 0.1

    def test_get_field_safe(self):
        """Test safe field extraction."""
        client = CNEOSCloseApproachClient()
        row = ["a", "b", "c"]
        field_map = {"x": 0, "y": 1, "z": 2, "w": 5}

        assert client._get_field(row, field_map, "x") == "a"
        assert client._get_field(row, field_map, "y") == "b"
        assert client._get_field(row, field_map, "w") is None  # Out of bounds
        assert client._get_field(row, field_map, "missing", "default") == "default"


class TestConstants:
    """Test astronomical constants."""

    def test_au_km(self):
        """Test AU to km conversion constant."""
        assert abs(AU_KM - 149_597_870.7) < 1

    def test_lunar_distance(self):
        """Test lunar distance constant."""
        assert abs(LUNAR_DISTANCE_KM - 384_400) < 100

    def test_au_to_ld(self):
        """Test AU to LD conversion."""
        assert abs(AU_TO_LD - 389.17) < 1


class TestNEOIntegration:
    """Integration tests for NEO tracking flow."""

    def test_full_approach_assessment(self):
        """Test complete approach assessment from raw data to threat level."""
        # Simulate 2026 EG1 - bus-sized asteroid closer than the Moon
        approach = CloseApproach(
            designation="2026 EG1",
            close_approach_date=datetime(2026, 3, 12, 23, 27),
            distance_au=0.00133,  # ~0.8 LD
            distance_km=0.00133 * AU_KM,
            velocity_km_s=9.6,
            diameter_min_m=10,
            diameter_max_m=22,
            absolute_magnitude=27.0,
        )

        # Should be VERY CLOSE but not PHA (too small)
        assert approach.threat_level == "VERY CLOSE"
        assert not approach.is_potentially_hazardous
        assert approach.distance_lunar < 1.0
        assert "closer than the Moon" in approach.distance_str
        assert approach.velocity_km_h > 30000

    def test_pha_scenario(self):
        """Test potentially hazardous asteroid scenario."""
        approach = CloseApproach(
            designation="99942 Apophis",
            close_approach_date=datetime(2029, 4, 13, 21, 46),
            distance_au=0.000254,
            distance_km=0.000254 * AU_KM,
            velocity_km_s=7.42,
            diameter_min_m=310,
            diameter_max_m=340,
            absolute_magnitude=19.7,
        )

        assert approach.is_potentially_hazardous
        assert approach.threat_level == "POTENTIALLY HAZARDOUS"
        assert approach.distance_lunar < 0.1

    def test_lexicon_output_structure(self):
        """Test that Lexicon output has required structure."""
        approach = CloseApproach(
            designation="2026 FS",
            close_approach_date=datetime(2026, 3, 21),
            distance_au=0.0034,
            distance_km=0.0034 * AU_KM,
            velocity_km_s=9.6,
            diameter_min_m=10,
            diameter_max_m=22,
            absolute_magnitude=26.5,
        )

        lexicon = approach.to_lexicon()
        lines = lexicon.split("\n")

        # Must have the key Lexicon fields
        assert any("neo-approach:" in line for line in lines)
        assert any("varek:" in line for line in lines)
        assert any("distance:" in line for line in lines)
        assert any("velocity:" in line for line in lines)
        assert any("threat:" in line for line in lines)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
