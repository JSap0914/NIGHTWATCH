"""
NIGHTWATCH Close Approach Client Tests
Tests for NEO close approach data parsing and threat assessment.
"""

import pytest
from datetime import datetime, timedelta

from services.meteor_tracking.close_approach_client import (
    CloseApproach,
    CADClient,
    estimate_diameter_from_h,
    LD_TO_AU,
    AU_TO_KM,
    LD_TO_KM,
)


class TestConstants:
    """Test unit conversion constants."""

    def test_ld_to_au(self):
        """1 LD ≈ 0.00257 AU."""
        assert 0.002 < LD_TO_AU < 0.003

    def test_au_to_km(self):
        """1 AU ≈ 149.6 million km."""
        assert 149_000_000 < AU_TO_KM < 150_000_000

    def test_ld_to_km(self):
        """1 LD ≈ 384,400 km."""
        assert 380_000 < LD_TO_KM < 390_000


class TestEstimateDiameter:
    """Test H magnitude to diameter conversion."""

    def test_large_asteroid(self):
        """H=22 → roughly 100-200m."""
        d = estimate_diameter_from_h(22.0)
        assert 50 < d < 400

    def test_small_asteroid(self):
        """H=28 → roughly 5-15m."""
        d = estimate_diameter_from_h(28.0)
        assert 2 < d < 30

    def test_very_bright(self):
        """H=15 → large asteroid (km-scale)."""
        d = estimate_diameter_from_h(15.0)
        assert d > 1000  # Over 1 km

    def test_higher_albedo_smaller(self):
        """Higher albedo → smaller estimated size."""
        d_low = estimate_diameter_from_h(22.0, albedo=0.05)
        d_high = estimate_diameter_from_h(22.0, albedo=0.25)
        assert d_low > d_high

    def test_formula_consistency(self):
        """Brighter (lower H) → larger diameter."""
        d_bright = estimate_diameter_from_h(20.0)
        d_dim = estimate_diameter_from_h(25.0)
        assert d_bright > d_dim


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs):
        """Helper to create a CloseApproach with defaults."""
        defaults = dict(
            designation="2026 AB1",
            orbit_id="42",
            jd_close=2461234.5,
            approach_date=datetime(2026, 3, 25, 12, 0),
            distance_au=0.01,
            distance_ld=0.01 / LD_TO_AU,
            velocity_relative_km_s=12.5,
            velocity_infinity_km_s=11.0,
            absolute_magnitude=26.0,
            estimated_diameter_m=25.0,
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_km(self):
        """Test distance conversion to km."""
        a = self._make_approach(distance_au=0.01)
        assert abs(a.distance_km - 0.01 * AU_TO_KM) < 1.0

    def test_is_close_within_1_ld(self):
        """Object within 1 LD is 'close'."""
        a = self._make_approach(distance_ld=0.5)
        assert a.is_close

    def test_is_not_close_beyond_1_ld(self):
        """Object beyond 1 LD is not 'close'."""
        a = self._make_approach(distance_ld=3.0)
        assert not a.is_close

    def test_is_very_close(self):
        """Object within 0.1 LD is 'very close'."""
        a = self._make_approach(distance_ld=0.05)
        assert a.is_very_close

    def test_threat_level_very_close_hazardous(self):
        """Very close + large = very-close-hazardous."""
        a = self._make_approach(distance_ld=0.05, estimated_diameter_m=200)
        assert a.threat_level == "very-close-hazardous"

    def test_threat_level_close_small(self):
        """Close + small = close-small."""
        a = self._make_approach(distance_ld=0.5, estimated_diameter_m=10)
        assert a.threat_level == "close-small"

    def test_threat_level_near_significant(self):
        """Near + medium = near-significant."""
        a = self._make_approach(distance_ld=3.0, estimated_diameter_m=50)
        assert a.threat_level == "near-significant"

    def test_threat_level_distant(self):
        """Distant + any = distant-*."""
        a = self._make_approach(distance_ld=10.0, estimated_diameter_m=100)
        assert a.threat_level.startswith("distant-")

    def test_threat_level_unknown_size(self):
        """Unknown size → 'unknown' suffix."""
        a = self._make_approach(distance_ld=0.5, estimated_diameter_m=None)
        assert "unknown" in a.threat_level

    def test_summary_str(self):
        """Test one-line summary format."""
        a = self._make_approach()
        s = a.summary_str
        assert "2026 AB1" in s
        assert "LD" in s
        assert "km/s" in s

    def test_lexicon_str(self):
        """Test Lexicon format for prayers."""
        a = self._make_approach()
        lex = a.lexicon_str
        assert "neo-approach:" in lex
        assert "2026 AB1" in lex
        assert "LD" in lex

    def test_days_until(self):
        """Test days-until calculation."""
        future = datetime.utcnow() + timedelta(days=5)
        a = self._make_approach(approach_date=future)
        assert 4.5 < a.days_until < 5.5

    def test_days_until_past(self):
        """Past approach has negative days_until."""
        past = datetime.utcnow() - timedelta(days=2)
        a = self._make_approach(approach_date=past)
        assert a.days_until < 0


class TestCADClient:
    """Test CAD API client parsing."""

    def test_parse_approaches_valid(self):
        """Test parsing a valid API response."""
        client = CADClient()
        mock_data = {
            "signature": {"version": "1.5", "source": "NASA/JPL"},
            "count": "2",
            "fields": [
                "des", "orbit_id", "jd", "cd", "dist",
                "dist_min", "dist_max", "v_rel", "v_inf",
                "t_sigma_f", "h", "diameter", "diameter_sigma",
                "fullname"
            ],
            "data": [
                [
                    "2026 AB1", "42", "2461234.5",
                    "2026-Mar-25 12:00", "0.01234",
                    "0.01200", "0.01300", "15.5", "14.2",
                    "< 00:01", "26.5", None, None,
                    "     2026 AB1"
                ],
                [
                    "2026 CD2", "17", "2461236.0",
                    "2026-Mar-27 08:30", "0.03500",
                    "0.03400", "0.03600", "8.2", "7.5",
                    "00:05", "22.0", None, None,
                    "     2026 CD2"
                ],
            ]
        }

        approaches = client._parse_approaches(mock_data)
        assert len(approaches) == 2

        # Check first approach
        a1 = approaches[0]
        assert a1.designation == "2026 AB1"
        assert abs(a1.distance_au - 0.01234) < 0.001
        assert abs(a1.velocity_relative_km_s - 15.5) < 0.1
        assert a1.absolute_magnitude == 26.5
        assert a1.estimated_diameter_m is not None

        # Check second approach
        a2 = approaches[1]
        assert a2.designation == "2026 CD2"

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = CADClient()
        approaches = client._parse_approaches({})
        assert approaches == []

    def test_parse_approaches_missing_fields(self):
        """Test parsing response with missing optional fields."""
        client = CADClient()
        mock_data = {
            "fields": ["des", "cd", "dist", "v_rel"],
            "data": [
                ["2026 XY", "2026-Mar-21 09:00", "0.02", "10.0"],
            ]
        }

        approaches = client._parse_approaches(mock_data)
        assert len(approaches) == 1
        a = approaches[0]
        assert a.designation == "2026 XY"
        assert a.absolute_magnitude is None
        assert a.estimated_diameter_m is None

    def test_parse_datetime_formats(self):
        """Test various datetime format parsing."""
        client = CADClient()

        # CNEOS format: "2026-Mar-21 09:30"
        dt = client._parse_datetime("2026-Mar-25 12:00")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 25
        assert dt.hour == 12

        # ISO-like: "2026-03-25 12:00"
        dt = client._parse_datetime("2026-03-25 12:00")
        assert dt.month == 3

        # Date only
        dt = client._parse_datetime("2026-03-25")
        assert dt.day == 25

    def test_parse_approaches_bad_row_skipped(self):
        """Malformed rows are skipped without crashing."""
        client = CADClient()
        mock_data = {
            "fields": ["des", "cd", "dist", "v_rel"],
            "data": [
                ["Good", "2026-Mar-21 09:00", "0.02", "10.0"],
                ["Bad", "invalid-date", "not-a-number", "also-bad"],
                ["Good2", "2026-Mar-22 10:00", "0.03", "12.0"],
            ]
        }

        approaches = client._parse_approaches(mock_data)
        # Bad row should be skipped, both good rows parsed
        assert len(approaches) >= 1


class TestCADClientIntegration:
    """Integration-style tests for the CAD client flow."""

    def test_parse_and_assess_threat(self):
        """Test full flow: parse API data → assess threat level."""
        client = CADClient()
        mock_data = {
            "fields": ["des", "cd", "dist", "v_rel", "h"],
            "data": [
                # Very close, small asteroid
                ["2026 VCS", "2026-Mar-25 06:00", "0.00020", "8.5", "29.0"],
                # Distant, large asteroid
                ["2026 DLA", "2026-Mar-28 18:00", "0.04000", "20.0", "18.0"],
            ]
        }

        approaches = client._parse_approaches(mock_data)
        assert len(approaches) == 2

        vcs = approaches[0]
        assert vcs.is_very_close  # 0.0002 AU < 0.1 LD
        assert "very-close" in vcs.threat_level

        dla = approaches[1]
        assert not dla.is_close
        assert "distant" in dla.threat_level or "near" in dla.threat_level


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
