"""UI-free analytics engine for simulation-derived smart-bin metrics (Phase 9).

Pure Python / Pandas transformations consuming live BinSnapshot records and
persisted TelemetryRecord / NotificationEvent sequences. Completely decoupled
from Streamlit and sensor sampling.

Correctness guarantees:
- UNKNOWN / invalid / missing fill values remain None/NaN (never coerced to 0%).
- Live snapshots and historical records are processed in separate functions.
- Collection cycles are correlated strictly by shared notification_id; duplicate
  event_id values never inflate cycle counts.
- Notification events represent simulated level drops, never physical pickups.
- Unequal per-bin sample counts are explicitly exposed alongside comparisons.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

import pandas as pd

from backend.alert_classifier import BinStatus
from notifications.models import NotificationEvent, NotificationType
from storage.repositories import TelemetryRecord

if TYPE_CHECKING:
    from dashboard.data_adapter import BinSnapshot

DEFAULT_ANALYTICS_LIMIT = 500
MAX_ANALYTICS_LIMIT = 2000

STATUS_ORDER: tuple[str, ...] = ("NORMAL", "WARNING", "FULL", "UNKNOWN")
STATUS_COLOR_MAP: dict[str, str] = {
    "NORMAL": "#2e7d32",
    "WARNING": "#ed6c02",
    "FULL": "#d32f2f",
    "UNKNOWN": "#757575",
}


def clamp_analytics_limit(limit: int) -> int:
    """Validate and bound a requested analytics query limit."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("Analytics query limit must be a positive integer.")
    return min(limit, MAX_ANALYTICS_LIMIT)


def _ensure_utc(dt: datetime, name: str) -> datetime:
    if not isinstance(dt, datetime) or dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise ValueError(f"{name} must be a timezone-aware UTC datetime.")
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class NotificationCycleSummary:
    """Aggregated simulated collection-notification cycle counts."""

    total_cycles: int
    resolved_cycles: int
    unresolved_cycles: int
    duplicate_events_ignored: int
    malformed_events: int


@dataclass(frozen=True)
class OperationalSummary:
    """Aggregated simulation-derived operational metrics from stored records."""

    total_readings: int
    valid_readings: int
    unknown_readings: int
    avg_fill_percent: float | None
    max_fill_percent: float | None
    full_readings: int
    warning_readings: int
    total_cycles: int
    unresolved_cycles: int


def build_live_fill_df(snapshots: Sequence[BinSnapshot]) -> pd.DataFrame:
    """Build a DataFrame for the live bin fill-level comparison chart.

    Accepts live BinSnapshot records ONLY. UNKNOWN / invalid fill values stay
    None so they are never plotted as 0%.
    """
    columns = ["Bin ID", "Fill %", "Status", "Label", "Is Valid", "Timestamp (UTC)"]
    if not snapshots:
        return pd.DataFrame(columns=columns)

    rows = []
    for snap in snapshots:
        is_valid_fill = bool(snap.is_valid and snap.fill_percent is not None)
        rows.append(
            {
                "Bin ID": snap.bin_id,
                "Fill %": float(snap.fill_percent) if is_valid_fill else None,
                "Status": snap.status.value,
                "Label": f"{snap.fill_percent:.1f}%" if is_valid_fill else "N/A — UNKNOWN",
                "Is Valid": is_valid_fill,
                "Timestamp (UTC)": snap.timestamp_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
            }
        )
    return pd.DataFrame(rows, columns=columns)


def build_historical_trend_df(
    records: Sequence[TelemetryRecord],
    *,
    bin_ids: Sequence[str] | None = None,
    start_utc: datetime | None = None,
    end_utc: datetime | None = None,
    limit: int | None = None,
) -> pd.DataFrame:
    """Build a chronologically sorted historical fill-level trend DataFrame.

    Invalid/missing fill percentages remain None/NaN so charts leave gaps
    instead of plotting 0% or interpolating across outages.
    """
    columns = [
        "Bin ID",
        "Reading Time (UTC)",
        "Reading Time Label",
        "Fill %",
        "Status",
        "Is Valid",
    ]
    start_bound = _ensure_utc(start_utc, "start_utc") if start_utc is not None else None
    end_bound = _ensure_utc(end_utc, "end_utc") if end_utc is not None else None
    allowed_bins = set(bin_ids) if bin_ids is not None else None

    filtered: list[TelemetryRecord] = []
    for rec in records:
        if allowed_bins is not None and rec.bin_id not in allowed_bins:
            continue
        ts = _ensure_utc(rec.reading_timestamp_utc, "reading_timestamp_utc")
        if start_bound is not None and ts < start_bound:
            continue
        if end_bound is not None and ts > end_bound:
            continue
        filtered.append(rec)

    filtered.sort(key=lambda r: (r.reading_timestamp_utc, r.record_id or 0))
    if limit is not None:
        bounded = clamp_analytics_limit(limit)
        filtered = filtered[:bounded]

    if not filtered:
        return pd.DataFrame(columns=columns)

    rows = []
    for rec in filtered:
        fill_val = float(rec.fill_percent) if rec.is_valid and rec.fill_percent is not None else None
        rows.append(
            {
                "Bin ID": rec.bin_id,
                "Reading Time (UTC)": rec.reading_timestamp_utc,
                "Reading Time Label": rec.reading_timestamp_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
                "Fill %": fill_val,
                "Status": rec.status.value,
                "Is Valid": rec.is_valid,
            }
        )
    return pd.DataFrame(rows, columns=columns)


def compute_status_distribution_df(records: Sequence[TelemetryRecord]) -> pd.DataFrame:
    """Count NORMAL, WARNING, FULL, and UNKNOWN **readings** per bin.

    Explicitly discloses each bin's total sample count so unequal sampling
    frequencies are visible when comparing bins.
    """
    columns = ["Bin ID", "Status", "Reading Count", "Bin Sample Count"]
    if not records:
        return pd.DataFrame(columns=columns)

    counts: dict[str, dict[str, int]] = {}
    totals: dict[str, int] = {}
    for rec in records:
        bin_counts = counts.setdefault(rec.bin_id, {s: 0 for s in STATUS_ORDER})
        bin_counts[rec.status.value] = bin_counts.get(rec.status.value, 0) + 1
        totals[rec.bin_id] = totals.get(rec.bin_id, 0) + 1

    rows = []
    for bin_id in sorted(counts):
        for status_name in STATUS_ORDER:
            rows.append(
                {
                    "Bin ID": bin_id,
                    "Status": status_name,
                    "Reading Count": counts[bin_id].get(status_name, 0),
                    "Bin Sample Count": totals[bin_id],
                }
            )
    return pd.DataFrame(rows, columns=columns)


def compute_status_totals_df(records: Sequence[TelemetryRecord]) -> pd.DataFrame:
    """Aggregate total reading counts per status across the filtered dataset."""
    columns = ["Status", "Reading Count"]
    totals = {s: 0 for s in STATUS_ORDER}
    for rec in records:
        totals[rec.status.value] = totals.get(rec.status.value, 0) + 1
    if not records:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(
        [{"Status": status_name, "Reading Count": totals[status_name]} for status_name in STATUS_ORDER],
        columns=columns,
    )


def analyze_notification_cycles(
    events: Sequence[NotificationEvent],
) -> tuple[NotificationCycleSummary, pd.DataFrame]:
    """Group notification events strictly by shared notification_id.

    Each unique COLLECTION_REQUIRED starts one simulated cycle. A matching
    COLLECTION_RESOLVED closes that cycle without creating a second cycle.
    Duplicate event_id values are ignored, and orphan/duplicate lifecycle
    events are counted as malformed for observability.
    """
    columns = [
        "Bin ID",
        "Total Cycles",
        "Resolved Cycles",
        "Unresolved Cycles",
        "Malformed Events",
    ]
    if not events:
        return (
            NotificationCycleSummary(
                total_cycles=0,
                resolved_cycles=0,
                unresolved_cycles=0,
                duplicate_events_ignored=0,
                malformed_events=0,
            ),
            pd.DataFrame(columns=columns),
        )

    seen_event_ids: set[str] = set()
    duplicates_ignored = 0
    grouped: dict[str, dict[str, object]] = {}
    malformed_by_bin: dict[str, int] = {}

    sorted_events = sorted(events, key=lambda e: (e.generated_at_utc, e.event_id))
    for ev in sorted_events:
        if ev.event_id in seen_event_ids:
            duplicates_ignored += 1
            continue
        seen_event_ids.add(ev.event_id)

        entry = grouped.setdefault(
            ev.notification_id,
            {
                "bin_id": ev.bin_id,
                "required_count": 0,
                "resolved_count": 0,
            },
        )
        if entry["bin_id"] != ev.bin_id:
            malformed_by_bin[ev.bin_id] = malformed_by_bin.get(ev.bin_id, 0) + 1
            continue

        if ev.notification_type is NotificationType.COLLECTION_REQUIRED:
            entry["required_count"] = int(entry["required_count"]) + 1
        elif ev.notification_type is NotificationType.COLLECTION_RESOLVED:
            entry["resolved_count"] = int(entry["resolved_count"]) + 1

    per_bin: dict[str, dict[str, int]] = {}
    total_cycles = 0
    resolved_cycles = 0
    unresolved_cycles = 0
    malformed_total = sum(malformed_by_bin.values())

    for bin_id, count in malformed_by_bin.items():
        per_bin.setdefault(
            bin_id,
            {"total": 0, "resolved": 0, "unresolved": 0, "malformed": 0},
        )["malformed"] += count

    for entry in grouped.values():
        bin_id = str(entry["bin_id"])
        req_count = int(entry["required_count"])
        res_count = int(entry["resolved_count"])
        bucket = per_bin.setdefault(
            bin_id,
            {"total": 0, "resolved": 0, "unresolved": 0, "malformed": 0},
        )

        if req_count == 0 and res_count > 0:
            # Orphan resolution event without a matching required event.
            bucket["malformed"] += res_count
            malformed_total += res_count
            continue

        if req_count > 1:
            extra_req = req_count - 1
            bucket["malformed"] += extra_req
            malformed_total += extra_req

        if res_count > 1:
            extra_res = res_count - 1
            bucket["malformed"] += extra_res
            malformed_total += extra_res

        bucket["total"] += 1
        total_cycles += 1
        if res_count >= 1:
            bucket["resolved"] += 1
            resolved_cycles += 1
        else:
            bucket["unresolved"] += 1
            unresolved_cycles += 1

    rows = [
        {
            "Bin ID": bin_id,
            "Total Cycles": vals["total"],
            "Resolved Cycles": vals["resolved"],
            "Unresolved Cycles": vals["unresolved"],
            "Malformed Events": vals["malformed"],
        }
        for bin_id, vals in sorted(per_bin.items())
    ]
    return (
        NotificationCycleSummary(
            total_cycles=total_cycles,
            resolved_cycles=resolved_cycles,
            unresolved_cycles=unresolved_cycles,
            duplicate_events_ignored=duplicates_ignored,
            malformed_events=malformed_total,
        ),
        pd.DataFrame(rows, columns=columns),
    )


def compute_operational_summary(
    records: Sequence[TelemetryRecord],
    events: Sequence[NotificationEvent],
) -> tuple[OperationalSummary, pd.DataFrame]:
    """Compute simulation-derived operational summaries from stored data only."""
    columns = [
        "Bin ID",
        "Total Readings",
        "Valid Readings",
        "UNKNOWN Readings",
        "Avg Fill %",
        "Max Fill %",
        "Most Recent Valid Fill %",
        "Most Recent Valid (UTC)",
        "Total Cycles",
        "Unresolved Cycles",
    ]
    cycle_summary, cycle_df = analyze_notification_cycles(events)
    cycle_map: dict[str, tuple[int, int]] = {}
    for _, row in cycle_df.iterrows():
        cycle_map[str(row["Bin ID"])] = (int(row["Total Cycles"]), int(row["Unresolved Cycles"]))

    valid_fills: list[float] = []
    full_count = 0
    warning_count = 0
    unknown_count = 0
    per_bin: dict[str, dict[str, object]] = {}

    for rec in records:
        bucket = per_bin.setdefault(
            rec.bin_id,
            {
                "total": 0,
                "valid": 0,
                "unknown": 0,
                "fills": [],
                "latest_valid_ts": None,
                "latest_valid_fill": None,
            },
        )
        bucket["total"] = int(bucket["total"]) + 1
        if rec.status is BinStatus.FULL:
            full_count += 1
        elif rec.status is BinStatus.WARNING:
            warning_count += 1
        elif rec.status is BinStatus.UNKNOWN:
            unknown_count += 1

        if rec.is_valid and rec.fill_percent is not None:
            fill_val = float(rec.fill_percent)
            valid_fills.append(fill_val)
            bucket["valid"] = int(bucket["valid"]) + 1
            bucket["fills"].append(fill_val)  # type: ignore[union-attr]
            prev_ts = bucket["latest_valid_ts"]
            if prev_ts is None or rec.reading_timestamp_utc >= prev_ts:  # type: ignore[operator]
                bucket["latest_valid_ts"] = rec.reading_timestamp_utc
                bucket["latest_valid_fill"] = fill_val
        else:
            bucket["unknown"] = int(bucket["unknown"]) + 1

    all_bins = sorted(set(per_bin.keys()) | set(cycle_map.keys()))
    rows = []
    for bin_id in all_bins:
        bucket = per_bin.get(
            bin_id,
            {
                "total": 0,
                "valid": 0,
                "unknown": 0,
                "fills": [],
                "latest_valid_ts": None,
                "latest_valid_fill": None,
            },
        )
        fills: list[float] = bucket["fills"]  # type: ignore[assignment]
        latest_ts: datetime | None = bucket["latest_valid_ts"]  # type: ignore[assignment]
        latest_fill: float | None = bucket["latest_valid_fill"]  # type: ignore[assignment]
        b_cycles, b_unresolved = cycle_map.get(bin_id, (0, 0))
        rows.append(
            {
                "Bin ID": bin_id,
                "Total Readings": int(bucket["total"]),
                "Valid Readings": int(bucket["valid"]),
                "UNKNOWN Readings": int(bucket["unknown"]),
                "Avg Fill %": f"{(sum(fills) / len(fills)):.1f}%" if fills else "N/A",
                "Max Fill %": f"{max(fills):.1f}%" if fills else "N/A",
                "Most Recent Valid Fill %": f"{latest_fill:.1f}%" if latest_fill is not None else "N/A",
                "Most Recent Valid (UTC)": (
                    latest_ts.strftime("%Y-%m-%d %H:%M:%S UTC") if latest_ts is not None else "N/A"
                ),
                "Total Cycles": b_cycles,
                "Unresolved Cycles": b_unresolved,
            }
        )

    summary = OperationalSummary(
        total_readings=len(records),
        valid_readings=len(valid_fills),
        unknown_readings=unknown_count,
        avg_fill_percent=(sum(valid_fills) / len(valid_fills)) if valid_fills else None,
        max_fill_percent=max(valid_fills) if valid_fills else None,
        full_readings=full_count,
        warning_readings=warning_count,
        total_cycles=cycle_summary.total_cycles,
        unresolved_cycles=cycle_summary.unresolved_cycles,
    )
    return summary, pd.DataFrame(rows, columns=columns)
