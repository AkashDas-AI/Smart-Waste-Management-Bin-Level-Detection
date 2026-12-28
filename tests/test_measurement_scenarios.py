"""End-to-end deterministic integration scenarios for the Phase 3 distance pipeline.

Combines VirtualESP32Node, VirtualHCSR04Sensor, DistanceValidator,
MedianDistanceFilter, and MeasurementRunner without real sleeps or network I/O.
"""

from __future__ import annotations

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


def _sensor(
    bin_id: str,
    device_id: str = "V-ESP32-SCENARIO",
    initial_cm: float = 100.0,
    noise_enabled: bool = False,
    noise_std_dev_cm: float = 0.5,
    seed: int | None = None,
) -> VirtualHCSR04Sensor:
    return VirtualHCSR04Sensor(
        VirtualSensorConfig(
            bin_id=bin_id,
            device_id=device_id,
            noise_enabled=noise_enabled,
            noise_std_dev_cm=noise_std_dev_cm,
            seed=seed,
        ),
        initial_distance_cm=initial_cm,
    )


class TestEndToEndMeasurementScenarios(unittest.TestCase):
    def test_scenario_a_stable_bin_levels(self) -> None:
        levels = {
            "BIN-EMPTY": 100.0,
            "BIN-PARTIAL": 58.0,
            "BIN-NEAR-FULL": 22.0,
            "BIN-FULL": 10.0,
        }
        node = VirtualESP32Node("V-ESP32-SCENARIO")
        for bin_id, distance in levels.items():
            node.register_sensor(bin_id, _sensor(bin_id, initial_cm=distance))

        runner = MeasurementRunner(node, sleep_fn=lambda _: None)
        history = runner.run(max_cycles=3)

        self.assertEqual(len(history), 3)
        for cycle in history:
            for bin_id, expected in levels.items():
                result = cycle[bin_id]
                self.assertTrue(result.is_valid)
                self.assertIs(result.status, SensorStatus.OK)
                self.assertEqual(result.raw_distance_cm, expected)
                self.assertEqual(result.filtered_distance_cm, expected)

    def test_scenario_b_gradual_waste_accumulation(self) -> None:
        node = VirtualESP32Node("V-ESP32-SCENARIO")
        sensor = _sensor("BIN-ACCUM", initial_cm=95.0)
        node.register_sensor("BIN-ACCUM", sensor)
        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=5), sleep_fn=lambda _: None)

        targets = [95.0, 85.0, 75.0, 65.0, 55.0, 45.0, 35.0, 25.0, 15.0]
        filtered_series: list[float] = []
        for target in targets:
            sensor.set_target_distance(target)
            res = runner.run_once()["BIN-ACCUM"]
            self.assertTrue(res.is_valid)
            self.assertEqual(res.raw_distance_cm, target)
            assert res.filtered_distance_cm is not None
            filtered_series.append(res.filtered_distance_cm)

        # Filtered trend must be non-increasing as waste accumulates downward.
        for prev, curr in zip(filtered_series, filtered_series[1:]):
            self.assertLessEqual(curr, prev)
        self.assertLess(filtered_series[-1], filtered_series[0])

    def test_scenario_c_sudden_waste_disposal_and_filter_reset(self) -> None:
        node = VirtualESP32Node("V-ESP32-SCENARIO")
        sensor = _sensor("BIN-DISPOSE", initial_cm=10.0)
        node.register_sensor("BIN-DISPOSE", sensor)
        flt = MedianDistanceFilter(window_size=5)
        runner = MeasurementRunner(node, distance_filter=flt, sleep_fn=lambda _: None)

        # Fill buffer with full-bin readings (10.0 cm).
        for _ in range(5):
            self.assertEqual(runner.run_once()["BIN-DISPOSE"].filtered_distance_cm, 10.0)

        # Sudden disposal (emptying to 98.0 cm).
        sensor.set_target_distance(98.0)
        adapted = [runner.run_once()["BIN-DISPOSE"].filtered_distance_cm for _ in range(5)]
        self.assertEqual(adapted, [10.0, 10.0, 98.0, 98.0, 98.0])

        # Explicit reset adopts a new reading immediately.
        sensor.set_target_distance(12.0)
        flt.reset("BIN-DISPOSE")
        after_reset = runner.run_once()["BIN-DISPOSE"]
        self.assertEqual(after_reset.filtered_distance_cm, 12.0)
        self.assertEqual(after_reset.filter_sample_count, 1)

    def test_scenario_d_measurement_noise_and_spike_rejection(self) -> None:
        node = VirtualESP32Node("V-ESP32-SCENARIO")
        sensor = _sensor("BIN-NOISE", initial_cm=50.0, noise_enabled=True, noise_std_dev_cm=0.5, seed=99)
        node.register_sensor("BIN-NOISE", sensor)
        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=5), sleep_fn=lambda _: None)

        # Warm up window with deterministic noisy baseline around 50 cm.
        for _ in range(4):
            res = runner.run_once()["BIN-NOISE"]
            self.assertTrue(res.is_valid)

        # Inject a single large outlier spike (250.0 cm).
        sensor.set_target_distance(250.0)
        noisy_spike = runner.run_once()["BIN-NOISE"]
        self.assertTrue(noisy_spike.is_valid)
        assert noisy_spike.raw_distance_cm is not None
        assert noisy_spike.filtered_distance_cm is not None
        self.assertGreater(noisy_spike.raw_distance_cm, 200.0)
        self.assertLess(noisy_spike.filtered_distance_cm, 60.0)

    def test_scenario_e_sensor_failures_and_recovery(self) -> None:
        node = VirtualESP32Node("V-ESP32-SCENARIO")
        sensor = _sensor("BIN-FAULT", initial_cm=40.0)
        node.register_sensor("BIN-FAULT", sensor)
        flt = MedianDistanceFilter(window_size=5)
        runner = MeasurementRunner(node, distance_filter=flt, sleep_fn=lambda _: None)

        # Two valid baseline samples.
        self.assertEqual(runner.run_once()["BIN-FAULT"].filter_sample_count, 1)
        self.assertEqual(runner.run_once()["BIN-FAULT"].filter_sample_count, 2)

        # Out-of-range reading (< 2 cm) must not enter buffer.
        sensor.set_target_distance(1.2)
        oor = runner.run_once()["BIN-FAULT"]
        self.assertFalse(oor.is_valid)
        self.assertIs(oor.status, SensorStatus.OUT_OF_RANGE)
        self.assertEqual(oor.raw_distance_cm, 1.2)
        self.assertIsNone(oor.filtered_distance_cm)
        self.assertEqual(oor.filter_sample_count, 2)

        # Distinct hardware/operational fault modes.
        sensor.set_target_distance(40.0)
        for status in (SensorStatus.TIMEOUT, SensorStatus.SENSOR_UNAVAILABLE, SensorStatus.HARDWARE_ERROR):
            with self.subTest(status=status):
                sensor.set_failure_mode(status)
                bad = runner.run_once()["BIN-FAULT"]
                self.assertFalse(bad.is_valid)
                self.assertIs(bad.status, status)
                self.assertIsNone(bad.raw_distance_cm)
                self.assertIsNone(bad.filtered_distance_cm)
                self.assertEqual(bad.filter_sample_count, 2)

        # Recover cleanly.
        sensor.set_failure_mode(None)
        sensor.set_target_distance(42.0)
        rec = runner.run_once()["BIN-FAULT"]
        self.assertTrue(rec.is_valid)
        self.assertIs(rec.status, SensorStatus.OK)
        self.assertEqual(rec.filter_sample_count, 3)
        self.assertEqual(rec.filtered_distance_cm, 40.0)

    def test_scenario_f_multi_bin_isolation(self) -> None:
        node = VirtualESP32Node("V-ESP32-MULTI")
        empty_bin = _sensor("BIN-A", "V-ESP32-MULTI", initial_cm=96.0)
        half_bin = _sensor("BIN-B", "V-ESP32-MULTI", initial_cm=55.0)
        fail_bin = _sensor("BIN-C", "V-ESP32-MULTI", initial_cm=20.0)
        fail_bin.set_failure_mode(SensorStatus.TIMEOUT)

        node.register_sensor("BIN-A", empty_bin)
        node.register_sensor("BIN-B", half_bin)
        node.register_sensor("BIN-C", fail_bin)

        runner = MeasurementRunner(node, sleep_fn=lambda _: None)
        res = runner.run_once()

        self.assertEqual(set(res.keys()), {"BIN-A", "BIN-B", "BIN-C"})
        self.assertTrue(res["BIN-A"].is_valid)
        self.assertEqual(res["BIN-A"].filtered_distance_cm, 96.0)
        self.assertTrue(res["BIN-B"].is_valid)
        self.assertEqual(res["BIN-B"].filtered_distance_cm, 55.0)
        self.assertFalse(res["BIN-C"].is_valid)
        self.assertIs(res["BIN-C"].status, SensorStatus.TIMEOUT)
        self.assertEqual(res["BIN-C"].filter_sample_count, 0)

    def test_scenario_g_runner_scheduling_stop_and_exception_isolation(self) -> None:
        class ExplodingSensor:
            def read_distance(self) -> DistanceReading:
                raise RuntimeError("unexpected read crash")

        node = VirtualESP32Node("V-ESP32-RUN")
        node.register_sensor("BIN-CRASH", ExplodingSensor())
        node.register_sensor("BIN-OK", _sensor("BIN-OK", "V-ESP32-RUN", initial_cm=33.0))

        ticks = iter([0.0, 0.4, 5.0, 5.3, 10.0, 10.2])
        sleeps: list[float] = []
        seen_cycles: list[int] = []
        runner_holder: list[MeasurementRunner] = []

        def on_cycle(_: dict[str, MeasuredDistance]) -> None:
            seen_cycles.append(1)
            if len(seen_cycles) == 3:
                runner_holder[0].stop()

        runner = MeasurementRunner(
            node,
            sampling_interval_s=5.0,
            validator=DistanceValidator(),
            distance_filter=MedianDistanceFilter(window_size=5),
            on_cycle=on_cycle,
            clock_fn=lambda: next(ticks),
            sleep_fn=sleeps.append,
        )
        runner_holder.append(runner)

        history = runner.run(max_cycles=10)
        self.assertEqual(len(history), 3)
        # Sleep happens only between cycles 1->2 and 2->3 (none after final cycle 3).
        self.assertEqual(len(sleeps), 2)
        self.assertAlmostEqual(sleeps[0], 4.6, places=6)
        self.assertAlmostEqual(sleeps[1], 4.7, places=6)

        last_cycle = history[-1]
        self.assertFalse(last_cycle["BIN-CRASH"].is_valid)
        self.assertIs(last_cycle["BIN-CRASH"].status, SensorStatus.HARDWARE_ERROR)
        self.assertEqual(last_cycle["BIN-CRASH"].source, "measurement_runner")
        self.assertIn("unexpected read crash", last_cycle["BIN-CRASH"].error_message or "")
        self.assertTrue(last_cycle["BIN-OK"].is_valid)
        self.assertEqual(last_cycle["BIN-OK"].filtered_distance_cm, 33.0)


if __name__ == "__main__":
    unittest.main()
