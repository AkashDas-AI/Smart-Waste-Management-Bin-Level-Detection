"""Deterministic unit tests for the Phase 3 distance measurement pipeline."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
import unittest

from backend import (
    DistanceValidator,
    MeasuredDistance,
    MeasurementRunner,
    MedianDistanceFilter,
)
from simulator import (
    DistanceReading,
    SensorStatus,
    VirtualESP32Node,
    VirtualHCSR04Sensor,
    VirtualSensorConfig,
)


def _make_raw(
    distance_cm: float | None = 50.0,
    is_valid: bool = True,
    status: SensorStatus = SensorStatus.OK,
    bin_id: str = "BIN-001",
    error_message: str | None = None,
) -> DistanceReading:
    return DistanceReading(
        bin_id=bin_id,
        device_id="V-ESP32-01",
        source="virtual_esp32_hcsr04",
        timestamp_utc=datetime.now(timezone.utc),
        distance_cm=distance_cm,
        is_valid=is_valid,
        status=status,
        error_message=error_message,
    )


class TestMeasuredDistance(unittest.TestCase):
    def test_valid_result_construction_and_immutability(self) -> None:
        result = MeasuredDistance(
            bin_id="BIN-001",
            device_id="V-ESP32-01",
            source="virtual_esp32_hcsr04",
            timestamp_utc=datetime.now(timezone.utc),
            raw_distance_cm=42.5,
            filtered_distance_cm=41.0,
            is_valid=True,
            status=SensorStatus.OK,
            filter_name="median",
            filter_window_size=5,
            filter_sample_count=3,
        )
        self.assertEqual(result.raw_distance_cm, 42.5)
        self.assertEqual(result.filtered_distance_cm, 41.0)
        with self.assertRaises(FrozenInstanceError):
            result.raw_distance_cm = 10.0  # type: ignore[misc]

    def test_invalid_result_construction(self) -> None:
        result = MeasuredDistance(
            bin_id="BIN-001",
            device_id="V-ESP32-01",
            source="virtual_esp32_hcsr04",
            timestamp_utc=datetime.now(timezone.utc),
            raw_distance_cm=1.0,
            filtered_distance_cm=None,
            is_valid=False,
            status=SensorStatus.OUT_OF_RANGE,
            filter_name="median",
            filter_window_size=5,
            filter_sample_count=0,
            error_message="Below min range.",
        )
        self.assertFalse(result.is_valid)
        self.assertIsNone(result.filtered_distance_cm)

    def test_timestamp_and_consistency_checks(self) -> None:
        naive = datetime(2026, 12, 29, 3, 0, 0)
        with self.assertRaises(ValueError):
            MeasuredDistance("BIN-001", "D", "s", naive, 10.0, 10.0, True, SensorStatus.OK, "median", 5, 1)
        now = datetime.now(timezone.utc)
        with self.assertRaises(ValueError):
            MeasuredDistance("BIN-001", "D", "s", now, 10.0, 10.0, False, SensorStatus.TIMEOUT, "median", 5, 0, "t")
        with self.assertRaises(ValueError):
            MeasuredDistance("BIN-001", "D", "s", now, 10.0, None, True, SensorStatus.OK, "median", 5, 1)


class TestDistanceValidator(unittest.TestCase):
    def setUp(self) -> None:
        self.validator = DistanceValidator(min_distance_cm=2.0, max_distance_cm=400.0)

    def test_valid_boundary_measurements(self) -> None:
        for val in (2.0, 10.0, 400.0):
            with self.subTest(val=val):
                out = self.validator.validate(_make_raw(distance_cm=val))
                self.assertTrue(out.is_valid)
                self.assertIs(out.status, SensorStatus.OK)
                self.assertEqual(out.distance_cm, val)

    def test_out_of_range_values_not_clamped(self) -> None:
        for bad in (1.5, 405.0):
            with self.subTest(bad=bad):
                raw = _make_raw(distance_cm=bad, is_valid=True, status=SensorStatus.OK)
                out = self.validator.validate(raw)
                self.assertFalse(out.is_valid)
                self.assertIs(out.status, SensorStatus.OUT_OF_RANGE)
                self.assertEqual(out.distance_cm, bad)

    def test_preserves_original_error_details(self) -> None:
        raw = _make_raw(
            distance_cm=None,
            is_valid=False,
            status=SensorStatus.TIMEOUT,
            error_message="Echo timed out.",
        )
        out = self.validator.validate(raw)
        self.assertFalse(out.is_valid)
        self.assertIs(out.status, SensorStatus.TIMEOUT)
        self.assertEqual(out.error_message, "Echo timed out.")

    def test_non_finite_and_missing_distance_via_bypassed_reading(self) -> None:
        for bad in (float("nan"), float("inf"), None):
            with self.subTest(bad=bad):
                raw = object.__new__(DistanceReading)
                object.__setattr__(raw, "bin_id", "BIN-001")
                object.__setattr__(raw, "device_id", "V-ESP32-01")
                object.__setattr__(raw, "source", "virtual_esp32_hcsr04")
                object.__setattr__(raw, "timestamp_utc", datetime.now(timezone.utc))
                object.__setattr__(raw, "distance_cm", bad)
                object.__setattr__(raw, "is_valid", True)
                object.__setattr__(raw, "status", SensorStatus.OK)
                object.__setattr__(raw, "error_message", None)
                out = self.validator.validate(raw)
                self.assertFalse(out.is_valid)
                self.assertIs(out.status, SensorStatus.HARDWARE_ERROR)
                self.assertIsNone(out.distance_cm)

    def test_invalid_status_combination_and_naive_timestamp(self) -> None:
        raw = object.__new__(DistanceReading)
        object.__setattr__(raw, "bin_id", "BIN-001")
        object.__setattr__(raw, "device_id", "V-ESP32-01")
        object.__setattr__(raw, "source", "virtual_esp32_hcsr04")
        object.__setattr__(raw, "timestamp_utc", datetime(2026, 12, 29, 3, 0, 0))
        object.__setattr__(raw, "distance_cm", 20.0)
        object.__setattr__(raw, "is_valid", True)
        object.__setattr__(raw, "status", SensorStatus.OK)
        object.__setattr__(raw, "error_message", None)
        out = self.validator.validate(raw)
        self.assertFalse(out.is_valid)
        self.assertIs(out.status, SensorStatus.HARDWARE_ERROR)


class TestMedianDistanceFilter(unittest.TestCase):
    def test_default_window_and_invalid_window_rejection(self) -> None:
        self.assertEqual(MedianDistanceFilter().window_size, 5)
        for bad in (0, -1, 2, 4, True):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    MedianDistanceFilter(window_size=bad)  # type: ignore[arg-type]

    def test_startup_behavior_and_window_eviction(self) -> None:
        flt = MedianDistanceFilter(window_size=5)
        samples = [10.0, 30.0, 20.0, 40.0, 50.0, 100.0]
        expected_medians = [10.0, 20.0, 20.0, 25.0, 30.0, 40.0]
        expected_counts = [1, 2, 3, 4, 5, 5]
        for s, exp_m, exp_c in zip(samples, expected_medians, expected_counts):
            res = flt.apply(_make_raw(s))
            self.assertEqual(res.raw_distance_cm, s)
            self.assertEqual(res.filtered_distance_cm, exp_m)
            self.assertEqual(res.filter_sample_count, exp_c)

    def test_spike_rejection(self) -> None:
        flt = MedianDistanceFilter(window_size=5)
        for s in (50.0, 50.2, 180.0, 49.9, 50.1):
            res = flt.apply(_make_raw(s))
        self.assertEqual(res.raw_distance_cm, 50.1)
        self.assertEqual(res.filtered_distance_cm, 50.1)

    def test_step_change_behavior(self) -> None:
        flt = MedianDistanceFilter(window_size=5)
        for _ in range(5):
            flt.apply(_make_raw(10.0))
        outputs = [flt.apply(_make_raw(98.0)).filtered_distance_cm for _ in range(5)]
        self.assertEqual(outputs, [10.0, 10.0, 98.0, 98.0, 98.0])

    def test_per_bin_independence_and_reset(self) -> None:
        flt = MedianDistanceFilter(window_size=3)
        r1 = flt.apply(_make_raw(10.0, bin_id="BIN-A"))
        r2 = flt.apply(_make_raw(90.0, bin_id="BIN-B"))
        self.assertEqual(r1.filtered_distance_cm, 10.0)
        self.assertEqual(r2.filtered_distance_cm, 90.0)
        flt.reset("BIN-A")
        self.assertEqual(flt.apply(_make_raw(70.0, bin_id="BIN-A")).filter_sample_count, 1)
        self.assertEqual(flt.apply(_make_raw(90.0, bin_id="BIN-B")).filter_sample_count, 2)
        flt.reset_all()
        self.assertEqual(flt.apply(_make_raw(55.0, bin_id="BIN-B")).filter_sample_count, 1)

    def test_invalid_readings_excluded_from_history(self) -> None:
        flt = MedianDistanceFilter(window_size=5)
        flt.apply(_make_raw(50.0))
        bad = flt.apply(_make_raw(None, False, SensorStatus.TIMEOUT, error_message="timeout"))
        self.assertFalse(bad.is_valid)
        self.assertIsNone(bad.filtered_distance_cm)
        self.assertEqual(bad.filter_sample_count, 1)
        after = flt.apply(_make_raw(52.0))
        self.assertEqual(after.filter_sample_count, 2)
        self.assertEqual(after.filtered_distance_cm, 51.0)

    def test_window_size_one_pass_through(self) -> None:
        flt = MedianDistanceFilter(window_size=1)
        for s in (10.0, 98.5, 22.3):
            res = flt.apply(_make_raw(s))
            self.assertEqual(res.filtered_distance_cm, s)
            self.assertEqual(res.filter_sample_count, 1)


class TestMeasurementRunner(unittest.TestCase):
    def _build_node(self) -> VirtualESP32Node:
        node = VirtualESP32Node("V-ESP32-NODE")
        node.register_sensor(
            "BIN-1",
            VirtualHCSR04Sensor(VirtualSensorConfig(bin_id="BIN-1", device_id="V-ESP32-NODE", noise_enabled=False), 80.0),
        )
        node.register_sensor(
            "BIN-2",
            VirtualHCSR04Sensor(VirtualSensorConfig(bin_id="BIN-2", device_id="V-ESP32-NODE", noise_enabled=False), 12.0),
        )
        return node

    def test_run_once_and_multi_bin_execution(self) -> None:
        runner = MeasurementRunner(self._build_node())
        results = runner.run_once()
        self.assertEqual(list(results.keys()), ["BIN-1", "BIN-2"])
        self.assertEqual(results["BIN-1"].filtered_distance_cm, 80.0)
        self.assertEqual(results["BIN-2"].filtered_distance_cm, 12.0)

    def test_bounded_cycles_and_injected_clock_sleep(self) -> None:
        ticks = iter([0.0, 1.0, 5.0, 5.5, 10.0, 10.2])
        sleeps: list[float] = []
        runner = MeasurementRunner(
            self._build_node(),
            sampling_interval_s=5.0,
            clock_fn=lambda: next(ticks),
            sleep_fn=sleeps.append,
        )
        history = runner.run(max_cycles=3)
        self.assertEqual(len(history), 3)
        self.assertEqual(sleeps, [4.0, 4.5])

    def test_stop_behavior_via_callback(self) -> None:
        runner_ref: list[MeasurementRunner] = []

        def stop_after_two(_: dict[str, MeasuredDistance]) -> None:
            if len(calls) == 2:
                runner_ref[0].stop()

        calls: list[int] = []

        def cb(res: dict[str, MeasuredDistance]) -> None:
            calls.append(len(res))
            stop_after_two(res)

        sleeps: list[float] = []
        runner = MeasurementRunner(self._build_node(), on_cycle=cb, sleep_fn=sleeps.append)
        runner_ref.append(runner)
        history = runner.run(max_cycles=10)
        self.assertEqual(len(history), 2)
        self.assertEqual(len(sleeps), 1)

    def test_error_isolation_between_bins(self) -> None:
        class BrokenSensor:
            def read_distance(self) -> DistanceReading:
                raise RuntimeError("Simulated bus failure")

        node = VirtualESP32Node("V-ESP32-ISO")
        node.register_sensor("BIN-BAD", BrokenSensor())
        node.register_sensor(
            "BIN-GOOD",
            VirtualHCSR04Sensor(VirtualSensorConfig(bin_id="BIN-GOOD", device_id="V-ESP32-ISO", noise_enabled=False), 25.0),
        )
        runner = MeasurementRunner(node)
        results = runner.run_once()
        self.assertFalse(results["BIN-BAD"].is_valid)
        self.assertIs(results["BIN-BAD"].status, SensorStatus.HARDWARE_ERROR)
        self.assertIn("bus failure", results["BIN-BAD"].error_message or "")
        self.assertTrue(results["BIN-GOOD"].is_valid)
        self.assertEqual(results["BIN-GOOD"].filtered_distance_cm, 25.0)

    def test_graceful_shutdown_on_keyboard_interrupt(self) -> None:
        def interrupt_sleep(_: float) -> None:
            raise KeyboardInterrupt

        runner = MeasurementRunner(self._build_node(), sleep_fn=interrupt_sleep)
        history = runner.run(max_cycles=5)
        self.assertEqual(len(history), 1)
        self.assertTrue(runner.stop_requested)


if __name__ == "__main__":
    unittest.main()
