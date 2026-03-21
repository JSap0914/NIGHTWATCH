"""
NIGHTWATCH NEO Client Tests
Tests for NASA Close Approach Data (CAD) and NEO Feed API clients.
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, timedelta

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOFeedObject,
    CADClient,
    NEOFeedClient,
    LUNAR_DISTANCE_AU,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **overrides) -> CloseApproach:
        """Create a CloseApproach with default values."""
        defaults = {
            "designation": "2024 YR4",
            "orbit_id": "12",
            "jd_close": 2461050.5,
            "approach_date": datetime(2026, 3, 21, 14, 30),
            "distance_au": 0.01,
            "distance_ld": 0.01 / LUNAR_DISTANCE_AU,
            "velocity_km_s": 15.0,
            "velocity_km_h": 15.0 * 3600,
            "h_magnitude": 22.5,
            "diameter_min_m": 50.0,
            "diameter_max_m": 120.0,
            "body": "Earth",
            "fullname": "(2024 YR4)",
        }
        defaults.update(overrides)
        return CloseApproach(**defaults)

    def test_distance_km(self):
        """Test AU to km conversion."""
        approach = self._make_approach(distance_au=0.01)
        assert approach.distance_km == pytest.approx(0.01 * 149_597_870.7, rel=1e-3)

    def test_is_potentially_hazardous_true(self):
        """Test PHA classification for large close objects."""
        approach = self._make_approach(h_magnitude=20.0, distance_au=0.03)
        assert approach.is_potentially_hazardous is True

    def test_is_potentially_hazardous_false_too_small(self):
        """Test PHA classification for small objects."""
        approach = self._make_approach(h_magnitude=26.0, distance_au=0.01)
        assert approach.is_potentially_hazardous is False

    def test_is_potentially_hazardous_false_too_far(self):
        """Test PHA classification for distant objects."""
        approach = self._make_approach(h_magnitude=20.0, distance_au=0.1)
        assert approach.is_potentially_hazardous is False

    def test_threat_level_close(self):
        """Test threat level for sub-lunar distance."""
        approach = self._make_approach(
            distance_au=0.001,
            distance_ld=0.001 / LUNAR_DISTANCE_AU,
        )
        assert approach.threat_level == "CLOSE"

    def test_threat_level_near(self):
        """Test threat level for near approach (1-5 LD)."""
        ld_3 = 3.0 * LUNAR_DISTANCE_AU
        approach = self._make_approach(
            distance_au=ld_3,
            distance_ld=3.0,
        )
        assert approach.threat_level == "NEAR"

    def test_threat_level_moderate(self):
        """Test threat level for moderate approach (5-20 LD)."""
        ld_10 = 10.0 * LUNAR_DISTANCE_AU
        approach = self._make_approach(
            distance_au=ld_10,
            distance_ld=10.0,
        )
        assert approach.threat_level == "MODERATE"

    def test_threat_level_distant(self):
        """Test threat level for distant approach (>20 LD)."""
        ld_30 = 30.0 * LUNAR_DISTANCE_AU
        approach = self._make_approach(
            distance_au=ld_30,
            distance_ld=30.0,
        )
        assert approach.threat_level == "DISTANT"

    def test_size_category_from_diameter(self):
        """Test size categorization from diameter."""
        assert self._make_approach(diameter_max_m=2000).size_category == "large (>1km)"
        assert self._make_approach(diameter_max_m=200).size_category == "significant (>140m)"
        assert self._make_approach(diameter_max_m=50).size_category == "notable (>25m)"
        assert self._make_approach(diameter_max_m=10).size_category == "small (<25m)"

    def test_size_category_from_h_magnitude(self):
        """Test size categorization from H magnitude when diameter unknown."""
        # H=15 is ~3km, H=22 is ~140m, H=25 is ~25m, H=28 is ~5m
        large = self._make_approach(h_magnitude=15.0, diameter_max_m=None)
        assert "large" in large.size_category

        small = self._make_approach(h_magnitude=30.0, diameter_max_m=None)
        assert "small" in small.size_category

    def test_size_category_unknown(self):
        """Test size categorization with no data."""
        approach = self._make_approach(h_magnitude=None, diameter_max_m=None)
        assert approach.size_category == "unknown"

    def test_coordinates_str(self):
        """Test coordinate string formatting."""
        approach = self._make_approach()
        assert "2024 YR4" in approach.coordinates_str
        assert "LD" in approach.coordinates_str
        assert "km/s" in approach.coordinates_str

    def test_approach_id(self):
        """Test unique ID generation."""
        approach = self._make_approach(
            designation="2024 YR4",
            approach_date=datetime(2026, 3, 21),
        )
        assert "neo_20260321_2024 YR4" == approach.approach_id


class TestNEOFeedObject:
    """Test NEOFeedObject dataclass."""

    def test_approach_id(self):
        """Test feed object approach ID."""
        obj = NEOFeedObject(
            neo_id="12345",
            name="(2024 ABC)",
            absolute_magnitude_h=22.0,
            estimated_diameter_min_m=50,
            estimated_diameter_max_m=120,
            is_potentially_hazardous=True,
            close_approach_date=datetime(2026, 3, 21),
            miss_distance_km=500000,
            miss_distance_ld=1.3,
            relative_velocity_km_s=12.5,
            orbiting_body="Earth",
        )
        assert obj.approach_id == "neofeed_20260321_12345"


class TestCADClientParsing:
    """Test CAD API response parsing."""

    def test_parse_approaches_valid(self):
        """Test parsing valid CAD API response."""
        client = CADClient()
        data = {
            "fields": ["des", "orbit_id", "jd", "cd", "dist", "dist_min",
                       "dist_max", "v_rel", "v_inf", "t_sigma_f", "h",
                       "diameter", "diameter_sigma", "fullname", "body"],
            "data": [
                ["2024 YR4", "12", "2461050.5", "2026-Mar-21 14:30",
                 "0.0100", "0.0095", "0.0105", "15.0", "14.5",
                 "< 00:01", "22.5", None, None, "(2024 YR4)", "Earth"],
            ],
            "count": "1",
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 1

        a = approaches[0]
        assert a.designation == "2024 YR4"
        assert a.distance_au == pytest.approx(0.01)
        assert a.velocity_km_s == pytest.approx(15.0)
        assert a.h_magnitude == pytest.approx(22.5)
        assert a.body == "Earth"
        assert a.fullname == "(2024 YR4)"

    def test_parse_approaches_empty(self):
        """Test parsing empty CAD response."""
        client = CADClient()
        data = {"count": "0"}
        approaches = client._parse_approaches(data)
        assert approaches == []

    def test_parse_approaches_missing_fields(self):
        """Test parsing response with missing optional fields."""
        client = CADClient()
        data = {
            "fields": ["des", "cd", "dist", "v_rel", "body"],
            "data": [
                ["2024 ABC", "2026-Mar-21", "0.05", "20.0", "Earth"],
            ],
            "count": "1",
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 1
        assert approaches[0].designation == "2024 ABC"
        assert approaches[0].h_magnitude is None

    def test_parse_approaches_bad_row(self):
        """Test parsing gracefully handles malformed rows."""
        client = CADClient()
        data = {
            "fields": ["des", "cd", "dist", "v_rel", "body"],
            "data": [
                ["good", "2026-Mar-21", "0.01", "15.0", "Earth"],
                [],  # Empty row - parsed with defaults, not skipped
                ["also_good", "2026-Mar-22", "0.02", "10.0", "Earth"],
            ],
            "count": "3",
        }

        approaches = client._parse_approaches(data)
        # All 3 rows parse (empty row gets default values)
        assert len(approaches) == 3
        assert approaches[0].designation == "good"
        assert approaches[2].designation == "also_good"

    def test_parse_cad_datetime(self):
        """Test various date formats from CAD API."""
        client = CADClient()

        dt = client._parse_cad_datetime("2026-Mar-21 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 21
        assert dt.hour == 14
        assert dt.minute == 30

        dt = client._parse_cad_datetime("2026-Mar-21")
        assert dt.year == 2026
        assert dt.month == 3

        dt = client._parse_cad_datetime("2026-03-21 14:30")
        assert dt.year == 2026

    def test_parse_cad_datetime_none(self):
        """Test datetime parsing with None input."""
        client = CADClient()
        dt = client._parse_cad_datetime(None)
        # Should return current time as fallback
        assert isinstance(dt, datetime)

    def test_lunar_distance_constant(self):
        """Verify lunar distance constant is reasonable."""
        # Moon is ~384,400 km from Earth
        # 1 AU = 149,597,870.7 km
        # So 1 LD ≈ 0.00257 AU
        assert LUNAR_DISTANCE_AU == pytest.approx(0.00257, abs=0.0001)


class TestNEOFeedClientParsing:
    """Test NEO Feed API response parsing."""

    def test_parse_feed_valid(self):
        """Test parsing valid NEO Feed response."""
        client = NEOFeedClient()
        data = {
            "element_count": 1,
            "near_earth_objects": {
                "2026-03-21": [
                    {
                        "id": "12345",
                        "name": "(2024 ABC)",
                        "absolute_magnitude_h": 22.1,
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 50.0,
                                "estimated_diameter_max": 120.0,
                            }
                        },
                        "is_potentially_hazardous_asteroid": True,
                        "close_approach_data": [
                            {
                                "close_approach_date_full": "2026-Mar-21 08:15",
                                "miss_distance": {
                                    "kilometers": "500000",
                                    "lunar": "1.3",
                                },
                                "relative_velocity": {
                                    "kilometers_per_second": "12.5",
                                },
                                "orbiting_body": "Earth",
                            }
                        ],
                    }
                ]
            },
        }

        objects = client._parse_feed(data)
        assert len(objects) == 1

        obj = objects[0]
        assert obj.neo_id == "12345"
        assert obj.name == "(2024 ABC)"
        assert obj.is_potentially_hazardous is True
        assert obj.miss_distance_km == pytest.approx(500000.0)
        assert obj.relative_velocity_km_s == pytest.approx(12.5)

    def test_parse_feed_empty(self):
        """Test parsing empty feed."""
        client = NEOFeedClient()
        data = {"element_count": 0, "near_earth_objects": {}}
        objects = client._parse_feed(data)
        assert objects == []

    def test_parse_feed_sorted_by_distance(self):
        """Test that results are sorted by miss distance."""
        client = NEOFeedClient()
        data = {
            "near_earth_objects": {
                "2026-03-21": [
                    {
                        "id": "far",
                        "name": "Far",
                        "absolute_magnitude_h": 22,
                        "estimated_diameter": {"meters": {"estimated_diameter_min": 50, "estimated_diameter_max": 100}},
                        "is_potentially_hazardous_asteroid": False,
                        "close_approach_data": [{
                            "close_approach_date_full": "2026-03-21",
                            "miss_distance": {"kilometers": "5000000", "lunar": "13"},
                            "relative_velocity": {"kilometers_per_second": "10"},
                            "orbiting_body": "Earth",
                        }],
                    },
                    {
                        "id": "close",
                        "name": "Close",
                        "absolute_magnitude_h": 22,
                        "estimated_diameter": {"meters": {"estimated_diameter_min": 50, "estimated_diameter_max": 100}},
                        "is_potentially_hazardous_asteroid": False,
                        "close_approach_data": [{
                            "close_approach_date_full": "2026-03-21",
                            "miss_distance": {"kilometers": "100000", "lunar": "0.26"},
                            "relative_velocity": {"kilometers_per_second": "10"},
                            "orbiting_body": "Earth",
                        }],
                    },
                ]
            }
        }

        objects = client._parse_feed(data)
        assert len(objects) == 2
        assert objects[0].neo_id == "close"  # Closer should be first
        assert objects[1].neo_id == "far"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
