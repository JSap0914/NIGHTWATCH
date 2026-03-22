"""
NIGHTWATCH NEO Close Approach Client Tests
Tests for neo_client.py and hourly_scan.py modules.

presa-nightwatch. velmu-test.
"""

import pytest
import json
from datetime import datetime, date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NASACloseApproachClient,
    AU_KM,
    LUNAR_DIST_KM,
    _size_category_from_km,
    fetch_upcoming_approaches,
)

# Import test fixtures
from tests.fixtures.mock_neo_data import (
    MOCK_CAD_RESPONSE,
    MOCK_CAD_WITH_DIAMETER,
    MOCK_CAD_EMPTY_RESPONSE,
    MOCK_MALFORMED_RESPONSE,
    MOCK_MISSING_FIELDS,
    MOCK_EMPTY_OBJECT,
)


class TestCloseApproach:
    """Test CloseApproach dataclass properties and methods."""

    def _make_approach(self, **overrides) -> CloseApproach:
        """Create a CloseApproach with sensible defaults."""
        defaults = {
            'designation': '2026 FG3',
            'orbit_id': '12',
            'jd_close': 2460826.1042,
            'approach_date': datetime(2026, 3, 22, 14, 30),
            'distance_au': 0.00234,
            'distance_min_au': 0.00201,
            'distance_max_au': 0.00267,
            'velocity_relative_km_s': 8.42,
            'velocity_infinity_km_s': 7.91,
            'absolute_magnitude_h': 28.1,
            'estimated_diameter_min_km': None,
            'estimated_diameter_max_km': None,
            'body': 'Earth',
        }
        defaults.update(overrides)
        return CloseApproach(**defaults)

    def test_distance_km(self):
        """Test AU to km conversion."""
        a = self._make_approach(distance_au=1.0)
        assert abs(a.distance_km - AU_KM) < 1.0

    def test_distance_lunar(self):
        """Test AU to lunar distance conversion."""
        a = self._make_approach(distance_au=0.00257)
        # 0.00257 AU * 149597870.7 / 384400 ≈ 1.0 LD
        assert 0.9 < a.distance_lunar < 1.1

    def test_distance_lunar_close(self):
        """Test very close approach distance."""
        a = self._make_approach(distance_au=0.00098)
        assert a.distance_lunar < 1.0  # Sub-lunar distance

    def test_is_potentially_hazardous_true(self):
        """Test PHA detection for large close object."""
        a = self._make_approach(
            absolute_magnitude_h=20.1,  # H < 22 (large)
            distance_au=0.03,           # < 0.05 AU
        )
        assert a.is_potentially_hazardous is True

    def test_is_potentially_hazardous_false_dim(self):
        """Test PHA false for small (dim) object."""
        a = self._make_approach(
            absolute_magnitude_h=28.0,  # H > 22 (small)
            distance_au=0.01,
        )
        assert a.is_potentially_hazardous is False

    def test_is_potentially_hazardous_false_far(self):
        """Test PHA false for distant large object."""
        a = self._make_approach(
            absolute_magnitude_h=20.0,
            distance_au=0.06,  # > 0.05 AU
        )
        assert a.is_potentially_hazardous is False

    def test_is_potentially_hazardous_no_magnitude(self):
        """Test PHA false when no magnitude data."""
        a = self._make_approach(absolute_magnitude_h=None)
        assert a.is_potentially_hazardous is False

    def test_size_category_with_diameter(self):
        """Test size category from diameter data."""
        a = self._make_approach(estimated_diameter_max_km=0.030)
        assert "medium" in a.size_category

    def test_size_category_from_magnitude(self):
        """Test size category estimated from H magnitude."""
        a = self._make_approach(
            absolute_magnitude_h=28.0,
            estimated_diameter_max_km=None,
        )
        cat = a.size_category
        assert cat != "unknown"

    def test_size_category_unknown(self):
        """Test unknown size when no data."""
        a = self._make_approach(
            absolute_magnitude_h=None,
            estimated_diameter_max_km=None,
        )
        assert a.size_category == "unknown"

    def test_threat_level_routine(self):
        """Test routine threat for distant object."""
        a = self._make_approach(distance_au=0.06)
        assert a.threat_level == "routine"

    def test_threat_level_notable(self):
        """Test notable threat for moderately close object."""
        a = self._make_approach(distance_au=0.02)
        assert a.threat_level == "notable"

    def test_threat_level_close(self):
        """Test close threat."""
        a = self._make_approach(distance_au=0.005)
        assert a.threat_level == "close"

    def test_threat_level_very_close(self):
        """Test very close threat."""
        a = self._make_approach(distance_au=0.0005)
        assert a.threat_level == "very-close"

    def test_approach_id(self):
        """Test unique approach ID generation."""
        a = self._make_approach(
            designation='2026 FG3',
            approach_date=datetime(2026, 3, 22, 14, 30),
        )
        assert a.approach_id == "2026 FG3_20260322"

    def test_coordinates_str(self):
        """Test distance formatting for display."""
        a = self._make_approach(distance_au=0.00234)
        s = a.coordinates_str
        assert "LD" in s
        assert "km" in s

    def test_to_lexicon(self):
        """Test Lexicon format output."""
        a = self._make_approach()
        lex = a.to_lexicon()
        assert "neo-approach: 2026 FG3" in lex
        assert "varek:" in lex
        assert "distance:" in lex
        assert "velocity:" in lex
        assert "size:" in lex
        assert "threat:" in lex

    def test_to_lexicon_pha(self):
        """Test Lexicon format includes PHA flag."""
        a = self._make_approach(
            absolute_magnitude_h=19.0,
            distance_au=0.03,
        )
        lex = a.to_lexicon()
        assert "pha: yes" in lex


class TestSizeCategory:
    """Test the size category helper function."""

    def test_tiny(self):
        assert "tiny" in _size_category_from_km(0.0005)

    def test_small(self):
        assert "small" in _size_category_from_km(0.005)

    def test_medium(self):
        assert "medium" in _size_category_from_km(0.030)

    def test_large(self):
        assert "large" in _size_category_from_km(0.100)

    def test_very_large(self):
        assert "very-large" in _size_category_from_km(0.500)

    def test_massive(self):
        assert "massive" in _size_category_from_km(2.0)


class TestNASACloseApproachClientParsing:
    """Test parsing of API responses (no network calls)."""

    def test_parse_standard_response(self):
        """Test parsing a realistic CAD API response."""
        client = NASACloseApproachClient()
        approaches = client._parse_approaches(MOCK_CAD_RESPONSE)

        assert len(approaches) == 6

        # Check first approach (2026 FG3 - very close)
        a = approaches[0]
        assert a.designation == "2026 FG3"
        assert a.distance_au == 0.00234
        assert a.velocity_relative_km_s == 8.42
        assert a.absolute_magnitude_h == 28.1

    def test_parse_with_diameter(self):
        """Test parsing response with diameter fields."""
        client = NASACloseApproachClient()
        approaches = client._parse_approaches(MOCK_CAD_WITH_DIAMETER)

        assert len(approaches) == 2
        assert approaches[0].estimated_diameter_min_km == 0.025
        assert approaches[0].estimated_diameter_max_km == 0.056
        assert approaches[1].estimated_diameter_min_km == 0.100

    def test_parse_empty_response(self):
        """Test parsing empty API response."""
        client = NASACloseApproachClient()
        approaches = client._parse_approaches(MOCK_CAD_EMPTY_RESPONSE)
        assert approaches == []

    def test_parse_malformed_response(self):
        """Test handling of malformed API response."""
        client = NASACloseApproachClient()
        approaches = client._parse_approaches(MOCK_MALFORMED_RESPONSE)
        assert approaches == []

    def test_parse_missing_fields(self):
        """Test handling of response with missing fields key."""
        client = NASACloseApproachClient()
        approaches = client._parse_approaches(MOCK_MISSING_FIELDS)
        assert approaches == []

    def test_parse_empty_object(self):
        """Test handling of empty response object."""
        client = NASACloseApproachClient()
        approaches = client._parse_approaches(MOCK_EMPTY_OBJECT)
        assert approaches == []

    def test_parse_date_formats(self):
        """Test various date format parsing."""
        client = NASACloseApproachClient()

        # Standard CAD format
        dt = client._parse_date("2026-Mar-22 14:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 22

        # ISO format
        dt = client._parse_date("2026-03-22 14:30")
        assert dt.year == 2026

        # Date only
        dt = client._parse_date("2026-03-22")
        assert dt.year == 2026

    def test_parse_approaches_sorted(self):
        """Test that parsed approaches preserve order from API."""
        client = NASACloseApproachClient()
        approaches = client._parse_approaches(MOCK_CAD_RESPONSE)

        # First should be 2026 FG3 (closest)
        assert approaches[0].designation == "2026 FG3"

    def test_safe_float_none(self):
        """Test safe_float with None values."""
        client = NASACloseApproachClient()
        assert client._safe_float(["val"], {}, 'missing') is None
        assert client._safe_float([None], {'f': 0}, 'f') is None
        assert client._safe_float([''], {'f': 0}, 'f') is None

    def test_safe_float_valid(self):
        """Test safe_float with valid values."""
        client = NASACloseApproachClient()
        assert client._safe_float(['3.14'], {'f': 0}, 'f') == 3.14

    def test_safe_str(self):
        """Test safe_str extraction."""
        client = NASACloseApproachClient()
        assert client._safe_str(['hello'], {'f': 0}, 'f') == 'hello'
        assert client._safe_str([None], {'f': 0}, 'f') is None
        assert client._safe_str([''], {'f': 0}, 'f') is None


class TestNASACloseApproachClientNetwork:
    """Test network-dependent client methods with mocking."""

    @pytest.mark.asyncio
    async def test_fetch_close_approaches_success(self):
        """Test successful API fetch."""
        client = NASACloseApproachClient()

        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value=MOCK_CAD_RESPONSE)
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=None)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)
        client._session = mock_session
        client._owns_session = False

        approaches = await client.fetch_close_approaches()
        assert len(approaches) == 6
        assert approaches[0].designation == "2026 FG3"

    @pytest.mark.asyncio
    async def test_fetch_close_approaches_error(self):
        """Test API fetch with network error."""
        import aiohttp

        client = NASACloseApproachClient()

        mock_session = AsyncMock()
        mock_session.get = MagicMock(
            side_effect=aiohttp.ClientError("Connection refused")
        )
        client._session = mock_session
        client._owns_session = False

        approaches = await client.fetch_close_approaches()
        assert approaches == []

    @pytest.mark.asyncio
    async def test_fetch_today(self):
        """Test fetch_today convenience method."""
        client = NASACloseApproachClient()

        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value=MOCK_CAD_EMPTY_RESPONSE)
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=None)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)
        client._session = mock_session
        client._owns_session = False

        approaches = await client.fetch_today()
        assert approaches == []

    @pytest.mark.asyncio
    async def test_close_session(self):
        """Test session cleanup."""
        client = NASACloseApproachClient()
        mock_session = AsyncMock()
        client._session = mock_session
        client._owns_session = True

        await client.close()
        mock_session.close.assert_called_once()
        assert client._session is None

    @pytest.mark.asyncio
    async def test_close_not_owned_session(self):
        """Test that non-owned sessions are not closed."""
        mock_session = AsyncMock()
        client = NASACloseApproachClient(session=mock_session)

        await client.close()
        mock_session.close.assert_not_called()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
