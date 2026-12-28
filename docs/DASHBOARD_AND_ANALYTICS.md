# Dashboard and Analytics

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Blueprint (Pre-Execution) |
| **Last Updated** | 2026-12-29 |

---

## 1. Dashboard Goals

The monitoring dashboard gives operators a clear, real-time view of every bin's fill level, health, active alerts, and historical waste accumulation patterns. The specific UI framework (e.g., Streamlit, Flask/FastAPI + frontend, etc.) will be confirmed prior to Phase 9.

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

## 4. Historical Data Views

- **Time-Range Selector:** View last hour, 24 hours, 7 days, 30 days, or custom date range.
- **Bin Filter:** Inspect a single bin or compare multiple bins side by side.
- **Tabular Reading Log:** Paginated/scrollable history with distance, fill percentage, status, source, and timestamp.
- **Alert & Notification History:** Audit trail of when alerts triggered, resolved, and notifications were sent.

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
| **Simple Overflow Estimate (Optional)** | Recent linear slope of `bin_readings` | Estimate time remaining until a bin hits `90%` (`FULL`) |
