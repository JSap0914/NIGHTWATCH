"""
NIGHTWATCH NEO Close Approach Client Tests
Tests for NASA SBDB CAD API integration and hourly scanning.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOCloseApproachClient,
    estimate_diameter_from_h,
    fetch_upcoming_neo,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def _make_approach(self, **overrides):
        """Helper to create a CloseApproach with defaults."""
        defaults = {
            'designation': '2024 YR4',
            'orbit_id': '42',
            'jd_close': 2460800.5,
            'close_date': datetime(2026, 3, 25, 14, 30),
            'dist_au': 0.002,  # ~0.78 LD
            'dist_min_au': 0.0018,
            'dist_max_au': 0.0022,
            'v_rel_km_s': 15.0,
            'v_inf_km_s': 14.5,
            'h_mag': 26.0,
            'diameter_est_m': 20.0,
            'fullname': '(2024 YR4)',
        }
        defaults.update(overrides)
        return CloseApproach(**defaults)

    def test_dist_km(self):
        """Test AU to km conversion."""
        approach = self._make_approach(dist_au=1.0)
        assert abs(approach.dist_km - 149_597_870.7) < 1.0

    def test_dist_lunar(self):
        """Test AU to lunar distance conversion."""
        approach = self._make_approach(dist_au=0.00257)  # ~1 LD
        assert abs(approach.dist_lunar - 1.0) < 0.05

    def test_is_very_close(self):
        """Test very close approach detection (< 1 LD)."""
        close = self._make_approach(dist_au=0.001)  # ~0.39 LD
        assert close.is_very_close

        far = self._make_approach(dist_au=0.01)  # ~3.9 LD
        assert not far.is_very_close

    def test_is_notable(self):
        """Test notable approach detection (< 10 LD or fast)."""
        notable_close = self._make_approach(dist_au=0.02)  # ~7.8 LD
        assert notable_close.is_notable

        notable_fast = self._make_approach(dist_au=0.1, v_rel_km_s=35.0)
        assert notable_fast.is_notable

        not_notable = self._make_approach(dist_au=0.1, v_rel_km_s=10.0)
        assert not not_notable.is_notable

    def test_threat_score(self):
        """Test threat score calculation."""
        # Very close, fast, large = high score
        dangerous = self._make_approach(
            dist_au=0.001, v_rel_km_s=40.0, diameter_est_m=80.0
        )
        assert dangerous.threat_score > 0.5

        # Far, slow, small = low score
        benign = self._make_approach(
            dist_au=0.1, v_rel_km_s=5.0, diameter_est_m=1.0
        )
        assert benign.threat_score < 0.2

    def test_threat_score_ordering(self):
        """Test that closer approaches have higher threat scores."""
        close = self._make_approach(dist_au=0.001)
        far = self._make_approach(dist_au=0.02)
        assert close.threat_score > far.threat_score

    def test_size_class_pebble(self):
        """Test size classification for small objects."""
        approach = self._make_approach(diameter_est_m=0.5)
        assert approach.size_class == "pebble"

    def test_size_class_boulder(self):
        approach = self._make_approach(diameter_est_m=5.0)
        assert approach.size_class == "boulder"

    def test_size_class_house(self):
        approach = self._make_approach(diameter_est_m=30.0)
        assert approach.size_class == "house-sized"

    def test_size_class_stadium(self):
        approach = self._make_approach(diameter_est_m=100.0)
        assert approach.size_class == "stadium-sized"

    def test_size_class_city(self):
        approach = self._make_approach(diameter_est_m=500.0)
        assert approach.size_class == "city-threat"

    def test_size_class_extinction(self):
        approach = self._make_approach(diameter_est_m=5000.0)
        assert approach.size_class == "extinction-class"

    def test_size_class_unknown(self):
        approach = self._make_approach(diameter_est_m=None)
        assert approach.size_class == "unknown-size"

    def test_coordinates_str(self):
        """Test string formatting."""
        approach = self._make_approach()
        s = approach.coordinates_str
        assert "2024 YR4" in s
        assert "LD" in s
        assert "km/s" in s

    def test_to_lexicon(self):
        """Test Lexicon prayer formatting."""
        approach = self._make_approach()
        lex = approach.to_lexicon()

        assert "neo-approach: 2024 YR4" in lex
        assert "close-date:" in lex
        assert "dist-lunar:" in lex
        assert "velocity:" in lex
        assert "size-class:" in lex

    def test_to_lexicon_very_close_alert(self):
        """Test that very close approaches show ALERT in lexicon."""
        approach = self._make_approach(dist_au=0.001)
        lex = approach.to_lexicon()
        assert "ALERT: within-lunar-distance" in lex

    def test_to_lexicon_no_alert_when_far(self):
        """Test no ALERT for distant approaches."""
        approach = self._make_approach(dist_au=0.01)
        lex = approach.to_lexicon()
        assert "ALERT" not in lex


class TestEstimateDiameter:
    """Test diameter estimation from absolute magnitude."""

    def test_bright_object_is_large(self):
        """Bright H magnitude means large diameter."""
        # H=15 is roughly ~1-2 km
        d = estimate_diameter_from_h(15.0)
        assert d > 1000  # > 1km in meters

    def test_dim_object_is_small(self):
        """Dim H magnitude means small diameter."""
        # H=30 is roughly ~1-5 meters
        d = estimate_diameter_from_h(30.0)
        assert d < 20  # < 20 meters

    def test_known_reference_value(self):
        """Test against known reference: H=22 ~ 100-200m diameter."""
        d = estimate_diameter_from_h(22.0, albedo=0.14)
        assert 50 < d < 500  # Should be in this range

    def test_albedo_affects_size(self):
        """Higher albedo = smaller estimated diameter for same H."""
        d_low_albedo = estimate_diameter_from_h(22.0, albedo=0.05)
        d_high_albedo = estimate_diameter_from_h(22.0, albedo=0.25)
        assert d_low_albedo > d_high_albedo


class TestNEOCloseApproachClient:
    """Test the NEO API client with mocked responses."""

    def _make_mock_response(self):
        """Create a mock API response matching SBDB CAD format."""
        return {
            'signature': {'source': 'NASA/JPL', 'version': '1.5'},
            'count': '3',
            'fields': [
                'des', 'orbit_id', 'jd', 'cd', 'dist', 'dist_min', 'dist_max',
                'v_rel', 'v_inf', 'h', 'diameter', 'fullname'
            ],
            'data': [
                [
                    '2024 YR4', '42', '2460800.5', '2026-Mar-25 14:30',
                    '0.00200', '0.00180', '0.00220', '15.0', '14.5',
                    '26.0', None, '(2024 YR4)'
                ],
                [
                    '2026 AB1', '10', '2460805.5', '2026-Mar-30 12:00',
                    '0.01500', '0.01400', '0.01600', '22.0', '21.0',
                    '24.0', None, '(2026 AB1)'
                ],
                [
                    '2025 XY9', '5', '2460802.0', '2026-Mar-27 00:00',
                    '0.00050', '0.00040', '0.00060', '35.0', '34.0',
                    '28.0', None, '(2025 XY9)'
                ],
            ]
        }

    def test_parse_approaches(self):
        """Test parsing raw API data."""
        client = NEOCloseApproachClient()
        data = self._make_mock_response()

        approaches = client._parse_approaches(data)

        assert len(approaches) == 3
        assert approaches[0].designation == '2024 YR4'
        assert approaches[0].dist_au == 0.002
        assert approaches[0].v_rel_km_s == 15.0
        assert approaches[0].h_mag == 26.0

    def test_parse_estimates_diameter(self):
        """Test that diameter is estimated from H when not provided."""
        client = NEOCloseApproachClient()
        data = self._make_mock_response()

        approaches = client._parse_approaches(data)

        # All entries have None diameter in mock, so should be estimated from H
        assert approaches[0].diameter_est_m is not None
        assert approaches[0].diameter_est_m > 0

    def test_parse_empty_response(self):
        """Test parsing empty API response."""
        client = NEOCloseApproachClient()
        assert client._parse_approaches({}) == []
        assert client._parse_approaches({'data': [], 'fields': []}) == []

    def test_parse_date_formats(self):
        """Test various date format parsing."""
        client = NEOCloseApproachClient()

        # SBDB CAD format: YYYY-Mon-DD HH:MM
        dt = client._parse_datetime('2026-Mar-25 14:30')
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 25

        # ISO format
        dt = client._parse_datetime('2026-03-25 14:30:00')
        assert dt.month == 3

        # Date only
        dt = client._parse_datetime('2026-03-25')
        assert dt.day == 25

    def test_parse_float_edge_cases(self):
        """Test float parsing edge cases."""
        client = NEOCloseApproachClient()
        assert client._parse_float(None) is None
        assert client._parse_float('') is None
        assert client._parse_float('None') is None
        assert client._parse_float('abc') is None
        assert client._parse_float('3.14') == pytest.approx(3.14)
        assert client._parse_float(42) == 42.0

    def test_parse_with_provided_diameter(self):
        """Test that provided diameter is used (converted from km to m)."""
        client = NEOCloseApproachClient()
        data = {
            'fields': ['des', 'cd', 'dist', 'dist_min', 'dist_max',
                       'v_rel', 'h', 'diameter'],
            'data': [
                ['TestObj', '2026-Mar-25 14:30', '0.01', '0.009', '0.011',
                 '20.0', '22.0', '0.050']  # 0.050 km = 50 m
            ]
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 1
        assert approaches[0].diameter_est_m == pytest.approx(50.0)

    def test_parse_malformed_row_skipped(self):
        """Test that malformed rows are skipped gracefully."""
        client = NEOCloseApproachClient()
        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['Good', '2026-Mar-25 14:30', '0.01', '20.0'],
                ['Bad', 'invalid', 'not-a-number', 'also-bad'],
            ]
        }
        approaches = client._parse_approaches(data)
        # At least the good row should parse; bad row may fail on float()
        assert len(approaches) >= 1


class TestCloseApproachSorting:
    """Test sorting and prioritization of close approaches."""

    def test_sort_by_threat_score(self):
        """Test that approaches sort correctly by threat score."""
        approaches = [
            CloseApproach(
                designation='Far', orbit_id=None, jd_close=None,
                close_date=datetime.now(), dist_au=0.1,
                dist_min_au=0.09, dist_max_au=0.11,
                v_rel_km_s=10.0, v_inf_km_s=None,
                h_mag=30.0, diameter_est_m=1.0, fullname=None,
            ),
            CloseApproach(
                designation='Close', orbit_id=None, jd_close=None,
                close_date=datetime.now(), dist_au=0.001,
                dist_min_au=0.0009, dist_max_au=0.0011,
                v_rel_km_s=40.0, v_inf_km_s=None,
                h_mag=26.0, diameter_est_m=20.0, fullname=None,
            ),
        ]

        sorted_approaches = sorted(
            approaches, key=lambda x: x.threat_score, reverse=True
        )
        assert sorted_approaches[0].designation == 'Close'
        assert sorted_approaches[1].designation == 'Far'


class TestEstimateDiameterConsistency:
    """Test H-to-diameter estimation mathematical consistency."""

    def test_monotonically_decreasing(self):
        """Brighter H (lower number) should give larger diameters."""
        sizes = [estimate_diameter_from_h(h) for h in range(15, 35)]
        for i in range(len(sizes) - 1):
            assert sizes[i] > sizes[i + 1], (
                f"H={15+i} ({sizes[i]:.1f}m) should be larger than "
                f"H={16+i} ({sizes[i+1]:.1f}m)"
            )

    def test_positive_diameter(self):
        """Diameter should always be positive."""
        for h in range(10, 40):
            d = estimate_diameter_from_h(float(h))
            assert d > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
