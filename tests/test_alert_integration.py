"""End-to-end deterministic integration tests for Phase 2 -> 3 -> 4 -> 5.

Pipeline under test:
    VirtualHCSR04Sensor / VirtualESP32Node
        -> DistanceValidator
        -> MedianDistanceFilter
        -> MeasuredDistance
        -> FillLevelCalculator
        -> FillLevelResult
        -> BinStatusClassifier
        -> BinStatusResult
"""

from __future__ import annotations

import unittest

from backend import (
    BinStatus,
    BinStatusClassifier,
    BinStatusResult,
    DistanceValidator,
    FillLevelCalculator,
    MeasurementRunner,
    MedianDistanceFilter,
)
from simulator import (
    SensorStatus,
    VirtualESP32Node,
    VirtualHCSR04Sensor,
    VirtualSensorConfig,
)


def _sensor(
    bin_id: str,
    device_id: str = "V-ESP32-ALERT",
    initial_cm: float = 100.0,
) -> VirtualHCSR04Sensor:
    return VirtualHCSR04Sensor(
        VirtualSensorConfig(
            bin_id=bin_id,
            device_id=device_id,
            noise_enabled=False,
        ),
        initial_distance_cm=initial_cm,
    )


class TestAlertEndToEndIntegration(unittest.TestCase):
    def test_scenario_a_stable_status_classification(self) -> None:
        # Note: 100% fill uses depth=100.0 with distance=0.0? Wait: 0.0 cm is below
        # HC-SR04 min_distance_cm (2.0 cm), so use a validated 2.0 cm sensor reading
        # with a bin_depth_cm of 2.0 cm -> exact 0.0%? No, use distance=2.0 cm on
        # depth=100.0 -> 98% FULL, OR validate boundary 100% directly via 2.0 cm < min?
        # Wait: let's keep 2.0 cm valid min on 100 cm depth (98.0% FULL) and verify
        # exact 25.0, 49.9, 50.0, 79.9, 80.0, and 98.0% through the live sensor range,
        # while noting 0.0 cm distance is rejected upstream by Phase 3 (< 2.0 cm blind zone).
        cases = [
            ("BIN-250", 75.0, 25.0, BinStatus.NORMAL),
            ("BIN-499", 50.1, 49.9, BinStatus.NORMAL),
            ("BIN-500", 50.0, 50.0, BinStatus.WARNING),
            ("BIN-799", 20.1, 79.9, BinStatus.WARNING),
            ("BIN-800", 20.0, 80.0, BinStatus.FULL),
            ("BIN-980", 2.0, 98.0, BinStatus.FULL),
        ]
        node = VirtualESP32Node("V-ESP32-ALERT")
        depths: dict[str, float] = {}
        for bin_id, dist, _, _ in cases:
            node.register_sensor(bin_id, _sensor(bin_id, initial_cm=dist))
            depths[bin_id] = 100.0

        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=5), sleep_fn=lambda _: None)
        calc = FillLevelCalculator(depths)
        clf = BinStatusClassifier()

        cycle = runner.run_once()
        for bin_id, _, expected_pct, expected_status in cases:
            with self.subTest(bin_id=bin_id):
                fill = calc.calculate(cycle[bin_id])
                status = clf.classify(fill)
                self.assertTrue(status.is_valid)
                self.assertAlmostEqual(status.fill_percent or 0.0, expected_pct, places=6)
                self.assertIs(status.status, expected_status)
                self.assertIsNone(status.previous_status)
                self.assertFalse(status.status_changed)

    def test_scenario_b_waste_accumulation_transitions(self) -> None:
        node = VirtualESP32Node("V-ESP32-ALERT")
        sensor = _sensor("BIN-ACC", initial_cm=80.0)  # 20% NORMAL
        node.register_sensor("BIN-ACC", sensor)

        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=1), sleep_fn=lambda _: None)
        calc = FillLevelCalculator({"BIN-ACC": 100.0})
        clf = BinStatusClassifier()

        transitions: list[tuple[BinStatus, BinStatus | None, bool]] = []
        for dist in (80.0, 60.0, 45.0, 15.0):
            sensor.set_target_distance(dist)
            st = clf.classify(calc.calculate(runner.run_once()["BIN-ACC"]))
            transitions.append((st.status, st.previous_status, st.status_changed))

        self.assertEqual(
            transitions,
            [
                (BinStatus.NORMAL, None, False),
                (BinStatus.NORMAL, BinStatus.NORMAL, False),
                (BinStatus.WARNING, BinStatus.NORMAL, True),
                (BinStatus.FULL, BinStatus.WARNING, True),
            ],
        )

    def test_scenario_c_waste_disposal_respects_median_filter_and_no_duplicates(self) -> None:
        node = VirtualESP32Node("V-ESP32-ALERT")
        sensor = _sensor("BIN-DISP", initial_cm=10.0)  # 90% FULL
        node.register_sensor("BIN-DISP", sensor)

        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=5), sleep_fn=lambda _: None)
        calc = FillLevelCalculator({"BIN-DISP": 100.0})
        clf = BinStatusClassifier()

        # Prime window with 5 FULL readings.
        for i in range(5):
            st = clf.classify(calc.calculate(runner.run_once()["BIN-DISP"]))
            self.assertIs(st.status, BinStatus.FULL)
            self.assertFalse(st.status_changed)

        # Partial removal to 35 cm (65% WARNING) -> adapts on 3rd sample.
        sensor.set_target_distance(35.0)
        seq_warn = [clf.classify(calc.calculate(runner.run_once()["BIN-DISP"])) for _ in range(4)]
        self.assertEqual([s.status for s in seq_warn], [BinStatus.FULL, BinStatus.FULL, BinStatus.WARNING, BinStatus.WARNING])
        self.assertEqual([s.status_changed for s in seq_warn], [False, False, True, False])

        # Full removal to 90 cm (10% NORMAL) -> adapts on 3rd sample.
        sensor.set_target_distance(90.0)
        seq_norm = [clf.classify(calc.calculate(runner.run_once()["BIN-DISP"])) for _ in range(4)]
        self.assertEqual([s.status for s in seq_norm], [BinStatus.WARNING, BinStatus.WARNING, BinStatus.NORMAL, BinStatus.NORMAL])
        self.assertEqual([s.status_changed for s in seq_norm], [False, False, True, False])

    def test_scenario_d_threshold_fluctuation_no_hysteresis(self) -> None:
        node = VirtualESP32Node("V-ESP32-ALERT")
        sensor = _sensor("BIN-FLUCT", initial_cm=50.1)  # 49.9% NORMAL
        node.register_sensor("BIN-FLUCT", sensor)

        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=1), sleep_fn=lambda _: None)
        calc = FillLevelCalculator({"BIN-FLUCT": 100.0})
        clf = BinStatusClassifier()

        results: list[BinStatusResult] = []
        for dist in (50.1, 50.0, 50.1, 20.1, 20.0, 20.1):
            sensor.set_target_distance(dist)
            results.append(clf.classify(calc.calculate(runner.run_once()["BIN-FLUCT"])))

        self.assertEqual(
            [r.status for r in results],
            [
                BinStatus.NORMAL,
                BinStatus.WARNING,
                BinStatus.NORMAL,
                BinStatus.WARNING,
                BinStatus.FULL,
                BinStatus.WARNING,
            ],
        )
        self.assertEqual([r.status_changed for r in results], [False, True, True, True, True, True])

    def test_scenario_e_invalid_readings_and_recovery(self) -> None:
        node = VirtualESP32Node("V-ESP32-ALERT")
        sensor = _sensor("BIN-REC", initial_cm=40.0)  # 60% WARNING
        node.register_sensor("BIN-REC", sensor)

        runner = MeasurementRunner(node, distance_filter=MedianDistanceFilter(window_size=5), sleep_fn=lambda _: None)
        calc = FillLevelCalculator({"BIN-REC": 100.0})
        clf = BinStatusClassifier()

        initial = clf.classify(calc.calculate(runner.run_once()["BIN-REC"]))
        self.assertIs(initial.status, BinStatus.WARNING)

        for mode in (SensorStatus.TIMEOUT, SensorStatus.SENSOR_UNAVAILABLE, SensorStatus.HARDWARE_ERROR):
            sensor.set_failure_mode(mode)
            measured = runner.run_once()["BIN-REC"]
            fill = calc.calculate(measured)
            st = clf.classify(fill)
            self.assertFalse(fill.is_valid)
            self.assertIsNone(fill.fill_percent)
            self.assertEqual(measured.filter_sample_count, 1)
            self.assertIs(st.status, BinStatus.UNKNOWN)
            self.assertIs(st.previous_status, BinStatus.WARNING)
            self.assertFalse(st.status_changed)

        # Recover with same status -> status_changed=False.
        sensor.set_failure_mode(None)
        sensor.set_target_distance(35.0)
        rec = clf.classify(calc.calculate(runner.run_once()["BIN-REC"]))
        self.assertTrue(rec.is_valid)
        self.assertIs(rec.status, BinStatus.WARNING)
        self.assertIs(rec.previous_status, BinStatus.WARNING)
        self.assertFalse(rec.status_changed)

    def test_scenario_f_multi_bin_isolation(self) -> None:
        node = VirtualESP32Node("V-ESP32-FLEET")
        node.register_sensor("BIN-A", _sensor("BIN-A", "V-ESP32-FLEET", initial_cm=90.0))   # 120cm depth -> 25% NORMAL
        node.register_sensor("BIN-B", _sensor("BIN-B", "V-ESP32-FLEET", initial_cm=20.0))   # 80cm depth  -> 75% WARNING
        bad = _sensor("BIN-C", "V-ESP32-FLEET", initial_cm=10.0)
        bad.set_failure_mode(SensorStatus.TIMEOUT)
        node.register_sensor("BIN-C", bad)

        runner = MeasurementRunner(node, sleep_fn=lambda _: None)
        calc = FillLevelCalculator({"BIN-A": 120.0, "BIN-B": 80.0, "BIN-C": 100.0})
        clf = BinStatusClassifier()

        cycle = runner.run_once()
        res = {bid: clf.classify(calc.calculate(m)) for bid, m in cycle.items()}

        self.assertIs(res["BIN-A"].status, BinStatus.NORMAL)
        self.assertIs(res["BIN-B"].status, BinStatus.WARNING)
        self.assertIs(res["BIN-C"].status, BinStatus.UNKNOWN)
        self.assertEqual(res["BIN-A"].bin_id, "BIN-A")
        self.assertEqual(res["BIN-B"].bin_id, "BIN-B")
        self.assertEqual(res["BIN-C"].bin_id, "BIN-C")
        self.assertIs(clf.get_last_status("BIN-A"), BinStatus.NORMAL)
        self.assertIs(clf.get_last_status("BIN-B"), BinStatus.WARNING)
        self.assertIsNone(clf.get_last_status("BIN-C"))

    def test_scenario_g_measurement_runner_integration(self) -> None:
        node = VirtualESP32Node("V-ESP32-RUN")
        node.register_sensor("BIN-1", _sensor("BIN-1", "V-ESP32-RUN", initial_cm=15.0))  # 85% FULL
        node.register_sensor("BIN-2", _sensor("BIN-2", "V-ESP32-RUN", initial_cm=70.0))  # 30% NORMAL

        ticks = iter([0.0, 0.3, 5.0, 5.2, 10.0, 10.1])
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
        clf = BinStatusClassifier()

        history = runner.run(max_cycles=3)
        self.assertEqual(len(history), 3)
        self.assertEqual(len(sleeps), 2)
        self.assertAlmostEqual(sleeps[0], 4.7, places=6)
        self.assertAlmostEqual(sleeps[1], 4.8, places=6)

        for cycle in history:
            s1 = clf.classify(calc.calculate(cycle["BIN-1"]))
            s2 = clf.classify(calc.calculate(cycle["BIN-2"]))
            self.assertIs(s1.status, BinStatus.FULL)
            self.assertIs(s2.status, BinStatus.NORMAL)
            self.assertFalse(s1.status_changed)
            self.assertFalse(s2.status_changed)


if __name__ == "__main__":
    unittest.main()
