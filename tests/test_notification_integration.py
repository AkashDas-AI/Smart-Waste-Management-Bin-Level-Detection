"""End-to-end integration tests for Phase 2 -> 3 -> 4 -> 5 -> 6 -> 7.

Pipeline under test:
    VirtualHCSR04Sensor / VirtualESP32Node
        -> DistanceValidator
        -> MedianDistanceFilter
        -> MeasuredDistance
        -> FillLevelCalculator
        -> FillLevelResult
        -> BinStatusClassifier
        -> BinStatusResult
        -> NotificationEngine
        -> Shared NotificationEvent
        -> ConsoleNotificationChannel + Streamlit Dashboard (AppTest)
"""

from __future__ import annotations

from datetime import datetime, timezone
import io
from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest

from backend import BinStatus, FillLevelCalculator, MedianDistanceFilter
from dashboard import PipelineDashboardAdapter
from notifications import (
    ConsoleNotificationChannel,
    NotificationEngine,
    NotificationType,
)
from simulator import SensorStatus, VirtualESP32Node, VirtualHCSR04Sensor, VirtualSensorConfig

_APP_PATH = str(Path(__file__).resolve().parent.parent / "dashboard" / "app.py")


def _sensor(
    bin_id: str,
    device_id: str = "V-ESP32-NI",
    target_cm: float = 100.0,
    depth_cm: float = 100.0,
    failure_mode: SensorStatus | None = None,
) -> VirtualHCSR04Sensor:
    return VirtualHCSR04Sensor(
        VirtualSensorConfig(
            bin_id=bin_id,
            device_id=device_id,
            bin_depth_cm=depth_cm,
            noise_enabled=False,
        ),
        initial_distance_cm=target_cm,
        failure_mode=failure_mode,
    )


def _make_adapter(
    node: VirtualESP32Node,
    depths: dict[str, float],
    stream: io.TextIOBase,
    window_size: int = 5,
    gen_ts: datetime | None = None,
) -> PipelineDashboardAdapter:
    fixed_ts = gen_ts or datetime(2026, 12, 29, 4, 0, 0, tzinfo=timezone.utc)
    ids = iter(f"id-{i}" for i in range(1, 100))
    return PipelineDashboardAdapter(
        node=node,
        calculator=FillLevelCalculator(depths),
        distance_filter=MedianDistanceFilter(window_size=window_size),
        notification_engine=NotificationEngine(
            clock_fn=lambda: fixed_ts,
            id_fn=lambda: next(ids),
        ),
        console_channel=ConsoleNotificationChannel(stream=stream),
    )


class TestNotificationEndToEndIntegration(unittest.TestCase):
    def test_scenario_a_initial_four_bin_notification_state(self) -> None:
        buf = io.StringIO()
        node = VirtualESP32Node("V-ESP32-NI")
        node.register_sensor("BIN-001", _sensor("BIN-001", target_cm=72.0))  # NORMAL
        node.register_sensor("BIN-002", _sensor("BIN-002", target_cm=38.0))  # WARNING
        node.register_sensor("BIN-003", _sensor("BIN-003", target_cm=14.0))  # FULL
        node.register_sensor("BIN-004", _sensor("BIN-004", target_cm=50.0, failure_mode=SensorStatus.TIMEOUT))

        adapter = _make_adapter(
            node,
            {"BIN-001": 100.0, "BIN-002": 100.0, "BIN-003": 100.0, "BIN-004": 100.0},
            buf,
        )
        snaps = adapter.sample_once()
        kpis = adapter.compute_kpis(snaps)
        self.assertEqual(kpis, {"total": 4, "normal": 1, "warning": 1, "full": 1, "unknown": 1})
        self.assertEqual(len(adapter.active_notifications), 1)
        ev = adapter.active_notifications[0]
        self.assertEqual(ev.bin_id, "BIN-003")
        self.assertIs(ev.notification_type, NotificationType.COLLECTION_REQUIRED)
        self.assertEqual(ev.source, "virtual_esp32_hcsr04")
        lines = buf.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn("BIN-003", lines[0])
        self.assertIn(ev.notification_id[:8], lines[0])

    def test_scenario_b_waste_accumulation_triggers_single_alert(self) -> None:
        buf = io.StringIO()
        node = VirtualESP32Node("V-ESP32-NI")
        sensor = _sensor("BIN-ACC", target_cm=80.0)
        node.register_sensor("BIN-ACC", sensor)

        adapter = _make_adapter(node, {"BIN-ACC": 100.0}, buf, window_size=1)

        # NORMAL (20%) & WARNING (60%) -> no notification.
        sensor.set_target_distance(80.0)
        adapter.sample_once()
        sensor.set_target_distance(40.0)
        adapter.sample_once()
        self.assertEqual(adapter.notification_history, ())
        self.assertEqual(buf.getvalue(), "")

        # FULL (85%) -> one shared event delivered to console and dashboard.
        sensor.set_target_distance(15.0)
        snap = adapter.sample_once()[0]
        self.assertIs(snap.status, BinStatus.FULL)
        self.assertEqual(len(adapter.active_notifications), 1)
        ev = adapter.active_notifications[0]
        self.assertEqual(ev.bin_id, "BIN-ACC")
        self.assertAlmostEqual(ev.fill_percent or 0.0, 85.0, places=6)
        self.assertEqual(ev.reading_timestamp_utc, snap.timestamp_utc)
        self.assertEqual(len(buf.getvalue().strip().splitlines()), 1)

    def test_scenario_c_full_persistence_and_no_rerun_duplicates(self) -> None:
        buf = io.StringIO()
        node = VirtualESP32Node("V-ESP32-NI")
        node.register_sensor("BIN-FULL", _sensor("BIN-FULL", target_cm=10.0))
        adapter = _make_adapter(node, {"BIN-FULL": 100.0}, buf, window_size=1)

        at = AppTest.from_file(_APP_PATH)
        at.session_state["dashboard_adapter"] = adapter
        at.run()

        for _ in range(3):
            next(b for b in at.button if "Sample / refresh" in b.label).click().run()
        at.run()  # Ordinary rerun.

        self.assertFalse(at.exception)
        self.assertEqual(len(adapter.active_notifications), 1)
        self.assertEqual(len(adapter.notification_history), 1)
        self.assertEqual(len(buf.getvalue().strip().splitlines()), 1)

    def test_scenario_d_collection_and_resolution_respects_median_filter(self) -> None:
        buf = io.StringIO()
        node = VirtualESP32Node("V-ESP32-NI")
        sensor = _sensor("BIN-DISP", target_cm=10.0)
        node.register_sensor("BIN-DISP", sensor)
        adapter = _make_adapter(node, {"BIN-DISP": 100.0}, buf, window_size=5)

        for _ in range(5):
            adapter.sample_once()
        self.assertEqual(len(adapter.active_notifications), 1)
        original_req = adapter.active_notifications[0]

        sensor.set_target_distance(90.0)
        # First two samples still median to 10.0 cm (FULL).
        adapter.sample_once()
        adapter.sample_once()
        self.assertEqual(len(adapter.active_notifications), 1)
        self.assertEqual(len(adapter.resolved_notifications), 0)

        # Third sample adapts to 90.0 cm (10.0% NORMAL) -> emits COLLECTION_RESOLVED.
        adapter.sample_once()
        self.assertEqual(len(adapter.active_notifications), 0)
        self.assertEqual(len(adapter.resolved_notifications), 1)
        resolved = adapter.resolved_notifications[0]
        self.assertEqual(resolved.notification_id, original_req.notification_id)
        self.assertNotEqual(resolved.event_id, original_req.event_id)
        self.assertIs(original_req.notification_type, NotificationType.COLLECTION_REQUIRED)
        self.assertEqual(len(buf.getvalue().strip().splitlines()), 2)

    def test_scenario_e_unknown_preserves_and_recovers_properly(self) -> None:
        buf = io.StringIO()
        node = VirtualESP32Node("V-ESP32-NI")
        sensor = _sensor("BIN-REC", target_cm=12.0)
        node.register_sensor("BIN-REC", sensor)
        adapter = _make_adapter(node, {"BIN-REC": 100.0}, buf, window_size=1)

        adapter.sample_once()
        req = adapter.active_notifications[0]

        sensor.set_failure_mode(SensorStatus.TIMEOUT)
        adapter.sample_once()
        self.assertEqual(len(adapter.active_notifications), 1)
        self.assertEqual(len(adapter.resolved_notifications), 0)

        # Recover to FULL -> no duplicate.
        sensor.set_failure_mode(None)
        sensor.set_target_distance(14.0)
        adapter.sample_once()
        self.assertEqual(len(adapter.active_notifications), 1)
        self.assertEqual(len(adapter.notification_history), 1)

        # Recover to WARNING -> resolves original notification.
        sensor.set_target_distance(35.0)
        adapter.sample_once()
        self.assertEqual(len(adapter.active_notifications), 0)
        self.assertEqual(len(adapter.resolved_notifications), 1)
        self.assertEqual(adapter.resolved_notifications[0].notification_id, req.notification_id)

    def test_scenario_f_multi_bin_independence(self) -> None:
        buf = io.StringIO()
        node = VirtualESP32Node("V-ESP32-NI")
        s_a = _sensor("BIN-A", target_cm=12.0, depth_cm=120.0)  # 90% FULL
        s_b = _sensor("BIN-B", target_cm=10.0, depth_cm=80.0)   # 87.5% FULL
        s_c = _sensor("BIN-C", target_cm=50.0, depth_cm=100.0, failure_mode=SensorStatus.SENSOR_UNAVAILABLE)
        node.register_sensor("BIN-A", s_a)
        node.register_sensor("BIN-B", s_b)
        node.register_sensor("BIN-C", s_c)

        adapter = _make_adapter(node, {"BIN-A": 120.0, "BIN-B": 80.0, "BIN-C": 100.0}, buf, window_size=1)
        adapter.sample_once()
        self.assertEqual(len(adapter.active_notifications), 2)
        ev_a, ev_b = adapter.active_notifications
        self.assertNotEqual(ev_a.notification_id, ev_b.notification_id)

        # Resolve BIN-A only; BIN-B stays active.
        s_a.set_target_distance(90.0)
        adapter.sample_once()
        self.assertEqual([e.bin_id for e in adapter.active_notifications], ["BIN-B"])
        self.assertEqual([e.bin_id for e in adapter.resolved_notifications], ["BIN-A"])

    def test_scenario_g_repeated_collection_cycles(self) -> None:
        buf = io.StringIO()
        node = VirtualESP32Node("V-ESP32-NI")
        sensor = _sensor("BIN-CYC", target_cm=80.0)
        node.register_sensor("BIN-CYC", sensor)
        adapter = _make_adapter(node, {"BIN-CYC": 100.0}, buf, window_size=1)

        for dist in (80.0, 40.0, 10.0, 35.0, 90.0, 12.0):
            sensor.set_target_distance(dist)
            adapter.sample_once()

        hist = adapter.notification_history
        self.assertEqual(
            [e.notification_type for e in hist],
            [
                NotificationType.COLLECTION_REQUIRED,
                NotificationType.COLLECTION_RESOLVED,
                NotificationType.COLLECTION_REQUIRED,
            ],
        )
        self.assertEqual(hist[0].notification_id, hist[1].notification_id)
        self.assertNotEqual(hist[2].notification_id, hist[0].notification_id)

    def test_scenario_h_console_failure_isolation(self) -> None:
        class BrokenStream(io.TextIOBase):
            def write(self, s: str) -> int:
                raise OSError("console down")

        node = VirtualESP32Node("V-ESP32-NI")
        node.register_sensor("BIN-1", _sensor("BIN-1", target_cm=10.0))
        node.register_sensor("BIN-2", _sensor("BIN-2", target_cm=15.0))
        adapter = _make_adapter(node, {"BIN-1": 100.0, "BIN-2": 100.0}, BrokenStream(), window_size=1)

        adapter.sample_once()
        self.assertEqual(len(adapter.active_notifications), 2)
        self.assertIsNotNone(adapter.console_channel.last_error)
        self.assertEqual(len(adapter.notification_history), 2)


if __name__ == "__main__":
    unittest.main()
