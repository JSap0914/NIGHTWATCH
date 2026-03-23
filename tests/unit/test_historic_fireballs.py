"""
NIGHTWATCH Historic Fireball Database Tests
presa-nightwatch. velmu-test.
"""

import pytest
from datetime import datetime

from services.meteor_tracking.historic_fireballs import (
    HistoricFireball,
    HistoricFireballDatabase,
    HISTORIC_FIREBALLS,
)
from services.meteor_tracking.trajectory import TrajectoryResult
from services.meteor_tracking.hopi_circles import SearchPattern


class TestHistoricFireball:
    """Test HistoricFireball dataclass."""

    def test_to_fireball_conversion(self):
        """Test conversion to standard Fireball object."""
        hf = HISTORIC_FIREBALLS[0]  # Chelyabinsk
        fb = hf.to_fireball()
        assert fb.date == hf.date
        assert fb.latitude == hf.latitude
        assert fb.longitude == hf.longitude
        assert fb.velocity_km_s == hf.velocity_km_s

    def test_magnitude_estimate(self):
        """Test magnitude estimation from energy."""
        chelyabinsk = HISTORIC_FIREBALLS[0]
        mag = chelyabinsk.magnitude_estimate
        assert mag is not None
        assert mag < -20  # Chelyabinsk was exceptionally bright

    def test_magnitude_estimate_none_energy(self):
        """Test magnitude returns None when no energy data."""
        hf = HistoricFireball(
            name="Test",
            date=datetime.now(),
            latitude=0,
            longitude=0,
            altitude_km=None,
            velocity_km_s=None,
            total_radiated_energy_j=None,
            calculated_total_impact_energy_kt=None,
            description="test",
            source="test",
        )
        assert hf.magnitude_estimate is None

    def test_get_trajectory_with_endpoint(self):
        """Test trajectory calculation when endpoint data available."""
        # Sutter's Mill has endpoint data
        sutters = None
        for fb in HISTORIC_FIREBALLS:
            if fb.name == "Sutter's Mill":
                sutters = fb
                break

        assert sutters is not None
        traj = sutters.get_trajectory()
        assert traj is not None
        assert isinstance(traj, TrajectoryResult)
        assert traj.velocity_km_s == sutters.velocity_km_s

    def test_get_trajectory_without_endpoint(self):
        """Test trajectory returns None without endpoint data."""
        hf = HistoricFireball(
            name="Test",
            date=datetime.now(),
            latitude=39.5,
            longitude=-117.0,
            altitude_km=80.0,
            velocity_km_s=20.0,
            total_radiated_energy_j=1e12,
            calculated_total_impact_energy_kt=0.1,
            description="test",
            source="test",
        )
        assert hf.get_trajectory() is None

    def test_get_search_pattern_with_recovery(self):
        """Test search pattern generation for recovered meteorites."""
        battle_mountain = None
        for fb in HISTORIC_FIREBALLS:
            if fb.name == "Battle Mountain":
                battle_mountain = fb
                break

        assert battle_mountain is not None
        pattern = battle_mountain.get_search_pattern()
        assert pattern is not None
        assert isinstance(pattern, SearchPattern)
        assert len(pattern.circles) > 0

    def test_distance_from(self):
        """Test distance calculation from a point."""
        chelyabinsk = HISTORIC_FIREBALLS[0]
        # Distance from Nevada home base
        dist = chelyabinsk.distance_from(39.5, -117.0)
        assert dist > 5000  # Should be very far (Russia to Nevada)

        # Battle Mountain should be close to Nevada home base
        battle_mountain = None
        for fb in HISTORIC_FIREBALLS:
            if fb.name == "Battle Mountain":
                battle_mountain = fb
                break

        dist = battle_mountain.distance_from(39.5, -117.0)
        assert dist < 100  # Should be close


class TestHistoricFireballDatabase:
    """Test HistoricFireballDatabase queries."""

    @pytest.fixture
    def db(self):
        return HistoricFireballDatabase()

    def test_count(self, db):
        """Test database has entries."""
        assert db.count > 0
        assert db.count == len(HISTORIC_FIREBALLS)

    def test_get_all(self, db):
        """Test get all fireballs."""
        all_fb = db.get_all()
        assert len(all_fb) == db.count

    def test_get_by_name(self, db):
        """Test lookup by name."""
        fb = db.get_by_name("Chelyabinsk")
        assert fb is not None
        assert fb.name == "Chelyabinsk"
        assert fb.calculated_total_impact_energy_kt == 440.0

    def test_get_by_name_partial(self, db):
        """Test partial name match."""
        fb = db.get_by_name("chelya")
        assert fb is not None
        assert fb.name == "Chelyabinsk"

    def test_get_by_name_not_found(self, db):
        """Test name not found returns None."""
        assert db.get_by_name("nonexistent") is None

    def test_get_by_region(self, db):
        """Test lookup by region."""
        nevada = db.get_by_region("Nevada")
        assert len(nevada) >= 1
        assert any(fb.name == "Battle Mountain" for fb in nevada)

    def test_get_by_tag(self, db):
        """Test lookup by tag."""
        recovered = db.get_by_tag("recovered")
        assert len(recovered) >= 5
        assert all(fb.recovered_meteorites for fb in recovered)

    def test_get_recovered(self, db):
        """Test get recovered meteorites."""
        recovered = db.get_recovered()
        assert len(recovered) >= 5
        for fb in recovered:
            assert fb.recovered_meteorites

    def test_get_predicted_impacts(self, db):
        """Test get pre-discovered asteroids."""
        predicted = db.get_predicted_impacts()
        assert len(predicted) >= 3
        # 2008 TC3 was the first
        names = [fb.name for fb in predicted]
        assert any("TC3" in n or "Almahata" in n for n in names)

    def test_get_nearest_to_nevada(self, db):
        """Test finding nearest events to Nevada home base."""
        nearest = db.get_nearest_to(39.5, -117.0, limit=3)
        assert len(nearest) == 3

        # Should be sorted by distance
        distances = [d for _, d in nearest]
        assert distances == sorted(distances)

        # Battle Mountain should be closest
        assert nearest[0][0].name == "Battle Mountain"

    def test_get_by_date_range(self, db):
        """Test date range query."""
        results = db.get_by_date_range(
            datetime(2012, 1, 1), datetime(2012, 12, 31)
        )
        assert len(results) >= 2  # Sutter's Mill and Battle Mountain

    def test_get_by_month(self, db):
        """Test month-based query."""
        feb = db.get_by_month(2)
        assert len(feb) >= 1  # Chelyabinsk in February

    def test_get_by_energy_min(self, db):
        """Test energy threshold query."""
        big_ones = db.get_by_energy_min(100.0)
        assert len(big_ones) >= 2  # Chelyabinsk (440kt) and Bering Sea (173kt)

    def test_search_full_text(self, db):
        """Test full-text search."""
        results = db.search("carbonaceous")
        assert len(results) >= 1
        assert any("Sutter" in fb.name for fb in results)

    def test_search_by_meteorite_name(self, db):
        """Test search by meteorite classification."""
        results = db.search("aubrite")
        assert len(results) >= 1

    def test_search_by_tag_content(self, db):
        """Test search finds tag content."""
        results = db.search("hopi-circles-test")
        assert len(results) >= 1
        assert results[0].name == "Battle Mountain"

    def test_get_home_region_events(self, db):
        """Test home region event lookup."""
        home = db.get_home_region_events()
        assert len(home) >= 2  # Battle Mountain + Pacific NW

        # Should include Battle Mountain (Nevada)
        names = [fb.name for fb in home]
        assert "Battle Mountain" in names

    def test_format_event_summary(self, db):
        """Test event summary formatting."""
        fb = db.get_by_name("Chelyabinsk")
        summary = db.format_event_summary(fb)

        assert "Chelyabinsk" in summary
        assert "2013-02-15" in summary
        assert "440.000 kt" in summary
        assert "19.2 km/s" in summary
        assert "LL5" in summary

    def test_empty_database(self):
        """Test database with no entries."""
        db = HistoricFireballDatabase(fireballs=[])
        assert db.count == 0
        assert db.get_all() == []
        assert db.get_by_name("anything") is None
        assert db.get_nearest_to(0, 0) == []


class TestHistoricFireballIntegration:
    """Integration tests: historic fireballs through the full pipeline."""

    def test_battle_mountain_full_pipeline(self):
        """Test Battle Mountain through trajectory + Hopi circles + prayer."""
        from services.meteor_tracking.lexicon_prayers import generate_prayer_of_finding

        db = HistoricFireballDatabase()
        bm = db.get_by_name("Battle Mountain")
        assert bm is not None

        # Get trajectory
        traj = bm.get_trajectory()
        assert traj is not None

        # Get search pattern
        pattern = bm.get_search_pattern()
        assert pattern is not None
        assert pattern.circles[0].priority == 1

        # Generate prayer
        prayer = generate_prayer_of_finding(
            timestamp=bm.date,
            lat=bm.latitude,
            lon=bm.longitude,
            magnitude=bm.magnitude_estimate,
            trajectory=traj,
            search_pattern=pattern,
            sky_conditions="nevada-sky-clear",
        )

        assert "nightwatch-find." in prayer
        assert "velmu-sky-gift." in prayer
        assert "do-good-us." in prayer

    def test_nearest_to_all_home_bases(self):
        """Test finding nearest events to each NIGHTWATCH home base."""
        db = HistoricFireballDatabase()

        # Nevada
        nevada_nearest = db.get_nearest_to(39.5, -117.0, limit=1)
        assert nevada_nearest[0][0].name == "Battle Mountain"

        # Astoria
        astoria_nearest = db.get_nearest_to(46.1879, -123.8313, limit=1)
        assert astoria_nearest[0][1] < 500  # Should be within 500 miles

        # Aliso Viejo
        av_nearest = db.get_nearest_to(33.5676, -117.7256, limit=1)
        assert len(av_nearest) >= 1
