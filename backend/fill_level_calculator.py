"""Waste-bin fill percentage calculation module (Phase 4).

Converts validated, median-filtered Phase 3 MeasuredDistance records into
immutable FillLevelResult percentages in [0.0, 100.0] using independent
per-bin depths. Status classification, alerts, MQTT, SQLite, and dashboard
presentation are intentionally kept outside this module.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math

from backend.measurement_pipeline import MeasuredDistance
from simulator.virtual_sensor import SensorStatus


def _validate_non_empty_str(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string.")


def _is_utc_datetime(value: object) -> bool:
    return (
        isinstance(value, datetime)
        and value.tzinfo is not None
        and value.utcoffset() == timedelta(0)
    )


def _is_finite_number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


@dataclass(frozen=True)
class FillLevelResult:
    """Immutable fill-level calculation result derived from MeasuredDistance."""

    bin_id: str
    device_id: str
    source: str
    timestamp_utc: datetime
    distance_cm: float | None
    bin_depth_cm: float | None
    fill_percent: float | None
    is_valid: bool
    error_message: str | None = None

    def __post_init__(self) -> None:
        _validate_non_empty_str("bin_id", self.bin_id)
        _validate_non_empty_str("device_id", self.device_id)
        _validate_non_empty_str("source", self.source)

        if not _is_utc_datetime(self.timestamp_utc):
            raise ValueError("timestamp_utc must be a timezone-aware UTC datetime.")

        if self.distance_cm is not None and not _is_finite_number(self.distance_cm):
            raise ValueError("distance_cm must be a finite numeric value or None.")
        if self.bin_depth_cm is not None:
            if not _is_finite_number(self.bin_depth_cm) or self.bin_depth_cm <= 0:
                raise ValueError("bin_depth_cm must be a finite positive number or None.")

        if not isinstance(self.is_valid, bool):
            raise ValueError("is_valid must be a boolean.")

        if self.is_valid:
            if self.distance_cm is None:
                raise ValueError("Valid FillLevelResult must include distance_cm.")
            if self.bin_depth_cm is None:
                raise ValueError("Valid FillLevelResult must include bin_depth_cm.")
            if self.fill_percent is None or not _is_finite_number(self.fill_percent):
                raise ValueError("Valid FillLevelResult must include a finite fill_percent.")
            if not (0.0 <= self.fill_percent <= 100.0):
                raise ValueError("Valid FillLevelResult fill_percent must be within [0.0, 100.0].")
        else:
            if self.fill_percent is not None:
                raise ValueError("Invalid FillLevelResult must have fill_percent set to None.")
            if not self.error_message or not self.error_message.strip():
                raise ValueError("Invalid FillLevelResult must include a non-empty error_message.")


class FillLevelCalculator:
    """Calculates clamped fill percentages from Phase 3 filtered distances.

    Uses full IEEE-754 floating-point precision internally (no premature rounding).
    Invalid per-bin depth configurations are recorded per bin so correctly
    configured sibling bins continue operating safely.
    """

    def __init__(self, bin_depths_cm: Mapping[str, float]) -> None:
        if not isinstance(bin_depths_cm, Mapping):
            raise TypeError("bin_depths_cm must be a mapping of bin_id to depth in cm.")

        self._bin_depths_cm: dict[str, float] = {}
        self._invalid_bin_configs: dict[str, str] = {}

        for bin_id, depth in bin_depths_cm.items():
            if not isinstance(bin_id, str) or not bin_id.strip():
                self._invalid_bin_configs[repr(bin_id)] = "Invalid bin_id: must be a non-empty string."
                continue
            if not _is_finite_number(depth):
                self._invalid_bin_configs[bin_id] = (
                    f"Invalid bin_depth_cm for '{bin_id}': must be a finite numeric value."
                )
                continue
            depth_f = float(depth)
            if depth_f <= 0.0:
                self._invalid_bin_configs[bin_id] = (
                    f"Invalid bin_depth_cm ({depth_f}) for '{bin_id}': must be greater than 0."
                )
                continue
            self._bin_depths_cm[bin_id] = depth_f

    @property
    def configured_bins(self) -> dict[str, float]:
        """Return a shallow copy of valid per-bin depth configurations."""
        return dict(self._bin_depths_cm)

    @property
    def invalid_bin_configs(self) -> dict[str, str]:
        """Return a shallow copy of invalid per-bin configuration errors."""
        return dict(self._invalid_bin_configs)

    def _invalid_result(
        self,
        measurement: MeasuredDistance,
        message: str,
        *,
        distance_cm: float | None = None,
        bin_depth_cm: float | None = None,
    ) -> FillLevelResult:
        ts = (
            measurement.timestamp_utc
            if _is_utc_datetime(measurement.timestamp_utc)
            else datetime.now(timezone.utc)
        )
        safe_dist = float(distance_cm) if _is_finite_number(distance_cm) else None
        safe_depth = (
            float(bin_depth_cm)
            if _is_finite_number(bin_depth_cm) and float(bin_depth_cm) > 0.0
            else None
        )
        return FillLevelResult(
            bin_id=measurement.bin_id,
            device_id=measurement.device_id,
            source=measurement.source,
            timestamp_utc=ts,
            distance_cm=safe_dist,
            bin_depth_cm=safe_depth,
            fill_percent=None,
            is_valid=False,
            error_message=message,
        )

    def calculate(self, measurement: MeasuredDistance) -> FillLevelResult:
        """Calculate fill percentage using only measurement.filtered_distance_cm."""
        if not isinstance(measurement, MeasuredDistance):
            raise TypeError("measurement must be a MeasuredDistance instance.")

        bin_id = measurement.bin_id
        if bin_id in self._invalid_bin_configs:
            return self._invalid_result(
                measurement,
                self._invalid_bin_configs[bin_id],
                distance_cm=measurement.filtered_distance_cm,
                bin_depth_cm=None,
            )

        depth = self._bin_depths_cm.get(bin_id)
        if depth is None:
            return self._invalid_result(
                measurement,
                f"Unknown bin ID '{bin_id}': no bin depth configured.",
                distance_cm=measurement.filtered_distance_cm,
                bin_depth_cm=None,
            )

        if not _is_utc_datetime(measurement.timestamp_utc):
            return self._invalid_result(
                measurement,
                "Invalid measurement timestamp: timestamp_utc must be timezone-aware UTC.",
                distance_cm=measurement.filtered_distance_cm,
                bin_depth_cm=depth,
            )

        if not measurement.is_valid or measurement.status is not SensorStatus.OK:
            reason = (
                measurement.error_message.strip()
                if isinstance(measurement.error_message, str) and measurement.error_message.strip()
                else f"Invalid measurement with status {measurement.status.value}."
            )
            return self._invalid_result(
                measurement,
                reason,
                distance_cm=measurement.filtered_distance_cm,
                bin_depth_cm=depth,
            )

        filtered = measurement.filtered_distance_cm
        if filtered is None or not _is_finite_number(filtered):
            return self._invalid_result(
                measurement,
                "Cannot calculate fill percentage: filtered_distance_cm is missing or non-finite.",
                distance_cm=None,
                bin_depth_cm=depth,
            )

        distance_f = float(filtered)
        raw_percent = ((depth - distance_f) / depth) * 100.0
        clamped_percent = min(100.0, max(0.0, raw_percent))

        return FillLevelResult(
            bin_id=measurement.bin_id,
            device_id=measurement.device_id,
            source=measurement.source,
            timestamp_utc=measurement.timestamp_utc,
            distance_cm=distance_f,
            bin_depth_cm=depth,
            fill_percent=clamped_percent,
            is_valid=True,
            error_message=None,
        )
