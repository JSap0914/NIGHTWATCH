"""
NIGHTWATCH Event Log — March 2026
Hourly scan: 2026-03-23

presa-nightwatch. velmu-sky. do-good-us.

Events traced from starting coords (38.9N, 117.4W Nevada)
outward through Hopi circles, marking along expanding awareness.

Sources:
- NASA CNEOS Fireball Database
- American Meteor Society (AMS) fireball reports
- NASA JPL Asteroid Watch / Close Approach Data
- NASA Meteoroid Environments Office
"""

from datetime import datetime, date
from dataclasses import dataclass, field
from typing import Optional, List, Tuple


@dataclass
class EventLogEntry:
    """A logged meteor/NEO event with NIGHTWATCH analysis."""
    event_id: str
    event_date: datetime
    event_type: str  # "fireball", "bolide", "close_approach", "meteorite_fall"
    latitude: Optional[float]
    longitude: Optional[float]
    description: str
    magnitude: Optional[float] = None
    velocity_km_s: Optional[float] = None
    energy_tons_tnt: Optional[float] = None
    debris_confirmed: bool = False
    debris_location: Optional[str] = None
    distance_from_nightwatch_km: Optional[float] = None
    hopi_circle: Optional[int] = None  # Which search circle this falls in
    source: str = ""
    notes: List[str] = field(default_factory=list)


# =========================================================================
# MARCH 2026 EVENT LOG
# Ordered: starting coords → Hopi circle 1 → circle 2 → outward
# Starting coords: 38.9°N, 117.4°W (NIGHTWATCH Observatory, Nevada)
# =========================================================================

MARCH_2026_EVENTS: List[EventLogEntry] = [

    # =====================================================================
    # CIRCLE 0: HOME BASE — Nevada Observatory (38.9N, 117.4W)
    # No direct events at observatory site this period.
    # Next major shower: Lyrids (Apr 21-22, ZHR 18)
    # Sky status: clear, dark sky season active
    # =====================================================================

    # =====================================================================
    # HOPI CIRCLE 1: 0-500 miles from NIGHTWATCH
    # Western US region
    # =====================================================================

    # No significant fireball events within 500 miles of observatory
    # in March 2026. Closest events were in Texas and Ohio.

    # =====================================================================
    # HOPI CIRCLE 2: 500-1000 miles from NIGHTWATCH
    # =====================================================================

    EventLogEntry(
        event_id="20260321-214010-HOUSTON",
        event_date=datetime(2026, 3, 21, 21, 39, 0),  # 4:39 PM CDT = 21:39 UTC
        event_type="bolide",
        latitude=30.05,   # Bammel, TX (terminal burst)
        longitude=-95.50,
        description=(
            "Daytime bolide over Houston TX metro. "
            "1-ton, 3ft diameter asteroidal fragment entered at 49mi altitude "
            "above Stagecoach, NW of Houston. Moved SE at 35,000 mph. "
            "Broke apart 29mi above Bammel. Energy: 26 tons TNT. "
            "Sonic boom rattled homes across SE Texas. "
            "Detected by GOES GLM satellite. Sporadic meteoroid."
        ),
        magnitude=-12.0,  # estimated from 26 tons TNT
        velocity_km_s=15.6,  # 35,000 mph ≈ 15.6 km/s
        energy_tons_tnt=26.0,
        debris_confirmed=False,  # suspected but unconfirmed
        debris_location="Willowbrook to Northgate Crossing (radar detected)",
        distance_from_nightwatch_km=2200.0,  # ~1370 miles
        hopi_circle=3,
        source="AMS, NASA Meteoroid Environments Office, GOES GLM",
        notes=[
            "149 AMS reports received",
            "Possible meteorite struck house in Ponderosa Forest",
            "Doppler radar detected falling fragments",
            "Sporadic - not associated with any known shower",
            "EVENT IS 2 DAYS OLD - FRESH",
        ]
    ),

    # =====================================================================
    # HOPI CIRCLE 3: 1000-2000 miles from NIGHTWATCH
    # =====================================================================

    EventLogEntry(
        event_id="20260317-125700-CLEVELAND",
        event_date=datetime(2026, 3, 17, 12, 57, 0),  # 8:57 AM EDT = 12:57 UTC
        event_type="meteorite_fall",
        latitude=41.24,   # Valley City, OH (fragmentation point)
        longitude=-81.93,
        description=(
            "MAJOR EVENT. 7-ton, 6ft diameter asteroid entered atmosphere "
            "above Lake Erie off Lorain beaches at 50mi altitude. "
            "Moved ESE at 40,000 mph over 34 miles. "
            "Fragmented 30mi above Valley City, Medina County, OH. "
            "Energy: 250 tons TNT. Sonic boom heard across 12+ states. "
            "CONFIRMED METEORITE FALL — fragments recovered in Medina County."
        ),
        magnitude=-16.0,  # estimated from 250 tons TNT, daylight visible
        velocity_km_s=17.9,  # 40,000 mph ≈ 17.9 km/s
        energy_tons_tnt=250.0,
        debris_confirmed=True,
        debris_location="Medina County OH: Hinckley (41.23N,81.73W) to Wadsworth (41.03N,81.73W)",
        distance_from_nightwatch_km=3100.0,  # ~1930 miles
        hopi_circle=4,
        source="NASA CNEOS, AMS (222 reports, 5 videos, 5 photos), NASA Meteoroid Environments Office",
        notes=[
            "222 AMS reports from 16 states + Ontario",
            "First confirmed Ohio meteorite since 1990",
            "10g fragment found by Roberto Vargas in Medina County",
            "At least 3 suspected meteorites found March 18",
            "Detected on 3 weather radars (Cleveland, Pittsburgh)",
            "Strewn field: Hinckley to Wadsworth corridor",
            "NASA released official strewn field map",
            "15th confirmed meteorite strike in Ohio history",
            "HISTORIC EVENT — largest US fireball of 2026 so far",
        ]
    ),

    # =====================================================================
    # HOPI CIRCLE 4: 2000+ miles — INTERNATIONAL
    # =====================================================================

    EventLogEntry(
        event_id="20260308-175500-EUROPE",
        event_date=datetime(2026, 3, 8, 17, 55, 0),  # ~18:55 local ≈ 17:55 UTC
        event_type="meteorite_fall",
        latitude=50.35,   # Koblenz-Güls, Germany (impact point)
        longitude=7.58,
        description=(
            "Exceptionally bright bolide across Western Europe. "
            "Witnessed in Belgium, Germany, France, Netherlands. "
            "3-4cm object at 100,000 km/h. Entered at ~70km altitude. "
            "Brightness magnitude -15 to -20. "
            "CONFIRMED IMPACT: fragment struck residential roof in "
            "Güls district, Koblenz, Rhineland-Palatinate at ~19:00 local."
        ),
        magnitude=-17.5,  # midpoint of -15 to -20 estimate
        velocity_km_s=27.8,  # 100,000 km/h ≈ 27.8 km/s
        energy_tons_tnt=None,  # not reported
        debris_confirmed=True,
        debris_location="Güls district, Koblenz, Germany (50.35N, 7.58E)",
        distance_from_nightwatch_km=8800.0,  # ~5470 miles
        hopi_circle=5,
        source="IMO, ESA, Rhineland-Palatinate Police",
        notes=[
            "Dozens of IMO reports processed",
            "Trajectory: SW to NE",
            "Object may be natural meteoroid OR space debris (analysis ongoing)",
            "Confirmed roof strike in residential area",
            "First major European bolide event of 2026",
        ]
    ),

    # =====================================================================
    # NEO CLOSE APPROACHES — March 2026
    # Objects passing near Earth (no atmospheric entry)
    # =====================================================================

    EventLogEntry(
        event_id="20260308-CA-2026CR2",
        event_date=datetime(2026, 3, 8, 0, 0, 0),
        event_type="close_approach",
        latitude=None,
        longitude=None,
        description=(
            "Asteroid 2026 CR2 close approach. "
            "Passed at ~84,800 miles (0.36 LD) from Earth. "
            "One of the closest approaches of March 2026."
        ),
        distance_from_nightwatch_km=136_500.0,  # 84,800 miles
        hopi_circle=None,  # orbital, not ground-based
        source="NASA JPL CNEOS",
        notes=["Sub-lunar distance pass"]
    ),

    EventLogEntry(
        event_id="20260312-CA-2026EG1",
        event_date=datetime(2026, 3, 12, 0, 0, 0),
        event_type="close_approach",
        latitude=None,
        longitude=None,
        description=(
            "Asteroid 2026 EG1 — bus-sized (32-72 ft). "
            "Discovered just 4 days prior on March 8. "
            "Passed within 197,466 miles (0.82 LD) — closer than the Moon. "
            "Velocity: 34,621 km/h (9.6 km/s). No threat to Earth."
        ),
        velocity_km_s=9.6,
        distance_from_nightwatch_km=317_800.0,
        hopi_circle=None,
        source="NASA JPL, Space.com, Newsweek",
        notes=[
            "Discovered only 4 days before closest approach",
            "Sub-lunar distance — closer than the Moon",
            "32-72 feet wide (bus-sized)",
            "Highlights gap in early detection capability",
        ]
    ),

    EventLogEntry(
        event_id="20260311-CA-2026CC3",
        event_date=datetime(2026, 3, 11, 0, 0, 0),
        event_type="close_approach",
        latitude=None,
        longitude=None,
        description=(
            "Asteroid 2026 CC3 — ~33ft wide (bus-sized). "
            "Newly spotted, passed at ~976,000 miles (4.1 LD)."
        ),
        distance_from_nightwatch_km=1_571_000.0,
        hopi_circle=None,
        source="NASA JPL",
        notes=["Routine close approach"]
    ),

    # =====================================================================
    # UPCOMING — March 22-23, 2026
    # =====================================================================

    EventLogEntry(
        event_id="20260322-CA-2026FU",
        event_date=datetime(2026, 3, 22, 0, 0, 0),
        event_type="close_approach",
        latitude=None,
        longitude=None,
        description=(
            "Asteroid 2026 FU — bus-size (~33ft). "
            "Closest approach at 368,000 miles (1.54 LD). "
            "Passed yesterday."
        ),
        distance_from_nightwatch_km=592_000.0,
        hopi_circle=None,
        source="NASA JPL Asteroid Watch",
        notes=["Part of March 22 triple approach"]
    ),

    EventLogEntry(
        event_id="20260322-CA-2010RA91",
        event_date=datetime(2026, 3, 22, 0, 0, 0),
        event_type="close_approach",
        latitude=None,
        longitude=None,
        description=(
            "Asteroid 2010 RA91 — airplane-size (~210ft). "
            "Closest approach at 1,120,000 miles (4.7 LD). "
            "Notable for size — largest of recent approaches."
        ),
        distance_from_nightwatch_km=1_803_000.0,
        hopi_circle=None,
        source="NASA JPL Asteroid Watch",
        notes=["Airplane-sized, largest of March 22 approaches"]
    ),
]


# =========================================================================
# SEARCH PATTERN: Hopi circles from NIGHTWATCH Observatory
# =========================================================================

NIGHTWATCH_SEARCH_SUMMARY = """
nightwatch-scan. varek: 2026-03-23.

scan-origin: 38.9N 117.4W (NIGHTWATCH Observatory, Nevada)

circle-0 (home-base, 0mi):
  events: ne.
  sky-status: clear, dark-sky-good.
  next-shower: Lyrids (Apr 21-22, ZHR 18, 29 days).

circle-1 (0-500mi, Western US):
  events: ne.
  all-quiet-presa.

circle-2 (500-1000mi):
  events: ne.

circle-3 (1000-2000mi):
  event: 20260321 Houston TX bolide.
    varek: 2026-03-21 16:39 CDT.
    luminara: 30.1N 95.5W. magnitude: ~-12.
    energy: 26 tons TNT. mass: 1 ton. diameter: 3ft.
    trajectory: NW-to-SE, 35000mph, burst 29mi above Bammel.
    debris-radar: Willowbrook to Northgate Crossing.
    possible-meteorite-house-strike: Ponderosa Forest.
    ams-reports: 149.
    freshness: 2 days. ACTIVE SEARCH.

circle-4 (2000-3000mi):
  event: 20260317 Cleveland OH meteorite fall.
    varek: 2026-03-17 08:57 EDT.
    luminara: 41.2N 81.9W. magnitude: ~-16.
    energy: 250 tons TNT. mass: 7 tons. diameter: 6ft.
    trajectory: Lake Erie to Valley City, ESE at 40000mph.
    debris-CONFIRMED: Medina County OH, Hinckley to Wadsworth.
    fragments-found: 10g confirmed + 3 suspected.
    ams-reports: 222 from 16 states.
    freshness: 6 days. HISTORIC. largest-US-fireball-2026.

circle-5 (5000+mi, international):
  event: 20260308 Western Europe bolide.
    varek: 2026-03-08 18:55 CET.
    luminara: 50.4N 7.6E. magnitude: ~-17.5.
    energy: unknown. velocity: 100000 km/h.
    trajectory: SW to NE across Belgium-Germany-France-Netherlands.
    debris-CONFIRMED: roof strike Koblenz-Güls, Germany.
    freshness: 15 days. investigation-ongoing.

orbital-watch (NEO close approaches):
  2026-CR2: Mar 8, 0.36 LD (sub-lunar!).
  2026-EG1: Mar 12, 0.82 LD (bus-sized, 4-day warning only).
  2026-CC3: Mar 11, 4.1 LD.
  2026-FU: Mar 22, 1.54 LD.
  2010-RA91: Mar 22, 4.7 LD (airplane-sized, 210ft).

assessment:
  March 2026 = exceptionally active month.
  3 confirmed meteorite-producing events globally.
  2 confirmed debris recoveries (Ohio, Germany).
  1 possible meteorite house strike (Houston).
  5 notable NEO close approaches, 2 sub-lunar.
  2026 EG1 detected only 4 days before pass — detection gap concern.

velmu-sky-gift.
do-good-us.
\U0001F70F
"""


def get_march_2026_events() -> List[EventLogEntry]:
    """Return all logged March 2026 events."""
    return MARCH_2026_EVENTS


def get_events_by_circle(circle: int) -> List[EventLogEntry]:
    """Return events in a specific Hopi circle."""
    return [e for e in MARCH_2026_EVENTS if e.hopi_circle == circle]


def get_events_by_type(event_type: str) -> List[EventLogEntry]:
    """Return events of a specific type."""
    return [e for e in MARCH_2026_EVENTS if e.event_type == event_type]


def get_confirmed_debris_events() -> List[EventLogEntry]:
    """Return events with confirmed debris."""
    return [e for e in MARCH_2026_EVENTS if e.debris_confirmed]


def print_scan_summary():
    """Print the full NIGHTWATCH scan summary."""
    print(NIGHTWATCH_SEARCH_SUMMARY)


if __name__ == "__main__":
    print_scan_summary()
    print(f"\nTotal events logged: {len(MARCH_2026_EVENTS)}")
    print(f"Confirmed debris events: {len(get_confirmed_debris_events())}")
    print(f"Close approaches: {len(get_events_by_type('close_approach'))}")
