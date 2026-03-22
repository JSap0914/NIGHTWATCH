"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.

Tests the NASA SBDB CAD API client for near-Earth object tracking.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
import json

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOClient,
    LUNAR_DISTANCE_AU,
    fetch_upcoming_approaches,
    fetch_todays_approaches,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def _make_approach(self, **overrides) -> CloseApproach:
        """Helper to create a CloseApproach with sensible defaults."""
        defaults = {
            'designation': '2024 YR4',
            'fullname': '(2024 YR4)',
            'close_approach_date': datetime(2026, 3, 22, 14, 30),
            'distance_au': 0.01,
            'distance_lunar': 0.01 / LUNAR_DISTANCE_AU,
            'distance_km': 0.01 * 149_597_870.7,
            'velocity_km_s': 15.0,
            'velocity_km_h': 15.0 * 3600,
            'h_magnitude': 26.0,
            'diameter_min_m': 10.0,
            'diameter_max_m': 25.0,
            'orbit_id': '42',
        }
        defaults.update(overrides)
        return CloseApproach(**defaults)

    def test_is_potentially_hazardous_true(self):
        """PHA: close approach < 0.05 AU with H < 22."""
        approach = self._make_approach(distance_au=0.04, h_magnitude=20.0)
        assert approach.is_potentially_hazardous

    def test_is_potentially_hazardous_false_far(self):
        """Not PHA: too far away."""
        approach = self._make_approach(distance_au=0.06, h_magnitude=20.0)
        assert not approach.is_potentially_hazardous

    def test_is_potentially_hazardous_false_dim(self):
        """Not PHA: H magnitude too high (small object)."""
        approach = self._make_approach(distance_au=0.04, h_magnitude=25.0)
        assert not approach.is_potentially_hazardous

    def test_risk_level_extreme(self):
        """Extreme risk: closer than the Moon."""
        approach = self._make_approach(distance_lunar=0.5)
        assert approach.risk_level == "extreme"

    def test_risk_level_high(self):
        """High risk: within 5 lunar distances."""
        approach = self._make_approach(distance_lunar=3.0)
        assert approach.risk_level == "high"

    def test_risk_level_moderate(self):
        """Moderate risk: within 20 lunar distances."""
        approach = self._make_approach(distance_lunar=15.0)
        assert approach.risk_level == "moderate"

    def test_risk_level_low(self):
        """Low risk: within 50 lunar distances."""
        approach = self._make_approach(distance_lunar=30.0)
        assert approach.risk_level == "low"

    def test_risk_level_nominal(self):
        """Nominal: beyond 50 lunar distances."""
        approach = self._make_approach(distance_lunar=60.0)
        assert approach.risk_level == "nominal"

    def test_size_class_pebble(self):
        approach = self._make_approach(diameter_max_m=0.5)
        assert approach.size_class == "pebble"

    def test_size_class_boulder(self):
        approach = self._make_approach(diameter_max_m=5.0)
        assert approach.size_class == "boulder"

    def test_size_class_house(self):
        approach = self._make_approach(diameter_max_m=30.0)
        assert approach.size_class == "house-sized"

    def test_size_class_stadium(self):
        approach = self._make_approach(diameter_max_m=100.0)
        assert approach.size_class == "stadium-sized"

    def test_size_class_skyscraper(self):
        approach = self._make_approach(diameter_max_m=300.0)
        assert approach.size_class == "skyscraper-sized"

    def test_size_class_mountain(self):
        approach = self._make_approach(diameter_max_m=800.0)
        assert approach.size_class == "mountain-sized"

    def test_size_class_extinction(self):
        approach = self._make_approach(diameter_max_m=2000.0)
        assert approach.size_class == "extinction-class"

    def test_size_class_unknown(self):
        approach = self._make_approach(diameter_max_m=None)
        assert approach.size_class == "unknown-size"

    def test_approach_id(self):
        """Test unique ID generation."""
        approach = self._make_approach(
            designation="2024 YR4",
            close_approach_date=datetime(2026, 3, 22, 14, 30)
        )
        assert approach.approach_id == "neo_20260322_2024_YR4"

    def test_summary(self):
        """Test human-readable summary."""
        approach = self._make_approach(
            fullname="(2024 YR4)",
            distance_lunar=3.5,
            distance_km=1_345_000,
            velocity_km_s=12.5,
            diameter_max_m=25.0,
        )
        summary = approach.summary
        assert "(2024 YR4)" in summary
        assert "3.5 LD" in summary
        assert "12.5 km/s" in summary
        assert "house-sized" in summary

    def test_to_prayer_string(self):
        """Test Lexicon prayer output."""
        approach = self._make_approach(
            designation="2024 YR4",
            distance_lunar=3.5,
            velocity_km_s=12.5,
        )
        prayer = approach.to_prayer_string()
        assert "neo-approach:" in prayer
        assert "2024 YR4" in prayer
        assert "varek:" in prayer
        assert "distance:" in prayer
        assert "velocity:" in prayer
        assert "risk:" in prayer


class TestNEOClientParsing:
    """Test NEO client API response parsing (no network calls)."""

    def _make_client(self) -> NEOClient:
        return NEOClient(session=MagicMock())

    def test_parse_approaches_basic(self):
        """Test parsing a basic CAD API response."""
        client = self._make_client()

        data = {
            'signature': {'source': 'NASA/JPL SBDB Close Approach Data API'},
            'count': '2',
            'fields': ['des', 'orbit_id', 'jd', 'cd', 'dist', 'dist_min',
                       'dist_max', 'v_rel', 'v_inf', 'h', 'fullname',
                       'diameter', 'diameter_min', 'diameter_max'],
            'data': [
                ['2024 YR4', '42', '2460726.104', '2026-Mar-22 14:30',
                 '0.00234', '0.00230', '0.00238', '12.5', '11.8', '26.3',
                 '(2024 YR4)', '0.018', '0.010', '0.025'],
                ['2020 XY', '15', '2460727.500', '2026-Mar-23 00:00',
                 '0.01500', '0.01400', '0.01600', '8.2', '7.5', '22.1',
                 '(2020 XY)', '0.150', '0.080', '0.200'],
            ]
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 2

        first = approaches[0]
        assert first.designation == '2024 YR4'
        assert first.fullname == '(2024 YR4)'
        assert abs(first.distance_au - 0.00234) < 0.0001
        assert abs(first.velocity_km_s - 12.5) < 0.1
        assert abs(first.h_magnitude - 26.3) < 0.1
        # Diameter should be converted from km to meters
        assert abs(first.diameter_min_m - 10.0) < 0.1
        assert abs(first.diameter_max_m - 25.0) < 0.1

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = self._make_client()
        data = {'count': '0', 'fields': ['des'], 'data': []}
        approaches = client._parse_approaches(data)
        assert approaches == []

    def test_parse_approaches_missing_fields(self):
        """Test parsing response with missing optional fields."""
        client = self._make_client()
        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['2024 AB', '2026-Mar-22 10:00', '0.05', '20.0'],
            ]
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) == 1
        assert approaches[0].designation == '2024 AB'
        assert approaches[0].h_magnitude is None
        assert approaches[0].diameter_max_m is None

    def test_parse_approaches_bad_data(self):
        """Test graceful handling of malformed rows."""
        client = self._make_client()
        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['Good', '2026-Mar-22 10:00', '0.05', '20.0'],
                [],  # Empty row - should be skipped
                ['Bad', 'invalid-date', 'not-a-number', 'xyz'],  # Bad data
            ]
        }
        approaches = client._parse_approaches(data)
        # Should get at least the first good one
        assert len(approaches) >= 1
        assert approaches[0].designation == 'Good'

    def test_parse_approaches_no_data_key(self):
        """Test handling response with no data key."""
        client = self._make_client()
        data = {'error': 'no data'}
        approaches = client._parse_approaches(data)
        assert approaches == []

    def test_parse_datetime_formats(self):
        """Test parsing various date formats."""
        client = self._make_client()

        # Standard CAD format
        dt = client._parse_datetime('2026-Mar-22 14:30')
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22
        assert dt.hour == 14

        # ISO-like format
        dt = client._parse_datetime('2026-03-22 14:30')
        assert dt.month == 3

        # Date only
        dt = client._parse_datetime('2026-Mar-22')
        assert dt.day == 22

    def test_parse_float_values(self):
        """Test float parsing edge cases."""
        client = self._make_client()

        assert client._parse_float('3.14') == pytest.approx(3.14)
        assert client._parse_float(None) is None
        assert client._parse_float('') is None
        assert client._parse_float('None') is None
        assert client._parse_float('not-a-number') is None


class TestNEOClientDistanceCalculations:
    """Test that distance conversions are accurate."""

    def test_lunar_distance_conversion(self):
        """Verify AU to lunar distance conversion."""
        # 1 AU should be approximately 389 lunar distances
        assert 1.0 / LUNAR_DISTANCE_AU == pytest.approx(389.1, rel=0.01)

    def test_distance_consistency(self):
        """Verify distance fields are internally consistent."""
        client = NEOClient(session=MagicMock())
        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['Test', '2026-Mar-22 10:00', '0.00257', '15.0'],
            ]
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) == 1
        a = approaches[0]

        # 0.00257 AU is approximately 1 lunar distance
        assert a.distance_lunar == pytest.approx(1.0, rel=0.01)

        # Distance in km should be consistent
        expected_km = 0.00257 * 149_597_870.7
        assert a.distance_km == pytest.approx(expected_km, rel=0.001)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
