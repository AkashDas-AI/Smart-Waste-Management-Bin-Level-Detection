r"""Thin Streamlit presentation layer for simulated bin monitoring (Phase 6).

Consumes PipelineDashboardAdapter without reimplementing measurement,
fill-level calculation, or alert-classification logic.

Run from the project root:
    .\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
"""

from __future__ import annotations

import os
from pathlib import Path
import sys

# Ensure project root is importable when launched via `streamlit run dashboard/app.py`.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from backend import BinStatus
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
        return

    st.subheader("Bin status cards")
    card_cols = st.columns(min(4, max(1, len(snapshots))))
    for idx, snap in enumerate(snapshots):
        with card_cols[idx % len(card_cols)]:
            _render_bin_card(snap)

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


st.set_page_config(
    page_title="Smart Waste Management — Simulation Dashboard",
    page_icon=":material/delete:",
    layout="wide",
)

adapter = _init_session_state()

st.title("Smart waste management & bin level detection")
st.caption("Project author: Akash Das · Phase 6 Streamlit monitoring dashboard")
st.info(
    "All readings on this dashboard are generated by Python virtual ESP32 and HC-SR04 "
    "sensors (`virtual_esp32_hcsr04`). No physical hardware, MQTT, SQLite, or notification "
    "services are connected.",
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
