"""
NIGHTWATCH Close Approach Client Tests
Tests for NASA CNEOS Close Approach API client.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.close_approach_client import (
    CloseApproach,
    CloseApproachClient,
    estimate_diameter_from_h,
)


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs):
        """Helper to create a CloseApproach with defaults."""
        defaults = {
            'designation': '2026 FU',
            'orbit_id': '1',
            'close_approach_date': datetime(2026, 3, 22, 14, 30),
            'distance_au': 0.0025,
            'distance_km': 374000.0,
            'velocity_km_s': 12.5,
            'diameter_min_m': 8.0,
            'diameter_max_m': 10.0,
            'absolute_magnitude_h': 28.0,
        }
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_lunar(self):
        """Test lunar distance calculation."""
        ca = self._make_approach(distance_km=384400.0)
        assert abs(ca.distance_lunar - 1.0) < 0.01

    def test_distance_lunar_half(self):
        ca = self._make_approach(distance_km=192200.0)
        assert abs(ca.distance_lunar - 0.5) < 0.01

    def test_distance_miles(self):
        ca = self._make_approach(distance_km=1000.0)
        assert abs(ca.distance_miles - 621.371) < 0.1

    def test_size_description_car(self):
        ca = self._make_approach(diameter_max_m=3.0)
        assert "car-sized" in ca.size_description

    def test_size_description_bus(self):
        ca = self._make_approach(diameter_max_m=10.0)
        assert "bus-sized" in ca.size_description

    def test_size_description_house(self):
        ca = self._make_approach(diameter_max_m=20.0)
        assert "house-sized" in ca.size_description

    def test_size_description_airplane(self):
        ca = self._make_approach(diameter_max_m=60.0)
        assert "airplane-sized" in ca.size_description

    def test_size_description_stadium(self):
        ca = self._make_approach(diameter_max_m=200.0)
        assert "stadium-sized" in ca.size_description

    def test_size_description_mountain(self):
        ca = self._make_approach(diameter_max_m=600.0)
        assert "mountain-sized" in ca.size_description

    def test_size_description_unknown(self):
        ca = self._make_approach(diameter_max_m=None)
        assert ca.size_description == "unknown size"

    def test_threat_level_none_far(self):
        """Far objects have no threat."""
        ca = self._make_approach(
            distance_km=384400.0 * 15,  # 15 LD
            diameter_max_m=50.0
        )
        assert ca.threat_level == "NONE"

    def test_threat_level_watch_very_close(self):
        """Very close pass triggers WATCH."""
        ca = self._make_approach(
            distance_km=384400.0 * 0.3,  # 0.3 LD
            diameter_max_m=50.0
        )
        assert ca.threat_level == "WATCH"

    def test_threat_level_elevated_large_close(self):
        """Large object closer than Moon triggers ELEVATED."""
        ca = self._make_approach(
            distance_km=384400.0 * 0.8,  # 0.8 LD
            diameter_max_m=200.0  # > 140m
        )
        assert ca.threat_level == "ELEVATED"

    def test_approach_id(self):
        ca = self._make_approach(
            designation='2026 FU',
            close_approach_date=datetime(2026, 3, 22)
        )
        assert ca.approach_id == "2026 FU_20260322"


class TestCloseApproachClientParsing:
    """Test API response parsing."""

    def test_parse_approaches_valid(self):
        """Test parsing a valid API response."""
        client = CloseApproachClient()

        data = {
            'fields': ['des', 'orbit_id', 'cd', 'dist', 'v_rel', 'h'],
            'data': [
                ['2026 FU', '1', '2026-Mar-22 14:30', '0.0025', '12.5', '28.0'],
                ['2010 RA91', '5', '2026-Mar-22 09:15', '0.0075', '8.3', '23.5'],
            ]
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 2
        assert approaches[0].designation == '2026 FU'
        assert abs(approaches[0].distance_au - 0.0025) < 0.0001
        assert abs(approaches[0].velocity_km_s - 12.5) < 0.1
        assert approaches[1].designation == '2010 RA91'

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = CloseApproachClient()
        assert client._parse_approaches({}) == []
        assert client._parse_approaches({'data': []}) == []

    def test_parse_approaches_missing_fields(self):
        """Test parsing with missing fields key."""
        client = CloseApproachClient()
        assert client._parse_approaches({'fields': ['des'], 'data': []}) == []

    def test_parse_approaches_bad_row(self):
        """Test that bad rows are skipped gracefully."""
        client = CloseApproachClient()
        data = {
            'fields': ['des', 'orbit_id', 'cd', 'dist', 'v_rel'],
            'data': [
                ['2026 FU', '1', '2026-Mar-22 14:30', '0.0025', '12.5'],
                ['BAD'],  # Too short, should be skipped
            ]
        }
        approaches = client._parse_approaches(data)
        assert len(approaches) == 1

    def test_parse_datetime_formats(self):
        """Test various date format parsing."""
        client = CloseApproachClient()

        dt = client._parse_datetime('2026-Mar-22 14:30')
        assert dt.year == 2026 and dt.month == 3 and dt.day == 22

        dt = client._parse_datetime('2026-03-22 14:30')
        assert dt.year == 2026 and dt.month == 3

        dt = client._parse_datetime('2026-Mar-22')
        assert dt.year == 2026 and dt.month == 3

        dt = client._parse_datetime('2026-03-22')
        assert dt.year == 2026

    def test_parse_float_values(self):
        """Test float parsing edge cases."""
        client = CloseApproachClient()
        assert client._parse_float(None) is None
        assert client._parse_float('') is None
        assert client._parse_float('null') is None
        assert client._parse_float('3.14') == pytest.approx(3.14)
        assert client._parse_float('not_a_number') is None


class TestEstimateDiameter:
    """Test diameter estimation from absolute magnitude."""

    def test_bright_object_large(self):
        """Bright H magnitude = large diameter."""
        d = estimate_diameter_from_h(15.0)
        assert d > 1000  # Should be > 1km

    def test_faint_object_small(self):
        """Faint H magnitude = small diameter."""
        d = estimate_diameter_from_h(30.0)
        assert d < 20  # Should be < 20m

    def test_known_reference(self):
        """Test against known reference: H=22 ≈ 100-200m (S-type albedo)."""
        d = estimate_diameter_from_h(22.0, albedo=0.14)
        assert 100 < d < 300

    def test_albedo_effect(self):
        """Higher albedo = smaller estimated diameter."""
        d_low = estimate_diameter_from_h(25.0, albedo=0.05)
        d_high = estimate_diameter_from_h(25.0, albedo=0.30)
        assert d_low > d_high


class TestCloseApproachClientAsync:
    """Test async client methods with mocked HTTP."""

    @pytest.mark.asyncio
    async def test_fetch_close_approaches_success(self):
        """Test successful API fetch."""
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value={
            'fields': ['des', 'orbit_id', 'cd', 'dist', 'v_rel'],
            'data': [
                ['2026 FU', '1', '2026-Mar-22 14:30', '0.0025', '12.5'],
            ]
        })
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=False)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)

        client = CloseApproachClient(session=mock_session)
        approaches = await client.fetch_close_approaches(
            date_min=datetime(2026, 3, 22),
            date_max=datetime(2026, 3, 23)
        )

        assert len(approaches) == 1
        assert approaches[0].designation == '2026 FU'

    @pytest.mark.asyncio
    async def test_fetch_today_convenience(self):
        """Test fetch_today wraps fetch_close_approaches."""
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value={
            'fields': ['des', 'orbit_id', 'cd', 'dist', 'v_rel'],
            'data': []
        })
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=False)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)

        client = CloseApproachClient(session=mock_session)
        result = await client.fetch_today()
        assert isinstance(result, list)

    @pytest.mark.asyncio
    async def test_fetch_handles_error(self):
        """Test graceful error handling on API failure."""
        import aiohttp

        mock_session = AsyncMock()
        mock_session.get = MagicMock(
            side_effect=aiohttp.ClientError("Connection failed")
        )

        client = CloseApproachClient(session=mock_session)
        result = await client.fetch_close_approaches()
        assert result == []


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
