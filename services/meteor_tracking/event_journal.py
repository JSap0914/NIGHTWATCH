"""
NIGHTWATCH Event Journal
Persistent history of fireball detections and scan events.

Every luminara-flash witnessed, every scan completed — recorded.
presa-nightwatch. velmu-record.
"""

import json
import logging
import sqlite3
import threading
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Any

logger = logging.getLogger("NIGHTWATCH.MeteorTracking")


@dataclass
class JournalEntry:
    """A single event journal entry."""
    entry_id: str
    entry_type: str  # 'fireball', 'scan', 'shower_alert', 'debris_search'
    timestamp: datetime
    latitude: Optional[float]
    longitude: Optional[float]
    magnitude: Optional[float]
    velocity_km_s: Optional[float]
    altitude_km: Optional[float]
    energy_kt: Optional[float]
    entry_direction: Optional[str]
    travel_direction: Optional[str]
    entry_angle_deg: Optional[float]
    source: str  # 'cneos', 'ams', 'manual', 'scan'
    watch_window_id: Optional[str]
    debris_likely: bool
    search_pattern_generated: bool
    prayer_generated: bool
    distance_from_home_mi: Optional[float]
    visible_from_home: Optional[bool]
    raw_data: Optional[str]  # JSON blob of original API data
    notes: Optional[str]

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        d = asdict(self)
        d['timestamp'] = self.timestamp.isoformat()
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> 'JournalEntry':
        """Create from dictionary."""
        d = d.copy()
        d['timestamp'] = datetime.fromisoformat(d['timestamp'])
        return cls(**d)


@dataclass
class ScanRecord:
    """Record of a completed hourly scan."""
    scan_id: str
    timestamp: datetime
    duration_seconds: float
    sources_checked: List[str]
    fireballs_found: int
    new_fireballs: int
    active_windows: int
    errors: List[str]
    next_shower: Optional[str]
    next_shower_days: Optional[int]
    sporadic_rate_estimate: float  # estimated background sporadic rate

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d['timestamp'] = self.timestamp.isoformat()
        return d


class EventJournal:
    """
    SQLite-backed persistent journal for meteor events.

    Records every fireball detection, every scan, and every search
    pattern generated. Provides query methods for reports and analysis.
    """

    SCHEMA_VERSION = 1

    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            db_path = str(Path.home() / ".nightwatch" / "event_journal.db")

        self.db_path = db_path
        self._local = threading.local()

        # Ensure directory exists
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        self._init_db()
        logger.info(f"Event journal initialized at {self.db_path}")

    @property
    def _conn(self) -> sqlite3.Connection:
        """Thread-local database connection."""
        if not hasattr(self._local, 'conn') or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path)
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
        return self._local.conn

    def _init_db(self):
        """Initialize database schema."""
        conn = self._conn
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS journal_entries (
                entry_id TEXT PRIMARY KEY,
                entry_type TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                latitude REAL,
                longitude REAL,
                magnitude REAL,
                velocity_km_s REAL,
                altitude_km REAL,
                energy_kt REAL,
                entry_direction TEXT,
                travel_direction TEXT,
                entry_angle_deg REAL,
                source TEXT NOT NULL,
                watch_window_id TEXT,
                debris_likely INTEGER DEFAULT 0,
                search_pattern_generated INTEGER DEFAULT 0,
                prayer_generated INTEGER DEFAULT 0,
                distance_from_home_mi REAL,
                visible_from_home INTEGER,
                raw_data TEXT,
                notes TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS scan_records (
                scan_id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                duration_seconds REAL NOT NULL,
                sources_checked TEXT NOT NULL,
                fireballs_found INTEGER DEFAULT 0,
                new_fireballs INTEGER DEFAULT 0,
                active_windows INTEGER DEFAULT 0,
                errors TEXT,
                next_shower TEXT,
                next_shower_days INTEGER,
                sporadic_rate_estimate REAL DEFAULT 6.0,
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_entries_timestamp
                ON journal_entries(timestamp);
            CREATE INDEX IF NOT EXISTS idx_entries_type
                ON journal_entries(entry_type);
            CREATE INDEX IF NOT EXISTS idx_entries_source
                ON journal_entries(source);
            CREATE INDEX IF NOT EXISTS idx_entries_magnitude
                ON journal_entries(magnitude);
            CREATE INDEX IF NOT EXISTS idx_scans_timestamp
                ON scan_records(timestamp);

            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY
            );
        """)

        # Track schema version
        cur = conn.execute("SELECT version FROM schema_version LIMIT 1")
        row = cur.fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO schema_version (version) VALUES (?)",
                (self.SCHEMA_VERSION,)
            )

        conn.commit()

    def record_fireball(self, entry: JournalEntry) -> None:
        """Record a fireball detection."""
        conn = self._conn
        conn.execute("""
            INSERT OR REPLACE INTO journal_entries (
                entry_id, entry_type, timestamp, latitude, longitude,
                magnitude, velocity_km_s, altitude_km, energy_kt,
                entry_direction, travel_direction, entry_angle_deg,
                source, watch_window_id, debris_likely,
                search_pattern_generated, prayer_generated,
                distance_from_home_mi, visible_from_home,
                raw_data, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            entry.entry_id, entry.entry_type,
            entry.timestamp.isoformat(),
            entry.latitude, entry.longitude,
            entry.magnitude, entry.velocity_km_s,
            entry.altitude_km, entry.energy_kt,
            entry.entry_direction, entry.travel_direction,
            entry.entry_angle_deg,
            entry.source, entry.watch_window_id,
            int(entry.debris_likely),
            int(entry.search_pattern_generated),
            int(entry.prayer_generated),
            entry.distance_from_home_mi,
            int(entry.visible_from_home) if entry.visible_from_home is not None else None,
            entry.raw_data, entry.notes
        ))
        conn.commit()
        logger.info(f"Journal: recorded {entry.entry_type} {entry.entry_id}")

    def record_scan(self, record: ScanRecord) -> None:
        """Record a completed scan."""
        conn = self._conn
        conn.execute("""
            INSERT OR REPLACE INTO scan_records (
                scan_id, timestamp, duration_seconds,
                sources_checked, fireballs_found, new_fireballs,
                active_windows, errors, next_shower,
                next_shower_days, sporadic_rate_estimate
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            record.scan_id,
            record.timestamp.isoformat(),
            record.duration_seconds,
            json.dumps(record.sources_checked),
            record.fireballs_found,
            record.new_fireballs,
            record.active_windows,
            json.dumps(record.errors),
            record.next_shower,
            record.next_shower_days,
            record.sporadic_rate_estimate
        ))
        conn.commit()
        logger.debug(f"Journal: recorded scan {record.scan_id}")

    def get_entries(
        self,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        entry_type: Optional[str] = None,
        source: Optional[str] = None,
        min_magnitude: Optional[float] = None,
        limit: int = 100
    ) -> List[JournalEntry]:
        """Query journal entries with filters."""
        conditions = []
        params = []

        if start:
            conditions.append("timestamp >= ?")
            params.append(start.isoformat())
        if end:
            conditions.append("timestamp <= ?")
            params.append(end.isoformat())
        if entry_type:
            conditions.append("entry_type = ?")
            params.append(entry_type)
        if source:
            conditions.append("source = ?")
            params.append(source)
        if min_magnitude is not None:
            conditions.append("magnitude <= ?")  # Lower magnitude = brighter
            params.append(min_magnitude)

        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        params.append(limit)

        cur = self._conn.execute(
            f"SELECT * FROM journal_entries{where} ORDER BY timestamp DESC LIMIT ?",
            params
        )

        entries = []
        for row in cur.fetchall():
            entries.append(JournalEntry(
                entry_id=row['entry_id'],
                entry_type=row['entry_type'],
                timestamp=datetime.fromisoformat(row['timestamp']),
                latitude=row['latitude'],
                longitude=row['longitude'],
                magnitude=row['magnitude'],
                velocity_km_s=row['velocity_km_s'],
                altitude_km=row['altitude_km'],
                energy_kt=row['energy_kt'],
                entry_direction=row['entry_direction'],
                travel_direction=row['travel_direction'],
                entry_angle_deg=row['entry_angle_deg'],
                source=row['source'],
                watch_window_id=row['watch_window_id'],
                debris_likely=bool(row['debris_likely']),
                search_pattern_generated=bool(row['search_pattern_generated']),
                prayer_generated=bool(row['prayer_generated']),
                distance_from_home_mi=row['distance_from_home_mi'],
                visible_from_home=bool(row['visible_from_home']) if row['visible_from_home'] is not None else None,
                raw_data=row['raw_data'],
                notes=row['notes']
            ))

        return entries

    def get_scans(
        self,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        limit: int = 100
    ) -> List[ScanRecord]:
        """Query scan records."""
        conditions = []
        params = []

        if start:
            conditions.append("timestamp >= ?")
            params.append(start.isoformat())
        if end:
            conditions.append("timestamp <= ?")
            params.append(end.isoformat())

        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        params.append(limit)

        cur = self._conn.execute(
            f"SELECT * FROM scan_records{where} ORDER BY timestamp DESC LIMIT ?",
            params
        )

        records = []
        for row in cur.fetchall():
            records.append(ScanRecord(
                scan_id=row['scan_id'],
                timestamp=datetime.fromisoformat(row['timestamp']),
                duration_seconds=row['duration_seconds'],
                sources_checked=json.loads(row['sources_checked']),
                fireballs_found=row['fireballs_found'],
                new_fireballs=row['new_fireballs'],
                active_windows=row['active_windows'],
                errors=json.loads(row['errors']),
                next_shower=row['next_shower'],
                next_shower_days=row['next_shower_days'],
                sporadic_rate_estimate=row['sporadic_rate_estimate']
            ))

        return records

    def get_stats(self, days: int = 7) -> Dict[str, Any]:
        """Get aggregate statistics for the last N days."""
        since = (datetime.utcnow() - timedelta(days=days)).isoformat()
        conn = self._conn

        # Fireball stats
        cur = conn.execute("""
            SELECT
                COUNT(*) as total,
                COUNT(CASE WHEN debris_likely THEN 1 END) as debris_events,
                COUNT(CASE WHEN visible_from_home THEN 1 END) as visible_events,
                MIN(magnitude) as brightest_magnitude,
                AVG(magnitude) as avg_magnitude,
                COUNT(DISTINCT source) as sources_used
            FROM journal_entries
            WHERE entry_type = 'fireball' AND timestamp >= ?
        """, (since,))
        fb_stats = dict(cur.fetchone())

        # Scan stats
        cur = conn.execute("""
            SELECT
                COUNT(*) as total_scans,
                AVG(duration_seconds) as avg_duration,
                SUM(new_fireballs) as total_new_detections,
                AVG(sporadic_rate_estimate) as avg_sporadic_rate
            FROM scan_records
            WHERE timestamp >= ?
        """, (since,))
        scan_stats = dict(cur.fetchone())

        return {
            'period_days': days,
            'fireballs': fb_stats,
            'scans': scan_stats,
            'generated_at': datetime.utcnow().isoformat()
        }

    def get_entry_count(self) -> int:
        """Get total number of journal entries."""
        cur = self._conn.execute("SELECT COUNT(*) FROM journal_entries")
        return cur.fetchone()[0]

    def get_scan_count(self) -> int:
        """Get total number of scan records."""
        cur = self._conn.execute("SELECT COUNT(*) FROM scan_records")
        return cur.fetchone()[0]

    def cleanup_old_entries(self, retention_days: int = 365) -> int:
        """Remove entries older than retention period."""
        cutoff = (datetime.utcnow() - timedelta(days=retention_days)).isoformat()
        conn = self._conn

        cur = conn.execute(
            "DELETE FROM journal_entries WHERE timestamp < ?", (cutoff,)
        )
        entries_deleted = cur.rowcount

        cur = conn.execute(
            "DELETE FROM scan_records WHERE timestamp < ?", (cutoff,)
        )
        scans_deleted = cur.rowcount

        conn.commit()

        total = entries_deleted + scans_deleted
        if total > 0:
            logger.info(f"Journal cleanup: removed {entries_deleted} entries, {scans_deleted} scans")
        return total

    def close(self):
        """Close database connection."""
        if hasattr(self._local, 'conn') and self._local.conn:
            self._local.conn.close()
            self._local.conn = None
