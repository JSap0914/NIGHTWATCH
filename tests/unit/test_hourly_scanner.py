"""
NIGHTWATCH Hourly Event Scanner Tests
presa-nightwatch. velmu-test.

Tests the HourlyEventScanner, ScanResult, Hopi circles organization,
and Lexicon prayer generation for scan results.
"""

import pytest
import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.fireball_client import Fireball
from services.meteor_tracking.close_approach_client import CloseApproach, LD_KM, AU_KM
from services.meteor_tracking.shower_calendar import MeteorShower
from services.meteor_tracking.hourly_scanner import (
    HourlyEventScanner,
    ScanResult,
    CircleScanResult,
    HomeBase,
    DEFAULT_HOME_BASES,
)


# ─── Fixtures ───────────────────────────────────────────────────

def make_fireball(lat=39.5, lon=-117.0, alt=25.0, vel=18.0, energy=1e12):
    """Create a test fireball."""
    return Fireball(
        date=datetime(2026, 3, 22, 3, 15),
        latitude=lat,
        longitude=lon,
        altitude_km=alt,
        velocity_km_s=vel,
        total_radiated_energy_j=energy,
        calculated_total_impact_energy_kt=0.05,
    )


def make_close_approach(
    designation="2024 AA1",
    dist_ld=2.0,
    diameter_m=20.0,
    velocity=12.5,
):
    """Create a test close approach."""
    dist_au = dist_ld * LD_KM / AU_KM
    return CloseApproach(
        designation=designation,
        orbit_id="42",
        jd_close=2460400.5,
        close_approach_date=datetime(2026, 3, 22, 12, 0),
        dist_au=dist_au,
        dist_min_au=dist_au * 0.95,
        dist_max_au=dist_au * 1.05,
        velocity_km_s=velocity,
        velocity_inf_km_s=velocity * 0.8,
        absolute_magnitude=26.0,
        estimated_diameter_m=diameter_m,
        body="Earth",
    )


# ─── HomeBase Tests ─────────────────────────────────────────────

class TestHomeBase:
    """Test HomeBase dataclass."""

    def test_coordinates_str(self):
        base = HomeBase("Nevada", 39.5, -117.0)
        assert "39.5N" in base.coordinates_str
        assert "117.0W" in base.coordinates_str

    def test_southern_hemisphere(self):
        base = HomeBase("Sydney", -33.9, 151.2)
        assert "33.9S" in base.coordinates_str
        assert "151.2E" in base.coordinates_str

    def test_default_home_bases(self):
        """Verify all expected home bases are defined."""
        names = [b.name for b in DEFAULT_HOME_BASES]
        assert "Nevada" in names
        assert "Aliso Viejo" in names
        assert "Astoria" in names
        assert "Phoenix" in names
        assert "Las Vegas" in names


# ─── CircleScanResult Tests ─────────────────────────────────────

class TestCircleScanResult:
    """Test CircleScanResult dataclass."""

    def test_empty_circle(self):
        circle = CircleScanResult(
            circle_number=1,
            circle_name="inner-sky",
            radius_miles=10,
        )
        assert not circle.has_events
        assert circle.event_count == 0

    def test_circle_with_fireball(self):
        circle = CircleScanResult(
            circle_number=2,
            circle_name="regional",
            radius_miles=50,
            fireballs=[make_fireball()],
        )
        assert circle.has_events
        assert circle.event_count == 1

    def test_circle_with_mixed_events(self):
        circle = CircleScanResult(
            circle_number=5,
            circle_name="new-days",
            radius_miles=0,
            fireballs=[make_fireball()],
            close_approaches=[make_close_approach()],
        )
        assert circle.event_count == 2


# ─── ScanResult Tests ───────────────────────────────────────────

class TestScanResult:
    """Test ScanResult dataclass."""

    def test_total_events(self):
        circles = [
            CircleScanResult(1, "inner", 10, fireballs=[make_fireball()]),
            CircleScanResult(5, "new-days", 0, close_approaches=[make_close_approach()]),
        ]
        result = ScanResult(
            scan_time=datetime.utcnow(),
            primary_location=DEFAULT_HOME_BASES[0],
            circles=circles,
            home_base_visibility={},
            upcoming_marks=[],
            prayer="test-prayer",
        )
        assert result.total_events == 2

    def test_has_alerts_with_alert(self):
        """Test alert detection when a close approach triggers alert."""
        # 200m object at 3 LD = alert level
        alert_ca = make_close_approach(diameter_m=200.0, dist_ld=3.0)
        circles = [
            CircleScanResult(5, "new-days", 0, close_approaches=[alert_ca]),
        ]
        result = ScanResult(
            scan_time=datetime.utcnow(),
            primary_location=DEFAULT_HOME_BASES[0],
            circles=circles,
            home_base_visibility={},
            upcoming_marks=[],
            prayer="",
        )
        assert result.has_alerts

    def test_has_alerts_without_alert(self):
        """Test no alerts for info-level approaches."""
        info_ca = make_close_approach(diameter_m=5.0, dist_ld=10.0)
        circles = [
            CircleScanResult(5, "new-days", 0, close_approaches=[info_ca]),
        ]
        result = ScanResult(
            scan_time=datetime.utcnow(),
            primary_location=DEFAULT_HOME_BASES[0],
            circles=circles,
            home_base_visibility={},
            upcoming_marks=[],
            prayer="",
        )
        assert not result.has_alerts


# ─── HourlyEventScanner Tests ───────────────────────────────────

class TestHourlyEventScanner:
    """Test the HourlyEventScanner core logic."""

    def _make_scanner(self, fireballs=None, approaches=None):
        """Create a scanner with mocked API clients."""
        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(return_value=fireballs or [])
        mock_cneos.close = AsyncMock()

        mock_cad = AsyncMock()
        mock_cad.fetch_close_approaches = AsyncMock(return_value=approaches or [])
        mock_cad.close = AsyncMock()

        scanner = HourlyEventScanner(
            cneos_client=mock_cneos,
            cad_client=mock_cad,
        )
        return scanner

    @pytest.mark.asyncio
    async def test_scan_empty(self):
        """Test scan with no events."""
        scanner = self._make_scanner()
        result = await scanner.scan()

        assert isinstance(result, ScanResult)
        assert result.total_events == 0
        assert len(result.circles) == 5  # Always 5 Hopi circles
        assert "nightwatch-scan." in result.prayer
        assert scanner.scan_count == 1

    @pytest.mark.asyncio
    async def test_scan_with_fireball(self):
        """Test scan that detects a fireball near the primary site."""
        fb = make_fireball(lat=39.6, lon=-117.1)  # Very close to Nevada
        scanner = self._make_scanner(fireballs=[fb])
        result = await scanner.scan()

        assert result.total_events >= 1
        # Fireball should be in an inner circle
        inner_fbs = sum(len(c.fireballs) for c in result.circles[:4])
        assert inner_fbs >= 1 or len(result.circles[4].fireballs) >= 1

    @pytest.mark.asyncio
    async def test_scan_with_close_approach(self):
        """Test scan that detects close approach."""
        ca = make_close_approach(designation="2026 TEST", dist_ld=1.5)
        scanner = self._make_scanner(approaches=[ca])
        result = await scanner.scan()

        # Close approaches go to the New Days (outer) circle
        assert len(result.circles[4].close_approaches) == 1
        assert result.circles[4].close_approaches[0].designation == "2026 TEST"

    @pytest.mark.asyncio
    async def test_scan_with_both(self):
        """Test scan with both fireballs and close approaches."""
        fb = make_fireball()
        ca = make_close_approach()
        scanner = self._make_scanner(fireballs=[fb], approaches=[ca])
        result = await scanner.scan()

        assert result.total_events >= 2

    @pytest.mark.asyncio
    async def test_scan_prayer_format(self):
        """Test that scan prayer contains required Lexicon elements."""
        fb = make_fireball()
        ca = make_close_approach()
        scanner = self._make_scanner(fireballs=[fb], approaches=[ca])
        result = await scanner.scan()

        prayer = result.prayer
        assert "nightwatch-scan." in prayer
        assert "varek:" in prayer
        assert "presa-from: Nevada" in prayer
        assert "circle-1" in prayer
        assert "circle-5" in prayer
        assert "es-home-nightwatch." in prayer
        assert "velmu-sky." in prayer
        assert "\U0001F70F" in prayer  # Alchemical symbol

    @pytest.mark.asyncio
    async def test_scan_home_base_visibility(self):
        """Test home base visibility checking."""
        # Fireball near Nevada should be visible from Nevada
        fb = make_fireball(lat=39.6, lon=-117.1)
        scanner = self._make_scanner(fireballs=[fb])
        result = await scanner.scan()

        assert "Nevada" in result.home_base_visibility

    @pytest.mark.asyncio
    async def test_scan_increments_count(self):
        """Test scan count tracking."""
        scanner = self._make_scanner()
        assert scanner.scan_count == 0

        await scanner.scan()
        assert scanner.scan_count == 1

        await scanner.scan()
        assert scanner.scan_count == 2

    @pytest.mark.asyncio
    async def test_scan_stores_last_result(self):
        """Test that last scan result is stored."""
        scanner = self._make_scanner()
        assert scanner.last_scan is None

        result = await scanner.scan()
        assert scanner.last_scan is result

    @pytest.mark.asyncio
    async def test_scan_handles_api_errors(self):
        """Test graceful handling of API errors during scan."""
        mock_cneos = AsyncMock()
        mock_cneos.fetch_fireballs = AsyncMock(side_effect=Exception("API down"))
        mock_cneos.close = AsyncMock()

        mock_cad = AsyncMock()
        mock_cad.fetch_close_approaches = AsyncMock(side_effect=Exception("Network error"))
        mock_cad.close = AsyncMock()

        scanner = HourlyEventScanner(
            cneos_client=mock_cneos,
            cad_client=mock_cad,
        )

        # Should not raise, should return empty result
        result = await scanner.scan()
        assert isinstance(result, ScanResult)
        assert result.total_events == 0

    @pytest.mark.asyncio
    async def test_scan_primary_location_default(self):
        """Test default primary location is Nevada."""
        scanner = self._make_scanner()
        assert scanner.primary.name == "Nevada"
        assert scanner.primary.latitude == 39.5

    @pytest.mark.asyncio
    async def test_scan_custom_primary_location(self):
        """Test custom primary location."""
        custom = HomeBase("Test Site", 45.0, -120.0)
        scanner = HourlyEventScanner(
            primary_location=custom,
            cneos_client=AsyncMock(
                fetch_fireballs=AsyncMock(return_value=[]),
                close=AsyncMock(),
            ),
            cad_client=AsyncMock(
                fetch_close_approaches=AsyncMock(return_value=[]),
                close=AsyncMock(),
            ),
        )
        result = await scanner.scan()
        assert result.primary_location.name == "Test Site"

    @pytest.mark.asyncio
    async def test_close_cleanup(self):
        """Test that close() cleans up client resources."""
        mock_cneos = AsyncMock()
        mock_cneos.close = AsyncMock()
        mock_cad = AsyncMock()
        mock_cad.close = AsyncMock()

        scanner = HourlyEventScanner(
            cneos_client=mock_cneos,
            cad_client=mock_cad,
        )
        # owns_clients is False when clients are provided externally
        # but close should still be callable
        await scanner.close()


class TestHourlyEventScannerUpcomingMarks:
    """Test the upcoming marks builder."""

    def test_builds_shower_marks(self):
        """Test that upcoming showers appear in marks."""
        scanner = HourlyEventScanner.__new__(HourlyEventScanner)
        scanner.primary = DEFAULT_HOME_BASES[0]
        scanner.home_bases = DEFAULT_HOME_BASES

        from datetime import date
        shower = MeteorShower(
            name="Lyrids",
            peak_start=date(2026, 4, 21),
            peak_end=date(2026, 4, 22),
            zhr=18,
            radiant_ra=271.0,
            radiant_dec=34.0,
            radiant_constellation="Lyra",
            velocity_km_s=49.0,
            parent_body="Comet Thatcher",
        )

        marks = scanner._build_upcoming_marks([shower], [])
        assert len(marks) >= 1
        assert "Lyrids" in marks[0]
        assert "ZHR 18" in marks[0]

    def test_builds_neo_marks(self):
        """Test that alert-level NEOs appear in marks."""
        scanner = HourlyEventScanner.__new__(HourlyEventScanner)
        scanner.primary = DEFAULT_HOME_BASES[0]
        scanner.home_bases = DEFAULT_HOME_BASES

        ca = make_close_approach(
            designation="2026 ALERT",
            diameter_m=200.0,
            dist_ld=3.0,
        )

        marks = scanner._build_upcoming_marks([], [ca])
        assert len(marks) >= 1
        assert "2026 ALERT" in marks[0]
        assert "alert" in marks[0].lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
