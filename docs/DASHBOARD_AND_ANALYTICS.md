# Dashboard and Analytics

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | **Implemented & Tested** — Phase 6 closed; Phase 7 notifications & Phase 8 SQLite history **implemented** |
| **Last Updated** | 2026-12-29 |

---

## 1. Dashboard Goals (Planned — Phase 6)

> **Status:** **Planned / Architecture Only** — no Streamlit dashboard code has been created or tested yet. Version 1 is **100% simulation-based** (`source = "virtual_esp32_hcsr04"`).

The Phase 6 **Streamlit** dashboard presents live simulated bin state by consuming the existing Phase 2–5 pipeline outputs **without reimplementing** measurement, validation, median filtering, fill-percentage calculation, or status classification (`NORMAL`: `[0, 50)`, `WARNING`: `[50, 80)`, `FULL`: `[80, 100]`, invalid: `UNKNOWN`).

### Planned Component Structure (`dashboard/`)

| Planned File | Responsibility |
| :--- | :--- |
| `dashboard/data_adapter.py` | Pure Python (UI-free, unit-testable) adapter holding `BinSnapshot` and `PipelineDashboardAdapter`: runs single-cycle `MeasurementRunner.run_once()` → `FillLevelCalculator.calculate()` → `BinStatusClassifier.classify()`, and converts snapshots to a `pandas.DataFrame` |
| `dashboard/app.py` | Thin Streamlit UI rendering title, **Simulation-Only** banner, KPI summary row, multi-bin cards, Pandas overview table, manual refresh, and optional controlled auto-refresh |

### Planned Adapter Data Contract (`BinSnapshot`)

```python
@dataclass(frozen=True)
class BinSnapshot:
    bin_id: str
    device_id: str
    source: str                      # "virtual_esp32_hcsr04" (future HW: "esp32_hcsr04")
    filtered_distance_cm: float | None
    bin_depth_cm: float | None
    fill_percent: float | None       # Unrounded internally; display rounded to 1 decimal in UI
    status: BinStatus                # NORMAL | WARNING | FULL | UNKNOWN
    previous_status: BinStatus | None
    status_changed: bool
    is_valid: bool
    timestamp_utc: datetime
    error_message: str | None = None
```

### State Management, Refresh & Error Handling (Planned)

- **Session State (`st.session_state`):** Initialize one `PipelineDashboardAdapter` (single `VirtualESP32Node`, `MeasurementRunner`, `MedianDistanceFilter`, `FillLevelCalculator`, `BinStatusClassifier`) once per session to prevent duplicate runners or lost filter/status history on reruns. Store the latest `snapshots` list in session state.
- **Refresh Strategy:** Default to explicit manual refresh (`Sample / Refresh` button); optional controlled auto-refresh honors `DASHBOARD_REFRESH_SECONDS` without background threads or busy-loops.
- **Error Handling:** `UNKNOWN` / invalid readings render clearly with a gray badge, `N/A` for missing distance/fill %, and preserved `error_message` (never coerced to `NORMAL` or `0%`). Unexpected per-bin errors are isolated and surfaced without crashing the UI.
- **Graceful Reset / Shutdown:** Provide a clean reset control calling filter/classifier `reset_all()`; no persistent handles or background threads exist to leak on exit.
- **Deferred (Out of Scope for Phase 6):** Notifications (Phase 7), SQLite persistence (Phase 8), historical charts/analytics (Phase 9), MQTT integration, and physical hardware connectivity.

---

## 2. Planned Dashboard Layout

```text
+-----------------------------------------------------------------------+
|  Smart Waste Management & Bin Level Detection Dashboard               |
|  [Total Bins]   [Normal]   [Warning]   [Full]   [Offline / Fault]     |
+-----------------------------------------------------------------------+
|  Active Alerts Banner / Collection Priority List                      |
+-----------------------------------------------------------------------+
|  Live Bin Status Cards / Gauges                                       |
|  [BIN-001: 94% FULL]   [BIN-002: 73% WARNING]   [BIN-003: 32% NORMAL] |
+-----------------------------------------------------------------------+
|  Historical Fill Trend Chart (Filter: Bin ID | Date Range)            |
+-----------------------------------------------------------------------+
|  Analytics & Collection Metrics  |  Recent Readings & Logs Table      |
+-----------------------------------------------------------------------+
```

---

## 3. Real-Time Bin Monitoring Features (Planned)

1. **KPI Summary Cards:** Total monitored bins, count in `NORMAL`, `WARNING`, `FULL`, and `OFFLINE`/`FAULT`.
2. **Per-Bin Status Card:** Displays `bin_id`, location, fill percentage progress bar/gauge, distance (`cm`), online/offline badge, data source (`esp32` / `simulator`), and last updated timestamp.
3. **Auto-Refresh Mechanism:** Periodically polls SQLite/backend API (configurable interval, e.g., every 2–5 seconds) without requiring manual browser reloads.
4. **Active Alert Panel:** Highlights unresolved `FULL` and `WARNING` bins sorted by severity and fill percentage.

---

## 4. Historical Data Views (Implemented — Phase 8 Task 3)

- **Source & Isolation:** Backed by read-only queries through `PipelineDashboardAdapter` (`get_historical_telemetry`, `get_historical_notifications`, `get_storage_summary`, `historical_telemetry_dataframe`, `historical_notifications_dataframe`). Rendering or filtering history **never triggers `sample_once()`**.
- **Storage Status & Error Banner:** Surfaces an explicit `st.error` banner when SQLite storage is unavailable or reports `last_storage_error`, without halting live simulation.
- **Filters:** Bin selector (`All bins` or any configured bin ID) and time-range selector (`All time`, `Last 1 hour`, `Last 24 hours`, `Last 7 days`).
- **Summary Metrics:** `Logged readings`, `Logged notifications`, `Hist. NORMAL`, `Hist. WARNING`, and `Hist. FULL`.
- **Empty-Database State:** Displays a clear `st.info` message when no telemetry records have been logged yet.
- **Tables:** Historical telemetry `st.dataframe` (including `raw_distance_cm`, `filtered_distance_cm`, `fill_percent`, `status`, `is_valid`, `error_message`) and historical notifications `st.dataframe` (`COLLECTION_REQUIRED` / `COLLECTION_RESOLVED` with correlation `notification_id`).
- **Note:** Charts and trend analytics remain deferred to Phase 9.

---

## 5. Planned Data Visualizations & Analytics

| Visualization / Metric | Data Source | Analytical Purpose |
| :--- | :--- | :--- |
| **Fill Percentage Line Chart** | `bin_readings` | Track waste accumulation rate and identify sudden drops (collections) |
| **Status Distribution Chart** | `bins` | Snapshot of fleet capacity health (`NORMAL` / `WARNING` / `FULL`) |
| **Average Fill Rate (%/hour)** | `bin_readings` | Measure how quickly specific locations fill up |
| **Collection Frequency** | `collection_events` | Count pickups per bin over a day/week/month |
| **Peak Fill Hours / Days** | `bin_readings` | Optimize collection schedules around high-waste periods |
| **Alert Resolution Time** | `alerts` | Track average time from `FULL` alert to bin emptying |
| **Simple Overflow Estimate (Optional)** | Recent linear slope of `bin_readings` | Estimate time remaining until a bin hits `80%` (`FULL`, aligned with Version 1 threshold) |
