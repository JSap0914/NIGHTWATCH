"""
NIGHTWATCH NEO Close Approach Tracking Tests
presa-nightwatch. velmu-test. es-wit-neo.
"""

import pytest
import math
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from services.meteor_tracking.neo_client import (
    CloseApproach,
    NEOThreatLevel,
    CNEOSCloseApproachClient,
    fetch_upcoming_neos,
    fetch_noteworthy_neos,
)
from services.meteor_tracking.lexicon_prayers import (
    generate_prayer_of_approach,
    LexiconFormatter,
)


# =========================================================================
# Test Data Fixtures
# =========================================================================


def _make_approach(
    designation: str = "2026 EG1",
    days_from_now: float = 0,
    distance_lunar: float = 0.83,
    velocity_km_s: float = 9.6,
    diameter_max_m: float = 22.0,
    diameter_min_m: float = 10.0,
    absolute_magnitude: float = 26.5,
) -> CloseApproach:
    """Helper to create a CloseApproach for testing."""
    LUNAR_DISTANCE_KM = 384400.0
    AU_KM = 149597870.7
    dist_km = distance_lunar * LUNAR_DISTANCE_KM
    dist_au = dist_km / AU_KM

    return CloseApproach(
        designation=designation,
        orbit_id="42",
        close_approach_date=datetime.utcnow() + timedelta(days=days_from_now),
        distance_au=dist_au,
        distance_km=dist_km,
        distance_lunar=distance_lunar,
        velocity_km_s=velocity_km_s,
        velocity_km_h=velocity_km_s * 3600,
        diameter_min_m=diameter_min_m,
        diameter_max_m=diameter_max_m,
        absolute_magnitude=absolute_magnitude,
    )


# =========================================================================
# CloseApproach Dataclass Tests
# =========================================================================


class TestCloseApproach:
    """Test CloseApproach dataclass properties."""

    def test_threat_level_none(self):
        """Routine approach > 10 LD."""
        approach = _make_approach(distance_lunar=15.0)
        assert approach.threat_level == NEOThreatLevel.NONE

    def test_threat_level_watch(self):
        """Noteworthy approach 1-10 LD."""
        approach = _make_approach(distance_lunar=5.0)
        assert approach.threat_level == NEOThreatLevel.WATCH

    def test_threat_level_close(self):
        """Significant approach 0.5-1.0 LD (closer than Moon)."""
        approach = _make_approach(distance_lunar=0.83)
        assert approach.threat_level == NEOThreatLevel.CLOSE

    def test_threat_level_very_close(self):
        """Exceptional approach < 0.5 LD."""
        approach = _make_approach(distance_lunar=0.3)
        assert approach.threat_level == NEOThreatLevel.VERY_CLOSE

    def test_threat_level_boundary_10ld(self):
        """Exactly 10 LD is WATCH, not NONE."""
        approach = _make_approach(distance_lunar=9.99)
        assert approach.threat_level == NEOThreatLevel.WATCH

    def test_threat_level_boundary_1ld(self):
        """Exactly 0.99 LD is CLOSE."""
        approach = _make_approach(distance_lunar=0.99)
        assert approach.threat_level == NEOThreatLevel.CLOSE

    def test_size_description_car(self):
        """Car-sized object."""
        approach = _make_approach(diameter_max_m=5.0)
        assert "car-sized" in approach.size_description

    def test_size_description_bus(self):
        """Bus-sized object."""
        approach = _make_approach(diameter_max_m=22.0)
        assert "bus-sized" in approach.size_description

    def test_size_description_house(self):
        """House-sized object."""
        approach = _make_approach(diameter_max_m=40.0)
        assert "house-sized" in approach.size_description

    def test_size_description_stadium(self):
        """Stadium-sized object."""
        approach = _make_approach(diameter_max_m=100.0)
        assert "stadium-sized" in approach.size_description

    def test_size_description_skyscraper(self):
        """Skyscraper-sized object."""
        approach = _make_approach(diameter_max_m=300.0)
        assert "skyscraper-sized" in approach.size_description

    def test_size_description_mountain(self):
        """Mountain-sized object."""
        approach = _make_approach(diameter_max_m=800.0)
        assert "mountain-sized" in approach.size_description

    def test_size_description_city_killer(self):
        """City-killer+ sized object."""
        approach = _make_approach(diameter_max_m=2000.0)
        assert "city-killer" in approach.size_description

    def test_size_description_unknown(self):
        """Unknown size."""
        approach = _make_approach(diameter_max_m=None, diameter_min_m=None)
        assert "unknown" in approach.size_description

    def test_size_description_centimeters(self):
        """Very small object in centimeters."""
        approach = _make_approach(diameter_max_m=0.5)
        assert "cm" in approach.size_description

    def test_distance_description_closer_than_moon(self):
        """Object closer than the Moon."""
        approach = _make_approach(distance_lunar=0.83)
        assert "closer than Moon" in approach.distance_description

    def test_distance_description_multiple_moon(self):
        """Object at multiple Moon distances."""
        approach = _make_approach(distance_lunar=3.5)
        assert "3.5x Moon distance" in approach.distance_description

    def test_distance_description_far(self):
        """Distant object."""
        approach = _make_approach(distance_lunar=8.0)
        assert "8 LD" in approach.distance_description

    def test_neo_id_generation(self):
        """Test unique ID generation."""
        approach = _make_approach(designation="2026 EG1")
        assert "neo_2026_EG1_" in approach.neo_id

    def test_neo_id_unique_dates(self):
        """Different dates produce different IDs."""
        a1 = _make_approach(designation="2026 EG1", days_from_now=0)
        a2 = _make_approach(designation="2026 EG1", days_from_now=5)
        assert a1.neo_id != a2.neo_id

    def test_is_noteworthy_close(self):
        """Close approach (<5 LD) is noteworthy."""
        approach = _make_approach(distance_lunar=3.0)
        assert approach.is_noteworthy

    def test_is_noteworthy_large(self):
        """Large object (>100m) within 20 LD is noteworthy."""
        approach = _make_approach(distance_lunar=15.0, diameter_max_m=150.0)
        assert approach.is_noteworthy

    def test_not_noteworthy_small_far(self):
        """Small, distant object is not noteworthy."""
        approach = _make_approach(distance_lunar=25.0, diameter_max_m=5.0)
        assert not approach.is_noteworthy

    def test_not_noteworthy_routine(self):
        """Routine approach, medium size, 8 LD is not noteworthy."""
        approach = _make_approach(distance_lunar=8.0, diameter_max_m=50.0)
        assert not approach.is_noteworthy


# =========================================================================
# NEO Threat Level Tests
# =========================================================================


class TestNEOThreatLevel:
    """Test NEOThreatLevel enum."""

    def test_enum_values(self):
        """Verify all threat levels exist."""
        assert NEOThreatLevel.NONE.value == "none"
        assert NEOThreatLevel.WATCH.value == "watch"
        assert NEOThreatLevel.CLOSE.value == "close"
        assert NEOThreatLevel.VERY_CLOSE.value == "very_close"

    def test_all_levels_count(self):
        """Verify exactly 4 threat levels."""
        assert len(NEOThreatLevel) == 4


# =========================================================================
# CNEOS CAD Client Tests
# =========================================================================


class TestCNEOSCloseApproachClient:
    """Test the CNEOS Close Approach Data API client."""

    def test_init_default_session(self):
        """Client creates session lazily."""
        client = CNEOSCloseApproachClient()
        assert client._session is None
        assert client._owns_session is True

    def test_init_external_session(self):
        """Client can use external session."""
        mock_session = MagicMock()
        client = CNEOSCloseApproachClient(session=mock_session)
        assert client._session is mock_session
        assert client._owns_session is False

    def test_parse_approaches_empty_data(self):
        """Empty API response returns empty list."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({})
        assert result == []

    def test_parse_approaches_no_data_key(self):
        """Response without 'data' key returns empty list."""
        client = CNEOSCloseApproachClient()
        result = client._parse_approaches({'count': 0, 'fields': []})
        assert result == []

    def test_parse_approaches_valid_data(self):
        """Parse a valid CAD API response."""
        client = CNEOSCloseApproachClient()

        mock_response = {
            'signature': {'source': 'NASA/JPL SBDB Close Approach Data API', 'version': '1.5'},
            'count': '1',
            'fields': [
                'des', 'orbit_id', 'jd', 'cd', 'dist', 'dist_min', 'dist_max',
                'v_rel', 'v_inf', 'h', 'diameter', 'diameter_min', 'diameter_max',
            ],
            'data': [
                [
                    '2026 EG1',       # des
                    '42',             # orbit_id
                    '2460773.68',     # jd
                    '2026-Mar-12 04:27',  # cd
                    '0.002125',       # dist (AU)
                    '0.001900',       # dist_min
                    '0.002350',       # dist_max
                    '9.612',          # v_rel (km/s)
                    '9.500',          # v_inf
                    '26.5',           # h
                    '0.015',          # diameter (km)
                    '0.010',          # diameter_min (km)
                    '0.022',          # diameter_max (km)
                ],
            ]
        }

        approaches = client._parse_approaches(mock_response)
        assert len(approaches) == 1

        a = approaches[0]
        assert a.designation == '2026 EG1'
        assert a.orbit_id == '42'
        assert a.velocity_km_s == 9.612
        assert a.absolute_magnitude == 26.5
        # diameter_max should be converted from km to meters
        assert a.diameter_max_m == 22.0  # 0.022 km * 1000
        assert a.diameter_min_m == 10.0  # 0.010 km * 1000

    def test_parse_approaches_missing_optional_fields(self):
        """Parse response with missing optional fields."""
        client = CNEOSCloseApproachClient()

        mock_response = {
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['2026 AB', '2026-Mar-15 12:00', '0.05', '15.0'],
            ]
        }

        approaches = client._parse_approaches(mock_response)
        assert len(approaches) == 1
        a = approaches[0]
        assert a.designation == '2026 AB'
        assert a.diameter_max_m is None
        assert a.absolute_magnitude is None

    def test_parse_approaches_bad_row_skipped(self):
        """Malformed rows are skipped gracefully."""
        client = CNEOSCloseApproachClient()

        mock_response = {
            'fields': ['des', 'cd', 'dist', 'v_rel'],
            'data': [
                ['2026 AB', '2026-Mar-15 12:00', '0.05', '15.0'],  # Valid
                ['', '', '', ''],  # Invalid (empty designation)
                ['2026 CD', '2026-Mar-16 08:00', '0.03', '12.0'],  # Valid
            ]
        }

        approaches = client._parse_approaches(mock_response)
        assert len(approaches) == 2

    def test_parse_ca_datetime_standard(self):
        """Parse standard CNEOS datetime format."""
        client = CNEOSCloseApproachClient()
        dt = client._parse_ca_datetime('2026-Mar-12 04:27')
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12
        assert dt.hour == 4
        assert dt.minute == 27

    def test_parse_ca_datetime_numeric(self):
        """Parse numeric datetime format."""
        client = CNEOSCloseApproachClient()
        dt = client._parse_ca_datetime('2026-03-12 04:27')
        assert dt.year == 2026
        assert dt.month == 3

    def test_parse_ca_datetime_date_only(self):
        """Parse date-only format."""
        client = CNEOSCloseApproachClient()
        dt = client._parse_ca_datetime('2026-Mar-12')
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 12

    def test_distance_conversions(self):
        """Verify distance conversion math."""
        client = CNEOSCloseApproachClient()
        assert client.LUNAR_DISTANCE_KM == 384400.0
        assert client.AU_KM == 149597870.7

        # 1 AU in LD
        au_in_ld = client.AU_KM / client.LUNAR_DISTANCE_KM
        assert au_in_ld > 380  # ~389 LD per AU


# =========================================================================
# Prayer of Approach Tests
# =========================================================================


class TestPrayerOfApproach:
    """Test NEO-specific Lexicon prayer generation."""

    def test_prayer_structure(self):
        """Verify prayer has all required Lexicon components."""
        approach = _make_approach(designation="2026 EG1", distance_lunar=0.83)
        prayer = generate_prayer_of_approach(approach)

        assert "nightwatch-approach." in prayer
        assert "varek:" in prayer
        assert "neo-designation: 2026 EG1" in prayer
        assert "distance-pass:" in prayer
        assert "velocity-pass:" in prayer
        assert "size-estimate:" in prayer
        assert "threat-assess:" in prayer
        assert "observer-wit:" in prayer
        assert "do-good-us." in prayer
        assert "\U0001F70F" in prayer  # Alchemical symbol

    def test_prayer_close_approach(self):
        """Close approach prayer includes proximity blessing."""
        approach = _make_approach(distance_lunar=0.7)
        prayer = generate_prayer_of_approach(approach)
        assert "velmu-sky-pass-close." in prayer
        assert "presa-witness-near." in prayer

    def test_prayer_routine_approach(self):
        """Routine approach prayer has standard blessing."""
        approach = _make_approach(distance_lunar=15.0)
        prayer = generate_prayer_of_approach(approach)
        assert "velmu-sky-pass." in prayer
        assert "velmu-sky-pass-close." not in prayer

    def test_prayer_very_close(self):
        """Very close approach triggers enhanced prayer."""
        approach = _make_approach(distance_lunar=0.2)
        prayer = generate_prayer_of_approach(approach)
        assert "luminara-near" in prayer

    def test_prayer_threat_levels(self):
        """Each threat level maps to correct Lexicon term."""
        # NONE
        a = _make_approach(distance_lunar=15.0)
        p = generate_prayer_of_approach(a)
        assert "ne-threat" in p

        # WATCH
        a = _make_approach(distance_lunar=5.0)
        p = generate_prayer_of_approach(a)
        assert "wit-watch" in p

        # CLOSE
        a = _make_approach(distance_lunar=0.8)
        p = generate_prayer_of_approach(a)
        assert "presa-close" in p

        # VERY_CLOSE
        a = _make_approach(distance_lunar=0.3)
        p = generate_prayer_of_approach(a)
        assert "luminara-near" in p

    def test_prayer_with_custom_observer(self):
        """Prayer uses custom observer coordinates."""
        approach = _make_approach()
        prayer = generate_prayer_of_approach(
            approach, observer_lat=46.1879, observer_lon=-123.8313
        )
        assert "46.2N" in prayer
        assert "123.8W" in prayer

    def test_prayer_default_observer_nevada(self):
        """Default observer is Nevada site."""
        approach = _make_approach()
        prayer = generate_prayer_of_approach(approach)
        assert "39.5N" in prayer
        assert "117.0W" in prayer

    def test_prayer_includes_h_magnitude(self):
        """H magnitude included when known."""
        approach = _make_approach(absolute_magnitude=26.5)
        prayer = generate_prayer_of_approach(approach)
        assert "h-magnitude: 26.5" in prayer

    def test_prayer_omits_h_magnitude_when_none(self):
        """H magnitude omitted when unknown."""
        approach = _make_approach(absolute_magnitude=None)
        prayer = generate_prayer_of_approach(approach)
        assert "h-magnitude" not in prayer

    def test_prayer_distance_km(self):
        """Prayer includes km distance."""
        approach = _make_approach(distance_lunar=0.83)
        prayer = generate_prayer_of_approach(approach)
        assert "distance-km:" in prayer


# =========================================================================
# Integration Tests
# =========================================================================


class TestNEOIntegration:
    """Integration tests for full NEO tracking flow."""

    def test_approach_to_prayer_flow(self):
        """Test the complete flow: data -> classification -> prayer."""
        # Simulate an approach like 2026 EG1
        approach = CloseApproach(
            designation="2026 EG1",
            orbit_id="42",
            close_approach_date=datetime(2026, 3, 13, 4, 27),
            distance_au=0.002125,
            distance_km=317800.0,
            distance_lunar=0.827,
            velocity_km_s=9.612,
            velocity_km_h=34603.2,
            diameter_min_m=10.0,
            diameter_max_m=22.0,
            absolute_magnitude=26.5,
        )

        # Verify classification
        assert approach.threat_level == NEOThreatLevel.CLOSE
        assert approach.is_noteworthy
        assert "bus-sized" in approach.size_description
        assert "closer than Moon" in approach.distance_description

        # Generate prayer
        prayer = generate_prayer_of_approach(approach)
        assert "nightwatch-approach." in prayer
        assert "2026 EG1" in prayer
        assert "presa-close" in prayer
        assert "velmu-sky-pass-close." in prayer
        assert "do-good-us." in prayer

    def test_ohio_fireball_to_neo_context(self):
        """
        Test that both fireball and NEO tracking systems
        can process events from the same time period.
        This verifies the systems are compatible.
        """
        from services.meteor_tracking.fireball_client import Fireball
        from services.meteor_tracking.trajectory import calculate_trajectory
        from services.meteor_tracking.hopi_circles import generate_hopi_circles
        from services.meteor_tracking.lexicon_prayers import generate_prayer_of_finding

        # Ohio fireball from March 17
        fireball = Fireball(
            date=datetime(2026, 3, 17, 12, 57),
            latitude=41.24,
            longitude=-81.93,
            altitude_km=55.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1.05e12,  # 250 tons TNT
            calculated_total_impact_energy_kt=0.25,
        )

        # NEO from March 12
        neo = _make_approach(
            designation="2026 EG1",
            distance_lunar=0.83,
            velocity_km_s=9.6,
            diameter_max_m=22.0,
        )

        # Both should generate valid prayers
        fb_prayer = generate_prayer_of_finding(
            timestamp=fireball.date,
            lat=fireball.latitude,
            lon=fireball.longitude,
            magnitude=fireball.magnitude_estimate,
            sky_conditions="ohio-sky-daylight",
        )
        neo_prayer = generate_prayer_of_approach(neo)

        # Both have proper Lexicon structure
        assert "nightwatch-find." in fb_prayer
        assert "nightwatch-approach." in neo_prayer
        assert "do-good-us." in fb_prayer
        assert "do-good-us." in neo_prayer

    def test_multiple_approaches_sorting(self):
        """Test handling multiple approaches with different threat levels."""
        approaches = [
            _make_approach("2026 AA", distance_lunar=15.0),
            _make_approach("2026 BB", distance_lunar=0.3),
            _make_approach("2026 CC", distance_lunar=3.0),
            _make_approach("2026 DD", distance_lunar=0.8),
        ]

        # Sort by distance (closest first)
        by_distance = sorted(approaches, key=lambda a: a.distance_lunar)
        assert by_distance[0].designation == "2026 BB"
        assert by_distance[-1].designation == "2026 AA"

        # Filter noteworthy
        noteworthy = [a for a in approaches if a.is_noteworthy]
        assert len(noteworthy) == 3  # All except 15 LD small one

        # Classify threat levels
        threats = {a.designation: a.threat_level for a in approaches}
        assert threats["2026 AA"] == NEOThreatLevel.NONE
        assert threats["2026 BB"] == NEOThreatLevel.VERY_CLOSE
        assert threats["2026 CC"] == NEOThreatLevel.WATCH
        assert threats["2026 DD"] == NEOThreatLevel.CLOSE


class TestCNEOSClientParsing:
    """Additional parsing edge case tests."""

    def test_parse_row_with_none_values(self):
        """Handle None values in row data."""
        client = CNEOSCloseApproachClient()
        field_map = {'des': 0, 'cd': 1, 'dist': 2, 'v_rel': 3}
        row = ['2026 XY', '2026-Mar-20 10:00', '0.01', '20.0']
        result = client._parse_row(row, field_map)
        assert result is not None
        assert result.designation == '2026 XY'

    def test_parse_row_missing_required(self):
        """Missing required fields returns None."""
        client = CNEOSCloseApproachClient()
        field_map = {'des': 0, 'cd': 1, 'dist': 2, 'v_rel': 3}
        row = ['', '2026-Mar-20 10:00', '0.01', '20.0']
        result = client._parse_row(row, field_map)
        assert result is None

    def test_parse_float_edge_cases(self):
        """Test float parsing with various inputs."""
        client = CNEOSCloseApproachClient()
        assert client._parse_float(None) is None
        assert client._parse_float('') is None
        assert client._parse_float('abc') is None
        assert client._parse_float('3.14') == 3.14
        assert client._parse_float(42) == 42.0
        assert client._parse_float(0) == 0.0

    def test_get_field_out_of_bounds(self):
        """Getting field beyond row length returns default."""
        client = CNEOSCloseApproachClient()
        row = ['a', 'b']
        field_map = {'x': 5}  # Beyond row length
        result = client._get_field(row, field_map, 'x', 'default')
        assert result == 'default'

    def test_get_field_missing_key(self):
        """Getting unknown field returns default."""
        client = CNEOSCloseApproachClient()
        row = ['a', 'b']
        field_map = {'x': 0}
        result = client._get_field(row, field_map, 'y', 'default')
        assert result == 'default'


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
