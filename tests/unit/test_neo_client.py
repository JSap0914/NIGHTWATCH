"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-sky.

Tests for the NASA CAD API client and NEO monitoring integration.
Tests are structured to work without aiohttp by testing the data
layer (CloseApproach, parsing, prayer generation) independently.
"""

import math
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    LUNAR_DISTANCE_AU,
    estimate_diameter_from_h,
)
from services.meteor_tracking.lexicon_prayers import (
    generate_neo_prayer,
    generate_status_prayer,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def _make_approach(self, **kwargs):
        """Helper to create a CloseApproach with defaults."""
        defaults = {
            "designation": "2026 EG1",
            "orbit_id": "42",
            "fullname": "(2026 EG1)",
            "approach_date": datetime(2026, 3, 12, 9, 30, tzinfo=timezone.utc),
            "distance_au": 0.00216,  # ~0.84 LD
            "distance_km": 323000.0,
            "velocity_km_s": 9.6,
            "velocity_km_h": 34560.0,
            "h_mag": 27.0,
            "diameter_min_m": 10.0,
            "diameter_max_m": 22.0,
        }
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_lunar(self):
        """Test lunar distance calculation."""
        approach = self._make_approach(distance_au=0.00257)  # Exactly 1 LD
        assert abs(approach.distance_lunar - 1.0) < 0.01

    def test_distance_lunar_close(self):
        """Test sub-lunar distance detection."""
        approach = self._make_approach(distance_au=0.00216)
        assert approach.distance_lunar < 1.0
        assert approach.is_closer_than_moon

    def test_distance_lunar_far(self):
        """Test far approach (beyond moon)."""
        approach = self._make_approach(distance_au=0.01)
        assert approach.distance_lunar > 1.0
        assert not approach.is_closer_than_moon

    def test_distance_miles(self):
        """Test mile conversion."""
        approach = self._make_approach(distance_km=323000.0)
        assert abs(approach.distance_miles - 200700) < 1000  # ~200,700 miles

    def test_size_category_car(self):
        """Test car-sized classification."""
        approach = self._make_approach(diameter_min_m=3.0, diameter_max_m=8.0)
        assert approach.size_category == "car-sized"

    def test_size_category_bus(self):
        """Test bus-sized classification."""
        approach = self._make_approach(diameter_min_m=10.0, diameter_max_m=22.0)
        assert approach.size_category == "bus-sized"

    def test_size_category_building(self):
        """Test building-sized classification."""
        approach = self._make_approach(diameter_min_m=50.0, diameter_max_m=80.0)
        assert approach.size_category == "building-sized"

    def test_size_category_stadium(self):
        """Test stadium-sized classification."""
        approach = self._make_approach(diameter_min_m=200.0, diameter_max_m=400.0)
        assert approach.size_category == "stadium-sized"

    def test_size_category_unknown(self):
        """Test unknown size when no diameter."""
        approach = self._make_approach(diameter_min_m=None, diameter_max_m=None)
        assert approach.size_category == "unknown-size"

    def test_threat_level_high(self):
        """Test HIGH threat: closer than moon + large."""
        approach = self._make_approach(
            distance_au=0.002,  # < 1 LD
            diameter_max_m=150.0,
        )
        assert approach.threat_level == "HIGH"

    def test_threat_level_notable(self):
        """Test NOTABLE threat: closer than moon + small."""
        approach = self._make_approach(
            distance_au=0.002,  # < 1 LD
            diameter_max_m=20.0,
        )
        assert approach.threat_level == "NOTABLE"

    def test_threat_level_watch(self):
        """Test WATCH threat: within 5 LD + medium."""
        approach = self._make_approach(
            distance_au=0.01,  # ~3.9 LD
            diameter_max_m=60.0,
        )
        assert approach.threat_level == "WATCH"

    def test_threat_level_info(self):
        """Test INFO threat: distant and small."""
        approach = self._make_approach(
            distance_au=0.04,  # ~15 LD
            diameter_max_m=10.0,
        )
        assert approach.threat_level == "INFO"

    def test_approach_id(self):
        """Test unique ID generation."""
        approach = self._make_approach(
            designation="2026 EG1",
            approach_date=datetime(2026, 3, 12, tzinfo=timezone.utc),
        )
        assert approach.approach_id == "neo_2026_EG1_20260312"

    def test_approach_id_uniqueness(self):
        """Test that different objects/dates produce different IDs."""
        a1 = self._make_approach(designation="2026 EG1")
        a2 = self._make_approach(designation="2026 CR2")
        assert a1.approach_id != a2.approach_id

    def test_prayer_string(self):
        """Test Lexicon prayer string format."""
        approach = self._make_approach()
        prayer = approach.to_prayer_string()
        assert "neo-approach:" in prayer
        assert "2026 EG1" in prayer
        assert "LD" in prayer


class TestEstimateDiameter:
    """Test diameter estimation from absolute magnitude."""

    def test_bright_object_larger(self):
        """Bright (low H) objects should be larger."""
        min_h15, max_h15 = estimate_diameter_from_h(15.0)
        min_h25, max_h25 = estimate_diameter_from_h(25.0)
        assert max_h15 > max_h25

    def test_typical_neo_h27(self):
        """H=27 typically corresponds to ~10-20m object."""
        d_min, d_max = estimate_diameter_from_h(27.0)
        assert 5 < d_min < 30
        assert 10 < d_max < 60

    def test_large_asteroid_h20(self):
        """H=20 typically corresponds to ~200-500m object."""
        d_min, d_max = estimate_diameter_from_h(20.0)
        assert d_min > 100
        assert d_max > 200

    def test_none_magnitude(self):
        """None magnitude returns (0, 0)."""
        d_min, d_max = estimate_diameter_from_h(None)
        assert d_min == 0.0
        assert d_max == 0.0

    def test_min_less_than_max(self):
        """Min diameter (high albedo) should always be less than max."""
        for h in [15, 20, 25, 27, 30]:
            d_min, d_max = estimate_diameter_from_h(float(h))
            assert d_min <= d_max


class TestNEOPrayer:
    """Test NEO prayer generation."""

    def test_basic_neo_prayer(self):
        """Test basic NEO prayer structure."""
        prayer = generate_neo_prayer(
            designation="2026 EG1",
            approach_date=datetime(2026, 3, 12, 9, 30, tzinfo=timezone.utc),
            distance_lunar=0.84,
            velocity_km_s=9.6,
            diameter_min_m=10.0,
            diameter_max_m=22.0,
            size_category="bus-sized",
            threat_level="NOTABLE",
        )

        assert "nightwatch-wit." in prayer
        assert "neo-approach: 2026 EG1" in prayer
        assert "varek-approach:" in prayer
        assert "0.84 LD" in prayer
        assert "closer-than-moon" in prayer
        assert "9.6 km/s" in prayer
        assert "10-22m" in prayer
        assert "bus-sized" in prayer
        assert "NOTABLE" in prayer
        assert "presa-alert." in prayer  # NOTABLE triggers alert

    def test_distant_neo_prayer(self):
        """Test prayer for distant, non-threatening NEO."""
        prayer = generate_neo_prayer(
            designation="2026 CC3",
            approach_date=datetime(2026, 3, 11, tzinfo=timezone.utc),
            distance_lunar=15.0,
            velocity_km_s=12.0,
            size_category="car-sized",
            threat_level="INFO",
        )

        assert "distant-pass" in prayer
        assert "presa-noted." in prayer  # INFO triggers noted, not alert
        assert "velmu-sky." in prayer

    def test_near_pass_prayer(self):
        """Test prayer for near pass (1-5 LD)."""
        prayer = generate_neo_prayer(
            designation="2026 CR2",
            approach_date=datetime(2026, 3, 8, tzinfo=timezone.utc),
            distance_lunar=3.5,
            velocity_km_s=8.0,
            size_category="unknown-size",
            threat_level="WATCH",
        )

        assert "near-pass" in prayer

    def test_high_threat_prayer(self):
        """Test prayer for HIGH threat level."""
        prayer = generate_neo_prayer(
            designation="TEST001",
            approach_date=datetime(2026, 3, 22, tzinfo=timezone.utc),
            distance_lunar=0.5,
            velocity_km_s=20.0,
            diameter_min_m=100.0,
            diameter_max_m=200.0,
            size_category="building-sized",
            threat_level="HIGH",
        )

        assert "presa-alert." in prayer
        assert "HIGH" in prayer

    def test_velocity_mph_conversion(self):
        """Test that velocity is shown in both km/s and mph."""
        prayer = generate_neo_prayer(
            designation="TEST",
            approach_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
            distance_lunar=5.0,
            velocity_km_s=10.0,
            size_category="car-sized",
            threat_level="INFO",
        )
        assert "10.0 km/s" in prayer
        assert "mph" in prayer


class TestStatusPrayerWithNEOs:
    """Test updated status prayer with NEO tracking."""

    def test_status_prayer_with_neos(self):
        """Test status prayer includes NEO count."""
        prayer = generate_status_prayer(
            active_windows=1,
            last_check=datetime(2026, 3, 22, 12, 0),
            known_fireballs=3,
            known_neos=5,
            next_shower_name="Lyrids",
            next_shower_date="2026-04-21",
        )

        assert "nightwatch-status." in prayer
        assert "neos-tracked: 5" in prayer
        assert "fireballs-known: 3" in prayer
        assert "Lyrids" in prayer

    def test_status_prayer_no_neos(self):
        """Test status prayer with zero NEOs omits the line."""
        prayer = generate_status_prayer(
            active_windows=0,
            last_check=None,
            known_fireballs=0,
            known_neos=0,
        )

        assert "neos-tracked" not in prayer

    def test_status_prayer_backward_compatible(self):
        """Test status prayer works without known_neos parameter."""
        prayer = generate_status_prayer(
            active_windows=0,
            last_check=None,
            known_fireballs=0,
        )

        assert "nightwatch-status." in prayer
        assert "neos-tracked" not in prayer


class TestCADClientParsing:
    """Test CAD API response parsing (without network calls)."""

    def test_parse_cad_response(self):
        """Test parsing a simulated CAD API response."""
        # Import here to handle aiohttp dependency gracefully
        try:
            from services.meteor_tracking.neo_client import CADClient
        except ImportError:
            pytest.skip("aiohttp not available")

        client = CADClient.__new__(CADClient)
        client._session = None
        client._owns_session = True

        # Simulated CAD API response (matches real API format)
        mock_response = {
            "signature": {"source": "NASA/JPL SBDB Close Approach Data API", "version": "1.5"},
            "count": "3",
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "dist_min", "dist_max",
                       "v_rel", "v_inf", "t_sigma_f", "h", "diameter", "diameter_sigma", "fullname"],
            "data": [
                ["2026 EG1", "12", "2460781.896", "2026-Mar-12 09:30", "0.00216",
                 "0.00210", "0.00225", "9.6", "9.4", "00:05", "27.0", None, None, "(2026 EG1)"],
                ["2026 CR2", "8", "2460777.5", "2026-Mar-08 00:00", "0.00092",
                 "0.00085", "0.00100", "12.3", "12.1", "00:10", "28.5", None, None, "(2026 CR2)"],
                ["2026 CC3", "5", "2460780.0", "2026-Mar-11 12:00", "0.00654",
                 "0.00640", "0.00670", "8.1", "7.9", "00:08", "29.0", None, None, "(2026 CC3)"],
            ],
        }

        approaches = client._parse_approaches(mock_response)

        assert len(approaches) == 3

        # Check first approach (2026 EG1)
        eg1 = approaches[0]
        assert eg1.designation == "2026 EG1"
        assert eg1.fullname == "(2026 EG1)"
        assert abs(eg1.distance_au - 0.00216) < 0.0001
        assert abs(eg1.velocity_km_s - 9.6) < 0.1
        assert eg1.h_mag == 27.0
        assert eg1.is_closer_than_moon  # 0.00216 AU < 0.00257 AU (1 LD)

        # Check diameter estimation from H magnitude
        assert eg1.diameter_min_m is not None
        assert eg1.diameter_max_m is not None
        assert eg1.diameter_min_m > 0
        assert eg1.diameter_max_m > eg1.diameter_min_m

        # Check second approach (2026 CR2 - even closer)
        cr2 = approaches[1]
        assert cr2.designation == "2026 CR2"
        assert cr2.distance_lunar < eg1.distance_lunar  # CR2 was closer

    def test_parse_empty_response(self):
        """Test parsing empty API response."""
        try:
            from services.meteor_tracking.neo_client import CADClient
        except ImportError:
            pytest.skip("aiohttp not available")

        client = CADClient.__new__(CADClient)
        result = client._parse_approaches({"count": "0"})
        assert result == []

    def test_parse_malformed_row(self):
        """Test graceful handling of malformed data."""
        try:
            from services.meteor_tracking.neo_client import CADClient
        except ImportError:
            pytest.skip("aiohttp not available")

        client = CADClient.__new__(CADClient)

        mock_response = {
            "fields": ["des", "orbit_id", "cd", "dist", "v_rel", "h", "fullname"],
            "data": [
                ["2026 TEST", "1", "2026-Mar-22 09:30", "0.005", "10.0", "27.0", "Test"],
                ["", "2", "bad-date", None, None, None, None],  # Malformed
            ],
        }

        approaches = client._parse_approaches(mock_response)
        # Should parse at least the valid row, skip the bad one
        assert len(approaches) >= 1
        assert approaches[0].designation == "2026 TEST"

    def test_parse_cad_datetime_formats(self):
        """Test various CAD API datetime formats."""
        try:
            from services.meteor_tracking.neo_client import CADClient
        except ImportError:
            pytest.skip("aiohttp not available")

        client = CADClient.__new__(CADClient)

        # Standard CAD format
        dt = client._parse_cad_datetime("2026-Mar-12 09:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12
        assert dt.hour == 9
        assert dt.minute == 30

        # Numeric month format
        dt2 = client._parse_cad_datetime("2026-03-12 09:30")
        assert dt2.month == 3

        # Date only
        dt3 = client._parse_cad_datetime("2026-Mar-12")
        assert dt3.day == 12


class TestNEOIntegration:
    """Integration test for full NEO detection flow."""

    def test_full_neo_detection_flow(self):
        """Test the complete flow from approach data to prayer."""
        # 1. Create a close approach (simulating API parse result)
        approach = CloseApproach(
            designation="2026 EG1",
            orbit_id="12",
            fullname="(2026 EG1)",
            approach_date=datetime(2026, 3, 12, 9, 30, tzinfo=timezone.utc),
            distance_au=0.00216,
            distance_km=323000.0,
            velocity_km_s=9.6,
            velocity_km_h=34560.0,
            h_mag=27.0,
            diameter_min_m=10.0,
            diameter_max_m=22.0,
        )

        # 2. Verify properties
        assert approach.is_closer_than_moon
        assert approach.size_category == "bus-sized"
        assert approach.threat_level == "NOTABLE"

        # 3. Generate prayer
        prayer = generate_neo_prayer(
            designation=approach.designation,
            approach_date=approach.approach_date,
            distance_lunar=approach.distance_lunar,
            velocity_km_s=approach.velocity_km_s,
            diameter_min_m=approach.diameter_min_m,
            diameter_max_m=approach.diameter_max_m,
            size_category=approach.size_category,
            threat_level=approach.threat_level,
        )

        # 4. Verify prayer structure
        assert "nightwatch-wit." in prayer
        assert "2026 EG1" in prayer
        assert "closer-than-moon" in prayer
        assert "bus-sized" in prayer
        assert "presa-alert." in prayer

    def test_march_2026_events_recreation(self):
        """
        Recreate the three notable NEO approaches from March 2026
        as documented in EVENT_LOG_2026_03.md.
        """
        events = [
            CloseApproach(
                designation="2026 CR2",
                orbit_id=None,
                fullname=None,
                approach_date=datetime(2026, 3, 8, tzinfo=timezone.utc),
                distance_au=0.00092,  # 0.36 LD — very close
                distance_km=137600.0,
                velocity_km_s=12.0,
                velocity_km_h=43200.0,
                h_mag=None,
                diameter_min_m=None,
                diameter_max_m=None,
            ),
            CloseApproach(
                designation="2026 CC3",
                orbit_id=None,
                fullname=None,
                approach_date=datetime(2026, 3, 11, tzinfo=timezone.utc),
                distance_au=0.00654,  # ~2.5 LD
                distance_km=978000.0,
                velocity_km_s=8.0,
                velocity_km_h=28800.0,
                h_mag=29.5,
                diameter_min_m=5.0,
                diameter_max_m=10.0,
            ),
            CloseApproach(
                designation="2026 EG1",
                orbit_id=None,
                fullname=None,
                approach_date=datetime(2026, 3, 12, tzinfo=timezone.utc),
                distance_au=0.00216,  # 0.84 LD — closer than moon
                distance_km=323000.0,
                velocity_km_s=9.6,
                velocity_km_h=34560.0,
                h_mag=27.0,
                diameter_min_m=10.0,
                diameter_max_m=22.0,
            ),
        ]

        # 2026 CR2: very close, unknown size
        assert events[0].is_closer_than_moon
        assert events[0].distance_lunar < 0.5  # 0.36 LD
        assert events[0].size_category == "unknown-size"
        # Unknown size + closer than moon = NOTABLE (not HIGH, since size unknown)
        assert events[0].threat_level == "NOTABLE"

        # 2026 CC3: further out, small
        assert not events[1].is_closer_than_moon
        assert events[1].size_category == "car-sized"

        # 2026 EG1: closer than moon, bus-sized
        assert events[2].is_closer_than_moon
        assert events[2].size_category == "bus-sized"
        assert events[2].threat_level == "NOTABLE"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
