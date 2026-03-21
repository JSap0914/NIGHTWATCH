"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.

Tests for the NASA SSD Close Approach Data API client.
"""

import pytest
import math
from datetime import datetime

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOClient,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def test_distance_lunar(self):
        """Test lunar distance calculation."""
        approach = CloseApproach(
            designation="2026 FS",
            orbit_id="1",
            close_approach_date=datetime(2026, 3, 21),
            distance_au=0.00257,  # ~1 lunar distance
            distance_miles=238900,
            velocity_km_s=10.0,
            velocity_km_h=36000,
            diameter_min_m=5.0,
            diameter_max_m=12.0,
            absolute_magnitude_h=26.0,
        )
        assert abs(approach.distance_lunar - 1.0) < 0.01

    def test_closer_than_moon(self):
        """Test Moon distance comparison."""
        close = CloseApproach(
            designation="2026 EG1",
            orbit_id="1",
            close_approach_date=datetime(2026, 3, 12),
            distance_au=0.00213,  # ~198,000 miles, closer than Moon
            distance_miles=198000,
            velocity_km_s=15.0,
            velocity_km_h=54000,
            diameter_min_m=8.0,
            diameter_max_m=12.0,
            absolute_magnitude_h=27.0,
        )
        assert close.is_closer_than_moon

        far = CloseApproach(
            designation="2026 FS",
            orbit_id="1",
            close_approach_date=datetime(2026, 3, 21),
            distance_au=0.0054,
            distance_miles=503000,
            velocity_km_s=10.0,
            velocity_km_h=36000,
            diameter_min_m=None,
            diameter_max_m=None,
            absolute_magnitude_h=None,
        )
        assert not far.is_closer_than_moon

    def test_size_descriptions(self):
        """Test human-readable size descriptions."""
        tests = [
            (None, "size unknown"),
            (0.5, "50 cm"),
            (3.0, "3.0 m (car-sized)"),
            (15.0, "15 m (bus-sized)"),
            (30.0, "30 m (house-sized)"),
            (100.0, "100 m (stadium-sized)"),
            (300.0, "300 m (skyscraper-sized)"),
            (800.0, "800 m (0.8 km)"),
            (2000.0, "2.0 km (city-killer)"),
        ]

        for diameter, expected in tests:
            approach = CloseApproach(
                designation="test",
                orbit_id=None,
                close_approach_date=datetime(2026, 1, 1),
                distance_au=0.01,
                distance_miles=929558,
                velocity_km_s=10,
                velocity_km_h=36000,
                diameter_min_m=diameter,
                diameter_max_m=diameter,
                absolute_magnitude_h=None,
            )
            assert approach.size_description == expected, \
                f"For {diameter}m expected '{expected}' got '{approach.size_description}'"

    def test_threat_level(self):
        """Test threat level assessment."""
        # Safe - far away, small
        safe = CloseApproach(
            designation="safe",
            orbit_id=None,
            close_approach_date=datetime(2026, 1, 1),
            distance_au=0.05,
            distance_miles=4647790,
            velocity_km_s=10,
            velocity_km_h=36000,
            diameter_min_m=5,
            diameter_max_m=10,
            absolute_magnitude_h=28,
        )
        assert safe.threat_level == "safe"

        # Notable - close and medium sized
        notable = CloseApproach(
            designation="notable",
            orbit_id=None,
            close_approach_date=datetime(2026, 1, 1),
            distance_au=0.002,  # ~0.78 LD
            distance_miles=185911,
            velocity_km_s=20,
            velocity_km_h=72000,
            diameter_min_m=30,
            diameter_max_m=60,
            absolute_magnitude_h=24,
        )
        assert notable.threat_level == "notable"

    def test_approach_id(self):
        """Test unique approach ID generation."""
        approach = CloseApproach(
            designation="2026 FS",
            orbit_id="1",
            close_approach_date=datetime(2026, 3, 21),
            distance_au=0.005,
            distance_miles=464779,
            velocity_km_s=10,
            velocity_km_h=36000,
            diameter_min_m=None,
            diameter_max_m=None,
            absolute_magnitude_h=None,
        )
        assert approach.approach_id == "neo_20260321_2026_FS"

    def test_coordinates_str(self):
        """Test display string formatting."""
        approach = CloseApproach(
            designation="2026 FS",
            orbit_id="1",
            close_approach_date=datetime(2026, 3, 21),
            distance_au=0.0054,
            distance_miles=503000,
            velocity_km_s=10,
            velocity_km_h=36000,
            diameter_min_m=None,
            diameter_max_m=None,
            absolute_magnitude_h=None,
        )
        assert "2026 FS" in approach.coordinates_str
        assert "LD" in approach.coordinates_str
        assert "AU" in approach.coordinates_str


class TestNEOClientParsing:
    """Test NEO client response parsing."""

    def test_parse_empty_response(self):
        """Test handling of empty API response."""
        client = NEOClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_no_data_key(self):
        """Test handling of response missing data key."""
        client = NEOClient()
        result = client._parse_approaches({'count': 0})
        assert result == []

    def test_parse_valid_response(self):
        """Test parsing a realistic API response."""
        client = NEOClient()

        mock_response = {
            'signature': {'version': '1.5', 'source': 'NASA/JPL'},
            'count': '2',
            'fields': ['des', 'orbit_id', 'cd', 'dist', 'v_rel', 'h'],
            'data': [
                ['2026 FS', '5', '2026-Mar-21 14:30', '0.00540', '12.5', '26.1'],
                ['2026 EG1', '3', '2026-Mar-12 08:15', '0.00213', '18.2', '27.5'],
            ]
        }

        approaches = client._parse_approaches(mock_response)
        assert len(approaches) == 2

        # First approach
        assert approaches[0].designation == "2026 FS"
        assert approaches[0].distance_au == 0.00540
        assert approaches[0].velocity_km_s == 12.5
        assert approaches[0].absolute_magnitude_h == 26.1

        # Second approach (closer)
        assert approaches[1].designation == "2026 EG1"
        assert approaches[1].is_closer_than_moon

    def test_diameter_estimation_from_h(self):
        """Test diameter estimation from absolute magnitude."""
        client = NEOClient()

        # H=22 should be roughly 100-200m
        d_min, d_max = client._estimate_diameter_from_h(22.0)
        assert d_min > 50
        assert d_max < 500

        # H=30 should be small (meters)
        d_min, d_max = client._estimate_diameter_from_h(30.0)
        assert d_min < 10
        assert d_max < 50

        # Brighter H = larger object
        d1_min, d1_max = client._estimate_diameter_from_h(20.0)
        d2_min, d2_max = client._estimate_diameter_from_h(25.0)
        assert d1_max > d2_max  # H=20 is bigger than H=25

    def test_parse_datetime_formats(self):
        """Test various date format parsing."""
        client = NEOClient()

        dt = client._parse_datetime("2026-Mar-21 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 21

        dt = client._parse_datetime("2026-03-21 14:30")
        assert dt.month == 3

        dt = client._parse_datetime("2026-03-21")
        assert dt.day == 21

    def test_parse_float_edge_cases(self):
        """Test float parsing with edge cases."""
        client = NEOClient()

        assert client._parse_float(None) is None
        assert client._parse_float('') is None
        assert client._parse_float('N/A') is None
        assert client._parse_float('12.5') == 12.5
        assert client._parse_float(0) == 0.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
