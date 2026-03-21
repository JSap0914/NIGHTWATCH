"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    NEOClient,
    CloseApproach,
    fetch_todays_approaches,
    get_hazardous_approaches,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **overrides) -> CloseApproach:
        """Helper to create a CloseApproach with defaults."""
        defaults = {
            "neo_id": "3542519",
            "name": "(2010 PK9)",
            "close_approach_datetime": datetime(2026, 3, 21, 14, 30),
            "relative_velocity_km_s": 12.5,
            "miss_distance_km": 5_000_000.0,
            "miss_distance_lunar": 13.0,
            "miss_distance_au": 0.033,
            "orbiting_body": "Earth",
            "is_potentially_hazardous": False,
            "absolute_magnitude_h": 22.5,
            "estimated_diameter_min_m": 50.0,
            "estimated_diameter_max_m": 120.0,
            "is_sentry_object": False,
        }
        defaults.update(overrides)
        return CloseApproach(**defaults)

    def test_size_category_tiny(self):
        a = self._make_approach(estimated_diameter_max_m=0.5)
        assert a.size_category == "tiny (<1m)"

    def test_size_category_small(self):
        a = self._make_approach(estimated_diameter_max_m=5.0)
        assert a.size_category == "small (1-10m)"

    def test_size_category_medium(self):
        a = self._make_approach(estimated_diameter_max_m=30.0)
        assert a.size_category == "medium (10-50m)"

    def test_size_category_significant(self):
        a = self._make_approach(estimated_diameter_max_m=100.0)
        assert a.size_category == "significant (50-140m)"

    def test_size_category_large(self):
        a = self._make_approach(estimated_diameter_max_m=500.0)
        assert a.size_category == "large (140m-1km)"

    def test_size_category_very_large(self):
        a = self._make_approach(estimated_diameter_max_m=2000.0)
        assert a.size_category == "very large (>1km)"

    def test_size_category_unknown(self):
        a = self._make_approach(estimated_diameter_max_m=None)
        assert a.size_category == "unknown"

    def test_threat_level_none(self):
        a = self._make_approach(is_potentially_hazardous=False)
        assert a.threat_level == "none"

    def test_threat_level_close_watch(self):
        a = self._make_approach(is_potentially_hazardous=True, miss_distance_lunar=0.5)
        assert a.threat_level == "close-watch"

    def test_threat_level_monitor(self):
        a = self._make_approach(is_potentially_hazardous=True, miss_distance_lunar=3.0)
        assert a.threat_level == "monitor"

    def test_threat_level_tracked(self):
        a = self._make_approach(is_potentially_hazardous=True, miss_distance_lunar=10.0)
        assert a.threat_level == "tracked"

    def test_approach_summary(self):
        a = self._make_approach()
        summary = a.approach_summary
        assert "(2010 PK9)" in summary
        assert "13.00 LD" in summary
        assert "12.5 km/s" in summary
        assert "2026-03-21" in summary

    def test_approach_summary_hazardous(self):
        a = self._make_approach(is_potentially_hazardous=True)
        assert "[PHA]" in a.approach_summary


class TestNEOClientParser:
    """Test NEO API response parsing."""

    def _make_client(self) -> NEOClient:
        return NEOClient(api_key="DEMO_KEY")

    def test_parse_feed_empty(self):
        client = self._make_client()
        result = client._parse_feed({"near_earth_objects": {}})
        assert result == []

    def test_parse_feed_single_neo(self):
        client = self._make_client()
        data = {
            "near_earth_objects": {
                "2026-03-21": [
                    {
                        "id": "3542519",
                        "name": "(2010 PK9)",
                        "is_potentially_hazardous_asteroid": False,
                        "is_sentry_object": False,
                        "absolute_magnitude_h": 22.5,
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 50.0,
                                "estimated_diameter_max": 120.0,
                            }
                        },
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-21",
                                "close_approach_date_full": "2026-Mar-21 14:30",
                                "epoch_date_close_approach": 1774024200000,
                                "relative_velocity": {
                                    "kilometers_per_second": "12.5",
                                    "kilometers_per_hour": "45000",
                                },
                                "miss_distance": {
                                    "kilometers": "5000000",
                                    "lunar": "13.0",
                                    "astronomical": "0.033",
                                },
                                "orbiting_body": "Earth",
                            }
                        ],
                    }
                ]
            }
        }

        result = client._parse_feed(data)
        assert len(result) == 1
        neo = result[0]
        assert neo.neo_id == "3542519"
        assert neo.name == "(2010 PK9)"
        assert neo.relative_velocity_km_s == 12.5
        assert neo.miss_distance_km == 5_000_000.0
        assert neo.miss_distance_lunar == 13.0
        assert neo.estimated_diameter_min_m == 50.0
        assert neo.estimated_diameter_max_m == 120.0
        assert not neo.is_potentially_hazardous

    def test_parse_feed_multiple_dates(self):
        client = self._make_client()
        data = {
            "near_earth_objects": {
                "2026-03-21": [
                    {
                        "id": "1",
                        "name": "NEO-A",
                        "is_potentially_hazardous_asteroid": False,
                        "is_sentry_object": False,
                        "absolute_magnitude_h": 25.0,
                        "estimated_diameter": {"meters": {}},
                        "close_approach_data": [
                            {
                                "epoch_date_close_approach": 1774024200000,
                                "relative_velocity": {"kilometers_per_second": "10"},
                                "miss_distance": {"kilometers": "1000000", "lunar": "2.6", "astronomical": "0.007"},
                                "orbiting_body": "Earth",
                            }
                        ],
                    }
                ],
                "2026-03-22": [
                    {
                        "id": "2",
                        "name": "NEO-B",
                        "is_potentially_hazardous_asteroid": True,
                        "is_sentry_object": False,
                        "absolute_magnitude_h": 20.0,
                        "estimated_diameter": {"meters": {"estimated_diameter_min": 200, "estimated_diameter_max": 450}},
                        "close_approach_data": [
                            {
                                "epoch_date_close_approach": 1774110600000,
                                "relative_velocity": {"kilometers_per_second": "25"},
                                "miss_distance": {"kilometers": "2000000", "lunar": "5.2", "astronomical": "0.013"},
                                "orbiting_body": "Earth",
                            }
                        ],
                    }
                ],
            }
        }

        result = client._parse_feed(data)
        assert len(result) == 2
        # Should be sorted by approach time
        assert result[0].name == "NEO-A"
        assert result[1].name == "NEO-B"
        assert result[1].is_potentially_hazardous

    def test_parse_neo_object_hazardous(self):
        client = self._make_client()
        data = {
            "id": "PHA1",
            "name": "Apophis-like",
            "is_potentially_hazardous_asteroid": True,
            "is_sentry_object": True,
            "absolute_magnitude_h": 19.7,
            "estimated_diameter": {
                "meters": {
                    "estimated_diameter_min": 310,
                    "estimated_diameter_max": 680,
                }
            },
            "close_approach_data": [
                {
                    "epoch_date_close_approach": 1774024200000,
                    "relative_velocity": {"kilometers_per_second": "30.5"},
                    "miss_distance": {"kilometers": "38000", "lunar": "0.1", "astronomical": "0.0003"},
                    "orbiting_body": "Earth",
                }
            ],
        }

        result = client._parse_neo_object(data)
        assert len(result) == 1
        neo = result[0]
        assert neo.is_potentially_hazardous
        assert neo.is_sentry_object
        assert neo.threat_level == "close-watch"
        assert neo.size_category == "large (140m-1km)"

    def test_parse_velocity_from_km_per_hour(self):
        """Test fallback to km/h when km/s not available."""
        client = self._make_client()
        data = {
            "id": "test",
            "name": "Test NEO",
            "is_potentially_hazardous_asteroid": False,
            "is_sentry_object": False,
            "estimated_diameter": {"meters": {}},
            "close_approach_data": [
                {
                    "epoch_date_close_approach": 1774024200000,
                    "relative_velocity": {"kilometers_per_hour": "36000"},
                    "miss_distance": {"kilometers": "1000000", "lunar": "2.6", "astronomical": "0.007"},
                    "orbiting_body": "Earth",
                }
            ],
        }
        result = client._parse_neo_object(data)
        assert len(result) == 1
        assert abs(result[0].relative_velocity_km_s - 10.0) < 0.01

    def test_parse_datetime_formats(self):
        client = self._make_client()

        dt = client._parse_datetime("2026-Mar-21 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 21

        dt = client._parse_datetime("2026-03-21 14:30")
        assert dt.year == 2026

        dt = client._parse_datetime("2026-03-21")
        assert dt.year == 2026

    def test_parse_float(self):
        client = self._make_client()
        assert client._parse_float("12.5") == 12.5
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("not_a_number") is None


class TestNEOClientIntegration:
    """Integration-style tests (no network, mocked responses)."""

    def test_full_parse_flow(self):
        """Test complete parsing of a realistic API response."""
        client = NEOClient()

        # Simulate a realistic NASA NEO API response structure
        response = {
            "element_count": 3,
            "near_earth_objects": {
                "2026-03-21": [
                    {
                        "id": "54321",
                        "neo_reference_id": "54321",
                        "name": "54321 (2024 XY1)",
                        "is_potentially_hazardous_asteroid": False,
                        "is_sentry_object": False,
                        "absolute_magnitude_h": 24.1,
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 35.0,
                                "estimated_diameter_max": 78.0,
                            }
                        },
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-21",
                                "epoch_date_close_approach": 1774024200000,
                                "relative_velocity": {
                                    "kilometers_per_second": "8.3",
                                    "kilometers_per_hour": "29880",
                                },
                                "miss_distance": {
                                    "astronomical": "0.0456",
                                    "lunar": "17.74",
                                    "kilometers": "6822000",
                                },
                                "orbiting_body": "Earth",
                            }
                        ],
                    },
                    {
                        "id": "99999",
                        "name": "(2026 AB)",
                        "is_potentially_hazardous_asteroid": True,
                        "is_sentry_object": False,
                        "absolute_magnitude_h": 20.3,
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 200.0,
                                "estimated_diameter_max": 450.0,
                            }
                        },
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-21",
                                "epoch_date_close_approach": 1774060000000,
                                "relative_velocity": {
                                    "kilometers_per_second": "22.1",
                                },
                                "miss_distance": {
                                    "astronomical": "0.012",
                                    "lunar": "4.67",
                                    "kilometers": "1795000",
                                },
                                "orbiting_body": "Earth",
                            }
                        ],
                    },
                ]
            },
        }

        approaches = client._parse_feed(response)
        assert len(approaches) == 2

        # First (by time)
        first = approaches[0]
        assert first.name == "54321 (2024 XY1)"
        assert not first.is_potentially_hazardous
        assert first.size_category == "significant (50-140m)"

        # Second - hazardous
        second = approaches[1]
        assert second.name == "(2026 AB)"
        assert second.is_potentially_hazardous
        assert second.size_category == "large (140m-1km)"
        assert second.threat_level == "monitor"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
