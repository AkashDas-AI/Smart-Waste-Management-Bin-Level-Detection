"""Focused implementation tests for Phase 7 waste collection notifications."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
import io
from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest

from backend import BinStatus, BinStatusResult, FillLevelCalculator
from dashboard import PipelineDashboardAdapter
from notifications import (
    ConsoleNotificationChannel,
    NotificationEngine,
    NotificationEvent,
    NotificationType,
)
from simulator import VirtualESP32Node, VirtualHCSR04Sensor, VirtualSensorConfig

_APP_PATH = str(Path(__file__).resolve().parent.parent / "dashboard" / "app.py")


def _status(
    status: BinStatus = BinStatus.FULL,
    bin_id: str = "BIN-001",
    fill_percent: float | None = 85.0,
    is_valid: bool = True,
    previous_status: BinStatus | None = None,
    status_changed: bool = False,
    error_message: str | None = None,
) -> BinStatusResult:
    return BinStatusResult(
        bin_id=bin_id,
        fill_percent=fill_percent if is_valid else None,
        status=status if is_valid else BinStatus.UNKNOWN,
        is_valid=is_valid,
        previous_status=previous_status,
        status_changed=status_changed if is_valid else False,
        timestamp_utc=datetime.now(timezone.utc),
        error_message=error_message,
    )


class TestNotificationsImplementation(unittest.TestCase):
    def test_event_immutability(self) -> None:
        engine = NotificationEngine()
        ev = engine.process(_status(BinStatus.FULL, fill_percent=90.0))
        assert ev is not None
        with self.assertRaises(FrozenInstanceError):
            ev.message = "mutated"  # type: ignore[misc]

    def test_lifecycle_duplicate_suppression_and_correlation_id(self) -> None:
        engine = NotificationEngine()

        self.assertIsNone(engine.process(_status(BinStatus.NORMAL, fill_percent=20.0)))
        self.assertIsNone(engine.process(_status(BinStatus.WARNING, fill_percent=60.0)))

        # Initial FULL creates COLLECTION_REQUIRED.
        req = engine.process(_status(BinStatus.FULL, fill_percent=85.0))
        assert req is not None
        self.assertIs(req.notification_type, NotificationType.COLLECTION_REQUIRED)
        self.assertEqual(len(engine.active_notifications), 1)

        # Repeated FULL suppresses duplicate.
        self.assertIsNone(engine.process(_status(BinStatus.FULL, fill_percent=92.0)))

        # UNKNOWN preserves active notification without resolving.
        self.assertIsNone(engine.process(_status(BinStatus.UNKNOWN, is_valid=False, error_message="timeout")))
        self.assertEqual(len(engine.active_notifications), 1)

        # UNKNOWN -> FULL suppresses duplicate while active.
        self.assertIsNone(engine.process(_status(BinStatus.FULL, fill_percent=88.0)))

        # FULL -> WARNING emits COLLECTION_RESOLVED referencing same notification_id.
        res = engine.process(_status(BinStatus.WARNING, fill_percent=65.0))
        assert res is not None
        self.assertIs(res.notification_type, NotificationType.COLLECTION_RESOLVED)
        self.assertEqual(res.notification_id, req.notification_id)
        self.assertNotEqual(res.event_id, req.event_id)
        self.assertEqual(len(engine.active_notifications), 0)

        # Later FULL creates a new notification with a new correlation ID.
        req2 = engine.process(_status(BinStatus.FULL, fill_percent=82.0))
        assert req2 is not None
        self.assertNotEqual(req2.notification_id, req.notification_id)

    def test_multi_bin_independence(self) -> None:
        engine = NotificationEngine()
        ev_a = engine.process(_status(BinStatus.FULL, bin_id="BIN-A", fill_percent=85.0))
        self.assertIsNotNone(ev_a)
        self.assertIsNone(engine.process(_status(BinStatus.NORMAL, bin_id="BIN-B", fill_percent=30.0)))
        self.assertEqual(len(engine.active_notifications), 1)
        self.assertIsNotNone(engine.get_active_notification("BIN-A"))
        self.assertIsNone(engine.get_active_notification("BIN-B"))

    def test_console_channel_formatting_and_error_isolation(self) -> None:
        engine = NotificationEngine()
        ev = engine.process(_status(BinStatus.FULL, bin_id="BIN-CON", fill_percent=84.5))
        assert ev is not None

        buf = io.StringIO()
        ch = ConsoleNotificationChannel(stream=buf)
        self.assertTrue(ch.send(ev))
        out = buf.getvalue()
        self.assertIn("COLLECTION_REQUIRED", out)
        self.assertIn("BIN-CON", out)
        self.assertIn("84.5%", out)

        class BrokenStream(io.TextIOBase):
            def write(self, s: str) -> int:
                raise OSError("broken pipe")

        bad_ch = ConsoleNotificationChannel(stream=BrokenStream())
        self.assertFalse(bad_ch.send(ev))
        self.assertIn("broken pipe", bad_ch.last_error or "")
        # Engine state remains intact despite console failure.
        self.assertIsNotNone(engine.get_active_notification("BIN-CON"))

    def test_adapter_shared_delivery_and_no_rerun_duplicates(self) -> None:
        buf = io.StringIO()
        node = VirtualESP32Node("V-ESP32-N")
        node.register_sensor(
            "BIN-FULL",
            VirtualHCSR04Sensor(VirtualSensorConfig(bin_id="BIN-FULL", device_id="V-ESP32-N", noise_enabled=False), 10.0),
        )
        adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-FULL": 100.0}),
            console_channel=ConsoleNotificationChannel(stream=buf),
        )
        adapter.sample_once()
        adapter.sample_once()  # Still FULL -> suppressed!
        self.assertEqual(len(adapter.active_notifications), 1)
        self.assertEqual(len(adapter.notification_history), 1)
        self.assertEqual(len(buf.getvalue().strip().splitlines()), 1)

        # AppTest ordinary reruns must not duplicate notification events.
        at = AppTest.from_file(_APP_PATH).run()
        sample_btn = next(b for b in at.button if "Sample / refresh" in b.label)
        sample_btn.click().run()
        app_adapter = at.session_state["dashboard_adapter"]
        before_count = len(app_adapter.notification_history)
        self.assertEqual(before_count, 1)  # BIN-003 is FULL
        at.run()
        self.assertEqual(len(app_adapter.notification_history), before_count)


if __name__ == "__main__":
    unittest.main()
