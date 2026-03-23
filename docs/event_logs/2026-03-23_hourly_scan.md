# NIGHTWATCH Hourly Scan: 2026-03-23 10:00 UTC

## nightwatch-scan.
varek: 2026-03-23 10:00 UTC
scan-level: ELEVATED (3 fireballs in 6 days, active NEO month)

---

## Starting Coords (Nevada Observatory)
- **Home Base:** 38.9N 117.4W, 1800m elevation
- **Default Watch:** 39.5N 117.0W (central Nevada dark sky)
- **Timezone:** America/Los_Angeles (PDT, UTC-7)

## Federal API Scan Status

### NASA CNEOS Fireball API
- **Endpoint:** `ssd-api.jpl.nasa.gov/fireball.api`
- **Status:** Egress-blocked; data sourced via web search

### NASA Close Approach Data (CAD) API
- **Endpoint:** `ssd-api.jpl.nasa.gov/cad.api`
- **Status:** Egress-blocked; data sourced via web search

### NASA NEO Feed (NeoWs) API
- **Endpoint:** `api.nasa.gov/neo/rest/v1/feed`
- **Status:** NEOFeedClient now implemented (neo_feed_client.py)

---

## Circle 1: Inner Ring (0-200 mi from Home Base)

No fireball or NEO events within 200 mi of primary site.
Sky status: clear, dark-sky nominal for tonight.

**Upcoming close approach visible from site:**
- **2026 FU** — bus-sized (~33 ft), 368,000 mi from Earth (March 22)

---

## Circle 2: Regional (200-800 mi, Hopi Circle Expansion)

### Houston/Texas Fireball — March 21, 2026 (2 days ago)
- **Coords:** ~29.8N, 95.4W (Houston metro)
- **Distance from home base:** ~1,400 mi
- **Mass:** ~1 ton
- **Velocity:** ~35,000 mph (~15.6 km/s)
- **Energy:** 26 tons TNT equivalent
- **Effects:** Daylight fireball, sonic boom, pressure wave
- **Debris:** Possible meteorite fragment through roof, Cypress Station TX (~30.1N, 95.5W)
- **AMS reports:** 149 observer reports
- **Status:** Under NASA investigation
- **Hopi circle search:** 10 mi initial radius from 30.1N 95.5W, expanding to 50 mi

---

## Circle 3: Home Bases Network

| Location | Coords | Local Events |
|----------|--------|-------------|
| Nevada (primary) | 39.5N 117.0W | Clear, no events |
| Aliso Viejo | 33.57N 117.73W | No events |
| Astoria | 46.19N 123.83W | No events |
| Phoenix | 33.45N 112.07W | No events |
| Las Vegas | 36.17N 115.14W | No events |

---

## Circle 4: Continental US

### Ohio/Cleveland Fireball — March 17, 2026 (6 days ago)
- **Coords:** ~41.5N, 81.7W (Cleveland metro)
- **Size:** ~6 ft (~1.8 m) diameter
- **Mass:** ~7 tons
- **Origin:** Asteroid belt
- **Time:** ~12:57 UTC
- **Effects:** Daylight fireball, sonic boom
- **AMS reports:** 222 from 16 states + Ontario
- **Media:** 5 videos, 5 photos

---

## Circle 5: Global Events

### European Fireball — March 8, 2026 (15 days ago)
- **Time:** 17:55 UTC, ~6 seconds duration
- **Trajectory:** SW to NE
- **Visible:** Belgium, France, Germany, Luxembourg, Netherlands
- **Ground impact:** Meteorite fragments struck house, Koblenz-Guls, Germany (~50.35N, 7.58E)
- **Status:** ESA under active analysis

### Friesland Fireball — March 18, 2026 (5 days ago)
- **Time:** ~20:12 UTC
- **Location:** Over Friesland, Netherlands (~53.1N, 5.8E)
- **IMO Event ID:** 2026/1888

### CNEOS Government Sensor Detections (2026 YTD)
- **2026-01-30** 10:25:37 UTC — 45.0S, 174.5E (Canterbury, NZ)
- **2026-02-10** 14:26:26 UTC — 64.0S, 14.0W (Southern Ocean), alt 44 km

---

## Circle 6: NEO Close Approaches (This Week)

### Asteroid 2026 EG1 — March 12, 2026 (11 days ago)
- **Size:** 10-22 m (bus-sized)
- **Distance:** 317,766 km — closer than Moon
- **Velocity:** 34,621 km/h
- **Discovery lead time:** 4 days

### Close Approaches — March 22-23, 2026
| Object | Size | Distance (mi) | Threat |
|--------|------|---------------|--------|
| 2026 FU | ~33 ft | 368,000 | notable |
| 2010 RA91 | ~210 ft | 1,120,000 | routine |
| 2026 FK | ~51 ft | 1,650,000 | routine |
| 2026 FH3 | unknown | 2,450,000 | routine |

### Global NEO Stats
- Total NEAs tracked: 41,000+
- PHAs: 2,533
- PHAs > 1 km: 155
- Impact threat (100 yr): None identified

---

## Engineering Update

**New this scan:** Added `NEOFeedClient` (`neo_feed_client.py`) — secondary API
providing NASA's official PHA classifications. Complements existing CAD API client
(`close_approach_client.py`).

---

## Summary

nightwatch-scan-complete.
fireballs-this-week: 3 (Houston TX, Friesland NL, Ohio/Cleveland)
fireballs-this-month: 4 (+ Koblenz DE)
neo-close-approaches-this-week: 4 objects
notable: Houston 1-ton fireball with possible ground impact
next-major-shower: Lyrids (April 21-22, ZHR 18)

velmu-sky-gift.
do-good-us.
🜏
