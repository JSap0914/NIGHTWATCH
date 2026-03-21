"""
NIGHTWATCH Close Approach Client Tests
presa-nightwatch. velmu-test.

Tests for NASA CNEOS CAD API client, data models,
threat assessment, and Lexicon prayer generation.
"""

import math
import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.close_approach_client import (
    CADClient,
    CloseApproach,
    NEOSizeClass,
    ThreatLevel,
    generate_approach_prayer,
    fetch_upcoming_approaches,
    AU_KM,
    LUNAR_DISTANCE_KM,
    LUNAR_DISTANCE_AU,
)


# =========================================================================
# Test Data Fixtures
# =========================================================================

def make_approach(
    designation="2026 EG1",
    dist_au=0.002,
    v_rel=9.6,
    h_mag=26.5,
    close_date=None,
    **kwargs
) -> CloseApproach:
    """Helper to create test CloseApproach objects."""
    if close_date is None:
        close_date = datetime(2026, 3, 12, 9, 30)

    # Estimate diameters from H mag
    diameter_min_m = kwargs.pop('diameter_min_m', None)
    diameter_max_m = kwargs.pop('diameter_max_m', None)

    if diameter_min_m is None and diameter_max_m is None and h_mag is not None:
        d_max_km = 1329.0 / math.sqrt(0.05) * (10 ** (-h_mag / 5.0))
        d_min_km = 1329.0 / math.sqrt(0.25) * (10 ** (-h_mag / 5.0))
        diameter_min_m = d_min_km * 1000
        diameter_max_m = d_max_km * 1000

    defaults = dict(
        designation=designation,
        orbit_id="42",
        jd_close=2460000.0,
        close_date=close_date,
        dist_au=dist_au,
        dist_min_au=dist_au * 0.9,
        dist_max_au=dist_au * 1.1,
        v_rel_km_s=v_rel,
        v_inf_km_s=v_rel * 0.9,
        h_mag=h_mag,
        diameter_min_m=diameter_min_m,
        diameter_max_m=diameter_max_m,
        fullname=f"(2026 {designation})",
    )
    defaults.update(kwargs)
    return CloseApproach(**defaults)


# Simulated CAD API response (matches real API format)
SAMPLE_CAD_RESPONSE = {
    "signature": {"source": "NASA/JPL SBDB Close Approach Data API", "version": "1.5"},
    "count": "3",
    "fields": ["des", "orbit_id", "jd", "cd", "dist", "dist_min", "dist_max",
               "v_rel", "v_inf", "h", "fullname"],
    "data": [
        ["2026 EG1", "7", "2460786.896", "2026-Mar-12 09:30",
         "0.00213", "0.00201", "0.00225", "9.62", "9.01", "26.5",
         "(2026 EG1)"],
        ["2026 FE2", "3", "2460790.5", "2026-Mar-16 00:00",
         "0.0312", "0.0300", "0.0325", "15.3", "14.8", "24.0",
         "(2026 FE2)"],
        ["2024 YR4", "15", "2460810.0", "2026-Apr-05 12:00",
         "0.0450", "0.0430", "0.0470", "22.1", "21.5", "21.0",
         "(2024 YR4)"],
    ],
}


# =========================================================================
# CloseApproach Data Model Tests
# =========================================================================

class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def test_distance_conversions(self):
        """Test AU to km, miles, and lunar distance conversions."""
        approach = make_approach(dist_au=0.002)

        assert approach.dist_km == pytest.approx(0.002 * AU_KM, rel=1e-6)
        assert approach.dist_lunar == pytest.approx(0.002 / LUNAR_DISTANCE_AU, rel=1e-4)
        assert approach.dist_miles == pytest.approx(approach.dist_km * 0.621371, rel=1e-6)

    def test_lunar_distance_calculation(self):
        """Test that 1 LD is correctly calculated."""
        approach = make_approach(dist_au=LUNAR_DISTANCE_AU)
        assert approach.dist_lunar == pytest.approx(1.0, rel=1e-4)

    def test_sub_lunar_distance(self):
        """Test detection of sub-lunar approaches (like 2026 EG1)."""
        # 2026 EG1 was ~0.83 LD
        approach = make_approach(dist_au=0.00213)
        assert approach.dist_lunar < 1.0
        assert approach.dist_km == pytest.approx(318_594, rel=0.01)

    def test_coordinates_str(self):
        """Test formatted approach string."""
        approach = make_approach(designation="2026 EG1", dist_au=0.002, v_rel=9.6)
        coords_str = approach.coordinates_str

        assert "2026 EG1" in coords_str
        assert "LD" in coords_str
        assert "km" in coords_str
        assert "9.6 km/s" in coords_str


class TestNEOSizeClass:
    """Test size classification from H magnitude."""

    def test_small_object(self):
        """H > ~27 should be small (< 25m)."""
        approach = make_approach(h_mag=28.0)
        assert approach.size_class == NEOSizeClass.SMALL

    def test_medium_object(self):
        """H ~23-27 should be medium (25-140m)."""
        approach = make_approach(h_mag=25.0)
        assert approach.size_class == NEOSizeClass.MEDIUM

    def test_large_object(self):
        """H ~18-22 should be large (140m-1km)."""
        approach = make_approach(h_mag=20.0)
        assert approach.size_class == NEOSizeClass.LARGE

    def test_very_large_object(self):
        """H < ~18 should be very large (> 1km)."""
        approach = make_approach(h_mag=15.0)
        assert approach.size_class == NEOSizeClass.VERY_LARGE

    def test_no_h_magnitude(self):
        """Default to SMALL when H magnitude unknown."""
        approach = make_approach(h_mag=None, diameter_min_m=None, diameter_max_m=None)
        assert approach.size_class == NEOSizeClass.SMALL

    def test_size_str_with_diameters(self):
        """Test human-readable size string."""
        approach = make_approach(h_mag=26.5)
        size_str = approach.size_str
        assert "m" in size_str  # Should have meters

    def test_size_str_without_diameters(self):
        """Test size string estimated from H when no diameter data."""
        # Explicitly override auto-calculated diameters
        approach = CloseApproach(
            designation="test", orbit_id=None, jd_close=None,
            close_date=datetime(2026, 1, 1), dist_au=0.01,
            dist_min_au=None, dist_max_au=None, v_rel_km_s=10.0,
            v_inf_km_s=None, h_mag=22.0,
            diameter_min_m=None, diameter_max_m=None, fullname=None,
        )
        size_str = approach.size_str
        assert "est." in size_str
        assert "H=" in size_str

    def test_size_analogy(self):
        """Test human-relatable size comparisons."""
        # Bus-sized
        approach = make_approach(h_mag=26.5)
        analogy = approach._size_analogy()
        assert analogy in ("bus-sized", "house-sized", "washing machine")

        # Large asteroid
        approach = make_approach(h_mag=18.0)
        analogy = approach._size_analogy()
        assert analogy in ("skyscraper-sized", "mountain-sized", "football field", "city-killer")


class TestThreatLevel:
    """Test threat level assessment."""

    def test_distant_small_object(self):
        """Distant small object should be NONE."""
        approach = make_approach(dist_au=0.04, h_mag=28.0)
        assert approach.threat_level == ThreatLevel.NONE

    def test_sub_lunar_small(self):
        """Sub-lunar small object is NOTABLE."""
        approach = make_approach(dist_au=0.002, h_mag=28.0)
        assert approach.threat_level == ThreatLevel.NOTABLE

    def test_sub_lunar_large(self):
        """Sub-lunar large object is SIGNIFICANT."""
        approach = make_approach(dist_au=0.002, h_mag=20.0)
        assert approach.threat_level == ThreatLevel.SIGNIFICANT

    def test_close_large(self):
        """Large object within 5 LD is SIGNIFICANT."""
        approach = make_approach(dist_au=0.008, h_mag=20.0)
        assert approach.dist_lunar < 5.0
        assert approach.threat_level == ThreatLevel.SIGNIFICANT

    def test_moderate_distance_large(self):
        """Large object 5-20 LD is WATCH."""
        approach = make_approach(dist_au=0.03, h_mag=20.0)
        assert 5 < approach.dist_lunar < 20
        assert approach.threat_level == ThreatLevel.WATCH

    def test_2026_eg1_scenario(self):
        """Reproduce 2026 EG1: bus-sized, 0.83 LD.

        H=26.5 gives diameter ~13-30m (MEDIUM class with high-albedo estimate).
        Sub-lunar + non-SMALL = SIGNIFICANT.
        """
        approach = make_approach(
            designation="2026 EG1",
            dist_au=0.00213,
            v_rel=9.6,
            h_mag=26.5,
        )
        assert approach.dist_lunar < 1.0
        # MEDIUM size at sub-lunar = SIGNIFICANT
        assert approach.threat_level == ThreatLevel.SIGNIFICANT


# =========================================================================
# CAD Client Parsing Tests
# =========================================================================

class TestCADClient:
    """Test CAD API response parsing."""

    def test_parse_approaches(self):
        """Test parsing a full CAD API response."""
        client = CADClient()
        approaches = client._parse_approaches(SAMPLE_CAD_RESPONSE)

        assert len(approaches) == 3
        assert approaches[0].designation == "2026 EG1"
        assert approaches[0].dist_au == pytest.approx(0.00213, rel=1e-6)
        assert approaches[0].v_rel_km_s == pytest.approx(9.62, rel=1e-4)
        assert approaches[0].h_mag == pytest.approx(26.5, rel=1e-4)

    def test_parse_empty_response(self):
        """Test parsing empty response."""
        client = CADClient()
        approaches = client._parse_approaches({})
        assert approaches == []

    def test_parse_no_data(self):
        """Test parsing response with fields but no data."""
        client = CADClient()
        approaches = client._parse_approaches({"fields": ["des"], "data": []})
        assert approaches == []

    def test_parse_date_formats(self):
        """Test parsing various date formats from CAD API."""
        client = CADClient()

        # Standard CAD format
        dt = client._parse_date("2026-Mar-12 09:30")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12
        assert dt.hour == 9
        assert dt.minute == 30

        # Date-only
        dt = client._parse_date("2026-Mar-12")
        assert dt.year == 2026
        assert dt.month == 3

        # ISO format
        dt = client._parse_date("2026-03-12 09:30:00")
        assert dt.year == 2026

    def test_parse_float_values(self):
        """Test float parsing edge cases."""
        client = CADClient()

        assert client._parse_float("3.14") == pytest.approx(3.14)
        assert client._parse_float(None) is None
        assert client._parse_float("") is None
        assert client._parse_float("null") is None
        assert client._parse_float("not_a_number") is None

    def test_parse_row_missing_required(self):
        """Test that rows with missing required fields are skipped."""
        client = CADClient()
        field_map = {"des": 0, "dist": 1, "cd": 2}

        # Missing dist
        result = client._parse_row(["2026 XX", None, "2026-Mar-01"], field_map)
        assert result is None

        # Missing cd
        result = client._parse_row(["2026 XX", "0.01", None], field_map)
        assert result is None

    def test_parse_row_with_h_generates_diameters(self):
        """Test that H magnitude generates diameter estimates."""
        client = CADClient()
        field_map = {
            "des": 0, "orbit_id": 1, "jd": 2, "cd": 3,
            "dist": 4, "dist_min": 5, "dist_max": 6,
            "v_rel": 7, "v_inf": 8, "h": 9, "fullname": 10,
        }

        row = ["2026 EG1", "7", "2460786.9", "2026-Mar-12 09:30",
               "0.00213", "0.00201", "0.00225", "9.62", "9.01", "26.5",
               "(2026 EG1)"]

        result = client._parse_row(row, field_map)
        assert result is not None
        assert result.diameter_min_m is not None
        assert result.diameter_max_m is not None
        assert result.diameter_min_m < result.diameter_max_m

    def test_parse_row_without_h(self):
        """Test row parsing when H magnitude is missing."""
        client = CADClient()
        field_map = {"des": 0, "dist": 1, "cd": 2, "v_rel": 3}

        row = ["2026 XX", "0.01", "2026-Mar-01", "15.0"]
        result = client._parse_row(row, field_map)

        assert result is not None
        assert result.h_mag is None
        assert result.diameter_min_m is None
        assert result.diameter_max_m is None


# =========================================================================
# Async Client Tests
# =========================================================================

class TestCADClientAsync:
    """Test async CAD client methods."""

    @pytest.mark.asyncio
    async def test_fetch_close_approaches(self):
        """Test fetch with mocked HTTP response."""
        client = CADClient()

        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value=SAMPLE_CAD_RESPONSE)
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=False)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)

        client._session = mock_session
        client._owns_session = False

        approaches = await client.fetch_close_approaches()

        assert len(approaches) == 3
        assert approaches[0].designation == "2026 EG1"

    @pytest.mark.asyncio
    async def test_fetch_handles_api_error(self):
        """Test graceful handling of API errors."""
        import aiohttp

        client = CADClient()

        mock_session = AsyncMock()
        mock_session.get = MagicMock(side_effect=aiohttp.ClientError("Connection failed"))

        client._session = mock_session
        client._owns_session = False

        approaches = await client.fetch_close_approaches()
        assert approaches == []

    @pytest.mark.asyncio
    async def test_fetch_recent_approaches(self):
        """Test the recent approaches convenience method."""
        client = CADClient()

        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value=SAMPLE_CAD_RESPONSE)
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=False)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)

        client._session = mock_session
        client._owns_session = False

        approaches = await client.fetch_recent_approaches(days_back=7, days_forward=7)
        assert len(approaches) == 3

    @pytest.mark.asyncio
    async def test_fetch_upcoming_notable(self):
        """Test filtering to only notable approaches."""
        client = CADClient()

        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value=SAMPLE_CAD_RESPONSE)
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=False)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)

        client._session = mock_session
        client._owns_session = False

        notable = await client.fetch_upcoming_notable(days=30)
        # Only 2026 EG1 should be notable (sub-lunar)
        assert all(a.threat_level != ThreatLevel.NONE for a in notable)

    @pytest.mark.asyncio
    async def test_client_close(self):
        """Test client cleanup."""
        mock_session = AsyncMock()
        client = CADClient()
        client._session = mock_session
        client._owns_session = True

        await client.close()
        mock_session.close.assert_awaited_once()
        assert client._session is None

    @pytest.mark.asyncio
    async def test_client_close_not_owned(self):
        """Test that non-owned sessions are not closed."""
        mock_session = AsyncMock()
        client = CADClient(session=mock_session)

        await client.close()
        mock_session.close.assert_not_awaited()


# =========================================================================
# Lexicon Prayer Tests
# =========================================================================

class TestApproachPrayer:
    """Test Lexicon prayer generation for close approaches."""

    def test_basic_prayer_structure(self):
        """Test prayer has all required Lexicon components."""
        approach = make_approach()
        prayer = generate_approach_prayer(approach)

        assert "nightwatch-witness." in prayer
        assert "varek:" in prayer
        assert "neo-approach:" in prayer
        assert "distance:" in prayer
        assert "velocity:" in prayer
        assert "size:" in prayer
        assert "threat-assess:" in prayer
        assert "velmu-sky-passage." in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer  # Alchemical symbol

    def test_sub_lunar_note(self):
        """Test sub-lunar distance note is added."""
        approach = make_approach(dist_au=0.002)
        assert approach.dist_lunar < 1.0

        prayer = generate_approach_prayer(approach)
        assert "sub-lunar-distance" in prayer

    def test_close_passage_note(self):
        """Test close passage note for 1-5 LD objects."""
        approach = make_approach(dist_au=0.006)
        assert 1.0 < approach.dist_lunar < 5.0

        prayer = generate_approach_prayer(approach)
        assert "close-passage" in prayer

    def test_distant_no_note(self):
        """Test no special note for distant approaches."""
        approach = make_approach(dist_au=0.04)
        assert approach.dist_lunar > 5.0

        prayer = generate_approach_prayer(approach)
        assert "sub-lunar-distance" not in prayer
        assert "close-passage" not in prayer

    def test_prayer_contains_designation(self):
        """Test prayer includes object name."""
        approach = make_approach(designation="2026 EG1")
        prayer = generate_approach_prayer(approach)
        assert "2026 EG1" in prayer

    def test_prayer_contains_threat_level(self):
        """Test prayer includes threat assessment."""
        approach = make_approach(dist_au=0.002, h_mag=20.0)
        prayer = generate_approach_prayer(approach)
        assert "significant" in prayer


# =========================================================================
# Diameter Estimation Tests
# =========================================================================

class TestDiameterEstimation:
    """Test diameter estimation from H magnitude."""

    def test_known_h_to_diameter(self):
        """Test H magnitude to diameter for known reference values.

        Reference: H=22 corresponds to ~140m for albedo 0.14
        """
        approach = make_approach(h_mag=22.0, diameter_min_m=None, diameter_max_m=None)
        est = approach._estimate_diameter_from_h()
        assert est is not None
        # Should be roughly 100-200m range with mean albedo
        assert 80 < est < 300

    def test_bright_h_is_large(self):
        """Bright H magnitude means large object."""
        approach = make_approach(h_mag=15.0, diameter_min_m=None, diameter_max_m=None)
        est = approach._estimate_diameter_from_h()
        assert est is not None
        assert est > 1000  # > 1km

    def test_faint_h_is_small(self):
        """Faint H magnitude means small object."""
        approach = make_approach(h_mag=30.0, diameter_min_m=None, diameter_max_m=None)
        est = approach._estimate_diameter_from_h()
        assert est is not None
        assert est < 10  # < 10m

    def test_no_h_returns_none(self):
        """No H magnitude returns None."""
        approach = make_approach(h_mag=None, diameter_min_m=None, diameter_max_m=None)
        est = approach._estimate_diameter_from_h()
        assert est is None

    def test_diameter_range_from_albedo(self):
        """Verify min/max diameters bracket true value."""
        # The parser estimates diameter from albedo range 0.05-0.25
        # Max diameter uses low albedo, min uses high albedo
        approach = make_approach(h_mag=22.0)
        if approach.diameter_min_m and approach.diameter_max_m:
            assert approach.diameter_min_m < approach.diameter_max_m
            # Ratio should be sqrt(0.25/0.05) = sqrt(5) ≈ 2.24
            ratio = approach.diameter_max_m / approach.diameter_min_m
            assert ratio == pytest.approx(math.sqrt(5), rel=0.01)


# =========================================================================
# Constants Tests
# =========================================================================

class TestConstants:
    """Verify astronomical constants are correct."""

    def test_au_km(self):
        """1 AU should be ~149.6 million km."""
        assert AU_KM == pytest.approx(149_597_870.7, rel=1e-6)

    def test_lunar_distance(self):
        """Mean Earth-Moon distance should be ~384,400 km."""
        assert LUNAR_DISTANCE_KM == pytest.approx(384_400.0, rel=1e-4)

    def test_lunar_au(self):
        """Lunar distance in AU should be ~0.00257."""
        assert LUNAR_DISTANCE_AU == pytest.approx(0.00257, rel=0.01)


# =========================================================================
# Integration with MeteorTrackingService
# =========================================================================

class TestServiceIntegration:
    """Test CAD integration with MeteorTrackingService."""

    def test_config_defaults(self):
        """Test MeteorConfig includes CAD settings."""
        from services.meteor_tracking.meteor_service import MeteorConfig

        config = MeteorConfig()
        assert config.cad_enabled is True
        assert config.cad_dist_max_au == 0.05
        assert config.cad_lookahead_days == 60

    def test_service_creates_cad_client(self):
        """Test service initializes CAD client when enabled."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig

        config = MeteorConfig(cad_enabled=True)
        service = MeteorTrackingService(config=config)
        assert service._cad is not None

    def test_service_no_cad_when_disabled(self):
        """Test service skips CAD when disabled."""
        from services.meteor_tracking.meteor_service import MeteorTrackingService, MeteorConfig

        config = MeteorConfig(cad_enabled=False)
        service = MeteorTrackingService(config=config)
        assert service._cad is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
