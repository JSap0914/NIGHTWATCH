"""
NIGHTWATCH NEO Client Tests
Tests for near-Earth object close approach tracking.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOStats,
    CADClient,
    AU_KM,
    LD_KM,
    fetch_close_approaches_today,
    fetch_notable_approaches,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs):
        """Helper to create a CloseApproach with defaults."""
        defaults = {
            'designation': '2026 FS',
            'orbit_id': '1',
            'fullname': '(2026 FS)',
            'approach_date': datetime(2026, 3, 21, 9, 30),
            'distance_au': 0.003,
            'distance_ld': 0.003 * AU_KM / LD_KM,
            'velocity_km_s': 12.5,
            'velocity_km_h': 12.5 * 3600,
            'h_mag': 26.0,
            'diameter_min_m': 8.0,
            'diameter_max_m': 18.0,
            'orbit_class': 'Apollo',
        }
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_km(self):
        """Test AU to km conversion."""
        neo = self._make_approach(distance_au=0.01)
        expected = 0.01 * AU_KM
        assert abs(neo.distance_km - expected) < 1.0

    def test_distance_miles(self):
        """Test distance in miles."""
        neo = self._make_approach(distance_au=0.01)
        assert neo.distance_miles > 0
        assert neo.distance_miles < neo.distance_km

    def test_within_lunar_distance(self):
        """Test lunar distance comparison."""
        close_neo = self._make_approach(distance_ld=0.5)
        assert close_neo.is_within_lunar_distance

        far_neo = self._make_approach(distance_ld=5.0)
        assert not far_neo.is_within_lunar_distance

    def test_potentially_hazardous(self):
        """Test PHA criteria."""
        # Large and close = hazardous
        pha = self._make_approach(h_mag=20.0, distance_au=0.04)
        assert pha.is_potentially_hazardous

        # Small and close = not hazardous
        small = self._make_approach(h_mag=28.0, distance_au=0.01)
        assert not small.is_potentially_hazardous

        # Large but far = not hazardous
        far = self._make_approach(h_mag=20.0, distance_au=0.1)
        assert not far.is_potentially_hazardous

    def test_size_category_from_diameter(self):
        """Test size categorization from known diameter."""
        pebble = self._make_approach(diameter_min_m=0.3, diameter_max_m=0.8)
        assert pebble.size_category == "pebble"

        car = self._make_approach(diameter_min_m=2.0, diameter_max_m=5.0)
        assert car.size_category == "car-sized"

        bus = self._make_approach(diameter_min_m=10.0, diameter_max_m=30.0)
        assert bus.size_category == "bus-sized"

        building = self._make_approach(diameter_min_m=50.0, diameter_max_m=120.0)
        assert building.size_category == "building-sized"

    def test_size_category_from_h_mag(self):
        """Test size categorization from H magnitude (no diameter)."""
        # H=18 with albedo 0.14 ~ 0.9m (pebble/car-sized boundary)
        bright = self._make_approach(h_mag=18.0, diameter_min_m=None, diameter_max_m=None)
        cat = bright.size_category
        assert cat in ("pebble", "car-sized")

        # H=10, albedo 0.14 ~ 35m (bus-sized)
        very_bright = self._make_approach(h_mag=10.0, diameter_min_m=None, diameter_max_m=None)
        assert very_bright.size_category == "bus-sized"

        faint = self._make_approach(h_mag=30.0, diameter_min_m=None, diameter_max_m=None)
        # H=30 ~ <1m
        assert faint.size_category == "pebble"

    def test_size_category_unknown(self):
        """Test unknown size when no data."""
        unknown = self._make_approach(h_mag=None, diameter_min_m=None, diameter_max_m=None)
        assert unknown.size_category == "unknown"

    def test_approach_id(self):
        """Test unique ID generation."""
        neo = self._make_approach(
            designation='2026 FS',
            approach_date=datetime(2026, 3, 21)
        )
        assert neo.approach_id == "2026 FS_20260321"

    def test_summary(self):
        """Test human-readable summary."""
        neo = self._make_approach()
        summary = neo.summary
        assert "2026 FS" in summary
        assert "km/s" in summary

    def test_lexicon_str(self):
        """Test Lexicon prayer format."""
        neo = self._make_approach()
        lex = neo.lexicon_str
        assert "neo-approach:" in lex
        assert "2026 FS" in lex
        assert "LD" in lex


class TestCADClient:
    """Test NASA CAD API client."""

    def test_parse_datetime_formats(self):
        """Test parsing various datetime formats."""
        client = CADClient()

        # Standard CAD format
        dt = client._parse_datetime("2026-Mar-21 09:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 21

        # ISO format
        dt = client._parse_datetime("2026-03-21 09:30")
        assert dt.month == 3

        # Date only
        dt = client._parse_datetime("2026-Mar-21")
        assert dt.day == 21

    def test_parse_float(self):
        """Test float parsing with edge cases."""
        client = CADClient()

        assert client._parse_float("3.14") == 3.14
        assert client._parse_float("0.00123") == 0.00123
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("not_a_number") is None

    def test_diameter_to_meters(self):
        """Test diameter conversion from km to meters."""
        client = CADClient()

        # API returns km
        assert client._diameter_to_meters("0.01") == 10.0  # 10 meters
        assert client._diameter_to_meters("1.0") == 1000.0  # 1 km
        assert client._diameter_to_meters(None) is None

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = CADClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing a valid CAD API response."""
        client = CADClient()

        mock_response = {
            'signature': {'source': 'NASA/JPL SBDB', 'version': '1.5'},
            'count': '2',
            'fields': ['des', 'orbit_id', 'jd', 'cd', 'dist', 'dist_min',
                       'dist_max', 'v_rel', 'v_inf', 'h', 'diameter',
                       'diameter_sigma', 'fullname'],
            'data': [
                ['2026 FS', '1', '2460720.5', '2026-Mar-21 09:30',
                 '0.00334', '0.00330', '0.00338', '12.5', '12.1',
                 '26.0', '0.008', '0.002', '     (2026 FS)'],
                ['2026 FE2', '2', '2460719.5', '2026-Mar-20 14:00',
                 '0.00398', '0.00395', '0.00401', '8.3', '8.0',
                 '28.5', None, None, '     (2026 FE2)'],
            ]
        }

        approaches = client._parse_approaches(mock_response)
        assert len(approaches) == 2

        first = approaches[0]
        assert first.designation == '2026 FS'
        assert first.velocity_km_s == 12.5
        assert first.h_mag == 26.0

        second = approaches[1]
        assert second.designation == '2026 FE2'
        assert second.h_mag == 28.5

    def test_compute_stats(self):
        """Test stats computation."""
        client = CADClient()
        now = datetime.utcnow()

        approaches = [
            CloseApproach(
                designation='Close One', orbit_id='1', fullname='Close One',
                approach_date=now, distance_au=0.001,
                distance_ld=0.001 * AU_KM / LD_KM,
                velocity_km_s=15.0, velocity_km_h=54000,
                h_mag=26.0, diameter_min_m=5.0, diameter_max_m=12.0,
                orbit_class='Apollo'
            ),
            CloseApproach(
                designation='Far One', orbit_id='2', fullname='Far One',
                approach_date=now, distance_au=0.03,
                distance_ld=0.03 * AU_KM / LD_KM,
                velocity_km_s=20.0, velocity_km_h=72000,
                h_mag=22.0, diameter_min_m=100.0, diameter_max_m=200.0,
                orbit_class='Amor'
            ),
        ]

        stats = client.compute_stats(approaches, now, now + timedelta(days=1))

        assert stats.total_count == 2
        assert stats.closest_designation == 'Close One'
        assert stats.largest_designation == 'Far One'
        assert stats.largest_diameter_m == 200.0

    def test_compute_stats_empty(self):
        """Test stats with no approaches."""
        client = CADClient()
        now = datetime.utcnow()

        stats = client.compute_stats([], now, now + timedelta(days=1))
        assert stats.total_count == 0
        assert stats.closest_designation is None
        assert stats.within_lunar == 0


class TestNEOConstants:
    """Test astronomical constants."""

    def test_au_km(self):
        """Test AU to km constant is reasonable."""
        assert 149_000_000 < AU_KM < 150_000_000

    def test_ld_km(self):
        """Test lunar distance constant is reasonable."""
        assert 380_000 < LD_KM < 390_000


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
