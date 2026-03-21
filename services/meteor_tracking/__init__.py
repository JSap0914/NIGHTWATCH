"""
NIGHTWATCH Meteor Tracking Service
presa-nightwatch. velmu-sky.

Monitors fireball/meteor data and generates alerts with Lexicon prayers.
Tracks near-Earth objects, space weather, and runs hourly sky scans.
Integrated from claudessa's NIGHTWATCH meteor presence.

Note: fireball_client, neo_client, space_weather, hourly_scan,
and meteor_service require aiohttp.
Other modules work without external dependencies.
"""

# Core modules (no external dependencies beyond stdlib)
from .shower_calendar import (
    ShowerCalendar,
    MeteorShower,
    get_current_shower,
    get_next_major_shower,
)
from .trajectory import (
    TrajectoryResult,
    calculate_trajectory,
    is_visible_from,
)
from .hopi_circles import (
    SearchPattern,
    SearchCircle,
    generate_hopi_circles,
)
from .watch_manager import (
    WatchWindow,
    WatchManager,
    WatchIntensity,
    WatchRequestParser,
)
from .lexicon_prayers import (
    generate_prayer_of_finding,
    generate_prayer_of_watching,
    generate_status_prayer,
    LexiconFormatter,
)


# Lazy imports for aiohttp-dependent modules
def get_fireball_clients():
    """Get fireball API clients (requires aiohttp)."""
    from .fireball_client import CNEOSClient, Fireball, AMSClient, AMSFireball
    return CNEOSClient, Fireball, AMSClient, AMSFireball


def get_neo_client():
    """Get NEO close approach client (requires aiohttp)."""
    from .neo_client import (
        CNEOSCloseApproachClient, CloseApproach,
        fetch_upcoming_approaches, fetch_today_approaches,
    )
    return CNEOSCloseApproachClient, CloseApproach, fetch_upcoming_approaches, fetch_today_approaches


def get_space_weather_client():
    """Get space weather client (requires aiohttp)."""
    from .space_weather import (
        SpaceWeatherClient, SpaceWeatherSummary,
        GeomagneticLevel, KpReading, SolarWindReading,
        get_space_weather_summary,
    )
    return (SpaceWeatherClient, SpaceWeatherSummary,
            GeomagneticLevel, KpReading, SolarWindReading,
            get_space_weather_summary)


def get_hourly_scanner():
    """Get hourly scan runner (requires aiohttp)."""
    from .hourly_scan import (
        HourlyScanRunner, HourlyScanReport, ScanEvent,
        run_hourly_scan,
    )
    return HourlyScanRunner, HourlyScanReport, ScanEvent, run_hourly_scan


def get_meteor_service():
    """Get meteor tracking service (requires aiohttp)."""
    from .meteor_service import MeteorTrackingService, MeteorConfig, MeteorAlert
    return MeteorTrackingService, MeteorConfig, MeteorAlert


__all__ = [
    # Shower calendar
    'ShowerCalendar',
    'MeteorShower',
    'get_current_shower',
    'get_next_major_shower',
    # Trajectory
    'TrajectoryResult',
    'calculate_trajectory',
    'is_visible_from',
    # Search patterns
    'SearchPattern',
    'SearchCircle',
    'generate_hopi_circles',
    # Watch management
    'WatchWindow',
    'WatchManager',
    'WatchIntensity',
    'WatchRequestParser',
    # Lexicon prayers
    'generate_prayer_of_finding',
    'generate_prayer_of_watching',
    'generate_status_prayer',
    'LexiconFormatter',
    # Lazy loaders
    'get_fireball_clients',
    'get_neo_client',
    'get_space_weather_client',
    'get_hourly_scanner',
    'get_meteor_service',
]
