"""
NIGHTWATCH Close Approach Client Tests
Tests for NEO close approach tracking.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.close_approach_client import (
    CloseApproach,
    CloseApproachClient,
    CloseApproachSummary,
    LUNAR_DISTANCE_AU,
    summarize_approaches,
    fetch_upcoming_approaches,
)


# =============================================================================
# Test Data Fixtures
# =============================================================================


def make_approach(
    designation="2026 FU",
    date=None,
    distance_au=0.002,
    velocity_km_s=10.0,
    diameter_m=10.0,
    h_mag=25.0,
):
    """Helper to create a CloseApproach with defaults."""
    if date is None:
        date = datetime(2026, 3, 22, 14, 30)
    return CloseApproach(
        designation=designation,
        orbit_id="42",
        close_approach_date=date,
        distance_au=distance_au,
        distance_km=distance_au * 149597870.7,
        velocity_km_s=velocity_km_s,
        velocity_km_h=velocity_km_s * 3600,
        estimated_diameter_min_m=diameter_m * 0.8 if diameter_m else None,
        estimated_diameter_max_m=diameter_m,
        absolute_magnitude_h=h_mag,
        body="Earth",
    )


# Sample API response mimicking CNEOS CAD format
SAMPLE_CAD_RESPONSE = {
    "signature": {"source": "NASA/JPL", "version": "1.5"},
    "count": "3",
    "fields": [
        "des", "orbit_id", "jd", "cd", "dist", "dist_min", "dist_max",
        "v_rel", "v_inf", "t_sigma_f", "h", "diameter", "diameter_sigma",
        "fullname", "body",
    ],
    "data": [
        [
            "2026 FU", "8", "2460726.5", "2026-Mar-22 12:00",
            "0.00245", "0.00240", "0.00250", "9.61", "9.55",
            "< 00:01", "28.5", "0.010", "0.003", "(2026 FU)", "Earth",
        ],
        [
            "2010 RA91", "156", "2460726.8", "2026-Mar-22 19:12",
            "0.00748", "0.00745", "0.00751", "14.2", "14.1",
            "< 00:01", "23.1", "0.064", "0.015", "(2010 RA91)", "Earth",
        ],
        [
            "2026 FK", "12", "2460726.3", "2026-Mar-22 07:12",
            "0.01102", "0.01098", "0.01106", "7.8", "7.7",
            "00:02", "26.1", "0.0155", "0.005", "(2026 FK)", "Earth",
        ],
    ],
}

# Empty response
EMPTY_CAD_RESPONSE = {
    "signature": {"source": "NASA/JPL", "version": "1.5"},
    "count": "0",
    "fields": ["des", "orbit_id", "cd", "dist", "v_rel", "h", "diameter", "body"],
    "data": [],
}


# =============================================================================
# CloseApproach dataclass tests
# =============================================================================


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def test_distance_lunar(self):
        """Test lunar distance calculation."""
        ca = make_approach(distance_au=LUNAR_DISTANCE_AU)
        assert abs(ca.distance_lunar - 1.0) < 0.01

    def test_distance_lunar_half(self):
        """Test sub-lunar distance."""
        ca = make_approach(distance_au=LUNAR_DISTANCE_AU / 2)
        assert abs(ca.distance_lunar - 0.5) < 0.01

    def test_distance_miles(self):
        """Test miles conversion."""
        ca = make_approach(distance_au=0.001)
        assert ca.distance_miles > 0
        assert ca.distance_miles == ca.distance_km * 0.621371

    def test_size_category_car(self):
        """Test car-sized classification."""
        ca = make_approach(diameter_m=3.0)
        assert ca.size_category == "car-sized"

    def test_size_category_bus(self):
        """Test bus-sized classification."""
        ca = make_approach(diameter_m=10.0)
        assert ca.size_category == "bus-sized"

    def test_size_category_house(self):
        """Test house-sized classification."""
        ca = make_approach(diameter_m=20.0)
        assert ca.size_category == "house-sized"

    def test_size_category_airplane(self):
        """Test airplane-sized classification."""
        ca = make_approach(diameter_m=64.0)
        assert ca.size_category == "airplane-sized"

    def test_size_category_stadium(self):
        """Test stadium-sized classification."""
        ca = make_approach(diameter_m=200.0)
        assert ca.size_category == "stadium-sized"

    def test_size_category_skyscraper(self):
        """Test skyscraper-sized classification."""
        ca = make_approach(diameter_m=600.0)
        assert ca.size_category == "skyscraper-sized"

    def test_size_category_mountain(self):
        """Test mountain-sized classification."""
        ca = make_approach(diameter_m=2000.0)
        assert ca.size_category == "mountain-sized"

    def test_size_category_unknown(self):
        """Test unknown size when diameter is None."""
        ca = make_approach(diameter_m=None)
        assert ca.size_category == "unknown-size"

    def test_threat_level_none_distant(self):
        """Test no threat for distant objects."""
        ca = make_approach(distance_au=0.1, diameter_m=50.0)
        assert ca.threat_level == "none"

    def test_threat_level_none_small_close(self):
        """Test no threat for small close objects."""
        ca = make_approach(distance_au=0.01, diameter_m=5.0)
        assert ca.threat_level == "none"

    def test_threat_level_monitor_very_close(self):
        """Test monitor level for very close approaches."""
        ca = make_approach(distance_au=0.0005, diameter_m=50.0)
        assert ca.threat_level == "monitor"

    def test_coordinates_str(self):
        """Test string formatting."""
        ca = make_approach(designation="2026 FU", diameter_m=10.0)
        s = ca.coordinates_str
        assert "2026 FU" in s
        assert "bus-sized" in s
        assert "2026-03-22" in s

    def test_approach_id(self):
        """Test unique ID generation."""
        ca = make_approach(designation="2026 FU")
        assert ca.approach_id == "cad_2026 FU_20260322"

    def test_is_closer_than_moon_true(self):
        """Test sub-lunar detection."""
        ca = make_approach(distance_au=LUNAR_DISTANCE_AU * 0.5)
        assert ca.is_closer_than_moon()

    def test_is_closer_than_moon_false(self):
        """Test beyond-lunar detection."""
        ca = make_approach(distance_au=LUNAR_DISTANCE_AU * 2.0)
        assert not ca.is_closer_than_moon()


# =============================================================================
# CloseApproachClient parsing tests
# =============================================================================


class TestCloseApproachClientParsing:
    """Test API response parsing."""

    def test_parse_sample_response(self):
        """Test parsing a full sample API response."""
        client = CloseApproachClient()
        approaches = client._parse_approaches(SAMPLE_CAD_RESPONSE)

        assert len(approaches) == 3

        # Check first object
        fu = approaches[0]
        assert fu.designation == "2026 FU"
        assert fu.distance_au == pytest.approx(0.00245, abs=0.0001)
        assert fu.velocity_km_s == pytest.approx(9.61, abs=0.01)
        assert fu.estimated_diameter_max_m == pytest.approx(10.0, abs=0.1)
        assert fu.body == "Earth"

        # Check second object
        ra91 = approaches[1]
        assert ra91.designation == "2010 RA91"
        assert ra91.estimated_diameter_max_m == pytest.approx(64.0, abs=1.0)

        # Check third object
        fk = approaches[2]
        assert fk.designation == "2026 FK"

    def test_parse_empty_response(self):
        """Test parsing empty API response."""
        client = CloseApproachClient()
        approaches = client._parse_approaches(EMPTY_CAD_RESPONSE)
        assert len(approaches) == 0

    def test_parse_no_data_key(self):
        """Test parsing response with missing data key."""
        client = CloseApproachClient()
        approaches = client._parse_approaches({"signature": {}})
        assert len(approaches) == 0

    def test_parse_no_fields_key(self):
        """Test parsing response with missing fields key."""
        client = CloseApproachClient()
        approaches = client._parse_approaches({"data": []})
        assert len(approaches) == 0

    def test_parse_datetime_formats(self):
        """Test various datetime format parsing."""
        client = CloseApproachClient()

        # Standard CNEOS format
        dt = client._parse_datetime("2026-Mar-22 12:00")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22
        assert dt.hour == 12

        # ISO-ish format
        dt = client._parse_datetime("2026-03-22 14:30")
        assert dt.month == 3

        # Date only
        dt = client._parse_datetime("2026-03-22")
        assert dt.day == 22

    def test_parse_float_values(self):
        """Test float parsing edge cases."""
        client = CloseApproachClient()

        assert client._parse_float("3.14") == pytest.approx(3.14)
        assert client._parse_float("0.00245") == pytest.approx(0.00245)
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("not-a-number") is None

    def test_au_to_km(self):
        """Test AU to km conversion."""
        assert CloseApproachClient._au_to_km(1.0) == pytest.approx(
            149597870.7, rel=1e-6
        )
        assert CloseApproachClient._au_to_km(0.0) == 0.0

    def test_km_to_m(self):
        """Test km to meters conversion."""
        assert CloseApproachClient._km_to_m(1.0) == 1000.0
        assert CloseApproachClient._km_to_m(0.01) == 10.0
        assert CloseApproachClient._km_to_m(None) is None


# =============================================================================
# Summary tests
# =============================================================================


class TestSummarizeApproaches:
    """Test approach summary generation."""

    def test_empty_summary(self):
        """Test summary with no approaches."""
        summary = summarize_approaches([])
        assert summary.total_approaches == 0
        assert summary.closest_approach is None
        assert summary.sub_lunar_approaches == []
        assert summary.largest_object is None

    def test_single_approach_summary(self):
        """Test summary with one approach."""
        ca = make_approach(distance_au=0.002, diameter_m=10.0)
        summary = summarize_approaches([ca])

        assert summary.total_approaches == 1
        assert summary.closest_approach == ca
        assert summary.largest_object == ca

    def test_multiple_approaches_closest(self):
        """Test that closest approach is correctly identified."""
        far = make_approach(designation="far", distance_au=0.01)
        close = make_approach(designation="close", distance_au=0.001)
        mid = make_approach(designation="mid", distance_au=0.005)

        summary = summarize_approaches([far, close, mid])
        assert summary.closest_approach.designation == "close"

    def test_sub_lunar_filtering(self):
        """Test sub-lunar approach filtering."""
        sub_lunar = make_approach(
            designation="close", distance_au=LUNAR_DISTANCE_AU * 0.5
        )
        beyond_lunar = make_approach(
            designation="far", distance_au=LUNAR_DISTANCE_AU * 3.0
        )

        summary = summarize_approaches([sub_lunar, beyond_lunar])
        assert len(summary.sub_lunar_approaches) == 1
        assert summary.sub_lunar_approaches[0].designation == "close"

    def test_largest_object(self):
        """Test largest object identification."""
        small = make_approach(designation="small", diameter_m=5.0)
        big = make_approach(designation="big", diameter_m=100.0)
        medium = make_approach(designation="medium", diameter_m=30.0)

        summary = summarize_approaches([small, big, medium])
        assert summary.largest_object.designation == "big"

    def test_largest_object_with_none_diameters(self):
        """Test largest object when some have no diameter."""
        no_size = make_approach(designation="unknown", diameter_m=None)
        has_size = make_approach(designation="known", diameter_m=10.0)

        summary = summarize_approaches([no_size, has_size])
        assert summary.largest_object.designation == "known"

    def test_prayer_string(self):
        """Test Lexicon prayer string output."""
        ca1 = make_approach(
            designation="2026 FU", distance_au=0.002, diameter_m=10.0
        )
        ca2 = make_approach(
            designation="2026 EM",
            distance_au=LUNAR_DISTANCE_AU * 0.07,
            diameter_m=2.0,
        )

        summary = summarize_approaches([ca1, ca2])
        prayer = summary.to_prayer_string()

        assert "neo-watch:" in prayer
        assert "closest:" in prayer

    def test_date_range_in_summary(self):
        """Test that summary captures correct date range."""
        early = make_approach(
            designation="early",
            date=datetime(2026, 3, 20),
        )
        late = make_approach(
            designation="late",
            date=datetime(2026, 3, 25),
        )

        summary = summarize_approaches([early, late])
        assert summary.start_date == datetime(2026, 3, 20)
        assert summary.end_date == datetime(2026, 3, 25)


# =============================================================================
# Integration tests (using real data patterns)
# =============================================================================


class TestCloseApproachIntegration:
    """Integration tests matching real March 2026 data patterns."""

    def test_march_22_2026_scenario(self):
        """Test with today's real close approach data."""
        # Real objects from March 22, 2026
        approaches = [
            make_approach(
                designation="2026 FU",
                date=datetime(2026, 3, 22, 12, 0),
                distance_au=0.00396,  # ~368,000 mi, 1.54 LD
                velocity_km_s=9.6,
                diameter_m=10.0,  # bus-sized
            ),
            make_approach(
                designation="2010 RA91",
                date=datetime(2026, 3, 22, 19, 0),
                distance_au=0.00748,  # ~1.12M mi, 2.9 LD
                velocity_km_s=14.2,
                diameter_m=64.0,  # airplane-sized
            ),
            make_approach(
                designation="2026 FK",
                date=datetime(2026, 3, 22, 7, 0),
                distance_au=0.01102,  # ~1.65M mi, 4.3 LD
                velocity_km_s=7.8,
                diameter_m=15.5,  # house-sized
            ),
        ]

        # Verify size categories
        assert approaches[0].size_category == "bus-sized"
        assert approaches[1].size_category == "airplane-sized"
        assert approaches[2].size_category == "house-sized"

        # Verify lunar distances
        assert approaches[0].distance_lunar < 2.0  # Closer than 2 LD
        assert approaches[1].distance_lunar < 4.0

        # Verify threat levels
        for ca in approaches:
            assert ca.threat_level == "none"

        # Verify none are sub-lunar
        for ca in approaches:
            assert not ca.is_closer_than_moon()

        # Summary
        summary = summarize_approaches(approaches)
        assert summary.total_approaches == 3
        assert summary.closest_approach.designation == "2026 FU"
        assert summary.largest_object.designation == "2010 RA91"
        assert len(summary.sub_lunar_approaches) == 0

    def test_asteroid_2026_em_scenario(self):
        """Test with the extremely close 2026 EM flyby from March 7."""
        ca = make_approach(
            designation="2026 EM",
            date=datetime(2026, 3, 7, 15, 0),
            distance_au=0.00019,  # 28,424 km, 0.07 LD
            velocity_km_s=12.0,
            diameter_m=2.0,  # car-sized
        )

        assert ca.is_closer_than_moon()
        assert ca.distance_lunar < 0.1
        assert ca.size_category == "car-sized"
        # Very close (within 0.001 AU), so monitor level
        assert ca.threat_level == "monitor"

    def test_bus_sized_flyby_scenario(self):
        """Test with 2026 EG1 bus-sized flyby from March 12."""
        ca = make_approach(
            designation="2026 EG1",
            date=datetime(2026, 3, 12, 23, 27),
            distance_au=0.00213,  # 198,000 miles, 0.83 LD
            velocity_km_s=9.6,  # ~21,513 mph
            diameter_m=12.0,  # bus-sized
        )

        assert ca.is_closer_than_moon()
        assert ca.size_category == "bus-sized"
        assert ca.threat_level == "none"

        summary = summarize_approaches([ca])
        assert len(summary.sub_lunar_approaches) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
