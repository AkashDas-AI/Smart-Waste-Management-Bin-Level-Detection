"""Deterministic unit and integration tests for Phase 9 analytics & charts.

Uses tempfile.TemporaryDirectory() and fixed UTC timestamps exclusively.
Never writes to data/smart_waste.db.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
import tempfile
import unittest

import pandas as pd
from streamlit.testing.v1 import AppTest

from backend import BinStatus, FillLevelCalculator, MedianDistanceFilter
from dashboard import (
    BinSnapshot,
    PipelineDashboardAdapter,
    analyze_notification_cycles,
    build_historical_trend_df,
    build_live_fill_df,
    clamp_analytics_limit,
    compute_operational_summary,
    compute_status_distribution_df,
    compute_status_totals_df,
)
from notifications import ConsoleNotificationChannel, NotificationEvent, NotificationType
from simulator import SensorStatus, VirtualESP32Node, VirtualHCSR04Sensor, VirtualSensorConfig
from storage import NotificationRepository, SQLiteDatabase, TelemetryRecord, TelemetryRepository

_APP_PATH = str(Path(__file__).resolve().parent.parent / "dashboard" / "app.py")
_T0 = datetime(2026, 12, 29, 0, 0, 0, tzinfo=timezone.utc)


def _rec(
    bin_id: str,
    minutes: int,
    fill_percent: float | None,
    status: BinStatus,
    is_valid: bool = True,
    record_id: int | None = None,
) -> TelemetryRecord:
    return TelemetryRecord(
        record_id=record_id,
        bin_id=bin_id,
        device_id="V-ESP32-A",
        source="virtual_esp32_hcsr04",
        raw_distance_cm=(100.0 - fill_percent) if fill_percent is not None else None,
        filtered_distance_cm=(100.0 - fill_percent) if fill_percent is not None else None,
        bin_depth_cm=100.0,
        fill_percent=fill_percent,
        status=status,
        is_valid=is_valid,
        reading_timestamp_utc=_T0 + timedelta(minutes=minutes),
        error_message=None if is_valid else "Simulated timeout",
    )


def _ev(
    event_id: str,
    notification_id: str,
    bin_id: str,
    event_type: NotificationType,
    minutes: int,
    status: BinStatus = BinStatus.FULL,
    fill_percent: float | None = 85.0,
) -> NotificationEvent:
    ts = _T0 + timedelta(minutes=minutes)
    return NotificationEvent(
        event_id=event_id,
        notification_id=notification_id,
        bin_id=bin_id,
        notification_type=event_type,
        message=f"[SIMULATED] {event_type.value} {bin_id}",
        fill_percent=fill_percent,
        status=status,
        reading_timestamp_utc=ts,
        generated_at_utc=ts,
        source="virtual_esp32_hcsr04",
    )


class TestAnalyticsFunctions(unittest.TestCase):
    def test_live_fill_df_preserves_unknown_as_none_never_zero(self) -> None:
        snaps = [
            BinSnapshot("BIN-1", "D1", "virtual_esp32_hcsr04", 70.0, 100.0, 30.0, BinStatus.NORMAL, None, False, True, _T0),
            BinSnapshot("BIN-2", "D1", "virtual_esp32_hcsr04", None, 100.0, None, BinStatus.UNKNOWN, None, False, False, _T0, "timeout"),
        ]
        df = build_live_fill_df(snaps)
        self.assertEqual(len(df), 2)
        self.assertEqual(df.loc[df["Bin ID"] == "BIN-1", "Fill %"].iloc[0], 30.0)
        self.assertTrue(pd.isna(df.loc[df["Bin ID"] == "BIN-2", "Fill %"].iloc[0]))
        self.assertEqual(df.loc[df["Bin ID"] == "BIN-2", "Label"].iloc[0], "N/A — UNKNOWN")

    def test_historical_trend_ordering_bounds_and_gaps(self) -> None:
        records = [
            _rec("BIN-A", 20, 60.0, BinStatus.WARNING),
            _rec("BIN-A", 0, 20.0, BinStatus.NORMAL),
            _rec("BIN-A", 10, None, BinStatus.UNKNOWN, is_valid=False),
            _rec("BIN-B", 15, 85.0, BinStatus.FULL),
        ]
        df = build_historical_trend_df(
            records,
            bin_ids=["BIN-A"],
            start_utc=_T0,
            end_utc=_T0 + timedelta(minutes=20),
        )
        self.assertEqual(list(df["Bin ID"]), ["BIN-A", "BIN-A", "BIN-A"])
        self.assertEqual(list(df["Reading Time (UTC)"]), [_T0, _T0 + timedelta(minutes=10), _T0 + timedelta(minutes=20)])
        self.assertEqual(df["Fill %"].iloc[0], 20.0)
        self.assertTrue(pd.isna(df["Fill %"].iloc[1]))
        self.assertEqual(df["Fill %"].iloc[2], 60.0)

        # Single-point dataset works cleanly.
        single = build_historical_trend_df([records[3]])
        self.assertEqual(len(single), 1)
        self.assertEqual(single["Fill %"].iloc[0], 85.0)

    def test_status_distribution_and_unequal_sample_counts(self) -> None:
        records = [
            _rec("BIN-A", 0, 20.0, BinStatus.NORMAL),
            _rec("BIN-A", 5, 55.0, BinStatus.WARNING),
            _rec("BIN-A", 10, 90.0, BinStatus.FULL),
            _rec("BIN-B", 0, None, BinStatus.UNKNOWN, is_valid=False),
        ]
        dist_df = compute_status_distribution_df(records)
        a_sample = dist_df.loc[dist_df["Bin ID"] == "BIN-A", "Bin Sample Count"].iloc[0]
        b_sample = dist_df.loc[dist_df["Bin ID"] == "BIN-B", "Bin Sample Count"].iloc[0]
        self.assertEqual(int(a_sample), 3)
        self.assertEqual(int(b_sample), 1)

        totals = compute_status_totals_df(records)
        by_status = dict(zip(totals["Status"], totals["Reading Count"]))
        self.assertEqual(by_status, {"NORMAL": 1, "WARNING": 1, "FULL": 1, "UNKNOWN": 1})

    def test_notification_cycles_correlation_duplicates_and_malformed(self) -> None:
        events = [
            _ev("e1", "n1", "BIN-A", NotificationType.COLLECTION_REQUIRED, 0),
            _ev("e1", "n1", "BIN-A", NotificationType.COLLECTION_REQUIRED, 0),  # duplicate event_id
            _ev("e2", "n1", "BIN-A", NotificationType.COLLECTION_RESOLVED, 10, BinStatus.NORMAL, 20.0),
            _ev("e3", "n2", "BIN-A", NotificationType.COLLECTION_REQUIRED, 20),  # unresolved
            _ev("e4", "n3", "BIN-B", NotificationType.COLLECTION_RESOLVED, 5, BinStatus.NORMAL, 15.0),  # orphan
        ]
        summary, df = analyze_notification_cycles(events)
        self.assertEqual(summary.total_cycles, 2)
        self.assertEqual(summary.resolved_cycles, 1)
        self.assertEqual(summary.unresolved_cycles, 1)
        self.assertEqual(summary.duplicate_events_ignored, 1)
        self.assertEqual(summary.malformed_events, 1)
        self.assertEqual(int(df.loc[df["Bin ID"] == "BIN-B", "Malformed Events"].iloc[0]), 1)

    def test_operational_summary_and_empty_inputs(self) -> None:
        empty_summary, empty_df = compute_operational_summary([], [])
        self.assertEqual(empty_summary.total_readings, 0)
        self.assertIsNone(empty_summary.avg_fill_percent)
        self.assertIsNone(empty_summary.max_fill_percent)
        self.assertTrue(empty_df.empty)

        records = [
            _rec("BIN-A", 0, 40.0, BinStatus.NORMAL),
            _rec("BIN-A", 5, 80.0, BinStatus.FULL),
            _rec("BIN-A", 10, None, BinStatus.UNKNOWN, is_valid=False),
            _rec("BIN-B", 0, 60.0, BinStatus.WARNING),
        ]
        events = [
            _ev("e1", "n1", "BIN-A", NotificationType.COLLECTION_REQUIRED, 5),
        ]
        summary, op_df = compute_operational_summary(records, events)
        self.assertEqual(summary.total_readings, 4)
        self.assertEqual(summary.valid_readings, 3)
        self.assertEqual(summary.unknown_readings, 1)
        self.assertAlmostEqual(summary.avg_fill_percent or 0.0, 60.0, places=6)
        self.assertAlmostEqual(summary.max_fill_percent or 0.0, 80.0, places=6)
        self.assertEqual(summary.full_readings, 1)
        self.assertEqual(summary.warning_readings, 1)
        self.assertEqual(summary.total_cycles, 1)
        self.assertEqual(summary.unresolved_cycles, 1)
        self.assertEqual(
            op_df.loc[op_df["Bin ID"] == "BIN-A", "Most Recent Valid Fill %"].iloc[0],
            "80.0%",
        )

    def test_clamp_analytics_limit_validation(self) -> None:
        self.assertEqual(clamp_analytics_limit(5000), 2000)
        with self.assertRaises(ValueError):
            clamp_analytics_limit(0)
        with self.assertRaises(ValueError):
            clamp_analytics_limit(True)  # type: ignore[arg-type]


class TestRepositoryGlobalRangeAndDashboardCharts(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db = SQLiteDatabase(Path(self._tmp.name) / "analytics_test.db")
        self.assertTrue(self.db.initialize())
        self.tel_repo = TelemetryRepository(self.db)
        self.notif_repo = NotificationRepository(self.db)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_global_sql_range_query_limits_and_truncation(self) -> None:
        for i in range(5):
            self.tel_repo.insert(_rec("BIN-1" if i % 2 == 0 else "BIN-2", i * 5, 20.0 + i * 10, BinStatus.NORMAL))
        self.notif_repo.insert(_ev("ev1", "cid1", "BIN-1", NotificationType.COLLECTION_REQUIRED, 10))
        self.notif_repo.insert(_ev("ev2", "cid1", "BIN-1", NotificationType.COLLECTION_RESOLVED, 20, BinStatus.NORMAL, 10.0))

        # Global SQL range with limit pushed to SQL.
        subset = self.tel_repo.get_by_range(
            start_utc=_T0 + timedelta(minutes=5),
            end_utc=_T0 + timedelta(minutes=20),
            limit=2,
        )
        self.assertEqual(len(subset), 2)
        self.assertEqual(subset[0].reading_timestamp_utc, _T0 + timedelta(minutes=5))

        node = VirtualESP32Node("V-ESP32-P9")
        node.register_sensor("BIN-1", VirtualHCSR04Sensor(VirtualSensorConfig(bin_id="BIN-1", device_id="V-ESP32-P9", noise_enabled=False), 80.0))
        adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-1": 100.0}),
            distance_filter=MedianDistanceFilter(window_size=1),
            console_channel=ConsoleNotificationChannel(stream=io.StringIO()),
            database=self.db,
        )
        rows, truncated = adapter.get_analytics_telemetry(limit=3)
        self.assertEqual(len(rows), 3)
        self.assertTrue(truncated)

        notifs, n_trunc = adapter.get_analytics_notifications(bin_ids=["BIN-1"], limit=5)
        self.assertEqual(len(notifs), 2)
        self.assertFalse(n_trunc)

    def test_dashboard_renders_charts_and_filters_do_not_sample(self) -> None:
        node = VirtualESP32Node("V-ESP32-UI")
        node.register_sensor("BIN-1", VirtualHCSR04Sensor(VirtualSensorConfig(bin_id="BIN-1", device_id="V-ESP32-UI", noise_enabled=False), 12.0))
        node.register_sensor("BIN-2", VirtualHCSR04Sensor(VirtualSensorConfig(bin_id="BIN-2", device_id="V-ESP32-UI", noise_enabled=False), 50.0, failure_mode=SensorStatus.TIMEOUT))
        adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-1": 100.0, "BIN-2": 100.0}),
            distance_filter=MedianDistanceFilter(window_size=1),
            console_channel=ConsoleNotificationChannel(stream=io.StringIO()),
            database=self.db,
        )

        at = AppTest.from_file(_APP_PATH)
        at.session_state["dashboard_adapter"] = adapter
        at.run()
        self.assertFalse(at.exception)
        self.assertEqual(adapter.get_storage_summary()["telemetry_count"], 0)

        # Sample once -> live chart + historical trend + status dist + notification cycle chart render.
        next(b for b in at.button if "Sample / refresh" in b.label).click().run()
        self.assertFalse(at.exception)
        self.assertEqual(adapter.get_storage_summary()["telemetry_count"], 2)
        self.assertEqual(adapter.get_storage_summary()["notification_count"], 1)
        self.assertGreaterEqual(len(at.dataframe), 4)

        # Changing historical bin filter must NOT trigger sample_once().
        bin_select = next(sb for sb in at.selectbox if "Filter historical bin" in sb.label)
        bin_select.select("BIN-1").run()
        self.assertFalse(at.exception)
        self.assertEqual(adapter.get_storage_summary()["telemetry_count"], 2)


if __name__ == "__main__":
    unittest.main()
