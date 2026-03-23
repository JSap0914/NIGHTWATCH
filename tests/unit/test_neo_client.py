"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import date, datetime
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOClient,
    filter_notable_approaches,
    format_approach_report,
)


# =============================================================================
# Test Data
# =============================================================================

def make_approach(**kwargs) -> CloseApproach:
    """Create a CloseApproach with sensible defaults."""
    defaults = {
        "neo_id": "12345",
        "name": "2024 AA",
        "close_approach_date": date(2026, 3, 23),
        "close_approach_datetime": datetime(2026, 3, 23, 12, 0),
        "miss_distance_km": 1_000_000.0,
        "miss_distance_lunar": 2.6,
        "miss_distance_au": 0.0067,
        "relative_velocity_km_s": 15.0,
        "relative_velocity_km_h": 54_000.0,
        "estimated_diameter_min_m": 50.0,
        "estimated_diameter_max_m": 100.0,
        "is_potentially_hazardous": False,
        "is_sentry_object": False,
        "orbiting_body": "Earth",
    }
    defaults.update(kwargs)
    return CloseApproach(**defaults)


# =============================================================================
# CloseApproach Tests
# =============================================================================

class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def test_estimated_diameter_avg(self):
        """Test average diameter calculation."""
        ca = make_approach(estimated_diameter_min_m=40.0, estimated_diameter_max_m=100.0)
        assert ca.estimated_diameter_avg_m == 70.0

    def test_miss_distance_earth_radii(self):
        """Test conversion to Earth radii."""
        ca = make_approach(miss_distance_km=6371.0)
        assert ca.miss_distance_earth_radii == pytest.approx(1.0)

    def test_threat_level_routine(self):
        """Test routine threat classification."""
        ca = make_approach(miss_distance_lunar=3.0)
        assert ca.threat_level == "tracked"

    def test_threat_level_notable(self):
        """Test notable threat classification."""
        ca = make_approach(
            miss_distance_lunar=0.8,
            is_potentially_hazardous=True,
        )
        assert ca.threat_level == "notable"

    def test_threat_level_close_watch(self):
        """Test close-watch threat classification."""
        ca = make_approach(
            miss_distance_lunar=0.3,
            estimated_diameter_min_m=60.0,
            estimated_diameter_max_m=80.0,
        )
        assert ca.threat_level == "close-watch"

    def test_threat_level_far(self):
        """Test routine far object."""
        ca = make_approach(miss_distance_lunar=50.0)
        assert ca.threat_level == "routine"

    def test_size_description_small(self):
        """Test size description for small object."""
        ca = make_approach(estimated_diameter_min_m=0.5, estimated_diameter_max_m=1.0)
        assert "burns up" in ca.size_description

    def test_size_description_fireball(self):
        """Test size description for fireball-class."""
        ca = make_approach(estimated_diameter_min_m=2.0, estimated_diameter_max_m=5.0)
        assert "fireball" in ca.size_description

    def test_size_description_local_damage(self):
        """Test size description for local damage class."""
        ca = make_approach(estimated_diameter_min_m=30.0, estimated_diameter_max_m=50.0)
        assert "local damage" in ca.size_description

    def test_size_description_regional(self):
        """Test size description for regional damage class."""
        ca = make_approach(estimated_diameter_min_m=150.0, estimated_diameter_max_m=200.0)
        assert "regional" in ca.size_description

    def test_size_description_city_killer(self):
        """Test size description for city-killer class."""
        ca = make_approach(estimated_diameter_min_m=1100.0, estimated_diameter_max_m=1500.0)
        assert "city-killer" in ca.size_description

    def test_summary(self):
        """Test one-line summary."""
        ca = make_approach(name="2024 AA", miss_distance_lunar=2.6)
        summary = ca.summary
        assert "2024 AA" in summary
        assert "2.60 LD" in summary
        assert "2026-03-23" in summary

    def test_summary_pha(self):
        """Test summary includes PHA label."""
        ca = make_approach(is_potentially_hazardous=True)
        assert "[PHA]" in ca.summary

    def test_to_lexicon(self):
        """Test Lexicon prayer notation output."""
        ca = make_approach(
            name="2024 AA",
            is_potentially_hazardous=True,
        )
        lex = ca.to_lexicon()
        assert "nightwatch-track." in lex
        assert "neo-name: 2024 AA" in lex
        assert "hazard-class: potentially-hazardous-asteroid" in lex
        assert "presa-wit." in lex

    def test_to_lexicon_not_hazardous(self):
        """Test Lexicon output without hazard label."""
        ca = make_approach(is_potentially_hazardous=False)
        lex = ca.to_lexicon()
        assert "hazard-class" not in lex


# =============================================================================
# Filter Tests
# =============================================================================

class TestFilterNotableApproaches:
    """Test filtering of close approaches."""

    def test_filter_by_distance(self):
        """Test filtering by lunar distance."""
        approaches = [
            make_approach(name="close", miss_distance_lunar=5.0),
            make_approach(name="far", miss_distance_lunar=50.0),
        ]
        result = filter_notable_approaches(approaches, max_lunar_distance=20.0)
        assert len(result) == 1
        assert result[0].name == "close"

    def test_filter_by_size(self):
        """Test filtering by minimum diameter."""
        approaches = [
            make_approach(name="big", estimated_diameter_min_m=50.0, estimated_diameter_max_m=100.0),
            make_approach(name="tiny", estimated_diameter_min_m=1.0, estimated_diameter_max_m=3.0),
        ]
        result = filter_notable_approaches(approaches, min_diameter_m=10.0)
        assert len(result) == 1
        assert result[0].name == "big"

    def test_filter_hazardous_only(self):
        """Test hazardous-only filter."""
        approaches = [
            make_approach(name="hazardous", is_potentially_hazardous=True),
            make_approach(name="safe", is_potentially_hazardous=False),
        ]
        result = filter_notable_approaches(approaches, hazardous_only=True)
        assert len(result) == 1
        assert result[0].name == "hazardous"

    def test_filter_sorted_by_distance(self):
        """Test results are sorted by miss distance."""
        approaches = [
            make_approach(name="far", miss_distance_km=5_000_000, miss_distance_lunar=13.0),
            make_approach(name="close", miss_distance_km=500_000, miss_distance_lunar=1.3),
            make_approach(name="mid", miss_distance_km=2_000_000, miss_distance_lunar=5.2),
        ]
        result = filter_notable_approaches(approaches)
        assert result[0].name == "close"
        assert result[-1].name == "far"

    def test_filter_empty_list(self):
        """Test filtering empty list."""
        assert filter_notable_approaches([]) == []


# =============================================================================
# Report Formatting Tests
# =============================================================================

class TestFormatApproachReport:
    """Test report formatting."""

    def test_format_empty(self):
        """Test formatting empty results."""
        report = format_approach_report([])
        assert "nightwatch-track." in report
        assert "no notable close approaches" in report

    def test_format_with_approaches(self):
        """Test formatting with results."""
        approaches = [
            make_approach(name="Test NEO", miss_distance_lunar=3.5, is_potentially_hazardous=True),
        ]
        report = format_approach_report(approaches)
        assert "nightwatch-track." in report
        assert "Test NEO" in report
        assert "[PHA]" in report
        assert "3.50 LD" in report
        assert "total-tracked: 1" in report
        assert "presa-wit." in report
        assert "velmu-sky." in report


# =============================================================================
# NEO Client Parser Tests
# =============================================================================

class TestNEOClientParser:
    """Test NEO API response parsing."""

    def test_parse_feed_response(self):
        """Test parsing a realistic NeoWs feed response."""
        client = NEOClient()

        sample_response = {
            "element_count": 1,
            "near_earth_objects": {
                "2026-03-23": [
                    {
                        "id": "3542519",
                        "neo_reference_id": "3542519",
                        "name": "(2010 PK9)",
                        "absolute_magnitude_h": 21.8,
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 111.0,
                                "estimated_diameter_max": 248.0,
                            }
                        },
                        "is_potentially_hazardous_asteroid": True,
                        "is_sentry_object": False,
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-23",
                                "close_approach_date_full": "2026-Mar-23 09:30",
                                "relative_velocity": {
                                    "kilometers_per_second": "18.5",
                                    "kilometers_per_hour": "66600",
                                },
                                "miss_distance": {
                                    "astronomical": "0.05",
                                    "lunar": "19.45",
                                    "kilometers": "7480000",
                                },
                                "orbiting_body": "Earth",
                            }
                        ],
                    }
                ]
            },
        }

        approaches = client._parse_feed(sample_response)
        assert len(approaches) == 1

        ca = approaches[0]
        assert ca.neo_id == "3542519"
        assert ca.name == "2010 PK9"  # Parens stripped by parser
        assert ca.is_potentially_hazardous is True
        assert ca.miss_distance_lunar == pytest.approx(19.45)
        assert ca.relative_velocity_km_s == pytest.approx(18.5)
        assert ca.estimated_diameter_min_m == pytest.approx(111.0)
        assert ca.estimated_diameter_max_m == pytest.approx(248.0)
        assert ca.close_approach_date == date(2026, 3, 23)

    def test_parse_empty_response(self):
        """Test parsing empty response."""
        client = NEOClient()
        approaches = client._parse_feed({"near_earth_objects": {}})
        assert approaches == []

    def test_parse_neo_object_multiple_approaches(self):
        """Test parsing object with multiple close approaches."""
        client = NEOClient()

        neo = {
            "id": "99999",
            "name": "Multi Pass",
            "is_potentially_hazardous_asteroid": False,
            "is_sentry_object": False,
            "estimated_diameter": {
                "meters": {
                    "estimated_diameter_min": 10.0,
                    "estimated_diameter_max": 20.0,
                }
            },
            "close_approach_data": [
                {
                    "close_approach_date": "2026-03-23",
                    "relative_velocity": {"kilometers_per_second": "10"},
                    "miss_distance": {"kilometers": "500000", "lunar": "1.3", "astronomical": "0.003"},
                    "orbiting_body": "Earth",
                },
                {
                    "close_approach_date": "2026-06-15",
                    "relative_velocity": {"kilometers_per_second": "12"},
                    "miss_distance": {"kilometers": "800000", "lunar": "2.1", "astronomical": "0.005"},
                    "orbiting_body": "Earth",
                },
            ],
        }

        approaches = client._parse_neo_object(neo)
        assert len(approaches) == 2

    def test_parse_float_edge_cases(self):
        """Test float parsing edge cases."""
        client = NEOClient()
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("not_a_number") is None
        assert client._parse_float("42.5") == pytest.approx(42.5)
        assert client._parse_float(42) == pytest.approx(42.0)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
