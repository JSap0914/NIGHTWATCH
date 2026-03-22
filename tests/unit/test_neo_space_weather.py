"""
NIGHTWATCH NEO Close Approach and Space Weather Client Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NASANeoClient,
    NEOFeedSummary,
)
from services.meteor_tracking.space_weather_client import (
    SpaceWeatherAlert,
    SpaceWeatherSummary,
    NOAASpaceWeatherClient,
    GeomagneticScale,
    SolarRadiationScale,
    RadioBlackoutScale,
)


# =============================================================================
# NEO Close Approach Tests
# =============================================================================


class TestCloseApproach:
    """Test CloseApproach dataclass."""

    def _make_approach(self, **kwargs) -> CloseApproach:
        """Helper to create a CloseApproach with defaults."""
        defaults = dict(
            neo_id="12345",
            name="2026 AB1",
            close_approach_date=date(2026, 3, 22),
            close_approach_datetime=datetime(2026, 3, 22, 14, 30),
            estimated_diameter_min_m=50.0,
            estimated_diameter_max_m=120.0,
            miss_distance_km=500000.0,
            miss_distance_lunar=1.3,
            relative_velocity_km_s=15.0,
            is_potentially_hazardous=False,
            is_sentry_object=False,
        )
        defaults.update(kwargs)
        return CloseApproach(**defaults)

    def test_estimated_diameter_avg(self):
        """Test average diameter calculation."""
        ca = self._make_approach(
            estimated_diameter_min_m=50.0,
            estimated_diameter_max_m=120.0,
        )
        assert ca.estimated_diameter_avg_m == 85.0

    def test_miss_distance_earth_radii(self):
        """Test Earth radii conversion."""
        ca = self._make_approach(miss_distance_km=6371.0)
        assert ca.miss_distance_earth_radii == pytest.approx(1.0, rel=1e-3)

    def test_size_category_pebble(self):
        ca = self._make_approach(
            estimated_diameter_min_m=0.1,
            estimated_diameter_max_m=0.5,
        )
        assert ca.size_category == "pebble"

    def test_size_category_boulder(self):
        ca = self._make_approach(
            estimated_diameter_min_m=2.0,
            estimated_diameter_max_m=8.0,
        )
        assert ca.size_category == "boulder"

    def test_size_category_house(self):
        ca = self._make_approach(
            estimated_diameter_min_m=20.0,
            estimated_diameter_max_m=40.0,
        )
        assert ca.size_category == "house-sized"

    def test_size_category_stadium(self):
        ca = self._make_approach(
            estimated_diameter_min_m=80.0,
            estimated_diameter_max_m=120.0,
        )
        assert ca.size_category == "stadium-sized"

    def test_size_category_city(self):
        ca = self._make_approach(
            estimated_diameter_min_m=200.0,
            estimated_diameter_max_m=500.0,
        )
        assert ca.size_category == "city-threatening"

    def test_size_category_extinction(self):
        ca = self._make_approach(
            estimated_diameter_min_m=1500.0,
            estimated_diameter_max_m=3000.0,
        )
        assert ca.size_category == "extinction-class"

    def test_threat_level_high(self):
        """Very close + large = HIGH threat."""
        ca = self._make_approach(
            miss_distance_lunar=0.3,
            estimated_diameter_min_m=200.0,
            estimated_diameter_max_m=300.0,
            is_potentially_hazardous=True,
        )
        assert ca.threat_level == "HIGH"

    def test_threat_level_elevated(self):
        """Close + hazardous = ELEVATED."""
        ca = self._make_approach(
            miss_distance_lunar=0.8,
            is_potentially_hazardous=True,
        )
        assert ca.threat_level == "ELEVATED"

    def test_threat_level_watch(self):
        """Moderately close + hazardous = WATCH."""
        ca = self._make_approach(
            miss_distance_lunar=3.0,
            is_potentially_hazardous=True,
        )
        assert ca.threat_level == "WATCH"

    def test_threat_level_notice(self):
        """Within 20 LD = NOTICE."""
        ca = self._make_approach(
            miss_distance_lunar=15.0,
            is_potentially_hazardous=False,
        )
        assert ca.threat_level == "NOTICE"

    def test_threat_level_routine(self):
        """Far away = ROUTINE."""
        ca = self._make_approach(
            miss_distance_lunar=50.0,
            is_potentially_hazardous=False,
        )
        assert ca.threat_level == "ROUTINE"

    def test_approach_id(self):
        ca = self._make_approach(neo_id="12345")
        assert "neo_12345_2026-03-22" == ca.approach_id

    def test_coordinates_str(self):
        ca = self._make_approach(
            miss_distance_lunar=1.30,
            relative_velocity_km_s=15.0,
        )
        assert "miss:1.30LD" in ca.coordinates_str
        assert "vel:15.0km/s" in ca.coordinates_str

    def test_prayer_string(self):
        ca = self._make_approach(
            name="2026 AB1",
            is_potentially_hazardous=True,
            miss_distance_lunar=2.5,
        )
        prayer = ca.to_prayer_string()
        assert "neo-approach:" in prayer
        assert "2026 AB1" in prayer
        assert "hazardous" in prayer
        assert "lunar-distances" in prayer


class TestNASANeoClient:
    """Test NASA NEO API client parsing."""

    def test_parse_feed(self):
        """Test parsing NEO feed response."""
        client = NASANeoClient()

        mock_response = {
            "element_count": 2,
            "near_earth_objects": {
                "2026-03-22": [
                    {
                        "neo_reference_id": "54321",
                        "name": "(2026 XY)",
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 50.0,
                                "estimated_diameter_max": 120.0,
                            }
                        },
                        "is_potentially_hazardous_asteroid": False,
                        "is_sentry_object": False,
                        "absolute_magnitude_h": 22.5,
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-22",
                                "close_approach_date_full": "",
                                "miss_distance": {
                                    "kilometers": "7500000",
                                    "lunar": "19.5",
                                },
                                "relative_velocity": {
                                    "kilometers_per_hour": "54000",
                                },
                            }
                        ],
                    },
                    {
                        "neo_reference_id": "99999",
                        "name": "(2026 HAZARD)",
                        "estimated_diameter": {
                            "meters": {
                                "estimated_diameter_min": 200.0,
                                "estimated_diameter_max": 500.0,
                            }
                        },
                        "is_potentially_hazardous_asteroid": True,
                        "is_sentry_object": False,
                        "close_approach_data": [
                            {
                                "close_approach_date": "2026-03-22",
                                "miss_distance": {
                                    "kilometers": "300000",
                                    "lunar": "0.78",
                                },
                                "relative_velocity": {
                                    "kilometers_per_hour": "72000",
                                },
                            }
                        ],
                    },
                ]
            },
        }

        result = client._parse_feed(
            mock_response,
            date(2026, 3, 22),
            date(2026, 3, 29),
        )

        assert isinstance(result, NEOFeedSummary)
        assert result.element_count == 2
        assert len(result.close_approaches) == 2
        assert result.hazardous_count == 1
        assert result.has_hazardous

        # Should be sorted by distance (closest first)
        assert result.close_approaches[0].miss_distance_km < result.close_approaches[1].miss_distance_km
        assert result.closest_approach.name == "2026 HAZARD"

    def test_parse_empty_feed(self):
        """Test parsing empty feed."""
        client = NASANeoClient()
        result = client._parse_feed(
            {"element_count": 0, "near_earth_objects": {}},
            date.today(),
            date.today(),
        )
        assert result.element_count == 0
        assert len(result.close_approaches) == 0
        assert not result.has_hazardous

    def test_km_h_to_km_s(self):
        assert NASANeoClient._km_h_to_km_s(3600) == pytest.approx(1.0)
        assert NASANeoClient._km_h_to_km_s(72000) == pytest.approx(20.0)


class TestNEOFeedSummary:
    """Test NEOFeedSummary."""

    def test_empty_summary(self):
        summary = NEOFeedSummary(
            element_count=0,
            close_approaches=[],
            start_date=date.today(),
            end_date=date.today(),
        )
        assert not summary.has_hazardous
        assert summary.closest_approach is None


# =============================================================================
# Space Weather Tests
# =============================================================================


class TestSpaceWeatherAlert:
    """Test SpaceWeatherAlert dataclass."""

    def _make_alert(self, **kwargs) -> SpaceWeatherAlert:
        defaults = dict(
            issue_datetime=datetime(2026, 3, 22, 12, 0),
            product_id="ALTK04",
            message="Geomagnetic K-index of 5",
        )
        defaults.update(kwargs)
        return SpaceWeatherAlert(**defaults)

    def test_alert_id(self):
        alert = self._make_alert()
        assert "swpc_ALTK04_" in alert.alert_id

    def test_severity_severe(self):
        alert = self._make_alert(g_scale=GeomagneticScale.G4)
        assert alert.severity == "SEVERE"

    def test_severity_strong(self):
        alert = self._make_alert(g_scale=GeomagneticScale.G3)
        assert alert.severity == "STRONG"

    def test_severity_quiet(self):
        alert = self._make_alert()
        assert alert.severity == "QUIET"

    def test_max_scale(self):
        alert = self._make_alert(
            g_scale=GeomagneticScale.G2,
            s_scale=SolarRadiationScale.S3,
            r_scale=RadioBlackoutScale.R1,
        )
        assert alert.max_scale == 3

    def test_affects_observing_g3(self):
        """G3+ geomagnetic storm affects observing."""
        alert = self._make_alert(g_scale=GeomagneticScale.G3)
        assert alert.affects_observing

    def test_affects_observing_s2(self):
        """S2+ solar radiation affects CCD sensors."""
        alert = self._make_alert(s_scale=SolarRadiationScale.S2)
        assert alert.affects_observing

    def test_affects_observing_high_kp(self):
        """Kp >= 7 affects observing."""
        alert = self._make_alert(kp_index=7)
        assert alert.affects_observing

    def test_no_affect_minor(self):
        """Minor events don't affect observing."""
        alert = self._make_alert(g_scale=GeomagneticScale.G1)
        assert not alert.affects_observing

    def test_aurora_possible_g3(self):
        alert = self._make_alert(g_scale=GeomagneticScale.G3)
        assert alert.aurora_possible

    def test_aurora_possible_high_kp(self):
        alert = self._make_alert(kp_index=8)
        assert alert.aurora_possible

    def test_no_aurora_quiet(self):
        alert = self._make_alert()
        assert not alert.aurora_possible

    def test_prayer_string(self):
        alert = self._make_alert(
            g_scale=GeomagneticScale.G3,
            kp_index=7,
        )
        prayer = alert.to_prayer_string()
        assert "space-weather:" in prayer
        assert "geomagnetic: G3" in prayer
        assert "kp: 7" in prayer
        assert "aurora-possible" in prayer


class TestSpaceWeatherSummary:
    """Test SpaceWeatherSummary."""

    def test_quiet_summary(self):
        summary = SpaceWeatherSummary(alerts=[])
        assert summary.is_quiet
        assert summary.overall_severity == "QUIET"
        assert summary.observing_impact == "no significant impact"

    def test_active_summary(self):
        alert = SpaceWeatherAlert(
            issue_datetime=datetime.now(),
            product_id="test",
            message="G3 Warning",
            g_scale=GeomagneticScale.G3,
        )
        summary = SpaceWeatherSummary(
            alerts=[alert],
            max_g_scale=GeomagneticScale.G3,
            current_kp=6,
        )
        assert not summary.is_quiet
        assert summary.overall_severity == "STRONG"
        assert "aurora" in summary.observing_impact


class TestNOAASpaceWeatherClient:
    """Test NOAA SWPC client parsing."""

    def test_extract_g_scale(self):
        assert NOAASpaceWeatherClient._extract_g_scale("G3 Warning") == GeomagneticScale.G3
        assert NOAASpaceWeatherClient._extract_g_scale("G5 Extreme") == GeomagneticScale.G5
        assert NOAASpaceWeatherClient._extract_g_scale("no storm") is None

    def test_extract_g_scale_keywords(self):
        """Test keyword-based G scale extraction."""
        result = NOAASpaceWeatherClient._extract_g_scale(
            "Geomagnetic Storm conditions extreme expected"
        )
        assert result == GeomagneticScale.G5

    def test_extract_s_scale(self):
        assert NOAASpaceWeatherClient._extract_s_scale("S2 Moderate") == SolarRadiationScale.S2
        assert NOAASpaceWeatherClient._extract_s_scale("no event") is None

    def test_extract_r_scale(self):
        assert NOAASpaceWeatherClient._extract_r_scale("R1 Minor") == RadioBlackoutScale.R1
        assert NOAASpaceWeatherClient._extract_r_scale("clear") is None

    def test_extract_kp(self):
        assert NOAASpaceWeatherClient._extract_kp("Kp=5 expected") == 5
        assert NOAASpaceWeatherClient._extract_kp("Kp: 7") == 7
        assert NOAASpaceWeatherClient._extract_kp("nothing") is None

    def test_parse_kp_index(self):
        """Test Kp index parsing from API data."""
        client = NOAASpaceWeatherClient()

        data = [
            ["time_tag", "Kp", "Kp_flag"],
            ["2026-03-22 00:00:00", "2", ""],
            ["2026-03-22 03:00:00", "3", ""],
            ["2026-03-22 06:00:00", "5", ""],
        ]
        assert client._parse_kp_index(data) == 5

    def test_parse_kp_index_empty(self):
        client = NOAASpaceWeatherClient()
        assert client._parse_kp_index([]) is None
        assert client._parse_kp_index(None) is None

    def test_parse_alerts(self):
        """Test alert parsing."""
        client = NOAASpaceWeatherClient()

        data = [
            {
                "product_id": "ALTK04",
                "issue_datetime": "2026-03-22 12:00:00",
                "message": "NOAA Kp=5 Geomagnetic Storm G1 Warning",
            },
            {
                "product_id": "ALTTP2",
                "issue_datetime": "2026-03-22 14:00:00",
                "message": "Solar Radiation Storm S2 Moderate in effect",
            },
        ]

        alerts = client._parse_alerts(data)
        assert len(alerts) == 2

        assert alerts[0].g_scale == GeomagneticScale.G1
        assert alerts[0].kp_index == 5

        assert alerts[1].s_scale == SolarRadiationScale.S2

    def test_parse_swpc_datetime(self):
        """Test SWPC datetime parsing with multiple formats."""
        dt = NOAASpaceWeatherClient._parse_swpc_datetime("2026-03-22 12:00:00")
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.hour == 12

        dt = NOAASpaceWeatherClient._parse_swpc_datetime("2026-03-22 12:00:00.000")
        assert dt.year == 2026


class TestScaleEnums:
    """Test scale enumerations."""

    def test_geomagnetic_ordering(self):
        assert GeomagneticScale.G0 < GeomagneticScale.G5
        assert GeomagneticScale.G3 >= GeomagneticScale.G3

    def test_solar_radiation_ordering(self):
        assert SolarRadiationScale.S1 < SolarRadiationScale.S4

    def test_radio_blackout_ordering(self):
        assert RadioBlackoutScale.R0 < RadioBlackoutScale.R5


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
