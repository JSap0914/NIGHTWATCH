"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
import math
from datetime import date, datetime, timedelta

from services.meteor_tracking.neo_client import (
    CloseApproach,
    CNEOSCloseApproachClient,
    AU_KM,
    LD_KM,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def _make_approach(self, **kwargs):
        """Helper to create a CloseApproach with defaults."""
        defaults = {
            "designation": "2026 FS",
            "fullname": "  (2026 FS)",
            "close_approach_date": date(2026, 3, 21),
            "close_approach_datetime": datetime(2026, 3, 21, 14, 30),
            "distance_au": 0.0034,
            "distance_km": 0.0034 * AU_KM,
            "distance_ld": 0.0034 * AU_KM / LD_KM,
            "velocity_km_s": 12.5,
            "diameter_min_m": 10.0,
            "diameter_max_m": 22.0,
            "h_mag": 26.0,
            "orbit_class": None,
        }
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_is_closer_than_moon_true(self):
        """Test detection of sub-lunar distance."""
        neo = self._make_approach(
            distance_au=0.002,
            distance_km=0.002 * AU_KM,
            distance_ld=0.002 * AU_KM / LD_KM,
        )
        assert neo.distance_ld < 1.0
        assert neo.is_closer_than_moon

    def test_is_closer_than_moon_false(self):
        """Test object farther than Moon."""
        neo = self._make_approach(
            distance_au=0.01,
            distance_km=0.01 * AU_KM,
            distance_ld=0.01 * AU_KM / LD_KM,
        )
        assert neo.distance_ld > 1.0
        assert not neo.is_closer_than_moon

    def test_is_potentially_hazardous_true(self):
        """PHA: close + large enough (H <= 22)."""
        neo = self._make_approach(distance_au=0.04, h_mag=20.0)
        assert neo.is_potentially_hazardous

    def test_is_potentially_hazardous_false_too_far(self):
        """Not PHA if > 0.05 AU even if large."""
        neo = self._make_approach(distance_au=0.06, h_mag=20.0)
        assert not neo.is_potentially_hazardous

    def test_is_potentially_hazardous_false_too_small(self):
        """Not PHA if H > 22 even if close."""
        neo = self._make_approach(distance_au=0.03, h_mag=28.0)
        assert not neo.is_potentially_hazardous

    def test_size_description_small(self):
        """Test size description for small objects."""
        neo = self._make_approach(diameter_min_m=0.5, diameter_max_m=0.8)
        desc = neo.size_description
        assert "cm" in desc

    def test_size_description_medium(self):
        """Test size description for medium objects."""
        neo = self._make_approach(diameter_min_m=10, diameter_max_m=22)
        desc = neo.size_description
        assert "m" in desc

    def test_size_description_large(self):
        """Test size description with feet conversion."""
        neo = self._make_approach(diameter_min_m=50, diameter_max_m=120)
        desc = neo.size_description
        assert "ft" in desc

    def test_size_description_unknown(self):
        """Test size description when unknown."""
        neo = self._make_approach(diameter_min_m=None, diameter_max_m=None)
        assert neo.size_description == "size unknown"

    def test_distance_description_sub_lunar(self):
        """Test distance description for sub-lunar distance."""
        neo = self._make_approach(
            distance_ld=0.75,
            distance_km=0.75 * LD_KM,
        )
        desc = neo.distance_description
        assert "closer than Moon" in desc
        assert "0.75 LD" in desc

    def test_distance_description_near(self):
        """Test distance description for 1-5 LD."""
        neo = self._make_approach(
            distance_ld=2.1,
            distance_au=2.1 * LD_KM / AU_KM,
            distance_km=2.1 * LD_KM,
        )
        desc = neo.distance_description
        assert "2.1 LD" in desc

    def test_approach_id(self):
        """Test unique approach ID generation."""
        neo = self._make_approach(
            designation="2026 FS",
            close_approach_date=date(2026, 3, 21),
        )
        assert neo.approach_id == "2026 FS_2026-03-21"

    def test_risk_level_high(self):
        """Test HIGH risk for PHA + sub-lunar."""
        neo = self._make_approach(
            distance_au=0.002,
            distance_km=0.002 * AU_KM,
            distance_ld=0.002 * AU_KM / LD_KM,
            h_mag=20.0,
        )
        assert neo.risk_level == "HIGH"

    def test_risk_level_elevated(self):
        """Test ELEVATED risk for PHA or sub-lunar (not both)."""
        # PHA but not sub-lunar
        neo = self._make_approach(
            distance_au=0.04,
            distance_km=0.04 * AU_KM,
            distance_ld=0.04 * AU_KM / LD_KM,
            h_mag=20.0,
        )
        assert neo.risk_level == "ELEVATED"

    def test_risk_level_watch(self):
        """Test WATCH risk for close but small."""
        neo = self._make_approach(
            distance_au=0.01,
            distance_km=0.01 * AU_KM,
            distance_ld=0.01 * AU_KM / LD_KM,
            h_mag=28.0,
        )
        # distance_ld should be about 3.9, which is < 5
        assert neo.risk_level == "WATCH"

    def test_risk_level_nominal(self):
        """Test NOMINAL risk for distant object."""
        neo = self._make_approach(
            distance_au=0.045,
            distance_km=0.045 * AU_KM,
            distance_ld=0.045 * AU_KM / LD_KM,
            h_mag=28.0,
        )
        assert neo.risk_level == "NOMINAL"

    def test_to_lexicon_str(self):
        """Test Lexicon string output."""
        neo = self._make_approach()
        lexicon = neo.to_lexicon_str()
        assert "2026 FS" in lexicon
        assert "km/s" in lexicon

    def test_to_lexicon_str_high_risk(self):
        """Test Lexicon string for high-risk object."""
        neo = self._make_approach(
            distance_au=0.002,
            distance_km=0.002 * AU_KM,
            distance_ld=0.002 * AU_KM / LD_KM,
            h_mag=20.0,
        )
        lexicon = neo.to_lexicon_str()
        assert "neo-alert-high" in lexicon


class TestCNEOSCloseApproachClient:
    """Test CNEOS CAD API client parsing."""

    def test_estimate_diameter_from_h(self):
        """Test H magnitude to diameter conversion."""
        # H=22 with default albedo should be roughly 140m
        d = CNEOSCloseApproachClient._estimate_diameter_from_h(22.0)
        assert 100 < d < 200  # Roughly in the right range

        # Brighter = bigger
        d_bright = CNEOSCloseApproachClient._estimate_diameter_from_h(18.0)
        d_dim = CNEOSCloseApproachClient._estimate_diameter_from_h(28.0)
        assert d_bright > d_dim

    def test_parse_ca_datetime_standard(self):
        """Test parsing standard date format."""
        client = CNEOSCloseApproachClient()
        d, dt = client._parse_ca_datetime("2026-Mar-21 14:30")
        assert d == date(2026, 3, 21)
        assert dt is not None
        assert dt.hour == 14
        assert dt.minute == 30

    def test_parse_ca_datetime_date_only(self):
        """Test parsing date-only format."""
        client = CNEOSCloseApproachClient()
        d, dt = client._parse_ca_datetime("2026-Mar-21")
        assert d == date(2026, 3, 21)

    def test_parse_ca_datetime_iso(self):
        """Test parsing ISO date format."""
        client = CNEOSCloseApproachClient()
        d, dt = client._parse_ca_datetime("2026-03-21 14:30:00")
        assert d == date(2026, 3, 21)

    def test_parse_ca_datetime_none(self):
        """Test parsing None returns today."""
        client = CNEOSCloseApproachClient()
        d, dt = client._parse_ca_datetime(None)
        assert d == date.today()

    def test_parse_float(self):
        """Test float parsing."""
        client = CNEOSCloseApproachClient()
        assert client._parse_float("3.14") == pytest.approx(3.14)
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("null") is None
        assert client._parse_float("abc") is None

    def test_parse_approaches_empty(self):
        """Test parsing empty API response."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_no_data_key(self):
        """Test parsing response without data key."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({"signature": {"version": "1.0"}})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing a valid API response."""
        client = CNEOSCloseApproachClient()

        mock_response = {
            "signature": {"source": "NASA/JPL", "version": "1.0"},
            "count": "1",
            "fields": ["des", "orbit_id", "cd", "dist", "dist_min",
                        "v_rel", "h", "diameter", "diameter_sigma", "fullname"],
            "data": [
                ["2026 FS", "12", "2026-Mar-21 14:30", "0.00340",
                 "0.00320", "12.5", "26.0", None, None, "  (2026 FS)"],
            ],
        }

        approaches = client._parse_approaches(mock_response)
        assert len(approaches) == 1

        neo = approaches[0]
        assert neo.designation == "2026 FS"
        assert neo.close_approach_date == date(2026, 3, 21)
        assert neo.distance_au == pytest.approx(0.00340)
        assert neo.velocity_km_s == pytest.approx(12.5)
        assert neo.h_mag == pytest.approx(26.0)

    def test_parse_approaches_multiple(self):
        """Test parsing multiple approaches."""
        client = CNEOSCloseApproachClient()

        mock_response = {
            "fields": ["des", "orbit_id", "cd", "dist", "dist_min",
                        "v_rel", "h", "diameter", "diameter_sigma", "fullname"],
            "data": [
                ["2026 FS", "12", "2026-Mar-21 14:30", "0.00340",
                 "0.00320", "12.5", "26.0", None, None, "  (2026 FS)"],
                ["2026 EG1", "8", "2026-Mar-22 09:15", "0.00130",
                 "0.00125", "18.3", "24.5", None, None, "  (2026 EG1)"],
            ],
        }

        approaches = client._parse_approaches(mock_response)
        assert len(approaches) == 2
        assert approaches[0].designation == "2026 FS"
        assert approaches[1].designation == "2026 EG1"

    def test_parse_approaches_with_diameter(self):
        """Test parsing approach with diameter data."""
        client = CNEOSCloseApproachClient()

        mock_response = {
            "fields": ["des", "orbit_id", "cd", "dist", "dist_min",
                        "v_rel", "h", "diameter", "diameter_sigma", "fullname"],
            "data": [
                ["Apophis", "1", "2029-Apr-13 21:46", "0.00026",
                 "0.00025", "7.42", "19.7", "0.370", "0.030", "99942 Apophis (2004 MN4)"],
            ],
        }

        approaches = client._parse_approaches(mock_response)
        assert len(approaches) == 1
        neo = approaches[0]
        assert neo.designation == "Apophis"
        assert neo.fullname == "99942 Apophis (2004 MN4)"
        assert neo.diameter_min_m is not None
        assert neo.diameter_max_m is not None
        # diameter=0.370km, sigma=0.030km -> min=340m, max=400m
        assert neo.diameter_min_m == pytest.approx(340.0)
        assert neo.diameter_max_m == pytest.approx(400.0)


class TestConstants:
    """Test physical constants."""

    def test_au_km(self):
        """Verify AU in km is correct."""
        assert AU_KM == pytest.approx(149_597_870.7, rel=1e-6)

    def test_ld_km(self):
        """Verify lunar distance in km is correct."""
        assert LD_KM == pytest.approx(384_400.0, rel=1e-3)

    def test_moon_is_about_0_00257_au(self):
        """Verify 1 LD is about 0.00257 AU."""
        ld_au = LD_KM / AU_KM
        assert ld_au == pytest.approx(0.00257, rel=0.01)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
