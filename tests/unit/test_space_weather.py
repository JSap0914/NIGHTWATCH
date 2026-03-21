"""
NIGHTWATCH Space Weather Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

from services.meteor_tracking.space_weather_client import (
    GeomagneticStormLevel,
    KpIndex,
    SolarFlare,
    SpaceWeatherReport,
    SpaceWeatherClient,
)


class TestGeomagneticStormLevel:
    """Test geomagnetic storm level enum."""

    def test_kp_min_values(self):
        """Test Kp minimum thresholds for each level."""
        assert GeomagneticStormLevel.QUIET.kp_min == 0
        assert GeomagneticStormLevel.MINOR.kp_min == 5
        assert GeomagneticStormLevel.MODERATE.kp_min == 6
        assert GeomagneticStormLevel.STRONG.kp_min == 7
        assert GeomagneticStormLevel.SEVERE.kp_min == 8
        assert GeomagneticStormLevel.EXTREME.kp_min == 9

    def test_aurora_latitude(self):
        """Test aurora visibility latitude thresholds."""
        assert GeomagneticStormLevel.QUIET.aurora_latitude is None
        assert GeomagneticStormLevel.MINOR.aurora_latitude == 60.0
        assert GeomagneticStormLevel.STRONG.aurora_latitude == 50.0
        assert GeomagneticStormLevel.EXTREME.aurora_latitude == 40.0

    def test_observatory_impact_format(self):
        """Test impact descriptions are meaningful strings."""
        for level in GeomagneticStormLevel:
            impact = level.observatory_impact
            assert isinstance(impact, str)
            assert len(impact) > 5

    def test_quiet_no_impact(self):
        """Test quiet level has no impact."""
        assert "no-impact" in GeomagneticStormLevel.QUIET.observatory_impact

    def test_strong_mentions_aurora(self):
        """Test strong level mentions aurora."""
        assert "aurora" in GeomagneticStormLevel.STRONG.observatory_impact


class TestKpIndex:
    """Test KpIndex dataclass."""

    def test_from_kp_quiet(self):
        """Test quiet Kp classification."""
        kp = KpIndex.from_kp(datetime.now(), 2.0)
        assert kp.storm_level == GeomagneticStormLevel.QUIET

    def test_from_kp_minor(self):
        """Test minor storm classification."""
        kp = KpIndex.from_kp(datetime.now(), 5.0)
        assert kp.storm_level == GeomagneticStormLevel.MINOR

    def test_from_kp_moderate(self):
        """Test moderate storm classification."""
        kp = KpIndex.from_kp(datetime.now(), 6.5)
        assert kp.storm_level == GeomagneticStormLevel.MODERATE

    def test_from_kp_strong(self):
        """Test strong storm classification."""
        kp = KpIndex.from_kp(datetime.now(), 7.0)
        assert kp.storm_level == GeomagneticStormLevel.STRONG

    def test_from_kp_severe(self):
        """Test severe storm classification."""
        kp = KpIndex.from_kp(datetime.now(), 8.5)
        assert kp.storm_level == GeomagneticStormLevel.SEVERE

    def test_from_kp_extreme(self):
        """Test extreme storm classification."""
        kp = KpIndex.from_kp(datetime.now(), 9.0)
        assert kp.storm_level == GeomagneticStormLevel.EXTREME

    def test_preserves_kp_value(self):
        """Test that Kp value is preserved."""
        kp = KpIndex.from_kp(datetime.now(), 3.67)
        assert kp.kp_value == 3.67


class TestSolarFlare:
    """Test SolarFlare dataclass."""

    def test_is_major_x_class(self):
        """Test X-class flare is major."""
        flare = SolarFlare(
            begin_time=datetime.now(),
            peak_time=None,
            end_time=None,
            class_type="X1.0",
            source_location=None,
            active_region=None
        )
        assert flare.is_major

    def test_is_major_strong_m_class(self):
        """Test strong M-class flare is major."""
        flare = SolarFlare(
            begin_time=datetime.now(),
            peak_time=None,
            end_time=None,
            class_type="M5.5",
            source_location=None,
            active_region=None
        )
        assert flare.is_major

    def test_is_not_major_weak_m_class(self):
        """Test weak M-class flare is not major."""
        flare = SolarFlare(
            begin_time=datetime.now(),
            peak_time=None,
            end_time=None,
            class_type="M2.0",
            source_location=None,
            active_region=None
        )
        assert not flare.is_major

    def test_is_not_major_c_class(self):
        """Test C-class flare is not major."""
        flare = SolarFlare(
            begin_time=datetime.now(),
            peak_time=None,
            end_time=None,
            class_type="C5.2",
            source_location=None,
            active_region=None
        )
        assert not flare.is_major


class TestSpaceWeatherReport:
    """Test SpaceWeatherReport dataclass."""

    def _make_report(self, **kwargs) -> SpaceWeatherReport:
        """Helper to create test reports."""
        defaults = {
            'timestamp': datetime.now(),
            'current_kp': KpIndex.from_kp(datetime.now(), 7.0),
            'kp_24h': [KpIndex.from_kp(datetime.now(), 7.0)],
            'storm_level': GeomagneticStormLevel.STRONG,
            'recent_flares': [],
            'aurora_possible_at_lat': 50.0,
            'observatory_impact': 'strong — aurora at mid-latitudes, GPS degraded',
            'alerts_active': ['G3 Warning'],
        }
        defaults.update(kwargs)
        return SpaceWeatherReport(**defaults)

    def test_prayer_string_format(self):
        """Test prayer string generation."""
        report = self._make_report()
        prayer = report.to_prayer_string()

        assert "space-weather: G3" in prayer
        assert "kp-index:" in prayer
        assert "impact:" in prayer

    def test_prayer_string_with_aurora(self):
        """Test prayer string includes aurora info."""
        report = self._make_report(aurora_possible_at_lat=50.0)
        prayer = report.to_prayer_string()
        assert "aurora-possible" in prayer

    def test_prayer_string_with_flare(self):
        """Test prayer string includes latest flare."""
        flare = SolarFlare(
            begin_time=datetime(2026, 3, 20, 14, 30),
            peak_time=None,
            end_time=None,
            class_type="M2.75",
            source_location="N15W30",
            active_region=4392
        )
        report = self._make_report(recent_flares=[flare])
        prayer = report.to_prayer_string()
        assert "latest-flare: M2.75" in prayer

    def test_prayer_string_no_kp(self):
        """Test prayer string when Kp is unknown."""
        report = self._make_report(current_kp=None)
        prayer = report.to_prayer_string()
        assert "kp-index: unknown" in prayer


class TestSpaceWeatherClientParsing:
    """Test SWPC data parsing."""

    def test_parse_kp_data(self):
        """Test Kp JSON parsing."""
        client = SpaceWeatherClient()
        data = [
            ["time_tag", "Kp", "a_running", "station_count"],
            ["2026-03-21 00:00:00.000", "5.33", "56", "8"],
            ["2026-03-21 03:00:00.000", "7.00", "132", "8"],
        ]
        result = client._parse_kp_data(data)
        assert len(result) == 2
        assert result[0].kp_value == 5.33
        assert result[0].storm_level == GeomagneticStormLevel.MINOR
        assert result[1].kp_value == 7.0
        assert result[1].storm_level == GeomagneticStormLevel.STRONG

    def test_parse_kp_data_empty(self):
        """Test Kp parsing with only header."""
        client = SpaceWeatherClient()
        data = [["time_tag", "Kp", "a_running", "station_count"]]
        result = client._parse_kp_data(data)
        assert result == []

    def test_parse_kp_data_bad_rows(self):
        """Test Kp parsing skips bad rows."""
        client = SpaceWeatherClient()
        data = [
            ["time_tag", "Kp"],
            ["2026-03-21 00:00:00.000", "3.0"],
            ["bad-date", "not-a-number"],
        ]
        result = client._parse_kp_data(data)
        assert len(result) == 1

    def test_parse_flare_data(self):
        """Test solar flare JSON parsing."""
        client = SpaceWeatherClient()
        data = [
            {
                'begin_time': '2026-03-20T14:30:00Z',
                'max_time': '2026-03-20T14:45:00Z',
                'end_time': '2026-03-20T15:00:00Z',
                'max_class': 'M2.75',
                'source_location': 'N15W30',
                'active_region': 4392
            }
        ]
        result = client._parse_flare_data(data)
        assert len(result) == 1
        assert result[0].class_type == "M2.75"
        assert result[0].active_region == 4392

    def test_parse_flare_data_empty(self):
        """Test flare parsing with empty list."""
        client = SpaceWeatherClient()
        result = client._parse_flare_data([])
        assert result == []

    def test_parse_alerts(self):
        """Test alert parsing."""
        client = SpaceWeatherClient()
        data = [
            {'message': 'G3 Warning: Strong geomagnetic storm\nDetails follow...'},
            {'product_text': 'G2 Watch: Moderate storm expected'},
        ]
        result = client._parse_alerts(data)
        assert len(result) == 2
        assert "G3 Warning" in result[0]
        assert "G2 Watch" in result[1]

    def test_parse_alerts_string_format(self):
        """Test alert parsing with string-only format."""
        client = SpaceWeatherClient()
        data = ["Alert 1", "Alert 2"]
        result = client._parse_alerts(data)
        assert result == ["Alert 1", "Alert 2"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
