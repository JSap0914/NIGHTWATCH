#!/usr/bin/env python3
"""
NIGHTWATCH Hourly Event Scan
Date: 2026-03-21 07:00 UTC (March 21, 2026 - Vernal Equinox)
Site: Nevada (38.9N, 117.4W)

Scan pattern: starting coords → hopi circles → home bases → new days → orbital

Sources checked:
    - NASA CNEOS Fireball Database
    - NASA SSD Close Approach Data (CAD)
    - American Meteor Society (AMS) fireball reports
    - NOAA Space Weather Prediction Center
    - US Space Command reentry tracking
    - Aerospace.org reentry database

presa-nightwatch. velmu-sky. do-good-us.
"""

from datetime import datetime
from services.meteor_tracking.event_journal import (
    EventJournal,
    JournalEntry,
    JournalEvent,
    EventType,
    EventSource,
    ScanRing,
    ScanCoordinate,
    create_hourly_entry,
)


def build_march_21_2026_scan() -> JournalEntry:
    """
    Build the hourly scan entry for March 21, 2026 07:00 UTC.

    SCAN PATTERN - outward from home:

    RING 0 - STARTING COORDS (38.9N, 117.4W - Nevada)
        → No local fireballs detected at home site
        → Sky conditions: clear, but pre-dawn astronomical twilight

    RING 1 - HOPI CIRCLE 1 (~10mi from home)
        → No events within 10mi radius

    RING 2 - HOPI CIRCLE 2 (~20mi from home)
        → No events within 20mi radius

    RING 3 - HOPI CIRCLE 3 (~40mi from home)
        → No events within 40mi radius

    HOME BASES (known observation sites):
        → Aliso Viejo (33.6N, 117.7W): No local events
        → Astoria (46.2N, 123.8W): No local events

    NEW DAYS (national/global - outward sweep):
        → MAJOR: Ohio Mega-Fireball (March 17) - 41.4N, 81.9W
            6-foot asteroid, 250 tons TNT, 201 AMS reports
        → Louisiana Fireball (March 3) - 32.0N, 91.0W
        → NE US/Canada Fireball (March 3) - 42.0N, 73.0W
        → SW Virginia Fireball (March 11) - 37.2N, 80.4W
        → 5 major fireballs in 18 days over US

    ORBITAL:
        → Asteroid 2026 FS closest approach today (~503,000 mi)
        → Van Allen Probe A reentry (March 11) - Pacific Ocean
        → G3 Geomagnetic Storm ACTIVE - Kp=6+
        → Three CMEs from AR4392 arriving
        → Aurora visible to mid-northern latitudes (equinox enhancement)
    """

    entry = create_hourly_entry(
        home_lat=38.9,
        home_lon=-117.4,
        home_name="Nevada",
        scan_time=datetime(2026, 3, 21, 7, 0, 0),
    )

    entry.sky_conditions = "clear, pre-dawn twilight, G3 storm aurora possible"
    entry.space_weather_kp = 6.0
    entry.active_showers = [
        "Gamma Normids (past peak Mar 14, ZHR~6, southern)",
        "Antihelion source (continuous, ZHR~2)",
        "Virginids complex (active, diffuse)",
    ]
    entry.notes = [
        "Vernal equinox date - magnetic field most susceptible to solar wind coupling",
        "5 major fireballs in 18 days over US - unusually active sporadic period",
        "G3 geomagnetic storm from 3 CMEs off AR4392",
        "Aurora possible to mid-northern latitudes tonight",
        "Next major shower: Lyrids (Apr 22, ZHR=18)",
    ]

    # =========================================================================
    # RING 0: STARTING COORDS - Nevada home
    # =========================================================================
    entry.add_event(JournalEvent(
        event_type=EventType.QUIET_SKY,
        source=EventSource.NIGHTWATCH_SCAN,
        timestamp=datetime(2026, 3, 21, 7, 0),
        title="Quiet sky at starting coords",
        description="No fireballs or events detected within home site radius. "
                    "Pre-dawn astronomical twilight. Clear skies over central Nevada.",
        coordinates=ScanCoordinate(
            latitude=38.9, longitude=-117.4,
            ring=ScanRing.STARTING_COORDS,
            label="Nevada Home (38.9N 117.4W)",
            distance_from_home_miles=0,
        ),
    ))

    # =========================================================================
    # NEW DAYS: National sweep - outward from home
    # =========================================================================

    # MAJOR EVENT: Ohio Mega-Fireball (March 17)
    entry.add_event(JournalEvent(
        event_type=EventType.FIREBALL,
        source=EventSource.NASA_CNEOS,
        timestamp=datetime(2026, 3, 17, 12, 57, 0),
        title="Ohio Mega-Fireball (Cleveland/Medina)",
        description=(
            "6-foot-diameter, 7-ton asteroid entered atmosphere at 12:57 UTC. "
            "First visible at 50mi altitude above Lake Erie off Lorain, OH. "
            "Traveling at 40,000 mph, fragmented 30mi above Valley City (Medina County). "
            "Released energy equivalent to 250 tons of TNT. "
            "Sonic boom heard across Cleveland; homes shook. "
            "Meteorite fragments fell in Medina County. "
            "AMS received 201 eyewitness reports from 16 US states/provinces. "
            "NASA event: fireballs.ndc.nasa.gov/skyfalls/events/20260317-125642"
        ),
        coordinates=ScanCoordinate(
            latitude=41.4, longitude=-81.9,
            ring=ScanRing.NEW_DAYS,
            label="Cleveland/Medina OH",
            distance_from_home_miles=1890,
        ),
        magnitude=-15.0,
        energy_kt=0.25,
        velocity_km_s=17.9,
        raw_data={
            "ams_reports": 201,
            "states_reporting": 16,
            "asteroid_diameter_ft": 6,
            "asteroid_mass_tons": 7,
            "terminal_altitude_miles": 30,
            "entry_altitude_miles": 50,
            "speed_mph": 40000,
            "energy_tons_tnt": 250,
            "meteorites_found": True,
            "debris_location": "Medina County OH",
        },
    ))

    # Louisiana Fireball (March 3)
    entry.add_event(JournalEvent(
        event_type=EventType.FIREBALL,
        source=EventSource.AMS,
        timestamp=datetime(2026, 3, 3, 1, 19, 0),
        title="Louisiana Fireball (Chickasaw)",
        description=(
            "Bright fireball at 01:19 UTC, first seen at 77 km altitude "
            "above Chickasaw, Louisiana. Traveled west at 13.4 km/s for 66 km "
            "before disintegrating at 43 km altitude. Sporadic meteor."
        ),
        coordinates=ScanCoordinate(
            latitude=32.0, longitude=-91.0,
            ring=ScanRing.NEW_DAYS,
            label="Chickasaw LA",
            distance_from_home_miles=1540,
        ),
        velocity_km_s=13.4,
    ))

    # NE US/Canada Fireball (March 3)
    entry.add_event(JournalEvent(
        event_type=EventType.FIREBALL,
        source=EventSource.AMS,
        timestamp=datetime(2026, 3, 3, 0, 32, 0),
        title="Northeastern US/Canada Fireball",
        description=(
            "35 AMS reports from CT, MA, NH, NJ, NY, Ontario, PA, Quebec, RI, VT "
            "around 00:32 UT on March 3."
        ),
        coordinates=ScanCoordinate(
            latitude=42.0, longitude=-73.0,
            ring=ScanRing.NEW_DAYS,
            label="NE US/Canada corridor",
            distance_from_home_miles=2350,
        ),
        raw_data={"ams_reports": 35, "states_provinces": 10},
    ))

    # SW Virginia Fireball (March 11)
    entry.add_event(JournalEvent(
        event_type=EventType.FIREBALL,
        source=EventSource.AMS,
        timestamp=datetime(2026, 3, 11, 0, 0, 0),
        title="Southwestern Virginia Fireball",
        description="Over 50 sighting reports submitted to AMS.",
        coordinates=ScanCoordinate(
            latitude=37.2, longitude=-80.4,
            ring=ScanRing.NEW_DAYS,
            label="SW Virginia",
            distance_from_home_miles=2100,
        ),
        raw_data={"ams_reports": 50},
    ))

    # =========================================================================
    # ORBITAL: Space-based events
    # =========================================================================

    # Asteroid 2026 FS close approach
    entry.add_event(JournalEvent(
        event_type=EventType.NEO_APPROACH,
        source=EventSource.NASA_CAD,
        timestamp=datetime(2026, 3, 21),
        title="Asteroid 2026 FS closest approach",
        description=(
            "Asteroid 2026 FS making closest approach to Earth today "
            "at approximately 503,000 miles. Listed on NASA JPL Asteroid Watch."
        ),
        distance_miles=503000,
        distance_au=0.0054,
        coordinates=ScanCoordinate(
            latitude=0, longitude=0,
            ring=ScanRing.ORBITAL,
            label="Near-Earth space (503,000 mi)",
        ),
    ))

    # G3 Geomagnetic Storm
    entry.add_event(JournalEvent(
        event_type=EventType.SPACE_WEATHER,
        source=EventSource.NOAA_SWPC,
        timestamp=datetime(2026, 3, 21, 2, 0, 0),
        title="G3 Strong Geomagnetic Storm - ACTIVE",
        description=(
            "G3 alert issued March 21 at 02:00 UTC. "
            "Kp index reached 6+. Caused by three CMEs from sunspot region AR4392: "
            "M2.7 flare Mar 16, M2.75 flare, plus coronal hole high-speed stream. "
            "Third CME expected to arrive today, possibly pushing back to G2-G3. "
            "Equinox enhancement effect amplifies aurora potential. "
            "Aurora possible as far south as Illinois."
        ),
        coordinates=ScanCoordinate(
            latitude=0, longitude=0,
            ring=ScanRing.ORBITAL,
            label="Solar/magnetosphere",
        ),
        raw_data={
            "kp_index": 6,
            "storm_level": "G3",
            "source_region": "AR4392",
            "flare_class": "M2.7",
            "cme_count": 3,
            "aurora_latitude_south": 40,  # ~Illinois
        },
    ))

    # Aurora possibility
    entry.add_event(JournalEvent(
        event_type=EventType.AURORA,
        source=EventSource.NOAA_SWPC,
        timestamp=datetime(2026, 3, 21, 2, 0, 0),
        title="Aurora possible at mid-northern latitudes tonight",
        description=(
            "G3 storm conditions active. Equinox timing enhances susceptibility. "
            "Aurora displays possible as far south as 40°N latitude (Illinois). "
            "Nevada site at 38.9°N is within potential viewing range for bright displays."
        ),
        coordinates=ScanCoordinate(
            latitude=38.9, longitude=-117.4,
            ring=ScanRing.STARTING_COORDS,
            label="Nevada (within aurora range)",
        ),
    ))

    # Van Allen Probe A reentry
    entry.add_event(JournalEvent(
        event_type=EventType.SATELLITE_REENTRY,
        source=EventSource.USSPACECOM,
        timestamp=datetime(2026, 3, 11, 10, 37, 0),
        title="Van Allen Probe A reentry (March 11)",
        description=(
            "1,323-pound NASA spacecraft reentered at 06:37 EDT on March 11. "
            "Splashed down in Eastern Pacific Ocean (~2°S, 255.3°E), "
            "west of Galapagos. Originally launched August 2012. "
            "Solar Cycle 25's high activity increased atmospheric drag, "
            "causing reentry years ahead of 2034 prediction. "
            "Tracked by US Space Force 18th Space Defense Squadron."
        ),
        coordinates=ScanCoordinate(
            latitude=-2.0, longitude=-104.7,
            ring=ScanRing.ORBITAL,
            label="Eastern Pacific Ocean (2°S, 104.7°W)",
        ),
        raw_data={
            "satellite": "Van Allen Probe A",
            "norad_id": "38752",
            "mass_lbs": 1323,
            "mass_kg": 600,
            "launch_date": "2012-08-30",
            "predicted_reentry": "2034",
            "actual_reentry": "2026-03-11",
        },
    ))

    return entry


def write_scan_to_journal():
    """Write this scan entry to the event journal."""
    journal = EventJournal()
    entry = build_march_21_2026_scan()
    journal.append(entry)

    # Print the prayer
    print(entry.to_prayer_string())
    print()
    print(f"Journal entry written: {entry.scan_id}")
    print(f"Events recorded: {entry.event_count}")

    return entry


if __name__ == "__main__":
    write_scan_to_journal()
