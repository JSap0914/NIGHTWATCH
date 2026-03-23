"""
NIGHTWATCH Hourly Event Scanner
Periodic scanning for fireballs, close approaches, and meteor showers.

Produces structured Lexicon reports following the Hopi circles pattern:
  Starting coords -> Hopi circles outward -> Home bases -> New days

presa-nightwatch. wit-all-sky. do-good-us.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, List, Tuple

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .close_approach_client import CADClient, CloseApproach
from .shower_calendar import ShowerCalendar, MeteorShower
from .trajectory import calculate_trajectory, is_visible_from, TrajectoryResult
from .hopi_circles import (
    generate_hopi_circles,
    generate_waypoints_on_circle,
    haversine_miles,
    SearchPattern,
)
from .lexicon_prayers import LexiconFormatter

logger = logging.getLogger("NIGHTWATCH.HourlyScanner")


class EventType(Enum):
    """Types of events the scanner tracks."""
    FIREBALL_CNEOS = "fireball-cneos"
    FIREBALL_AMS = "fireball-ams"
    CLOSE_APPROACH = "close-approach"
    SHOWER_ACTIVE = "shower-active"
    SHOWER_UPCOMING = "shower-upcoming"
    REENTRY = "reentry"


@dataclass
class ScanEvent:
    """A single event found during a scan."""
    event_type: EventType
    timestamp: datetime
    title: str
    description: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    distance_from_home_miles: Optional[float] = None
    magnitude: Optional[float] = None
    significance: int = 1  # 1-5, 5 = highest
    raw_data: Optional[object] = None

    @property
    def coordinates_str(self) -> str:
        fmt = LexiconFormatter()
        if self.latitude is not None and self.longitude is not None:
            return fmt.format_coordinates(self.latitude, self.longitude)
        return "coordinates-unknown"

    @property
    def hopi_ring(self) -> int:
        """Which Hopi circle ring this event falls in (0=home, 1-5=outward)."""
        if self.distance_from_home_miles is None:
            return 5  # Unknown = outermost
        d = self.distance_from_home_miles
        if d < 50:
            return 0
        elif d < 200:
            return 1
        elif d < 500:
            return 2
        elif d < 1000:
            return 3
        elif d < 3000:
            return 4
        else:
            return 5


@dataclass
class ScanResult:
    """Results of an hourly scan."""
    scan_time: datetime
    home_lat: float
    home_lon: float
    home_name: str
    events: List[ScanEvent] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    scan_duration_seconds: float = 0.0

    @property
    def event_count(self) -> int:
        return len(self.events)

    @property
    def has_notable(self) -> bool:
        return any(e.significance >= 3 for e in self.events)

    def events_by_ring(self) -> dict:
        """Group events by Hopi circle ring (0=home outward)."""
        rings = {}
        for event in self.events:
            ring = event.hopi_ring
            if ring not in rings:
                rings[ring] = []
            rings[ring].append(event)
        return dict(sorted(rings.items()))

    def events_by_type(self) -> dict:
        """Group events by type."""
        by_type = {}
        for event in self.events:
            t = event.event_type.value
            if t not in by_type:
                by_type[t] = []
            by_type[t].append(event)
        return by_type


class HourlyScanner:
    """
    Performs periodic sky scanning across all data sources.

    Follows the Hopi circles pattern for reporting:
    1. Start at home coordinates (Nevada site)
    2. Expand outward in concentric rings
    3. Mark events along the outward-going circles
    4. Report new-day events (upcoming showers, future approaches)

    Data sources scanned:
    - NASA CNEOS Fireball API (recent bolides)
    - American Meteor Society (observer reports)
    - NASA CNEOS Close Approach Data (asteroid flybys)
    - Meteor Shower Calendar (active/upcoming showers)
    """

    # Ring labels for Hopi circles output
    RING_LABELS = {
        0: "home-circle",       # < 50 miles
        1: "near-circle",       # < 200 miles
        2: "mid-circle",        # < 500 miles
        3: "far-circle",        # < 1000 miles
        4: "horizon-circle",    # < 3000 miles
        5: "beyond-horizon",    # > 3000 miles or space
    }

    def __init__(
        self,
        home_lat: float = 39.5,
        home_lon: float = -117.0,
        home_name: str = "Nevada",
        scan_fireballs: bool = True,
        scan_approaches: bool = True,
        scan_showers: bool = True,
    ):
        self.home_lat = home_lat
        self.home_lon = home_lon
        self.home_name = home_name
        self.scan_fireballs = scan_fireballs
        self.scan_approaches = scan_approaches
        self.scan_showers = scan_showers

        # Track seen events to avoid duplicates across scans
        self._seen_events: set = set()

    async def scan(self) -> ScanResult:
        """
        Perform a full hourly scan across all sources.

        Returns:
            ScanResult with all events organized by Hopi rings
        """
        start_time = datetime.utcnow()
        result = ScanResult(
            scan_time=start_time,
            home_lat=self.home_lat,
            home_lon=self.home_lon,
            home_name=self.home_name,
        )

        # Run all scans concurrently
        tasks = []
        if self.scan_fireballs:
            tasks.append(self._scan_fireballs(result))
        if self.scan_approaches:
            tasks.append(self._scan_close_approaches(result))
        if self.scan_showers:
            tasks.append(self._scan_showers(result))

        await asyncio.gather(*tasks, return_exceptions=True)

        # Calculate distances from home for all events with coordinates
        for event in result.events:
            if event.latitude is not None and event.longitude is not None:
                event.distance_from_home_miles = haversine_miles(
                    self.home_lat, self.home_lon,
                    event.latitude, event.longitude,
                )

        # Sort events: by ring (inner first), then by significance (highest first)
        result.events.sort(key=lambda e: (e.hopi_ring, -e.significance))

        result.scan_duration_seconds = (datetime.utcnow() - start_time).total_seconds()
        return result

    async def _scan_fireballs(self, result: ScanResult):
        """Scan NASA CNEOS and AMS for recent fireballs."""
        # CNEOS fireballs
        cneos = CNEOSClient()
        try:
            fireballs = await cneos.fetch_fireballs(
                start_date=datetime.utcnow() - timedelta(days=7),
                end_date=datetime.utcnow(),
            )
            for fb in fireballs:
                event_id = fb.fireball_id
                if event_id in self._seen_events:
                    continue
                self._seen_events.add(event_id)

                significance = self._rate_fireball_significance(fb)
                result.events.append(ScanEvent(
                    event_type=EventType.FIREBALL_CNEOS,
                    timestamp=fb.date,
                    title=f"CNEOS Fireball {fb.coordinates_str}",
                    description=self._describe_fireball(fb),
                    latitude=fb.latitude,
                    longitude=fb.longitude,
                    magnitude=fb.magnitude_estimate,
                    significance=significance,
                    raw_data=fb,
                ))
        except Exception as e:
            result.errors.append(f"CNEOS scan error: {e}")
            logger.error(f"CNEOS scan error: {e}")
        finally:
            await cneos.close()

        # AMS fireballs
        ams = AMSClient()
        try:
            ams_fireballs = await ams.fetch_fireballs(
                start_date=datetime.utcnow() - timedelta(days=7),
            )
            for fb in ams_fireballs:
                event_id = f"AMS_{fb.event_id}"
                if event_id in self._seen_events:
                    continue
                self._seen_events.add(event_id)

                significance = self._rate_ams_significance(fb)
                result.events.append(ScanEvent(
                    event_type=EventType.FIREBALL_AMS,
                    timestamp=fb.date,
                    title=f"AMS Report #{fb.event_id}",
                    description=self._describe_ams_fireball(fb),
                    latitude=fb.latitude,
                    longitude=fb.longitude,
                    magnitude=fb.magnitude,
                    significance=significance,
                    raw_data=fb,
                ))
        except Exception as e:
            result.errors.append(f"AMS scan error: {e}")
            logger.error(f"AMS scan error: {e}")
        finally:
            await ams.close()

    async def _scan_close_approaches(self, result: ScanResult):
        """Scan NASA CNEOS CAD for asteroid close approaches."""
        cad = CADClient()
        try:
            approaches = await cad.fetch_recent_and_upcoming(
                days_back=7,
                days_forward=7,
            )
            for ca in approaches:
                event_id = ca.approach_id
                if event_id in self._seen_events:
                    continue
                self._seen_events.add(event_id)

                significance = self._rate_approach_significance(ca)
                result.events.append(ScanEvent(
                    event_type=EventType.CLOSE_APPROACH,
                    timestamp=ca.close_approach_date,
                    title=f"NEO {ca.designation} ({ca.size_category})",
                    description=self._describe_approach(ca),
                    # Close approaches don't have Earth coordinates,
                    # put them in the outermost ring
                    latitude=None,
                    longitude=None,
                    distance_from_home_miles=None,
                    significance=significance,
                    raw_data=ca,
                ))
        except Exception as e:
            result.errors.append(f"CAD scan error: {e}")
            logger.error(f"CAD scan error: {e}")
        finally:
            await cad.close()

    async def _scan_showers(self, result: ScanResult):
        """Check meteor shower calendar for active/upcoming showers."""
        calendar = ShowerCalendar()

        # Active showers
        for shower in calendar.get_active_showers():
            event_id = f"SHOWER_ACTIVE_{shower.name}"
            if event_id in self._seen_events:
                continue
            self._seen_events.add(event_id)

            result.events.append(ScanEvent(
                event_type=EventType.SHOWER_ACTIVE,
                timestamp=datetime.combine(shower.peak_start, datetime.min.time()),
                title=f"{shower.name} (ACTIVE)",
                description=(
                    f"{shower.name} meteor shower is active. "
                    f"ZHR: {shower.zhr}/hour. "
                    f"Radiant: {shower.radiant_constellation}. "
                    f"Parent: {shower.parent_body}. "
                    f"Velocity: {shower.velocity_km_s}km/s."
                ),
                # Showers are visible from home
                latitude=self.home_lat,
                longitude=self.home_lon,
                significance=4 if shower.zhr >= 50 else 3,
                raw_data=shower,
            ))

        # Upcoming showers (next 30 days)
        for shower in calendar.get_upcoming_showers(days=30):
            event_id = f"SHOWER_UPCOMING_{shower.name}"
            if event_id in self._seen_events:
                continue
            self._seen_events.add(event_id)

            days_until = shower.days_until_peak()
            result.events.append(ScanEvent(
                event_type=EventType.SHOWER_UPCOMING,
                timestamp=datetime.combine(shower.peak_start, datetime.min.time()),
                title=f"{shower.name} (in {days_until} days)",
                description=(
                    f"{shower.name} peaks {shower.peak_start} to {shower.peak_end}. "
                    f"ZHR: {shower.zhr}/hour. "
                    f"{shower.notes or ''}"
                ),
                latitude=self.home_lat,
                longitude=self.home_lon,
                significance=2 if shower.zhr >= 50 else 1,
                raw_data=shower,
            ))

    # =========================================================================
    # Significance Rating
    # =========================================================================

    def _rate_fireball_significance(self, fb: Fireball) -> int:
        """Rate fireball significance 1-5."""
        score = 1
        if fb.magnitude_estimate is not None:
            if fb.magnitude_estimate < -15:
                score = 5  # Exceptional
            elif fb.magnitude_estimate < -10:
                score = 4
            elif fb.magnitude_estimate < -6:
                score = 3
            elif fb.magnitude_estimate < -4:
                score = 2

        # Boost if close to home
        if fb.latitude is not None and fb.longitude is not None:
            dist = haversine_miles(self.home_lat, self.home_lon, fb.latitude, fb.longitude)
            if dist < 500:
                score = min(5, score + 1)

        # Boost if debris possible
        if fb.calculated_total_impact_energy_kt and fb.calculated_total_impact_energy_kt > 0.01:
            score = min(5, score + 1)

        return score

    def _rate_ams_significance(self, fb: AMSFireball) -> int:
        """Rate AMS fireball significance 1-5."""
        score = 1
        if fb.num_reports > 100:
            score = 4
        elif fb.num_reports > 20:
            score = 3
        elif fb.num_reports > 5:
            score = 2

        if fb.debris_likely:
            score = min(5, score + 1)
        if fb.sound_reported:
            score = min(5, score + 1)

        return score

    def _rate_approach_significance(self, ca: CloseApproach) -> int:
        """Rate close approach significance 1-5."""
        if ca.threat_level == "significant":
            return 5
        elif ca.threat_level == "noteworthy":
            return 4
        elif ca.threat_level == "close-pass":
            return 3
        elif ca.is_sub_lunar:
            return 3
        elif ca.distance_lunar < 5:
            return 2
        return 1

    # =========================================================================
    # Event Descriptions
    # =========================================================================

    def _describe_fireball(self, fb: Fireball) -> str:
        """Generate description for CNEOS fireball."""
        parts = [f"CNEOS fireball at {fb.coordinates_str}."]
        if fb.altitude_km:
            parts.append(f"Altitude: {fb.altitude_km:.0f}km.")
        if fb.velocity_km_s:
            parts.append(f"Velocity: {fb.velocity_km_s:.1f}km/s.")
        if fb.magnitude_estimate:
            desc = LexiconFormatter.magnitude_description(fb.magnitude_estimate)
            parts.append(f"Magnitude: ~{fb.magnitude_estimate:.0f} ({desc}).")
        if fb.calculated_total_impact_energy_kt:
            parts.append(f"Impact energy: {fb.calculated_total_impact_energy_kt:.3f}kt.")
        return " ".join(parts)

    def _describe_ams_fireball(self, fb: AMSFireball) -> str:
        """Generate description for AMS fireball."""
        parts = [f"AMS fireball report #{fb.event_id} at {fb.coordinates_str}."]
        parts.append(f"{fb.num_reports} observer reports.")
        if fb.magnitude:
            parts.append(f"Magnitude: {fb.magnitude:.0f}.")
        if fb.duration_seconds:
            parts.append(f"Duration: {fb.duration_seconds:.1f}s.")
        flags = []
        if fb.terminal_flash:
            flags.append("terminal flash")
        if fb.fragmentation:
            flags.append("fragmentation")
        if fb.sound_reported:
            flags.append("sonic boom")
        if flags:
            parts.append(f"Observed: {', '.join(flags)}.")
        if fb.debris_likely:
            parts.append("DEBRIS LIKELY.")
        return " ".join(parts)

    def _describe_approach(self, ca: CloseApproach) -> str:
        """Generate description for close approach."""
        parts = [f"NEO {ca.designation} close approach."]
        parts.append(f"Distance: {ca.coordinates_str}.")
        parts.append(f"Velocity: {ca.velocity_str}.")
        parts.append(f"Size: {ca.size_str} ({ca.size_category}).")
        if ca.is_sub_lunar:
            parts.append("SUB-LUNAR PASS.")
        parts.append(f"Threat: {ca.threat_level}.")
        return " ".join(parts)

    # =========================================================================
    # Lexicon Report Generation
    # =========================================================================

    def generate_scan_report(self, result: ScanResult) -> str:
        """
        Generate a Lexicon-formatted hourly scan report.

        Follows the Hopi circles pattern:
        1. Home circle (starting coords)
        2. Expanding outward through rings
        3. Home bases status
        4. New days (upcoming events)
        """
        fmt = LexiconFormatter()
        lines = []

        # Header
        lines.append("nightwatch-scan.")
        lines.append(f"varek: {result.scan_time.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"home-wit: {result.home_name} ({fmt.format_coordinates(result.home_lat, result.home_lon)})")
        lines.append("")

        if not result.events:
            lines.append("sky-quiet. ne-events.")
            lines.append("")
        else:
            # Group by Hopi rings and output inner->outer
            by_ring = result.events_by_ring()

            for ring_num in sorted(by_ring.keys()):
                ring_label = self.RING_LABELS.get(ring_num, f"ring-{ring_num}")
                ring_events = by_ring[ring_num]

                lines.append(f"--- {ring_label} ---")
                for event in ring_events:
                    sig_marker = "*" * event.significance
                    lines.append(f"  [{sig_marker}] {event.title}")
                    lines.append(f"    varek: {event.timestamp.strftime('%Y-%m-%d %H:%M')}")
                    if event.distance_from_home_miles is not None:
                        lines.append(f"    distance-home: {event.distance_from_home_miles:.0f}mi")
                    lines.append(f"    {event.description}")
                    lines.append("")

        # Upcoming events section ("new days")
        upcoming = [e for e in result.events if e.event_type == EventType.SHOWER_UPCOMING]
        if upcoming:
            lines.append("--- new-days ---")
            for event in upcoming:
                lines.append(f"  {event.title}: {event.description}")
            lines.append("")

        # Errors
        if result.errors:
            lines.append("--- scan-errors ---")
            for err in result.errors:
                lines.append(f"  error: {err}")
            lines.append("")

        # Footer
        lines.append(f"events-total: {result.event_count}")
        lines.append(f"scan-duration: {result.scan_duration_seconds:.1f}s")
        if result.has_notable:
            lines.append("notable-events: es (yes)")
        else:
            lines.append("notable-events: ne (none)")
        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("presa-all-sky.")
        lines.append("velmu-sky.")
        lines.append(fmt.ALCHEMICAL_SYMBOL)

        return "\n".join(lines)

    def generate_close_approach_prayer(self, ca: CloseApproach) -> str:
        """
        Generate a Lexicon prayer for a close approach event.

        nightwatch-wit-visitor.
        varek: [timestamp]
        visitor-name: [designation]
        visitor-size: [size description]
        visitor-distance: [distance in LD and km]
        visitor-velocity: [velocity]
        threat-assess: [threat level]
        velmu-sky-visitor.
        do-good-us.
        """
        fmt = LexiconFormatter()
        lines = []

        lines.append("nightwatch-wit-visitor.")
        lines.append(f"varek: {ca.close_approach_date.strftime('%Y-%m-%d %H:%M UTC')}")
        lines.append(f"visitor-name: {ca.designation}")
        lines.append(f"visitor-size: {ca.size_str} ({ca.size_category})")
        lines.append(f"visitor-distance: {ca.coordinates_str}")
        lines.append(f"visitor-velocity: {ca.velocity_str}")

        if ca.is_sub_lunar:
            lines.append("pass-type: sub-lunar (inside Moon orbit)")
        else:
            lines.append(f"pass-type: {ca.distance_lunar:.1f} lunar-distances")

        lines.append(f"threat-assess: {ca.threat_level}")

        if ca.absolute_magnitude_h:
            lines.append(f"absolute-h: {ca.absolute_magnitude_h:.1f}")

        lines.append("")
        lines.append("velmu-sky-visitor.")
        lines.append("do-good-us.")
        lines.append(fmt.ALCHEMICAL_SYMBOL)

        return "\n".join(lines)


async def run_hourly_scan(
    home_lat: float = 39.5,
    home_lon: float = -117.0,
    home_name: str = "Nevada",
) -> Tuple[ScanResult, str]:
    """
    Convenience function to run a single hourly scan and get report.

    Returns:
        Tuple of (ScanResult, Lexicon report string)
    """
    scanner = HourlyScanner(
        home_lat=home_lat,
        home_lon=home_lon,
        home_name=home_name,
    )
    result = await scanner.scan()
    report = scanner.generate_scan_report(result)
    return result, report
