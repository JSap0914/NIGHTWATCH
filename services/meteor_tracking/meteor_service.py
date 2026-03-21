"""
NIGHTWATCH Meteor Tracking Service
Main service that integrates with NIGHTWATCH observatory.

Provides async monitoring, fireball detection, NEO tracking,
and Lexicon prayer alerts with hourly event log persistence.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, List, Callable, Any

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .neo_client import CNEOSCloseApproachClient, CloseApproach
from .shower_calendar import ShowerCalendar, MeteorShower, get_next_major_shower
from .trajectory import calculate_trajectory, is_visible_from, TrajectoryResult
from .hopi_circles import generate_hopi_circles, haversine_miles, SearchPattern
from .watch_manager import WatchManager, WatchWindow, WatchIntensity
from .lexicon_prayers import (
    generate_prayer_of_finding,
    generate_prayer_of_watching,
    generate_status_prayer,
)
from .event_log import (
    EventLog,
    EventEntry,
    HourlyReport,
    create_hourly_report,
)

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class MeteorConfig:
    """Configuration for meteor tracking service."""
    # Default location (Nevada property)
    default_latitude: float = 39.5
    default_longitude: float = -117.0
    default_location_name: str = "Nevada"

    # Monitoring settings
    poll_interval_seconds: float = 1800  # 30 minutes
    min_magnitude: float = -4  # Only alert on bright fireballs
    visibility_check: bool = True

    # Data source settings
    cneos_enabled: bool = True
    ams_enabled: bool = True
    neo_enabled: bool = True

    # NEO tracking settings
    neo_max_distance_au: str = "0.05"  # PHA threshold
    neo_check_days: int = 7

    # Event logging
    event_log_dir: Optional[str] = None

    # State persistence
    state_file: Optional[str] = None


@dataclass
class MeteorAlert:
    """A meteor alert with all data and prayer."""
    timestamp: datetime
    fireball: Fireball
    window: WatchWindow
    trajectory: Optional[TrajectoryResult]
    search_pattern: Optional[SearchPattern]
    prayer: str
    sky_conditions: str


class MeteorTrackingService:
    """
    Main meteor tracking service for NIGHTWATCH.

    Integrates with:
    - NIGHTWATCH alert system for notifications
    - Voice pipeline for natural language commands
    - Observatory safety system for status awareness

    Features:
    - Natural language watch window creation
    - Real-time fireball monitoring during watch windows
    - Trajectory calculation and debris prediction
    - Lexicon prayer generation for findings
    """

    def __init__(
        self,
        config: Optional[MeteorConfig] = None,
        alert_callback: Optional[Callable[[MeteorAlert], Any]] = None
    ):
        self.config = config or MeteorConfig()
        self._alert_callback = alert_callback

        # Initialize clients
        self._cneos = CNEOSClient() if self.config.cneos_enabled else None
        self._ams = AMSClient() if self.config.ams_enabled else None
        self._neo = CNEOSCloseApproachClient() if self.config.neo_enabled else None

        # Initialize managers
        self._watch_manager = WatchManager(
            state_file=self.config.state_file,
            default_lat=self.config.default_latitude,
            default_lon=self.config.default_longitude,
            default_location=self.config.default_location_name
        )
        self._shower_calendar = ShowerCalendar()

        # Event logging
        self._event_log = EventLog(base_dir=self.config.event_log_dir)

        # Monitoring state
        self._running = False
        self._monitor_task: Optional[asyncio.Task] = None
        self._known_fireballs: set = set()
        self._known_neo_approaches: set = set()

        logger.info("Meteor tracking service initialized")

    async def start(self):
        """Start the meteor monitoring service."""
        if self._running:
            return

        self._running = True
        self._monitor_task = asyncio.create_task(self._monitor_loop())
        logger.info("Meteor tracking service started")

    async def stop(self):
        """Stop the meteor monitoring service."""
        self._running = False
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
            self._monitor_task = None

        # Close clients
        if self._cneos:
            await self._cneos.close()
        if self._ams:
            await self._ams.close()
        if self._neo:
            await self._neo.close()

        logger.info("Meteor tracking service stopped")

    async def _monitor_loop(self):
        """Main monitoring loop."""
        while self._running:
            try:
                report = await self._hourly_check()
                if report:
                    self._event_log.save_report(report)
                await asyncio.sleep(self.config.poll_interval_seconds)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Monitor loop error: {e}")
                await asyncio.sleep(60)  # Back off on error

    async def _hourly_check(self) -> Optional[HourlyReport]:
        """
        Run a complete hourly check cycle.

        Checks fireballs (CNEOS + AMS), NEO close approaches,
        and logs everything with hopi circle and home base mapping.
        """
        report = create_hourly_report(
            observer_lat=self.config.default_latitude,
            observer_lon=self.config.default_longitude,
            observer_name=self.config.default_location_name,
        )

        # Gather data from all sources concurrently
        tasks = []
        if self._cneos:
            tasks.append(self._fetch_cneos_fireballs())
        if self._ams:
            tasks.append(self._fetch_ams_fireballs())
        if self._neo:
            tasks.append(self._fetch_neo_approaches())

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Process results
        cneos_fireballs = []
        ams_fireballs = []
        neo_approaches = []

        for result in results:
            if isinstance(result, Exception):
                logger.error(f"Data fetch error: {result}")
                continue
            if isinstance(result, list):
                if result and isinstance(result[0], Fireball):
                    cneos_fireballs = result
                elif result and isinstance(result[0], AMSFireball):
                    ams_fireballs = result
                elif result and isinstance(result[0], CloseApproach):
                    neo_approaches = result

        # Process fireballs against active windows
        active_windows = self._watch_manager.get_active_windows()
        all_fireballs = cneos_fireballs  # CNEOS fireballs for window checking

        for window in active_windows:
            for fb in all_fireballs:
                await self._process_fireball(window, fb)

        # Build event entries for report
        for fb in cneos_fireballs:
            if fb.latitude is not None and fb.longitude is not None:
                entry = EventEntry(
                    event_type="fireball",
                    event_id=fb.fireball_id,
                    timestamp=fb.date.isoformat(),
                    source="CNEOS",
                    summary=f"Fireball at {fb.coordinates_str}, "
                            f"mag ~{fb.magnitude_estimate:.0f}" if fb.magnitude_estimate else f"Fireball at {fb.coordinates_str}",
                    coordinates=f"{fb.latitude},{fb.longitude}",
                    magnitude=fb.magnitude_estimate,
                    risk_level="WATCH" if (fb.magnitude_estimate and fb.magnitude_estimate < -8) else "NOMINAL",
                )
                report.events.append(entry)
                self._map_event_to_circles(report, fb.latitude, fb.longitude, entry.event_id)
                self._map_event_to_bases(report, fb.latitude, fb.longitude, entry.event_id)

        for afb in ams_fireballs:
            if afb.latitude is not None and afb.longitude is not None:
                risk = "ELEVATED" if afb.debris_likely else "NOMINAL"
                entry = EventEntry(
                    event_type="fireball",
                    event_id=f"AMS_{afb.event_id}",
                    timestamp=afb.date.isoformat(),
                    source="AMS",
                    summary=f"AMS fireball {afb.event_id} at {afb.coordinates_str}, "
                            f"{afb.num_reports} reports"
                            + (", debris likely" if afb.debris_likely else ""),
                    coordinates=f"{afb.latitude},{afb.longitude}",
                    magnitude=afb.magnitude,
                    risk_level=risk,
                )
                report.events.append(entry)
                self._map_event_to_circles(report, afb.latitude, afb.longitude, entry.event_id)
                self._map_event_to_bases(report, afb.latitude, afb.longitude, entry.event_id)

        for neo in neo_approaches:
            approach_id = neo.approach_id
            if approach_id not in self._known_neo_approaches:
                self._known_neo_approaches.add(approach_id)

            entry = EventEntry(
                event_type="neo",
                event_id=approach_id,
                timestamp=neo.close_approach_date.isoformat(),
                source="CAD",
                summary=neo.to_lexicon_str(),
                distance_info=neo.distance_description,
                risk_level=neo.risk_level,
            )
            report.events.append(entry)

        # Update summary counts
        report.fireballs_found = len(cneos_fireballs) + len(ams_fireballs)
        report.neos_tracked = len(neo_approaches)

        # Active showers
        active_showers = self._shower_calendar.get_active_showers()
        report.active_showers = len(active_showers)

        # Next shower
        next_shower = get_next_major_shower()
        if next_shower:
            report.next_shower = f"{next_shower.name} ({next_shower.peak_start})"

        # Next NEO
        if neo_approaches:
            closest = min(neo_approaches, key=lambda n: n.distance_au)
            report.next_neo_approach = f"{closest.designation} at {closest.distance_description}"

        self._watch_manager.last_check = datetime.now()
        self._watch_manager.save_state()

        logger.info(
            f"Hourly check complete: {report.fireballs_found} fireballs, "
            f"{report.neos_tracked} NEOs, {report.active_showers} active showers"
        )
        return report

    def _map_event_to_circles(
        self, report: HourlyReport, lat: float, lon: float, event_id: str
    ) -> None:
        """Map an event to the appropriate hopi circle(s)."""
        dist_mi = haversine_miles(
            report.observer_lat, report.observer_lon, lat, lon
        )
        for circle in report.hopi_circles:
            if dist_mi <= circle.radius_miles:
                circle.events_found += 1
                circle.event_ids.append(event_id)
                break  # Only assign to innermost matching circle

    def _map_event_to_bases(
        self, report: HourlyReport, lat: float, lon: float, event_id: str,
        threshold_miles: float = 200.0,
    ) -> None:
        """Map an event to nearby home bases."""
        for base in report.home_bases:
            dist_mi = haversine_miles(base.latitude, base.longitude, lat, lon)
            if dist_mi <= threshold_miles:
                base.events_nearby += 1
                base.event_ids.append(event_id)
                if base.nearest_event_distance_mi is None or dist_mi < base.nearest_event_distance_mi:
                    base.nearest_event_distance_mi = dist_mi

    async def _fetch_cneos_fireballs(self) -> List[Fireball]:
        """Fetch recent fireballs from CNEOS."""
        return await self._cneos.fetch_fireballs(
            start_date=datetime.utcnow() - timedelta(days=1),
            end_date=datetime.utcnow(),
        )

    async def _fetch_ams_fireballs(self) -> List[AMSFireball]:
        """Fetch recent fireballs from AMS."""
        return await self._ams.fetch_fireballs(
            start_date=datetime.utcnow() - timedelta(days=1),
            end_date=datetime.utcnow(),
        )

    async def _fetch_neo_approaches(self) -> List[CloseApproach]:
        """Fetch upcoming NEO close approaches."""
        from datetime import date as date_type
        return await self._neo.fetch_close_approaches(
            date_min=date_type.today(),
            date_max=date_type.today() + timedelta(days=self.config.neo_check_days),
            dist_max=self.config.neo_max_distance_au,
        )

    async def _check_for_fireballs(self):
        """Check for new fireballs in active watch windows (legacy method)."""
        await self._hourly_check()

    async def _process_fireball(self, window: WatchWindow, fireball: Fireball):
        """Process a single fireball for a watch window."""
        # Skip if already seen
        fb_id = fireball.fireball_id
        if fb_id in self._known_fireballs:
            return

        # Check coordinates
        if fireball.latitude is None or fireball.longitude is None:
            return

        # Check visibility
        if self.config.visibility_check:
            visible = is_visible_from(
                window.latitude, window.longitude,
                fireball.latitude, fireball.longitude,
                event_alt_km=80.0
            )
            if not visible:
                return

        # Check magnitude threshold
        if fireball.magnitude_estimate and fireball.magnitude_estimate > self.config.min_magnitude:
            return

        # New fireball found!
        self._known_fireballs.add(fb_id)
        logger.info(f"Fireball detected: {fb_id} at {fireball.coordinates_str}")

        # Generate alert
        alert = await self._create_alert(window, fireball)

        # Notify callback
        if self._alert_callback:
            try:
                if asyncio.iscoroutinefunction(self._alert_callback):
                    await self._alert_callback(alert)
                else:
                    self._alert_callback(alert)
            except Exception as e:
                logger.error(f"Alert callback error: {e}")

    async def _create_alert(self, window: WatchWindow, fireball: Fireball) -> MeteorAlert:
        """Create a full meteor alert with prayer."""
        # Calculate trajectory if we have enough data
        trajectory = None
        if fireball.velocity_km_s:
            trajectory = calculate_trajectory(
                start_lat=fireball.latitude,
                start_lon=fireball.longitude,
                end_lat=fireball.latitude,
                end_lon=fireball.longitude,
                velocity_km_s=fireball.velocity_km_s
            )

        # Generate search pattern if debris possible
        search_pattern = None
        if fireball.magnitude_estimate and fireball.magnitude_estimate < -8:
            if trajectory and trajectory.debris_field_center:
                debris_lat, debris_lon = trajectory.debris_field_center
                search_pattern = generate_hopi_circles(
                    debris_lat, debris_lon,
                    initial_radius_miles=10,
                    max_radius_miles=50
                )

        # Build sky conditions string
        sky_conditions = f"{window.location_name.lower()}-sky"

        # Generate prayer
        prayer = generate_prayer_of_finding(
            timestamp=fireball.date,
            lat=fireball.latitude,
            lon=fireball.longitude,
            magnitude=fireball.magnitude_estimate,
            trajectory=trajectory,
            search_pattern=search_pattern,
            sky_conditions=sky_conditions
        )

        return MeteorAlert(
            timestamp=fireball.date,
            fireball=fireball,
            window=window,
            trajectory=trajectory,
            search_pattern=search_pattern,
            prayer=prayer,
            sky_conditions=sky_conditions
        )

    # =========================================================================
    # PUBLIC API (for voice tools)
    # =========================================================================

    async def add_watch(self, text: str) -> str:
        """
        Add a watch window from natural language.

        Args:
            text: Natural language request (e.g., "Watch for Perseids next week")

        Returns:
            Confirmation message with Prayer of Watching
        """
        window = self._watch_manager.add_watch(text)

        # Get shower ZHR if applicable
        zhr = None
        if window.shower_name:
            shower = self._shower_calendar.get_shower_by_name(window.shower_name)
            if shower:
                zhr = shower.zhr

        # Generate watching prayer
        prayer = generate_prayer_of_watching(
            start_time=window.start_time,
            end_time=window.end_time,
            location_name=window.location_name,
            lat=window.latitude,
            lon=window.longitude,
            shower_name=window.shower_name,
            zhr=zhr
        )

        return f"Watch window created: {window.id}\n\n{prayer}"

    async def get_status(self) -> str:
        """
        Get current nightwatch status.

        Returns:
            Status report in Lexicon style
        """
        active = self._watch_manager.get_active_windows()
        next_shower = get_next_major_shower()

        return generate_status_prayer(
            active_windows=len(active),
            last_check=self._watch_manager.last_check,
            known_fireballs=len(self._known_fireballs),
            next_shower_name=next_shower.name if next_shower else None,
            next_shower_date=str(next_shower.peak_start) if next_shower else None
        )

    async def get_shower_info(self, shower_name: Optional[str] = None) -> str:
        """
        Get meteor shower information.

        Args:
            shower_name: Specific shower to query, or None for upcoming

        Returns:
            Shower information
        """
        if shower_name:
            shower = self._shower_calendar.get_shower_by_name(shower_name)
            if shower:
                return self._format_shower_info(shower)
            return f"Shower not found: {shower_name}"

        # Return upcoming showers
        upcoming = self._shower_calendar.get_upcoming_showers(days=90)
        if not upcoming:
            return "No major showers in the next 90 days."

        lines = ["Upcoming meteor showers:"]
        for s in upcoming[:5]:
            lines.append(f"  {s.name}: {s.peak_start} to {s.peak_end}")
            lines.append(f"    ZHR: {s.zhr}/hour, Parent: {s.parent_body}")
            lines.append("")

        return "\n".join(lines)

    def _format_shower_info(self, shower: MeteorShower) -> str:
        """Format detailed shower information."""
        lines = [
            f"Meteor Shower: {shower.name}",
            f"Peak: {shower.peak_start} to {shower.peak_end}",
            f"ZHR: {shower.zhr} meteors/hour (ideal conditions)",
            f"Velocity: {shower.velocity_km_s} km/s",
            f"Radiant: {shower.radiant_constellation} ({shower.radiant_ra}°, {shower.radiant_dec}°)",
            f"Parent body: {shower.parent_body}",
        ]
        if shower.notes:
            lines.append(f"Notes: {shower.notes}")

        return "\n".join(lines)

    async def check_now(self) -> str:
        """
        Manually trigger a full hourly check.

        Returns:
            Results of check including fireballs and NEOs
        """
        report = await self._hourly_check()
        if report:
            self._event_log.save_report(report)
            return report.to_lexicon_report()
        return "Check complete. No active data."

    async def get_neo_status(self) -> str:
        """
        Get current NEO close approach status.

        Returns:
            NEO status report
        """
        if not self._neo:
            return "NEO tracking is disabled."

        approaches = await self._neo.fetch_week()
        if not approaches:
            return "No NEO close approaches within 0.05 AU this week."

        lines = ["neo-status."]
        lines.append(f"approaches-this-week: {len(approaches)}")
        lines.append("")

        for neo in sorted(approaches, key=lambda n: n.distance_au):
            lines.append(f"  {neo.to_lexicon_str()}")

        lines.append("")
        lines.append("es-home-nightwatch.")
        return "\n".join(lines)

    async def get_lunar_threats(self) -> str:
        """
        Get objects passing closer than the Moon in the next 30 days.

        Returns:
            Lunar distance approach report
        """
        if not self._neo:
            return "NEO tracking is disabled."

        approaches = await self._neo.fetch_lunar_distance(days=30)
        if not approaches:
            return "No objects passing closer than the Moon in the next 30 days."

        lines = ["neo-lunar-watch."]
        lines.append(f"closer-than-moon: {len(approaches)} objects in 30 days")
        lines.append("")

        for neo in sorted(approaches, key=lambda n: n.close_approach_date):
            lines.append(f"  {neo.close_approach_date}: {neo.to_lexicon_str()}")

        lines.append("")
        lines.append("es-home-nightwatch.")
        return "\n".join(lines)

    def get_event_log(self) -> EventLog:
        """Get the event log for direct access."""
        return self._event_log

    def get_today_report(self) -> str:
        """Get today's event log summary."""
        reports = self._event_log.get_today_reports()
        if not reports:
            return "No reports logged today."

        latest = reports[-1]
        return latest.to_lexicon_report()

    def get_active_windows(self) -> List[WatchWindow]:
        """Get currently active watch windows."""
        return self._watch_manager.get_active_windows()

    def cleanup_expired(self):
        """Remove expired watch windows."""
        self._watch_manager.cleanup_expired()
