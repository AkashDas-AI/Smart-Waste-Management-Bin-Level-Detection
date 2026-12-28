"""Distance measurement validation and per-bin median filtering pipeline (Phase 3).

Processes raw DistanceReading records from the perception layer into validated,
filtered MeasuredDistance outputs in centimeters only. Fill-percentage calculation,
alert thresholds, MQTT, SQLite, and dashboard logic are strictly excluded.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
import statistics

from simulator.virtual_sensor import DistanceReading, SensorStatus


def _validate_non_empty_str(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string.")


def _validate_finite_number(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite numeric value.")


def _is_utc_datetime(value: object) -> bool:
    return (
        isinstance(value, datetime)
        and value.tzinfo is not None
        and value.utcoffset() == timedelta(0)
    )


def _is_finite_number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


@dataclass(frozen=True)
class MeasuredDistance:
    """Immutable processed distance result retaining raw and filtered measurements."""

    bin_id: str
    device_id: str
    source: str
    timestamp_utc: datetime
    raw_distance_cm: float | None
    filtered_distance_cm: float | None
    is_valid: bool
    status: SensorStatus
    filter_name: str
    filter_window_size: int
    filter_sample_count: int
    error_message: str | None = None

    def __post_init__(self) -> None:
        _validate_non_empty_str("bin_id", self.bin_id)
        _validate_non_empty_str("device_id", self.device_id)
        _validate_non_empty_str("source", self.source)
        _validate_non_empty_str("filter_name", self.filter_name)

        if not _is_utc_datetime(self.timestamp_utc):
            raise ValueError("timestamp_utc must be a timezone-aware UTC datetime.")

        if not isinstance(self.is_valid, bool):
            raise ValueError("is_valid must be a boolean.")
        if not isinstance(self.status, SensorStatus):
            raise ValueError("status must be a SensorStatus member.")

        if isinstance(self.filter_window_size, bool) or not isinstance(self.filter_window_size, int):
            raise ValueError("filter_window_size must be an integer.")
        if self.filter_window_size < 1:
            raise ValueError("filter_window_size must be at least 1.")

        if isinstance(self.filter_sample_count, bool) or not isinstance(self.filter_sample_count, int):
            raise ValueError("filter_sample_count must be an integer.")
        if not (0 <= self.filter_sample_count <= self.filter_window_size):
            raise ValueError("filter_sample_count must be between 0 and filter_window_size.")

        if self.raw_distance_cm is not None:
            _validate_finite_number("raw_distance_cm", self.raw_distance_cm)

        if self.is_valid:
            if self.status is not SensorStatus.OK:
                raise ValueError("Valid MeasuredDistance must have status SensorStatus.OK.")
            if self.raw_distance_cm is None:
                raise ValueError("Valid MeasuredDistance must include raw_distance_cm.")
            if self.filtered_distance_cm is None:
                raise ValueError("Valid MeasuredDistance must include filtered_distance_cm.")
            _validate_finite_number("filtered_distance_cm", self.filtered_distance_cm)
        else:
            if self.status is SensorStatus.OK:
                raise ValueError("Invalid MeasuredDistance cannot have status SensorStatus.OK.")
            if self.filtered_distance_cm is not None:
                raise ValueError("Invalid MeasuredDistance must have filtered_distance_cm set to None.")
            if not self.error_message or not self.error_message.strip():
                raise ValueError("Invalid MeasuredDistance must include a non-empty error_message.")


class DistanceValidator:
    """Validates raw DistanceReading objects without silently clamping bad values."""

    def __init__(self, min_distance_cm: float = 2.0, max_distance_cm: float = 400.0) -> None:
        _validate_finite_number("min_distance_cm", min_distance_cm)
        _validate_finite_number("max_distance_cm", max_distance_cm)
        if min_distance_cm <= 0 or max_distance_cm <= 0:
            raise ValueError("min_distance_cm and max_distance_cm must be greater than 0.")
        if min_distance_cm >= max_distance_cm:
            raise ValueError("min_distance_cm must be less than max_distance_cm.")
        self._min_distance_cm = float(min_distance_cm)
        self._max_distance_cm = float(max_distance_cm)

    @property
    def min_distance_cm(self) -> float:
        return self._min_distance_cm

    @property
    def max_distance_cm(self) -> float:
        return self._max_distance_cm

    def _invalid_copy(
        self,
        reading: DistanceReading,
        status: SensorStatus,
        message: str,
        raw_distance: float | None = None,
    ) -> DistanceReading:
        ts = reading.timestamp_utc if _is_utc_datetime(reading.timestamp_utc) else datetime.now(timezone.utc)
        safe_dist = raw_distance if _is_finite_number(raw_distance) else None
        return DistanceReading(
            bin_id=reading.bin_id if isinstance(reading.bin_id, str) and reading.bin_id.strip() else "UNKNOWN",
            device_id=(
                reading.device_id
                if isinstance(reading.device_id, str) and reading.device_id.strip()
                else "UNKNOWN"
            ),
            source=(
                reading.source
                if isinstance(reading.source, str) and reading.source.strip()
                else "unknown"
            ),
            timestamp_utc=ts,
            distance_cm=float(safe_dist) if safe_dist is not None else None,
            is_valid=False,
            status=status,
            error_message=message,
        )

    def validate(self, reading: DistanceReading) -> DistanceReading:
        """Validate a DistanceReading, preserving original error status and details."""
        if not isinstance(reading, DistanceReading):
            raise TypeError("reading must be a DistanceReading instance.")

        if not _is_utc_datetime(reading.timestamp_utc):
            return self._invalid_copy(
                reading,
                SensorStatus.HARDWARE_ERROR,
                "Invalid reading timestamp: timestamp_utc must be timezone-aware UTC.",
                raw_distance=reading.distance_cm,
            )

        if not isinstance(reading.status, SensorStatus):
            return self._invalid_copy(
                reading,
                SensorStatus.HARDWARE_ERROR,
                "Invalid reading status: must be a SensorStatus member.",
                raw_distance=reading.distance_cm,
            )

        # Already marked invalid by the sensor: preserve original status and message.
        if not reading.is_valid:
            preserved_status = (
                reading.status if reading.status is not SensorStatus.OK else SensorStatus.HARDWARE_ERROR
            )
            preserved_msg = (
                reading.error_message.strip()
                if isinstance(reading.error_message, str) and reading.error_message.strip()
                else f"Invalid sensor reading reported with status {preserved_status.value}."
            )
            return self._invalid_copy(
                reading,
                preserved_status,
                preserved_msg,
                raw_distance=reading.distance_cm,
            )

        # Inconsistent valid flag paired with non-OK status.
        if reading.status is not SensorStatus.OK:
            preserved_msg = (
                reading.error_message.strip()
                if isinstance(reading.error_message, str) and reading.error_message.strip()
                else f"Inconsistent valid reading with non-OK status {reading.status.value}."
            )
            return self._invalid_copy(
                reading,
                reading.status,
                preserved_msg,
                raw_distance=reading.distance_cm,
            )

        # Missing or non-finite numeric distance.
        if reading.distance_cm is None or not _is_finite_number(reading.distance_cm):
            return self._invalid_copy(
                reading,
                SensorStatus.HARDWARE_ERROR,
                "Valid reading must contain a finite numeric distance_cm.",
                raw_distance=None,
            )

        distance = float(reading.distance_cm)
        if distance < self._min_distance_cm or distance > self._max_distance_cm:
            return self._invalid_copy(
                reading,
                SensorStatus.OUT_OF_RANGE,
                (
                    f"Measured distance {distance:.2f} cm is outside valid range "
                    f"[{self._min_distance_cm:.2f}, {self._max_distance_cm:.2f}] cm."
                ),
                raw_distance=distance,
            )

        return reading


class MedianDistanceFilter:
    """Per-bin sliding-window median filter for validated ultrasonic readings."""

    def __init__(self, window_size: int = 5) -> None:
        if isinstance(window_size, bool) or not isinstance(window_size, int):
            raise ValueError("window_size must be an integer.")
        if window_size < 1 or window_size % 2 == 0:
            raise ValueError("window_size must be an odd integer greater than or equal to 1.")
        self._window_size = window_size
        self._windows: dict[str, deque[float]] = {}

    @property
    def window_size(self) -> int:
        return self._window_size

    def reset(self, bin_id: str) -> None:
        """Clear filter history for a single bin_id."""
        self._windows.pop(bin_id, None)

    def reset_all(self) -> None:
        """Clear filter history for all bins."""
        self._windows.clear()

    def apply(self, reading: DistanceReading) -> MeasuredDistance:
        """Apply median filtering to a validated DistanceReading.

        Invalid readings are never inserted into the sliding window and return
        filtered_distance_cm=None while preserving raw_distance_cm and errors.
        """
        window = self._windows.get(reading.bin_id)

        if not reading.is_valid or reading.status is not SensorStatus.OK or reading.distance_cm is None:
            return MeasuredDistance(
                bin_id=reading.bin_id,
                device_id=reading.device_id,
                source=reading.source,
                timestamp_utc=reading.timestamp_utc,
                raw_distance_cm=reading.distance_cm,
                filtered_distance_cm=None,
                is_valid=False,
                status=reading.status if reading.status is not SensorStatus.OK else SensorStatus.HARDWARE_ERROR,
                filter_name="median",
                filter_window_size=self._window_size,
                filter_sample_count=len(window) if window is not None else 0,
                error_message=reading.error_message or "Invalid reading excluded from filter.",
            )

        if window is None:
            window = deque(maxlen=self._window_size)
            self._windows[reading.bin_id] = window

        window.append(float(reading.distance_cm))
        filtered = (
            float(reading.distance_cm)
            if self._window_size == 1
            else round(float(statistics.median(window)), 2)
        )

        return MeasuredDistance(
            bin_id=reading.bin_id,
            device_id=reading.device_id,
            source=reading.source,
            timestamp_utc=reading.timestamp_utc,
            raw_distance_cm=float(reading.distance_cm),
            filtered_distance_cm=filtered,
            is_valid=True,
            status=SensorStatus.OK,
            filter_name="median",
            filter_window_size=self._window_size,
            filter_sample_count=len(window),
            error_message=None,
        )
