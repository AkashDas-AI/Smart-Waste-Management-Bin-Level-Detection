"""SQLite repositories for telemetry logs and notification events (Phase 8).

Uses parameterized SQL queries and preserves append-only notification history.
All database errors are caught and recorded in last_error without crashing the
simulation pipeline or mutating in-memory notification state.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import sqlite3
from typing import Callable

from backend.alert_classifier import BinStatus
from notifications.models import NotificationEvent, NotificationType
from storage.database import (
    SQLiteDatabase,
    format_utc_timestamp,
    parse_utc_timestamp,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class TelemetryRecord:
    """Immutable stored telemetry record retrieved from or written to SQLite."""

    bin_id: str
    device_id: str
    source: str
    raw_distance_cm: float | None
    filtered_distance_cm: float | None
    bin_depth_cm: float | None
    fill_percent: float | None
    status: BinStatus
    is_valid: bool
    reading_timestamp_utc: datetime
    logged_at_utc: datetime | None = None
    error_message: str | None = None
    record_id: int | None = None


class TelemetryRepository:
    """Repository for append-only telemetry_logs persistence and retrieval."""

    def __init__(
        self,
        database: SQLiteDatabase,
        clock_fn: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._db = database
        self._clock_fn = clock_fn
        self._last_error: str | None = None

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def insert(self, record: TelemetryRecord) -> int | None:
        """Insert one telemetry record; return row id or None on failure."""
        try:
            reading_ts = format_utc_timestamp(record.reading_timestamp_utc)
            logged_ts = format_utc_timestamp(record.logged_at_utc or self._clock_fn())
            with self._db.transaction() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO telemetry_logs (
                        bin_id, device_id, source,
                        raw_distance_cm, filtered_distance_cm, bin_depth_cm,
                        fill_percent, status, is_valid,
                        reading_timestamp_utc, logged_at_utc, error_message
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.bin_id,
                        record.device_id,
                        record.source,
                        record.raw_distance_cm,
                        record.filtered_distance_cm,
                        record.bin_depth_cm,
                        record.fill_percent,
                        record.status.value,
                        1 if record.is_valid else 0,
                        reading_ts,
                        logged_ts,
                        record.error_message,
                    ),
                )
                row_id = int(cursor.lastrowid) if cursor.lastrowid is not None else None
            self._last_error = None
            return row_id
        except Exception as exc:
            self._last_error = f"Telemetry insert failed ({type(exc).__name__}): {exc}"
            return None

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> TelemetryRecord:
        return TelemetryRecord(
            record_id=int(row["id"]),
            bin_id=str(row["bin_id"]),
            device_id=str(row["device_id"]),
            source=str(row["source"]),
            raw_distance_cm=float(row["raw_distance_cm"]) if row["raw_distance_cm"] is not None else None,
            filtered_distance_cm=(
                float(row["filtered_distance_cm"]) if row["filtered_distance_cm"] is not None else None
            ),
            bin_depth_cm=float(row["bin_depth_cm"]) if row["bin_depth_cm"] is not None else None,
            fill_percent=float(row["fill_percent"]) if row["fill_percent"] is not None else None,
            status=BinStatus(str(row["status"])),
            is_valid=bool(row["is_valid"]),
            reading_timestamp_utc=parse_utc_timestamp(str(row["reading_timestamp_utc"])),
            logged_at_utc=parse_utc_timestamp(str(row["logged_at_utc"])),
            error_message=str(row["error_message"]) if row["error_message"] is not None else None,
        )

    def get_recent(self, limit: int = 50, bin_id: str | None = None) -> list[TelemetryRecord]:
        """Return recent telemetry records ordered newest-first."""
        if limit < 0:
            raise ValueError("limit must be non-negative.")
        try:
            conn = self._db.connect()
            try:
                if bin_id is not None:
                    rows = conn.execute(
                        """
                        SELECT * FROM telemetry_logs
                        WHERE bin_id = ?
                        ORDER BY reading_timestamp_utc DESC, id DESC
                        LIMIT ?
                        """,
                        (bin_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT * FROM telemetry_logs
                        ORDER BY reading_timestamp_utc DESC, id DESC
                        LIMIT ?
                        """,
                        (limit,),
                    ).fetchall()
            finally:
                conn.close()
            self._last_error = None
            return [self._row_to_record(r) for r in rows]
        except Exception as exc:
            self._last_error = f"Telemetry query failed ({type(exc).__name__}): {exc}"
            return []

    def get_by_bin_and_range(
        self,
        bin_id: str,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
        limit: int = 500,
    ) -> list[TelemetryRecord]:
        """Return telemetry for bin_id within [start_utc, end_utc] ordered oldest-first."""
        if limit < 0:
            raise ValueError("limit must be non-negative.")
        try:
            clauses = ["bin_id = ?"]
            params: list[object] = [bin_id]
            if start_utc is not None:
                clauses.append("reading_timestamp_utc >= ?")
                params.append(format_utc_timestamp(start_utc))
            if end_utc is not None:
                clauses.append("reading_timestamp_utc <= ?")
                params.append(format_utc_timestamp(end_utc))
            params.append(limit)
            where_sql = " AND ".join(clauses)

            conn = self._db.connect()
            try:
                rows = conn.execute(
                    f"""
                    SELECT * FROM telemetry_logs
                    WHERE {where_sql}
                    ORDER BY reading_timestamp_utc ASC, id ASC
                    LIMIT ?
                    """,
                    tuple(params),
                ).fetchall()
            finally:
                conn.close()
            self._last_error = None
            return [self._row_to_record(r) for r in rows]
        except Exception as exc:
            self._last_error = f"Telemetry range query failed ({type(exc).__name__}): {exc}"
            return []

    def get_by_range(
        self,
        bin_ids: list[str] | tuple[str, ...] | None = None,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
        limit: int = 500,
    ) -> list[TelemetryRecord]:
        """Return telemetry within [start_utc, end_utc] ordered oldest-first.

        Supports optional multi-bin filtering with parameterized SQL and LIMIT
        pushed into SQLite. Preserves existing get_by_bin_and_range() API.
        """
        if limit < 0:
            raise ValueError("limit must be non-negative.")
        if bin_ids is not None and len(bin_ids) == 0:
            return []
        try:
            clauses: list[str] = []
            params: list[object] = []
            if bin_ids is not None:
                placeholders = ", ".join("?" for _ in bin_ids)
                clauses.append(f"bin_id IN ({placeholders})")
                params.extend(bin_ids)
            if start_utc is not None:
                clauses.append("reading_timestamp_utc >= ?")
                params.append(format_utc_timestamp(start_utc))
            if end_utc is not None:
                clauses.append("reading_timestamp_utc <= ?")
                params.append(format_utc_timestamp(end_utc))
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(limit)

            conn = self._db.connect()
            try:
                rows = conn.execute(
                    f"""
                    SELECT * FROM telemetry_logs
                    {where_sql}
                    ORDER BY reading_timestamp_utc ASC, id ASC
                    LIMIT ?
                    """,
                    tuple(params),
                ).fetchall()
            finally:
                conn.close()
            self._last_error = None
            return [self._row_to_record(r) for r in rows]
        except Exception as exc:
            self._last_error = f"Telemetry global range query failed ({type(exc).__name__}): {exc}"
            return []

    def count(self, bin_id: str | None = None) -> int:
        """Return total stored telemetry rows (optionally filtered by bin_id)."""
        try:
            conn = self._db.connect()
            try:
                if bin_id is not None:
                    row = conn.execute(
                        "SELECT COUNT(*) FROM telemetry_logs WHERE bin_id = ?",
                        (bin_id,),
                    ).fetchone()
                else:
                    row = conn.execute("SELECT COUNT(*) FROM telemetry_logs").fetchone()
            finally:
                conn.close()
            self._last_error = None
            return int(row[0]) if row is not None else 0
        except Exception as exc:
            self._last_error = f"Telemetry count failed ({type(exc).__name__}): {exc}"
            return 0


class NotificationRepository:
    """Append-only repository for immutable NotificationEvent persistence."""

    def __init__(
        self,
        database: SQLiteDatabase,
        clock_fn: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._db = database
        self._clock_fn = clock_fn
        self._last_error: str | None = None

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def insert(self, event: NotificationEvent) -> bool:
        """Insert a NotificationEvent once.

        Returns True when inserted, False on duplicate event_id (last_error is None)
        or on database failure (last_error describes the error). Never updates or
        replaces existing rows.
        """
        try:
            reading_ts = format_utc_timestamp(event.reading_timestamp_utc)
            generated_ts = format_utc_timestamp(event.generated_at_utc)
            logged_ts = format_utc_timestamp(self._clock_fn())
            with self._db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO notification_events (
                        event_id, notification_id, bin_id, notification_type,
                        message, fill_percent, status,
                        reading_timestamp_utc, generated_at_utc, source, logged_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.event_id,
                        event.notification_id,
                        event.bin_id,
                        event.notification_type.value,
                        event.message,
                        event.fill_percent,
                        event.status.value,
                        reading_ts,
                        generated_ts,
                        event.source,
                        logged_ts,
                    ),
                )
            self._last_error = None
            return True
        except sqlite3.IntegrityError:
            # Duplicate event_id rejected cleanly without replacing existing history.
            self._last_error = None
            return False
        except Exception as exc:
            self._last_error = f"Notification insert failed ({type(exc).__name__}): {exc}"
            return False

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> NotificationEvent:
        return NotificationEvent(
            event_id=str(row["event_id"]),
            notification_id=str(row["notification_id"]),
            bin_id=str(row["bin_id"]),
            notification_type=NotificationType(str(row["notification_type"])),
            message=str(row["message"]),
            fill_percent=float(row["fill_percent"]) if row["fill_percent"] is not None else None,
            status=BinStatus(str(row["status"])),
            reading_timestamp_utc=parse_utc_timestamp(str(row["reading_timestamp_utc"])),
            generated_at_utc=parse_utc_timestamp(str(row["generated_at_utc"])),
            source=str(row["source"]),
        )

    def get_recent(self, limit: int = 50, bin_id: str | None = None) -> list[NotificationEvent]:
        """Return recent notification events ordered newest-first."""
        if limit < 0:
            raise ValueError("limit must be non-negative.")
        try:
            conn = self._db.connect()
            try:
                if bin_id is not None:
                    rows = conn.execute(
                        """
                        SELECT * FROM notification_events
                        WHERE bin_id = ?
                        ORDER BY generated_at_utc DESC, rowid DESC
                        LIMIT ?
                        """,
                        (bin_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT * FROM notification_events
                        ORDER BY generated_at_utc DESC, rowid DESC
                        LIMIT ?
                        """,
                        (limit,),
                    ).fetchall()
            finally:
                conn.close()
            self._last_error = None
            return [self._row_to_event(r) for r in rows]
        except Exception as exc:
            self._last_error = f"Notification query failed ({type(exc).__name__}): {exc}"
            return []

    def get_by_bin_and_range(
        self,
        bin_id: str,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
        limit: int = 500,
    ) -> list[NotificationEvent]:
        """Return notification events for bin_id within [start_utc, end_utc]."""
        if limit < 0:
            raise ValueError("limit must be non-negative.")
        try:
            clauses = ["bin_id = ?"]
            params: list[object] = [bin_id]
            if start_utc is not None:
                clauses.append("generated_at_utc >= ?")
                params.append(format_utc_timestamp(start_utc))
            if end_utc is not None:
                clauses.append("generated_at_utc <= ?")
                params.append(format_utc_timestamp(end_utc))
            params.append(limit)
            where_sql = " AND ".join(clauses)

            conn = self._db.connect()
            try:
                rows = conn.execute(
                    f"""
                    SELECT * FROM notification_events
                    WHERE {where_sql}
                    ORDER BY generated_at_utc ASC, rowid ASC
                    LIMIT ?
                    """,
                    tuple(params),
                ).fetchall()
            finally:
                conn.close()
            self._last_error = None
            return [self._row_to_event(r) for r in rows]
        except Exception as exc:
            self._last_error = f"Notification range query failed ({type(exc).__name__}): {exc}"
            return []

    def get_by_range(
        self,
        bin_ids: list[str] | tuple[str, ...] | None = None,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
        limit: int = 500,
    ) -> list[NotificationEvent]:
        """Return notification events within [start_utc, end_utc] ordered oldest-first."""
        if limit < 0:
            raise ValueError("limit must be non-negative.")
        if bin_ids is not None and len(bin_ids) == 0:
            return []
        try:
            clauses: list[str] = []
            params: list[object] = []
            if bin_ids is not None:
                placeholders = ", ".join("?" for _ in bin_ids)
                clauses.append(f"bin_id IN ({placeholders})")
                params.extend(bin_ids)
            if start_utc is not None:
                clauses.append("generated_at_utc >= ?")
                params.append(format_utc_timestamp(start_utc))
            if end_utc is not None:
                clauses.append("generated_at_utc <= ?")
                params.append(format_utc_timestamp(end_utc))
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(limit)

            conn = self._db.connect()
            try:
                rows = conn.execute(
                    f"""
                    SELECT * FROM notification_events
                    {where_sql}
                    ORDER BY generated_at_utc ASC, rowid ASC
                    LIMIT ?
                    """,
                    tuple(params),
                ).fetchall()
            finally:
                conn.close()
            self._last_error = None
            return [self._row_to_event(r) for r in rows]
        except Exception as exc:
            self._last_error = f"Notification global range query failed ({type(exc).__name__}): {exc}"
            return []

    def count(self, bin_id: str | None = None) -> int:
        """Return total stored notification rows (optionally filtered by bin_id)."""
        try:
            conn = self._db.connect()
            try:
                if bin_id is not None:
                    row = conn.execute(
                        "SELECT COUNT(*) FROM notification_events WHERE bin_id = ?",
                        (bin_id,),
                    ).fetchone()
                else:
                    row = conn.execute("SELECT COUNT(*) FROM notification_events").fetchone()
            finally:
                conn.close()
            self._last_error = None
            return int(row[0]) if row is not None else 0
        except Exception as exc:
            self._last_error = f"Notification count failed ({type(exc).__name__}): {exc}"
            return 0
