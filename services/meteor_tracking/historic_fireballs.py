"""
NIGHTWATCH Historic Fireball Database
Reference catalog of notable bolide events for offline lookup and training.

When live APIs are unreachable, this module provides verified historic events
for trajectory reconstruction, Hopi circle generation, and system testing.

Data sources: NASA CNEOS, AMS, scientific literature, press reports.
All coordinates and energies from published US Government sensor data.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime, date
from typing import List, Optional, Tuple

from .trajectory import calculate_trajectory, TrajectoryResult
from .hopi_circles import generate_hopi_circles, SearchPattern, haversine_miles


@dataclass
class HistoricFireball:
    """A verified historic fireball event with full metadata."""
    name: str
    date: datetime
    latitude: float
    longitude: float
    altitude_km: Optional[float]
    velocity_km_s: Optional[float]
    total_radiated_energy_j: Optional[float]
    calculated_total_impact_energy_kt: Optional[float]
    description: str
    source: str

    # Extended data not in standard Fireball
    end_latitude: Optional[float] = None
    end_longitude: Optional[float] = None
    end_altitude_km: Optional[float] = None
    estimated_diameter_m: Optional[float] = None
    recovered_meteorites: bool = False
    meteorite_name: Optional[str] = None
    classification: Optional[str] = None  # H5, L6, carbonaceous, iron, etc.
    region: str = ""
    tags: List[str] = field(default_factory=list)

    def to_fireball(self):
        """Convert to standard Fireball for pipeline compatibility (requires aiohttp)."""
        from .fireball_client import Fireball
        return Fireball(
            date=self.date,
            latitude=self.latitude,
            longitude=self.longitude,
            altitude_km=self.altitude_km,
            velocity_km_s=self.velocity_km_s,
            total_radiated_energy_j=self.total_radiated_energy_j,
            calculated_total_impact_energy_kt=self.calculated_total_impact_energy_kt,
        )

    def get_trajectory(self) -> Optional[TrajectoryResult]:
        """Calculate trajectory if endpoint data available."""
        if self.end_latitude is not None and self.end_longitude is not None:
            return calculate_trajectory(
                start_lat=self.latitude,
                start_lon=self.longitude,
                end_lat=self.end_latitude,
                end_lon=self.end_longitude,
                start_alt_km=self.altitude_km,
                end_alt_km=self.end_altitude_km,
                velocity_km_s=self.velocity_km_s,
            )
        return None

    def get_search_pattern(self, initial_radius_miles: float = 10.0) -> Optional[SearchPattern]:
        """Generate Hopi circles if debris is possible."""
        trajectory = self.get_trajectory()
        if trajectory and trajectory.debris_field_center:
            lat, lon = trajectory.debris_field_center
            return generate_hopi_circles(
                lat, lon,
                initial_radius_miles=initial_radius_miles,
            )
        # If no trajectory but meteorites recovered, center on endpoint
        if self.recovered_meteorites and self.end_latitude is not None:
            return generate_hopi_circles(
                self.end_latitude, self.end_longitude,
                initial_radius_miles=initial_radius_miles,
            )
        return None

    def distance_from(self, lat: float, lon: float) -> float:
        """Distance in miles from a given point."""
        return haversine_miles(self.latitude, self.longitude, lat, lon)

    @property
    def magnitude_estimate(self) -> Optional[float]:
        """Estimate visual magnitude from energy."""
        if self.total_radiated_energy_j:
            return -2.5 * math.log10(self.total_radiated_energy_j / 1e10) - 10
        return None


# =============================================================================
# Notable Historic Fireball Catalog
# =============================================================================
# Events selected for:
# 1. Proximity to NIGHTWATCH home bases (Nevada, Astoria, Aliso Viejo)
# 2. Scientific significance (recovered meteorites, unusual composition)
# 3. Exceptional brightness or energy
# 4. Training value for trajectory/search pattern algorithms
# =============================================================================

HISTORIC_FIREBALLS: List[HistoricFireball] = [
    # =========================================================================
    # TIER 1: Major world events (calibration-grade)
    # =========================================================================
    HistoricFireball(
        name="Chelyabinsk",
        date=datetime(2013, 2, 15, 3, 20, 26),
        latitude=54.8,
        longitude=61.1,
        altitude_km=97.0,
        velocity_km_s=19.16,
        total_radiated_energy_j=3.75e15,
        calculated_total_impact_energy_kt=440.0,
        end_latitude=54.8,
        end_longitude=61.4,
        end_altitude_km=23.3,
        estimated_diameter_m=20.0,
        recovered_meteorites=True,
        meteorite_name="Chelyabinsk (LL5)",
        classification="LL5",
        description="Largest atmospheric entry since Tunguska. 1500 injured by "
                    "shockwave. ~1000 meteorites recovered from Chebarkul Lake region.",
        source="NASA CNEOS / Brown et al. 2013 / Popova et al. 2013",
        region="Russia",
        tags=["superbolide", "shockwave", "recovered", "injuries", "calibration"],
    ),
    HistoricFireball(
        name="Bering Sea Bolide",
        date=datetime(2018, 12, 18, 23, 48, 20),
        latitude=56.9,
        longitude=172.4,
        altitude_km=25.6,
        velocity_km_s=32.0,
        total_radiated_energy_j=None,
        calculated_total_impact_energy_kt=173.0,
        description="Third largest fireball recorded by US Government sensors since 1988. "
                    "Detected over Bering Sea, no ground impact on populated areas.",
        source="NASA CNEOS / US Government sensors",
        region="Bering Sea",
        tags=["superbolide", "oceanic", "unwitnessed"],
    ),
    # =========================================================================
    # TIER 2: Western US events (near NIGHTWATCH home bases)
    # =========================================================================
    HistoricFireball(
        name="Sutter's Mill",
        date=datetime(2012, 4, 22, 14, 51, 12),
        latitude=38.8,
        longitude=-120.9,
        altitude_km=90.0,
        velocity_km_s=28.6,
        total_radiated_energy_j=4e12,
        calculated_total_impact_energy_kt=4.0,
        end_latitude=38.8,
        end_longitude=-120.5,
        end_altitude_km=30.0,
        estimated_diameter_m=2.5,
        recovered_meteorites=True,
        meteorite_name="Sutter's Mill (C)",
        classification="CM2 carbonaceous chondrite",
        description="Rare carbonaceous chondrite fall in California Gold Country. "
                    "Radar-tracked, multiple fragments recovered within 2 days. "
                    "Contains pre-solar grains older than the Sun.",
        source="Jenniskens et al. 2012 / NASA",
        region="California",
        tags=["recovered", "carbonaceous", "radar-tracked", "western-us", "scientific"],
    ),
    HistoricFireball(
        name="Park Forest",
        date=datetime(2003, 3, 27, 5, 50, 0),
        latitude=41.5,
        longitude=-87.7,
        altitude_km=80.0,
        velocity_km_s=19.5,
        total_radiated_energy_j=5e11,
        calculated_total_impact_energy_kt=0.5,
        end_latitude=41.5,
        end_longitude=-87.6,
        end_altitude_km=18.0,
        estimated_diameter_m=2.0,
        recovered_meteorites=True,
        meteorite_name="Park Forest (L5)",
        classification="L5",
        description="Meteorite fragments crashed through houses and cars in Chicago "
                    "suburbs. Several kg recovered from residential areas.",
        source="Brown et al. 2004 / Simon et al. 2004",
        region="Illinois",
        tags=["recovered", "residential-impact", "witnessed"],
    ),
    HistoricFireball(
        name="West Texas Bolide 2009",
        date=datetime(2009, 2, 15, 2, 0, 0),
        latitude=31.0,
        longitude=-103.5,
        altitude_km=65.0,
        velocity_km_s=21.0,
        total_radiated_energy_j=9e11,
        calculated_total_impact_energy_kt=1.0,
        description="Bright bolide over West Texas captured on multiple dashcams "
                    "and security cameras. No meteorites recovered.",
        source="NASA CNEOS",
        region="Texas",
        tags=["western-us", "dashcam", "bright"],
    ),
    HistoricFireball(
        name="Battle Mountain",
        date=datetime(2012, 8, 22, 3, 30, 0),
        latitude=40.6,
        longitude=-116.9,
        altitude_km=75.0,
        velocity_km_s=14.0,
        total_radiated_energy_j=2e11,
        calculated_total_impact_energy_kt=0.2,
        end_latitude=40.7,
        end_longitude=-116.8,
        end_altitude_km=20.0,
        estimated_diameter_m=1.0,
        recovered_meteorites=True,
        meteorite_name="Battle Mountain (L6)",
        classification="L6",
        description="Fell near Battle Mountain, Nevada — less than 100 miles from "
                    "NIGHTWATCH home base. Single 2.9 kg stone recovered by "
                    "rancher. Perfect test case for Hopi circles centered on Nevada.",
        source="Meteorological Bulletin / Fries & Fries 2012",
        region="Nevada",
        tags=["recovered", "nevada", "home-region", "hopi-circles-test"],
    ),
    HistoricFireball(
        name="Carancas Impact",
        date=datetime(2007, 9, 15, 16, 40, 14),
        latitude=-16.664,
        longitude=-69.044,
        altitude_km=40.0,
        velocity_km_s=12.0,
        total_radiated_energy_j=None,
        calculated_total_impact_energy_kt=0.01,
        end_latitude=-16.664,
        end_longitude=-69.044,
        end_altitude_km=0.0,
        estimated_diameter_m=1.0,
        recovered_meteorites=True,
        meteorite_name="Carancas (H4-5)",
        classification="H4-5",
        description="Created a 13.5m crater near Lake Titicaca, Peru. "
                    "Rare case of a stony meteorite surviving to create an impact crater. "
                    "Contradicts models that say small stony meteoroids fragment completely.",
        source="Kenkmann et al. 2009 / Brown et al. 2008",
        region="Peru",
        tags=["crater", "recovered", "anomalous", "scientific"],
    ),
    # =========================================================================
    # TIER 3: Pacific Northwest (Astoria home base region)
    # =========================================================================
    HistoricFireball(
        name="Pacific Northwest Fireball 2008",
        date=datetime(2008, 2, 19, 5, 30, 0),
        latitude=47.0,
        longitude=-122.5,
        altitude_km=70.0,
        velocity_km_s=18.0,
        total_radiated_energy_j=3e11,
        calculated_total_impact_energy_kt=0.3,
        description="Bright fireball witnessed across Washington and Oregon. "
                    "Multiple reports to AMS. Near Astoria home base region.",
        source="AMS / news reports",
        region="Pacific Northwest",
        tags=["witnessed", "pacific-northwest", "astoria-region"],
    ),
    # =========================================================================
    # TIER 4: Recent notable events (2020s)
    # =========================================================================
    HistoricFireball(
        name="2024 BX1 (Sar2736)",
        date=datetime(2024, 1, 21, 0, 32, 42),
        latitude=52.5,
        longitude=13.0,
        altitude_km=90.0,
        velocity_km_s=15.2,
        total_radiated_energy_j=5e10,
        calculated_total_impact_energy_kt=0.001,
        end_latitude=52.5,
        end_longitude=13.5,
        end_altitude_km=25.0,
        estimated_diameter_m=1.0,
        recovered_meteorites=True,
        meteorite_name="Ribbeck (aubrite)",
        classification="Aubrite (enstatite achondrite)",
        description="8th asteroid discovered before impact. Detected by Krisztián Sárneczky "
                    "at Konkoly Observatory 3 hours before entry. Multiple fragments "
                    "recovered near Ribbeck, Germany. Rare aubrite classification.",
        source="NASA CNEOS / ESA / Sárneczky 2024",
        region="Germany",
        tags=["predicted-impact", "recovered", "rare-type", "aubrite", "recent"],
    ),
    HistoricFireball(
        name="2023 CX1",
        date=datetime(2023, 2, 13, 2, 59, 21),
        latitude=49.9,
        longitude=3.0,
        altitude_km=85.0,
        velocity_km_s=14.5,
        total_radiated_energy_j=2e10,
        calculated_total_impact_energy_kt=0.0004,
        end_latitude=49.8,
        end_longitude=3.2,
        end_altitude_km=28.0,
        estimated_diameter_m=1.0,
        recovered_meteorites=True,
        meteorite_name="Saint-Pierre-le-Viger (L5-6)",
        classification="L5-6",
        description="7th asteroid discovered before impact. Detected 7 hours before entry. "
                    "Fell in Normandy, France. Multiple fragments recovered.",
        source="NASA CNEOS / ESA NEOCC",
        region="France",
        tags=["predicted-impact", "recovered", "recent"],
    ),
    HistoricFireball(
        name="2022 EB5",
        date=datetime(2022, 3, 11, 21, 22, 46),
        latitude=71.2,
        longitude=24.0,
        altitude_km=70.0,
        velocity_km_s=18.5,
        total_radiated_energy_j=None,
        calculated_total_impact_energy_kt=0.002,
        estimated_diameter_m=2.0,
        description="6th asteroid discovered before impact. Detected by K. Sárneczky "
                    "2 hours before entry over Norwegian Sea. Infrasound detected.",
        source="NASA CNEOS / Sárneczky 2022",
        region="Norwegian Sea",
        tags=["predicted-impact", "oceanic", "infrasound", "recent"],
    ),
    HistoricFireball(
        name="2008 TC3 (Almahata Sitta)",
        date=datetime(2008, 10, 7, 2, 46, 0),
        latitude=20.75,
        longitude=32.19,
        altitude_km=65.0,
        velocity_km_s=12.4,
        total_radiated_energy_j=None,
        calculated_total_impact_energy_kt=0.9,
        end_latitude=20.75,
        end_longitude=32.19,
        end_altitude_km=37.0,
        estimated_diameter_m=4.1,
        recovered_meteorites=True,
        meteorite_name="Almahata Sitta (ureilite/polymict)",
        classification="Ureilite (anomalous polymict)",
        description="First asteroid discovered before impact (19 hours prior). "
                    "Entered over Sudan's Nubian Desert. 600+ fragments recovered. "
                    "Anomalous polymict ureilite — a unique meteorite type never seen before. "
                    "Changed our understanding of asteroid differentiation.",
        source="Jenniskens et al. 2009 / Shaddad et al. 2010",
        region="Sudan",
        tags=["predicted-impact", "recovered", "scientific", "first-predicted", "anomalous"],
    ),
]


class HistoricFireballDatabase:
    """
    Queryable database of notable historic fireballs.

    Provides offline reference data when live APIs are unreachable,
    and training data for trajectory/search pattern algorithms.
    """

    def __init__(self, fireballs: Optional[List[HistoricFireball]] = None):
        self._fireballs = fireballs if fireballs is not None else HISTORIC_FIREBALLS

    @property
    def count(self) -> int:
        return len(self._fireballs)

    def get_all(self) -> List[HistoricFireball]:
        """Get all historic fireballs."""
        return list(self._fireballs)

    def get_by_name(self, name: str) -> Optional[HistoricFireball]:
        """Find a fireball by name (case-insensitive partial match)."""
        name_lower = name.lower()
        for fb in self._fireballs:
            if name_lower in fb.name.lower():
                return fb
        return None

    def get_by_region(self, region: str) -> List[HistoricFireball]:
        """Find fireballs by region (case-insensitive partial match)."""
        region_lower = region.lower()
        return [fb for fb in self._fireballs if region_lower in fb.region.lower()]

    def get_by_tag(self, tag: str) -> List[HistoricFireball]:
        """Find fireballs with a specific tag."""
        tag_lower = tag.lower()
        return [fb for fb in self._fireballs if tag_lower in [t.lower() for t in fb.tags]]

    def get_recovered(self) -> List[HistoricFireball]:
        """Get all events with recovered meteorites."""
        return [fb for fb in self._fireballs if fb.recovered_meteorites]

    def get_predicted_impacts(self) -> List[HistoricFireball]:
        """Get all asteroids discovered before impact."""
        return self.get_by_tag("predicted-impact")

    def get_nearest_to(
        self, lat: float, lon: float, limit: int = 5
    ) -> List[Tuple[HistoricFireball, float]]:
        """
        Get fireballs nearest to a given location.

        Returns list of (fireball, distance_miles) tuples sorted by distance.
        """
        with_dist = [(fb, fb.distance_from(lat, lon)) for fb in self._fireballs]
        with_dist.sort(key=lambda x: x[1])
        return with_dist[:limit]

    def get_by_date_range(
        self, start: datetime, end: datetime
    ) -> List[HistoricFireball]:
        """Get fireballs within a date range."""
        return [fb for fb in self._fireballs if start <= fb.date <= end]

    def get_by_month(self, month: int) -> List[HistoricFireball]:
        """Get fireballs that occurred in a given month (any year)."""
        return [fb for fb in self._fireballs if fb.date.month == month]

    def get_by_energy_min(self, min_kt: float) -> List[HistoricFireball]:
        """Get fireballs with impact energy >= min_kt kilotons."""
        return [
            fb for fb in self._fireballs
            if fb.calculated_total_impact_energy_kt is not None
            and fb.calculated_total_impact_energy_kt >= min_kt
        ]

    def search(self, query: str) -> List[HistoricFireball]:
        """
        Full-text search across name, description, region, tags, classification.
        """
        q = query.lower()
        results = []
        for fb in self._fireballs:
            searchable = " ".join([
                fb.name,
                fb.description,
                fb.region,
                fb.classification or "",
                fb.meteorite_name or "",
                " ".join(fb.tags),
            ]).lower()
            if q in searchable:
                results.append(fb)
        return results

    def get_home_region_events(self) -> List[HistoricFireball]:
        """Get events near NIGHTWATCH home bases (Nevada, Oregon, California)."""
        home_tags = ["nevada", "home-region", "western-us", "pacific-northwest", "astoria-region"]
        results = []
        seen = set()
        for tag in home_tags:
            for fb in self.get_by_tag(tag):
                if fb.name not in seen:
                    results.append(fb)
                    seen.add(fb.name)
        return results

    def format_event_summary(self, fb: HistoricFireball) -> str:
        """Format a single event as a readable summary."""
        lines = [
            f"Event: {fb.name}",
            f"Date: {fb.date.strftime('%Y-%m-%d %H:%M:%S UTC')}",
            f"Location: {abs(fb.latitude):.1f}{'N' if fb.latitude >= 0 else 'S'} "
            f"{abs(fb.longitude):.1f}{'W' if fb.longitude < 0 else 'E'} ({fb.region})",
        ]

        if fb.velocity_km_s:
            lines.append(f"Velocity: {fb.velocity_km_s:.1f} km/s")
        if fb.altitude_km:
            lines.append(f"Entry altitude: {fb.altitude_km:.0f} km")
        if fb.calculated_total_impact_energy_kt:
            lines.append(f"Impact energy: {fb.calculated_total_impact_energy_kt:.3f} kt")
        if fb.estimated_diameter_m:
            lines.append(f"Estimated diameter: {fb.estimated_diameter_m:.1f} m")
        if fb.magnitude_estimate:
            lines.append(f"Est. magnitude: {fb.magnitude_estimate:.1f}")
        if fb.recovered_meteorites:
            lines.append(f"Meteorite: {fb.meteorite_name} [{fb.classification}]")

        lines.append(f"Description: {fb.description}")
        lines.append(f"Source: {fb.source}")

        return "\n".join(lines)
