# Dashboard and Analytics

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Phase 6–8 Implemented; **Phase 9 Analytics & Altair Visualizations Implemented & Tested (Task 2)** |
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

---

## 6. Phase 9 Visualization & Analytics Implementation (`dashboard/analytics.py`, `dashboard/app.py`)

> **Status:** **Implemented and tested** (Phase 9 Task 2). Version 1 remains **100% simulation-only** (`source = "virtual_esp32_hcsr04"`). All charts and metrics are labelled **Simulation-Derived**. No new dependencies were added (`altair 6.4.0`, `pandas 3.1.2`, `streamlit 1.69.0`).

### 6.1 Chart Technology Decision (Zero New Dependencies)

Already installed inside `.venv` (verified via `pip list` in `DEPENDENCIES_AND_CONFIGURATION.md`):
- **`altair 6.4.0`** (primary chart engine via `st.altair_chart`) — supports explicit axis formatting, UTC timestamps, custom status color palettes (`NORMAL` green, `WARNING` orange, `FULL` red, `UNKNOWN` gray), null/gap handling without coercing `NULL` to `0`, and layered threshold lines (`50%` WARNING, `80%` FULL).
- **`pandas 3.1.2`** — pure DataFrame preparation, grouping, and aggregation.
- **`streamlit 1.69.0`** — presentation layer using `width="stretch"` and accessible `alt=` descriptions.
- **No new packages** added to `requirements.txt`.

### 6.2 Planned Module Decomposition

| Planned Module | Responsibility |
| :--- | :--- |
| `dashboard/analytics.py` | Pure Python/Pandas transformation functions (`build_live_fill_df`, `build_historical_trend_df`, `compute_status_distribution_df`, `compute_status_totals_df`, `analyze_notification_cycles`, `compute_operational_summary`, `clamp_analytics_limit`). Completely unit-testable without Streamlit. |
| `dashboard/data_adapter.py` | Added bounded read-only helpers `get_analytics_telemetry()` and `get_analytics_notifications()` returning `(records, truncated)` via `limit + 1` SQL fetches without triggering `sample_once()`. |
| `dashboard/app.py` | Added `_render_live_fill_chart()` and simulation-derived Altair analytics charts + operational summary metrics/table inside `_render_history_section()`. |

### 6.3 Planned Visualizations

1. **Current Bin Fill-Level Comparison (Live Bar Chart)**
   - **Input:** `latest_snapshots` (`BinSnapshot` — **strictly live**, never mixed with historical rows).
   - **Encoding:** `bin_id` (x) vs. `fill_percent` (y, `0–100%`), colored by `status` (`NORMAL` green, `WARNING` orange, `FULL` red).
   - **Invalid/UNKNOWN handling:** `fill_percent=None` is excluded from numeric bars and annotated explicitly as `N/A — UNKNOWN` (never plotted as `0%`). Reference rules at `50%` and `80%`.
2. **Historical Fill-Level Trend (Line Chart — Single & Multi-Bin)**
   - **Input:** Filtered `TelemetryRecord` rows from `telemetry_logs` (`reading_timestamp_utc`, `bin_id`, `fill_percent`, `is_valid`).
   - **Encoding:** `reading_timestamp_utc` (x, UTC formatted) vs. `fill_percent` (y, `0–100%`), color/series by `bin_id`.
   - **Invalid/missing handling:** Invalid rows keep `fill_percent = NaN`/`None` so Altair leaves visible gaps instead of connecting across outages or plotting `0%`.
3. **Historical Status Distribution (Bar Chart)**
   - **Input:** Filtered `TelemetryRecord` rows from `telemetry_logs`.
   - **Encoding:** Counts of **readings** (explicitly labelled `"Reading Count"`, **not** unique bins or time duration) per `status` (`NORMAL`, `WARNING`, `FULL`, `UNKNOWN`).
   - **Fairness safeguard:** Also display total sample count per bin when comparing multiple bins so unequal sampling counts are visible.
4. **Collection Notification Lifecycle Summary (Grouped Event View + Bar Chart)**
   - **Input:** Filtered `NotificationEvent` rows from `notification_events`.
   - **Grouping:** Group strictly by shared `notification_id` (one cycle = one `COLLECTION_REQUIRED` optionally paired with one `COLLECTION_RESOLVED`).
   - **Metrics:**
     - `Total cycles` (`COLLECTION_REQUIRED` count)
     - `Resolved cycles` (matching `COLLECTION_RESOLVED` present)
     - `Unresolved cycles` (`COLLECTION_REQUIRED` without matching `COLLECTION_RESOLVED`)
     - Bar chart of cycle counts per `bin_id` (labelled **simulated notification cycles**, never physical pickups).
5. **Operational Summary Metrics (Computed from Filtered Stored Data Only)**
   - Average fill % (over **valid** readings only; `N/A` if none)
   - Maximum fill % (over **valid** readings only; `N/A` if none)
   - Count of `FULL` readings and `WARNING` readings
   - Most recent **valid** reading per bin (timestamp UTC + fill %)
   - Collection notification cycle count per bin

### 6.4 Query, Filtering, Aggregation & Limits Strategy

- **Read-only guarantee:** Analytics never invoke `sample_once()` or alter live `st.session_state["latest_snapshots"]`.
- **Filters:** Reuse the existing bin selector (extended to optional multi-bin selection for comparison) and UTC time-range selector (`Last 1 hour`, `Last 24 hours`, `Last 7 days`, `All time`).
- **Bounded queries:** Enforce explicit row limits (`DEFAULT_HISTORY_LIMIT = 500`, max `2000` for analytics queries) inside SQLite repositories; surface a caption when a result set hits the limit so users know data is truncated rather than silently complete.
- **Aggregation placement:** Raw row retrieval & range filtering stay in SQLite repositories (`storage/repositories.py`); statistical/lifecycle aggregations stay in pure Python/Pandas inside `dashboard/analytics.py` for clean testability and zero SQL dialect lock-in.
- **Sparse/empty data:** Empty datasets render explicit `st.info` messages; single-point series render markers/points without crashing; `UNKNOWN`-only datasets display `N/A` for average/max fill % while still counting `UNKNOWN` readings.

### 6.5 Analytics Correctness Safeguards (Mandatory)

1. **Never coerce `UNKNOWN` or `None` to `0%`** in any chart, average, or summary.
2. **Never mix live snapshots with historical records** in the same chart or metric.
3. **Never double-count** `COLLECTION_REQUIRED` and `COLLECTION_RESOLVED` as two separate collection cycles; always correlate via `notification_id`.
4. **Never claim physical waste collection** from `COLLECTION_RESOLVED` events (they represent simulated level drops below `80%`).
5. **Always disclose sample counts** when comparing multiple bins with unequal logging frequencies.
6. **Always label charts and summaries as simulation-derived** (`virtual_esp32_hcsr04`).
7. **No schema-breaking changes** to `storage/database.py` (existing `PRAGMA user_version = 1` remains valid).

### 6.6 Dashboard Layout Placement (Complementing Existing Views)

1. Header & Simulation-Only Banner
2. **Live Monitoring:** Overview KPIs → Bin Status Cards → **Current Live Fill-Level Bar Chart** → Simulated Notifications → Live Overview Table
3. Divider → **Historical Analytics (SQLite — read-only, simulated):** Shared Bin & UTC Time-Range Filters → Operational Summary Metrics → Historical Fill-Level Trend Line Chart → Status Distribution Bar Chart + Notification Cycle Summary → Existing Historical Telemetry & Notification Tables

### 6.7 Planned Testing Strategy (Phase 9 Task 3)

Deterministic unit and integration tests using `tempfile.TemporaryDirectory()` and fixed UTC timestamps:
- Trend ordering, UTC timestamp formatting, and time-range boundary filtering.
- Multi-bin comparison with unequal sampling counts.
- `UNKNOWN` / `None` / invalid reading preservation (gaps, never `0%`, excluded from valid averages).
- Status counts matching exact fixture records.
- Notification cycle grouping via `notification_id` (required-only unresolved, required+resolved single cycle, repeated cycles).
- Empty dataset and single-point dataset handling.
- Bounded query limit enforcement and truncation flag.
- Headless `AppTest` verification confirming analytics rendering never triggers `sample_once()`.
- Full regression compatibility with all 140 Phase 2–8 tests.
