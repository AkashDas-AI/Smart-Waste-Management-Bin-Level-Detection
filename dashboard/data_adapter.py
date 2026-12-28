"""UI-independent adapter connecting the Phase 2-5 pipeline to the dashboard.

Composes VirtualESP32Node, MeasurementRunner, DistanceValidator,
MedianDistanceFilter, FillLevelCalculator, and BinStatusClassifier without
reimplementing any measurement, fill-percentage, or status-classification logic.

Version 1 is strictly simulation-only: local notifications and SQLite logging
are connected, with no MQTT or physical hardware connectivity.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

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
from storage import (
    NotificationRepository,
    SQLiteDatabase,
    TelemetryRecord,
    TelemetryRepository,
)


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
        database: SQLiteDatabase | None = None,
        telemetry_repo: TelemetryRepository | None = None,
        notification_repo: NotificationRepository | None = None,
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
        self._database = database
        self._telemetry_repo = telemetry_repo
        self._notification_repo = notification_repo
        if self._database is not None:
            if self._telemetry_repo is None:
                self._telemetry_repo = TelemetryRepository(self._database)
            if self._notification_repo is None:
                self._notification_repo = NotificationRepository(self._database)
        self._last_storage_error: str | None = (
            self._database.last_error if self._database is not None else None
        )
        self._runner = MeasurementRunner(
            node=self._node,
            validator=self._validator,
            distance_filter=self._filter,
        )
        self._latest_snapshots: tuple[BinSnapshot, ...] = ()

    @property
    def database_path(self) -> str | None:
        """Return configured SQLite database path, if persistence is enabled."""
        return self._database.db_path if self._database is not None else None

    @property
    def storage_available(self) -> bool:
        """Return True when SQLite storage is configured and has no active error."""
        if self._database is None:
            return False
        if self._database.last_error is not None:
            return False
        return self._last_storage_error is None

    @property
    def last_storage_error(self) -> str | None:
        """Return the latest SQLite error message, if any."""
        if self._last_storage_error is not None:
            return self._last_storage_error
        return self._database.last_error if self._database is not None else None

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
        storage_attempted = False
        cycle_storage_error: str | None = None

        for bin_id, measured in measured_cycle.items():
            try:
                fill_result = self._calculator.calculate(measured)
                status_result = self._classifier.classify(fill_result)

                # Feed each status_result through the shared NotificationEngine once per cycle.
                event = self._notification_engine.process(status_result, source=measured.source)
                if event is not None:
                    self._console_channel.send(event)
                    if self._notification_repo is not None:
                        storage_attempted = True
                        inserted = self._notification_repo.insert(event)
                        if not inserted and self._notification_repo.last_error is not None:
                            cycle_storage_error = self._notification_repo.last_error

                is_valid = bool(measured.is_valid and fill_result.is_valid and status_result.is_valid)
                error_msg = (
                    status_result.error_message
                    or fill_result.error_message
                    or measured.error_message
                )
                snap = BinSnapshot(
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
                snapshots.append(snap)

                if self._telemetry_repo is not None:
                    storage_attempted = True
                    record = TelemetryRecord(
                        bin_id=snap.bin_id,
                        device_id=snap.device_id,
                        source=snap.source,
                        raw_distance_cm=measured.raw_distance_cm,
                        filtered_distance_cm=snap.filtered_distance_cm,
                        bin_depth_cm=snap.bin_depth_cm,
                        fill_percent=snap.fill_percent,
                        status=snap.status,
                        is_valid=snap.is_valid,
                        reading_timestamp_utc=snap.timestamp_utc,
                        error_message=snap.error_message,
                    )
                    row_id = self._telemetry_repo.insert(record)
                    if row_id is None and self._telemetry_repo.last_error is not None:
                        cycle_storage_error = self._telemetry_repo.last_error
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

        if storage_attempted:
            if cycle_storage_error is not None:
                self._last_storage_error = cycle_storage_error
            elif self._database is not None and self._database.last_error is None:
                self._last_storage_error = None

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


    def get_historical_telemetry(
        self,
        bin_id: str | None = None,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
        limit: int = 100,
    ) -> list[TelemetryRecord]:
        """Query persisted telemetry without triggering sensor sampling."""
        if self._telemetry_repo is None:
            return []
        if bin_id is not None:
            records = self._telemetry_repo.get_by_bin_and_range(
                bin_id=bin_id,
                start_utc=start_utc,
                end_utc=end_utc,
                limit=limit,
            )
            records.reverse()  # newest-first for table display
        else:
            records = self._telemetry_repo.get_recent(limit=limit)
            if start_utc is not None:
                records = [r for r in records if r.reading_timestamp_utc >= start_utc]
            if end_utc is not None:
                records = [r for r in records if r.reading_timestamp_utc <= end_utc]
        if self._telemetry_repo.last_error is not None:
            self._last_storage_error = self._telemetry_repo.last_error
        return records

    def get_historical_notifications(
        self,
        bin_id: str | None = None,
        limit: int = 100,
    ) -> list[NotificationEvent]:
        """Query persisted notification events without triggering sensor sampling."""
        if self._notification_repo is None:
            return []
        events = self._notification_repo.get_recent(limit=limit, bin_id=bin_id)
        if self._notification_repo.last_error is not None:
            self._last_storage_error = self._notification_repo.last_error
        return events

    def get_storage_summary(self, bin_id: str | None = None) -> dict[str, int]:
        """Return persisted record and status counts without triggering sampling."""
        summary = {
            "telemetry_count": 0,
            "notification_count": 0,
            "normal": 0,
            "warning": 0,
            "full": 0,
            "unknown": 0,
        }
        if self._telemetry_repo is None or self._notification_repo is None:
            return summary
        summary["telemetry_count"] = self._telemetry_repo.count(bin_id=bin_id)
        summary["notification_count"] = self._notification_repo.count(bin_id=bin_id)
        for rec in self._telemetry_repo.get_recent(limit=1000, bin_id=bin_id):
            summary[rec.status.value.lower()] += 1
        return summary

    def get_analytics_telemetry(
        self,
        bin_ids: Sequence[str] | None = None,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
        limit: int = 500,
    ) -> tuple[list[TelemetryRecord], bool]:
        """Fetch bounded historical telemetry chronologically (returns records, truncated)."""
        if self._telemetry_repo is None:
            return [], False
        bounded = max(1, min(int(limit), 2000))
        rows = self._telemetry_repo.get_by_range(
            bin_ids=list(bin_ids) if bin_ids is not None else None,
            start_utc=start_utc,
            end_utc=end_utc,
            limit=bounded + 1,
        )
        if self._telemetry_repo.last_error is not None:
            self._last_storage_error = self._telemetry_repo.last_error
        truncated = len(rows) > bounded
        return rows[:bounded], truncated

    def get_analytics_notifications(
        self,
        bin_ids: Sequence[str] | None = None,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
        limit: int = 500,
    ) -> tuple[list[NotificationEvent], bool]:
        """Fetch bounded historical notifications chronologically (returns events, truncated)."""
        if self._notification_repo is None:
            return [], False
        bounded = max(1, min(int(limit), 2000))
        rows = self._notification_repo.get_by_range(
            bin_ids=list(bin_ids) if bin_ids is not None else None,
            start_utc=start_utc,
            end_utc=end_utc,
            limit=bounded + 1,
        )
        if self._notification_repo.last_error is not None:
            self._last_storage_error = self._notification_repo.last_error
        truncated = len(rows) > bounded
        return rows[:bounded], truncated

    @staticmethod
    def historical_telemetry_dataframe(records: Sequence[TelemetryRecord]) -> pd.DataFrame:
        columns = [
            "Bin ID",
            "Device ID",
            "Source",
            "Status",
            "Raw Distance (cm)",
            "Filtered Distance (cm)",
            "Fill %",
            "Valid",
            "Reading Time (UTC)",
            "Error",
        ]
        if not records:
            return pd.DataFrame(columns=columns)
        rows = [
            {
                "Bin ID": r.bin_id,
                "Device ID": r.device_id,
                "Source": r.source,
                "Status": r.status.value,
                "Raw Distance (cm)": f"{r.raw_distance_cm:.1f}" if r.raw_distance_cm is not None else "N/A",
                "Filtered Distance (cm)": (
                    f"{r.filtered_distance_cm:.1f}" if r.filtered_distance_cm is not None else "N/A"
                ),
                "Fill %": f"{r.fill_percent:.1f}%" if r.fill_percent is not None else "N/A",
                "Valid": "Yes" if r.is_valid else "No",
                "Reading Time (UTC)": r.reading_timestamp_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
                "Error": r.error_message or "—",
            }
            for r in records
        ]
        return pd.DataFrame(rows, columns=columns)

    @staticmethod
    def historical_notifications_dataframe(events: Sequence[NotificationEvent]) -> pd.DataFrame:
        columns = [
            "Event Type",
            "Bin ID",
            "Status",
            "Fill %",
            "Correlation ID",
            "Generated Time (UTC)",
            "Message",
        ]
        if not events:
            return pd.DataFrame(columns=columns)
        rows = [
            {
                "Event Type": e.notification_type.value,
                "Bin ID": e.bin_id,
                "Status": e.status.value,
                "Fill %": f"{e.fill_percent:.1f}%" if e.fill_percent is not None else "N/A",
                "Correlation ID": e.notification_id[:8],
                "Generated Time (UTC)": e.generated_at_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
                "Message": e.message,
            }
            for e in events
        ]
        return pd.DataFrame(rows, columns=columns)


def build_default_adapter(
    *,
    enable_persistence: bool = True,
    db_path: str | Path | None = None,
) -> PipelineDashboardAdapter:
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
    database: SQLiteDatabase | None = None
    if enable_persistence:
        database = SQLiteDatabase(db_path=db_path)
        database.initialize()
    return PipelineDashboardAdapter(node=node, calculator=calculator, database=database)
