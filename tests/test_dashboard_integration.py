"""End-to-end integration tests verifying Phase 2 -> 3 -> 4 -> 5 -> 6 dashboard flow.

Pipeline under test:
    VirtualHCSR04Sensor / VirtualESP32Node
        -> DistanceValidator
        -> MedianDistanceFilter
        -> MeasuredDistance
        -> FillLevelCalculator
        -> FillLevelResult
        -> BinStatusClassifier
        -> BinStatusResult
        -> PipelineDashboardAdapter
        -> BinSnapshot
        -> Streamlit UI (AppTest)
"""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from streamlit.testing.v1 import AppTest

from backend import (
    BinStatus,
    BinStatusClassifier,
    FillLevelCalculator,
    MedianDistanceFilter,
)
from dashboard import PipelineDashboardAdapter, build_default_adapter
from simulator import (
    SensorStatus,
    VirtualESP32Node,
    VirtualHCSR04Sensor,
    VirtualSensorConfig,
)

_APP_PATH = str(Path(__file__).resolve().parent.parent / "dashboard" / "app.py")


def _sensor(
    bin_id: str,
    device_id: str = "V-ESP32-INT",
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


class TestDashboardEndToEndIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._env_patch = mock.patch.dict(
            os.environ,
            {"SQLITE_DB_PATH": str(Path(self._tmpdir.name) / "test_integration.db")},
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_scenario_a_initial_four_bin_consistency_across_layers(self) -> None:
        adapter = build_default_adapter()
        snaps = adapter.sample_once()
        kpis = adapter.compute_kpis(snaps)
        df = adapter.to_dataframe(snaps)

        self.assertEqual(
            [(s.bin_id, s.status) for s in snaps],
            [
                ("BIN-001", BinStatus.NORMAL),
                ("BIN-002", BinStatus.WARNING),
                ("BIN-003", BinStatus.FULL),
                ("BIN-004", BinStatus.UNKNOWN),
            ],
        )
        self.assertEqual(kpis, {"total": 4, "normal": 1, "warning": 1, "full": 1, "unknown": 1})
        self.assertEqual(list(df["Status"]), ["NORMAL", "WARNING", "FULL", "UNKNOWN"])
        self.assertEqual(df.loc[df["Bin ID"] == "BIN-004", "Fill %"].iloc[0], "N/A")

        at = AppTest.from_file(_APP_PATH).run()
        sample_btn = next(b for b in at.button if "Sample / refresh" in b.label)
        sample_btn.click().run()
        self.assertFalse(at.exception)
        app_snaps = at.session_state["latest_snapshots"]
        self.assertEqual([s.status for s in app_snaps], [BinStatus.NORMAL, BinStatus.WARNING, BinStatus.FULL, BinStatus.UNKNOWN])
        # Live overview + per-bin operational summary + historical telemetry + historical notifications.
        self.assertEqual(len(at.dataframe), 4)

    def test_scenario_b_waste_accumulation_and_precision_preservation(self) -> None:
        node = VirtualESP32Node("V-ESP32-INT")
        sensor = _sensor("BIN-ACC", target_cm=80.0, depth_cm=100.0)
        node.register_sensor("BIN-ACC", sensor)

        adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-ACC": 100.0}),
            distance_filter=MedianDistanceFilter(window_size=1),
        )

        seq = []
        for dist in (80.0, 60.0, 45.0, 15.0):
            sensor.set_target_distance(dist)
            snap = adapter.sample_once()[0]
            seq.append((snap.filtered_distance_cm, snap.fill_percent, snap.status, snap.status_changed))

        expected = [
            (80.0, 20.0, BinStatus.NORMAL, False),
            (60.0, 40.0, BinStatus.NORMAL, False),
            (45.0, 55.0, BinStatus.WARNING, True),
            (15.0, 85.0, BinStatus.FULL, True),
        ]
        self.assertEqual(len(seq), len(expected))
        for actual, (exp_dist, exp_pct, exp_status, exp_changed) in zip(seq, expected):
            act_dist, act_pct, act_status, act_changed = actual
            self.assertEqual(act_dist, exp_dist)
            self.assertAlmostEqual(act_pct or 0.0, exp_pct, places=6)
            self.assertIs(act_status, exp_status)
            self.assertEqual(act_changed, exp_changed)

    def test_scenario_c_waste_disposal_respects_median_filter(self) -> None:
        node = VirtualESP32Node("V-ESP32-INT")
        sensor = _sensor("BIN-DISP", target_cm=10.0)
        node.register_sensor("BIN-DISP", sensor)

        adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-DISP": 100.0}),
            distance_filter=MedianDistanceFilter(window_size=5),
        )

        for _ in range(5):
            snap = adapter.sample_once()[0]
            self.assertIs(snap.status, BinStatus.FULL)

        sensor.set_target_distance(90.0)
        adapted = [adapter.sample_once()[0] for _ in range(4)]
        # Must NOT jump on sample 1 or 2 with window_size=5.
        self.assertEqual(
            [s.status for s in adapted],
            [BinStatus.FULL, BinStatus.FULL, BinStatus.NORMAL, BinStatus.NORMAL],
        )
        self.assertEqual([s.status_changed for s in adapted], [False, False, True, False])
        self.assertAlmostEqual(adapted[2].fill_percent or 0.0, 10.0, places=6)

    def test_scenario_d_exact_threshold_boundaries_through_adapter(self) -> None:
        from datetime import datetime, timezone
        from simulator import DistanceReading

        # VirtualHCSR04Sensor rounds to 0.01 cm; use a stub DistanceSensor to verify
        # sub-0.01 cm thresholds pass through validator -> filter -> calc -> classifier unchanged.
        class ExactDistanceSensor:
            def __init__(self) -> None:
                self.value = 50.000001

            def read_distance(self) -> DistanceReading:
                return DistanceReading(
                    bin_id="BIN-THR",
                    device_id="V-ESP32-INT",
                    source="virtual_esp32_hcsr04",
                    timestamp_utc=datetime.now(timezone.utc),
                    distance_cm=self.value,
                    is_valid=True,
                    status=SensorStatus.OK,
                )

        node = VirtualESP32Node("V-ESP32-INT")
        sensor = ExactDistanceSensor()
        node.register_sensor("BIN-THR", sensor)

        adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-THR": 100.0}),
            distance_filter=MedianDistanceFilter(window_size=1),
        )

        cases = [
            (50.000001, BinStatus.NORMAL),   # 49.999999%
            (50.0, BinStatus.WARNING),       # 50.0%
            (20.000001, BinStatus.WARNING),  # 79.999999%
            (20.0, BinStatus.FULL),          # 80.0%
        ]
        for dist, expected_status in cases:
            with self.subTest(dist=dist):
                sensor.value = dist
                snap = adapter.sample_once()[0]
                self.assertTrue(snap.is_valid)
                self.assertIs(snap.status, expected_status)

    def test_scenario_e_invalid_readings_preserve_history_and_recover(self) -> None:
        node = VirtualESP32Node("V-ESP32-INT")
        faulty = _sensor("BIN-F", target_cm=35.0)  # 65% WARNING
        healthy = _sensor("BIN-H", target_cm=75.0)  # 25% NORMAL
        node.register_sensor("BIN-F", faulty)
        node.register_sensor("BIN-H", healthy)

        clf = BinStatusClassifier()
        adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-F": 100.0, "BIN-H": 100.0}),
            classifier=clf,
        )

        init = {s.bin_id: s for s in adapter.sample_once()}
        self.assertIs(init["BIN-F"].status, BinStatus.WARNING)
        self.assertIs(init["BIN-H"].status, BinStatus.NORMAL)

        for mode in (SensorStatus.TIMEOUT, SensorStatus.SENSOR_UNAVAILABLE, SensorStatus.HARDWARE_ERROR):
            faulty.set_failure_mode(mode)
            snaps = {s.bin_id: s for s in adapter.sample_once()}
            self.assertIs(snaps["BIN-F"].status, BinStatus.UNKNOWN)
            self.assertIsNone(snaps["BIN-F"].fill_percent)
            self.assertIs(snaps["BIN-F"].previous_status, BinStatus.WARNING)
            self.assertFalse(snaps["BIN-F"].status_changed)
            self.assertIs(snaps["BIN-H"].status, BinStatus.NORMAL)

        faulty.set_failure_mode(None)
        faulty.set_target_distance(1.0)  # OUT_OF_RANGE
        snaps = {s.bin_id: s for s in adapter.sample_once()}
        self.assertIs(snaps["BIN-F"].status, BinStatus.UNKNOWN)
        self.assertIs(clf.get_last_status("BIN-F"), BinStatus.WARNING)

        faulty.set_target_distance(35.0)
        rec = {s.bin_id: s for s in adapter.sample_once()}
        self.assertTrue(rec["BIN-F"].is_valid)
        self.assertIs(rec["BIN-F"].status, BinStatus.WARNING)
        self.assertFalse(rec["BIN-F"].status_changed)

    def test_scenario_f_multi_bin_independent_depths_and_isolation(self) -> None:
        node = VirtualESP32Node("V-ESP32-FLEET")
        node.register_sensor("BIN-A", _sensor("BIN-A", "V-ESP32-FLEET", target_cm=60.0, depth_cm=120.0))  # 50% WARNING
        node.register_sensor("BIN-B", _sensor("BIN-B", "V-ESP32-FLEET", target_cm=20.0, depth_cm=80.0))   # 75% WARNING
        node.register_sensor("BIN-C", _sensor("BIN-C", "V-ESP32-FLEET", target_cm=10.0, depth_cm=100.0))  # 90% FULL

        adapter = PipelineDashboardAdapter(
            node=node,
            calculator=FillLevelCalculator({"BIN-A": 120.0, "BIN-B": 80.0}),  # BIN-C missing depth
        )
        snaps = {s.bin_id: s for s in adapter.sample_once()}
        self.assertTrue(snaps["BIN-A"].is_valid)
        self.assertAlmostEqual(snaps["BIN-A"].fill_percent or 0.0, 50.0, places=6)
        self.assertTrue(snaps["BIN-B"].is_valid)
        self.assertAlmostEqual(snaps["BIN-B"].fill_percent or 0.0, 75.0, places=6)
        self.assertFalse(snaps["BIN-C"].is_valid)
        self.assertIs(snaps["BIN-C"].status, BinStatus.UNKNOWN)
        self.assertIn("Unknown bin ID", snaps["BIN-C"].error_message or "")

    def test_scenario_g_session_sampling_and_reset_lifecycle(self) -> None:
        at = AppTest.from_file(_APP_PATH).run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.session_state["latest_snapshots"]), 0)

        adapter = at.session_state["dashboard_adapter"]
        sample_btn = next(b for b in at.button if "Sample / refresh" in b.label)
        sample_btn.click().run()
        first = at.session_state["latest_snapshots"]
        self.assertEqual(len(first), 4)

        at.run()
        self.assertIs(at.session_state["dashboard_adapter"], adapter)
        self.assertEqual(at.session_state["latest_snapshots"], first)

        reset_btn = next(b for b in at.button if "Reset pipeline history" in b.label)
        reset_btn.click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["latest_snapshots"], first)

        sample_btn = next(b for b in at.button if "Sample / refresh" in b.label)
        sample_btn.click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.session_state["latest_snapshots"]), 4)


if __name__ == "__main__":
    unittest.main()
