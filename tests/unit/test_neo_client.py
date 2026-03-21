"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOClient,
    estimate_diameter_from_h,
    fetch_upcoming_approaches,
    AU_TO_KM,
    LUNAR_DISTANCE_AU,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs) -> CloseApproach:
        """Helper to create test CloseApproach objects."""
        defaults = {
            'designation': '2026 EG1',
            'orbit_id': '1',
            'jd_close': 2460834.5,
            'approach_date': datetime(2026, 3, 12, 23, 27),
            'distance_au': 0.00134,  # ~0.52 LD
            'distance_km': 200_000,
            'velocity_km_s': 9.6,
            'velocity_relative_km_s': 8.5,
            'h_mag': 26.0,
            'diameter_min_km': 0.010,
            'diameter_max_km': 0.022,
            'fullname': '(2026 EG1)',
        }
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_lunar(self):
        """Test lunar distance calculation."""
        neo = self._make_approach(distance_au=LUNAR_DISTANCE_AU)
        assert abs(neo.distance_lunar - 1.0) < 0.01

    def test_is_sub_lunar(self):
        """Test sub-lunar detection."""
        # Close approach (sub-lunar)
        neo = self._make_approach(distance_au=LUNAR_DISTANCE_AU * 0.5)
        assert neo.is_sub_lunar

        # Far approach (beyond Moon)
        neo = self._make_approach(distance_au=LUNAR_DISTANCE_AU * 2.0)
        assert not neo.is_sub_lunar

    def test_size_description_small(self):
        """Test size description for small objects."""
        neo = self._make_approach(diameter_max_km=0.005)  # 5m
        assert "small" in neo.size_description.lower()

    def test_size_description_bus(self):
        """Test size description for bus-sized objects."""
        neo = self._make_approach(diameter_max_km=0.015)  # 15m
        assert "bus" in neo.size_description.lower()

    def test_size_description_building(self):
        """Test size description for building-sized objects."""
        neo = self._make_approach(diameter_max_km=0.080)  # 80m
        assert "building" in neo.size_description.lower()

    def test_size_description_large(self):
        """Test size description for large objects."""
        neo = self._make_approach(diameter_max_km=0.500)  # 500m
        assert "large" in neo.size_description.lower()

    def test_size_description_major(self):
        """Test size description for major objects."""
        neo = self._make_approach(diameter_max_km=1.5)  # 1.5km
        assert "major" in neo.size_description.lower()

    def test_size_description_unknown_with_h(self):
        """Test size description fallback to H magnitude."""
        neo = self._make_approach(diameter_max_km=None, h_mag=25.0)
        assert "H=25.0" in neo.size_description

    def test_size_description_fully_unknown(self):
        """Test size description when nothing is known."""
        neo = self._make_approach(diameter_max_km=None, h_mag=None)
        assert "unknown" in neo.size_description

    def test_threat_level_attention(self):
        """Test threat level for large close objects."""
        neo = self._make_approach(
            diameter_max_km=0.200,  # 200m, > 140m threshold
            distance_au=LUNAR_DISTANCE_AU * 3  # 3 LD, < 5 LD threshold
        )
        assert neo.threat_level == "attention"

    def test_threat_level_notable(self):
        """Test threat level for sub-lunar approach."""
        neo = self._make_approach(
            diameter_max_km=0.015,  # 15m
            distance_au=LUNAR_DISTANCE_AU * 0.5  # Sub-lunar
        )
        assert neo.threat_level == "notable"

    def test_threat_level_routine(self):
        """Test threat level for routine approach."""
        neo = self._make_approach(
            diameter_max_km=0.015,
            distance_au=LUNAR_DISTANCE_AU * 5  # 5 LD
        )
        assert neo.threat_level == "routine"

    def test_threat_level_distant(self):
        """Test threat level for distant approach."""
        neo = self._make_approach(
            diameter_max_km=0.005,
            distance_au=LUNAR_DISTANCE_AU * 15  # 15 LD
        )
        assert neo.threat_level == "distant"

    def test_approach_id(self):
        """Test approach ID generation."""
        neo = self._make_approach(
            designation='2026 EG1',
            approach_date=datetime(2026, 3, 12)
        )
        assert neo.approach_id == "neo_20260312_2026_EG1"

    def test_coordinates_str_sub_lunar(self):
        """Test coordinate string for sub-lunar approach."""
        neo = self._make_approach(distance_au=LUNAR_DISTANCE_AU * 0.5)
        assert "LD" in neo.coordinates_str
        assert "km" in neo.coordinates_str

    def test_coordinates_str_far(self):
        """Test coordinate string for far approach."""
        neo = self._make_approach(distance_au=LUNAR_DISTANCE_AU * 5)
        assert "LD" in neo.coordinates_str
        assert "AU" in neo.coordinates_str


class TestEstimateDiameter:
    """Test diameter estimation from H magnitude."""

    def test_bright_h_means_large(self):
        """Bright H magnitude should give large diameter."""
        d_min, d_max = estimate_diameter_from_h(18.0)  # Bright = large
        assert d_max > 0.1  # > 100m

    def test_faint_h_means_small(self):
        """Faint H magnitude should give small diameter."""
        d_min, d_max = estimate_diameter_from_h(28.0)  # Faint = small
        assert d_max < 0.020  # < 20m

    def test_min_less_than_max(self):
        """Min diameter should always be less than max."""
        d_min, d_max = estimate_diameter_from_h(22.0)
        assert d_min < d_max

    def test_known_reference(self):
        """Test against known reference: H=22 ~ 100-200m."""
        d_min, d_max = estimate_diameter_from_h(22.0)
        assert 0.05 < d_min < 0.5
        assert 0.1 < d_max < 1.0


class TestNEOClientParsing:
    """Test NEO API response parsing."""

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = NEOClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_no_data(self):
        """Test parsing response with no data key."""
        client = NEOClient()
        result = client._parse_approaches({'count': 0})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing a valid API response."""
        client = NEOClient()
        data = {
            'fields': ['des', 'orbit_id', 'jd', 'cd', 'dist', 'v_inf', 'v_rel', 'h'],
            'data': [
                ['2026 EG1', '1', '2460834.5', '2026-Mar-12 23:27', '0.00134', '9.6', '8.5', '26.0'],
            ]
        }
        result = client._parse_approaches(data)
        assert len(result) == 1
        assert result[0].designation == '2026 EG1'
        assert result[0].distance_au == 0.00134
        assert result[0].velocity_km_s == 9.6

    def test_parse_approaches_bad_row(self):
        """Test that bad rows are skipped gracefully."""
        client = NEOClient()
        data = {
            'fields': ['des', 'orbit_id', 'jd', 'cd', 'dist', 'v_inf'],
            'data': [
                ['Good', '1', '2460834.5', '2026-Mar-12', '0.001', '10'],
                ['Bad', 'x', None, None, 'not-a-number', None],  # Bad row
            ]
        }
        result = client._parse_approaches(data)
        assert len(result) == 1  # Only good row parsed

    def test_parse_datetime_formats(self):
        """Test various datetime format parsing."""
        client = NEOClient()

        dt = client._parse_datetime('2026-Mar-12 23:27')
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12

        dt = client._parse_datetime('2026-03-12')
        assert dt.year == 2026


class TestNEOClientAsync:
    """Test NEO client async methods."""

    @pytest.mark.asyncio
    async def test_fetch_today_returns_list(self):
        """Test that fetch_today returns a list even on failure."""
        client = NEOClient()
        # Mock the session to simulate network failure gracefully
        mock_session = AsyncMock()
        mock_response = AsyncMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value={'count': 0})
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)
        mock_session.close = AsyncMock()
        client._session = mock_session

        result = await client.fetch_today_approaches()
        assert isinstance(result, list)
        await client.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
