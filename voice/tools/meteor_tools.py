"""
NIGHTWATCH Voice LLM Tools
Meteor Tracking Function Definitions

Voice commands for meteor and fireball tracking.
Integrates with the meteor_tracking service.
"""

from dataclasses import dataclass
from typing import List, Optional

# Import from telescope_tools to use same patterns
from .telescope_tools import Tool, ToolParameter, ToolCategory


# METEOR category now defined in ToolCategory enum (telescope_tools.py)


METEOR_TOOLS: List[Tool] = [
    # -------------------------------------------------------------------------
    # METEOR WATCH TOOLS
    # -------------------------------------------------------------------------
    Tool(
        name="watch_for_meteors",
        description="Set up a meteor watch window. Accepts natural language like "
                    "'watch for the Perseids next week' or 'keep an eye on the sky tonight'. "
                    "NIGHTWATCH will monitor fireball databases and alert when events are detected.",
        category=ToolCategory.METEOR,
        parameters=[
            ToolParameter(
                name="request",
                type="string",
                description="Natural language watch request (e.g., 'Perseids next week', "
                           "'tonight from Astoria', 'Quadrantids January 3-4')"
            )
        ]
    ),

    Tool(
        name="get_meteor_status",
        description="Get the current status of meteor tracking. Shows active watch windows, "
                    "recent detections, and next major meteor shower.",
        category=ToolCategory.METEOR,
        parameters=[]
    ),

    Tool(
        name="get_meteor_shower_info",
        description="Get information about meteor showers. Without a name, shows upcoming showers. "
                    "With a name, shows detailed information about that specific shower.",
        category=ToolCategory.EPHEMERIS,
        parameters=[
            ToolParameter(
                name="shower_name",
                type="string",
                description="Name of meteor shower (e.g., 'Perseids', 'Geminids'). "
                           "Optional - leave blank for upcoming showers.",
                required=False
            )
        ]
    ),

    Tool(
        name="check_for_fireballs",
        description="Manually trigger a check for new fireballs. Queries NASA CNEOS and "
                    "American Meteor Society databases for recent events visible from "
                    "the current watch location.",
        category=ToolCategory.METEOR,
        parameters=[]
    ),

    Tool(
        name="get_active_watch_windows",
        description="List all currently active meteor watch windows with their locations, "
                    "time ranges, and associated meteor showers.",
        category=ToolCategory.METEOR,
        parameters=[]
    ),

    # -------------------------------------------------------------------------
    # NEO TRACKING TOOLS
    # -------------------------------------------------------------------------
    Tool(
        name="check_neo_approaches",
        description="Check for near-Earth object (asteroid) close approaches. Shows upcoming "
                    "asteroids passing near Earth with distance, size, and threat assessment. "
                    "Data from NASA JPL CNEOS Close Approach Database.",
        category=ToolCategory.METEOR,
        parameters=[
            ToolParameter(
                name="days",
                type="integer",
                description="Number of days to look ahead (default: 7, max: 60)",
                required=False
            )
        ]
    ),

    Tool(
        name="get_neo_today",
        description="Get asteroids making close approaches to Earth today. "
                    "Shows designation, miss distance in lunar distances, velocity, and size.",
        category=ToolCategory.METEOR,
        parameters=[]
    ),

    # -------------------------------------------------------------------------
    # SPACE WEATHER TOOLS
    # -------------------------------------------------------------------------
    Tool(
        name="get_space_weather",
        description="Get current space weather conditions including geomagnetic storm level, "
                    "solar wind data, Kp index, and aurora visibility. Reports impact on "
                    "telescope tracking accuracy. Data from NOAA SWPC.",
        category=ToolCategory.SAFETY,
        parameters=[]
    ),

    Tool(
        name="check_aurora",
        description="Check if aurora (northern lights) might be visible from the observatory. "
                    "Based on current geomagnetic activity and site latitude.",
        category=ToolCategory.METEOR,
        parameters=[]
    ),

    # -------------------------------------------------------------------------
    # HOURLY SCAN TOOLS
    # -------------------------------------------------------------------------
    Tool(
        name="run_sky_scan",
        description="Run a complete hourly sky scan. Sweeps from home base through expanding "
                    "Hopi circles checking fireballs, NEO approaches, space weather, and "
                    "meteor showers. Returns organized report by distance from home.",
        category=ToolCategory.METEOR,
        parameters=[]
    ),
]


def get_all_meteor_tools() -> List[Tool]:
    """Get all meteor tracking tools for registration with voice pipeline."""
    return METEOR_TOOLS


def get_meteor_tool_schemas() -> List[dict]:
    """Get OpenAI-format schemas for all meteor tools."""
    return [tool.to_openai_format() for tool in METEOR_TOOLS]


# =============================================================================
# TOOL HANDLER IMPLEMENTATIONS
# =============================================================================

class MeteorToolHandler:
    """
    Handler for meteor tracking voice commands.

    Connects voice tools to the MeteorTrackingService,
    NEO tracking, space weather, and hourly scan systems.
    """

    def __init__(self, meteor_service, site_latitude: float = 38.9,
                 site_longitude: float = -117.4, site_name: str = "Nevada"):
        """
        Initialize handler with meteor service.

        Args:
            meteor_service: Instance of MeteorTrackingService
            site_latitude: Observatory latitude for space weather
            site_longitude: Observatory longitude for scan origin
            site_name: Observatory name
        """
        self.service = meteor_service
        self.site_latitude = site_latitude
        self.site_longitude = site_longitude
        self.site_name = site_name

    async def handle_tool_call(self, tool_name: str, arguments: dict) -> str:
        """
        Handle a tool call from the voice pipeline.

        Args:
            tool_name: Name of the tool being called
            arguments: Tool arguments from LLM

        Returns:
            Response string for TTS
        """
        if tool_name == "watch_for_meteors":
            return await self._watch_for_meteors(arguments)
        elif tool_name == "get_meteor_status":
            return await self._get_meteor_status()
        elif tool_name == "get_meteor_shower_info":
            return await self._get_meteor_shower_info(arguments)
        elif tool_name == "check_for_fireballs":
            return await self._check_for_fireballs()
        elif tool_name == "get_active_watch_windows":
            return await self._get_active_watch_windows()
        elif tool_name == "check_neo_approaches":
            return await self._check_neo_approaches(arguments)
        elif tool_name == "get_neo_today":
            return await self._get_neo_today()
        elif tool_name == "get_space_weather":
            return await self._get_space_weather()
        elif tool_name == "check_aurora":
            return await self._check_aurora()
        elif tool_name == "run_sky_scan":
            return await self._run_sky_scan()
        else:
            return f"Unknown meteor tool: {tool_name}"

    async def _watch_for_meteors(self, arguments: dict) -> str:
        """Handle watch_for_meteors tool."""
        request = arguments.get("request", "")
        if not request:
            return "Please specify what to watch for. For example, 'watch for the Perseids next week'."

        result = await self.service.add_watch(request)

        # Convert prayer to spoken response
        # Parse out key info for voice
        lines = result.split('\n')
        window_line = lines[0] if lines else ""

        # Find shower and time info
        shower_info = ""
        time_info = ""
        for line in lines:
            if "shower-name:" in line:
                shower_info = line.split(":")[1].strip()
            if "watch-window:" in line:
                time_info = line.split(":")[1].strip()

        if shower_info:
            return f"Watch window created for {shower_info}. I'll monitor for fireballs and alert you when events are detected."
        elif time_info:
            return f"Watch window created for {time_info}. Meteor tracking is now active."
        else:
            return "Watch window created. Meteor tracking is now active."

    async def _get_meteor_status(self) -> str:
        """Handle get_meteor_status tool."""
        status = await self.service.get_status()

        # Parse status for voice
        active = 0
        known = 0
        next_shower = None

        for line in status.split('\n'):
            if "watch-windows-active:" in line:
                val = line.split(":")[1].strip()
                if val != "ne":
                    active = int(val)
            if "fireballs-known:" in line:
                known = int(line.split(":")[1].strip())
            if "next-major-shower:" in line:
                next_shower = line.split(":")[1].strip()

        parts = []
        if active > 0:
            parts.append(f"{active} active watch window{'s' if active != 1 else ''}")
        else:
            parts.append("No active watch windows")

        parts.append(f"{known} fireballs tracked")

        if next_shower:
            parts.append(f"Next major shower: {next_shower}")

        return ". ".join(parts) + "."

    async def _get_meteor_shower_info(self, arguments: dict) -> str:
        """Handle get_meteor_shower_info tool."""
        shower_name = arguments.get("shower_name")
        info = await self.service.get_shower_info(shower_name)

        # Format for voice
        if "not found" in info.lower():
            return info

        # Parse first few lines for voice
        lines = info.split('\n')
        if shower_name and len(lines) > 2:
            # Specific shower
            name = lines[0].replace("Meteor Shower: ", "")
            peak = lines[1].replace("Peak: ", "")
            zhr = lines[2].replace("ZHR: ", "")
            return f"{name} peaks on {peak} with up to {zhr}."
        else:
            # Upcoming showers - summarize first 2
            response_parts = []
            for line in lines:
                if line.strip().startswith("ZHR:"):
                    continue
                if ":" in line and not line.startswith(" "):
                    response_parts.append(line.strip())
                if len(response_parts) >= 3:
                    break
            return " ".join(response_parts[:3])

    async def _check_for_fireballs(self) -> str:
        """Handle check_for_fireballs tool."""
        result = await self.service.check_now()
        return result

    async def _get_active_watch_windows(self) -> str:
        """Handle get_active_watch_windows tool."""
        windows = self.service.get_active_windows()

        if not windows:
            return "No active watch windows. Say 'watch for meteors tonight' to create one."

        if len(windows) == 1:
            w = windows[0]
            response = f"One active watch window: {w.location_name}"
            if w.shower_name:
                response += f" for {w.shower_name}"
            response += f" until {w.end_time.strftime('%I:%M %p')}."
            return response

        return f"{len(windows)} active watch windows covering {windows[0].location_name} and other locations."

    async def _check_neo_approaches(self, arguments: dict) -> str:
        """Handle check_neo_approaches tool."""
        from services.meteor_tracking.neo_client import CNEOSCloseApproachClient

        days = min(int(arguments.get("days", 7)), 60)
        client = CNEOSCloseApproachClient()
        try:
            approaches = await client.fetch_close_approaches(
                date_max=__import__('datetime').datetime.utcnow()
                + __import__('datetime').timedelta(days=days),
                dist_max="0.1",
            )
        finally:
            await client.close()

        if not approaches:
            return f"No asteroid close approaches in the next {days} days."

        parts = [f"{len(approaches)} asteroid{'s' if len(approaches) != 1 else ''} approaching in the next {days} days."]
        for neo in approaches[:3]:
            parts.append(
                f"{neo.designation}: {neo.distance_str}, "
                f"{neo.diameter_str}, {neo.threat_level.lower()}."
            )

        return " ".join(parts)

    async def _get_neo_today(self) -> str:
        """Handle get_neo_today tool."""
        from services.meteor_tracking.neo_client import fetch_today_approaches

        approaches = await fetch_today_approaches()

        if not approaches:
            return "No asteroid close approaches today."

        parts = [f"{len(approaches)} asteroid{'s' if len(approaches) != 1 else ''} passing Earth today."]
        for neo in approaches[:3]:
            parts.append(
                f"{neo.designation} at {neo.distance_str}, "
                f"moving {neo.velocity_km_s:.0f} kilometers per second."
            )

        return " ".join(parts)

    async def _get_space_weather(self) -> str:
        """Handle get_space_weather tool."""
        from services.meteor_tracking.space_weather import get_space_weather_summary

        summary = await get_space_weather_summary(
            site_latitude=self.site_latitude
        )

        parts = []
        if summary.current_kp:
            parts.append(
                f"Current geomagnetic conditions: {summary.geomagnetic_level.label}, "
                f"Kp index {summary.current_kp.kp:.0f}."
            )

        if summary.solar_wind:
            parts.append(
                f"Solar wind at {summary.solar_wind.speed_km_s:.0f} "
                f"kilometers per second."
            )

        parts.append(f"Observation impact: {summary.observation_impact}")

        if summary.aurora_possible_at_site:
            parts.append(
                "Aurora may be visible from the observatory tonight."
            )

        if summary.alerts:
            parts.append(f"Active alerts: {summary.alerts[0]}")

        return " ".join(parts)

    async def _check_aurora(self) -> str:
        """Handle check_aurora tool."""
        from services.meteor_tracking.space_weather import get_space_weather_summary

        summary = await get_space_weather_summary(
            site_latitude=self.site_latitude
        )

        if summary.aurora_possible_at_site:
            return (
                f"Aurora is possible at our latitude of {self.site_latitude:.0f} degrees north. "
                f"Current Kp index is {summary.current_kp.kp:.0f}, "
                f"which is {summary.geomagnetic_level.label}. "
                f"Look north for green or red glows near the horizon."
            )

        if summary.current_kp:
            needed_kp = 9 - max(0, (self.site_latitude - 40) / 5)
            return (
                f"Aurora is not expected at our latitude. "
                f"Current Kp is {summary.current_kp.kp:.0f}, "
                f"would need approximately Kp {needed_kp:.0f} or higher "
                f"for visibility at {self.site_latitude:.0f} degrees north."
            )

        return "Unable to check aurora conditions. Space weather data unavailable."

    async def _run_sky_scan(self) -> str:
        """Handle run_sky_scan tool."""
        from services.meteor_tracking.hourly_scan import run_hourly_scan

        report = await run_hourly_scan(
            home_lat=self.site_latitude,
            home_lon=self.site_longitude,
            home_name=self.site_name,
        )

        return report.to_summary()
