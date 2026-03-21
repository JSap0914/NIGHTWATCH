"""
NIGHTWATCH Space Weather Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.space_weather import (
    GeomagneticAlert,
    SolarEvent,
    SWPCClient,
)


class TestGeomagneticAlert:
    """Test GeomagneticAlert dataclass."""

    def test_quiet_conditions(self):
        alert = GeomagneticAlert(
            issue_time=datetime(2026, 3, 21),
            storm_level="quiet",
            kp_index=2.0,
        )
        assert not alert.is_storm
        assert alert.aurora_latitude is None
        assert not alert.affects_nevada

    def test_g1_storm(self):
        alert = GeomagneticAlert(
            issue_time=datetime(2026, 3, 21),
            storm_level="G1",
            kp_index=5.0,
        )
        assert alert.is_storm
        aurora_lat = alert.aurora_latitude
        assert aurora_lat is not None
        assert aurora_lat > 55  # G1 aurora stays north

    def test_g3_storm(self):
        alert = GeomagneticAlert(
            issue_time=datetime(2026, 3, 21),
            storm_level="G3",
            kp_index=7.0,
            solar_wind_speed_km_s=567.0,
            bz_nt=-28.0,
        )
        assert alert.is_storm
        aurora_lat = alert.aurora_latitude
        assert aurora_lat is not None
        assert aurora_lat < 55  # G3 aurora pushes south

    def test_g5_storm_affects_nevada(self):
        alert = GeomagneticAlert(
            issue_time=datetime(2026, 3, 21),
            storm_level="G5",
            kp_index=9.0,
            solar_wind_speed_km_s=800.0,
            bz_nt=-40.0,
        )
        assert alert.is_storm
        assert alert.aurora_latitude is not None
        assert alert.aurora_latitude <= 40.0
        assert alert.affects_nevada

    def test_lexicon_format_quiet(self):
        alert = GeomagneticAlert(
            issue_time=datetime(2026, 3, 21),
            storm_level="quiet",
            kp_index=2.0,
        )
        output = alert.to_lexicon()
        assert "space-weather: quiet" in output
        assert "kp-index: 2" in output

    def test_lexicon_format_storm(self):
        alert = GeomagneticAlert(
            issue_time=datetime(2026, 3, 21),
            storm_level="G3",
            kp_index=7.0,
            solar_wind_speed_km_s=567.0,
            bz_nt=-28.0,
        )
        output = alert.to_lexicon()
        assert "space-weather-alert: G3" in output
        assert "solar-wind: 567 km/s" in output
        assert "imf-bz: -28.0 nT" in output
        assert "aurora-visible-to:" in output

    def test_kp_boundary_storm(self):
        # Kp=5 is boundary for G1
        alert = GeomagneticAlert(
            issue_time=datetime(2026, 3, 21),
            storm_level="G1",
            kp_index=5.0,
        )
        assert alert.is_storm

    def test_kp_below_storm(self):
        alert = GeomagneticAlert(
            issue_time=datetime(2026, 3, 21),
            storm_level="quiet",
            kp_index=4.0,
        )
        assert not alert.is_storm

    def test_aurora_latitude_clamped(self):
        # Even extreme Kp shouldn't go below 35N
        alert = GeomagneticAlert(
            issue_time=datetime(2026, 3, 21),
            storm_level="G5",
            kp_index=9.0,
        )
        assert alert.aurora_latitude >= 35.0


class TestSWPCClient:
    """Test SWPC API client with mocked responses."""

    @pytest.mark.asyncio
    async def test_fetch_kp_success(self):
        mock_session = AsyncMock()
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.json = AsyncMock(return_value=[
            ["time_tag", "Kp", "a_running", "station_count"],  # header
            ["2026-03-21 00:00:00.000", "2.33", "7", "8"],
            ["2026-03-21 03:00:00.000", "5.67", "48", "8"],
        ])
        mock_session.get = MagicMock(return_value=AsyncMock(
            __aenter__=AsyncMock(return_value=mock_response),
            __aexit__=AsyncMock(return_value=None),
        ))

        client = SWPCClient(session=mock_session)
        kp = await client.fetch_current_kp()

        assert kp is not None
        assert abs(kp - 5.67) < 0.01

    @pytest.mark.asyncio
    async def test_fetch_kp_api_error(self):
        mock_session = AsyncMock()
        mock_response = AsyncMock()
        mock_response.status = 500
        mock_session.get = MagicMock(return_value=AsyncMock(
            __aenter__=AsyncMock(return_value=mock_response),
            __aexit__=AsyncMock(return_value=None),
        ))

        client = SWPCClient(session=mock_session)
        kp = await client.fetch_current_kp()
        assert kp is None

    @pytest.mark.asyncio
    async def test_fetch_solar_wind_success(self):
        mock_session = AsyncMock()
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.json = AsyncMock(return_value=[
            ["time_tag", "bx_gsm", "by_gsm", "bz_gsm", "lon_gsm", "lat_gsm", "bt"],
            ["2026-03-21 01:00:00.000", "1.5", "-3.2", "-28.0", "120", "45", "36.0"],
        ])
        mock_session.get = MagicMock(return_value=AsyncMock(
            __aenter__=AsyncMock(return_value=mock_response),
            __aexit__=AsyncMock(return_value=None),
        ))

        client = SWPCClient(session=mock_session)
        wind = await client.fetch_solar_wind()

        assert wind is not None
        assert wind['bz_nt'] == -28.0
        assert wind['bt_nt'] == 36.0

    @pytest.mark.asyncio
    async def test_fetch_plasma_success(self):
        mock_session = AsyncMock()
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.json = AsyncMock(return_value=[
            ["time_tag", "density", "speed", "temperature"],
            ["2026-03-21 01:00:00.000", "15.2", "567.0", "150000"],
        ])
        mock_session.get = MagicMock(return_value=AsyncMock(
            __aenter__=AsyncMock(return_value=mock_response),
            __aexit__=AsyncMock(return_value=None),
        ))

        client = SWPCClient(session=mock_session)
        plasma = await client.fetch_plasma()

        assert plasma is not None
        assert plasma['speed_km_s'] == 567.0
        assert plasma['density'] == 15.2

    @pytest.mark.asyncio
    async def test_fetch_geomagnetic_alert_g3(self):
        """Test full geomagnetic alert assembly for G3 storm."""
        mock_session = AsyncMock()

        # Mock Kp response
        kp_response = AsyncMock()
        kp_response.status = 200
        kp_response.json = AsyncMock(return_value=[
            ["time_tag", "Kp"],
            ["2026-03-21 01:00:00.000", "7.0"],
        ])

        # Mock solar wind response
        wind_response = AsyncMock()
        wind_response.status = 200
        wind_response.json = AsyncMock(return_value=[
            ["time_tag", "bx", "by", "bz", "lon", "lat", "bt"],
            ["2026-03-21 01:00:00.000", "1", "-3", "-28.0", "120", "45", "36.0"],
        ])

        # Mock plasma response
        plasma_response = AsyncMock()
        plasma_response.status = 200
        plasma_response.json = AsyncMock(return_value=[
            ["time_tag", "density", "speed", "temperature"],
            ["2026-03-21 01:00:00.000", "15", "567", "150000"],
        ])

        # Configure mock to return different responses for different URLs
        call_count = 0
        responses = [kp_response, wind_response, plasma_response]

        def mock_get(url, **kwargs):
            nonlocal call_count
            resp = responses[min(call_count, len(responses) - 1)]
            call_count += 1
            return AsyncMock(
                __aenter__=AsyncMock(return_value=resp),
                __aexit__=AsyncMock(return_value=None),
            )

        mock_session.get = mock_get

        client = SWPCClient(session=mock_session)
        alert = await client.fetch_geomagnetic_alert()

        assert alert is not None
        assert alert.storm_level == "G3"
        assert alert.kp_index == 7.0
        assert alert.is_storm
        assert "G3" in alert.description

    @pytest.mark.asyncio
    async def test_fetch_geomagnetic_alert_quiet(self):
        mock_session = AsyncMock()

        kp_response = AsyncMock()
        kp_response.status = 200
        kp_response.json = AsyncMock(return_value=[
            ["time_tag", "Kp"],
            ["2026-03-21 01:00:00.000", "2.0"],
        ])

        wind_response = AsyncMock()
        wind_response.status = 200
        wind_response.json = AsyncMock(return_value=[
            ["time_tag", "bx", "by", "bz", "lon", "lat", "bt"],
            ["2026-03-21 01:00:00.000", "1", "1", "2.0", "120", "45", "3.0"],
        ])

        plasma_response = AsyncMock()
        plasma_response.status = 200
        plasma_response.json = AsyncMock(return_value=[
            ["time_tag", "density", "speed", "temperature"],
            ["2026-03-21 01:00:00.000", "5", "350", "100000"],
        ])

        call_count = 0
        responses = [kp_response, wind_response, plasma_response]

        def mock_get(url, **kwargs):
            nonlocal call_count
            resp = responses[min(call_count, len(responses) - 1)]
            call_count += 1
            return AsyncMock(
                __aenter__=AsyncMock(return_value=resp),
                __aexit__=AsyncMock(return_value=None),
            )

        mock_session.get = mock_get

        client = SWPCClient(session=mock_session)
        alert = await client.fetch_geomagnetic_alert()

        assert alert is not None
        assert alert.storm_level == "quiet"
        assert not alert.is_storm

    @pytest.mark.asyncio
    async def test_storm_level_classification(self):
        """Test that Kp values map to correct storm levels."""
        test_cases = [
            (4.0, "quiet"),
            (5.0, "G1"),
            (6.0, "G2"),
            (7.0, "G3"),
            (8.0, "G4"),
            (9.0, "G5"),
        ]

        for kp, expected_level in test_cases:
            mock_session = AsyncMock()
            kp_response = AsyncMock()
            kp_response.status = 200
            kp_response.json = AsyncMock(return_value=[
                ["time_tag", "Kp"],
                [f"2026-03-21 01:00:00.000", str(kp)],
            ])

            wind_response = AsyncMock()
            wind_response.status = 404  # Fail gracefully

            plasma_response = AsyncMock()
            plasma_response.status = 404

            call_count = 0
            responses = [kp_response, wind_response, plasma_response]

            def mock_get(url, **kwargs):
                nonlocal call_count
                resp = responses[min(call_count, len(responses) - 1)]
                call_count += 1
                return AsyncMock(
                    __aenter__=AsyncMock(return_value=resp),
                    __aexit__=AsyncMock(return_value=None),
                )

            mock_session.get = mock_get

            client = SWPCClient(session=mock_session)
            alert = await client.fetch_geomagnetic_alert()

            assert alert is not None, f"Alert should exist for Kp={kp}"
            assert alert.storm_level == expected_level, (
                f"Kp={kp}: expected {expected_level}, got {alert.storm_level}"
            )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
