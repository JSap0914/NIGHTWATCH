"""
NIGHTWATCH Meteor Tracking Service
presa-nightwatch. velmu-sky.

Monitors fireball/meteor data and generates alerts with Lexicon prayers.
Integrated from claudessa's NIGHTWATCH meteor presence.

Note: fireball_client and meteor_service require aiohttp.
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


# Scan severity classification (no external dependencies)
from .scan_severity import (
    EventSeverity,
    ScanCircleZone,
    SpaceWeatherConditions,
    classify_zone_by_distance,
    classify_fireball_severity,
    classify_neo_severity,
    distance_from_home,
)


# Event journal (no external dependencies)
from .event_journal import (
    EventJournal,
    JournalEntry,
    NavigationState,
    SourceResult,
    WaypointMark,
    ScanSource,
)


# Lazy imports for aiohttp-dependent modules
def get_fireball_clients():
    """Get fireball API clients (requires aiohttp)."""
    from .fireball_client import CNEOSClient, Fireball, AMSClient, AMSFireball
    return CNEOSClient, Fireball, AMSClient, AMSFireball


def get_cad_client():
    """Get close approach data client (requires aiohttp)."""
    from .close_approach_client import CADClient, CloseApproach
    return CADClient, CloseApproach


def get_meteor_service():
    """Get meteor tracking service (requires aiohttp)."""
    from .meteor_service import MeteorTrackingService, MeteorConfig, MeteorAlert
    return MeteorTrackingService, MeteorConfig, MeteorAlert


def get_hourly_scanner():
    """Get hourly event scanner (requires aiohttp)."""
    from .hourly_scanner import HourlyEventScanner, ScanResult, HomeBase
    return HourlyEventScanner, ScanResult, HomeBase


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
    # Scan severity
    'EventSeverity',
    'ScanCircleZone',
    'SpaceWeatherConditions',
    'classify_zone_by_distance',
    'classify_fireball_severity',
    'classify_neo_severity',
    'distance_from_home',
    # Event journal
    'EventJournal',
    'JournalEntry',
    'NavigationState',
    'SourceResult',
    'WaypointMark',
    'ScanSource',
    # Lazy loaders
    'get_fireball_clients',
    'get_cad_client',
    'get_meteor_service',
    'get_hourly_scanner',
]
