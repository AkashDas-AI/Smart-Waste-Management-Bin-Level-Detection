"""Deterministic integration tests for Phase 8 persistence and dashboard history.

Uses tempfile.TemporaryDirectory() exclusively — never writes to data/smart_waste.db.
"""

from __future__ import annotations

import io
from pathlib import Path
import tempfile
import unittest

from streamlit.testing.v1 import AppTest

from backend import BinStatus, FillLevelCalculator, MedianDistanceFilter
from dashboard import PipelineDashboardAdapter
from notifications import ConsoleNotificationChannel, NotificationType
from simulator import SensorStatus, VirtualESP32Node, VirtualHCSR04Sensor, VirtualSensorConfig
from storage import SQLiteDatabase

_APP_PATH = str(Path(__file__).resolve().parent.parent / "dashboard" / "app.py")


def _sensor(
    bin_id: str,
    target_cm: float = 50.0,
    noise: bool = False,
    failure_mode: SensorStatus | None = None,
) -> VirtualHCSR04Sensor:
    return VirtualHCSR04Sensor(
        VirtualSensorConfig(bin_id=bin_id, device_id="V-ESP32-P8", noise_enabled=noise),
        initial_distance_cm=target_cm,
        failure_mode=failure_mode,
    )


class TestPipelinePersistenceAndHistory(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "phase8_test.db"
        self.db = SQLiteDatabase(self.db_path)
        self.assertTrue(self.db.initialize())

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _adapter(self, node: VirtualESP32Node, depths: dict[str, float]) -> PipelineDashboardAdapter:
        return PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator(depths),
            distance_filter=MedianDistanceFilter(window_size=1),
            console_channel=ConsoleNotificationChannel(stream=io.StringIO()),
            database=self.db,
        )

    def test_sample_persists_valid_and_invalid_telemetry_and_notifications(self) -> None:
        node = VirtualESP32Node("V-ESP32-P8")
        s_full = _sensor("BIN-A", target_cm=10.0)  # 90% FULL
        s_bad = _sensor("BIN-B", target_cm=50.0, failure_mode=SensorStatus.TIMEOUT)
        node.register_sensor("BIN-A", s_full)
        node.register_sensor("BIN-B", s_bad)

        adapter = self._adapter(node, {"BIN-A": 100.0, "BIN-B": 100.0})
        adapter.sample_once()

        tel = adapter.get_historical_telemetry()
        self.assertEqual(len(tel), 2)
        by_bin = {r.bin_id: r for r in tel}
        self.assertTrue(by_bin["BIN-A"].is_valid)
        self.assertEqual(by_bin["BIN-A"].raw_distance_cm, 10.0)
        self.assertEqual(by_bin["BIN-A"].filtered_distance_cm, 10.0)
        self.assertFalse(by_bin["BIN-B"].is_valid)
        self.assertIsNone(by_bin["BIN-B"].raw_distance_cm)
        self.assertIsNone(by_bin["BIN-B"].fill_percent)

        # Resolve BIN-A -> both REQUIRED and RESOLVED persisted with shared correlation ID.
        s_full.set_target_distance(85.0)
        adapter.sample_once()
        notifs = adapter.get_historical_notifications()
        self.assertEqual(len(notifs), 2)
        types = {n.notification_type for n in notifs}
        self.assertEqual(types, {NotificationType.COLLECTION_REQUIRED, NotificationType.COLLECTION_RESOLVED})
        self.assertEqual(notifs[0].notification_id, notifs[1].notification_id)

        summary = adapter.get_storage_summary()
        self.assertEqual(summary["telemetry_count"], 4)
        self.assertEqual(summary["notification_count"], 2)

    def test_storage_failure_isolated_from_live_simulation(self) -> None:
        bad_db = SQLiteDatabase(self._tmp.name)  # points to directory -> unavailable
        self.assertFalse(bad_db.initialize())

        node = VirtualESP32Node("V-ESP32-P8")
        node.register_sensor("BIN-1", _sensor("BIN-1", target_cm=15.0))  # 85% FULL
        adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-1": 100.0}),
            distance_filter=MedianDistanceFilter(window_size=1),
            console_channel=ConsoleNotificationChannel(stream=io.StringIO()),
            database=bad_db,
        )

        snaps = adapter.sample_once()
        self.assertEqual(len(snaps), 1)
        self.assertTrue(snaps[0].is_valid)
        self.assertIs(snaps[0].status, BinStatus.FULL)
        self.assertEqual(len(adapter.active_notifications), 1)
        self.assertFalse(adapter.storage_available)
        self.assertIsNotNone(adapter.last_storage_error)

    def test_dashboard_history_empty_sample_rerun_and_unavailable_states(self) -> None:
        node = VirtualESP32Node("V-ESP32-UI")
        node.register_sensor("BIN-1", _sensor("BIN-1", target_cm=12.0))
        adapter = self._adapter(node, {"BIN-1": 100.0})

        at = AppTest.from_file(_APP_PATH)
        at.session_state["dashboard_adapter"] = adapter
        at.run()

        self.assertFalse(at.exception)
        # Empty DB initially; no sample triggered by viewing history.
        self.assertEqual(adapter.get_storage_summary()["telemetry_count"], 0)
        self.assertTrue(any("empty" in getattr(i, "title", "").lower() for i in at.info))

        # Sample once -> persisted and displayed in historical dataframes.
        next(b for b in at.button if "Sample / refresh" in b.label).click().run()
        self.assertFalse(at.exception)
        self.assertEqual(adapter.get_storage_summary()["telemetry_count"], 1)
        self.assertEqual(adapter.get_storage_summary()["notification_count"], 1)
        self.assertGreaterEqual(len(at.dataframe), 3)  # live + hist telemetry + hist notif

        # Ordinary rerun must NOT write extra rows.
        at.run()
        self.assertEqual(adapter.get_storage_summary()["telemetry_count"], 1)

        # Unavailable DB renders explicit error banner (not misleading empty state).
        bad_db = SQLiteDatabase(self._tmp.name)
        bad_db.initialize()
        bad_adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-1": 100.0}),
            console_channel=ConsoleNotificationChannel(stream=io.StringIO()),
            database=bad_db,
        )
        at2 = AppTest.from_file(_APP_PATH)
        at2.session_state["dashboard_adapter"] = bad_adapter
        at2.run()
        self.assertFalse(at2.exception)
        self.assertTrue(any("unavailable" in getattr(e, "title", "").lower() for e in at2.error))


if __name__ == "__main__":
    unittest.main()
