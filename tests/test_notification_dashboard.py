"""Independent dashboard & adapter notification tests (Phase 7 Task 3)."""

from __future__ import annotations

import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from streamlit.testing.v1 import AppTest

from backend import BinStatus, FillLevelCalculator, MedianDistanceFilter
from dashboard import PipelineDashboardAdapter
from notifications import ConsoleNotificationChannel, NotificationType
from simulator import SensorStatus, VirtualESP32Node, VirtualHCSR04Sensor, VirtualSensorConfig

_APP_PATH = str(Path(__file__).resolve().parent.parent / "dashboard" / "app.py")


def _sensor(bin_id: str, device_id: str = "V-ESP32-ND", target_cm: float = 10.0) -> VirtualHCSR04Sensor:
    return VirtualHCSR04Sensor(
        VirtualSensorConfig(bin_id=bin_id, device_id=device_id, noise_enabled=False),
        initial_distance_cm=target_cm,
    )


class TestNotificationDashboard(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._env_patch = mock.patch.dict(
            os.environ,
            {"SQLITE_DB_PATH": str(Path(self._tmpdir.name) / "test_notif_dash.db")},
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_initial_load_emits_no_notifications(self) -> None:
        at = AppTest.from_file(_APP_PATH).run()
        self.assertFalse(at.exception)
        adapter = at.session_state["dashboard_adapter"]
        self.assertEqual(adapter.active_notifications, ())
        self.assertEqual(adapter.notification_history, ())

    def test_shared_delivery_and_console_failure_keeps_dashboard_event(self) -> None:
        class BrokenStream(io.TextIOBase):
            def write(self, s: str) -> int:
                raise OSError("stdout unavailable")

        node = VirtualESP32Node("V-ESP32-ND")
        s_full = _sensor("BIN-F", target_cm=10.0)  # 90% FULL
        s_norm = _sensor("BIN-N", target_cm=80.0)  # 20% NORMAL
        node.register_sensor("BIN-F", s_full)
        node.register_sensor("BIN-N", s_norm)

        adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-F": 100.0, "BIN-N": 100.0}),
            distance_filter=MedianDistanceFilter(window_size=1),
            console_channel=ConsoleNotificationChannel(stream=BrokenStream()),
        )
        adapter.sample_once()
        self.assertIsNotNone(adapter.console_channel.last_error)
        self.assertEqual(len(adapter.active_notifications), 1)
        self.assertEqual(adapter.active_notifications[0].bin_id, "BIN-F")

        # UNKNOWN preserves active notification in adapter.
        s_full.set_failure_mode(SensorStatus.TIMEOUT)
        adapter.sample_once()
        self.assertEqual(len(adapter.active_notifications), 1)
        self.assertEqual(adapter.active_notifications[0].bin_id, "BIN-F")

        # Resolve and verify shared correlation ID.
        s_full.set_failure_mode(None)
        s_full.set_target_distance(70.0)
        adapter.sample_once()
        self.assertEqual(len(adapter.active_notifications), 0)
        self.assertEqual(len(adapter.resolved_notifications), 1)
        self.assertEqual(
            adapter.resolved_notifications[0].notification_id,
            adapter.notification_history[0].notification_id,
        )

    def test_app_displays_active_and_resolved_notifications_and_no_rerun_console_repeat(self) -> None:
        buf = io.StringIO()
        node = VirtualESP32Node("V-ESP32-UI")
        sensor = _sensor("BIN-UI", "V-ESP32-UI", target_cm=10.0)  # 90% FULL
        node.register_sensor("BIN-UI", sensor)

        custom_adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-UI": 100.0}),
            distance_filter=MedianDistanceFilter(window_size=1),
            console_channel=ConsoleNotificationChannel(stream=buf),
        )

        at = AppTest.from_file(_APP_PATH)
        at.session_state["dashboard_adapter"] = custom_adapter
        at.run()

        # Sample FULL -> 1 active alert, 1 console line.
        next(b for b in at.button if "Sample / refresh" in b.label).click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(custom_adapter.active_notifications), 1)
        self.assertEqual(len(buf.getvalue().strip().splitlines()), 1)
        self.assertTrue(any("BIN-UI" in e.value for e in at.error))

        # Ordinary rerun must NOT repeat console output or generate events.
        at.run()
        self.assertEqual(len(buf.getvalue().strip().splitlines()), 1)
        self.assertEqual(len(custom_adapter.notification_history), 1)

        # Reset pipeline history must NOT clear active notifications.
        next(b for b in at.button if "Reset pipeline history" in b.label).click().run()
        self.assertEqual(len(custom_adapter.active_notifications), 1)

        # Empty bin -> resolved notification appears in expander with matching correlation ID.
        sensor.set_target_distance(90.0)
        next(b for b in at.button if "Sample / refresh" in b.label).click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(custom_adapter.active_notifications), 0)
        self.assertEqual(len(custom_adapter.resolved_notifications), 1)
        self.assertEqual(len(at.expander), 1)
        self.assertEqual(
            custom_adapter.resolved_notifications[0].notification_type,
            NotificationType.COLLECTION_RESOLVED,
        )
        self.assertEqual(len(buf.getvalue().strip().splitlines()), 2)

        # Ordinary rerun still does not replay console output.
        at.run()
        self.assertEqual(len(buf.getvalue().strip().splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
