"""Synchronous multi-bin measurement runner for the Phase 3 distance pipeline.

Reuses VirtualESP32Node without modifying sensor models. Uses a monotonic clock
for interval scheduling while keeping UTC measurement timestamps separate.
"""

from __future__ import annotations

from datetime import datetime, timezone
import math
import time
from typing import Callable

from backend.measurement_pipeline import (
    DistanceValidator,
    MeasuredDistance,
    MedianDistanceFilter,
)
from simulator.virtual_sensor import SensorStatus, VirtualESP32Node


class MeasurementRunner:
    """Executes deterministic single-threaded measurement cycles across bins."""

    def __init__(
        self,
        node: VirtualESP32Node,
        sampling_interval_s: float = 5.0,
        validator: DistanceValidator | None = None,
        distance_filter: MedianDistanceFilter | None = None,
        on_cycle: Callable[[dict[str, MeasuredDistance]], None] | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if (
            isinstance(sampling_interval_s, bool)
            or not isinstance(sampling_interval_s, (int, float))
            or not math.isfinite(sampling_interval_s)
            or sampling_interval_s <= 0
        ):
            raise ValueError("sampling_interval_s must be a positive finite number.")

        self._node = node
        self._sampling_interval_s = float(sampling_interval_s)
        self._validator = validator if validator is not None else DistanceValidator()
        self._filter = distance_filter if distance_filter is not None else MedianDistanceFilter()
        self._on_cycle = on_cycle
        self._clock_fn = clock_fn
        self._sleep_fn = sleep_fn
        self._stop_requested = False

    @property
    def sampling_interval_s(self) -> float:
        return self._sampling_interval_s

    @property
    def stop_requested(self) -> bool:
        return self._stop_requested

    def stop(self) -> None:
        """Request graceful stop after the current measurement cycle."""
        self._stop_requested = True

    def run_once(self) -> dict[str, MeasuredDistance]:
        """Acquire, validate, and filter one reading per registered bin."""
        results: dict[str, MeasuredDistance] = {}
        for bin_id in self._node.registered_bins:
            try:
                raw_reading = self._node.get_reading(bin_id)
                validated = self._validator.validate(raw_reading)
                measured = self._filter.apply(validated)
            except Exception as exc:  # Isolate per-bin faults so other bins still run.
                measured = MeasuredDistance(
                    bin_id=bin_id,
                    device_id=self._node.device_id,
                    source="measurement_runner",
                    timestamp_utc=datetime.now(timezone.utc),
                    raw_distance_cm=None,
                    filtered_distance_cm=None,
                    is_valid=False,
                    status=SensorStatus.HARDWARE_ERROR,
                    filter_name="median",
                    filter_window_size=self._filter.window_size,
                    filter_sample_count=0,
                    error_message=f"Runner exception for bin '{bin_id}': {exc}",
                )
            results[bin_id] = measured

        if self._on_cycle is not None:
            self._on_cycle(results)
        return results

    def run(self, max_cycles: int | None = None) -> list[dict[str, MeasuredDistance]]:
        """Run synchronous measurement cycles separated by sampling_interval_s."""
        if max_cycles is not None:
            if isinstance(max_cycles, bool) or not isinstance(max_cycles, int) or max_cycles < 0:
                raise ValueError("max_cycles must be a non-negative integer or None.")

        self._stop_requested = False
        history: list[dict[str, MeasuredDistance]] = []
        cycles_completed = 0

        try:
            while not self._stop_requested:
                if max_cycles is not None and cycles_completed >= max_cycles:
                    break

                cycle_start = self._clock_fn()
                history.append(self.run_once())
                cycles_completed += 1

                if self._stop_requested:
                    break
                if max_cycles is not None and cycles_completed >= max_cycles:
                    break

                elapsed = max(0.0, self._clock_fn() - cycle_start)
                remaining = max(0.0, self._sampling_interval_s - elapsed)
                if remaining > 0.0:
                    self._sleep_fn(remaining)
        except KeyboardInterrupt:
            self._stop_requested = True

        return history
