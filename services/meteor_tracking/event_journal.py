"""
NIGHTWATCH Event Journal
Persistent log of scan cycles, fireball detections, and Hopi circle searches.

Records what nightwatch sees, when it sees it, and where it looked.
The journal is the memory that survives restart.
"""

import json
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Tuple

from .lexicon_prayers import LexiconFormatter

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


class JournalEntryType(Enum):
    """Types of journal entries."""
    SCAN_CYCLE = "scan_cycle"
    FIREBALL_DETECTED = "fireball_detected"
    HOPI_CIRCLE_SCAN = "hopi_circle_scan"
    WATCH_STARTED = "watch_started"
    WATCH_ENDED = "watch_ended"


@dataclass
class FireballRecord:
    """
    Persistent record of a detected fireball event.
    Full data — not just an ID.
    """
    fireball_id: str
    date: datetime
    latitude: Optional[float]
    longitude: Optional[float]
    altitude_km: Optional[float]
    velocity_km_s: Optional[float]
    magnitude_estimate: Optional[float]
    total_radiated_energy_j: Optional[float]
    impact_energy_kt: Optional[float]
    coordinates_str: str
    source: str  # "cneos" or "ams"
    recorded_at: datetime = field(default_factory=datetime.now)

    @classmethod
    def from_fireball(cls, fireball, source: str = "cneos") -> 'FireballRecord':
        """
        Create a FireballRecord from a Fireball or AMSFireball object.

        Accepts any object with the standard fireball attributes.
        """
        return cls(
            fireball_id=fireball.fireball_id,
            date=fireball.date,
            latitude=getattr(fireball, 'latitude', None),
            longitude=getattr(fireball, 'longitude', None),
            altitude_km=getattr(fireball, 'altitude_km', None),
            velocity_km_s=getattr(fireball, 'velocity_km_s', None),
            magnitude_estimate=getattr(fireball, 'magnitude_estimate', None),
            total_radiated_energy_j=getattr(fireball, 'total_radiated_energy_j', None),
            impact_energy_kt=getattr(fireball, 'calculated_total_impact_energy_kt', None),
            coordinates_str=fireball.coordinates_str,
            source=source,
        )

    def to_dict(self) -> dict:
        return {
            'fireball_id': self.fireball_id,
            'date': self.date.isoformat(),
            'latitude': self.latitude,
            'longitude': self.longitude,
            'altitude_km': self.altitude_km,
            'velocity_km_s': self.velocity_km_s,
            'magnitude_estimate': self.magnitude_estimate,
            'total_radiated_energy_j': self.total_radiated_energy_j,
            'impact_energy_kt': self.impact_energy_kt,
            'coordinates_str': self.coordinates_str,
            'source': self.source,
            'recorded_at': self.recorded_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'FireballRecord':
        return cls(
            fireball_id=data['fireball_id'],
            date=datetime.fromisoformat(data['date']),
            latitude=data.get('latitude'),
            longitude=data.get('longitude'),
            altitude_km=data.get('altitude_km'),
            velocity_km_s=data.get('velocity_km_s'),
            magnitude_estimate=data.get('magnitude_estimate'),
            total_radiated_energy_j=data.get('total_radiated_energy_j'),
            impact_energy_kt=data.get('impact_energy_kt'),
            coordinates_str=data.get('coordinates_str', 'coordinates-unknown'),
            source=data.get('source', 'unknown'),
            recorded_at=datetime.fromisoformat(data['recorded_at']) if data.get('recorded_at') else datetime.now(),
        )


@dataclass
class HopiCircleScanRecord:
    """Record of a single Hopi circle scan."""
    circle_priority: int
    circle_radius_miles: float
    center_lat: float
    center_lon: float
    scanned_at: datetime
    events_found: List[str] = field(default_factory=list)  # fireball_ids
    status: str = "scanned"  # scanned, pending, skipped

    def to_dict(self) -> dict:
        return {
            'circle_priority': self.circle_priority,
            'circle_radius_miles': self.circle_radius_miles,
            'center_lat': self.center_lat,
            'center_lon': self.center_lon,
            'scanned_at': self.scanned_at.isoformat(),
            'events_found': self.events_found,
            'status': self.status,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'HopiCircleScanRecord':
        return cls(
            circle_priority=data['circle_priority'],
            circle_radius_miles=data['circle_radius_miles'],
            center_lat=data['center_lat'],
            center_lon=data['center_lon'],
            scanned_at=datetime.fromisoformat(data['scanned_at']),
            events_found=data.get('events_found', []),
            status=data.get('status', 'scanned'),
        )


@dataclass
class ScanCycleEntry:
    """A single journal entry recording one scan cycle or event."""
    entry_id: str
    entry_type: JournalEntryType
    timestamp: datetime
    location_name: str
    latitude: float
    longitude: float
    watch_window_id: Optional[str] = None
    fireballs_checked: int = 0
    fireballs_detected: List[FireballRecord] = field(default_factory=list)
    hopi_circle_scans: List[HopiCircleScanRecord] = field(default_factory=list)
    duration_seconds: float = 0.0
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            'entry_id': self.entry_id,
            'entry_type': self.entry_type.value,
            'timestamp': self.timestamp.isoformat(),
            'location_name': self.location_name,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'watch_window_id': self.watch_window_id,
            'fireballs_checked': self.fireballs_checked,
            'fireballs_detected': [f.to_dict() for f in self.fireballs_detected],
            'hopi_circle_scans': [h.to_dict() for h in self.hopi_circle_scans],
            'duration_seconds': self.duration_seconds,
            'notes': self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'ScanCycleEntry':
        return cls(
            entry_id=data['entry_id'],
            entry_type=JournalEntryType(data['entry_type']),
            timestamp=datetime.fromisoformat(data['timestamp']),
            location_name=data['location_name'],
            latitude=data['latitude'],
            longitude=data['longitude'],
            watch_window_id=data.get('watch_window_id'),
            fireballs_checked=data.get('fireballs_checked', 0),
            fireballs_detected=[FireballRecord.from_dict(f) for f in data.get('fireballs_detected', [])],
            hopi_circle_scans=[HopiCircleScanRecord.from_dict(h) for h in data.get('hopi_circle_scans', [])],
            duration_seconds=data.get('duration_seconds', 0.0),
            notes=data.get('notes', []),
        )

    def to_lexicon(self) -> str:
        """Render this journal entry in Lexicon format."""
        fmt = LexiconFormatter()
        lines = []

        lines.append("nightwatch-journal.")
        lines.append(f"varek: {self.timestamp.strftime('%Y-%m-%d %H:%M')}")
        lines.append(f"entry-type: {self.entry_type.value.replace('_', '-')}")

        coords = fmt.format_coordinates(self.latitude, self.longitude)
        lines.append(f"location-wit: {self.location_name} ({coords})")

        if self.watch_window_id:
            lines.append(f"watch-window: {self.watch_window_id}")

        if self.entry_type == JournalEntryType.SCAN_CYCLE:
            lines.append(f"fireballs-checked: {self.fireballs_checked}")
            lines.append(f"fireballs-found: {len(self.fireballs_detected)}")

            for fb in self.fireballs_detected:
                mag_str = f" magnitude {fb.magnitude_estimate:.0f}" if fb.magnitude_estimate else ""
                lines.append(f"  luminara-flash: {fb.coordinates_str}{mag_str}")

            if self.hopi_circle_scans:
                circle_strs = []
                for hc in self.hopi_circle_scans:
                    found = f" ({len(hc.events_found)} found)" if hc.events_found else ""
                    circle_strs.append(f"circle-{hc.circle_priority} ({hc.circle_radius_miles:.0f}mi) {hc.status}{found}")
                lines.append(f"hopi-circles: {', '.join(circle_strs)}")

        elif self.entry_type == JournalEntryType.FIREBALL_DETECTED:
            if self.fireballs_detected:
                fb = self.fireballs_detected[0]
                lines.append(f"luminara-flash: {fb.coordinates_str}")
                if fb.magnitude_estimate:
                    desc = fmt.magnitude_description(fb.magnitude_estimate)
                    lines.append(f"magnitude: {fb.magnitude_estimate:.0f} ({desc})")
                if fb.velocity_km_s:
                    lines.append(f"velocity: {fb.velocity_km_s:.1f} km/s")
                lines.append(f"source: {fb.source}")

        if self.duration_seconds > 0:
            lines.append(f"scan-duration: {self.duration_seconds:.1f}s")

        for note in self.notes:
            lines.append(f"note: {note}")

        lines.append("")
        lines.append("velmu-sky-journal.")

        return "\n".join(lines)


class EventJournal:
    """
    Persistent event journal for NIGHTWATCH meteor tracking.

    Records scan cycles, fireball detections, and Hopi circle searches.
    Survives restarts via JSON persistence.
    """

    def __init__(
        self,
        journal_file: Optional[str] = None,
        max_entries: int = 10000
    ):
        self.journal_file = journal_file
        self.max_entries = max_entries

        self._entries: List[ScanCycleEntry] = []
        self._fireball_index: Dict[str, FireballRecord] = {}

        if journal_file:
            self._load()

    def _load(self):
        """Load journal from file."""
        if not self.journal_file or not Path(self.journal_file).exists():
            return

        try:
            with open(self.journal_file, 'r') as f:
                data = json.load(f)

            for entry_data in data.get('entries', []):
                self._entries.append(ScanCycleEntry.from_dict(entry_data))

            for fb_id, fb_data in data.get('fireball_index', {}).items():
                self._fireball_index[fb_id] = FireballRecord.from_dict(fb_data)

            logger.info(f"Journal loaded: {len(self._entries)} entries, {len(self._fireball_index)} fireballs")
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            logger.warning(f"Could not load journal: {e}")

    def save(self):
        """Save journal to file."""
        if not self.journal_file:
            return

        # Prune to max_entries (keep newest)
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[-self.max_entries:]

        data = {
            'version': 1,
            'last_updated': datetime.now().isoformat(),
            'entries': [e.to_dict() for e in self._entries],
            'fireball_index': {
                fb_id: fb.to_dict()
                for fb_id, fb in self._fireball_index.items()
            },
        }

        try:
            Path(self.journal_file).parent.mkdir(parents=True, exist_ok=True)
            with open(self.journal_file, 'w') as f:
                json.dump(data, f, indent=2)
        except OSError as e:
            logger.error(f"Could not save journal: {e}")

    # =========================================================================
    # Recording methods (write API)
    # =========================================================================

    def record_scan_cycle(
        self,
        location_name: str,
        latitude: float,
        longitude: float,
        fireballs_checked: int = 0,
        fireballs_detected: Optional[List[FireballRecord]] = None,
        hopi_circle_scans: Optional[List[HopiCircleScanRecord]] = None,
        watch_window_id: Optional[str] = None,
        duration_seconds: float = 0.0,
        notes: Optional[List[str]] = None,
    ) -> ScanCycleEntry:
        """Record a completed scan cycle."""
        entry = ScanCycleEntry(
            entry_id=datetime.now().strftime("%Y%m%d%H%M%S%f"),
            entry_type=JournalEntryType.SCAN_CYCLE,
            timestamp=datetime.now(),
            location_name=location_name,
            latitude=latitude,
            longitude=longitude,
            watch_window_id=watch_window_id,
            fireballs_checked=fireballs_checked,
            fireballs_detected=fireballs_detected or [],
            hopi_circle_scans=hopi_circle_scans or [],
            duration_seconds=duration_seconds,
            notes=notes or [],
        )

        self._entries.append(entry)
        self.save()

        logger.debug(f"Scan cycle recorded: {entry.entry_id}, {fireballs_checked} checked, {len(entry.fireballs_detected)} detected")
        return entry

    def record_fireball(
        self,
        fireball,
        source: str = "cneos",
        watch_window_id: Optional[str] = None,
        location_name: str = "Unknown",
        latitude: float = 0.0,
        longitude: float = 0.0,
    ) -> FireballRecord:
        """
        Record a fireball detection with full data.

        Args:
            fireball: A Fireball or AMSFireball object
            source: Data source identifier
            watch_window_id: Associated watch window
            location_name: Observer location name
            latitude: Observer latitude
            longitude: Observer longitude

        Returns:
            The created FireballRecord
        """
        record = FireballRecord.from_fireball(fireball, source=source)
        self._fireball_index[record.fireball_id] = record

        entry = ScanCycleEntry(
            entry_id=datetime.now().strftime("%Y%m%d%H%M%S%f"),
            entry_type=JournalEntryType.FIREBALL_DETECTED,
            timestamp=datetime.now(),
            location_name=location_name,
            latitude=latitude,
            longitude=longitude,
            watch_window_id=watch_window_id,
            fireballs_detected=[record],
        )

        self._entries.append(entry)
        self.save()

        logger.info(f"Fireball recorded: {record.fireball_id} from {source}")
        return record

    def record_hopi_scan(
        self,
        search_pattern,
        circle_results: Optional[List[Tuple[int, List[str]]]] = None,
        location_name: str = "Unknown",
        watch_window_id: Optional[str] = None,
    ) -> List[HopiCircleScanRecord]:
        """
        Record Hopi circle scan results.

        Args:
            search_pattern: A SearchPattern object
            circle_results: List of (circle_priority, [fireball_ids]) tuples
            location_name: Location name
            watch_window_id: Associated watch window

        Returns:
            List of HopiCircleScanRecord objects
        """
        now = datetime.now()
        results_map = dict(circle_results) if circle_results else {}

        hopi_records = []
        for circle in search_pattern.circles:
            found = results_map.get(circle.priority, [])
            record = HopiCircleScanRecord(
                circle_priority=circle.priority,
                circle_radius_miles=circle.radius_miles,
                center_lat=circle.center_lat,
                center_lon=circle.center_lon,
                scanned_at=now,
                events_found=found,
                status="scanned",
            )
            hopi_records.append(record)

        entry = ScanCycleEntry(
            entry_id=now.strftime("%Y%m%d%H%M%S%f"),
            entry_type=JournalEntryType.HOPI_CIRCLE_SCAN,
            timestamp=now,
            location_name=location_name,
            latitude=search_pattern.center_lat,
            longitude=search_pattern.center_lon,
            watch_window_id=watch_window_id,
            hopi_circle_scans=hopi_records,
        )

        self._entries.append(entry)
        self.save()

        logger.info(f"Hopi scan recorded: {len(hopi_records)} circles at {search_pattern.center_lat:.1f}, {search_pattern.center_lon:.1f}")
        return hopi_records

    def record_watch_event(
        self,
        watch_window,
        event_type: JournalEntryType,
    ) -> ScanCycleEntry:
        """Record a watch window start or end event."""
        entry = ScanCycleEntry(
            entry_id=datetime.now().strftime("%Y%m%d%H%M%S%f"),
            entry_type=event_type,
            timestamp=datetime.now(),
            location_name=watch_window.location_name,
            latitude=watch_window.latitude,
            longitude=watch_window.longitude,
            watch_window_id=watch_window.id,
            notes=[f"Watch window {event_type.value.replace('watch_', '')}"],
        )

        self._entries.append(entry)
        self.save()

        logger.info(f"Watch event recorded: {event_type.value} for {watch_window.id}")
        return entry

    # =========================================================================
    # Query methods (read API)
    # =========================================================================

    def get_entries(
        self,
        entry_type: Optional[JournalEntryType] = None,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        limit: int = 100,
    ) -> List[ScanCycleEntry]:
        """Retrieve journal entries with optional filters."""
        results = self._entries

        if entry_type:
            results = [e for e in results if e.entry_type == entry_type]
        if start:
            results = [e for e in results if e.timestamp >= start]
        if end:
            results = [e for e in results if e.timestamp <= end]

        return results[-limit:]

    def get_fireball(self, fireball_id: str) -> Optional[FireballRecord]:
        """Look up a fireball by ID."""
        return self._fireball_index.get(fireball_id)

    def get_known_fireball_ids(self) -> set:
        """Get set of all known fireball IDs. Replaces in-memory set."""
        return set(self._fireball_index.keys())

    def get_fireballs(
        self,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        min_magnitude: Optional[float] = None,
    ) -> List[FireballRecord]:
        """Get fireballs with optional filters."""
        results = list(self._fireball_index.values())

        if start:
            results = [f for f in results if f.date >= start]
        if end:
            results = [f for f in results if f.date <= end]
        if min_magnitude is not None:
            results = [f for f in results if f.magnitude_estimate is not None and f.magnitude_estimate <= min_magnitude]

        return sorted(results, key=lambda f: f.date, reverse=True)

    def get_hopi_scan_history(
        self,
        center: Optional[Tuple[float, float]] = None,
        radius_tolerance_miles: float = 1.0,
    ) -> List[HopiCircleScanRecord]:
        """Get all Hopi circle scan records, optionally filtered by center."""
        records = []
        for entry in self._entries:
            for hc in entry.hopi_circle_scans:
                if center is None:
                    records.append(hc)
                else:
                    dlat = abs(hc.center_lat - center[0])
                    dlon = abs(hc.center_lon - center[1])
                    if dlat < 0.1 and dlon < 0.1:
                        records.append(hc)
        return records

    def get_journal_as_lexicon(self, limit: int = 20) -> str:
        """Render recent journal entries in Lexicon format."""
        recent = self._entries[-limit:]
        parts = [entry.to_lexicon() for entry in recent]
        return "\n\n".join(parts)

    def get_statistics(self) -> dict:
        """Get summary statistics."""
        entry_counts = {}
        for entry in self._entries:
            key = entry.entry_type.value
            entry_counts[key] = entry_counts.get(key, 0) + 1

        fireball_sources = {}
        for fb in self._fireball_index.values():
            fireball_sources[fb.source] = fireball_sources.get(fb.source, 0) + 1

        oldest = self._entries[0].timestamp if self._entries else None
        newest = self._entries[-1].timestamp if self._entries else None

        return {
            'total_entries': len(self._entries),
            'total_fireballs': len(self._fireball_index),
            'entry_counts': entry_counts,
            'fireball_sources': fireball_sources,
            'oldest_entry': oldest.isoformat() if oldest else None,
            'newest_entry': newest.isoformat() if newest else None,
        }
