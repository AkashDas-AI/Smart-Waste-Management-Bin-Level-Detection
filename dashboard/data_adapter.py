"""UI-independent adapter connecting the Phase 2-5 pipeline to the dashboard.

Composes VirtualESP32Node, MeasurementRunner, DistanceValidator,
MedianDistanceFilter, FillLevelCalculator, and BinStatusClassifier without
reimplementing any measurement, fill-percentage, or status-classification logic.

Version 1 is strictly simulation-only (no MQTT, SQLite, notifications, or
physical hardware connectivity).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

import pandas as pd

from backend import (
    BinStatus,
    BinStatusClassifier,
    DistanceValidator,
    FillLevelCalculator,
    MeasurementRunner,
    MedianDistanceFilter,
)
from notifications import (
    ConsoleNotificationChannel,
    NotificationEngine,
    NotificationEvent,
)
from simulator import SensorStatus, VirtualESP32Node, VirtualHCSR04Sensor, VirtualSensorConfig


@dataclass(frozen=True)
class BinSnapshot:
    """Immutable per-bin snapshot produced from a single pipeline cycle."""

    bin_id: str
    device_id: str
    source: str
    filtered_distance_cm: float | None
    bin_depth_cm: float | None
    fill_percent: float | None
    status: BinStatus
    previous_status: BinStatus | None
    status_changed: bool
    is_valid: bool
    timestamp_utc: datetime
    error_message: str | None = None


class PipelineDashboardAdapter:
    """Controlled single-cycle adapter over the existing Phase 2-5 pipeline."""

    def __init__(
        self,
        node: VirtualESP32Node,
        calculator: FillLevelCalculator,
        classifier: BinStatusClassifier | None = None,
        validator: DistanceValidator | None = None,
        distance_filter: MedianDistanceFilter | None = None,
        notification_engine: NotificationEngine | None = None,
        console_channel: ConsoleNotificationChannel | None = None,
    ) -> None:
        self._node = node
        self._validator = validator if validator is not None else DistanceValidator()
        self._filter = distance_filter if distance_filter is not None else MedianDistanceFilter()
        self._calculator = calculator
        self._classifier = classifier if classifier is not None else BinStatusClassifier()
        self._notification_engine = (
            notification_engine if notification_engine is not None else NotificationEngine()
        )
        self._console_channel = (
            console_channel if console_channel is not None else ConsoleNotificationChannel()
        )
        self._runner = MeasurementRunner(
            node=self._node,
            validator=self._validator,
            distance_filter=self._filter,
        )
        self._latest_snapshots: tuple[BinSnapshot, ...] = ()

    @property
    def latest_snapshots(self) -> tuple[BinSnapshot, ...]:
        """Return the last sampled snapshots without triggering a new cycle."""
        return self._latest_snapshots

    @property
    def active_notifications(self) -> tuple[NotificationEvent, ...]:
        """Return active COLLECTION_REQUIRED events (no side effects)."""
        return self._notification_engine.active_notifications

    @property
    def resolved_notifications(self) -> tuple[NotificationEvent, ...]:
        """Return emitted COLLECTION_RESOLVED events (no side effects)."""
        return self._notification_engine.resolved_events

    @property
    def notification_history(self) -> tuple[NotificationEvent, ...]:
        """Return all emitted NotificationEvent objects (no side effects)."""
        return self._notification_engine.event_history

    @property
    def console_channel(self) -> ConsoleNotificationChannel:
        """Return the console notification channel instance."""
        return self._console_channel

    @property
    def registered_bins(self) -> tuple[str, ...]:
        """Return bin IDs registered on the underlying virtual ESP32 node."""
        return self._node.registered_bins

    def sample_once(self) -> list[BinSnapshot]:
        """Execute one controlled measurement, calculation, and classification cycle."""
        measured_cycle = self._runner.run_once()
        snapshots: list[BinSnapshot] = []

        for bin_id, measured in measured_cycle.items():
            try:
                fill_result = self._calculator.calculate(measured)
                status_result = self._classifier.classify(fill_result)

                # Feed each status_result through the shared NotificationEngine once per cycle.
                event = self._notification_engine.process(status_result, source=measured.source)
                if event is not None:
                    self._console_channel.send(event)

                is_valid = bool(measured.is_valid and fill_result.is_valid and status_result.is_valid)
                error_msg = (
                    status_result.error_message
                    or fill_result.error_message
                    or measured.error_message
                )
                snapshots.append(
                    BinSnapshot(
                        bin_id=bin_id,
                        device_id=measured.device_id,
                        source=measured.source,
                        filtered_distance_cm=measured.filtered_distance_cm,
                        bin_depth_cm=fill_result.bin_depth_cm,
                        fill_percent=fill_result.fill_percent if is_valid else None,
                        status=status_result.status if is_valid else BinStatus.UNKNOWN,
                        previous_status=status_result.previous_status,
                        status_changed=status_result.status_changed if is_valid else False,
                        is_valid=is_valid,
                        timestamp_utc=status_result.timestamp_utc,
                        error_message=error_msg,
                    )
                )
            except Exception as exc:
                snapshots.append(
                    BinSnapshot(
                        bin_id=bin_id,
                        device_id=measured.device_id,
                        source=measured.source,
                        filtered_distance_cm=measured.filtered_distance_cm,
                        bin_depth_cm=None,
                        fill_percent=None,
                        status=BinStatus.UNKNOWN,
                        previous_status=self._classifier.get_last_status(bin_id),
                        status_changed=False,
                        is_valid=False,
                        timestamp_utc=datetime.now(timezone.utc),
                        error_message=f"Dashboard adapter error ({type(exc).__name__}): {exc}",
                    )
                )

        self._latest_snapshots = tuple(snapshots)
        return snapshots

    def reset_pipeline_history(self) -> None:
        """Reset median-filter and status-classifier history only.

        Intentionally does NOT modify simulated sensor target distances.
        """
        self._filter.reset_all()
        self._classifier.reset_all()

    @staticmethod
    def compute_kpis(snapshots: Sequence[BinSnapshot]) -> dict[str, int]:
        """Compute overview counts from a sequence of BinSnapshot items."""
        counts = {
            "total": len(snapshots),
            "normal": 0,
            "warning": 0,
            "full": 0,
            "unknown": 0,
        }
        for snap in snapshots:
            if snap.status is BinStatus.NORMAL:
                counts["normal"] += 1
            elif snap.status is BinStatus.WARNING:
                counts["warning"] += 1
            elif snap.status is BinStatus.FULL:
                counts["full"] += 1
            else:
                counts["unknown"] += 1
        return counts

    @staticmethod
    def to_dataframe(snapshots: Sequence[BinSnapshot]) -> pd.DataFrame:
        """Convert BinSnapshot records to a display-ready Pandas DataFrame."""
        columns = [
            "Bin ID",
            "Device ID",
            "Source",
            "Status",
            "Fill %",
            "Filtered Distance (cm)",
            "Bin Depth (cm)",
            "Transition",
            "Timestamp (UTC)",
            "Notes",
        ]
        if not snapshots:
            return pd.DataFrame(columns=columns)

        rows: list[dict[str, str]] = []
        for snap in snapshots:
            fill_str = f"{snap.fill_percent:.1f}%" if snap.fill_percent is not None else "N/A"
            dist_str = (
                f"{snap.filtered_distance_cm:.1f}"
                if snap.filtered_distance_cm is not None
                else "N/A"
            )
            depth_str = f"{snap.bin_depth_cm:.1f}" if snap.bin_depth_cm is not None else "N/A"
            transition_str = (
                f"{snap.previous_status.value} → {snap.status.value}"
                if snap.status_changed and snap.previous_status is not None
                else "—"
            )
            rows.append(
                {
                    "Bin ID": snap.bin_id,
                    "Device ID": snap.device_id,
                    "Source": snap.source,
                    "Status": snap.status.value,
                    "Fill %": fill_str,
                    "Filtered Distance (cm)": dist_str,
                    "Bin Depth (cm)": depth_str,
                    "Transition": transition_str,
                    "Timestamp (UTC)": snap.timestamp_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "Notes": snap.error_message or "OK",
                }
            )
        return pd.DataFrame(rows, columns=columns)


def build_default_adapter() -> PipelineDashboardAdapter:
    """Create the default simulation-only 4-bin adapter for the Streamlit UI."""
    device_id = "V-ESP32-SIM-01"
    node = VirtualESP32Node(device_id=device_id)

    configs = [
        ("BIN-001", 100.0, 72.0, None, 101),          # ~28% NORMAL
        ("BIN-002", 100.0, 38.0, None, 102),          # ~62% WARNING
        ("BIN-003", 120.0, 14.0, None, 103),          # ~88% FULL
        ("BIN-004", 100.0, 50.0, SensorStatus.TIMEOUT, 104),  # UNKNOWN (TIMEOUT)
    ]
    depths: dict[str, float] = {}
    for bin_id, depth_cm, target_cm, failure_mode, seed in configs:
        sensor = VirtualHCSR04Sensor(
            VirtualSensorConfig(
                bin_id=bin_id,
                device_id=device_id,
                bin_depth_cm=depth_cm,
                noise_enabled=True,
                noise_std_dev_cm=0.5,
                seed=seed,
            ),
            initial_distance_cm=target_cm,
            failure_mode=failure_mode,
        )
        node.register_sensor(bin_id, sensor)
        depths[bin_id] = depth_cm

    calculator = FillLevelCalculator(depths)
    return PipelineDashboardAdapter(node=node, calculator=calculator)
