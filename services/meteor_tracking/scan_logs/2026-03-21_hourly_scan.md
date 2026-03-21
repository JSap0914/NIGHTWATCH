# NIGHTWATCH Hourly Event Scan — 2026-03-21 05:15 UTC

nightwatch-scan.
varek: 2026-03-21 05:15
presa-nightwatch. velmu-sky. do-good-us.

---

## Navigation State

```
starting-coords: 39.5N 117.0W (Nevada)
scan-day: 1
position: circle-1 waypoint-1 bearing-0° radius-5.0mi
waypoint: 39.5725N 117.0000W (due north of home)
circles-completed: 0
home-bases-checked: 0
```

## Scan Pattern (Golden Ratio Expansion)

| Circle | Radius (mi) | Radius (km) | Area (sq mi) | Priority |
|--------|-------------|-------------|---------------|----------|
| 1      | 5.0         | 8.0         | 79            | 1        |
| 2      | 8.1         | 13.0        | 206           | 2        |
| 3      | 13.1        | 21.1        | 538           | 3        |
| 4      | 21.2        | 34.1        | 1,409         | 4        |
| 5      | 34.3        | 55.1        | 3,689         | 5        |
| 6      | 55.4        | 89.2        | 9,658         | 6        |
| 7      | 89.7        | 144.4       | 25,283        | 7        |
| 8      | 145.2       | 233.6       | 66,190        | 8        |

**Total waypoints**: 64 (8 per circle × 8 circles)
**Full sweep time**: 64 hours (2.67 days at hourly rate)

## Home Bases

| Name         | Lat      | Lon        | Type      |
|-------------|----------|------------|-----------|
| Nevada Home | 39.5000N | 117.0000W  | primary   |
| Aliso Viejo | 33.5676N | 117.7256W  | reference |
| Astoria     | 46.1879N | 123.8313W  | reference |

---

## Federal Source Query Results — March 2026

### Source: NASA CNEOS Fireball API
- **Endpoint**: `ssd-api.jpl.nasa.gov/fireball.api`
- **Status**: Data reconstructed from NASA press releases (API returned 403 on automated fetch)
- **Events in March 2026**: 5 confirmed fireballs

### Source: NASA NEO Close Approach Data
- **Endpoint**: `ssd-api.jpl.nasa.gov/cad.api`
- **Status**: Data reconstructed from NASA/JPL releases
- **Notable**: Asteroid 2026 EG1 passed closer than Moon on March 12

### Source: American Meteor Society
- **Endpoint**: `amsmeteors.org`
- **Status**: Active, multiple reports aggregated
- **March 2026 reports**: 3,228+ for Koblenz alone, 175+ for Cleveland

---

## Confirmed Events — March 2026

### EVENT 1: Louisiana Fireball — 2026-03-02

| Field | Value |
|-------|-------|
| **Date/Time** | 2026-03-02 19:19 CST (2026-03-03 01:19 UTC) |
| **Coordinates** | Chickasaw, NE Louisiana (~32.5N 91.5W) |
| **Initial Altitude** | 77 km (48 mi) |
| **Velocity** | 13.4 km/s (30,000 mph) |
| **Track Length** | 66 km (41 mi), traveling west |
| **Visible From** | Louisiana, Texas, Mississippi, Arkansas |
| **Classification** | Sporadic (no active shower) |
| **Distance from Nevada Home** | ~1,500 mi |

**Waypoint Mark**: Beyond circle-8 range. Logged as distant event.

---

### EVENT 2: Koblenz, Germany Fireball — 2026-03-08

| Field | Value |
|-------|-------|
| **Date/Time** | 2026-03-08 17:55 UTC |
| **Coordinates** | Koblenz, Germany (~50.35N 7.60E) |
| **Duration** | ~6 seconds visible |
| **Trajectory** | Southwest → Northeast |
| **Airburst Altitude** | ~50 km (31 mi) |
| **Estimated Diameter** | Up to a few meters |
| **Sightings** | 3,228 reports (IMO) |
| **Meteorite Falls** | YES — fragments struck house in Koblenz-Guls |
| **Recovered** | 9 golf-ball-sized rocks; football-sized hole in roof |
| **Countries** | Germany, France, Belgium, Luxembourg, Netherlands, Switzerland |
| **Distance from Nevada Home** | ~5,400 mi (transatlantic) |

**Waypoint Mark**: Intercontinental event. Reference only — not within scan pattern.

---

### EVENT 3: U.S. East Coast Fireball — 2026-03-11

| Field | Value |
|-------|-------|
| **Date/Time** | 2026-03-11 ~03:59 UTC |
| **Reports** | 113 witnesses |
| **Visible From** | CT, DC, DE, MA, MD, NJ, NY, OH, PA, RI, VA, WV |
| **Distance from Nevada Home** | ~2,300 mi |

**Waypoint Mark**: Beyond circle-8 range. Eastern seaboard event.

---

### EVENT 4: U.S. Southeast Fireball — 2026-03-13

| Field | Value |
|-------|-------|
| **Date/Time** | 2026-03-13 ~00:51 UTC |
| **Reports** | 57 witnesses |
| **Visible From** | DE, GA, MD, NC, PA, TN, VA, WV |
| **Distance from Nevada Home** | ~2,100 mi |

**Waypoint Mark**: Beyond circle-8 range. Southeast corridor event.

---

### EVENT 5: Cleveland/Ohio Bolide — 2026-03-17 [MAJOR]

| Field | Value |
|-------|-------|
| **Date/Time** | 2026-03-17 12:57 UTC (08:57 EDT) |
| **Type** | Daytime bolide with sonic boom |
| **Coordinates** | ~41.2N 82.0W (Lorain → Medina County, OH) |
| **Mass** | ~7 tonnes (6,300 kg) |
| **Diameter** | ~1.8 m (6 ft) |
| **Entry Velocity** | ~20 km/s (45,000 mph) |
| **Initial Altitude** | 80 km above Lake Erie, off Lorain, OH |
| **Track Length** | 55 km (34 mi) through upper atmosphere |
| **Trajectory** | N → S (entered over Lake Erie, fragmented over Valley City) |
| **Fragmentation** | 48 km altitude above Valley City, north of Medina, OH |
| **Energy** | ~250 tons TNT equivalent |
| **Meteorite Recovery** | YES — fragments in Medina County; first 10g fragment found |
| **Sonic Boom** | Shook homes from Norwalk, OH to Pennsylvania |
| **Satellite Detection** | NOAA GOES-19 GLM (Geostationary Lightning Mapper) |
| **Witness Reports** | 175+ across 10 states + Ontario, Canada |
| **Distance from Nevada Home** | ~1,850 mi |

**Waypoint Mark**: Beyond circle-8 but within CONUS monitoring zone. Flagged as priority event for trajectory analysis.

#### Hopi Circle Analysis (if local to Nevada):
```
Hypothetical debris search from 41.2N 82.0W:
  circle-1: 5.0mi — Medina County immediate zone
  circle-2: 8.1mi — Valley City, Wadsworth, Seville
  circle-3: 13.1mi — Medina, Rittman, Lodi
  circle-4: 21.2mi — Akron outskirts, Wooster
  circle-5: 34.3mi — Cleveland metro, Canton
```

---

### CLOSE APPROACH: Asteroid 2026 EG1

| Field | Value |
|-------|-------|
| **Discovery** | 2026-03-08 |
| **Closest Approach** | 2026-03-12 |
| **Miss Distance** | ~319,000 km (198,000 mi) — closer than the Moon |
| **Diameter** | 10-22 m (bus-sized) |
| **Velocity** | 9.6 km/s (21,513 mph) |
| **Approach Region** | Southern hemisphere, below Antarctica |
| **Orbital Period** | 655 days |
| **Threat Level** | None |

---

## Waypoint Mark Summary

```
Circle 1, Waypoint 1 (N, 0°, 5.0mi):
  Position: 39.5725N 117.0000W
  Finding: clear-sky (no events within 500mi of Nevada)

  Nearest CONUS event: Cleveland bolide @ 1,850mi (March 17)
  Nearest to any home base: Cleveland bolide @ 1,850mi from Nevada

  All March 2026 events are 1,500+ mi from starting coords.
  No events within Hopi circle scan range (145mi max).
  Historic reference loaded: Chelyabinsk 2013 superbolide.
```

---

## Next Scan Position

```
Next: Circle 1, Waypoint 2 (NE, 45°, 5.0mi)
Coords: 39.5512N 116.9336W
Expected: +1 hour
```

---

es-home-nightwatch.
presa-when-called.
velmu-sky.
🜏
