"""Deterministic unit tests for Phase 8 SQLite storage (temporary DBs only)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest

from backend import BinStatus
from notifications import NotificationEvent, NotificationType
from storage import (
    NotificationRepository,
    SCHEMA_VERSION,
    SQLiteDatabase,
    TelemetryRecord,
    TelemetryRepository,
)


def _ts(minute: int = 0) -> datetime:
    return datetime(2026, 12, 29, 4, minute, 0, tzinfo=timezone.utc)


def _telemetry(
    bin_id: str = "BIN-001",
    raw_cm: float | None = 52.3,
    filtered_cm: float | None = 50.0,
    depth_cm: float | None = 100.0,
    fill_pct: float | None = 50.0,
    status: BinStatus = BinStatus.WARNING,
    is_valid: bool = True,
    minute: int = 0,
    error_message: str | None = None,
) -> TelemetryRecord:
    return TelemetryRecord(
        bin_id=bin_id,
        device_id="V-ESP32-01",
        source="virtual_esp32_hcsr04",
        raw_distance_cm=raw_cm,
        filtered_distance_cm=filtered_cm,
        bin_depth_cm=depth_cm,
        fill_percent=fill_pct,
        status=status,
        is_valid=is_valid,
        reading_timestamp_utc=_ts(minute),
        error_message=error_message,
    )


def _notif(
    event_id: str,
    notification_id: str,
    ntype: NotificationType = NotificationType.COLLECTION_REQUIRED,
    bin_id: str = "BIN-001",
    status: BinStatus = BinStatus.FULL,
    fill_pct: float | None = 85.0,
    minute: int = 0,
) -> NotificationEvent:
    return NotificationEvent(
        event_id=event_id,
        notification_id=notification_id,
        bin_id=bin_id,
        notification_type=ntype,
        message=f"[SIMULATED] {ntype.value} for {bin_id}",
        fill_percent=fill_pct,
        status=status,
        reading_timestamp_utc=_ts(minute),
        generated_at_utc=_ts(minute) + timedelta(seconds=1),
        source="virtual_esp32_hcsr04",
    )


class TestSQLiteStorage(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "nested" / "test_waste.db"
        self.db = SQLiteDatabase(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_schema_creation_reopening_and_repeatable_init(self) -> None:
        self.assertTrue(self.db.initialize())
        self.assertTrue(self.db_path.exists())
        self.assertEqual(self.db.get_schema_version(), SCHEMA_VERSION)
        # Repeatable init must succeed safely.
        self.assertTrue(self.db.initialize())

        # Reopen fresh instance against same file.
        reopened = SQLiteDatabase(self.db_path)
        self.assertEqual(reopened.get_schema_version(), SCHEMA_VERSION)

    def test_refuses_newer_schema_version(self) -> None:
        self.assertTrue(self.db.initialize())
        conn = sqlite3.connect(self.db_path)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 5};")
        conn.commit()
        conn.close()

        self.assertFalse(self.db.initialize())
        self.assertIn("newer than supported version", self.db.last_error or "")
        self.assertEqual(self.db.get_schema_version(), SCHEMA_VERSION + 5)

    def test_valid_and_invalid_telemetry_raw_and_filtered_preserved(self) -> None:
        self.assertTrue(self.db.initialize())
        repo = TelemetryRepository(self.db)

        id1 = repo.insert(_telemetry(raw_cm=54.2, filtered_cm=50.0, fill_pct=50.0, minute=1))
        id2 = repo.insert(
            _telemetry(
                raw_cm=None,
                filtered_cm=None,
                depth_cm=100.0,
                fill_pct=None,
                status=BinStatus.UNKNOWN,
                is_valid=False,
                minute=2,
                error_message="Echo timeout.",
            )
        )
        self.assertIsNotNone(id1)
        self.assertIsNotNone(id2)
        self.assertEqual(repo.count(), 2)

        recent = repo.get_recent(limit=10)
        self.assertEqual(len(recent), 2)
        self.assertFalse(recent[0].is_valid)
        self.assertIsNone(recent[0].raw_distance_cm)
        self.assertIsNone(recent[0].filtered_distance_cm)
        self.assertIsNone(recent[0].fill_percent)
        self.assertEqual(recent[0].error_message, "Echo timeout.")

        self.assertTrue(recent[1].is_valid)
        self.assertEqual(recent[1].raw_distance_cm, 54.2)
        self.assertEqual(recent[1].filtered_distance_cm, 50.0)
        self.assertEqual(recent[1].reading_timestamp_utc, _ts(1))

    def test_multi_bin_and_time_range_queries(self) -> None:
        self.assertTrue(self.db.initialize())
        repo = TelemetryRepository(self.db)
        repo.insert(_telemetry(bin_id="BIN-A", minute=1))
        repo.insert(_telemetry(bin_id="BIN-A", minute=5))
        repo.insert(_telemetry(bin_id="BIN-A", minute=10))
        repo.insert(_telemetry(bin_id="BIN-B", minute=5))

        self.assertEqual(repo.count("BIN-A"), 3)
        self.assertEqual(repo.count("BIN-B"), 1)

        ranged = repo.get_by_bin_and_range("BIN-A", start_utc=_ts(3), end_utc=_ts(8))
        self.assertEqual(len(ranged), 1)
        self.assertEqual(ranged[0].reading_timestamp_utc, _ts(5))

    def test_notification_append_only_and_duplicate_rejection(self) -> None:
        self.assertTrue(self.db.initialize())
        repo = NotificationRepository(self.db)

        req = _notif("ev-1", "n-1", NotificationType.COLLECTION_REQUIRED, minute=1)
        res = _notif("ev-2", "n-1", NotificationType.COLLECTION_RESOLVED, status=BinStatus.NORMAL, fill_pct=15.0, minute=5)

        self.assertTrue(repo.insert(req))
        # Duplicate event_id must return False without replacing existing row.
        self.assertFalse(repo.insert(req))
        self.assertIsNone(repo.last_error)

        self.assertTrue(repo.insert(res))
        self.assertEqual(repo.count(), 2)

        events = repo.get_by_bin_and_range("BIN-001")
        self.assertEqual([e.event_id for e in events], ["ev-1", "ev-2"])
        self.assertEqual(events[0].notification_id, events[1].notification_id)
        self.assertIs(events[0].notification_type, NotificationType.COLLECTION_REQUIRED)
        self.assertIs(events[1].notification_type, NotificationType.COLLECTION_RESOLVED)

    def test_transaction_rollback_and_unavailable_db_behavior(self) -> None:
        self.assertTrue(self.db.initialize())
        # Force rollback on explicit failure inside transaction.
        with self.assertRaises(sqlite3.OperationalError):
            with self.db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO telemetry_logs (
                        bin_id, device_id, source, raw_distance_cm, filtered_distance_cm,
                        bin_depth_cm, fill_percent, status, is_valid,
                        reading_timestamp_utc, logged_at_utc, error_message
                    ) VALUES ('BIN-RB', 'D', 's', 10.0, 10.0, 100.0, 90.0, 'FULL', 1, '2026-12-29T04:00:00+00:00', '2026-12-29T04:00:00+00:00', NULL)
                    """
                )
                conn.execute("SELECT * FROM nonexistent_table")
        self.assertEqual(TelemetryRepository(self.db).count("BIN-RB"), 0)

        # Unavailable DB path (pointing to existing directory path).
        bad_db = SQLiteDatabase(self._tmp.name)
        self.assertFalse(bad_db.initialize())
        self.assertIsNotNone(bad_db.last_error)

        bad_repo = TelemetryRepository(bad_db)
        self.assertIsNone(bad_repo.insert(_telemetry()))
        self.assertIsNotNone(bad_repo.last_error)
        self.assertEqual(bad_repo.get_recent(), [])
        self.assertIsNotNone(bad_repo.last_error)


if __name__ == "__main__":
    unittest.main()
