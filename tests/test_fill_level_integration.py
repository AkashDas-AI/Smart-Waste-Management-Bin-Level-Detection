"""End-to-end deterministic integration tests for Phase 2 -> Phase 3 -> Phase 4.

Pipeline under test:
    VirtualHCSR04Sensor / VirtualESP32Node
        -> DistanceValidator
        -> MedianDistanceFilter
        -> MeasuredDistance
        -> FillLevelCalculator
        -> FillLevelResult
"""

from __future__ import annotations

import unittest

from backend import (
    DistanceValidator,
    FillLevelCalculator,
    FillLevelResult,
    MeasurementRunner,
    MedianDistanceFilter,
)
from simulator import (
    SensorStatus,
    VirtualESP32Node,
    VirtualHCSR04Sensor,
    VirtualSensorConfig,
)


def _make_sensor(
    bin_id: str,
    device_id: str = "V-ESP32-INT",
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


class TestFillLevelEndToEndIntegration(unittest.TestCase):
    def test_scenario_a_stable_bin_levels(self) -> None:
        cases = [
            ("BIN-000", 100.0, 0.0),
            ("BIN-025", 75.0, 25.0),
            ("BIN-050", 50.0, 50.0),
            ("BIN-078", 22.0, 78.0),
            ("BIN-090", 10.0, 90.0),
            ("BIN-098", 2.0, 98.0),
        ]
        node = VirtualESP32Node("V-ESP32-INT")
        depths: dict[str, float] = {}
        for bin_id, dist, _ in cases:
            node.register_sensor(bin_id, _make_sensor(bin_id, initial_cm=dist))
            depths[bin_id] = 100.0

        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=5), sleep_fn=lambda _: None)
        calc = FillLevelCalculator(depths)

        cycle = runner.run_once()
        for bin_id, dist, expected_pct in cases:
            with self.subTest(bin_id=bin_id):
                result = calc.calculate(cycle[bin_id])
                self.assertTrue(result.is_valid)
                self.assertEqual(result.distance_cm, dist)
                self.assertAlmostEqual(result.fill_percent or 0.0, expected_pct, places=6)

    def test_scenario_b_waste_accumulation(self) -> None:
        node = VirtualESP32Node("V-ESP32-INT")
        sensor = _make_sensor("BIN-ACC", initial_cm=95.0)
        node.register_sensor("BIN-ACC", sensor)

        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=5), sleep_fn=lambda _: None)
        calc = FillLevelCalculator({"BIN-ACC": 100.0})

        targets = [95.0, 80.0, 65.0, 50.0, 35.0, 20.0, 10.0]
        percents: list[float] = []
        for target in targets:
            sensor.set_target_distance(target)
            measured = runner.run_once()["BIN-ACC"]
            fill = calc.calculate(measured)
            self.assertTrue(fill.is_valid)
            self.assertEqual(fill.distance_cm, measured.filtered_distance_cm)
            assert fill.fill_percent is not None
            percents.append(fill.fill_percent)

        for prev, curr in zip(percents, percents[1:]):
            self.assertGreaterEqual(curr, prev)
        self.assertGreater(percents[-1], percents[0])

    def test_scenario_c_waste_disposal_adaptation(self) -> None:
        node = VirtualESP32Node("V-ESP32-INT")
        sensor = _make_sensor("BIN-DISP", initial_cm=10.0)
        node.register_sensor("BIN-DISP", sensor)

        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=5), sleep_fn=lambda _: None)
        calc = FillLevelCalculator({"BIN-DISP": 100.0})

        for _ in range(5):
            res = calc.calculate(runner.run_once()["BIN-DISP"])
            self.assertAlmostEqual(res.fill_percent or 0.0, 90.0, places=6)

        sensor.set_target_distance(98.0)
        adapted_pcts = [calc.calculate(runner.run_once()["BIN-DISP"]).fill_percent for _ in range(5)]
        self.assertEqual(adapted_pcts, [90.0, 90.0, 2.0, 2.0, 2.0])

    def test_scenario_d_noise_and_outlier_rejected_by_filter(self) -> None:
        node = VirtualESP32Node("V-ESP32-INT")
        sensor = _make_sensor("BIN-NOISE", initial_cm=50.0, noise_enabled=True, noise_std_dev_cm=0.5, seed=77)
        node.register_sensor("BIN-NOISE", sensor)

        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=5), sleep_fn=lambda _: None)
        calc = FillLevelCalculator({"BIN-NOISE": 100.0})

        for _ in range(4):
            res = calc.calculate(runner.run_once()["BIN-NOISE"])
            self.assertTrue(res.is_valid)

        # Inject a single extreme outlier (5.0 cm -> would be 95% if raw were used!).
        sensor.set_target_distance(5.0)
        measured = runner.run_once()["BIN-NOISE"]
        fill = calc.calculate(measured)

        assert measured.raw_distance_cm is not None
        assert measured.filtered_distance_cm is not None
        assert fill.fill_percent is not None
        self.assertLess(measured.raw_distance_cm, 10.0)
        self.assertGreater(measured.filtered_distance_cm, 45.0)
        self.assertEqual(fill.distance_cm, measured.filtered_distance_cm)
        self.assertLess(fill.fill_percent, 55.0)

    def test_scenario_e_invalid_readings_and_recovery(self) -> None:
        node = VirtualESP32Node("V-ESP32-INT")
        sensor = _make_sensor("BIN-REC", initial_cm=40.0)
        node.register_sensor("BIN-REC", sensor)

        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=5), sleep_fn=lambda _: None)
        calc = FillLevelCalculator({"BIN-REC": 100.0})

        first = calc.calculate(runner.run_once()["BIN-REC"])
        self.assertTrue(first.is_valid)
        self.assertAlmostEqual(first.fill_percent or 0.0, 60.0, places=6)

        # Fault readings must not enter filter or produce valid fill results.
        sensor.set_failure_mode(SensorStatus.TIMEOUT)
        fault_measured = runner.run_once()["BIN-REC"]
        fault_fill = calc.calculate(fault_measured)
        self.assertFalse(fault_fill.is_valid)
        self.assertIsNone(fault_fill.fill_percent)
        self.assertEqual(fault_measured.filter_sample_count, 1)

        # Recover cleanly.
        sensor.set_failure_mode(None)
        sensor.set_target_distance(20.0)
        rec_measured = runner.run_once()["BIN-REC"]
        rec_fill = calc.calculate(rec_measured)
        self.assertTrue(rec_fill.is_valid)
        self.assertEqual(rec_measured.filter_sample_count, 2)
        self.assertAlmostEqual(rec_fill.fill_percent or 0.0, 70.0, places=6)

    def test_scenario_f_multiple_bins_independent_depths_and_failure_isolation(self) -> None:
        node = VirtualESP32Node("V-ESP32-FLEET")
        node.register_sensor("BIN-A", _make_sensor("BIN-A", "V-ESP32-FLEET", initial_cm=60.0))
        node.register_sensor("BIN-B", _make_sensor("BIN-B", "V-ESP32-FLEET", initial_cm=20.0))
        bad_sensor = _make_sensor("BIN-C", "V-ESP32-FLEET", initial_cm=50.0)
        bad_sensor.set_failure_mode(SensorStatus.SENSOR_UNAVAILABLE)
        node.register_sensor("BIN-C", bad_sensor)

        runner = MeasurementRunner(node, sleep_fn=lambda _: None)
        calc = FillLevelCalculator({"BIN-A": 120.0, "BIN-B": 80.0, "BIN-C": 100.0})

        cycle = runner.run_once()
        res_a = calc.calculate(cycle["BIN-A"])
        res_b = calc.calculate(cycle["BIN-B"])
        res_c = calc.calculate(cycle["BIN-C"])

        self.assertTrue(res_a.is_valid)
        self.assertEqual(res_a.bin_id, "BIN-A")
        self.assertEqual(res_a.device_id, "V-ESP32-FLEET")
        self.assertAlmostEqual(res_a.fill_percent or 0.0, 50.0, places=6)

        self.assertTrue(res_b.is_valid)
        self.assertEqual(res_b.bin_id, "BIN-B")
        self.assertAlmostEqual(res_b.fill_percent or 0.0, 75.0, places=6)

        self.assertFalse(res_c.is_valid)
        self.assertEqual(res_c.bin_id, "BIN-C")
        self.assertIsNone(res_c.fill_percent)

    def test_scenario_g_runner_bounded_cycles_with_calculator(self) -> None:
        node = VirtualESP32Node("V-ESP32-RUN")
        node.register_sensor("BIN-1", _make_sensor("BIN-1", "V-ESP32-RUN", initial_cm=30.0))
        node.register_sensor("BIN-2", _make_sensor("BIN-2", "V-ESP32-RUN", initial_cm=75.0))

        ticks = iter([0.0, 0.5, 5.0, 5.4, 10.0, 10.2])
        sleeps: list[float] = []
        runner = MeasurementRunner(
            node,
            sampling_interval_s=5.0,
            validator=DistanceValidator(),
            distance_filter=MedianDistanceFilter(window_size=5),
            clock_fn=lambda: next(ticks),
            sleep_fn=sleeps.append,
        )
        calc = FillLevelCalculator({"BIN-1": 100.0, "BIN-2": 100.0})

        history = runner.run(max_cycles=3)
        self.assertEqual(len(history), 3)
        self.assertEqual(len(sleeps), 2)
        self.assertAlmostEqual(sleeps[0], 4.5, places=6)
        self.assertAlmostEqual(sleeps[1], 4.6, places=6)

        fill_history: list[dict[str, FillLevelResult]] = [
            {bin_id: calc.calculate(m) for bin_id, m in cycle.items()}
            for cycle in history
        ]
        for cycle_fills in fill_history:
            self.assertAlmostEqual(cycle_fills["BIN-1"].fill_percent or 0.0, 70.0, places=6)
            self.assertAlmostEqual(cycle_fills["BIN-2"].fill_percent or 0.0, 25.0, places=6)


if __name__ == "__main__":
    unittest.main()
