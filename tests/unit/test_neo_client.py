"""
NIGHTWATCH NEO Close Approach Client Tests
Tests for near-Earth object tracking service.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    CNEOSCloseApproachClient,
    NEOThreatLevel,
    fetch_upcoming_neos,
    fetch_noteworthy_neos,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    LUNAR_DISTANCE_KM = 384400.0
    AU_KM = 149597870.7

    def _make_approach(self, **kwargs) -> CloseApproach:
        """Helper to create a CloseApproach with defaults."""
        defaults = dict(
            designation="2026 FU",
            orbit_id="1",
            close_approach_date=datetime(2026, 3, 22, 9, 30),
            distance_au=0.00245,
            distance_km=0.00245 * self.AU_KM,
            distance_lunar=0.00245 * self.AU_KM / self.LUNAR_DISTANCE_KM,
            velocity_km_s=12.5,
            velocity_km_h=12.5 * 3600,
            diameter_min_m=8.0,
            diameter_max_m=18.0,
            absolute_magnitude=26.0,
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_threat_level_none(self):
        """Test NONE threat for distant objects."""
        ca = self._make_approach(distance_lunar=15.0)
        assert ca.threat_level == NEOThreatLevel.NONE

    def test_threat_level_watch(self):
        """Test WATCH threat for 1-10 LD objects."""
        ca = self._make_approach(distance_lunar=5.0)
        assert ca.threat_level == NEOThreatLevel.WATCH

    def test_threat_level_close(self):
        """Test CLOSE threat for 0.5-1 LD objects."""
        ca = self._make_approach(distance_lunar=0.8)
        assert ca.threat_level == NEOThreatLevel.CLOSE

    def test_threat_level_very_close(self):
        """Test VERY_CLOSE threat for sub-0.5 LD objects."""
        ca = self._make_approach(distance_lunar=0.3)
        assert ca.threat_level == NEOThreatLevel.VERY_CLOSE

    def test_size_description_car(self):
        """Test car-sized description."""
        ca = self._make_approach(diameter_max_m=5.0)
        assert "car" in ca.size_description

    def test_size_description_bus(self):
        """Test bus-sized description."""
        ca = self._make_approach(diameter_max_m=15.0)
        assert "bus" in ca.size_description

    def test_size_description_house(self):
        """Test house-sized description."""
        ca = self._make_approach(diameter_max_m=30.0)
        assert "house" in ca.size_description

    def test_size_description_stadium(self):
        """Test stadium-sized description."""
        ca = self._make_approach(diameter_max_m=100.0)
        assert "stadium" in ca.size_description

    def test_size_description_skyscraper(self):
        """Test skyscraper-sized description."""
        ca = self._make_approach(diameter_max_m=300.0)
        assert "skyscraper" in ca.size_description

    def test_size_description_mountain(self):
        """Test mountain-sized description."""
        ca = self._make_approach(diameter_max_m=800.0)
        assert "mountain" in ca.size_description

    def test_size_description_city_killer(self):
        """Test city-killer description for large objects."""
        ca = self._make_approach(diameter_max_m=2000.0)
        assert "km" in ca.size_description

    def test_size_description_unknown(self):
        """Test unknown size when no diameter."""
        ca = self._make_approach(diameter_max_m=None)
        assert "unknown" in ca.size_description

    def test_distance_description_sub_lunar(self):
        """Test distance description for sub-lunar passes."""
        ca = self._make_approach(distance_lunar=0.83)
        desc = ca.distance_description
        assert "closer than Moon" in desc

    def test_distance_description_moderate(self):
        """Test distance description for moderate distance."""
        ca = self._make_approach(distance_lunar=3.5)
        desc = ca.distance_description
        assert "3.5" in desc

    def test_distance_description_far(self):
        """Test distance description for far objects."""
        ca = self._make_approach(distance_lunar=15.0)
        desc = ca.distance_description
        assert "15 LD" in desc

    def test_neo_id(self):
        """Test unique ID generation."""
        ca = self._make_approach(
            designation="2026 FU",
            close_approach_date=datetime(2026, 3, 22)
        )
        assert ca.neo_id == "neo_2026_FU_20260322"

    def test_neo_id_uniqueness(self):
        """Different objects produce different IDs."""
        ca1 = self._make_approach(designation="2026 FU")
        ca2 = self._make_approach(designation="2026 FK")
        assert ca1.neo_id != ca2.neo_id

    def test_is_noteworthy_close(self):
        """Close approach (< 5 LD) is noteworthy."""
        ca = self._make_approach(distance_lunar=3.0, diameter_max_m=10.0)
        assert ca.is_noteworthy is True

    def test_is_noteworthy_large(self):
        """Large object (> 100m) within 20 LD is noteworthy."""
        ca = self._make_approach(distance_lunar=15.0, diameter_max_m=200.0)
        assert ca.is_noteworthy is True

    def test_not_noteworthy_small_far(self):
        """Small distant object is not noteworthy."""
        ca = self._make_approach(distance_lunar=25.0, diameter_max_m=5.0)
        assert ca.is_noteworthy is False


class TestCNEOSClientParsing:
    """Test CNEOSCloseApproachClient response parsing (no network calls)."""

    def test_parse_approaches_empty(self):
        """Test parsing empty response."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_no_data(self):
        """Test parsing response with count but no data key."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({'count': 0})
        assert result == []

    def test_parse_approaches_valid(self):
        """Test parsing a valid API response."""
        client = CNEOSCloseApproachClient()
        data = {
            'fields': ['des', 'orbit_id', 'cd', 'dist', 'v_rel', 'h', 'diameter_min', 'diameter_max'],
            'data': [
                ['2026 FU', '1', '2026-Mar-22 09:30', '0.00245', '12.5', '26.0', '0.008', '0.018'],
                ['2010 RA91', '45', '2026-Mar-22 14:00', '0.00750', '8.3', '22.5', '0.064', '0.210'],
            ]
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 2

        first = approaches[0]
        assert first.designation == '2026 FU'
        assert abs(first.distance_au - 0.00245) < 0.0001
        assert abs(first.velocity_km_s - 12.5) < 0.1
        assert first.absolute_magnitude == 26.0
        assert first.diameter_min_m == 8.0  # 0.008 km * 1000
        assert first.diameter_max_m == 18.0  # 0.018 km * 1000

    def test_parse_approaches_missing_optional_fields(self):
        """Test parsing with only required fields."""
        client = CNEOSCloseApproachClient()
        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['2026 XX', '2026-Mar-25 12:00', '0.01', '15.0'],
            ]
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 1
        assert approaches[0].designation == '2026 XX'
        assert approaches[0].absolute_magnitude is None
        assert approaches[0].diameter_min_m is None

    def test_parse_approaches_bad_row_skipped(self):
        """Test that rows with missing required fields are skipped."""
        client = CNEOSCloseApproachClient()
        data = {
            'fields': ['des', 'cd', 'dist', 'v_rel', 'h'],
            'data': [
                ['2026 FU', '2026-Mar-22 09:30', '0.00245', '12.5', '26.0'],
                ['', '', '', '', ''],  # Empty row
                ['2026 FK', '2026-Mar-23 10:00', '0.005', '9.0', '25.0'],
            ]
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 2  # Empty row skipped

    def test_parse_ca_datetime_formats(self):
        """Test parsing various date formats from API."""
        client = CNEOSCloseApproachClient()

        # Format: "2026-Mar-22 09:30"
        dt = client._parse_ca_datetime("2026-Mar-22 09:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22
        assert dt.hour == 9
        assert dt.minute == 30

        # Format: "2026-03-22 09:30"
        dt = client._parse_ca_datetime("2026-03-22 09:30")
        assert dt.year == 2026

        # Format: "2026-Mar-22" (date only)
        dt = client._parse_ca_datetime("2026-Mar-22")
        assert dt.day == 22

    def test_get_field_safety(self):
        """Test safe field access from rows."""
        client = CNEOSCloseApproachClient()
        row = ['A', 'B', 'C']
        field_map = {'a': 0, 'b': 1, 'c': 2, 'd': 5}

        assert client._get_field(row, field_map, 'a', '') == 'A'
        assert client._get_field(row, field_map, 'd', 'default') == 'default'  # Out of bounds
        assert client._get_field(row, field_map, 'missing', 'x') == 'x'  # Not in map

    def test_parse_float(self):
        """Test float parsing edge cases."""
        client = CNEOSCloseApproachClient()

        assert client._parse_float('12.5') == 12.5
        assert client._parse_float('0') == 0.0
        assert client._parse_float(None) is None
        assert client._parse_float('') is None
        assert client._parse_float('not-a-number') is None


class TestCNEOSClientAsync:
    """Test CNEOSCloseApproachClient async methods with mocked HTTP."""

    @pytest.mark.asyncio
    async def test_fetch_close_approaches_success(self):
        """Test successful API fetch."""
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value={
            'fields': ['des', 'orbit_id', 'cd', 'dist', 'v_rel', 'h'],
            'data': [
                ['2026 FU', '1', '2026-Mar-22 09:30', '0.00245', '12.5', '26.0'],
            ]
        })
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=False)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)

        client = CNEOSCloseApproachClient(session=mock_session)
        approaches = await client.fetch_close_approaches()

        assert len(approaches) == 1
        assert approaches[0].designation == '2026 FU'

    @pytest.mark.asyncio
    async def test_fetch_close_approaches_error(self):
        """Test API error handling."""
        import aiohttp
        mock_session = AsyncMock()
        mock_session.get = MagicMock(side_effect=aiohttp.ClientError("Connection failed"))

        client = CNEOSCloseApproachClient(session=mock_session)
        approaches = await client.fetch_close_approaches()
        assert approaches == []

    @pytest.mark.asyncio
    async def test_fetch_recent_and_upcoming(self):
        """Test combined past/future fetch."""
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value={
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['2026 EG1', '2026-Mar-12 08:00', '0.00083', '15.0'],
                ['2026 FU', '2026-Mar-22 09:30', '0.00245', '12.5'],
            ]
        })
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=False)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)

        client = CNEOSCloseApproachClient(session=mock_session)
        approaches = await client.fetch_recent_and_upcoming(days_back=14, days_forward=7)
        assert len(approaches) == 2

    @pytest.mark.asyncio
    async def test_close_own_session(self):
        """Test that owned sessions are closed properly."""
        client = CNEOSCloseApproachClient()
        session = await client._get_session()
        assert client._session is not None

        await client.close()
        assert client._session is None

    @pytest.mark.asyncio
    async def test_external_session_not_closed(self):
        """Test that externally-provided sessions are not closed."""
        mock_session = AsyncMock()
        client = CNEOSCloseApproachClient(session=mock_session)

        await client.close()
        mock_session.close.assert_not_called()


class TestNEOThreatLevel:
    """Test NEOThreatLevel enum."""

    def test_enum_values(self):
        assert NEOThreatLevel.NONE.value == "none"
        assert NEOThreatLevel.WATCH.value == "watch"
        assert NEOThreatLevel.CLOSE.value == "close"
        assert NEOThreatLevel.VERY_CLOSE.value == "very_close"


class TestConvenienceFunctions:
    """Test module-level convenience functions."""

    @pytest.mark.asyncio
    async def test_fetch_upcoming_neos(self):
        """Test convenience function creates and closes client."""
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value={'fields': ['des', 'cd', 'dist', 'v_rel'], 'data': []})
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=False)

        with patch('services.meteor_tracking.neo_client.aiohttp.ClientSession') as mock_cls:
            mock_session_instance = AsyncMock()
            mock_session_instance.get = MagicMock(return_value=mock_response)
            mock_session_instance.close = AsyncMock()
            mock_cls.return_value = mock_session_instance

            result = await fetch_upcoming_neos(days=7)
            assert isinstance(result, list)

    @pytest.mark.asyncio
    async def test_fetch_noteworthy_neos(self):
        """Test noteworthy filter function."""
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value={
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['2026 FU', '2026-Mar-22 09:30', '0.00245', '12.5'],  # ~0.95 LD = noteworthy
                ['2026 FK', '2026-Mar-23 10:00', '0.05', '9.0'],      # ~19.5 LD = not noteworthy
            ]
        })
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=False)

        with patch('services.meteor_tracking.neo_client.aiohttp.ClientSession') as mock_cls:
            mock_session_instance = AsyncMock()
            mock_session_instance.get = MagicMock(return_value=mock_response)
            mock_session_instance.close = AsyncMock()
            mock_cls.return_value = mock_session_instance

            result = await fetch_noteworthy_neos(days=7)
            assert isinstance(result, list)
            # Only the close one should be noteworthy
            assert all(a.is_noteworthy for a in result)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
