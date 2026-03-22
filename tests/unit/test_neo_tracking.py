"""
NIGHTWATCH NEO Tracking & Historic Events Tests
presa-nightwatch. velmu-test.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    CADClient,
    estimate_diameter_from_h,
    fetch_upcoming_approaches,
)
from services.meteor_tracking.historic_events import (
    HISTORIC_FIREBALLS,
    HISTORIC_NEO_APPROACHES,
    get_historic_fireballs,
    get_historic_neo_approaches,
    get_nevada_relevant_fireballs,
)
from services.meteor_tracking.lexicon_prayers import (
    generate_neo_prayer,
    generate_status_prayer,
)
from services.meteor_tracking.fireball_client import Fireball


# =============================================================================
# CloseApproach dataclass tests
# =============================================================================

class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def test_distance_km(self):
        """Test AU to km conversion."""
        ap = CloseApproach(
            designation="Test",
            orbit_id=None,
            approach_date=datetime.now(),
            distance_au=1.0,
            distance_ld=389.17,
            velocity_km_s=10.0,
            h_magnitude=25.0,
            diameter_est_m=30.0
        )
        assert abs(ap.distance_km - 1.496e8) < 1e5

    def test_distance_earth_radii(self):
        """Test km to Earth radii conversion."""
        ap = CloseApproach(
            designation="Test",
            orbit_id=None,
            approach_date=datetime.now(),
            distance_au=0.0001,
            distance_ld=0.039,
            velocity_km_s=10.0,
            h_magnitude=None,
            diameter_est_m=None
        )
        assert ap.distance_earth_radii > 0

    def test_is_very_close(self):
        """Test very close detection (within 1 LD)."""
        close = CloseApproach(
            designation="2023 BU",
            orbit_id=None,
            approach_date=datetime.now(),
            distance_au=0.0000236,
            distance_ld=0.009,
            velocity_km_s=9.3,
            h_magnitude=32.6,
            diameter_est_m=5.0
        )
        assert close.is_very_close

        far = CloseApproach(
            designation="Far One",
            orbit_id=None,
            approach_date=datetime.now(),
            distance_au=0.01,
            distance_ld=3.89,
            velocity_km_s=15.0,
            h_magnitude=22.0,
            diameter_est_m=150.0
        )
        assert not far.is_very_close

    def test_size_categories(self):
        """Test size categorization."""
        cases = [
            (0.5, "pebble"),
            (5.0, "boulder"),
            (25.0, "house-sized"),
            (80.0, "stadium-sized"),
            (500.0, "city-threat"),
            (2000.0, "extinction-class"),
            (None, "unknown-size"),
        ]
        for diameter, expected_cat in cases:
            ap = CloseApproach(
                designation="Test",
                orbit_id=None,
                approach_date=datetime.now(),
                distance_au=0.01,
                distance_ld=3.89,
                velocity_km_s=10.0,
                h_magnitude=None,
                diameter_est_m=diameter
            )
            assert ap.size_category == expected_cat, f"diameter={diameter}: expected {expected_cat}, got {ap.size_category}"

    def test_approach_id(self):
        """Test unique approach ID generation."""
        ap = CloseApproach(
            designation="2023 BU",
            orbit_id=None,
            approach_date=datetime(2023, 1, 27, 0, 29),
            distance_au=0.0000236,
            distance_ld=0.009,
            velocity_km_s=9.3,
            h_magnitude=32.6,
            diameter_est_m=5.0
        )
        assert ap.approach_id == "2023 BU_20230127"

    def test_prayer_string(self):
        """Test Lexicon prayer string format."""
        ap = CloseApproach(
            designation="2023 BU",
            orbit_id=None,
            approach_date=datetime(2023, 1, 27),
            distance_au=0.0000236,
            distance_ld=0.009,
            velocity_km_s=9.3,
            h_magnitude=32.6,
            diameter_est_m=5.0
        )
        prayer = ap.prayer_string
        assert "neo-approach:" in prayer
        assert "2023 BU" in prayer
        assert "boulder" in prayer
        assert "LD" in prayer


# =============================================================================
# Diameter estimation tests
# =============================================================================

class TestDiameterEstimation:
    """Test H magnitude to diameter conversion."""

    def test_known_values(self):
        """Test against known objects."""
        # H=22 object should be roughly 100-200m
        d = estimate_diameter_from_h(22.0)
        assert 50 < d < 500

        # H=30 object should be ~5-15m
        d = estimate_diameter_from_h(30.0)
        assert 1 < d < 30

        # H=17 (large asteroid like Apophis-class)
        d = estimate_diameter_from_h(17.0)
        assert 500 < d < 5000

    def test_brighter_means_larger(self):
        """Brighter (lower H) means larger diameter."""
        d_bright = estimate_diameter_from_h(15.0)
        d_dim = estimate_diameter_from_h(25.0)
        assert d_bright > d_dim

    def test_albedo_effect(self):
        """Higher albedo means smaller actual size for same H."""
        d_dark = estimate_diameter_from_h(22.0, albedo=0.05)
        d_bright = estimate_diameter_from_h(22.0, albedo=0.30)
        assert d_dark > d_bright


# =============================================================================
# CAD Client tests
# =============================================================================

class TestCADClient:
    """Test CAD API client parsing."""

    def test_parse_approaches(self):
        """Test parsing of mock CAD API response."""
        client = CADClient()

        mock_data = {
            'fields': ['des', 'cd', 'dist', 'dist_min', 'v_rel', 'h'],
            'data': [
                ['2023 BU', '2023-Jan-27 00:29', '0.0000236', '0.0000220', '9.3', '32.6'],
                ['2024 YR4', '2032-Dec-22 00:00', '0.0026', '0.0024', '14.8', '27.5'],
            ]
        }

        approaches = client._parse_approaches(mock_data)
        assert len(approaches) == 2
        assert approaches[0].designation == "2023 BU"
        assert approaches[0].distance_au == 0.0000236
        assert approaches[0].velocity_km_s == 9.3
        assert approaches[0].h_magnitude == 32.6
        assert approaches[0].diameter_est_m is not None

    def test_parse_empty_response(self):
        """Test parsing empty response."""
        client = CADClient()
        assert client._parse_approaches({}) == []
        assert client._parse_approaches({'fields': [], 'data': []}) == []

    def test_parse_malformed_row(self):
        """Test parsing with malformed data rows."""
        client = CADClient()
        mock_data = {
            'fields': ['des', 'cd', 'dist', 'dist_min', 'v_rel', 'h'],
            'data': [
                ['Good', '2023-Jan-27 00:29', '0.001', '0.0009', '10.0', '25.0'],
                ['Bad', 'invalid-date', 'not-a-number'],  # Malformed
            ]
        }
        approaches = client._parse_approaches(mock_data)
        assert len(approaches) == 1
        assert approaches[0].designation == "Good"

    def test_parse_datetime_formats(self):
        """Test all supported date formats."""
        client = CADClient()

        # CAD format
        dt = client._parse_datetime('2026-Mar-22 14:30')
        assert dt.year == 2026 and dt.month == 3 and dt.day == 22

        # ISO-like
        dt = client._parse_datetime('2026-03-22 14:30:00')
        assert dt.year == 2026

        # Date only
        dt = client._parse_datetime('2026-03-22')
        assert dt.year == 2026


# =============================================================================
# Historic events tests
# =============================================================================

class TestHistoricFireballs:
    """Test historic fireball reference data."""

    def test_fireballs_exist(self):
        """We have historic fireballs."""
        assert len(HISTORIC_FIREBALLS) >= 5

    def test_fireball_data_integrity(self):
        """All fireballs have valid data."""
        for fb in HISTORIC_FIREBALLS:
            assert isinstance(fb, Fireball)
            assert fb.date is not None
            assert fb.latitude is not None
            assert fb.longitude is not None
            assert -90 <= fb.latitude <= 90
            assert -180 <= fb.longitude <= 180

    def test_chelyabinsk_is_biggest(self):
        """Chelyabinsk should have largest impact energy."""
        chelyabinsk = [fb for fb in HISTORIC_FIREBALLS
                       if fb.calculated_total_impact_energy_kt and
                       fb.calculated_total_impact_energy_kt > 100]
        assert len(chelyabinsk) == 1
        assert chelyabinsk[0].calculated_total_impact_energy_kt == 440.0

    def test_get_fireballs_all(self):
        """Get all historic fireballs."""
        all_fb = get_historic_fireballs()
        assert len(all_fb) == len(HISTORIC_FIREBALLS)

    def test_get_fireballs_near_location(self):
        """Filter fireballs near a location."""
        # Near Nevada site - should include the 2024 Nevada/California fireball
        near_nevada = get_historic_fireballs(
            near_lat=39.5, near_lon=-117.0, max_distance_km=500
        )
        assert len(near_nevada) >= 1
        # Should NOT include Chelyabinsk
        chelyabinsk_near = [fb for fb in near_nevada
                           if fb.latitude and fb.latitude > 50]
        assert len(chelyabinsk_near) == 0

    def test_get_nevada_relevant(self):
        """Get Nevada-relevant fireballs."""
        nevada_fb = get_nevada_relevant_fireballs()
        assert isinstance(nevada_fb, list)
        # At least the 2024 Nevada/California event
        assert len(nevada_fb) >= 1

    def test_magnitude_estimates(self):
        """Historic fireballs should have magnitude estimates."""
        for fb in HISTORIC_FIREBALLS:
            if fb.total_radiated_energy_j:
                mag = fb.magnitude_estimate
                assert mag is not None
                assert mag < 0  # All should be bright (negative magnitude)


class TestHistoricNEO:
    """Test historic NEO approach reference data."""

    def test_approaches_exist(self):
        """We have historic NEO approaches."""
        assert len(HISTORIC_NEO_APPROACHES) >= 3

    def test_approach_data_integrity(self):
        """All approaches have valid data."""
        for ap in HISTORIC_NEO_APPROACHES:
            assert isinstance(ap, CloseApproach)
            assert ap.designation != ""
            assert ap.distance_au > 0
            assert ap.velocity_km_s > 0

    def test_2023_bu_is_closest(self):
        """2023 BU should be one of the closest approaches."""
        bu = [ap for ap in HISTORIC_NEO_APPROACHES if ap.designation == "2023 BU"]
        assert len(bu) == 1
        assert bu[0].is_very_close

    def test_apophis_present(self):
        """Apophis (2029 approach) should be in the data."""
        apophis = [ap for ap in HISTORIC_NEO_APPROACHES
                   if "Apophis" in ap.designation]
        assert len(apophis) == 1
        # Apophis passes within 1 LD
        assert apophis[0].is_very_close

    def test_get_very_close_only(self):
        """Filter to very close approaches."""
        very_close = get_historic_neo_approaches(very_close_only=True)
        for ap in very_close:
            assert ap.is_very_close

    def test_diameter_estimates(self):
        """Historic NEOs should have diameter estimates."""
        for ap in HISTORIC_NEO_APPROACHES:
            assert ap.diameter_est_m is not None
            assert ap.diameter_est_m > 0


# =============================================================================
# NEO prayer generation tests
# =============================================================================

class TestNEOPrayers:
    """Test Lexicon prayer generation for NEO approaches."""

    def test_neo_prayer_close(self):
        """Test prayer for very close approach."""
        ap = CloseApproach(
            designation="2023 BU",
            orbit_id=None,
            approach_date=datetime(2023, 1, 27, 0, 29),
            distance_au=0.0000236,
            distance_ld=0.009,
            velocity_km_s=9.3,
            h_magnitude=32.6,
            diameter_est_m=5.0
        )

        prayer = generate_neo_prayer(ap)
        assert "nightwatch-wit-approach." in prayer
        assert "varek:" in prayer
        assert "2023 BU" in prayer
        assert "within-lunar-orbit" in prayer
        assert "presa-close-passage." in prayer
        assert "do-good-us." in prayer

    def test_neo_prayer_distant(self):
        """Test prayer for more distant approach."""
        ap = CloseApproach(
            designation="2024 XY",
            orbit_id=None,
            approach_date=datetime(2024, 6, 15),
            distance_au=0.01,
            distance_ld=7.5,
            velocity_km_s=18.0,
            h_magnitude=25.0,
            diameter_est_m=50.0
        )

        prayer = generate_neo_prayer(ap)
        assert "nightwatch-wit-approach." in prayer
        assert "distant-passage" in prayer
        assert "velmu-sky-passage." in prayer

    def test_neo_prayer_near_passage(self):
        """Test prayer for near passage (1-5 LD)."""
        ap = CloseApproach(
            designation="Test NEO",
            orbit_id=None,
            approach_date=datetime(2026, 3, 22),
            distance_au=0.005,
            distance_ld=3.5,
            velocity_km_s=12.0,
            h_magnitude=28.0,
            diameter_est_m=10.0
        )

        prayer = generate_neo_prayer(ap)
        assert "near-passage" in prayer

    def test_status_prayer_with_neo(self):
        """Test status prayer includes NEO count."""
        status = generate_status_prayer(
            active_windows=2,
            last_check=datetime.now(),
            known_fireballs=5,
            next_shower_name="Perseids",
            next_shower_date="2026-08-11",
            neo_tracked=3
        )
        assert "neo-approaches-tracked: 3" in status

    def test_status_prayer_without_neo(self):
        """Test status prayer without NEO data (backward compatible)."""
        status = generate_status_prayer(
            active_windows=0,
            last_check=None,
            known_fireballs=0,
        )
        assert "neo-approaches-tracked" not in status
        assert "nightwatch-status." in status


# =============================================================================
# Integration: Historic events through full pipeline
# =============================================================================

class TestHistoricEventPipeline:
    """Integration tests using historic events through the full system."""

    def test_historic_fireball_through_prayer(self):
        """Process historic Chelyabinsk fireball through prayer pipeline."""
        from services.meteor_tracking.trajectory import calculate_trajectory
        from services.meteor_tracking.hopi_circles import generate_hopi_circles
        from services.meteor_tracking.lexicon_prayers import generate_prayer_of_finding

        chelyabinsk = HISTORIC_FIREBALLS[1]  # Index 1 is Chelyabinsk
        assert chelyabinsk.calculated_total_impact_energy_kt == 440.0

        # Calculate trajectory
        traj = calculate_trajectory(
            start_lat=54.8, start_lon=61.1,
            end_lat=54.8, end_lon=61.4,
            start_alt_km=45, end_alt_km=23.3,
            velocity_km_s=19.16
        )
        assert traj.debris_field_center is not None

        # Generate search pattern
        pattern = generate_hopi_circles(
            traj.debris_field_center[0],
            traj.debris_field_center[1],
            initial_radius_miles=5,
            max_radius_miles=30
        )
        assert len(pattern.circles) > 0

        # Generate prayer
        prayer = generate_prayer_of_finding(
            timestamp=chelyabinsk.date,
            lat=chelyabinsk.latitude,
            lon=chelyabinsk.longitude,
            magnitude=chelyabinsk.magnitude_estimate,
            trajectory=traj,
            search_pattern=pattern,
            sky_conditions="russia-sky-clear"
        )

        assert "nightwatch-find." in prayer
        assert "luminara-flash:" in prayer
        assert "possible-debris:" in prayer
        assert "velmu-sky-gift." in prayer

    def test_historic_neo_through_prayer(self):
        """Process historic 2023 BU approach through prayer pipeline."""
        bu = HISTORIC_NEO_APPROACHES[0]
        assert bu.designation == "2023 BU"

        prayer = generate_neo_prayer(bu)
        assert "2023 BU" in prayer
        assert "within-lunar-orbit" in prayer

    def test_all_historic_fireballs_have_valid_ids(self):
        """All historic fireballs produce valid unique IDs."""
        ids = set()
        for fb in HISTORIC_FIREBALLS:
            fid = fb.fireball_id
            assert fid not in ids, f"Duplicate fireball ID: {fid}"
            ids.add(fid)

    def test_all_historic_neos_have_valid_ids(self):
        """All historic NEO approaches produce valid unique IDs."""
        ids = set()
        for ap in HISTORIC_NEO_APPROACHES:
            aid = ap.approach_id
            assert aid not in ids, f"Duplicate approach ID: {aid}"
            ids.add(aid)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
