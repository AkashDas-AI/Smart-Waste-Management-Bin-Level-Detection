r"""Thin Streamlit presentation layer for simulated bin monitoring (Phase 6).

Consumes PipelineDashboardAdapter without reimplementing measurement,
fill-level calculation, or alert-classification logic.

Run from the project root:
    .\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys

# Ensure project root is importable when launched via `streamlit run dashboard/app.py`.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import altair as alt
import pandas as pd
import streamlit as st

from backend import BinStatus
from dashboard.analytics import (
    DEFAULT_ANALYTICS_LIMIT,
    STATUS_COLOR_MAP,
    STATUS_ORDER,
    analyze_notification_cycles,
    build_historical_trend_df,
    build_live_fill_df,
    compute_operational_summary,
    compute_status_distribution_df,
    compute_status_totals_df,
)
from dashboard.data_adapter import BinSnapshot, PipelineDashboardAdapter, build_default_adapter

_STATUS_BADGE_MAP: dict[BinStatus, tuple[str, str]] = {
    BinStatus.NORMAL: ("green", ":material/check_circle:"),
    BinStatus.WARNING: ("orange", ":material/warning:"),
    BinStatus.FULL: ("red", ":material/error:"),
    BinStatus.UNKNOWN: ("gray", ":material/help:"),
}


def _default_refresh_seconds() -> int:
    raw = os.getenv("DASHBOARD_REFRESH_SECONDS", "3")
    try:
        parsed = int(raw)
        return max(1, min(60, parsed))
    except ValueError:
        return 3


def _init_session_state() -> PipelineDashboardAdapter:
    if "dashboard_adapter" not in st.session_state:
        st.session_state["dashboard_adapter"] = build_default_adapter()
    if "latest_snapshots" not in st.session_state:
        st.session_state["latest_snapshots"] = ()
    return st.session_state["dashboard_adapter"]


def _render_bin_card(snap: BinSnapshot) -> None:
    color, icon = _STATUS_BADGE_MAP.get(snap.status, ("gray", ":material/help:"))
    with st.container(border=True):
        st.markdown(f"**{snap.bin_id}**")
        st.badge(snap.status.value, icon=icon, color=color)

        fill_display = f"{snap.fill_percent:.1f}%" if snap.fill_percent is not None else "N/A"
        dist_display = (
            f"{snap.filtered_distance_cm:.1f} cm"
            if snap.filtered_distance_cm is not None
            else "N/A"
        )
        st.metric(label="Fill level", value=fill_display)

        if snap.is_valid and snap.fill_percent is not None:
            st.progress(min(1.0, max(0.0, snap.fill_percent / 100.0)))
        else:
            st.caption("Progress unavailable (invalid or missing reading).")

        st.caption(f"Filtered distance: **{dist_display}**")
        st.caption(f"Device: `{snap.device_id}` · Source: `{snap.source}`")
        st.caption(f"Updated: `{snap.timestamp_utc.strftime('%Y-%m-%d %H:%M:%S UTC')}`")

        if snap.status_changed and snap.previous_status is not None:
            st.caption(f"Transition: `{snap.previous_status.value}` → `{snap.status.value}`")

        if not snap.is_valid or snap.status is BinStatus.UNKNOWN:
            st.error(
                snap.error_message or "Reading unavailable or invalid.",
                icon=":material/error:",
                title="Invalid or unavailable reading",
            )


def _render_monitoring_view(adapter: PipelineDashboardAdapter) -> None:
    snapshots: tuple[BinSnapshot, ...] = st.session_state["latest_snapshots"]
    kpis = adapter.compute_kpis(snapshots)

    st.subheader("Overview")
    kpi_cols = st.columns(5)
    kpi_cols[0].metric("Total bins", kpis["total"])
    kpi_cols[1].metric("NORMAL", kpis["normal"])
    kpi_cols[2].metric("WARNING", kpis["warning"])
    kpi_cols[3].metric("FULL", kpis["full"])
    kpi_cols[4].metric("UNKNOWN", kpis["unknown"])

    if not snapshots:
        st.info(
            "No sampling cycle has been executed in this session yet. "
            "Click **Sample / refresh** to collect the first simulated snapshot.",
            icon=":material/info:",
            title="Awaiting first sample",
        )
        st.divider()
        _render_history_section(adapter)
        return

    st.subheader("Bin status cards")
    card_cols = st.columns(min(4, max(1, len(snapshots))))
    for idx, snap in enumerate(snapshots):
        with card_cols[idx % len(card_cols)]:
            _render_bin_card(snap)

    _render_live_fill_chart(snapshots)

    st.subheader("Simulated waste collection notifications")
    active_events = adapter.active_notifications
    if active_events:
        for ev in active_events:
            pct_text = f"{ev.fill_percent:.1f}%" if ev.fill_percent is not None else "N/A"
            ts_text = ev.generated_at_utc.strftime("%Y-%m-%d %H:%M:%S UTC")
            st.error(
                f"Bin `{ev.bin_id}` · Fill: **{pct_text}** · Type: `{ev.notification_type.value}` · "
                f"Generated: `{ts_text}` · Correlation ID: `{ev.notification_id[:8]}`",
                icon=":material/notifications_active:",
                title=f"[SIMULATED] Collection required — {ev.bin_id}",
            )
    else:
        st.caption("No active simulated collection notifications.")

    resolved_events = adapter.resolved_notifications
    if resolved_events:
        with st.expander(f"Recently resolved notifications ({len(resolved_events)})", expanded=False):
            for ev in resolved_events:
                pct_text = f"{ev.fill_percent:.1f}%" if ev.fill_percent is not None else "N/A"
                ts_text = ev.generated_at_utc.strftime("%Y-%m-%d %H:%M:%S UTC")
                st.caption(
                    f"[SIMULATED] `{ev.notification_type.value}` · Bin `{ev.bin_id}` · "
                    f"Fill: **{pct_text}** · Resolved: `{ts_text}` · "
                    f"Correlation ID: `{ev.notification_id[:8]}`"
                )

    st.subheader("Multi-bin overview table")
    df = adapter.to_dataframe(snapshots)
    st.dataframe(
        df,
        hide_index=True,
        width="stretch",
        alt="Multi-bin overview table showing simulated bin status, fill percentage, filtered distance, and UTC timestamp",
    )

    st.divider()
    _render_history_section(adapter)


def _render_live_fill_chart(snapshots: tuple[BinSnapshot, ...]) -> None:
    st.subheader("Current fill level by bin (Live · Simulation-Derived)")
    live_df = build_live_fill_df(snapshots)
    valid_df = live_df[live_df["Is Valid"]].copy()
    invalid_bins = list(live_df.loc[~live_df["Is Valid"], "Bin ID"])

    if valid_df.empty:
        st.info(
            "No valid live fill readings available to plot. Invalid/UNKNOWN bins are never plotted as 0%.",
            icon=":material/info:",
            title="No valid live readings",
        )
        return

    color_scale = alt.Scale(
        domain=["NORMAL", "WARNING", "FULL"],
        range=[STATUS_COLOR_MAP["NORMAL"], STATUS_COLOR_MAP["WARNING"], STATUS_COLOR_MAP["FULL"]],
    )
    bars = (
        alt.Chart(valid_df)
        .mark_bar()
        .encode(
            x=alt.X("Bin ID:N", title="Bin ID"),
            y=alt.Y("Fill %:Q", scale=alt.Scale(domain=[0, 100]), title="Fill %"),
            color=alt.Color("Status:N", scale=color_scale, title="Status"),
            tooltip=["Bin ID", "Status", "Label", "Timestamp (UTC)"],
        )
    )
    rules_df = pd.DataFrame(
        [
            {"Threshold": 50.0, "Rule": "WARNING (50%)"},
            {"Threshold": 80.0, "Rule": "FULL (80%)"},
        ]
    )
    rules = (
        alt.Chart(rules_df)
        .mark_rule(strokeDash=[5, 4], strokeWidth=1.5)
        .encode(
            y="Threshold:Q",
            color=alt.Color(
                "Rule:N",
                scale=alt.Scale(
                    domain=["WARNING (50%)", "FULL (80%)"],
                    range=[STATUS_COLOR_MAP["WARNING"], STATUS_COLOR_MAP["FULL"]],
                ),
                title="Threshold",
            ),
        )
    )
    st.altair_chart(
        (bars + rules).properties(height=280),
        width="stretch",
        alt="Live bar chart comparing current simulated fill percentages by bin with 50% and 80% threshold lines",
    )
    if invalid_bins:
        st.caption(
            f"Excluded from numeric bars (N/A — UNKNOWN, never plotted as 0%): `{', '.join(invalid_bins)}`."
        )


def _render_history_section(adapter: PipelineDashboardAdapter) -> None:
    st.subheader("Historical analytics & records (SQLite — read-only · Simulation-Derived)")
    if adapter.database_path is None:
        st.caption("SQLite persistence is disabled for this session.")
        return

    if not adapter.storage_available:
        st.error(
            adapter.last_storage_error or "SQLite database is unavailable.",
            icon=":material/database:",
            title="Storage unavailable",
        )
        return

    st.caption(
        f"Database: `{adapter.database_path}` · All charts and metrics are simulation-derived. "
        "Viewing history or changing filters never triggers new sensor sampling."
    )
    filter_cols = st.columns(2)
    with filter_cols[0]:
        bin_options = ["All bins", *adapter.registered_bins]
        selected_bin = st.selectbox("Filter historical bin", options=bin_options, index=0)
    with filter_cols[1]:
        range_label = st.selectbox(
            "Historical time range",
            options=["All time", "Last 1 hour", "Last 24 hours", "Last 7 days"],
            index=0,
        )

    bin_filter = None if selected_bin == "All bins" else selected_bin
    bin_ids_filter = None if bin_filter is None else [bin_filter]
    now_utc = datetime.now(timezone.utc)
    start_map = {
        "All time": None,
        "Last 1 hour": now_utc - timedelta(hours=1),
        "Last 24 hours": now_utc - timedelta(hours=24),
        "Last 7 days": now_utc - timedelta(days=7),
    }
    start_utc = start_map[range_label]

    summary = adapter.get_storage_summary(bin_id=bin_filter)
    sum_cols = st.columns(5)
    sum_cols[0].metric("Logged readings", summary["telemetry_count"])
    sum_cols[1].metric("Logged notifications", summary["notification_count"])
    sum_cols[2].metric("Hist. NORMAL", summary["normal"])
    sum_cols[3].metric("Hist. WARNING", summary["warning"])
    sum_cols[4].metric("Hist. FULL", summary["full"])

    if summary["telemetry_count"] == 0 and summary["notification_count"] == 0:
        st.info(
            "No persisted records found in the SQLite database yet. "
            "Run **Sample / refresh** to log simulated readings and notifications.",
            icon=":material/info:",
            title="Database is empty",
        )
        return

    analytics_tel, tel_truncated = adapter.get_analytics_telemetry(
        bin_ids=bin_ids_filter,
        start_utc=start_utc,
        limit=DEFAULT_ANALYTICS_LIMIT,
    )
    analytics_notifs, notif_truncated = adapter.get_analytics_notifications(
        bin_ids=bin_ids_filter,
        start_utc=start_utc,
        limit=DEFAULT_ANALYTICS_LIMIT,
    )
    if tel_truncated or notif_truncated:
        st.caption(
            f"Showing first {DEFAULT_ANALYTICS_LIMIT} chronological records in the selected window (query limit reached)."
        )

    op_summary, op_df = compute_operational_summary(analytics_tel, analytics_notifs)
    cycle_summary, cycle_df = analyze_notification_cycles(analytics_notifs)

    st.markdown("**Simulation-derived operational summary**")
    op_cols = st.columns(6)
    op_cols[0].metric(
        "Avg fill (valid)",
        f"{op_summary.avg_fill_percent:.1f}%" if op_summary.avg_fill_percent is not None else "N/A",
    )
    op_cols[1].metric(
        "Max fill (valid)",
        f"{op_summary.max_fill_percent:.1f}%" if op_summary.max_fill_percent is not None else "N/A",
    )
    op_cols[2].metric("FULL readings", op_summary.full_readings)
    op_cols[3].metric("WARNING readings", op_summary.warning_readings)
    op_cols[4].metric("Simulated cycles", cycle_summary.total_cycles)
    op_cols[5].metric("Unresolved cycles", cycle_summary.unresolved_cycles)

    trend_df = build_historical_trend_df(analytics_tel)
    st.markdown("**Historical fill-level trend (UTC · gaps = invalid/missing, never 0%)**")
    if not trend_df.empty and trend_df["Fill %"].notna().any():
        trend_chart = (
            alt.Chart(trend_df)
            .mark_line(point=True)
            .encode(
                x=alt.X("Reading Time (UTC):T", title="Reading Time (UTC)"),
                y=alt.Y("Fill %:Q", scale=alt.Scale(domain=[0, 100]), title="Fill %"),
                color=alt.Color("Bin ID:N", title="Bin ID"),
                tooltip=["Bin ID", "Status", "Fill %", "Reading Time Label"],
            )
            .properties(height=280)
        )
        st.altair_chart(
            trend_chart,
            width="stretch",
            alt="Historical fill-level line chart in UTC with gaps for invalid or missing readings",
        )
    else:
        st.caption("No valid historical fill percentages in the selected time range.")

    chart_cols = st.columns(2)
    with chart_cols[0]:
        st.markdown("**Status distribution (reading counts)**")
        dist_df = compute_status_distribution_df(analytics_tel)
        if not dist_df.empty:
            status_scale = alt.Scale(
                domain=list(STATUS_ORDER),
                range=[STATUS_COLOR_MAP[s] for s in STATUS_ORDER],
            )
            dist_chart = (
                alt.Chart(dist_df)
                .mark_bar()
                .encode(
                    x=alt.X("Bin ID:N", title="Bin ID"),
                    y=alt.Y("Reading Count:Q", title="Reading Count"),
                    color=alt.Color("Status:N", scale=status_scale, title="Status"),
                    tooltip=["Bin ID", "Status", "Reading Count", "Bin Sample Count"],
                )
                .properties(height=240)
            )
            st.altair_chart(
                dist_chart,
                width="stretch",
                alt="Stacked bar chart showing historical reading counts by status per bin",
            )
            totals_df = compute_status_totals_df(analytics_tel)
            if not totals_df.empty:
                summary_text = " · ".join(
                    f"{row['Status']}: {int(row['Reading Count'])}" for _, row in totals_df.iterrows()
                )
                st.caption(f"Total reading counts — {summary_text}")
        else:
            st.caption("No telemetry readings available for status distribution.")

    with chart_cols[1]:
        st.markdown("**Simulated collection notification cycles**")
        if not cycle_df.empty:
            cycle_long = cycle_df.melt(
                id_vars=["Bin ID"],
                value_vars=["Resolved Cycles", "Unresolved Cycles"],
                var_name="Cycle State",
                value_name="Cycle Count",
            )
            cycle_chart = (
                alt.Chart(cycle_long)
                .mark_bar()
                .encode(
                    x=alt.X("Bin ID:N", title="Bin ID"),
                    y=alt.Y("Cycle Count:Q", title="Cycle Count"),
                    color=alt.Color("Cycle State:N", title="Cycle State"),
                    tooltip=["Bin ID", "Cycle State", "Cycle Count"],
                )
                .properties(height=240)
            )
            st.altair_chart(
                cycle_chart,
                width="stretch",
                alt="Bar chart showing simulated notification cycles per bin grouped by notification ID",
            )
            if cycle_summary.duplicate_events_ignored or cycle_summary.malformed_events:
                st.caption(
                    f"Duplicates ignored: {cycle_summary.duplicate_events_ignored} · "
                    f"Malformed events: {cycle_summary.malformed_events}"
                )
            st.caption("Cycles reflect simulated notification pairs (not confirmed physical pickups).")
        else:
            st.caption("No simulated collection notification cycles in the selected time range.")

    if not op_df.empty:
        st.markdown("**Per-bin operational summary (simulation-derived)**")
        st.dataframe(
            op_df,
            hide_index=True,
            width="stretch",
            alt="Per-bin operational summary showing sample counts, valid fill averages, maxima, and notification cycles",
        )

    tel_records = adapter.get_historical_telemetry(bin_id=bin_filter, start_utc=start_utc, limit=100)
    st.markdown("**Historical telemetry**")
    st.dataframe(
        adapter.historical_telemetry_dataframe(tel_records),
        hide_index=True,
        width="stretch",
        alt="Historical telemetry table loaded read-only from SQLite",
    )

    notif_records = adapter.get_historical_notifications(bin_id=bin_filter, limit=100)
    st.markdown("**Historical notification events**")
    st.dataframe(
        adapter.historical_notifications_dataframe(notif_records),
        hide_index=True,
        width="stretch",
        alt="Historical collection notification events loaded read-only from SQLite",
    )


st.set_page_config(
    page_title="Smart Waste Management — Simulation Dashboard",
    page_icon=":material/delete:",
    layout="wide",
)

adapter = _init_session_state()

st.title("Smart waste management & bin level detection")
st.caption("Project author: Akash Das · Streamlit simulation monitoring dashboard")
st.info(
    "All readings on this dashboard are generated by Python virtual ESP32 and HC-SR04 "
    "sensors (`virtual_esp32_hcsr04`). Notifications and SQLite logging run locally in "
    "simulation mode; no physical hardware or MQTT broker is connected.",
    icon=":material/science:",
    title="SIMULATION ONLY — VERSION 1",
)

with st.sidebar:
    st.header("Sampling controls")
    if st.button("Sample / refresh", icon=":material/refresh:", width="stretch", type="primary"):
        st.session_state["latest_snapshots"] = tuple(adapter.sample_once())

    auto_refresh = st.toggle(
        "Auto-refresh",
        value=False,
        help="Periodically runs a single simulated sample cycle using a Streamlit fragment.",
    )
    refresh_seconds = st.number_input(
        "Refresh interval (seconds)",
        min_value=1,
        max_value=60,
        value=_default_refresh_seconds(),
        step=1,
    )

    st.divider()
    st.caption(
        "Resetting pipeline history clears median-filter and alert-classifier state only. "
        "It does not modify simulated sensor target distances."
    )
    if st.button("Reset pipeline history", icon=":material/restart_alt:", width="stretch"):
        adapter.reset_pipeline_history()
        st.toast("Filter and classifier history cleared.", icon=":material/check:")

if auto_refresh:
    @st.fragment(run_every=int(refresh_seconds))
    def _auto_refresh_section() -> None:
        st.session_state["latest_snapshots"] = tuple(adapter.sample_once())
        _render_monitoring_view(adapter)

    _auto_refresh_section()
else:
    _render_monitoring_view(adapter)
