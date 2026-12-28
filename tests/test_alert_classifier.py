"""Deterministic unit tests for Phase 5 bin status classification and transitions."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
import unittest

from backend import (
    BinStatus,
    BinStatusClassifier,
    BinStatusResult,
    FillLevelResult,
)


def _fill(
    fill_percent: float | None = 25.0,
    bin_id: str = "BIN-001",
    is_valid: bool = True,
    error_message: str | None = None,
    timestamp_utc: datetime | None = None,
) -> FillLevelResult:
    return FillLevelResult(
        bin_id=bin_id,
        device_id="V-ESP32-01",
        source="virtual_esp32_hcsr04",
        timestamp_utc=timestamp_utc or datetime.now(timezone.utc),
        distance_cm=50.0 if is_valid else None,
        bin_depth_cm=100.0,
        fill_percent=fill_percent if is_valid else None,
        is_valid=is_valid,
        error_message=error_message,
    )


def _bypassed_fill(
    fill_percent: object,
    bin_id: str = "BIN-001",
    is_valid: bool = True,
    timestamp_utc: datetime | None = None,
) -> FillLevelResult:
    obj = object.__new__(FillLevelResult)
    object.__setattr__(obj, "bin_id", bin_id)
    object.__setattr__(obj, "device_id", "V-ESP32-01")
    object.__setattr__(obj, "source", "virtual_esp32_hcsr04")
    object.__setattr__(obj, "timestamp_utc", timestamp_utc or datetime.now(timezone.utc))
    object.__setattr__(obj, "distance_cm", 50.0)
    object.__setattr__(obj, "bin_depth_cm", 100.0)
    object.__setattr__(obj, "fill_percent", fill_percent)
    object.__setattr__(obj, "is_valid", is_valid)
    object.__setattr__(obj, "error_message", None)
    return obj


class TestBinStatusResult(unittest.TestCase):
    def test_immutability_and_invariants(self) -> None:
        now = datetime.now(timezone.utc)
        valid = BinStatusResult("BIN-001", 40.0, BinStatus.NORMAL, True, None, False, now)
        with self.assertRaises(FrozenInstanceError):
            valid.status = BinStatus.FULL  # type: ignore[misc]

        with self.assertRaises(ValueError):
            BinStatusResult("BIN-001", 40.0, BinStatus.UNKNOWN, True, None, False, now)
        with self.assertRaises(ValueError):
            BinStatusResult("BIN-001", 40.0, BinStatus.UNKNOWN, False, None, False, now, "err")
        with self.assertRaises(ValueError):
            BinStatusResult("BIN-001", None, BinStatus.UNKNOWN, False, None, True, now, "err")
        with self.assertRaises(ValueError):
            BinStatusResult("BIN-001", None, BinStatus.NORMAL, False, None, False, now, "err")


class TestBinStatusClassifier(unittest.TestCase):
    def test_exact_threshold_boundaries(self) -> None:
        cases = [
            (0.0, BinStatus.NORMAL),
            (49.99, BinStatus.NORMAL),
            (50.0, BinStatus.WARNING),
            (79.99, BinStatus.WARNING),
            (80.0, BinStatus.FULL),
            (100.0, BinStatus.FULL),
        ]
        for pct, expected in cases:
            with self.subTest(pct=pct):
                clf = BinStatusClassifier()
                res = clf.classify(_fill(pct))
                self.assertTrue(res.is_valid)
                self.assertIs(res.status, expected)
                self.assertIsNone(res.previous_status)
                self.assertFalse(res.status_changed)

    def test_invalid_out_of_range_and_non_finite_produce_unknown(self) -> None:
        clf = BinStatusClassifier()
        bad_values = [-0.1, 100.01, float("nan"), float("inf"), float("-inf"), None, "50"]
        for bad in bad_values:
            with self.subTest(bad=bad):
                res = clf.classify(_bypassed_fill(bad))
                self.assertFalse(res.is_valid)
                self.assertIs(res.status, BinStatus.UNKNOWN)
                self.assertIsNone(res.fill_percent)
                self.assertFalse(res.status_changed)
                self.assertIsNotNone(res.error_message)

    def test_invalid_fill_result_never_classified_as_normal(self) -> None:
        clf = BinStatusClassifier()
        res = clf.classify(_fill(fill_percent=None, is_valid=False, error_message="Sensor timeout."))
        self.assertFalse(res.is_valid)
        self.assertIs(res.status, BinStatus.UNKNOWN)
        self.assertEqual(res.error_message, "Sensor timeout.")

    def test_full_transition_lifecycle_and_duplicate_suppression(self) -> None:
        clf = BinStatusClassifier()

        r1 = clf.classify(_fill(20.0))
        self.assertIs(r1.status, BinStatus.NORMAL)
        self.assertIsNone(r1.previous_status)
        self.assertFalse(r1.status_changed)

        r2 = clf.classify(_fill(30.0))
        self.assertIs(r2.status, BinStatus.NORMAL)
        self.assertIs(r2.previous_status, BinStatus.NORMAL)
        self.assertFalse(r2.status_changed)

        r3 = clf.classify(_fill(50.0))
        self.assertIs(r3.status, BinStatus.WARNING)
        self.assertIs(r3.previous_status, BinStatus.NORMAL)
        self.assertTrue(r3.status_changed)

        r4 = clf.classify(_fill(80.0))
        self.assertIs(r4.status, BinStatus.FULL)
        self.assertIs(r4.previous_status, BinStatus.WARNING)
        self.assertTrue(r4.status_changed)

        r5 = clf.classify(_fill(60.0))
        self.assertIs(r5.status, BinStatus.WARNING)
        self.assertIs(r5.previous_status, BinStatus.FULL)
        self.assertTrue(r5.status_changed)

        r6 = clf.classify(_fill(10.0))
        self.assertIs(r6.status, BinStatus.NORMAL)
        self.assertIs(r6.previous_status, BinStatus.WARNING)
        self.assertTrue(r6.status_changed)

        # Direct NORMAL -> FULL jump.
        r7 = clf.classify(_fill(95.0))
        self.assertIs(r7.status, BinStatus.FULL)
        self.assertIs(r7.previous_status, BinStatus.NORMAL)
        self.assertTrue(r7.status_changed)

    def test_invalid_reading_preserves_last_valid_and_recovery_compares_correctly(self) -> None:
        clf = BinStatusClassifier()
        clf.classify(_fill(60.0))  # WARNING

        bad = clf.classify(_fill(None, is_valid=False, error_message="Read failed."))
        self.assertIs(bad.status, BinStatus.UNKNOWN)
        self.assertIs(bad.previous_status, BinStatus.WARNING)
        self.assertFalse(bad.status_changed)

        # Recover unchanged -> status_changed=False.
        rec_same = clf.classify(_fill(65.0))
        self.assertIs(rec_same.status, BinStatus.WARNING)
        self.assertIs(rec_same.previous_status, BinStatus.WARNING)
        self.assertFalse(rec_same.status_changed)

        # Outage again, then recover changed -> status_changed=True.
        clf.classify(_fill(None, is_valid=False, error_message="Read failed."))
        rec_changed = clf.classify(_fill(85.0))
        self.assertIs(rec_changed.status, BinStatus.FULL)
        self.assertIs(rec_changed.previous_status, BinStatus.WARNING)
        self.assertTrue(rec_changed.status_changed)

    def test_multi_bin_independence_and_resets(self) -> None:
        clf = BinStatusClassifier()
        a = clf.classify(_fill(10.0, bin_id="BIN-A"))
        b = clf.classify(_fill(60.0, bin_id="BIN-B"))
        c = clf.classify(_fill(90.0, bin_id="BIN-C"))

        self.assertIs(a.status, BinStatus.NORMAL)
        self.assertIs(b.status, BinStatus.WARNING)
        self.assertIs(c.status, BinStatus.FULL)

        # Invalid on BIN-B must not affect BIN-A or BIN-C.
        clf.classify(_fill(None, bin_id="BIN-B", is_valid=False, error_message="fault"))
        self.assertIs(clf.get_last_status("BIN-A"), BinStatus.NORMAL)
        self.assertIs(clf.get_last_status("BIN-B"), BinStatus.WARNING)
        self.assertIs(clf.get_last_status("BIN-C"), BinStatus.FULL)

        clf.reset("BIN-A")
        self.assertIsNone(clf.get_last_status("BIN-A"))
        self.assertIs(clf.get_last_status("BIN-B"), BinStatus.WARNING)
        a_after = clf.classify(_fill(95.0, bin_id="BIN-A"))
        self.assertIsNone(a_after.previous_status)
        self.assertFalse(a_after.status_changed)

        clf.reset_all()
        self.assertEqual(clf.tracked_bins, ())

    def test_timestamp_preservation_and_determinism(self) -> None:
        ts = datetime(2026, 12, 29, 3, 25, 0, tzinfo=timezone.utc)
        c1, c2 = BinStatusClassifier(), BinStatusClassifier()
        r1 = c1.classify(_fill(55.0, timestamp_utc=ts))
        r2 = c2.classify(_fill(55.0, timestamp_utc=ts))
        self.assertEqual(r1, r2)
        self.assertEqual(r1.timestamp_utc, ts)

    def test_empty_bin_id_and_type_error(self) -> None:
        clf = BinStatusClassifier()
        res = clf.classify(_bypassed_fill(25.0, bin_id=""))
        self.assertFalse(res.is_valid)
        self.assertIs(res.status, BinStatus.UNKNOWN)
        self.assertEqual(clf.tracked_bins, ())

        with self.assertRaises(TypeError):
            clf.classify({"fill_percent": 50.0})  # type: ignore[arg-type]

    def test_tight_threshold_neighbors(self) -> None:
        cases = [
            (49.999999, BinStatus.NORMAL),
            (50.000001, BinStatus.WARNING),
            (79.999999, BinStatus.WARNING),
            (80.000001, BinStatus.FULL),
        ]
        for pct, expected in cases:
            with self.subTest(pct=pct):
                res = BinStatusClassifier().classify(_fill(pct))
                self.assertTrue(res.is_valid)
                self.assertIs(res.status, expected)

    def test_boolean_fill_percentages_rejected_as_unknown(self) -> None:
        clf = BinStatusClassifier()
        for bad in (True, False):
            with self.subTest(bad=bad):
                res = clf.classify(_bypassed_fill(bad))
                self.assertFalse(res.is_valid)
                self.assertIs(res.status, BinStatus.UNKNOWN)
                self.assertIsNone(res.fill_percent)

    def test_naive_and_non_utc_timestamps_rejected_as_unknown(self) -> None:
        from datetime import timedelta

        clf = BinStatusClassifier()
        ist = timezone(timedelta(hours=5, minutes=30))
        for bad_ts in (datetime(2026, 12, 29, 3, 27, 0), datetime(2026, 12, 29, 3, 27, 0, tzinfo=ist)):
            with self.subTest(bad_ts=bad_ts):
                res = clf.classify(_bypassed_fill(40.0, timestamp_utc=bad_ts))
                self.assertFalse(res.is_valid)
                self.assertIs(res.status, BinStatus.UNKNOWN)
                self.assertIsNone(res.fill_percent)

    def test_whitespace_bin_id_rejected_and_unknown_bin_reset_noop(self) -> None:
        clf = BinStatusClassifier()
        res = clf.classify(_bypassed_fill(40.0, bin_id="   "))
        self.assertFalse(res.is_valid)
        self.assertIs(res.status, BinStatus.UNKNOWN)
        self.assertEqual(clf.tracked_bins, ())
        self.assertIsNone(clf.get_last_status("MISSING-BIN"))
        clf.reset("MISSING-BIN")  # must not raise

    def test_direct_full_to_normal_transition(self) -> None:
        clf = BinStatusClassifier()
        r1 = clf.classify(_fill(92.0))
        r2 = clf.classify(_fill(8.0))
        self.assertIs(r1.status, BinStatus.FULL)
        self.assertIs(r2.status, BinStatus.NORMAL)
        self.assertIs(r2.previous_status, BinStatus.FULL)
        self.assertTrue(r2.status_changed)

    def test_multiple_consecutive_invalid_readings_preserve_history(self) -> None:
        clf = BinStatusClassifier()
        clf.classify(_fill(88.0))  # FULL
        for _ in range(3):
            bad = clf.classify(_fill(None, is_valid=False, error_message="Repeated outage."))
            self.assertIs(bad.status, BinStatus.UNKNOWN)
            self.assertIs(bad.previous_status, BinStatus.FULL)
            self.assertFalse(bad.status_changed)
        rec = clf.classify(_fill(91.0))
        self.assertIs(rec.status, BinStatus.FULL)
        self.assertIs(rec.previous_status, BinStatus.FULL)
        self.assertFalse(rec.status_changed)


if __name__ == "__main__":
    unittest.main()
