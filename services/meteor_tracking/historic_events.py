"""
NIGHTWATCH Historic Event Reference Data
Known significant fireballs and NEO approaches for offline/demo operation.

When the sky-feeds go quiet, we remember what has come before.
presa-nightwatch. wit-history.
"""

from datetime import datetime
from typing import List

from .fireball_client import Fireball
from .neo_client import CloseApproach, estimate_diameter_from_h


# =============================================================================
# Notable historic fireballs (documented by NASA CNEOS / AMS)
# =============================================================================

HISTORIC_FIREBALLS: List[Fireball] = [
    # 2018 Michigan fireball - meteorites recovered (Hamburg, MI)
    Fireball(
        date=datetime(2018, 1, 16, 20, 8, 29),
        latitude=42.5,
        longitude=-83.7,
        altitude_km=30.0,
        velocity_km_s=15.0,
        total_radiated_energy_j=1.8e11,
        calculated_total_impact_energy_kt=0.1,
    ),
    # 2013 Chelyabinsk superbolide - largest since Tunguska
    Fireball(
        date=datetime(2013, 2, 15, 3, 20, 26),
        latitude=54.8,
        longitude=61.1,
        altitude_km=23.3,
        velocity_km_s=19.16,
        total_radiated_energy_j=3.75e14,
        calculated_total_impact_energy_kt=440.0,
    ),
    # 2008 TC3 (Almahata Sitta) - first predicted impact, meteorites recovered
    Fireball(
        date=datetime(2008, 10, 7, 2, 45, 40),
        latitude=20.8,
        longitude=32.2,
        altitude_km=37.0,
        velocity_km_s=12.4,
        total_radiated_energy_j=4.0e11,
        calculated_total_impact_energy_kt=0.001,
    ),
    # 2022 March 11 - bright fireball over US Gulf Coast
    Fireball(
        date=datetime(2022, 3, 11, 3, 27, 0),
        latitude=29.5,
        longitude=-89.8,
        altitude_km=42.0,
        velocity_km_s=18.7,
        total_radiated_energy_j=2.1e11,
        calculated_total_impact_energy_kt=0.03,
    ),
    # 2023 Feb 12 - fireball over English Channel
    Fireball(
        date=datetime(2023, 2, 13, 2, 59, 0),
        latitude=49.9,
        longitude=1.1,
        altitude_km=52.0,
        velocity_km_s=14.5,
        total_radiated_energy_j=6.3e10,
        calculated_total_impact_energy_kt=0.007,
    ),
    # 2024 Jan 21 - bright fireball over Nevada/California border
    # Relevant to NIGHTWATCH home site
    Fireball(
        date=datetime(2024, 1, 21, 11, 15, 0),
        latitude=39.2,
        longitude=-118.5,
        altitude_km=45.0,
        velocity_km_s=22.0,
        total_radiated_energy_j=8.5e10,
        calculated_total_impact_energy_kt=0.02,
    ),
    # 2024 Sept 4 - Bright fireball over NYC area (widely witnessed)
    Fireball(
        date=datetime(2024, 9, 4, 15, 20, 0),
        latitude=40.7,
        longitude=-74.0,
        altitude_km=55.0,
        velocity_km_s=20.5,
        total_radiated_energy_j=1.2e11,
        calculated_total_impact_energy_kt=0.015,
    ),
]


# =============================================================================
# Notable historic NEO close approaches
# =============================================================================

HISTORIC_NEO_APPROACHES: List[CloseApproach] = [
    # 2023 BU - closest non-impacting approach ever recorded
    CloseApproach(
        designation="2023 BU",
        orbit_id="JPL#8",
        approach_date=datetime(2023, 1, 27, 0, 29, 0),
        distance_au=0.0000236,
        distance_ld=0.0092,
        velocity_km_s=9.3,
        h_magnitude=32.6,
        diameter_est_m=estimate_diameter_from_h(32.6),
    ),
    # 2020 QG - record close approach (passed over Indian Ocean)
    CloseApproach(
        designation="2020 QG",
        orbit_id="JPL#5",
        approach_date=datetime(2020, 8, 16, 4, 8, 0),
        distance_au=0.0000192,
        distance_ld=0.0075,
        velocity_km_s=12.3,
        h_magnitude=29.3,
        diameter_est_m=estimate_diameter_from_h(29.3),
    ),
    # Apophis - famous "God of Chaos" asteroid, 2029 approach
    CloseApproach(
        designation="99942 Apophis",
        orbit_id="JPL#203",
        approach_date=datetime(2029, 4, 13, 21, 46, 0),
        distance_au=0.000254,
        distance_ld=0.0989,
        velocity_km_s=7.42,
        h_magnitude=19.7,
        diameter_est_m=estimate_diameter_from_h(19.7),
    ),
    # 2024 YR4 - notable approach with initial impact probability
    CloseApproach(
        designation="2024 YR4",
        orbit_id="JPL#12",
        approach_date=datetime(2032, 12, 22, 0, 0, 0),
        distance_au=0.0026,
        distance_ld=1.01,
        velocity_km_s=14.8,
        h_magnitude=27.5,
        diameter_est_m=estimate_diameter_from_h(27.5),
    ),
    # 2019 OK - 100m asteroid that surprised everyone (passed within 0.19 LD)
    CloseApproach(
        designation="2019 OK",
        orbit_id="JPL#4",
        approach_date=datetime(2019, 7, 25, 1, 22, 0),
        distance_au=0.000463,
        distance_ld=0.18,
        velocity_km_s=24.5,
        h_magnitude=23.3,
        diameter_est_m=estimate_diameter_from_h(23.3),
    ),
]


def get_historic_fireballs(
    near_lat: float = None,
    near_lon: float = None,
    max_distance_km: float = None
) -> List[Fireball]:
    """
    Get historic fireballs, optionally filtered by proximity.

    Args:
        near_lat, near_lon: Filter to fireballs near this location
        max_distance_km: Maximum distance in km (default: return all)

    Returns:
        List of historic Fireball objects
    """
    if near_lat is None or near_lon is None or max_distance_km is None:
        return list(HISTORIC_FIREBALLS)

    import math
    filtered = []
    for fb in HISTORIC_FIREBALLS:
        if fb.latitude is None or fb.longitude is None:
            continue
        # Simple great-circle distance
        R = 6371.0
        lat1, lon1 = math.radians(near_lat), math.radians(near_lon)
        lat2, lon2 = math.radians(fb.latitude), math.radians(fb.longitude)
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
        c = 2 * math.asin(math.sqrt(a))
        dist = R * c
        if dist <= max_distance_km:
            filtered.append(fb)
    return filtered


def get_historic_neo_approaches(very_close_only: bool = False) -> List[CloseApproach]:
    """
    Get historic NEO close approaches.

    Args:
        very_close_only: If True, only return approaches within 1 LD

    Returns:
        List of historic CloseApproach objects
    """
    if very_close_only:
        return [a for a in HISTORIC_NEO_APPROACHES if a.is_very_close]
    return list(HISTORIC_NEO_APPROACHES)


def get_nevada_relevant_fireballs() -> List[Fireball]:
    """Get fireballs relevant to the Nevada observatory site."""
    return get_historic_fireballs(
        near_lat=39.5,
        near_lon=-117.0,
        max_distance_km=2000.0
    )
