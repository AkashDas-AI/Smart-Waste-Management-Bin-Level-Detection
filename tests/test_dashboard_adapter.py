"""Independent unit tests for dashboard.data_adapter (UI-free)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from backend import (
    BinStatus,
    BinStatusClassifier,
    FillLevelCalculator,
    FillLevelResult,
    MedianDistanceFilter,
)
from dashboard import BinSnapshot, PipelineDashboardAdapter, build_default_adapter
from simulator import SensorStatus, VirtualESP32Node, VirtualHCSR04Sensor, VirtualSensorConfig


def _make_sensor(
    bin_id: str,
    device_id: str = "V-ESP32-TEST",
    target_cm: float = 50.0,
    failure_mode: SensorStatus | None = None,
) -> VirtualHCSR04Sensor:
    return VirtualHCSR04Sensor(
        VirtualSensorConfig(
            bin_id=bin_id,
            device_id=device_id,
            noise_enabled=False,
        ),
        initial_distance_cm=target_cm,
        failure_mode=failure_mode,
    )


class TestBinSnapshotContract(unittest.TestCase):
    def test_snapshot_fields_immutability_and_none_preservation(self) -> None:
        now = datetime.now(timezone.utc)
        snap = BinSnapshot(
            bin_id="BIN-001",
            device_id="V-ESP32-01",
            source="virtual_esp32_hcsr04",
            filtered_distance_cm=None,
            bin_depth_cm=100.0,
            fill_percent=None,
            status=BinStatus.UNKNOWN,
            previous_status=None,
            status_changed=False,
            is_valid=False,
            timestamp_utc=now,
            error_message="Sensor timeout.",
        )
        self.assertIsNone(snap.filtered_distance_cm)
        self.assertIsNone(snap.fill_percent)
        self.assertEqual(snap.timestamp_utc, now)
        self.assertEqual(snap.error_message, "Sensor timeout.")
        with self.assertRaises(FrozenInstanceError):
            snap.status = BinStatus.NORMAL  # type: ignore[misc]


class TestPipelineDashboardAdapter(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._env_patch = mock.patch.dict(
            os.environ,
            {"SQLITE_DB_PATH": str(Path(self._tmpdir.name) / "test_adapter.db")},
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def test_default_adapter_initial_state_does_not_sample(self) -> None:
        adapter = build_default_adapter()
        self.assertEqual(adapter.registered_bins, ("BIN-001", "BIN-002", "BIN-003", "BIN-004"))
        self.assertEqual(adapter.latest_snapshots, ())
        # Repeated reads of latest_snapshots must not trigger sampling.
        self.assertEqual(adapter.latest_snapshots, ())

    def test_sample_once_multiple_calls_and_kpis(self) -> None:
        adapter = build_default_adapter()
        first = adapter.sample_once()
        self.assertEqual(len(first), 4)
        self.assertEqual(adapter.latest_snapshots, tuple(first))

        kpis = adapter.compute_kpis(first)
        self.assertEqual(kpis, {"total": 4, "normal": 1, "warning": 1, "full": 1, "unknown": 1})

        second = adapter.sample_once()
        self.assertEqual(len(second), 4)
        self.assertEqual(adapter.latest_snapshots, tuple(second))
        # Timestamps should be timezone-aware UTC and non-decreasing.
        for s1, s2 in zip(first, second):
            self.assertEqual(s1.bin_id, s2.bin_id)
            self.assertGreaterEqual(s2.timestamp_utc, s1.timestamp_utc)

    def test_invalid_and_unavailable_readings_remain_unknown(self) -> None:
        node = VirtualESP32Node("V-ESP32-ERR")
        node.register_sensor("BIN-TO", _make_sensor("BIN-TO", "V-ESP32-ERR", failure_mode=SensorStatus.TIMEOUT))
        node.register_sensor("BIN-UNAV", _make_sensor("BIN-UNAV", "V-ESP32-ERR", failure_mode=SensorStatus.SENSOR_UNAVAILABLE))
        node.register_sensor("BIN-HW", _make_sensor("BIN-HW", "V-ESP32-ERR", failure_mode=SensorStatus.HARDWARE_ERROR))
        node.register_sensor("BIN-OOR", _make_sensor("BIN-OOR", "V-ESP32-ERR", target_cm=1.0))
        node.register_sensor("BIN-OK", _make_sensor("BIN-OK", "V-ESP32-ERR", target_cm=40.0))

        calc = FillLevelCalculator(
            {"BIN-TO": 100.0, "BIN-UNAV": 100.0, "BIN-HW": 100.0, "BIN-OOR": 100.0, "BIN-OK": 100.0}
        )
        adapter = PipelineDashboardAdapter(node=node, calculator=calc)
        snaps = {s.bin_id: s for s in adapter.sample_once()}

        for bad_id in ("BIN-TO", "BIN-UNAV", "BIN-HW", "BIN-OOR"):
            with self.subTest(bin_id=bad_id):
                snap = snaps[bad_id]
                self.assertFalse(snap.is_valid)
                self.assertIs(snap.status, BinStatus.UNKNOWN)
                self.assertIsNone(snap.fill_percent)
                self.assertIsNotNone(snap.error_message)

        self.assertTrue(snaps["BIN-OK"].is_valid)
        self.assertIs(snaps["BIN-OK"].status, BinStatus.WARNING)
        self.assertAlmostEqual(snaps["BIN-OK"].fill_percent or 0.0, 60.0, places=6)

    def test_adapter_isolates_unexpected_calculator_exception(self) -> None:
        class BrokenCalculator(FillLevelCalculator):
            def calculate(self, measurement):  # type: ignore[override]
                if measurement.bin_id == "BIN-CRASH":
                    raise RuntimeError("calc boom")
                return super().calculate(measurement)

        node = VirtualESP32Node("V-ESP32-ISO")
        node.register_sensor("BIN-CRASH", _make_sensor("BIN-CRASH", "V-ESP32-ISO", target_cm=50.0))
        node.register_sensor("BIN-GOOD", _make_sensor("BIN-GOOD", "V-ESP32-ISO", target_cm=80.0))

        calc = BrokenCalculator({"BIN-CRASH": 100.0, "BIN-GOOD": 100.0})
        adapter = PipelineDashboardAdapter(node=node, calculator=calc)
        snaps = {s.bin_id: s for s in adapter.sample_once()}

        self.assertFalse(snaps["BIN-CRASH"].is_valid)
        self.assertIs(snaps["BIN-CRASH"].status, BinStatus.UNKNOWN)
        self.assertIn("calc boom", snaps["BIN-CRASH"].error_message or "")
        self.assertTrue(snaps["BIN-GOOD"].is_valid)
        self.assertIs(snaps["BIN-GOOD"].status, BinStatus.NORMAL)

    def test_reset_pipeline_history_preserves_sensor_targets_and_does_not_sample(self) -> None:
        node = VirtualESP32Node("V-ESP32-RST")
        sensor = _make_sensor("BIN-1", "V-ESP32-RST", target_cm=10.0)
        node.register_sensor("BIN-1", sensor)

        flt = MedianDistanceFilter(window_size=5)
        clf = BinStatusClassifier()
        calc = FillLevelCalculator({"BIN-1": 100.0})
        adapter = PipelineDashboardAdapter(node=node, calculator=calc, classifier=clf, distance_filter=flt)

        # Prime full buffer with 10 cm (90% FULL).
        for _ in range(5):
            adapter.sample_once()
        prev_snaps = adapter.latest_snapshots

        # Change target to 90 cm (10% NORMAL) and reset pipeline history.
        sensor.set_target_distance(90.0)
        adapter.reset_pipeline_history()

        # Reset must NOT sample or alter sensor target.
        self.assertEqual(adapter.latest_snapshots, prev_snaps)
        self.assertEqual(sensor.target_distance_cm, 90.0)
        self.assertIsNone(clf.get_last_status("BIN-1"))

        # Next sample immediately reflects 90 cm (no old 10 cm buffer lag, no previous status).
        next_snap = adapter.sample_once()[0]
        self.assertEqual(next_snap.filtered_distance_cm, 90.0)
        self.assertIs(next_snap.status, BinStatus.NORMAL)
        self.assertIsNone(next_snap.previous_status)
        self.assertFalse(next_snap.status_changed)

    def test_to_dataframe_empty_and_populated_without_mutating_snapshots(self) -> None:
        empty_df = PipelineDashboardAdapter.to_dataframe([])
        self.assertEqual(len(empty_df), 0)
        self.assertIn("Bin ID", empty_df.columns)

        adapter = build_default_adapter()
        snaps = adapter.sample_once()
        before = list(snaps)
        df = adapter.to_dataframe(snaps)

        self.assertEqual(len(df), 4)
        self.assertEqual(list(df["Bin ID"]), ["BIN-001", "BIN-002", "BIN-003", "BIN-004"])
        self.assertEqual(df.loc[df["Bin ID"] == "BIN-004", "Status"].iloc[0], "UNKNOWN")
        self.assertEqual(df.loc[df["Bin ID"] == "BIN-004", "Fill %"].iloc[0], "N/A")
        self.assertEqual(df.loc[df["Bin ID"] == "BIN-004", "Filtered Distance (cm)"].iloc[0], "N/A")
        self.assertEqual(snaps, before)


if __name__ == "__main__":
    unittest.main()
