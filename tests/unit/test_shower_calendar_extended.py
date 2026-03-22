"""
NIGHTWATCH Extended Shower Calendar Tests
Tests for newly added showers and calendar functionality.
"""

import pytest
from datetime import date, datetime

from services.meteor_tracking.shower_calendar import (
    ShowerCalendar,
    MeteorShower,
    METEOR_SHOWERS_2026,
    get_current_shower,
    get_next_major_shower,
)


class TestNewShowers:
    """Test newly added meteor showers."""

    def test_eta_virginids_exists(self):
        """Eta Virginids should be in the calendar."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Eta Virginids")
        assert shower is not None
        assert shower.name == "Eta Virginids"
        assert shower.peak_start.month == 3
        assert shower.zhr == 2
        assert shower.radiant_constellation == "Virgo"

    def test_eta_virginids_notes(self):
        """Eta Virginids should mention fireball cycle."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Eta Virginids")
        assert "fireball" in shower.notes.lower()
        assert "4yr" in shower.notes or "4-year" in shower.notes

    def test_gamma_normids_exists(self):
        """Gamma Normids should be in the calendar."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Gamma Normids")
        assert shower is not None
        assert shower.name == "Gamma Normids"
        assert shower.peak_start.month == 3
        assert shower.zhr == 6
        assert shower.velocity_km_s == 56.0

    def test_antihelion_source_exists(self):
        """Antihelion Source should be in the calendar."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Antihelion")
        assert shower is not None
        assert shower.name == "Antihelion Source"
        # Year-round shower
        assert shower.peak_start.month == 1
        assert shower.peak_end.month == 12
        assert shower.zhr == 2

    def test_nu_cygnids_exists(self):
        """Nu Cygnids should be in the calendar."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Nu Cygnids")
        assert shower is not None
        assert shower.name == "Nu Cygnids"
        assert shower.radiant_constellation == "Cygnus"

    def test_antihelion_always_active(self):
        """Antihelion Source should always be active (year-round)."""
        calendar = ShowerCalendar()
        shower = calendar.get_shower_by_name("Antihelion")
        assert shower.is_active  # Always active

    def test_shower_count_increased(self):
        """Calendar should have more showers than before."""
        # Originally had 9 showers, now should have 13
        assert len(METEOR_SHOWERS_2026) >= 13


class TestShowerCalendarParsing:
    """Test shower parsing with new showers."""

    def test_parse_virginids_reference(self):
        """Should find Eta Virginids from text."""
        calendar = ShowerCalendar()
        shower = calendar.parse_shower_reference("Watch for Eta Virginids")
        assert shower is not None
        assert "Virginid" in shower.name

    def test_parse_march_reference(self):
        """March reference should find a March shower."""
        calendar = ShowerCalendar()
        shower = calendar.parse_shower_reference("March meteor shower")
        assert shower is not None
        assert shower.peak_start.month == 3

    def test_parse_cygnus_reference(self):
        """Should find Nu Cygnids."""
        calendar = ShowerCalendar()
        shower = calendar.parse_shower_reference("Nu Cygnids activity")
        assert shower is not None
        assert shower.name == "Nu Cygnids"


class TestCalendarOrdering:
    """Test that showers are properly ordered in the calendar."""

    def test_showers_ordered_by_peak(self):
        """Showers should be in roughly chronological order by peak."""
        # Note: Antihelion is year-round so it's an exception
        peaks = []
        for shower in METEOR_SHOWERS_2026:
            if shower.name != "Antihelion Source":
                peaks.append(shower.peak_start)

        for i in range(len(peaks) - 1):
            assert peaks[i] <= peaks[i + 1], (
                f"Showers out of order: {METEOR_SHOWERS_2026[i].name} "
                f"({peaks[i]}) after {METEOR_SHOWERS_2026[i+1].name} ({peaks[i+1]})"
            )

    def test_all_showers_have_required_fields(self):
        """Every shower should have all required fields."""
        for shower in METEOR_SHOWERS_2026:
            assert shower.name
            assert shower.peak_start
            assert shower.peak_end
            assert shower.zhr >= 0
            assert shower.radiant_ra >= 0
            assert -90 <= shower.radiant_dec <= 90
            assert shower.radiant_constellation
            assert shower.velocity_km_s > 0
            assert shower.peak_start <= shower.peak_end


class TestMeteorShowerProperties:
    """Test MeteorShower property methods."""

    def test_days_until_peak_future(self):
        """Test days_until_peak for future shower."""
        shower = MeteorShower(
            name="Test",
            peak_start=date(2099, 8, 12),
            peak_end=date(2099, 8, 13),
            zhr=100,
            radiant_ra=46.0,
            radiant_dec=58.0,
            radiant_constellation="Test",
            velocity_km_s=59.0,
        )
        assert shower.days_until_peak() > 0

    def test_days_until_peak_past(self):
        """Test days_until_peak for past shower."""
        shower = MeteorShower(
            name="Test",
            peak_start=date(2020, 1, 1),
            peak_end=date(2020, 1, 2),
            zhr=10,
            radiant_ra=0.0,
            radiant_dec=0.0,
            radiant_constellation="Test",
            velocity_km_s=20.0,
        )
        assert shower.days_until_peak() < 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
