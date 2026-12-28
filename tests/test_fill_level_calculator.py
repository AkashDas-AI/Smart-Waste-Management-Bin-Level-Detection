"""Deterministic unit tests for Phase 4 fill-level calculation."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
import unittest

from backend import FillLevelCalculator, FillLevelResult, MeasuredDistance
from simulator import SensorStatus


def _measured(
    bin_id: str = "BIN-001",
    filtered_cm: float | None = 50.0,
    raw_cm: float | None = 50.0,
    is_valid: bool = True,
    status: SensorStatus = SensorStatus.OK,
    error_message: str | None = None,
    device_id: str = "V-ESP32-01",
    source: str = "virtual_esp32_hcsr04",
    timestamp_utc: datetime | None = None,
) -> MeasuredDistance:
    return MeasuredDistance(
        bin_id=bin_id,
        device_id=device_id,
        source=source,
        timestamp_utc=timestamp_utc or datetime.now(timezone.utc),
        raw_distance_cm=raw_cm,
        filtered_distance_cm=filtered_cm,
        is_valid=is_valid,
        status=status,
        filter_name="median",
        filter_window_size=5,
        filter_sample_count=1 if is_valid else 0,
        error_message=error_message,
    )


class TestFillLevelResult(unittest.TestCase):
    def test_immutability_and_invariants(self) -> None:
        now = datetime.now(timezone.utc)
        valid = FillLevelResult("BIN-001", "D", "s", now, 50.0, 100.0, 50.0, True)
        with self.assertRaises(FrozenInstanceError):
            valid.fill_percent = 25.0  # type: ignore[misc]

        with self.assertRaises(ValueError):
            FillLevelResult("BIN-001", "D", "s", now, 50.0, 100.0, 50.0, False, "err")
        with self.assertRaises(ValueError):
            FillLevelResult("BIN-001", "D", "s", now, 50.0, 100.0, None, True)
        with self.assertRaises(ValueError):
            FillLevelResult("BIN-001", "D", "s", now, 50.0, 100.0, 105.0, True)


class TestFillLevelCalculator(unittest.TestCase):
    def test_reference_fill_points_on_100cm_bin(self) -> None:
        calc = FillLevelCalculator({"BIN-001": 100.0})
        cases = [
            (100.0, 0.0),
            (75.0, 25.0),
            (50.0, 50.0),
            (22.0, 78.0),
            (10.0, 90.0),
            (2.0, 98.0),
        ]
        for dist, expected in cases:
            with self.subTest(dist=dist):
                res = calc.calculate(_measured(filtered_cm=dist, raw_cm=999.0))
                self.assertTrue(res.is_valid)
                assert res.fill_percent is not None
                self.assertAlmostEqual(res.fill_percent, expected, places=6)
                self.assertEqual(res.distance_cm, dist)
                self.assertEqual(res.bin_depth_cm, 100.0)
                self.assertIsNone(res.error_message)

    def test_distance_greater_than_depth_clamps_to_zero_percent(self) -> None:
        calc = FillLevelCalculator({"BIN-001": 100.0})
        res = calc.calculate(_measured(filtered_cm=115.0))
        self.assertTrue(res.is_valid)
        self.assertEqual(res.fill_percent, 0.0)
        self.assertEqual(res.distance_cm, 115.0)

    def test_invalid_measurement_returns_invalid_result(self) -> None:
        calc = FillLevelCalculator({"BIN-001": 100.0})
        bad = _measured(
            filtered_cm=None,
            raw_cm=None,
            is_valid=False,
            status=SensorStatus.TIMEOUT,
            error_message="Echo timed out.",
        )
        res = calc.calculate(bad)
        self.assertFalse(res.is_valid)
        self.assertIsNone(res.fill_percent)
        self.assertEqual(res.error_message, "Echo timed out.")

    def test_missing_and_non_finite_filtered_distance(self) -> None:
        calc = FillLevelCalculator({"BIN-001": 100.0})
        for bad_val in (None, float("nan"), float("inf")):
            with self.subTest(bad_val=bad_val):
                m = object.__new__(MeasuredDistance)
                object.__setattr__(m, "bin_id", "BIN-001")
                object.__setattr__(m, "device_id", "V-ESP32-01")
                object.__setattr__(m, "source", "virtual_esp32_hcsr04")
                object.__setattr__(m, "timestamp_utc", datetime.now(timezone.utc))
                object.__setattr__(m, "raw_distance_cm", 50.0)
                object.__setattr__(m, "filtered_distance_cm", bad_val)
                object.__setattr__(m, "is_valid", True)
                object.__setattr__(m, "status", SensorStatus.OK)
                object.__setattr__(m, "filter_name", "median")
                object.__setattr__(m, "filter_window_size", 5)
                object.__setattr__(m, "filter_sample_count", 1)
                object.__setattr__(m, "error_message", None)
                res = calc.calculate(m)
                self.assertFalse(res.is_valid)
                self.assertIsNone(res.fill_percent)

    def test_invalid_bin_depths_isolated_from_valid_bins(self) -> None:
        calc = FillLevelCalculator(
            {
                "BIN-OK": 100.0,
                "BIN-ZERO": 0.0,
                "BIN-NEG": -20.0,
                "BIN-NAN": float("nan"),
                "BIN-INF": float("inf"),
            }
        )
        self.assertEqual(calc.configured_bins, {"BIN-OK": 100.0})
        self.assertEqual(set(calc.invalid_bin_configs.keys()), {"BIN-ZERO", "BIN-NEG", "BIN-NAN", "BIN-INF"})

        ok_res = calc.calculate(_measured(bin_id="BIN-OK", filtered_cm=40.0))
        self.assertTrue(ok_res.is_valid)
        self.assertAlmostEqual(ok_res.fill_percent or 0.0, 60.0, places=6)

        for bad_id in ("BIN-ZERO", "BIN-NEG", "BIN-NAN", "BIN-INF"):
            with self.subTest(bad_id=bad_id):
                res = calc.calculate(_measured(bin_id=bad_id, filtered_cm=40.0))
                self.assertFalse(res.is_valid)
                self.assertIsNone(res.fill_percent)
                self.assertIsNone(res.bin_depth_cm)
                self.assertIsNotNone(res.error_message)

    def test_unknown_bin_id_rejected_explicitly(self) -> None:
        calc = FillLevelCalculator({"BIN-001": 100.0})
        res = calc.calculate(_measured(bin_id="BIN-999", filtered_cm=50.0))
        self.assertFalse(res.is_valid)
        self.assertIsNone(res.fill_percent)
        self.assertIsNone(res.bin_depth_cm)
        self.assertIn("Unknown bin ID", res.error_message or "")

    def test_multiple_bins_different_depths_and_precision(self) -> None:
        calc = FillLevelCalculator({"BIN-A": 120.0, "BIN-B": 60.0})
        r_a = calc.calculate(_measured(bin_id="BIN-A", filtered_cm=40.0))
        r_b = calc.calculate(_measured(bin_id="BIN-B", filtered_cm=40.0))
        self.assertTrue(r_a.is_valid)
        self.assertTrue(r_b.is_valid)
        self.assertAlmostEqual(r_a.fill_percent or 0.0, (80.0 / 120.0) * 100.0, places=6)
        self.assertAlmostEqual(r_b.fill_percent or 0.0, (20.0 / 60.0) * 100.0, places=6)
        # Ensure full floating-point precision (no premature rounding to 1 decimal place).
        self.assertNotEqual(r_a.fill_percent, round(r_a.fill_percent or 0.0, 1))

    def test_metadata_preservation(self) -> None:
        ts = datetime(2026, 12, 29, 3, 15, 0, tzinfo=timezone.utc)
        calc = FillLevelCalculator({"BIN-META": 80.0})
        m = _measured(
            bin_id="BIN-META",
            device_id="V-ESP32-META",
            source="virtual_esp32_hcsr04",
            timestamp_utc=ts,
            filtered_cm=20.0,
        )
        res = calc.calculate(m)
        self.assertEqual(res.bin_id, "BIN-META")
        self.assertEqual(res.device_id, "V-ESP32-META")
        self.assertEqual(res.source, "virtual_esp32_hcsr04")
        self.assertEqual(res.timestamp_utc, ts)
        self.assertAlmostEqual(res.fill_percent or 0.0, 75.0, places=6)

    def test_max_sensor_bound_and_depth_boundary_neighbors(self) -> None:
        calc = FillLevelCalculator({"BIN-001": 100.0})
        cases = [
            (400.0, 0.0),
            (100.001, 0.0),
            (100.0, 0.0),
            (99.999, 0.001),
            (0.0, 100.0),
        ]
        for dist, expected in cases:
            with self.subTest(dist=dist):
                res = calc.calculate(_measured(filtered_cm=dist))
                self.assertTrue(res.is_valid)
                self.assertAlmostEqual(res.fill_percent or 0.0, expected, places=6)

    def test_raw_distance_never_substituted_for_missing_filtered(self) -> None:
        calc = FillLevelCalculator({"BIN-001": 100.0})
        bad = _measured(
            filtered_cm=None,
            raw_cm=25.0,
            is_valid=False,
            status=SensorStatus.SENSOR_UNAVAILABLE,
            error_message="Sensor offline.",
        )
        res = calc.calculate(bad)
        self.assertFalse(res.is_valid)
        self.assertIsNone(res.fill_percent)
        self.assertIsNone(res.distance_cm)

    def test_non_numeric_bool_and_empty_bin_id_configs_isolated(self) -> None:
        calc = FillLevelCalculator(
            {
                "BIN-OK": 100.0,
                "BIN-STR": "100",  # type: ignore[dict-item]
                "BIN-NONE": None,  # type: ignore[dict-item]
                "BIN-BOOL": True,  # type: ignore[dict-item]
                "": 100.0,
                "   ": 100.0,
            }
        )
        self.assertEqual(calc.configured_bins, {"BIN-OK": 100.0})
        self.assertIn("BIN-STR", calc.invalid_bin_configs)
        self.assertIn("BIN-NONE", calc.invalid_bin_configs)
        self.assertIn("BIN-BOOL", calc.invalid_bin_configs)
        self.assertIn("''", calc.invalid_bin_configs)
        self.assertIn("'   '", calc.invalid_bin_configs)

        ok_res = calc.calculate(_measured(bin_id="BIN-OK", filtered_cm=30.0))
        self.assertTrue(ok_res.is_valid)
        self.assertAlmostEqual(ok_res.fill_percent or 0.0, 70.0, places=6)

    def test_bypassed_status_mismatch_and_naive_timestamp(self) -> None:
        calc = FillLevelCalculator({"BIN-001": 100.0})
        mismatched = object.__new__(MeasuredDistance)
        object.__setattr__(mismatched, "bin_id", "BIN-001")
        object.__setattr__(mismatched, "device_id", "V-ESP32-01")
        object.__setattr__(mismatched, "source", "virtual_esp32_hcsr04")
        object.__setattr__(mismatched, "timestamp_utc", datetime.now(timezone.utc))
        object.__setattr__(mismatched, "raw_distance_cm", 30.0)
        object.__setattr__(mismatched, "filtered_distance_cm", 30.0)
        object.__setattr__(mismatched, "is_valid", True)
        object.__setattr__(mismatched, "status", SensorStatus.TIMEOUT)
        object.__setattr__(mismatched, "filter_name", "median")
        object.__setattr__(mismatched, "filter_window_size", 5)
        object.__setattr__(mismatched, "filter_sample_count", 1)
        object.__setattr__(mismatched, "error_message", None)
        res = calc.calculate(mismatched)
        self.assertFalse(res.is_valid)
        self.assertIsNone(res.fill_percent)

        naive = object.__new__(MeasuredDistance)
        object.__setattr__(naive, "bin_id", "BIN-001")
        object.__setattr__(naive, "device_id", "V-ESP32-01")
        object.__setattr__(naive, "source", "virtual_esp32_hcsr04")
        object.__setattr__(naive, "timestamp_utc", datetime(2026, 12, 29, 3, 18, 0))
        object.__setattr__(naive, "raw_distance_cm", 30.0)
        object.__setattr__(naive, "filtered_distance_cm", 30.0)
        object.__setattr__(naive, "is_valid", True)
        object.__setattr__(naive, "status", SensorStatus.OK)
        object.__setattr__(naive, "filter_name", "median")
        object.__setattr__(naive, "filter_window_size", 5)
        object.__setattr__(naive, "filter_sample_count", 1)
        object.__setattr__(naive, "error_message", None)
        res_naive = calc.calculate(naive)
        self.assertFalse(res_naive.is_valid)
        self.assertIsNone(res_naive.fill_percent)

    def test_determinism_and_cross_bin_isolation(self) -> None:
        ts = datetime(2026, 12, 29, 3, 18, 0, tzinfo=timezone.utc)
        calc = FillLevelCalculator({"BIN-A": 100.0, "BIN-B": 80.0})
        invalid_a = _measured(
            bin_id="BIN-A",
            filtered_cm=None,
            is_valid=False,
            status=SensorStatus.HARDWARE_ERROR,
            error_message="Simulated fault.",
            timestamp_utc=ts,
        )
        valid_b = _measured(bin_id="BIN-B", filtered_cm=20.0, timestamp_utc=ts)

        self.assertFalse(calc.calculate(invalid_a).is_valid)
        r1 = calc.calculate(valid_b)
        r2 = calc.calculate(valid_b)
        self.assertEqual(r1, r2)
        self.assertTrue(r1.is_valid)
        self.assertAlmostEqual(r1.fill_percent or 0.0, 75.0, places=6)

    def test_type_errors_for_invalid_inputs(self) -> None:
        with self.assertRaises(TypeError):
            FillLevelCalculator([("BIN-001", 100.0)])  # type: ignore[arg-type]
        calc = FillLevelCalculator({"BIN-001": 100.0})
        with self.assertRaises(TypeError):
            calc.calculate({"bin_id": "BIN-001"})  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
