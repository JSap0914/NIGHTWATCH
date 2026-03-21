"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.

Tests for the CNEOS Close Approach Data (CAD) API client,
CloseApproach dataclass, diameter estimation, and Lexicon
NEO prayer generation.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    CADClient,
    estimate_diameter_from_h,
    fetch_upcoming_approaches,
    AU_TO_KM,
    AU_TO_MILES,
    LUNAR_DISTANCE_AU,
    LUNAR_DISTANCE_KM,
)
from services.meteor_tracking.lexicon_prayers import (
    generate_neo_prayer,
    LexiconFormatter,
)


# =========================================================================
# Test Data Fixtures
# =========================================================================

def make_approach(
    designation="2026 EG1",
    date=None,
    distance_au=0.002,
    velocity_km_s=9.6,
    h_mag=26.0,
    diam_min=10.0,
    diam_max=22.0,
):
    """Helper to create a CloseApproach for testing."""
    return CloseApproach(
        designation=designation,
        date=date or datetime(2026, 3, 12, 3, 27),
        distance_au=distance_au,
        distance_km=distance_au * AU_TO_KM,
        velocity_km_s=velocity_km_s,
        estimated_diameter_min_m=diam_min,
        estimated_diameter_max_m=diam_max,
        absolute_magnitude_h=h_mag,
        orbit_id="123",
        body="Earth",
    )


# Mock CAD API response matching real CNEOS format
MOCK_CAD_RESPONSE = {
    "signature": {"source": "NASA/JPL SBDB Close Approach Data API", "version": "1.5"},
    "count": "3",
    "fields": ["des", "orbit_id", "jd", "cd", "dist", "dist_min", "dist_max",
               "v_rel", "v_inf", "t_sigma_f", "h", "diameter", "diameter_sigma",
               "fullname"],
    "data": [
        ["2026 EG1", "8", "2460781.643", "2026-Mar-12 14:30", "0.00213",
         "0.00210", "0.00216", "9.62", "9.58", "00:03", "26.1", None, None,
         "(2026 EG1)"],
        ["2026 FE2", "5", "2460789.500", "2026-Mar-20 00:00", "0.00398",
         "0.00395", "0.00401", "12.3", "12.1", "00:05", "28.5", None, None,
         "(2026 FE2)"],
        ["2026 FS", "3", "2460790.500", "2026-Mar-21 00:00", "0.00337",
         "0.00330", "0.00344", "7.8", "7.5", "00:10", "27.2", None, None,
         "(2026 FS)"],
    ]
}


# =========================================================================
# CloseApproach Dataclass Tests
# =========================================================================

class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def test_distance_miles(self):
        """Test AU to miles conversion."""
        a = make_approach(distance_au=0.01)
        expected = 0.01 * AU_TO_MILES
        assert abs(a.distance_miles - expected) < 1

    def test_distance_lunar(self):
        """Test distance in lunar distances."""
        a = make_approach(distance_au=LUNAR_DISTANCE_AU)
        assert abs(a.distance_lunar - 1.0) < 0.01

    def test_is_sub_lunar_true(self):
        """Test sub-lunar detection for close approach."""
        a = make_approach(distance_au=LUNAR_DISTANCE_AU * 0.5)
        assert a.is_sub_lunar

    def test_is_sub_lunar_false(self):
        """Test sub-lunar detection for distant approach."""
        a = make_approach(distance_au=LUNAR_DISTANCE_AU * 2.0)
        assert not a.is_sub_lunar

    def test_size_description_meters(self):
        """Test size description for meter-scale objects."""
        a = make_approach(diam_min=10.0, diam_max=22.0)
        desc = a.size_description
        assert "10" in desc
        assert "22" in desc
        assert "m" in desc

    def test_size_description_centimeters(self):
        """Test size description for sub-meter objects."""
        a = make_approach(diam_min=0.1, diam_max=0.5)
        desc = a.size_description
        assert "cm" in desc

    def test_size_description_kilometers(self):
        """Test size description for large objects."""
        a = make_approach(diam_min=1200.0, diam_max=2500.0)
        desc = a.size_description
        assert "km" in desc

    def test_size_description_from_h_magnitude(self):
        """Test size estimation from H magnitude when diameter unknown."""
        a = make_approach(diam_min=None, diam_max=None, h_mag=26.0)
        desc = a.size_description
        assert "estimated from H" in desc

    def test_size_description_unknown(self):
        """Test size description when nothing is known."""
        a = make_approach(diam_min=None, diam_max=None, h_mag=None)
        assert a.size_description == "size unknown"

    def test_threat_level_none(self):
        """Test threat level for distant objects."""
        a = make_approach(distance_au=0.15)  # ~58 LD, well beyond 50 LD threshold
        assert a.threat_level == "none"

    def test_threat_level_minimal(self):
        """Test threat level for medium-distance objects."""
        a = make_approach(distance_au=LUNAR_DISTANCE_AU * 15)
        assert a.threat_level == "minimal"

    def test_threat_level_low(self):
        """Test threat level for closer objects."""
        a = make_approach(distance_au=LUNAR_DISTANCE_AU * 3)
        assert a.threat_level == "low"

    def test_threat_level_sub_lunar_small(self):
        """Test threat level for sub-lunar small objects."""
        a = make_approach(distance_au=LUNAR_DISTANCE_AU * 0.5, diam_min=2, diam_max=5)
        assert a.threat_level == "low"

    def test_threat_level_sub_lunar_monitor(self):
        """Test threat level for sub-lunar medium objects."""
        a = make_approach(distance_au=LUNAR_DISTANCE_AU * 0.5, diam_min=20, diam_max=40)
        assert a.threat_level == "monitor"

    def test_threat_level_sub_lunar_elevated(self):
        """Test threat level for sub-lunar large objects."""
        a = make_approach(distance_au=LUNAR_DISTANCE_AU * 0.5, diam_min=60, diam_max=100)
        assert a.threat_level == "elevated"

    def test_coordinates_str(self):
        """Test Lexicon-format output string."""
        a = make_approach(designation="2026 EG1", distance_au=LUNAR_DISTANCE_AU * 0.5)
        assert "2026 EG1" in a.coordinates_str
        assert "LD" in a.coordinates_str

    def test_approach_id(self):
        """Test unique approach ID generation."""
        a = make_approach(designation="2026 EG1", date=datetime(2026, 3, 12, 3, 27))
        assert a.approach_id == "2026 EG1_20260312"


# =========================================================================
# Diameter Estimation Tests
# =========================================================================

class TestDiameterEstimation:
    """Test H-magnitude to diameter estimation."""

    def test_known_value_h20(self):
        """H=20 with albedo 0.14 should be ~355m."""
        d = estimate_diameter_from_h(20.0, albedo=0.14)
        assert 200 < d < 500  # Reasonable range for ~355m actual

    def test_known_value_h26(self):
        """H=26 with albedo 0.14 should be ~16m."""
        d = estimate_diameter_from_h(26.0, albedo=0.14)
        assert 10 < d < 30

    def test_known_value_h30(self):
        """H=30 with albedo 0.14 should be ~1-2m."""
        d = estimate_diameter_from_h(30.0, albedo=0.14)
        assert 0.5 < d < 5

    def test_albedo_effect(self):
        """Lower albedo should give larger diameter estimate."""
        d_bright = estimate_diameter_from_h(26.0, albedo=0.25)
        d_dark = estimate_diameter_from_h(26.0, albedo=0.05)
        assert d_dark > d_bright

    def test_brighter_means_bigger(self):
        """Lower H (brighter) should mean larger diameter."""
        d_bright = estimate_diameter_from_h(20.0)
        d_dim = estimate_diameter_from_h(26.0)
        assert d_bright > d_dim


# =========================================================================
# CAD Client Parsing Tests
# =========================================================================

class TestCADClient:
    """Test CAD API response parsing."""

    def test_parse_approaches(self):
        """Test parsing a complete CAD API response."""
        client = CADClient()
        approaches = client._parse_approaches(MOCK_CAD_RESPONSE)

        assert len(approaches) == 3
        assert approaches[0].designation == "2026 EG1"
        assert abs(approaches[0].distance_au - 0.00213) < 0.0001
        assert abs(approaches[0].velocity_km_s - 9.62) < 0.01

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = CADClient()
        approaches = client._parse_approaches({})
        assert approaches == []

    def test_parse_approaches_missing_data(self):
        """Test parsing response with missing data key."""
        client = CADClient()
        approaches = client._parse_approaches({"fields": ["des"]})
        assert approaches == []

    def test_parse_datetime_formats(self):
        """Test various datetime format parsing."""
        client = CADClient()

        # CNEOS format: "2026-Mar-12 14:30"
        dt = client._parse_datetime("2026-Mar-12 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12
        assert dt.hour == 14
        assert dt.minute == 30

        # ISO-like format
        dt = client._parse_datetime("2026-03-21 08:00")
        assert dt.month == 3
        assert dt.day == 21

        # Date only
        dt = client._parse_datetime("2026-Mar-21")
        assert dt.month == 3

    def test_parse_float(self):
        """Test float parsing edge cases."""
        client = CADClient()

        assert client._parse_float("0.00213") == pytest.approx(0.00213)
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("not_a_number") is None

    def test_diameter_estimated_from_h(self):
        """Test that diameter is estimated from H magnitude in parsed data."""
        client = CADClient()
        approaches = client._parse_approaches(MOCK_CAD_RESPONSE)

        # All mock entries have H magnitude, so diameter should be estimated
        for a in approaches:
            assert a.estimated_diameter_min_m is not None
            assert a.estimated_diameter_max_m is not None
            # Max (low albedo) should be larger than min (high albedo)
            assert a.estimated_diameter_max_m > a.estimated_diameter_min_m


# =========================================================================
# NEO Prayer Generation Tests
# =========================================================================

class TestNEOPrayer:
    """Test NEO close approach Lexicon prayer generation."""

    def test_prayer_structure(self):
        """Test prayer contains all required Lexicon components."""
        a = make_approach()
        prayer = generate_neo_prayer(a)

        assert "nightwatch-wit." in prayer
        assert "varek:" in prayer
        assert "stone-visitor: 2026 EG1" in prayer
        assert "size-estimate:" in prayer
        assert "velocity:" in prayer
        assert "distance-pass:" in prayer
        assert "distance-km:" in prayer
        assert "threat-assess:" in prayer
        assert "velmu-sky." in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer  # Alchemical symbol

    def test_prayer_sub_lunar_marker(self):
        """Test prayer marks sub-lunar approaches."""
        a = make_approach(distance_au=LUNAR_DISTANCE_AU * 0.5)
        prayer = generate_neo_prayer(a)
        assert "sub-lunar" in prayer

    def test_prayer_no_sub_lunar_for_distant(self):
        """Test prayer doesn't mark distant approaches as sub-lunar."""
        a = make_approach(distance_au=LUNAR_DISTANCE_AU * 5)
        prayer = generate_neo_prayer(a)
        assert "sub-lunar" not in prayer

    def test_prayer_threat_level_shown(self):
        """Test threat level is included in prayer."""
        a = make_approach(distance_au=0.15)  # ~58 LD, threat=none
        prayer = generate_neo_prayer(a)
        assert "threat-assess: none" in prayer


# =========================================================================
# Constants Validation Tests
# =========================================================================

class TestConstants:
    """Validate physical constants used in calculations."""

    def test_au_to_km(self):
        """Verify AU to km conversion constant."""
        assert abs(AU_TO_KM - 149_597_870.7) < 1

    def test_au_to_miles(self):
        """Verify AU to miles conversion constant."""
        assert abs(AU_TO_MILES - 92_955_807.3) < 1

    def test_lunar_distance_km(self):
        """Verify lunar distance constant."""
        assert abs(LUNAR_DISTANCE_KM - 384_400.0) < 1

    def test_lunar_distance_au_derived(self):
        """Verify lunar distance in AU is derived correctly."""
        expected = LUNAR_DISTANCE_KM / AU_TO_KM
        assert abs(LUNAR_DISTANCE_AU - expected) < 1e-10


# =========================================================================
# Integration Test
# =========================================================================

class TestNEOIntegration:
    """Integration test for NEO client → prayer pipeline."""

    def test_cad_parse_to_prayer(self):
        """Test full pipeline: API response → parse → prayer generation."""
        # 1. Parse API response
        client = CADClient()
        approaches = client._parse_approaches(MOCK_CAD_RESPONSE)
        assert len(approaches) > 0

        # 2. Find closest approach
        closest = min(approaches, key=lambda a: a.distance_au)
        assert closest.designation == "2026 EG1"

        # 3. Generate prayer
        prayer = generate_neo_prayer(closest)
        assert "2026 EG1" in prayer
        assert "nightwatch-wit." in prayer
        assert "do-good-us." in prayer

        # 4. Verify threat assessment
        assert closest.threat_level in ["none", "minimal", "low", "monitor", "elevated"]

    def test_diameter_to_size_pipeline(self):
        """Test H magnitude → diameter estimation → size description."""
        # H=26.1 from mock data (2026 EG1)
        diam = estimate_diameter_from_h(26.1, albedo=0.14)
        assert 10 < diam < 30  # Should be bus-sized

        # Create approach with this H value, no explicit diameter
        a = CloseApproach(
            designation="Test",
            date=datetime.now(),
            distance_au=0.002,
            distance_km=0.002 * AU_TO_KM,
            velocity_km_s=10.0,
            estimated_diameter_min_m=None,
            estimated_diameter_max_m=None,
            absolute_magnitude_h=26.1,
            orbit_id=None,
            body="Earth",
        )

        # Size description should estimate from H
        assert "estimated from H" in a.size_description


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
