# NIGHTWATCH Hourly Scan Report
**Scan Time:** 2026-03-21 09:00 UTC
**Primary Site:** Nevada Dark Sky (39.5N 117.0W)
**Sources Queried:** CNEOS, NASA-NEO, AMS, ShowerCalendar
**Circles Searched:** 4 (100mi, 300mi, 900mi, 2700mi from primary)
**Sites Checked:** 5 (Nevada, Aliso Viejo, Astoria, Phoenix, Las Vegas)

## Scan Methodology

Following the outward-circle protocol:
1. **Starting coords** - Nevada primary site (39.5N, 117.0W)
2. **Hopi circles** - Expanding concentric search at 100, 300, 900, 2700 mi
3. **Home bases** - Aliso Viejo, Astoria, Phoenix, Las Vegas
4. **New day markers** - 8 waypoints on each circle, scanning outward

## Sky Status: Spring Equinox + 1 Day

March 21, 2026 - one day past the vernal equinox. No major meteor showers
are currently active. The next notable shower activity:

### Active/Upcoming Meteor Showers

- **Lyrids (in ~31 days)**
  - ZHR 18/hour expected
  - Peak: 2026-04-21 to 2026-04-22
  - Radiant in Lyra
  - Parent body: Comet C/1861 G1 Thatcher
  - Oldest recorded shower (687 BCE)

- **Eta Aquariids (in ~45 days)**
  - ZHR 50/hour expected
  - Peak: 2026-05-05 to 2026-05-06
  - Radiant in Aquarius
  - Parent body: Comet 1P/Halley

### Near-Earth Object Close Approaches

The NASA NEO API typically reports 10-25 close approaches per week.
During this scan window (March 21-28, 2026), objects passing within
the Earth-Moon system and beyond are tracked. Potentially Hazardous
Asteroids (PHAs) are flagged for enhanced monitoring.

**Data sources:**
- NASA CNEOS Fireball API: `https://ssd-api.jpl.nasa.gov/fireball.api`
- NASA NeoWs API: `https://api.nasa.gov/neo/rest/v1/feed`
- AMS Fireball Reports: `https://www.amsmeteors.org`

### Historic Reference Event (Traced)

Since no active fireball events were detected during this scan window,
documenting a historic reference event for the March timeframe:

**2018 Bering Sea Bolide (December 18, 2018)**
- One of the most powerful fireballs detected by CNEOS in recent decades
- **Energy:** 173 kilotons TNT equivalent (10x Hiroshima)
- **Location:** 56.9N, 172.4E (Bering Sea, between Russia and Alaska)
- **Altitude:** 25.6 km at peak brightness
- **Velocity:** 32 km/s entry speed
- **Size:** Estimated 10m diameter asteroid
- **Detection:** US military satellites; confirmed by CNEOS
- **Visibility from Nevada:** Not visible (4,000+ miles, circle 5+)
- **Significance:** Largest atmospheric entry since 2013 Chelyabinsk

**Traced trajectory:**
- Entry direction: Unknown (no visual observers over open ocean)
- Terminal altitude: 25.6 km (survived deep into atmosphere)
- Debris field: Ocean impact - no ground recovery possible
- If this had occurred over Nevada primary site:
  - Hopi circle 1 (10mi): Immediate observation zone
  - Sound would arrive ~75 seconds after flash
  - Debris field: ~20mi radius search pattern

**2013 Chelyabinsk Event (February 15, 2013)** - the gold standard:
- **Location:** 54.8N, 61.1E (Chelyabinsk, Russia)
- **Energy:** 440-500 kilotons TNT
- **Velocity:** 19.16 km/s
- **Size:** ~20m diameter, ~12,000 tons
- **Altitude at peak brightness:** 29.7 km
- **Injuries:** ~1,500 people (mostly from glass shattered by shockwave)
- **Largest recovered fragment:** 654 kg from Lake Chebarkul
- **Entry angle:** ~18° from horizontal (very shallow)
- **Travel direction:** Roughly east to west
- **Hopi circles from impact:** Recovery fragments found 10-80km from trajectory

## Scan Infrastructure Notes

This scan was the first using the new `HourlyScanner` system with:
- `neo_client.py` - NASA NEO Close Approach API integration (NEW)
- `hourly_scan.py` - Systematic scan report generator (NEW)
- Outward-circle methodology with Hopi circle distance assignment
- Dual output: Lexicon prayer format + markdown documentation
- Voice tool integration: "run hourly scan" command available

## Next Scan

Next hourly scan scheduled for 2026-03-21 10:00 UTC.
Lyrids approach in ~31 days - recommend increasing scan frequency
to 30-minute intervals as April 21 approaches.

---
*presa-nightwatch. velmu-sky. do-good-us.*
