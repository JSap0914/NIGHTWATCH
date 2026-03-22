"""
NIGHTWATCH Hourly Watch System Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime, date, timedelta

from services.meteor_tracking.hourly_watch import (
    HourlyWatchBuilder,
    HourlyWatchReport,
    WatchCircle,
    SiteConditions,
)
from services.meteor_tracking.neo_client import CloseApproach, AU_KM, LUNAR_DISTANCE_AU, LUNAR_DISTANCE_KM
from services.meteor_tracking.fireball_client import Fireball, AMSFireball
from services.meteor_tracking.shower_calendar import MeteorShower


class TestWatchCircle:
    """Test WatchCircle dataclass."""

    def test_empty_circle(self):
        circle = WatchCircle(name="Test", radius_description="r=0")
        assert not circle.has_content
        assert circle.objects_tracked == 0

    def test_add_finding(self):
        circle = WatchCircle(name="Test", radius_description="r=0")
        circle.add_finding("found something")
        assert circle.has_content
        assert circle.objects_tracked == 1
        assert "found something" in circle.findings

    def test_add_alert(self):
        circle = WatchCircle(name="Test", radius_description="r=0")
        circle.add_alert("alert!")
        assert circle.has_content
        assert circle.objects_tracked == 0  # alerts don't count as objects
        assert "alert!" in circle.alerts

    def test_multiple_findings(self):
        circle = WatchCircle(name="Test", radius_description="r=0")
        circle.add_finding("a")
        circle.add_finding("b")
        circle.add_finding("c")
        assert circle.objects_tracked == 3


class TestSiteConditions:
    """Test SiteConditions dataclass."""

    def test_defaults(self):
        cond = SiteConditions(
            timestamp=datetime.utcnow(),
            latitude=38.9,
            longitude=-117.4,
            elevation_m=1800.0,
        )
        assert cond.observable is True
        assert cond.cloud_cover_pct is None
        assert cond.sky_quality is None

    def test_with_conditions(self):
        cond = SiteConditions(
            timestamp=datetime.utcnow(),
            latitude=38.9,
            longitude=-117.4,
            elevation_m=1800.0,
            moon_phase="waxing crescent",
            moon_illumination_pct=15.0,
            cloud_cover_pct=10.0,
            wind_speed_mph=5.0,
            sky_quality="clear",
        )
        assert cond.moon_phase == "waxing crescent"
        assert cond.cloud_cover_pct == 10.0


class TestHourlyWatchBuilder:
    """Test the HourlyWatchBuilder."""

    def _make_builder(self) -> HourlyWatchBuilder:
        return HourlyWatchBuilder(
            latitude=38.9,
            longitude=-117.4,
            elevation_m=1800.0,
        )

    def _make_approach(self, **overrides) -> CloseApproach:
        defaults = dict(
            designation="2026 FE2",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 20, 14, 30),
            close_approach_date_full="2026-Mar-20 14:30",
            distance_au=0.004,
            distance_km=0.004 * AU_KM,
            velocity_km_s=12.5,
            velocity_km_h=12.5 * 3600,
            estimated_diameter_min_m=5.0,
            estimated_diameter_max_m=12.0,
            absolute_magnitude_h=26.5,
            is_potentially_hazardous=False,
        )
        defaults.update(overrides)
        return CloseApproach(**defaults)

    def _make_fireball(self, **overrides) -> Fireball:
        defaults = dict(
            date=datetime(2026, 3, 20, 3, 15),
            latitude=39.5,
            longitude=-117.0,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.05,
        )
        defaults.update(overrides)
        return Fireball(**defaults)

    def test_build_empty(self):
        """Test building report with no data."""
        builder = self._make_builder()
        report = builder.build()

        assert isinstance(report, HourlyWatchReport)
        assert report.timestamp is not None
        assert report.site.latitude == 38.9
        assert report.circle_1_zenith.name == "Starting Coords"
        assert report.circle_2_neo.name == "Hopi Circles"
        assert report.circle_3_regional.name == "Home Bases"
        assert report.circle_4_forward.name == "New Days"

    def test_build_with_site_conditions(self):
        """Test with explicit site conditions."""
        builder = self._make_builder()
        conditions = SiteConditions(
            timestamp=datetime.utcnow(),
            latitude=38.9,
            longitude=-117.4,
            elevation_m=1800.0,
            sky_quality="clear",
            moon_phase="waxing crescent",
            moon_illumination_pct=15.0,
            cloud_cover_pct=5.0,
        )

        report = builder.build(site_conditions=conditions)
        assert report.site.sky_quality == "clear"
        # Should have sky quality finding
        findings_str = " ".join(report.circle_1_zenith.findings)
        assert "clear" in findings_str

    def test_build_with_high_clouds_alert(self):
        """Test cloud cover alert trigger."""
        builder = self._make_builder()
        conditions = SiteConditions(
            timestamp=datetime.utcnow(),
            latitude=38.9,
            longitude=-117.4,
            elevation_m=1800.0,
            cloud_cover_pct=75.0,
        )

        report = builder.build(site_conditions=conditions)
        assert len(report.circle_1_zenith.alerts) > 0
        assert any("cloud" in a.lower() for a in report.circle_1_zenith.alerts)

    def test_build_with_high_wind_alert(self):
        """Test wind speed alert trigger."""
        builder = self._make_builder()
        conditions = SiteConditions(
            timestamp=datetime.utcnow(),
            latitude=38.9,
            longitude=-117.4,
            elevation_m=1800.0,
            wind_speed_mph=35.0,
        )

        report = builder.build(site_conditions=conditions)
        assert len(report.circle_1_zenith.alerts) > 0
        assert any("wind" in a.lower() for a in report.circle_1_zenith.alerts)

    def test_build_with_active_showers(self):
        """Test with active meteor showers."""
        builder = self._make_builder()
        shower = MeteorShower(
            name="TestShower",
            peak_start=date.today(),
            peak_end=date.today() + timedelta(days=1),
            zhr=50,
            radiant_ra=230.0,
            radiant_dec=49.0,
            radiant_constellation="Bootes",
            velocity_km_s=41.0,
        )

        report = builder.build(active_showers=[shower])
        findings_str = " ".join(report.circle_1_zenith.findings)
        assert "TestShower" in findings_str

    def test_build_with_neo_approaches(self):
        """Test with NEO close approaches."""
        builder = self._make_builder()
        approach = self._make_approach()

        report = builder.build(neo_approaches=[approach])
        assert report.circle_2_neo.objects_tracked >= 1
        findings_str = " ".join(report.circle_2_neo.findings)
        assert "2026 FE2" in findings_str

    def test_build_with_sub_lunar_neo_alert(self):
        """Test sub-lunar NEO triggers alert."""
        builder = self._make_builder()
        approach = self._make_approach(
            designation="2026 EG1",
            distance_au=LUNAR_DISTANCE_AU * 0.5,
            distance_km=LUNAR_DISTANCE_KM * 0.5,
        )

        report = builder.build(neo_approaches=[approach])
        assert len(report.circle_2_neo.alerts) > 0
        assert any("SUB-LUNAR" in a for a in report.circle_2_neo.alerts)

    def test_build_with_pha_alert(self):
        """Test PHA triggers alert."""
        builder = self._make_builder()
        approach = self._make_approach(
            designation="2026 PHA1",
            is_potentially_hazardous=True,
            absolute_magnitude_h=20.5,
        )

        report = builder.build(neo_approaches=[approach])
        assert any("PHA" in a for a in report.circle_2_neo.alerts)

    def test_build_with_fireballs(self):
        """Test with CNEOS fireball data."""
        builder = self._make_builder()
        fireball = self._make_fireball()

        report = builder.build(recent_fireballs=[fireball])
        assert report.circle_3_regional.objects_tracked >= 1
        findings_str = " ".join(report.circle_3_regional.findings)
        assert "fireball-cneos" in findings_str

    def test_build_with_bright_fireball_alert(self):
        """Test bright fireball triggers alert."""
        builder = self._make_builder()
        fireball = self._make_fireball(total_radiated_energy_j=1e14)
        # magnitude < -8 should trigger alert
        assert fireball.magnitude_estimate is not None
        assert fireball.magnitude_estimate < -8

        report = builder.build(recent_fireballs=[fireball])
        assert len(report.circle_3_regional.alerts) > 0
        assert any("BRIGHT" in a for a in report.circle_3_regional.alerts)

    def test_build_with_ams_debris_alert(self):
        """Test AMS fireball with debris triggers alert."""
        builder = self._make_builder()
        ams = AMSFireball(
            event_id="AMS-2026-1234",
            date=datetime(2026, 3, 8, 17, 55),
            latitude=48.0,
            longitude=10.0,
            magnitude=-12.0,
            duration_seconds=5.0,
            num_reports=3212,
            direction="NW",
            terminal_flash=True,
            fragmentation=True,
            sound_reported=True,
        )

        report = builder.build(recent_ams_fireballs=[ams])
        assert report.circle_3_regional.objects_tracked >= 1
        assert any("DEBRIS" in a for a in report.circle_3_regional.alerts)

    def test_forward_circle_has_upcoming(self):
        """Test forward look circle includes upcoming showers."""
        builder = self._make_builder()
        report = builder.build()
        # Should always have forward look content (upcoming showers or "none" msg)
        assert report.circle_4_forward.has_content

    def test_total_objects(self):
        """Test total object count across circles."""
        builder = self._make_builder()
        approach = self._make_approach()
        fireball = self._make_fireball()

        report = builder.build(
            neo_approaches=[approach],
            recent_fireballs=[fireball],
        )
        assert report.total_objects >= 2

    def test_has_alerts(self):
        """Test alert detection."""
        builder = self._make_builder()
        report = builder.build()
        # Empty report should not have alerts
        assert not report.has_alerts

    def test_has_alerts_with_alert(self):
        """Test alert detection with alert present."""
        builder = self._make_builder()
        approach = self._make_approach(
            distance_au=LUNAR_DISTANCE_AU * 0.5,
            distance_km=LUNAR_DISTANCE_KM * 0.5,
        )
        report = builder.build(neo_approaches=[approach])
        assert report.has_alerts


class TestHourlyWatchReportOutput:
    """Test report output formatting."""

    def _make_report(self, **kwargs) -> HourlyWatchReport:
        builder = HourlyWatchBuilder()
        return builder.build(**kwargs)

    def test_to_log_string(self):
        """Test log string output format."""
        report = self._make_report()
        log = report.to_log_string()

        assert "nightwatch-hourly-watch." in log
        assert "varek:" in log
        assert "site:" in log
        assert "Starting Coords" in log
        assert "Hopi Circles" in log
        assert "Home Bases" in log
        assert "New Days" in log
        assert "objects-total:" in log

    def test_to_log_string_with_data(self):
        """Test log string with actual data."""
        approach = CloseApproach(
            designation="2026 FE2",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 20, 14, 30),
            close_approach_date_full="2026-Mar-20 14:30",
            distance_au=0.004,
            distance_km=0.004 * AU_KM,
            velocity_km_s=12.5,
            velocity_km_h=12.5 * 3600,
            estimated_diameter_min_m=5.0,
            estimated_diameter_max_m=12.0,
            absolute_magnitude_h=26.5,
            is_potentially_hazardous=False,
        )

        report = self._make_report(neo_approaches=[approach])
        log = report.to_log_string()
        assert "2026 FE2" in log

    def test_prayer_in_log(self):
        """Test prayer is included in log output."""
        report = self._make_report()
        log = report.to_log_string()
        assert "es-home-nightwatch." in log
        assert "velmu-sky." in log
        assert "do-good-us." in log

    def test_alert_prayer_content(self):
        """Test prayer content changes with alerts."""
        approach = CloseApproach(
            designation="2026 CLOSE",
            orbit_id="1",
            close_approach_date=datetime(2026, 3, 20),
            close_approach_date_full="2026-Mar-20",
            distance_au=LUNAR_DISTANCE_AU * 0.3,
            distance_km=LUNAR_DISTANCE_KM * 0.3,
            velocity_km_s=20.0,
            velocity_km_h=72000.0,
            estimated_diameter_min_m=5.0,
            estimated_diameter_max_m=15.0,
            absolute_magnitude_h=26.0,
            is_potentially_hazardous=False,
        )

        report = self._make_report(neo_approaches=[approach])
        log = report.to_log_string()
        assert "presa-heightened." in log
        assert "nightwatch-alert-count:" in log

    def test_quiet_sky_prayer(self):
        """Test prayer for quiet sky (no alerts)."""
        report = self._make_report()
        log = report.to_log_string()
        assert "sky-quiet-watch." in log


class TestMultipleNEOSorting:
    """Test NEO sorting in Circle 2."""

    def test_approaches_sorted_by_distance(self):
        """Test NEO approaches are sorted closest first."""
        builder = HourlyWatchBuilder()

        far = CloseApproach(
            designation="FAR_ONE",
            orbit_id="1",
            close_approach_date=datetime(2026, 3, 20),
            close_approach_date_full="2026-Mar-20",
            distance_au=0.04,
            distance_km=0.04 * AU_KM,
            velocity_km_s=10.0,
            velocity_km_h=36000.0,
            estimated_diameter_min_m=5.0,
            estimated_diameter_max_m=10.0,
            absolute_magnitude_h=27.0,
            is_potentially_hazardous=False,
        )
        close = CloseApproach(
            designation="CLOSE_ONE",
            orbit_id="2",
            close_approach_date=datetime(2026, 3, 20),
            close_approach_date_full="2026-Mar-20",
            distance_au=0.001,
            distance_km=0.001 * AU_KM,
            velocity_km_s=15.0,
            velocity_km_h=54000.0,
            estimated_diameter_min_m=8.0,
            estimated_diameter_max_m=20.0,
            absolute_magnitude_h=25.0,
            is_potentially_hazardous=False,
        )

        report = builder.build(neo_approaches=[far, close])
        # First finding should be the closer one
        assert "CLOSE_ONE" in report.circle_2_neo.findings[0]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
