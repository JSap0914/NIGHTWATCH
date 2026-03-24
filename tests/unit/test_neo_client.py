"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    NEOClient,
    CloseApproach,
    AU_TO_KM,
    LUNAR_DISTANCE_KM,
    fetch_todays_approaches,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def _make_approach(self, **kwargs):
        """Helper to create a CloseApproach with defaults."""
        defaults = dict(
            designation="2026 FX3",
            close_approach_date=datetime(2026, 3, 24, 12, 0),
            distance_au=0.005,
            distance_km=0.005 * AU_TO_KM,
            velocity_km_s=12.5,
            diameter_min_m=10.0,
            diameter_max_m=25.0,
            absolute_magnitude_h=26.0,
            is_potentially_hazardous=False,
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_distance_lunar(self):
        """Test lunar distance calculation."""
        approach = self._make_approach(distance_km=LUNAR_DISTANCE_KM)
        assert abs(approach.distance_lunar - 1.0) < 0.001

    def test_is_sub_lunar(self):
        """Test sub-lunar detection."""
        # Object closer than Moon
        close = self._make_approach(distance_km=LUNAR_DISTANCE_KM * 0.5)
        assert close.is_sub_lunar

        # Object farther than Moon
        far = self._make_approach(distance_km=LUNAR_DISTANCE_KM * 2.0)
        assert not far.is_sub_lunar

    def test_size_categories(self):
        """Test size category classification."""
        assert self._make_approach(diameter_max_m=3.0).size_category == "pebble"
        assert self._make_approach(diameter_max_m=10.0).size_category == "car-sized"
        assert self._make_approach(diameter_max_m=20.0).size_category == "bus-sized"
        assert self._make_approach(diameter_max_m=45.0).size_category == "house-sized"
        assert self._make_approach(diameter_max_m=100.0).size_category == "airplane-sized"
        assert self._make_approach(diameter_max_m=300.0).size_category == "building-sized"
        assert self._make_approach(diameter_max_m=800.0).size_category == "stadium-sized"
        assert self._make_approach(diameter_max_m=2000.0).size_category == "mountain-sized"
        assert self._make_approach(diameter_max_m=None).size_category == "unknown"

    def test_approach_id(self):
        """Test unique ID generation."""
        approach = self._make_approach(
            designation="2026 FX3",
            close_approach_date=datetime(2026, 3, 24)
        )
        assert approach.approach_id == "2026 FX3_20260324"

    def test_threat_levels(self):
        """Test threat level assessment."""
        # Routine: far away, not hazardous
        routine = self._make_approach(
            distance_km=LUNAR_DISTANCE_KM * 10,
            is_potentially_hazardous=False
        )
        assert routine.threat_level == "routine"

        # Watch: within 5 LD
        watch = self._make_approach(
            distance_km=LUNAR_DISTANCE_KM * 3,
            is_potentially_hazardous=False
        )
        assert watch.threat_level == "watch"

        # Notable: sub-lunar
        notable = self._make_approach(
            distance_km=LUNAR_DISTANCE_KM * 0.5,
            is_potentially_hazardous=False
        )
        assert notable.threat_level == "notable"

        # Elevated: hazardous + close
        elevated = self._make_approach(
            distance_km=LUNAR_DISTANCE_KM * 3,
            is_potentially_hazardous=True
        )
        assert elevated.threat_level == "elevated"

    def test_prayer_string(self):
        """Test Lexicon prayer formatting."""
        approach = self._make_approach(
            designation="2026 FM3",
            distance_km=200000,
            diameter_max_m=25.0,
            velocity_km_s=15.3,
        )
        prayer = approach.to_prayer_string()
        assert "2026 FM3" in prayer
        assert "LD" in prayer
        assert "bus-sized" in prayer
        assert "15.3km/s" in prayer


class TestNEOClientParsing:
    """Test NEO client response parsing."""

    def test_parse_cad_response(self):
        """Test parsing a simulated CAD API response."""
        client = NEOClient()

        mock_data = {
            'signature': {'source': 'NASA/JPL SBDB Close Approach Data API'},
            'count': '2',
            'fields': ['des', 'orbit_id', 'jd', 'cd', 'dist', 'dist_min', 'dist_max',
                       'v_rel', 'v_inf', 't_sigma_f', 'h'],
            'data': [
                ['2026 FX3', '7', '2460827.5', '2026-Mar-24 00:00',
                 '0.00478', '0.00470', '0.00486', '8.52', '8.01', '< 00:01', '28.5'],
                ['2026 FT2', '3', '2460827.5', '2026-Mar-24 00:00',
                 '0.00660', '0.00650', '0.00670', '12.3', '11.8', '00:05', '27.0'],
            ]
        }

        approaches = client._parse_approaches(mock_data)
        assert len(approaches) == 2

        first = approaches[0]
        assert first.designation == "2026 FX3"
        assert abs(first.distance_au - 0.00478) < 0.0001
        assert abs(first.velocity_km_s - 8.52) < 0.01
        assert first.absolute_magnitude_h == 28.5

    def test_parse_empty_response(self):
        """Test parsing empty response."""
        client = NEOClient()
        assert client._parse_approaches({}) == []
        assert client._parse_approaches({'data': [], 'fields': []}) == []

    def test_parse_malformed_row(self):
        """Test graceful handling of malformed data."""
        client = NEOClient()
        mock_data = {
            'fields': ['des', 'cd', 'dist', 'v_rel', 'h'],
            'data': [
                ['2026 FX3', '2026-Mar-24 00:00', '0.005', '8.5', '28'],
                ['bad', 'invalid-date', 'not-a-number', None, None],  # Malformed
            ]
        }
        approaches = client._parse_approaches(mock_data)
        # Should parse the good row, skip the bad one
        assert len(approaches) >= 1

    def test_estimate_diameter_from_h(self):
        """Test diameter estimation from absolute magnitude."""
        client = NEOClient()

        # H=22 should give roughly 100-200m diameter
        d_min, d_max = client._estimate_diameter_from_h(22.0)
        assert d_min is not None and d_max is not None
        assert d_min < d_max
        assert 50 < d_min < 500
        assert 100 < d_max < 1000

        # H=30 should give very small (few meters)
        d_min, d_max = client._estimate_diameter_from_h(30.0)
        assert d_min < 10  # meters
        assert d_max < 50

        # None input
        assert client._estimate_diameter_from_h(None) == (None, None)

    def test_parse_datetime_formats(self):
        """Test various date format parsing."""
        client = NEOClient()

        dt = client._parse_datetime("2026-Mar-24 12:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 24

        dt = client._parse_datetime("2026-03-24 12:30")
        assert dt.month == 3

        dt = client._parse_datetime("2026-Mar-24")
        assert dt.day == 24

    def test_parse_float(self):
        """Test float parsing edge cases."""
        client = NEOClient()
        assert client._parse_float("3.14") == 3.14
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("not-a-number") is None


class TestNEOClientAsync:
    """Test async client methods with mocked HTTP."""

    @pytest.mark.asyncio
    async def test_fetch_today_creates_session(self):
        """Test that fetch_today creates a session and calls API."""
        client = NEOClient()
        mock_session = AsyncMock()
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value={
            'fields': ['des', 'cd', 'dist', 'v_rel', 'h'],
            'data': [
                ['2026 FX3', '2026-Mar-24 00:00', '0.005', '8.5', '28'],
            ]
        })

        mock_session.get = MagicMock(return_value=AsyncMock(
            __aenter__=AsyncMock(return_value=mock_response),
            __aexit__=AsyncMock(return_value=False)
        ))

        client._session = mock_session
        client._owns_session = False

        approaches = await client.fetch_today()
        assert len(approaches) == 1
        assert approaches[0].designation == "2026 FX3"

    @pytest.mark.asyncio
    async def test_close_owned_session(self):
        """Test that close() only closes owned sessions."""
        mock_session = AsyncMock()

        # Owned session should be closed
        client = NEOClient()
        client._session = mock_session
        client._owns_session = True
        await client.close()
        mock_session.close.assert_called_once()
        assert client._session is None

    @pytest.mark.asyncio
    async def test_close_borrowed_session(self):
        """Test that close() does not close borrowed sessions."""
        mock_session = AsyncMock()

        client = NEOClient(session=mock_session)
        await client.close()
        mock_session.close.assert_not_called()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
