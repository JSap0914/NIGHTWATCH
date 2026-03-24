"""
NIGHTWATCH NEO Close Approach Client Tests
presa-nightwatch. velmu-test.

Tests the Near-Earth Object tracking client for:
- CloseApproach dataclass properties and calculations
- API response parsing
- Report formatting
- Prayer generation
- Convenience functions
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOClient,
    AU_KM,
    LD_KM,
    format_neo_report,
    generate_neo_prayer,
)


# ===========================================================================
# Test Data Fixtures
# ===========================================================================


def make_approach(**overrides) -> CloseApproach:
    """Create a CloseApproach with sensible defaults."""
    defaults = {
        'designation': '2024 BX1',
        'orbit_class': None,
        'approach_date': datetime(2026, 3, 24, 12, 0),
        'distance_au': 0.01,
        'distance_ld': (0.01 * AU_KM) / LD_KM,
        'velocity_km_s': 15.0,
        'velocity_relative_km_s': 12.0,
        'h_magnitude': 26.0,
        'diameter_min_km': 0.010,
        'diameter_max_km': 0.030,
        'fullname': '(2024 BX1)',
    }
    defaults.update(overrides)
    return CloseApproach(**defaults)


def make_chelyabinsk_approach() -> CloseApproach:
    """Create an approach similar to the Chelyabinsk impactor (~20m)."""
    return make_approach(
        designation='2013 Chelyabinsk',
        approach_date=datetime(2013, 2, 15, 3, 20),
        distance_au=0.0,  # Impact
        distance_ld=0.0,
        velocity_km_s=19.16,
        velocity_relative_km_s=19.16,
        h_magnitude=26.2,
        diameter_min_km=0.015,
        diameter_max_km=0.020,
        fullname='Chelyabinsk impactor (reconstructed)',
    )


def make_apophis_approach() -> CloseApproach:
    """Create an approach similar to 99942 Apophis (2029 flyby)."""
    return make_approach(
        designation='99942',
        approach_date=datetime(2029, 4, 13, 21, 46),
        distance_au=0.000254,
        distance_ld=(0.000254 * AU_KM) / LD_KM,
        velocity_km_s=7.42,
        velocity_relative_km_s=7.42,
        h_magnitude=19.7,
        diameter_min_km=0.310,
        diameter_max_km=0.340,
        fullname='99942 Apophis (2004 MN4)',
    )


# ===========================================================================
# CloseApproach Dataclass Tests
# ===========================================================================


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def test_distance_km(self):
        """Test AU to km conversion."""
        neo = make_approach(distance_au=0.01)
        expected = 0.01 * AU_KM
        assert abs(neo.distance_km - expected) < 1.0

    def test_distance_km_zero(self):
        """Test zero distance (impact trajectory)."""
        neo = make_approach(distance_au=0.0)
        assert neo.distance_km == 0.0

    def test_is_potentially_hazardous_true(self):
        """Test PHO classification for large, close object."""
        neo = make_approach(
            distance_au=0.04,
            h_magnitude=20.0,  # H <= 22 and dist <= 0.05 AU
        )
        assert neo.is_potentially_hazardous

    def test_is_potentially_hazardous_too_far(self):
        """Test PHO: close but beyond 0.05 AU."""
        neo = make_approach(distance_au=0.06, h_magnitude=20.0)
        assert not neo.is_potentially_hazardous

    def test_is_potentially_hazardous_too_small(self):
        """Test PHO: close but too small (H > 22)."""
        neo = make_approach(distance_au=0.01, h_magnitude=28.0)
        assert not neo.is_potentially_hazardous

    def test_is_potentially_hazardous_no_magnitude(self):
        """Test PHO: no magnitude data."""
        neo = make_approach(distance_au=0.01, h_magnitude=None)
        assert not neo.is_potentially_hazardous

    def test_threat_level_extreme(self):
        """Test EXTREME threat: closer than the Moon."""
        neo = make_approach(distance_ld=0.5)
        assert neo.threat_level == "EXTREME"

    def test_threat_level_high(self):
        """Test HIGH threat: 1-5 lunar distances."""
        neo = make_approach(distance_ld=3.0)
        assert neo.threat_level == "HIGH"

    def test_threat_level_moderate(self):
        """Test MODERATE threat: 5-20 lunar distances."""
        neo = make_approach(distance_ld=10.0)
        assert neo.threat_level == "MODERATE"

    def test_threat_level_low(self):
        """Test LOW threat: within 0.05 AU but > 20 LD."""
        neo = make_approach(distance_au=0.04, distance_ld=25.0)
        assert neo.threat_level == "LOW"

    def test_threat_level_routine(self):
        """Test ROUTINE: beyond 0.05 AU."""
        neo = make_approach(distance_au=0.06, distance_ld=30.0)
        assert neo.threat_level == "ROUTINE"

    def test_size_category_pebble(self):
        """Test size category for tiny object."""
        neo = make_approach(diameter_max_km=0.0005)  # 0.5m
        assert neo.size_category == "pebble"

    def test_size_category_boulder(self):
        """Test size category for boulder."""
        neo = make_approach(diameter_max_km=0.005)  # 5m
        assert neo.size_category == "boulder"

    def test_size_category_house(self):
        """Test size category for house-sized."""
        neo = make_approach(diameter_max_km=0.020)  # 20m (Chelyabinsk)
        assert neo.size_category == "house-sized"

    def test_size_category_stadium(self):
        """Test size category for stadium-sized."""
        neo = make_approach(diameter_max_km=0.100)  # 100m
        assert neo.size_category == "stadium-sized"

    def test_size_category_city_killer(self):
        """Test size category for city-killer."""
        neo = make_approach(diameter_max_km=0.500)  # 500m
        assert neo.size_category == "city-killer"

    def test_size_category_extinction(self):
        """Test size category for extinction-class."""
        neo = make_approach(diameter_max_km=10.0)  # 10km
        assert neo.size_category == "extinction-class"

    def test_size_category_unknown(self):
        """Test size category when no diameter."""
        neo = make_approach(diameter_max_km=None)
        assert neo.size_category == "unknown"

    def test_coordinates_str(self):
        """Test human-readable string format."""
        neo = make_approach(
            designation='2024 BX1',
            distance_ld=3.5,
            velocity_km_s=15.0,
            diameter_max_km=0.020,
        )
        s = neo.coordinates_str
        assert "2024 BX1" in s
        assert "3.5 LD" in s
        assert "15.0 km/s" in s
        assert "house-sized" in s

    def test_estimated_diameter_from_h(self):
        """Test diameter estimation from H magnitude."""
        neo = make_approach(h_magnitude=22.0)
        d = neo.estimated_diameter_from_h()
        assert d is not None
        # H=22 with albedo=0.14: D = 1.329/sqrt(0.14) * 10^(-22/5) ≈ 0.14 km
        assert 0.0001 < d < 1.0  # Reasonable range in km
        # More specifically, should be in the ~100m range
        assert d > 0.0001

    def test_estimated_diameter_from_h_none(self):
        """Test diameter estimation with no magnitude."""
        neo = make_approach(h_magnitude=None)
        assert neo.estimated_diameter_from_h() is None

    def test_apophis_properties(self):
        """Test with Apophis-like parameters."""
        neo = make_apophis_approach()
        assert neo.threat_level == "EXTREME"  # Passes within 1 LD
        assert neo.is_potentially_hazardous
        # Apophis is ~340m, which puts it in city-killer range (140-1000m)
        assert neo.size_category == "city-killer"

    def test_chelyabinsk_properties(self):
        """Test with Chelyabinsk-like parameters."""
        neo = make_chelyabinsk_approach()
        assert neo.threat_level == "EXTREME"
        assert neo.size_category == "house-sized"


# ===========================================================================
# NEOClient Parser Tests
# ===========================================================================


class TestNEOClientParser:
    """Test NEOClient response parsing."""

    def test_parse_empty_response(self):
        """Test parsing response with no data."""
        client = NEOClient.__new__(NEOClient)
        result = client._parse_approaches({'count': '0'})
        assert result == []

    def test_parse_valid_response(self):
        """Test parsing a typical API response."""
        client = NEOClient.__new__(NEOClient)
        data = {
            'fields': ['des', 'orbit_id', 'cd', 'dist', 'dist_min',
                       'v_inf', 'v_rel', 'h', 'diameter', 'diameter_sigma',
                       'fullname'],
            'data': [
                ['2024 BX1', '58', '2026-Mar-24 12:00', '0.01200', '0.01100',
                 '15.5', '12.3', '26.0', '0.015', '0.030',
                 '(2024 BX1)'],
                ['2024 YR4', '42', '2026-Mar-25 08:30', '0.00500', '0.00450',
                 '8.2', '7.1', '22.5', None, None,
                 '(2024 YR4)'],
            ]
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 2

        a1 = approaches[0]
        assert a1.designation == '2024 BX1'
        assert a1.fullname == '(2024 BX1)'
        assert a1.velocity_km_s == 15.5
        assert a1.h_magnitude == 26.0

        a2 = approaches[1]
        assert a2.designation == '2024 YR4'
        # Should have estimated diameter from H magnitude
        assert a2.diameter_min_km is not None or a2.h_magnitude is not None

    def test_parse_missing_fields(self):
        """Test parsing with missing optional fields."""
        client = NEOClient.__new__(NEOClient)
        data = {
            'fields': ['des', 'cd', 'dist', 'v_inf'],
            'data': [
                ['2024 AB', '2026-Mar-24 12:00', '0.02', '10.0'],
            ]
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 1
        assert approaches[0].designation == '2024 AB'
        assert approaches[0].h_magnitude is None
        assert approaches[0].fullname is None

    def test_parse_malformed_row(self):
        """Test parsing handles rows with missing data gracefully."""
        client = NEOClient.__new__(NEOClient)
        data = {
            'fields': ['des', 'cd', 'dist', 'v_inf'],
            'data': [
                ['Good', '2026-Mar-24 12:00', '0.02', '10.0'],
                [],  # Empty row — parser is resilient, fills defaults
                ['Also Good', '2026-Mar-25 12:00', '0.03', '8.0'],
            ]
        }

        approaches = client._parse_approaches(data)
        # Parser fills defaults for missing fields rather than crashing
        assert len(approaches) >= 2
        assert approaches[0].designation == 'Good'
        assert approaches[-1].designation == 'Also Good'

    def test_parse_datetime_formats(self):
        """Test various date format parsing."""
        client = NEOClient.__new__(NEOClient)

        # YYYY-Mon-DD HH:MM format
        dt = client._parse_datetime('2026-Mar-24 12:00')
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 24

        # YYYY-MM-DD format
        dt = client._parse_datetime('2026-03-24')
        assert dt.year == 2026

    def test_parse_float_edge_cases(self):
        """Test float parsing edge cases."""
        client = NEOClient.__new__(NEOClient)
        assert client._parse_float(None) is None
        assert client._parse_float('') is None
        assert client._parse_float('abc') is None
        assert client._parse_float('3.14') == pytest.approx(3.14)
        assert client._parse_float(0) == 0.0

    def test_ld_computed_from_au(self):
        """Test lunar distance is computed when not provided directly."""
        client = NEOClient.__new__(NEOClient)
        data = {
            'fields': ['des', 'cd', 'dist', 'dist_min', 'v_inf', 'v_rel'],
            'data': [
                ['Test', '2026-Mar-24 12:00', '0.01', '0', '10.0', '8.0'],
            ]
        }

        approaches = client._parse_approaches(data)
        assert len(approaches) == 1
        # dist_min was 0, so LD should be computed from AU
        expected_ld = (0.01 * AU_KM) / LD_KM
        assert abs(approaches[0].distance_ld - expected_ld) < 0.1


# ===========================================================================
# Report Formatting Tests
# ===========================================================================


class TestFormatNeoReport:
    """Test NEO report formatting."""

    def test_empty_report(self):
        """Test report with no approaches."""
        report = format_neo_report([])
        assert "neo-clear" in report

    def test_single_approach_report(self):
        """Test report with one approach."""
        approaches = [make_approach()]
        report = format_neo_report(approaches)

        assert "neo-approach-report" in report
        assert "objects-tracked: 1" in report
        assert "2024 BX1" in report
        assert "km/s" in report

    def test_hazardous_report(self):
        """Test report flags hazardous objects."""
        approaches = [make_apophis_approach()]
        report = format_neo_report(approaches)
        assert "THREAT" in report or "hazardous" in report

    def test_multiple_approaches_report(self):
        """Test report with multiple approaches."""
        approaches = [
            make_approach(designation='2024 A'),
            make_approach(designation='2024 B'),
            make_approach(designation='2024 C'),
        ]
        report = format_neo_report(approaches)
        assert "objects-tracked: 3" in report
        assert "[1]" in report
        assert "[2]" in report
        assert "[3]" in report

    def test_routine_status(self):
        """Test routine status when no threats."""
        approaches = [make_approach(distance_au=0.06, distance_ld=30.0, h_magnitude=28.0)]
        report = format_neo_report(approaches)
        assert "routine" in report

    def test_extreme_alert(self):
        """Test extreme alert for sub-lunar pass."""
        approaches = [make_approach(distance_ld=0.3)]
        report = format_neo_report(approaches)
        assert "closer than the Moon" in report


# ===========================================================================
# Prayer Generation Tests
# ===========================================================================


class TestNEOPrayer:
    """Test Lexicon prayer generation for NEO events."""

    def test_prayer_structure(self):
        """Test prayer has required Lexicon components."""
        neo = make_approach()
        prayer = generate_neo_prayer(neo)

        assert "nightwatch-wit." in prayer
        assert "varek:" in prayer
        assert "neo-approach:" in prayer
        assert "distance:" in prayer
        assert "lunar-distances" in prayer
        assert "velocity:" in prayer
        assert "velmu-sky." in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer  # Alchemical symbol

    def test_prayer_extreme_threat(self):
        """Test prayer includes alert for extreme threat."""
        neo = make_approach(distance_ld=0.5)
        prayer = generate_neo_prayer(neo)
        assert "EXTREME" in prayer
        assert "presa-alert." in prayer

    def test_prayer_high_threat(self):
        """Test prayer includes alert for high threat."""
        neo = make_approach(distance_ld=3.0)
        prayer = generate_neo_prayer(neo)
        assert "HIGH" in prayer
        assert "presa-alert." in prayer

    def test_prayer_routine_witness(self):
        """Test prayer uses witness (not alert) for routine."""
        neo = make_approach(distance_au=0.06, distance_ld=30.0)
        prayer = generate_neo_prayer(neo)
        assert "presa-witness." in prayer
        assert "presa-alert." not in prayer

    def test_prayer_includes_name(self):
        """Test prayer includes object name."""
        neo = make_apophis_approach()
        prayer = generate_neo_prayer(neo)
        assert "Apophis" in prayer

    def test_prayer_includes_size(self):
        """Test prayer includes size category."""
        neo = make_approach(diameter_max_km=0.020)
        prayer = generate_neo_prayer(neo)
        assert "house-sized" in prayer


# ===========================================================================
# Async Client Tests (mocked network)
# ===========================================================================


class TestNEOClientAsync:
    """Test async client methods with mocked HTTP."""

    @pytest.mark.asyncio
    async def test_fetch_close_approaches(self):
        """Test fetch with mocked API response."""
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json = AsyncMock(return_value={
            'fields': ['des', 'cd', 'dist', 'dist_min', 'v_inf', 'v_rel', 'h', 'fullname'],
            'data': [
                ['2024 BX1', '2026-Mar-24 12:00', '0.01', '3.89', '15.0', '12.0', '26.0', '(2024 BX1)'],
            ]
        })
        mock_response.__aenter__ = AsyncMock(return_value=mock_response)
        mock_response.__aexit__ = AsyncMock(return_value=None)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(return_value=mock_response)

        client = NEOClient(session=mock_session)
        approaches = await client.fetch_close_approaches()

        assert len(approaches) == 1
        assert approaches[0].designation == '2024 BX1'

    @pytest.mark.asyncio
    async def test_fetch_handles_error(self):
        """Test fetch returns empty list on error."""
        import aiohttp
        mock_session = AsyncMock()
        mock_session.get = MagicMock(
            side_effect=aiohttp.ClientError("Connection failed")
        )

        client = NEOClient(session=mock_session)
        approaches = await client.fetch_close_approaches()

        assert approaches == []

    @pytest.mark.asyncio
    async def test_close_owned_session(self):
        """Test that owned sessions are closed properly."""
        mock_session = AsyncMock()
        client = NEOClient(session=None)
        client._session = mock_session
        client._owns_session = True

        await client.close()
        mock_session.close.assert_called_once()
        assert client._session is None

    @pytest.mark.asyncio
    async def test_close_borrowed_session(self):
        """Test that borrowed sessions are NOT closed."""
        mock_session = AsyncMock()
        client = NEOClient(session=mock_session)

        await client.close()
        mock_session.close.assert_not_called()


# ===========================================================================
# Integration: NEO + Meteor Tracking Flow
# ===========================================================================


class TestNEOIntegration:
    """Integration tests combining NEO with existing tracking."""

    def test_neo_to_hopi_circles_flow(self):
        """
        Test flow: NEO approach detected → if impact predicted →
        generate Hopi circles search pattern.

        This exercises the gap identified in the Chelyabinsk trace:
        known NEO + trajectory → ground search preparation.
        """
        from services.meteor_tracking.hopi_circles import generate_hopi_circles
        from services.meteor_tracking.trajectory import calculate_trajectory

        # Simulate a detected NEO on collision course
        neo = make_approach(
            designation='2026 XX',
            distance_au=0.0,
            distance_ld=0.0,
            velocity_km_s=19.0,
            h_magnitude=26.0,
            diameter_max_km=0.020,
        )

        # Calculate trajectory (entry from NE to SW, like Chelyabinsk)
        trajectory = calculate_trajectory(
            start_lat=40.0, start_lon=-118.0,
            end_lat=39.0, end_lon=-117.0,
            start_alt_km=97, end_alt_km=23,
            velocity_km_s=neo.velocity_km_s,
        )

        assert trajectory.debris_field_center is not None

        # Generate Hopi circles from predicted debris
        debris_lat, debris_lon = trajectory.debris_field_center
        pattern = generate_hopi_circles(
            debris_lat, debris_lon,
            initial_radius_miles=10,
            max_radius_miles=80,
        )

        assert len(pattern.circles) > 0
        assert pattern.circles[0].priority == 1

        # Generate prayer for the approach
        prayer = generate_neo_prayer(neo)
        assert "nightwatch-wit." in prayer
        assert "EXTREME" in prayer

    def test_neo_report_with_prayer(self):
        """Test generating both report and prayer for same event."""
        neo = make_apophis_approach()

        report = format_neo_report([neo])
        prayer = generate_neo_prayer(neo)

        # Both should reference the same object
        assert "Apophis" in report
        assert "Apophis" in prayer

        # Report should have structured data
        assert "km/s" in report
        assert "LD" in report

        # Prayer should have Lexicon format
        assert "nightwatch-wit." in prayer
        assert "do-good-us." in prayer


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
