# Screenshot & Visual Evidence Index

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Version 1 Scope** | 100% Simulation-Only (`source = "virtual_esp32_hcsr04"`) |
| **Database** | `data/smart_waste.db` (read-only inspected & exported; git-ignored) |
| **Completion** | **12 / 12 Evidence PNGs + 2 Exported CSV Files Generated Automatically** |

---

## Inventory

| # | Filename | Description | Capture Method | Category | Source / Module | Evidence Type | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 01 | [`01_project_structure.png`](01_project_structure.png) | Root project directory structure (no `.git/`, `.venv/`, or private paths) | Automated (`PIL` from live directory listing) | Terminal-output evidence panel | Project root | Repository Structure | **Completed** |
| 02 | [`02_circuit_diagram.png`](02_circuit_diagram.png) | Proposed ESP32 DevKit V1 + HC-SR04 schematic with `1 kΩ / 2 kΩ` voltage divider | Automated (`PIL` schematic from exact doc specs) | Rendered architecture diagram | `docs/HARDWARE_AND_CIRCUIT_DIAGRAM.md` | **Proposed hardware design — not physically tested in Version 1** | **Completed** |
| 03 | [`03_simulated_sensor_output.png`](03_simulated_sensor_output.png) | Live `VirtualESP32Node` readings (4 bins incl. `BIN-004` `TIMEOUT`, UTC timestamps) | Automated (`PIL` from live `simulator/` run) | Terminal-output evidence panel | `simulator/virtual_sensor.py` | **Simulated** | **Completed** |
| 04 | [`04_main_dashboard.png`](04_main_dashboard.png) | Main Streamlit dashboard: banner, KPIs, 4 bin cards (`NORMAL`/`WARNING`/`FULL`/`UNKNOWN`) | Automated (**Real Chrome via CDP** `Page.captureScreenshot`) | Actual browser screenshot | `dashboard/app.py` | **Simulated** | **Completed** |
| 05 | [`05_dashboard_analytics.png`](05_dashboard_analytics.png) | Historical fill-level trend (UTC), status distribution, notification cycles, operational summary | Automated (**Real Chrome via CDP** `Page.captureScreenshot`) | Actual browser screenshot | `dashboard/app.py` + `dashboard/analytics.py` | **Simulated** | **Completed** |
| 06 | [`06_alert_notifications.png`](06_alert_notifications.png) | `COLLECTION_REQUIRED` banner for `BIN-003` (`87.9% FULL`, UTC timestamp, correlation ID) + overview table | Automated (**Real Chrome via CDP** `Page.captureScreenshot`) | Actual browser screenshot | `dashboard/app.py` + `notifications/` | **Simulated** | **Completed** |
| 07 | [`07_waste_monitoring_report.png`](07_waste_monitoring_report.png) | Per-bin operational summary, historical telemetry table, historical notification events table | Automated (**Real Chrome via CDP** `Page.captureScreenshot`) | Actual browser screenshot | `dashboard/app.py` + `storage/` | **Simulated** | **Completed** |
| 08 | [`08_csv_logs_preview.png`](08_csv_logs_preview.png) | Preview of genuine read-only SQLite-exported CSV files (`images/csv_logs/*.csv`) | Automated (`sqlite3` `?mode=ro` export + `PIL` table preview) | CSV preview image | `data/smart_waste.db` (read-only export) | **Simulated** *(not a Streamlit download)* | **Completed** |
| 09 | [`09_sqlite_database.png`](09_sqlite_database.png) | Read-only SQLite inspection (`PRAGMA user_version=1`, `integrity_check=ok`, `772` telemetry / `5` notification rows, schema & latest rows) | Automated (`PIL` from live `sqlite3` `?mode=ro` query) | Database evidence panel | `data/smart_waste.db` | **Simulated** | **Completed (Refreshed)** |
| 10 | [`10_mqtt_communication.png`](10_mqtt_communication.png) | Standalone Mosquitto loopback test on documented topic `waste/bins/BIN-SIM-01/telemetry` (QoS 1) | Automated (`paho-mqtt` loopback + `PIL`) | Terminal-output evidence panel | Local native Mosquitto `127.0.0.1:1883` | **Standalone Broker Test** *(not live V1 simulator integration)* | **Completed** |
| 11 | [`11_notification_lifecycle.png`](11_notification_lifecycle.png) | In-memory `COLLECTION_REQUIRED` → duplicate suppressed → `COLLECTION_RESOLVED` sharing `notification_id` | Automated (`PIL` from live in-memory `PipelineDashboardAdapter` run) | Terminal-output evidence panel | `notifications/` + `dashboard/data_adapter.py` | **Simulated** *(not physical pickup)* | **Completed** |
| 12 | [`12_project_documentation.png`](12_project_documentation.png) | `README.md` project introduction and `LICENSE` (MIT License, Copyright (c) 2026 Akash Das) | Automated (`PIL` from actual root files) | Terminal-output evidence panel | `README.md`, `LICENSE` | Project Documentation | **Completed** |

---

## Exported CSV Logs (`images/csv_logs/`)

- `images/csv_logs/telemetry_logs.csv` — read-only export of `telemetry_logs` (`NULL` preserved as empty string).
- `images/csv_logs/notification_events.csv` — read-only export of `notification_events` (`NULL` preserved as empty string).
- **Important:** The Streamlit dashboard does not currently include a CSV download button; these CSV files were exported via Python stdlib `sqlite3` read-only URI (`file:data/smart_waste.db?mode=ro`).

## Safety Notes

- Zero mock data, zero fabricated screenshots, zero private local paths.
- `circuit_diagram/.gitkeep` untouched.
- `data/smart_waste.db` intact and git-ignored (never staged or committed).
- All files in `images/` are left **uncommitted** awaiting independent review before Phase 10 GitHub upload.
