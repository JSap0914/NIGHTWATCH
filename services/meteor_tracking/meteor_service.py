"""
NIGHTWATCH Meteor Tracking Service
Main service that integrates with NIGHTWATCH observatory.

Provides async monitoring, fireball detection, and Lexicon prayer alerts.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Callable, Any

from .fireball_client import CNEOSClient, AMSClient, Fireball, AMSFireball
from .neo_client import CADClient, CloseApproach
from .shower_calendar import ShowerCalendar, MeteorShower, get_next_major_shower
from .trajectory import calculate_trajectory, is_visible_from, TrajectoryResult
from .hopi_circles import generate_hopi_circles, SearchPattern
from .watch_manager import WatchManager, WatchWindow, WatchIntensity
from .lexicon_prayers import (
    generate_prayer_of_finding,
    generate_prayer_of_watching,
    generate_status_prayer,
    generate_neo_prayer,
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
    neo_poll_interval_seconds: float = 3600  # 1 hour for NEO close approaches
    min_magnitude: float = -4  # Only alert on bright fireballs
    visibility_check: bool = True

    # Data source settings
    cneos_enabled: bool = True
    ams_enabled: bool = True
    cad_enabled: bool = True  # NEO close approach monitoring

    # NEO monitoring settings
    neo_dist_max_au: float = 0.05  # ~19.5 lunar distances
    neo_notable_only: bool = True  # Only alert on notable approaches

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


@dataclass
class NEOAlert:
    """A near-Earth object close approach alert with prayer."""
    timestamp: datetime
    approach: CloseApproach
    prayer: str
    threat_level: str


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
    - NEO close-approach monitoring (hourly)
    - Trajectory calculation and debris prediction
    - Lexicon prayer generation for findings
    """

    def __init__(
        self,
        config: Optional[MeteorConfig] = None,
        alert_callback: Optional[Callable[[MeteorAlert], Any]] = None,
        neo_callback: Optional[Callable[['NEOAlert'], Any]] = None
    ):
        self.config = config or MeteorConfig()
        self._alert_callback = alert_callback
        self._neo_callback = neo_callback

        # Initialize clients
        self._cneos = CNEOSClient() if self.config.cneos_enabled else None
        self._ams = AMSClient() if self.config.ams_enabled else None
        self._cad = CADClient() if self.config.cad_enabled else None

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
        self._neo_monitor_task: Optional[asyncio.Task] = None
        self._known_fireballs: set = set()
        self._known_neos: set = set()
        self._neo_alerts: List[NEOAlert] = []
        self._last_neo_check: Optional[datetime] = None

        logger.info("Meteor tracking service initialized")

    async def start(self):
        """Start the meteor monitoring service."""
        if self._running:
            return

        self._running = True
        self._monitor_task = asyncio.create_task(self._monitor_loop())

        if self._cad:
            self._neo_monitor_task = asyncio.create_task(self._neo_monitor_loop())
            logger.info("NEO close-approach monitoring started (hourly)")

        logger.info("Meteor tracking service started")

    async def stop(self):
        """Stop the meteor monitoring service."""
        self._running = False

        for task in [self._monitor_task, self._neo_monitor_task]:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        self._monitor_task = None
        self._neo_monitor_task = None

        # Close clients
        if self._cneos:
            await self._cneos.close()
        if self._ams:
            await self._ams.close()
        if self._cad:
            await self._cad.close()

        logger.info("Meteor tracking service stopped")

    async def _monitor_loop(self):
        """Main monitoring loop."""
        while self._running:
            try:
                await self._check_for_fireballs()
                await asyncio.sleep(self.config.poll_interval_seconds)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Monitor loop error: {e}")
                await asyncio.sleep(60)  # Back off on error

    async def _neo_monitor_loop(self):
        """Hourly monitoring loop for NEO close approaches."""
        while self._running:
            try:
                await self._check_for_neos()
                await asyncio.sleep(self.config.neo_poll_interval_seconds)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"NEO monitor loop error: {e}")
                await asyncio.sleep(300)  # 5 min backoff on error

    async def _check_for_fireballs(self):
        """Check for new fireballs in active watch windows."""
        active_windows = self._watch_manager.get_active_windows()
        if not active_windows:
            return

        # Fetch recent fireballs
        fireballs = []
        if self._cneos:
            cneos_fireballs = await self._cneos.fetch_fireballs(
                start_date=datetime.now(timezone.utc) - timedelta(days=1),
                end_date=datetime.now(timezone.utc)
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

    async def _check_for_neos(self):
        """Check for new notable NEO close approaches."""
        if not self._cad:
            return

        try:
            if self.config.neo_notable_only:
                approaches = await self._cad.fetch_notable_approaches(days_ahead=30)
            else:
                approaches = await self._cad.fetch_close_approaches(
                    dist_max_au=self.config.neo_dist_max_au,
                )
        except Exception as e:
            logger.error(f"NEO check error: {e}")
            return

        self._last_neo_check = datetime.now()

        for approach in approaches:
            neo_id = approach.approach_id
            if neo_id in self._known_neos:
                continue

            self._known_neos.add(neo_id)
            logger.info(
                f"NEO detected: {approach.designation} at "
                f"{approach.distance_lunar:.2f} LD ({approach.threat_level})"
            )

            # Generate alert
            prayer = generate_neo_prayer(
                designation=approach.designation,
                approach_date=approach.approach_date,
                distance_lunar=approach.distance_lunar,
                velocity_km_s=approach.velocity_km_s,
                diameter_min_m=approach.diameter_min_m,
                diameter_max_m=approach.diameter_max_m,
                size_category=approach.size_category,
                threat_level=approach.threat_level,
            )

            alert = NEOAlert(
                timestamp=datetime.now(timezone.utc),
                approach=approach,
                prayer=prayer,
                threat_level=approach.threat_level,
            )
            self._neo_alerts.append(alert)

            # Notify callback
            if self._neo_callback:
                try:
                    if asyncio.iscoroutinefunction(self._neo_callback):
                        await self._neo_callback(alert)
                    else:
                        self._neo_callback(alert)
                except Exception as e:
                    logger.error(f"NEO alert callback error: {e}")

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
            known_neos=len(self._known_neos),
            next_shower_name=next_shower.name if next_shower else None,
            next_shower_date=str(next_shower.peak_start) if next_shower else None,
        )

    async def get_neo_status(self) -> str:
        """
        Get current NEO monitoring status.

        Returns:
            NEO close approach report
        """
        if not self._cad:
            return "NEO monitoring is disabled."

        approaches = await self._cad.fetch_notable_approaches(days_ahead=14)

        if not approaches:
            return "No notable NEO close approaches in the next 14 days."

        lines = ["nightwatch-neo-status.", ""]
        for a in approaches[:10]:
            lines.append(
                f"  {a.designation}: {a.distance_lunar:.2f} LD "
                f"({a.size_category}) on {a.approach_date.strftime('%Y-%m-%d')} "
                f"[{a.threat_level}]"
            )

        lines.append("")
        lines.append(f"tracking: {len(self._known_neos)} objects")
        if self._last_neo_check:
            lines.append(f"last-neo-check: {self._last_neo_check.strftime('%Y-%m-%d %H:%M')}")
        lines.append("presa-sky.")

        return "\n".join(lines)

    async def get_close_approaches(self, days: int = 7) -> str:
        """
        Get upcoming NEO close approaches.

        Args:
            days: Number of days to look ahead

        Returns:
            Formatted close approach report
        """
        if not self._cad:
            return "NEO tracking is not enabled."

        approaches = await self._cad.fetch_close_approaches(
            end_date=datetime.now(timezone.utc) + timedelta(days=days),
            dist_max_au=self.config.neo_dist_max_au,
        )

        if not approaches:
            return f"No NEO close approaches within {self.config.neo_dist_max_au} AU in the next {days} days."

        lines = [f"NEO Close Approaches (next {days} days):"]
        lines.append("")

        for a in approaches[:10]:
            lines.append(f"  {a.designation}")
            lines.append(f"    Date: {a.approach_date.strftime('%Y-%m-%d %H:%M')} UTC")
            lines.append(f"    Distance: {a.distance_lunar:.2f} LD ({a.distance_km:,.0f} km)")
            lines.append(f"    Velocity: {a.velocity_km_s:.1f} km/s")
            if a.diameter_max_m:
                lines.append(f"    Size: ~{a.diameter_min_m:.0f}-{a.diameter_max_m:.0f}m ({a.size_category})")
            lines.append(f"    Threat: {a.threat_level}")
            lines.append("")

        if len(approaches) > 10:
            lines.append(f"  ... and {len(approaches) - 10} more")

        return "\n".join(lines)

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
            f"Radiant: {shower.radiant_constellation} ({shower.radiant_ra}\u00b0, {shower.radiant_dec}\u00b0)",
            f"Parent body: {shower.parent_body}",
        ]
        if shower.notes:
            lines.append(f"Notes: {shower.notes}")

        return "\n".join(lines)

    async def hourly_scan(self) -> str:
        """
        Perform a comprehensive hourly scan.

        Checks both fireball databases and NEO close approaches.
        Returns a combined status report.

        This is the primary entry point for scheduled hourly monitoring.
        """
        lines = ["nightwatch-hourly-scan."]
        lines.append(f"varek: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        lines.append("")

        # 1. Check fireballs
        fireball_count = 0
        if self._cneos:
            try:
                fireballs = await self._cneos.fetch_fireballs(
                    start_date=datetime.now(timezone.utc) - timedelta(hours=2),
                    end_date=datetime.now(timezone.utc)
                )
                fireball_count = len(fireballs)
                for fb in fireballs:
                    if fb.fireball_id not in self._known_fireballs:
                        self._known_fireballs.add(fb.fireball_id)
                        lines.append(f"new-fireball: {fb.coordinates_str}")
                        if fb.magnitude_estimate:
                            lines.append(f"  magnitude: {fb.magnitude_estimate:.0f}")
            except Exception as e:
                lines.append(f"cneos-error: {e}")
                logger.error(f"Hourly scan CNEOS error: {e}")

        lines.append(f"fireballs-checked: {fireball_count}")

        # 2. Check NEO close approaches
        if self._cad:
            try:
                await self._check_for_neos()
                lines.append(f"neo-tracked: {len(self._known_neos)}")

                # Report any very close ones
                if self._neo_alerts:
                    for alert in self._neo_alerts[-5:]:
                        a = alert.approach
                        if a.distance_lunar < 2:
                            lines.append(
                                f"close-neo: {a.designation} at "
                                f"{a.distance_lunar:.2f} LD"
                            )
            except Exception as e:
                lines.append(f"neo-error: {e}")
                logger.error(f"Hourly scan NEO error: {e}")

        # 3. Shower awareness
        active_showers = self._shower_calendar.get_active_showers()
        if active_showers:
            for s in active_showers:
                lines.append(f"active-shower: {s.name} (ZHR {s.zhr})")

        upcoming = self._shower_calendar.get_upcoming_showers(days=7)
        if upcoming:
            for s in upcoming:
                lines.append(f"upcoming-shower: {s.name} in {s.days_until_peak()} days")

        lines.append("")
        lines.append("scan-complete.")
        lines.append("presa-nightwatch.")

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
