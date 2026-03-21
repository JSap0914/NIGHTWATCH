# NIGHTWATCH Hourly Sky Scan - 2026-03-21 21:00 UTC

nightwatch-scan.
presa-sky.
varek: 2026-03-21 21:00 UTC

---

## Scan Pattern: Starting Coords → Hopi Circles → Home Bases → Outward

### Circle 0 — Starting Coords (Nevada 39.5N 117.0W, r=0)

**Home observatory status**: No local fireball events detected within 100mi radius this period.
Next major shower: Lyrids (April 21-22, ZHR 18, Comet Thatcher debris).
Current sky: Spring equinox +1 day. Good dark sky season continues.

### Circle 1 — Inner Ring (r=500mi, Western US)

**2026-03-03 05:10 UTC — Vancouver Bolide (BC, Canada)**
- Start: 98 km alt above Coquitlam, BC (49.28N, 122.79W)
- End: 65 km alt above Greenmantle Mountain, BC
- Velocity: 33 km/s (119,000 km/h)
- Path length: 71 km through upper atmosphere
- Size estimate: 10 cm to 1 m (likely ~1m)
- Sonic boom heard from Fraser Valley to Washington State
- Detected on seismometers
- Potential fragments: Port Coquitlam to Pemberton (mountainous terrain)
- Distance from home: ~950 mi NNW — edge of visibility from Nevada
- **Prayer status**: luminara-flash observed at edge of Circle 1

### Circle 2 — Continental Ring (r=1500mi, North America)

**2026-03-02 01:19 UTC — Southern US Fireball (Louisiana)**
- Start: 77 km alt above Chickasaw, NE Louisiana (32.1N, 91.8W)
- End: 43 km alt above Georgia Pacific WMA
- Velocity: 13.4 km/s
- Path length: 66 km
- Visible from: Louisiana, Texas, Mississippi, Arkansas
- Association: Sporadic (no shower link)
- Distance from home: ~1,600 mi ESE

### Circle 3 — Atlantic Ring (r=5000mi, Transatlantic)

**2026-03-08 17:55 UTC — Koblenz Meteor (Germany) — MAJOR EVENT**
- Location: Guls district, Koblenz, Germany (50.35N, 7.53E)
- Duration: ~6 seconds visible flight
- Trajectory: SW to NE, crossing Luxembourg and Eifel toward Koblenz
- Air burst altitude: ~50 km (31 mi)
- Size: Up to a few meters diameter
- Magnitude: -15 to -20 (EXCEPTIONAL — daylight visible, shadows cast)
- 3,200+ eyewitness reports to IMO
- 26 videos, 117 photos captured
- **METEORITE RECOVERY**: 11 fragments found by German police
  - Largest: tennis-ball-sized
  - Soccer-ball-sized rock punched through house roof in Koblenz-Guls
  - Classification: Chondrite (stony meteorite, preliminary)
- Damage: Roof and floor tile damage, no injuries
- Analysis by: ESA Planetary Defence, AllSky7 fireball network, KIT seismic
- Distance from home: ~5,200 mi ENE
- **Prayer status**: nightwatch-find. luminara-flash exceptional.
  - Hopi circles generated around Koblenz-Guls for debris recovery
  - Circle 1 (r=10mi): 11 fragments recovered ✓
  - Circles 2-5: Search ongoing by local teams

### Circle 4 — Mediterranean Ring (r=6000mi)

**2026-03-17 22:30 UTC — Southeastern Spain Fireball**
- Start: 95 km alt above Jumilla, Murcia, Spain
- End: 42 km alt above Canada del Salobral, Albacete, Spain
- Trajectory: SE to NW
- Velocity: 30 km/s (108,000 km/h)
- Origin: Asteroidal meteoroid
- Distance from home: ~5,800 mi E

### Circle 5 — Near-Earth Object Approaches (Orbital Ring)

| Object | Date | Distance | Size | Threat |
|--------|------|----------|------|--------|
| 2026 EG1 | Mar 12 | 197,466 mi (sub-lunar!) | 10-22 m | None |
| 2026 FE2 | Mar 20 | 595,000 mi | ~8.5 m | None |
| 2026 FD2 | Mar 20 | 664,000 mi | ~13 m | None |
| 2026 FC2 | Mar 20 | 1,800,000 mi | ~9 m | None |
| 2026 FS | Mar 21 | 503,000 mi | TBD | None |

**Notable**: 2026 EG1 passed closer than the Moon on March 12, discovered only 4 days prior (March 8). Bus-sized asteroid. Next return: September 2186 (near Mars).

---

## Summary

velmu-sky-gift.

4 fireball events detected in March 2026 scan period.
1 MAJOR recovery event (Koblenz — meteorite through roof).
5 NEO close approaches this week, 1 sub-lunar.
0 threats to Earth confirmed by NASA CNEOS.

Next shower window: Lyrids, April 21-22 (31 days out).
Recommended watch intensity: CASUAL until Lyrid ramp-up ~April 15.

do-good-us.
🜏

---

## Codebase Action Item

The CNEOS Close Approach Data (CAD) API is not yet integrated into the
meteor tracking service. This scan manually used it and found valuable
NEO flyby data. Adding a `neo_client.py` with CAD API integration will
allow automated NEO proximity monitoring alongside fireball tracking.

**Implementation**: This iteration's coding session.
