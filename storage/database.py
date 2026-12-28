"""SQLite 3 database lifecycle and schema management (Phase 8).

Uses Python's standard-library sqlite3 module only (zero external dependencies).
Independent of Streamlit and sensor simulation.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3

SCHEMA_VERSION = 1
DEFAULT_DB_PATH = "data/smart_waste.db"

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS telemetry_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bin_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    source TEXT NOT NULL,
    raw_distance_cm REAL,
    filtered_distance_cm REAL,
    bin_depth_cm REAL,
    fill_percent REAL,
    status TEXT NOT NULL,
    is_valid INTEGER NOT NULL CHECK (is_valid IN (0, 1)),
    reading_timestamp_utc TEXT NOT NULL,
    logged_at_utc TEXT NOT NULL,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS notification_events (
    event_id TEXT PRIMARY KEY,
    notification_id TEXT NOT NULL,
    bin_id TEXT NOT NULL,
    notification_type TEXT NOT NULL CHECK (
        notification_type IN ('COLLECTION_REQUIRED', 'COLLECTION_RESOLVED')
    ),
    message TEXT NOT NULL,
    fill_percent REAL,
    status TEXT NOT NULL,
    reading_timestamp_utc TEXT NOT NULL,
    generated_at_utc TEXT NOT NULL,
    source TEXT NOT NULL,
    logged_at_utc TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_telemetry_bin_time
    ON telemetry_logs(bin_id, reading_timestamp_utc DESC);
CREATE INDEX IF NOT EXISTS idx_telemetry_time
    ON telemetry_logs(reading_timestamp_utc DESC);
CREATE INDEX IF NOT EXISTS idx_telemetry_status_time
    ON telemetry_logs(status, reading_timestamp_utc DESC);
CREATE INDEX IF NOT EXISTS idx_notif_bin_time
    ON notification_events(bin_id, generated_at_utc DESC);
CREATE INDEX IF NOT EXISTS idx_notif_corr_id
    ON notification_events(notification_id);
"""


def resolve_db_path(db_path: str | Path | None = None) -> str:
    """Resolve database path from argument, SQLITE_DB_PATH env var, or default."""
    if db_path is not None:
        return str(db_path)
    env_path = os.getenv("SQLITE_DB_PATH", "").strip()
    return env_path if env_path else DEFAULT_DB_PATH


def format_utc_timestamp(value: datetime) -> str:
    """Validate UTC-aware datetime and serialize as ISO-8601 UTC string."""
    if not isinstance(value, datetime):
        raise ValueError("Timestamp must be a datetime instance.")
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError("Timestamp must be timezone-aware UTC.")
    return value.isoformat()


def parse_utc_timestamp(value: str) -> datetime:
    """Parse an ISO-8601 string back into a timezone-aware UTC datetime."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Timestamp string must be non-empty.")
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise ValueError("Parsed timestamp must be timezone-aware UTC.")
    return dt


class SQLiteDatabase:
    """Manages SQLite connection configuration, schema version, and transactions."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._db_path = resolve_db_path(db_path)
        self._last_error: str | None = None

    @property
    def db_path(self) -> str:
        """Return the configured database path."""
        return self._db_path

    @property
    def last_error(self) -> str | None:
        """Return the most recent database error message, if any."""
        return self._last_error

    def _prepare_parent_dir(self) -> None:
        if self._db_path == ":memory:":
            return
        parent = Path(self._db_path).parent
        if str(parent) and str(parent) != ".":
            parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        """Open a configured SQLite connection (caller must close it)."""
        self._prepare_parent_dir()
        conn = sqlite3.connect(self._db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000;")
        if self._db_path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection inside a transaction; commit on exit, rollback on error."""
        conn: sqlite3.Connection | None = None
        try:
            conn = self.connect()
            with conn:
                yield conn
        except Exception:
            raise
        finally:
            if conn is not None:
                conn.close()

    def initialize(self) -> bool:
        """Initialize schema safely without overwriting a newer schema version.

        Returns True on success, False on failure (details stored in last_error).
        """
        try:
            with self.transaction() as conn:
                row = conn.execute("PRAGMA user_version;").fetchone()
                current_version = int(row[0]) if row is not None else 0
                if current_version > SCHEMA_VERSION:
                    raise RuntimeError(
                        f"Database schema version {current_version} is newer than "
                        f"supported version {SCHEMA_VERSION}; refusing to overwrite or downgrade."
                    )
                conn.executescript(_SCHEMA_SQL)
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
            self._last_error = None
            return True
        except Exception as exc:
            self._last_error = f"Database initialization failed ({type(exc).__name__}): {exc}"
            return False

    def get_schema_version(self) -> int:
        """Return the current PRAGMA user_version integer."""
        conn = self.connect()
        try:
            row = conn.execute("PRAGMA user_version;").fetchone()
            return int(row[0]) if row is not None else 0
        finally:
            conn.close()
