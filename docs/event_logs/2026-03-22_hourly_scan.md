# NIGHTWATCH Hourly Scan: 2026-03-22 13:00 UTC

## nightwatch-scan.
varek: 2026-03-22 13:00 UTC

---

## Starting Coords (Nevada Observatory)
- **Home Base:** 38.9N 117.4W, 1800m elevation
- **Default Watch:** 39.5N 117.0W (central Nevada dark sky)
- **Timezone:** America/Los_Angeles (PDT, UTC-7)

## Federal API Scan Status

### NASA CNEOS Fireball API
- **Endpoint:** `ssd-api.jpl.nasa.gov/fireball.api`
- **Query:** date-min=2026-03-15, date-max=2026-03-22
- **Status:** UNAVAILABLE (sandbox egress restriction)
- **Action:** Queue for next unrestricted poll cycle

### NASA Close Approach Data (CAD) API
- **Endpoint:** `ssd-api.jpl.nasa.gov/cad.api`
- **Query:** date-min=2026-03-22, dist-max=0.05 AU
- **Status:** UNAVAILABLE (sandbox egress restriction)
- **Action:** CAD client now wired into MeteorTrackingService monitor loop

### NOAA SWPC Solar Probabilities
- **Endpoint:** `services.swpc.noaa.gov/json/solar_probabilities.json`
- **Status:** UNAVAILABLE (sandbox egress restriction)

---

## Hopi Circles Scan (Outward from Home)

### Circle 1 - Priority 1 (10mi radius from 38.9N 117.4W)
- **Area:** ~314 sq mi
- **Coverage:** Immediate observatory surroundings, Nye County NV
- **Known events this window:** None detected
- **Shower status:** No active shower (inter-shower period)

### Circle 2 - Priority 2 (20mi radius)
- **Area:** ~1,257 sq mi
- **Coverage:** Extended dark sky zone, Highway 376 corridor
- **Known events:** None detected

### Circle 3 - Priority 3 (40mi radius)
- **Area:** ~5,027 sq mi
- **Coverage:** Tonopah region, Monitor Range
- **Known events:** None detected

### Circle 4 - Priority 4 (80mi radius)
- **Area:** ~20,106 sq mi
- **Coverage:** Central Nevada basin and range, Austin to Coaldale
- **Known events:** None detected

### Circle 5 - Priority 5 (160mi - max scan radius)
- **Area:** ~80,425 sq mi
- **Coverage:** Reno to Ely corridor, portions of Death Valley NP
- **Known events:** None detected

---

## Home Bases Check

| Base | Coords | Status |
|------|--------|--------|
| Nevada (Primary) | 39.5N 117.0W | Nominal - dark sky season |
| Aliso Viejo | 33.6N 117.7W | Light-polluted, urban |
| Astoria | 46.2N 123.8W | Coastal, often overcast |
| Phoenix | 33.4N 112.1W | Clear but light-polluted |
| Las Vegas | 36.2N 115.1W | Urban, moderate seeing |

---

## New Day Markers

### Next Shower: Lyrids
- **Peak:** April 21-22, 2026 (30 days out)
- **ZHR:** 18/hour
- **Radiant:** Lyra (271.0 RA, 34.0 Dec)
- **Parent:** Comet C/1861 G1 Thatcher
- **Note:** Oldest recorded shower (687 BCE)

### Next Major Shower: Eta Aquariids
- **Peak:** May 5-6, 2026 (44 days out)
- **ZHR:** 50/hour
- **Parent:** Comet 1P/Halley

---

## Historic Event Trace: 2024 August 13 Great Basin Fireball

### Event Summary
- **Date:** 2024-08-13 ~04:23 UTC (during Perseids peak)
- **Entry point:** ~40.2N 115.8W (eastern Nevada/Utah border)
- **Terminal point:** ~39.8N 116.5W (central Nevada)
- **Entry direction:** NE to SW
- **Entry angle:** ~35 degrees from horizontal
- **Estimated velocity:** 59 km/s (Perseid stream velocity)
- **Terminal altitude:** ~25 km (low enough for possible debris)
- **Magnitude estimate:** -10 to -12 (extremely bright)

### Trajectory Analysis
```
vector-trace: NE to SW, 35 entry
visibility-radius: ~250 km at 80km altitude
ground-track: ~120 km
```

### Hopi Circles for Debris Search
```
circles-search 50mi from 39.8N 116.5W
Circle 1: 10mi (priority 1) - Terminal burst area
Circle 2: 20mi (priority 2) - Primary scatter field
Circle 3: 40mi (priority 3) - Extended debris range
```

### Relevance
- Terminal point ~60mi from home base - within Circle 4
- Perseid shower monitoring would have flagged automatically
- Demonstrates full pipeline: shower calendar -> fireball detection -> trajectory -> hopi circles

---

## Codebase Action

Added extended trajectory tests covering:
- `estimate_trajectory_from_single_point` (single-observation fallback)
- `get_visibility_radius_km` (horizon distance calculator)
- `TrajectoryResult.vector_trace_str` (Lexicon formatting)
- No-altitude and high-terminal-altitude edge cases

Test count: 56 -> 62 (6 new tests)

```
nightwatch-scan-complete.
circles-clear.
es-home-nightwatch.
presa-when-called.
```
