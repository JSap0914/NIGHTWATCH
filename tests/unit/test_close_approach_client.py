"""
NIGHTWATCH Close Approach Client Tests
presa-nightwatch. velmu-test.

Tests the JPL CAD API client, CloseApproach data model,
diameter estimation, and threat classification.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.close_approach_client import (
    CloseApproach,
    CADClient,
    estimate_diameter_from_h,
    AU_KM,
    LD_KM,
    fetch_todays_approaches,
    fetch_notable_approaches,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def _make_approach(self, **kwargs):
        """Helper to create CloseApproach with sensible defaults."""
        defaults = dict(
            designation="2024 AA1",
            orbit_id="42",
            jd_close=2460400.5,
            close_approach_date=datetime(2026, 3, 22, 12, 0),
            dist_au=0.002,
            dist_min_au=0.0019,
            dist_max_au=0.0021,
            velocity_km_s=12.5,
            velocity_inf_km_s=10.0,
            absolute_magnitude=26.0,
            estimated_diameter_m=20.0,
            body="Earth",
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_dist_km(self):
        """Test AU to km conversion."""
        ca = self._make_approach(dist_au=1.0)
        assert abs(ca.dist_km - AU_KM) < 1.0

    def test_dist_lunar(self):
        """Test lunar distance calculation."""
        # 1 LD = 384,400 km = ~0.00257 AU
        dist_au = LD_KM / AU_KM  # Exactly 1 LD
        ca = self._make_approach(dist_au=dist_au)
        assert abs(ca.dist_lunar - 1.0) < 0.001

    def test_is_close_within_moon(self):
        """Test is_close when closer than the Moon."""
        dist_au = 0.4 * LD_KM / AU_KM  # 0.4 LD — well within Moon distance
        ca = self._make_approach(dist_au=dist_au)
        assert ca.is_close
        assert ca.is_very_close

    def test_is_close_beyond_moon(self):
        """Test is_close when farther than the Moon."""
        dist_au = 2.0 * LD_KM / AU_KM  # 2 LD
        ca = self._make_approach(dist_au=dist_au)
        assert not ca.is_close
        assert not ca.is_very_close

    def test_size_categories(self):
        """Test size classification."""
        assert self._make_approach(estimated_diameter_m=0.5).size_category == "pebble"
        assert self._make_approach(estimated_diameter_m=5.0).size_category == "boulder"
        assert self._make_approach(estimated_diameter_m=30.0).size_category == "house-size"
        assert self._make_approach(estimated_diameter_m=100.0).size_category == "large (potentially hazardous threshold)"
        assert self._make_approach(estimated_diameter_m=500.0).size_category == "very-large"
        assert self._make_approach(estimated_diameter_m=2000.0).size_category == "extinction-class"
        assert self._make_approach(estimated_diameter_m=None).size_category == "unknown-size"

    def test_threat_level_alert(self):
        """Test alert-level threat detection for large close objects."""
        # Large object (140m+) within 5 LD
        dist_au = 3.0 * LD_KM / AU_KM
        ca = self._make_approach(estimated_diameter_m=200.0, dist_au=dist_au)
        assert ca.threat_level == "alert"

    def test_threat_level_watch(self):
        """Test watch-level for small object within 1 LD."""
        dist_au = 0.8 * LD_KM / AU_KM
        ca = self._make_approach(estimated_diameter_m=15.0, dist_au=dist_au)
        assert ca.threat_level == "watch"

    def test_threat_level_info(self):
        """Test info-level for distant small object."""
        dist_au = 10.0 * LD_KM / AU_KM
        ca = self._make_approach(estimated_diameter_m=5.0, dist_au=dist_au)
        assert ca.threat_level == "info"

    def test_threat_level_unknown_size_close(self):
        """Test watch-level for unknown-size object within 1 LD."""
        dist_au = 0.5 * LD_KM / AU_KM
        ca = self._make_approach(estimated_diameter_m=None, dist_au=dist_au)
        assert ca.threat_level == "watch"

    def test_approach_summary(self):
        """Test one-line summary format."""
        ca = self._make_approach()
        summary = ca.approach_summary
        assert "2024 AA1" in summary
        assert "LD" in summary
        assert "km/s" in summary
        assert "20m" in summary

    def test_coordinates_str(self):
        """Test coordinate string format."""
        ca = self._make_approach()
        assert "lunar-distances" in ca.coordinates_str


class TestEstimateDiameter:
    """Test asteroid diameter estimation from absolute magnitude."""

    def test_known_h_values(self):
        """Test diameter estimation against known reference values."""
        # H=22 with albedo 0.14 should give ~140m (PHA threshold)
        d = estimate_diameter_from_h(22.0, albedo=0.14)
        assert 100 < d < 200  # Approximately 140m

        # H=26 should give ~20m (Chelyabinsk-class)
        d = estimate_diameter_from_h(26.0, albedo=0.14)
        assert 10 < d < 40

        # H=17 should give ~1-2km (civilization threat)
        d = estimate_diameter_from_h(17.0, albedo=0.14)
        assert 800 < d < 3000

    def test_brighter_means_larger(self):
        """Test that lower H magnitude means larger diameter."""
        d_bright = estimate_diameter_from_h(20.0)
        d_faint = estimate_diameter_from_h(30.0)
        assert d_bright > d_faint

    def test_higher_albedo_means_smaller(self):
        """Test that higher albedo means smaller estimated diameter."""
        d_dark = estimate_diameter_from_h(22.0, albedo=0.05)
        d_bright = estimate_diameter_from_h(22.0, albedo=0.30)
        assert d_dark > d_bright


class TestCADClientParser:
    """Test the CAD API response parser."""

    def test_parse_standard_response(self):
        """Test parsing a standard CAD API response."""
        client = CADClient.__new__(CADClient)
        client._session = None
        client._owns_session = True

        # Simulate API response format
        data = {
            'signature': {'source': 'NASA/JPL SBDB Close Approach Data API', 'version': '1.5'},
            'count': '2',
            'fields': ['des', 'orbit_id', 'jd', 'cd', 'dist', 'dist_min', 'dist_max',
                       'v_rel', 'v_inf', 'h', 'body'],
            'data': [
                ['2024 AA1', '42', '2460400.5', '2026-Mar-22 12:00',
                 '0.00200', '0.00190', '0.00210', '12.5', '10.0', '26.0', 'Earth'],
                ['2025 XY9', '15', '2460401.2', '2026-Mar-23 04:48',
                 '0.01500', '0.01400', '0.01600', '18.3', '15.2', '22.5', 'Earth'],
            ]
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 2

        # First approach
        ca1 = approaches[0]
        assert ca1.designation == "2024 AA1"
        assert ca1.orbit_id == "42"
        assert abs(ca1.dist_au - 0.002) < 0.0001
        assert ca1.velocity_km_s == 12.5
        assert ca1.absolute_magnitude == 26.0
        assert ca1.estimated_diameter_m is not None
        assert ca1.body == "Earth"

        # Second approach
        ca2 = approaches[1]
        assert ca2.designation == "2025 XY9"
        assert abs(ca2.dist_au - 0.015) < 0.0001

    def test_parse_empty_response(self):
        """Test parsing response with no data."""
        client = CADClient.__new__(CADClient)
        data = {'count': '0', 'fields': ['des', 'dist'], 'data': []}
        approaches = client._parse_approaches(data)
        assert approaches == []

    def test_parse_missing_fields(self):
        """Test parsing response with missing optional fields."""
        client = CADClient.__new__(CADClient)
        data = {
            'fields': ['des', 'cd', 'dist'],
            'data': [
                ['2024 BB2', '2026-Mar-22 08:00', '0.03'],
            ]
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) == 1
        assert approaches[0].designation == "2024 BB2"
        assert approaches[0].velocity_km_s is None
        assert approaches[0].absolute_magnitude is None

    def test_parse_malformed_row(self):
        """Test graceful handling of malformed data rows."""
        client = CADClient.__new__(CADClient)
        data = {
            'fields': ['des', 'cd', 'dist'],
            'data': [
                ['good', '2026-Mar-22 08:00', '0.03'],
                [],  # Empty row
                ['also-good', '2026-Mar-23', '0.01'],
            ]
        }
        approaches = client._parse_approaches(data)
        # Should parse the good rows and skip the bad one
        assert len(approaches) >= 1

    def test_parse_unexpected_format(self):
        """Test handling of unexpected response format."""
        client = CADClient.__new__(CADClient)
        data = {'error': 'something went wrong'}
        approaches = client._parse_approaches(data)
        assert approaches == []


class TestCADClientDateParser:
    """Test the CAD date parser specifically."""

    def test_parse_jpl_format(self):
        """Test JPL's month-abbreviation format."""
        client = CADClient.__new__(CADClient)
        dt = client._parse_datetime("2026-Mar-22 09:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22
        assert dt.hour == 9
        assert dt.minute == 30

    def test_parse_iso_format(self):
        """Test standard ISO-like format."""
        client = CADClient.__new__(CADClient)
        dt = client._parse_datetime("2026-03-22 09:30")
        assert dt.year == 2026
        assert dt.month == 3

    def test_parse_date_only(self):
        """Test date-only format."""
        client = CADClient.__new__(CADClient)
        dt = client._parse_datetime("2026-Mar-22")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22

    def test_parse_float(self):
        """Test float parsing edge cases."""
        client = CADClient.__new__(CADClient)
        assert client._parse_float("1.23") == 1.23
        assert client._parse_float("0") == 0.0
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("None") is None
        assert client._parse_float("not-a-number") is None


class TestCNEOSParserFix:
    """Test the fixed CNEOS parser that handles lat-dir/lon-dir fields."""

    def test_parse_with_direction_fields(self):
        """Test parsing CNEOS response with lat-dir and lon-dir fields."""
        client = CNEOSClient.__new__(CNEOSClient)
        client._session = None
        client._owns_session = True

        # Real CNEOS API format with direction fields
        data = {
            'fields': ['date', 'energy', 'impact-e', 'lat', 'lat-dir',
                       'lon', 'lon-dir', 'alt', 'vel'],
            'data': [
                ['2026-03-20 14:30:00', '0.5', '0.01',
                 '39.5', 'N', '117.0', 'W', '25.0', '18.0'],
                ['2026-03-19 03:15:00', '0.2', '0.005',
                 '33.5', 'S', '151.2', 'E', '40.0', '22.0'],
            ]
        }

        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 2

        # First fireball: Northern hemisphere, Western hemisphere
        fb1 = fireballs[0]
        assert fb1.latitude == 39.5  # N is positive
        assert fb1.longitude == -117.0  # W is negative

        # Second fireball: Southern hemisphere, Eastern hemisphere
        fb2 = fireballs[1]
        assert fb2.latitude == -33.5  # S is negative
        assert fb2.longitude == 151.2  # E is positive

    def test_parse_without_direction_fields(self):
        """Test parsing when direction fields are missing (old format)."""
        client = CNEOSClient.__new__(CNEOSClient)
        client._session = None
        client._owns_session = True

        # Format without direction fields (raw signed values)
        data = {
            'fields': ['date', 'lat', 'lon', 'alt', 'vel', 'energy', 'impact-e'],
            'data': [
                ['2026-03-20 14:30:00', '39.5', '-117.0', '25.0', '18.0', '0.5', '0.01'],
            ]
        }

        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude == 39.5
        assert fireballs[0].longitude == -117.0

    def test_parse_missing_coordinates(self):
        """Test parsing fireballs with no coordinate data."""
        client = CNEOSClient.__new__(CNEOSClient)
        client._session = None
        client._owns_session = True

        data = {
            'fields': ['date', 'energy', 'impact-e'],
            'data': [
                ['2026-03-20 14:30:00', '0.5', '0.01'],
            ]
        }

        fireballs = client._parse_fireballs(data)
        assert len(fireballs) == 1
        assert fireballs[0].latitude is None
        assert fireballs[0].longitude is None


# Need to import CNEOSClient for the parser fix tests
from services.meteor_tracking.fireball_client import CNEOSClient


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
