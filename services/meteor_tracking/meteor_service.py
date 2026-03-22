"""
NIGHTWATCH Meteor Tracking Service
Main service that integrates with NIGHTWATCH observatory.

Provides async monitoring, fireball detection, and Lexicon prayer alerts.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, date, timedelta
from typing import Optional, List, Callable, Any

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .neo_client import NASANeoClient, CloseApproach, NEOFeedSummary
from .space_weather_client import (
    NOAASpaceWeatherClient, SpaceWeatherAlert, SpaceWeatherSummary,
)
from .shower_calendar import ShowerCalendar, MeteorShower, get_next_major_shower
from .trajectory import calculate_trajectory, is_visible_from, TrajectoryResult
from .hopi_circles import generate_hopi_circles, SearchPattern
from .watch_manager import WatchManager, WatchWindow, WatchIntensity
from .lexicon_prayers import (
    generate_prayer_of_finding,
    generate_prayer_of_watching,
    generate_status_prayer,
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
    space_weather_enabled: bool = True

    # NEO settings
    nasa_api_key: str = "DEMO_KEY"
    neo_min_threat_level: str = "NOTICE"  # Minimum threat to alert on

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

        # Initialize fireball clients
        self._cneos = CNEOSClient() if self.config.cneos_enabled else None
        self._ams = AMSClient() if self.config.ams_enabled else None

        # Initialize NEO and space weather clients
        self._neo = NASANeoClient(
            api_key=self.config.nasa_api_key
        ) if self.config.neo_enabled else None
        self._space_weather = NOAASpaceWeatherClient() if self.config.space_weather_enabled else None

        # Initialize managers
        self._watch_manager = WatchManager(
            state_file=self.config.state_file,
            default_lat=self.config.default_latitude,
            default_lon=self.config.default_longitude,
            default_location=self.config.default_location_name
        )
        self._shower_calendar = ShowerCalendar()

        # Monitoring state
        self._running = False
        self._monitor_task: Optional[asyncio.Task] = None
        self._known_fireballs: set = set()
        self._known_approaches: set = set()
        self._last_neo_feed: Optional[NEOFeedSummary] = None
        self._last_space_weather: Optional[SpaceWeatherSummary] = None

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
        if self._space_weather:
            await self._space_weather.close()

        logger.info("Meteor tracking service stopped")

    async def _monitor_loop(self):
        """Main monitoring loop."""
        while self._running:
            try:
                await self._check_for_fireballs()
                await self._check_neo_approaches()
                await self._check_space_weather()
                await asyncio.sleep(self.config.poll_interval_seconds)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Monitor loop error: {e}")
                await asyncio.sleep(60)  # Back off on error

    async def _check_for_fireballs(self):
        """Check for new fireballs in active watch windows."""
        active_windows = self._watch_manager.get_active_windows()
        if not active_windows:
            return

        # Fetch recent fireballs
        fireballs = []
        if self._cneos:
            cneos_fireballs = await self._cneos.fetch_fireballs(
                start_date=datetime.utcnow() - timedelta(days=1),
                end_date=datetime.utcnow()
            )
            fireballs.extend(cneos_fireballs)

        self._watch_manager.last_check = datetime.now()
        self._watch_manager.save_state()

        # Check each fireball against windows
        for window in active_windows:
            for fb in fireballs:
                await self._process_fireball(window, fb)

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
    # NEO AND SPACE WEATHER MONITORING
    # =========================================================================

    async def _check_neo_approaches(self):
        """Check for notable NEO close approaches."""
        if not self._neo:
            return

        try:
            today = date.today()
            feed = await self._neo.fetch_feed(
                start_date=today,
                end_date=today + timedelta(days=7),
            )
            self._last_neo_feed = feed

            # Alert on notable approaches
            threat_levels = ["HIGH", "ELEVATED", "WATCH", "NOTICE", "ROUTINE"]
            min_idx = threat_levels.index(self.config.neo_min_threat_level)
            alert_levels = set(threat_levels[:min_idx + 1])

            for approach in feed.close_approaches:
                if approach.approach_id in self._known_approaches:
                    continue
                if approach.threat_level in alert_levels:
                    self._known_approaches.add(approach.approach_id)
                    logger.info(
                        f"NEO approach: {approach.name} "
                        f"({approach.size_category}) "
                        f"miss={approach.miss_distance_lunar:.2f} LD "
                        f"threat={approach.threat_level}"
                    )

        except Exception as e:
            logger.error(f"NEO check error: {e}")

    async def _check_space_weather(self):
        """Check current space weather conditions."""
        if not self._space_weather:
            return

        try:
            summary = await self._space_weather.fetch_summary()
            self._last_space_weather = summary

            if not summary.is_quiet:
                logger.info(
                    f"Space weather: {summary.overall_severity} "
                    f"(G{int(summary.max_g_scale)} "
                    f"S{int(summary.max_s_scale)} "
                    f"R{int(summary.max_r_scale)}) "
                    f"Kp={summary.current_kp}"
                )

                if summary.observing_impact != "no significant impact":
                    logger.warning(
                        f"Observing impact: {summary.observing_impact}"
                    )

        except Exception as e:
            logger.error(f"Space weather check error: {e}")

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
        Manually trigger a fireball check.

        Returns:
            Results of check
        """
        active = self._watch_manager.get_active_windows()
        if not active:
            return "No active watch windows. Add one with 'watch for meteors tonight'."

        await self._check_for_fireballs()

        return f"Check complete. {len(self._known_fireballs)} fireballs tracked."

    def get_active_windows(self) -> List[WatchWindow]:
        """Get currently active watch windows."""
        return self._watch_manager.get_active_windows()

    def cleanup_expired(self):
        """Remove expired watch windows."""
        self._watch_manager.cleanup_expired()

    async def get_neo_report(self) -> str:
        """
        Get Near-Earth Object close approach report.

        Returns:
            Report of current and upcoming close approaches
        """
        if not self._neo:
            return "NEO tracking is not enabled."

        today = date.today()
        feed = await self._neo.fetch_feed(
            start_date=today,
            end_date=today + timedelta(days=7),
        )
        self._last_neo_feed = feed

        if not feed.close_approaches:
            return "nightwatch-neo-report.\nne-approaches this week.\nes-home-nightwatch."

        lines = ["nightwatch-neo-report."]
        lines.append(f"varek: {today.isoformat()}")
        lines.append(f"objects-tracked: {feed.element_count}")
        lines.append(f"hazardous-count: {feed.hazardous_count}")
        lines.append("")

        # Show top 5 closest approaches
        for approach in feed.close_approaches[:5]:
            lines.append(f"  neo-name: {approach.name}")
            lines.append(f"  size: {approach.size_category} ({approach.estimated_diameter_avg_m:.0f}m)")
            lines.append(f"  miss-distance: {approach.miss_distance_lunar:.2f} lunar-distances ({approach.miss_distance_km:.0f} km)")
            lines.append(f"  velocity: {approach.relative_velocity_km_s:.1f} km/s")
            lines.append(f"  threat: {approach.threat_level}")
            if approach.is_potentially_hazardous:
                lines.append("  hazardous: yes")
            lines.append(f"  date: {approach.close_approach_date.isoformat()}")
            lines.append("")

        lines.append("es-home-nightwatch.")
        lines.append("presa-sky-vigil.")
        return "\n".join(lines)

    async def get_space_weather_report(self) -> str:
        """
        Get current space weather conditions report.

        Returns:
            Space weather report in Lexicon style
        """
        if not self._space_weather:
            return "Space weather monitoring is not enabled."

        summary = await self._space_weather.fetch_summary()
        self._last_space_weather = summary

        lines = ["nightwatch-space-weather."]
        lines.append(f"varek: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC")
        lines.append(f"conditions: {summary.overall_severity}")
        lines.append("")

        if summary.current_kp is not None:
            lines.append(f"kp-index: {summary.current_kp}")

        lines.append(f"geomagnetic: G{int(summary.max_g_scale)}")
        lines.append(f"solar-radiation: S{int(summary.max_s_scale)}")
        lines.append(f"radio-blackout: R{int(summary.max_r_scale)}")
        lines.append("")

        # Observing impact
        lines.append(f"observing-impact: {summary.observing_impact}")

        # Aurora check for Nevada latitude
        if any(a.aurora_possible for a in summary.alerts):
            lines.append("aurora-alert: possible at Nevada latitude")

        lines.append("")
        lines.append("es-home-nightwatch.")
        lines.append("velmu-sky.")
        return "\n".join(lines)

    async def get_full_sky_report(self) -> str:
        """
        Get comprehensive sky awareness report combining all data sources.

        Follows the Hopi circles pattern:
        1. Starting coords (site location)
        2. Hopi circles (expanding awareness from site)
        3. Home bases (known shower radiants, NEO tracks)
        4. New days (upcoming events, predictions)

        Returns:
            Full situational awareness report
        """
        lines = ["nightwatch-sky-report."]
        lines.append(f"varek: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC")
        lines.append("")

        # 1. Starting coords - site status
        lines.append("--- starting-coords ---")
        lines.append(f"site: {self.config.default_location_name}")
        lines.append(f"position: {abs(self.config.default_latitude):.1f}{'N' if self.config.default_latitude >= 0 else 'S'} "
                     f"{abs(self.config.default_longitude):.1f}{'W' if self.config.default_longitude < 0 else 'E'}")

        active = self._watch_manager.get_active_windows()
        lines.append(f"watch-windows: {len(active)}")
        lines.append(f"fireballs-tracked: {len(self._known_fireballs)}")
        lines.append(f"neo-approaches-tracked: {len(self._known_approaches)}")
        lines.append("")

        # 2. Hopi circles - expanding awareness
        lines.append("--- hopi-circles ---")
        # Current showers
        current = self._shower_calendar.get_active_showers()
        if current:
            for shower in current:
                lines.append(f"active-shower: {shower.name} ZHR={shower.zhr}")
        else:
            lines.append("active-showers: ne")

        # Space weather (if available)
        if self._last_space_weather:
            sw = self._last_space_weather
            lines.append(f"space-weather: {sw.overall_severity} (Kp={sw.current_kp})")
            if sw.observing_impact != "no significant impact":
                lines.append(f"impact: {sw.observing_impact}")
        lines.append("")

        # 3. Home bases - known objects in our awareness
        lines.append("--- home-bases ---")
        if self._last_neo_feed and self._last_neo_feed.close_approaches:
            closest = self._last_neo_feed.closest_approach
            if closest:
                lines.append(f"closest-neo: {closest.name} at {closest.miss_distance_lunar:.2f} LD")
            lines.append(f"total-neo-objects: {self._last_neo_feed.element_count}")
            if self._last_neo_feed.has_hazardous:
                lines.append(f"hazardous-objects: {self._last_neo_feed.hazardous_count}")
        else:
            lines.append("neo-data: awaiting-fetch")
        lines.append("")

        # 4. New days - upcoming events
        lines.append("--- new-days ---")
        next_shower = get_next_major_shower()
        if next_shower:
            days = next_shower.days_until_peak()
            lines.append(f"next-major-shower: {next_shower.name}")
            lines.append(f"peak: {next_shower.peak_start} ({days} days)")
            lines.append(f"zhr-expect: {next_shower.zhr}/hour")

        upcoming = self._shower_calendar.get_upcoming_showers(days=90)
        if upcoming:
            lines.append(f"showers-90-days: {len(upcoming)}")
        lines.append("")

        lines.append("es-home-nightwatch.")
        lines.append("presa-sky-vigil.")
        lines.append("velmu-sky.")
        return "\n".join(lines)
