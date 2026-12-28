"""Virtual ESP32 and HC-SR04 ultrasonic sensor models for Version 1 simulation.

This module produces raw distance measurements in centimeters only.
Fill-percentage calculation, alert logic, MQTT transport, database storage,
and dashboard rendering are intentionally kept in separate downstream modules.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
import math
import random
from typing import Protocol, runtime_checkable


class SensorStatus(Enum):
    """Distinct operational states reported by a distance sensor reading."""

    OK = "OK"
    OUT_OF_RANGE = "OUT_OF_RANGE"
    TIMEOUT = "TIMEOUT"
    SENSOR_UNAVAILABLE = "SENSOR_UNAVAILABLE"
    HARDWARE_ERROR = "HARDWARE_ERROR"


_FAILURE_STATUSES: tuple[SensorStatus, ...] = (
    SensorStatus.TIMEOUT,
    SensorStatus.SENSOR_UNAVAILABLE,
    SensorStatus.HARDWARE_ERROR,
)


def _utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _validate_non_empty_str(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string.")


def _validate_finite_number(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite numeric value.")


@dataclass(frozen=True)
class VirtualSensorConfig:
    """Validated, immutable configuration for a virtual HC-SR04 bin sensor."""

    bin_id: str = "BIN-001"
    device_id: str = "V-ESP32-BIN-001"
    source: str = "virtual_esp32_hcsr04"
    bin_depth_cm: float = 100.0
    min_distance_cm: float = 2.0
    max_distance_cm: float = 400.0
    sampling_interval_s: float = 5.0
    noise_enabled: bool = True
    noise_std_dev_cm: float = 0.5
    invalid_reading_probability: float = 0.0
    seed: int | None = None

    def __post_init__(self) -> None:
        _validate_non_empty_str("bin_id", self.bin_id)
        _validate_non_empty_str("device_id", self.device_id)
        _validate_non_empty_str("source", self.source)

        _validate_finite_number("bin_depth_cm", self.bin_depth_cm)
        _validate_finite_number("min_distance_cm", self.min_distance_cm)
        _validate_finite_number("max_distance_cm", self.max_distance_cm)
        _validate_finite_number("sampling_interval_s", self.sampling_interval_s)
        _validate_finite_number("noise_std_dev_cm", self.noise_std_dev_cm)
        _validate_finite_number("invalid_reading_probability", self.invalid_reading_probability)

        if self.bin_depth_cm <= 0:
            raise ValueError("bin_depth_cm must be greater than 0.")
        if self.min_distance_cm <= 0:
            raise ValueError("min_distance_cm must be greater than 0.")
        if self.max_distance_cm <= 0:
            raise ValueError("max_distance_cm must be greater than 0.")
        if self.min_distance_cm >= self.max_distance_cm:
            raise ValueError("min_distance_cm must be less than max_distance_cm.")
        if self.sampling_interval_s <= 0:
            raise ValueError("sampling_interval_s must be greater than 0.")
        if not isinstance(self.noise_enabled, bool):
            raise ValueError("noise_enabled must be a boolean.")
        if self.noise_std_dev_cm < 0:
            raise ValueError("noise_std_dev_cm must be non-negative.")
        if not (0.0 <= self.invalid_reading_probability <= 1.0):
            raise ValueError("invalid_reading_probability must be between 0.0 and 1.0.")
        if self.seed is not None and (isinstance(self.seed, bool) or not isinstance(self.seed, int)):
            raise ValueError("seed must be an integer or None.")


@dataclass(frozen=True)
class DistanceReading:
    """Immutable raw distance measurement produced by a DistanceSensor."""

    bin_id: str
    device_id: str
    source: str
    timestamp_utc: datetime
    distance_cm: float | None
    is_valid: bool
    status: SensorStatus
    error_message: str | None = None

    def __post_init__(self) -> None:
        _validate_non_empty_str("bin_id", self.bin_id)
        _validate_non_empty_str("device_id", self.device_id)
        _validate_non_empty_str("source", self.source)

        if not isinstance(self.timestamp_utc, datetime):
            raise ValueError("timestamp_utc must be a datetime object.")
        if self.timestamp_utc.tzinfo is None or self.timestamp_utc.utcoffset() != timedelta(0):
            raise ValueError("timestamp_utc must be timezone-aware UTC.")

        if not isinstance(self.is_valid, bool):
            raise ValueError("is_valid must be a boolean.")
        if not isinstance(self.status, SensorStatus):
            raise ValueError("status must be a SensorStatus member.")

        if self.is_valid:
            if self.status is not SensorStatus.OK:
                raise ValueError("Valid reading must have status SensorStatus.OK.")
            if self.distance_cm is None:
                raise ValueError("Valid reading must include a numeric distance_cm.")
            _validate_finite_number("distance_cm", self.distance_cm)
        else:
            if self.status is SensorStatus.OK:
                raise ValueError("Invalid reading cannot have status SensorStatus.OK.")
            if self.distance_cm is not None:
                _validate_finite_number("distance_cm", self.distance_cm)
            if not self.error_message or not self.error_message.strip():
                raise ValueError("Invalid reading must include a non-empty error_message.")


@runtime_checkable
class DistanceSensor(Protocol):
    """Protocol implemented by virtual and future physical distance sensors."""

    def read_distance(self) -> DistanceReading:
        """Capture and return a single raw distance reading in centimeters."""
        ...


class VirtualHCSR04Sensor:
    """Software model of a top-mounted HC-SR04 ultrasonic sensor.

    Models distance downward from the bin lid to the waste surface:
    larger distances correspond to emptier bins, smaller distances to fuller bins.
    """

    def __init__(
        self,
        config: VirtualSensorConfig | None = None,
        initial_distance_cm: float | None = None,
        failure_mode: SensorStatus | None = None,
    ) -> None:
        self._config = config if config is not None else VirtualSensorConfig()
        self._rng = random.Random(self._config.seed)
        target = self._config.bin_depth_cm if initial_distance_cm is None else initial_distance_cm
        self._target_distance_cm: float = 0.0
        self.set_target_distance(target)
        self._failure_mode: SensorStatus | None = None
        self.set_failure_mode(failure_mode)

    @property
    def config(self) -> VirtualSensorConfig:
        """Return the immutable sensor configuration."""
        return self._config

    @property
    def target_distance_cm(self) -> float:
        """Return the current noiseless target distance in centimeters."""
        return self._target_distance_cm

    def set_target_distance(self, distance_cm: float) -> None:
        """Update the simulated waste-surface distance (cm).

        Out-of-range values are accepted intentionally without silent clamping
        so callers can simulate out-of-range sensor readings explicitly.
        """
        _validate_finite_number("distance_cm", distance_cm)
        self._target_distance_cm = float(distance_cm)

    def set_failure_mode(self, failure_mode: SensorStatus | None) -> None:
        """Force a specific simulated failure status, or clear with None."""
        if failure_mode is not None:
            if not isinstance(failure_mode, SensorStatus):
                raise ValueError("failure_mode must be a SensorStatus member or None.")
            if failure_mode in (SensorStatus.OK, SensorStatus.OUT_OF_RANGE):
                raise ValueError(
                    "failure_mode must be TIMEOUT, SENSOR_UNAVAILABLE, HARDWARE_ERROR, or None."
                )
        self._failure_mode = failure_mode

    def _build_failure_reading(self, status: SensorStatus, message: str) -> DistanceReading:
        return DistanceReading(
            bin_id=self._config.bin_id,
            device_id=self._config.device_id,
            source=self._config.source,
            timestamp_utc=_utc_now(),
            distance_cm=None,
            is_valid=False,
            status=status,
            error_message=message,
        )

    def read_distance(self) -> DistanceReading:
        """Generate a single simulated distance measurement in centimeters."""
        if self._failure_mode is not None:
            return self._build_failure_reading(
                self._failure_mode,
                f"Simulated sensor condition: {self._failure_mode.value}.",
            )

        if self._config.invalid_reading_probability > 0.0:
            if self._rng.random() < self._config.invalid_reading_probability:
                injected = self._rng.choice(_FAILURE_STATUSES)
                return self._build_failure_reading(
                    injected,
                    f"Injected simulated sensor failure: {injected.value}.",
                )

        measured = self._target_distance_cm
        if self._config.noise_enabled and self._config.noise_std_dev_cm > 0.0:
            measured += self._rng.gauss(0.0, self._config.noise_std_dev_cm)
        measured = round(measured, 2)

        if measured < self._config.min_distance_cm or measured > self._config.max_distance_cm:
            return DistanceReading(
                bin_id=self._config.bin_id,
                device_id=self._config.device_id,
                source=self._config.source,
                timestamp_utc=_utc_now(),
                distance_cm=measured,
                is_valid=False,
                status=SensorStatus.OUT_OF_RANGE,
                error_message=(
                    f"Measured distance {measured:.2f} cm is outside valid range "
                    f"[{self._config.min_distance_cm:.2f}, {self._config.max_distance_cm:.2f}] cm."
                ),
            )

        return DistanceReading(
            bin_id=self._config.bin_id,
            device_id=self._config.device_id,
            source=self._config.source,
            timestamp_utc=_utc_now(),
            distance_cm=measured,
            is_valid=True,
            status=SensorStatus.OK,
            error_message=None,
        )


class VirtualESP32Node:
    """Virtual ESP32 device managing one or more DistanceSensor instances.

    Kept intentionally independent of MQTT transport and downstream processing.
    """

    def __init__(self, device_id: str) -> None:
        _validate_non_empty_str("device_id", device_id)
        self._device_id = device_id
        self._sensors: dict[str, DistanceSensor] = {}

    @property
    def device_id(self) -> str:
        """Return the virtual ESP32 device identifier."""
        return self._device_id

    @property
    def registered_bins(self) -> tuple[str, ...]:
        """Return the tuple of registered bin IDs."""
        return tuple(self._sensors.keys())

    def register_sensor(self, bin_id: str, sensor: DistanceSensor) -> None:
        """Register a DistanceSensor under a unique bin_id."""
        _validate_non_empty_str("bin_id", bin_id)
        if bin_id in self._sensors:
            raise ValueError(f"Bin ID '{bin_id}' is already registered on node '{self._device_id}'.")
        if not isinstance(sensor, DistanceSensor):
            raise TypeError("sensor must implement the DistanceSensor protocol.")
        self._sensors[bin_id] = sensor

    def get_reading(self, bin_id: str) -> DistanceReading:
        """Read and return a single measurement for the specified bin_id."""
        if bin_id not in self._sensors:
            raise KeyError(f"Unknown bin ID '{bin_id}' on node '{self._device_id}'.")
        return self._sensors[bin_id].read_distance()

    def read_all(self) -> dict[str, DistanceReading]:
        """Capture readings from every registered sensor keyed by bin_id."""
        return {bin_id: sensor.read_distance() for bin_id, sensor in self._sensors.items()}
