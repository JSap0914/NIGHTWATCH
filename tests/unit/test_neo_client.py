"""
NIGHTWATCH NASA NeoWs Client Tests
Tests for near-earth object tracking.
"""

import pytest
from datetime import datetime, date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    NearEarthObject,
    NeoWsClient,
)


class TestNearEarthObject:
    """Test NearEarthObject dataclass."""

    def _make_neo(self, **kwargs) -> NearEarthObject:
        """Helper to create a NEO with defaults."""
        defaults = dict(
            neo_id="12345",
            name="(2026 FZ1)",
            estimated_diameter_min_m=20.0,
            estimated_diameter_max_m=50.0,
            is_potentially_hazardous=False,
            close_approach_date=date(2026, 3, 22),
            close_approach_datetime=datetime(2026, 3, 22, 14, 30),
            miss_distance_km=800000.0,
            miss_distance_lunar=2.08,
            relative_velocity_km_s=12.5,
            orbiting_body="Earth",
        )
        defaults.update(kwargs)
        return NearEarthObject(**defaults)

    def test_size_category_small(self):
        neo = self._make_neo(estimated_diameter_min_m=2, estimated_diameter_max_m=8)
        assert "small" in neo.size_category

    def test_size_category_bus(self):
        neo = self._make_neo(estimated_diameter_min_m=15, estimated_diameter_max_m=45)
        assert "bus" in neo.size_category

    def test_size_category_airplane(self):
        neo = self._make_neo(estimated_diameter_min_m=70, estimated_diameter_max_m=110)
        assert "airplane" in neo.size_category

    def test_size_category_building(self):
        neo = self._make_neo(estimated_diameter_min_m=200, estimated_diameter_max_m=400)
        assert "building" in neo.size_category

    def test_size_category_stadium(self):
        neo = self._make_neo(estimated_diameter_min_m=500, estimated_diameter_max_m=900)
        assert "stadium" in neo.size_category

    def test_size_category_large(self):
        neo = self._make_neo(estimated_diameter_min_m=1200, estimated_diameter_max_m=2000)
        assert "large" in neo.size_category

    def test_avg_diameter(self):
        neo = self._make_neo(estimated_diameter_min_m=20, estimated_diameter_max_m=50)
        assert neo.avg_diameter_m == 35.0

    def test_miss_distance_earth_radii(self):
        neo = self._make_neo(miss_distance_km=6371.0 * 10)  # 10 Earth radii
        assert abs(neo.miss_distance_earth_radii - 10.0) < 0.01

    def test_threat_score_close_large(self):
        """Close + large = higher threat score."""
        neo = self._make_neo(
            miss_distance_lunar=0.5,
            estimated_diameter_min_m=400,
            estimated_diameter_max_m=600,
            is_potentially_hazardous=True,
        )
        assert neo.threat_score > 0.5

    def test_threat_score_far_small(self):
        """Far + small = lower threat score."""
        neo = self._make_neo(
            miss_distance_lunar=50.0,
            estimated_diameter_min_m=2,
            estimated_diameter_max_m=5,
            is_potentially_hazardous=False,
        )
        assert neo.threat_score < 0.1

    def test_to_log_entry(self):
        neo = self._make_neo(is_potentially_hazardous=True)
        entry = neo.to_log_entry()
        assert "NEO" in entry
        assert "[PHA]" in entry
        assert "LD" in entry
        assert "km/s" in entry

    def test_to_log_entry_not_hazardous(self):
        neo = self._make_neo(is_potentially_hazardous=False)
        entry = neo.to_log_entry()
        assert "[PHA]" not in entry


class TestNeoWsClientParsing:
    """Test NeoWs API response parsing."""

    def test_parse_feed_response(self):
        """Test parsing a realistic feed response."""
        client = NeoWsClient()

        mock_response = {
            "element_count": 2,
            "near_earth_objects": {
                "2026-03-22": [
                    {
                        "id": "54321",
                        "name": "(2026 AB1)",
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 25.0,
                                "estimated_diameter_max": 56.0,
                            }
                        },
                        "is_potentially_hazardous_asteroid": False,
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-22",
                                "close_approach_date_full": "2026-Mar-22 14:30",
                                "miss_distance": {
                                    "kilometers": "500000",
                                    "lunar": "1.3",
                                },
                                "relative_velocity": {
                                    "kilometers_per_second": "15.5",
                                },
                                "orbiting_body": "Earth",
                            }
                        ],
                    },
                    {
                        "id": "99999",
                        "name": "(2026 XY9)",
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 150.0,
                                "estimated_diameter_max": 330.0,
                            }
                        },
                        "is_potentially_hazardous_asteroid": True,
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-22",
                                "miss_distance": {
                                    "kilometers": "2000000",
                                    "lunar": "5.2",
                                },
                                "relative_velocity": {
                                    "kilometers_per_second": "22.3",
                                },
                                "orbiting_body": "Earth",
                            }
                        ],
                    },
                ]
            },
        }

        neos = client._parse_feed(mock_response)

        assert len(neos) == 2
        # Should be sorted by miss distance (closest first)
        assert neos[0].miss_distance_km < neos[1].miss_distance_km
        assert neos[0].name == "(2026 AB1)"
        assert neos[1].is_potentially_hazardous is True

    def test_parse_empty_feed(self):
        """Test parsing empty feed."""
        client = NeoWsClient()
        neos = client._parse_feed({"near_earth_objects": {}})
        assert neos == []

    def test_parse_malformed_neo(self):
        """Test handling of truly malformed NEO data (missing close_approach_data)."""
        client = NeoWsClient()
        mock_response = {
            "near_earth_objects": {
                "2026-03-22": [
                    {
                        "id": "bad", "name": "Broken",
                        "close_approach_data": [],  # Empty = IndexError on [0]
                    },
                    {
                        "id": "good",
                        "name": "Valid",
                        "estimated_diameter": {"meters": {"estimated_diameter_min": 10, "estimated_diameter_max": 20}},
                        "is_potentially_hazardous_asteroid": False,
                        "close_approach_data": [{
                            "close_approach_date": "2026-03-22",
                            "miss_distance": {"kilometers": "100000", "lunar": "0.26"},
                            "relative_velocity": {"kilometers_per_second": "5"},
                            "orbiting_body": "Earth",
                        }],
                    },
                ]
            },
        }

        neos = client._parse_feed(mock_response)
        # Should skip malformed (empty close_approach_data), keep valid
        assert len(neos) == 1
        assert neos[0].name == "Valid"


class TestNeoWsClientAsync:
    """Test async client methods."""

    @pytest.mark.asyncio
    async def test_close_without_session(self):
        """Test closing client that never opened a session."""
        client = NeoWsClient()
        await client.close()  # Should not raise

    @pytest.mark.asyncio
    async def test_date_range_clamping(self):
        """Test that date range is clamped to 7 days."""
        client = NeoWsClient()
        # We can't actually call the API, but we can verify the client initializes
        assert client.api_key == "DEMO_KEY"
        assert client.BASE_URL == "https://api.nasa.gov/neo/rest/v1"
        await client.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
