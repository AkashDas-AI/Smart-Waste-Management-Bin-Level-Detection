# Smart Waste Management & Bin Level Detection System

![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Mode: Simulation-Based IoT](https://img.shields.io/badge/Mode-Simulation--Based%20IoT-blue)
![Streamlit](https://img.shields.io/badge/Dashboard-Streamlit%201.69-FF4B4B?logo=streamlit&logoColor=white)
![SQLite](https://img.shields.io/badge/Database-SQLite%203%20(WAL)-003B57?logo=sqlite&logoColor=white)
![MQTT](https://img.shields.io/badge/Protocol-MQTT%20(Standalone%20Verified)-660066)
![Eclipse Mosquitto](https://img.shields.io/badge/Broker-Eclipse%20Mosquitto%202.1-3C5280)
[![Python CI](https://github.com/AkashDas-AI/Smart-Waste-Management-Bin-Level-Detection/actions/workflows/python-ci.yml/badge.svg)](https://github.com/AkashDas-AI/Smart-Waste-Management-Bin-Level-Detection/actions/workflows/python-ci.yml)

- **Project Author:** Akash Das
- **Status:** Version 1 Complete (Phases 1 to 10 Completed and Published)
- **Scope:** 100% Simulation-Based (`source = "virtual_esp32_hcsr04"`, no physical hardware tested)
- **License:** [MIT License](LICENSE)

---

## Table of Contents

- [Project Overview](#project-overview)
- [Problem Statement](#problem-statement)
- [Objectives](#objectives)
- [Key Features](#key-features)
- [System Architecture](#system-architecture)
- [Data Flow and Workflow](#data-flow-and-workflow)
- [Technology Stack](#technology-stack)
- [Simulation-Based Implementation](#simulation-based-implementation)
- [Proposed Hardware Architecture](#proposed-hardware-architecture)
- [Fill Percentage Calculation](#fill-percentage-calculation)
- [Bin Status Classification](#bin-status-classification)
- [Notification Lifecycle](#notification-lifecycle)
- [MQTT Communication Architecture](#mqtt-communication-architecture)
- [SQLite Database and Persistence](#sqlite-database-and-persistence)
- [Dashboard and Analytics](#dashboard-and-analytics)
- [Project Directory Structure](#project-directory-structure)
- [Installation and Environment Setup](#installation-and-environment-setup)
- [Configuration](#configuration)
- [Running the Application](#running-the-application)
- [Executing Automated Tests](#executing-automated-tests)
- [Screenshots and Visual Evidence](#screenshots-and-visual-evidence)
- [Documentation](#documentation)
- [Known Limitations](#known-limitations)
- [Future Enhancements](#future-enhancements)
- [License](#license)
- [Author](#author)

---

## Project Overview

The **Smart Waste Management & Bin Level Detection System** is a modular, simulation-based IoT monitoring application built with Python. It models an ESP32 microcontroller node equipped with multiple HC-SR04 ultrasonic sensors, processes raw distance measurements through validation and median filtering, computes calibrated bin fill percentages, classifies operational statuses (`NORMAL`, `WARNING`, `FULL`, `UNKNOWN`), generates deduplicated waste collection notifications, persists telemetry and events in SQLite, and presents live and historical insights through a Streamlit and Altair dashboard.

Version 1 is completely simulation-based. It does not require physical ESP32 or HC-SR04 hardware, does not use machine learning models or training datasets, and does not require Docker.

## Problem Statement

Municipal and campus waste collection relies heavily on fixed schedules or manual inspection. Fixed schedules can lead to overflowing bins in high-traffic areas and unnecessary pickups of partially empty bins. A software-first monitoring pipeline enables deterministic testing of measurement validation, outlier filtering, alert thresholds, notification lifecycles, database persistence, and dashboard analytics before investing in physical field deployment.

## Objectives

- Simulate multi-bin ESP32 and HC-SR04 downward distance measurements in centimeters with configurable noise and fault injection.
- Validate sensor readings strictly without silently clamping invalid or out-of-range measurements.
- Reject isolated acoustic spikes using per-bin median filtering while preserving raw readings for auditability.
- Convert filtered distances into accurate fill percentages supporting independent bin depths.
- Classify bin statuses using fixed, auditable thresholds (`NORMAL`, `WARNING`, `FULL`, `UNKNOWN`) with no hysteresis in Version 1.
- Generate and deduplicate simulated waste collection notifications with correlated `COLLECTION_REQUIRED` and `COLLECTION_RESOLVED` events.
- Persist telemetry and notification events durably in SQLite across application restarts.
- Provide a clean Streamlit dashboard separating live sampling from read-only historical views and analytics.

## Key Features

- **Virtual Sensor Layer:** `VirtualESP32Node` and `VirtualHCSR04Sensor` implementing the swappable `DistanceSensor` Protocol (`OK`, `OUT_OF_RANGE`, `TIMEOUT`, `SENSOR_UNAVAILABLE`, `HARDWARE_ERROR`).
- **Validation and Filtering Pipeline:** `DistanceValidator` and per-bin `MedianDistanceFilter` (`collections.deque`, default odd window size `5`).
- **Fill Level Calculator:** Independent per-bin depth configuration, clamping to `[0.0, 100.0]`, and unrounded internal float precision.
- **Status Classification:** Exact Version 1 thresholds (`50.0%` warning, `80.0%` full) with per-bin transition history and preserved last-valid state during sensor outages.
- **Shared Notification Engine:** Immutable `NotificationEvent` records shared by console and dashboard channels, correlated by `notification_id`, with duplicate suppression.
- **SQLite Persistence (WAL Mode):** Append-only `telemetry_logs` and `notification_events` tables, schema version guard (`PRAGMA user_version = 1`), parameterized SQL, and 5 indexes.
- **Interactive Dashboard and Analytics:** Live KPI cards, bin status cards, live fill comparison bar chart, UTC historical fill trend line chart (with gaps for invalid readings), status distribution bar chart, notification cycle summary, and read-only historical tables.
- **Automated Verification:** 148 passing unit, integration, and headless Streamlit `AppTest` tests using isolated temporary databases.

## System Architecture

Version 1 uses an **in-process Python pipeline** with clear separation between sensing, processing, notification, storage, analytics, and presentation:

```text
VirtualESP32Node / VirtualHCSR04Sensor (simulator/)
        |
        v
MeasurementRunner -> DistanceValidator -> MedianDistanceFilter (backend/)
        |
        v
FillLevelCalculator -> BinStatusClassifier (backend/)
        |
        +----------------------------------+
        |                                  |
        v                                  v
NotificationEngine (notifications/)   PipelineDashboardAdapter (dashboard/)
   -> ConsoleNotificationChannel           |
                                           v
                                  SQLiteDatabase & Repositories (storage/)
                                     - telemetry_logs
                                     - notification_events
                                           |
                                           v
                                  analytics.py (Pandas, UI-free)
                                           |
                                           v
                                  app.py (Streamlit + Altair Dashboard)
```

MQTT messaging via native Eclipse Mosquitto is documented and independently verified as a standalone loopback test (`127.0.0.1:1883`). It is not wired into the live Version 1 simulator pipeline.

## Data Flow and Workflow

1. **Acquire:** `MeasurementRunner.run_once()` polls each registered `VirtualHCSR04Sensor` for a `DistanceReading` (distance in cm, UTC timestamp, validity, and status).
2. **Validate and Filter:** `DistanceValidator` checks finiteness, range (`2.0` to `400.0 cm`), UTC awareness, and status consistency. Valid readings enter the bin's `MedianDistanceFilter` window; raw and filtered values are both retained in `MeasuredDistance`.
3. **Calculate Fill:** `FillLevelCalculator` computes `fill_percent` strictly from `filtered_distance_cm` using each bin's configured depth.
4. **Classify Status:** `BinStatusClassifier` evaluates `fill_percent` against fixed thresholds and records transitions against the bin's last known valid status.
5. **Notify:** `NotificationEngine` emits immutable `COLLECTION_REQUIRED` or `COLLECTION_RESOLVED` events and delivers them to both `ConsoleNotificationChannel` and the dashboard.
6. **Persist:** `PipelineDashboardAdapter.sample_once()` writes newly emitted notification events and one telemetry row per bin (valid or invalid) to SQLite. Storage failures are isolated in `last_storage_error`.
7. **Visualize:** `dashboard/app.py` renders live snapshots separately from read-only SQLite historical queries and `dashboard/analytics.py` aggregations. Ordinary reruns and filter changes never trigger new sampling.

## Technology Stack

| Layer | Technology | Role |
| :--- | :--- | :--- |
| Language | Python `3.11.0` | Core simulation, backend, storage, analytics, and tests |
| Virtual Sensor | Python dataclasses and `Protocol` | Simulated ESP32 node and HC-SR04 sensors |
| Notification | Python stdlib (`dataclasses`, `enum`, `uuid`) | Immutable events, correlation IDs, console channel |
| Database | SQLite 3 (`sqlite3` stdlib, WAL mode) | Append-only local persistence (`data/smart_waste.db`) |
| Analytics | Pandas `3.1.2` | Trend, distribution, lifecycle, and summary calculations |
| Dashboard | Streamlit `1.69.0`, Altair `6.4.0` | Live monitoring UI, charts, and historical views |
| MQTT Client | `paho-mqtt 2.2.0` | Standalone broker loopback verification |
| MQTT Broker | Eclipse Mosquitto `2.1.2` (native) | Local broker for standalone verification |
| Testing | Python `unittest`, Streamlit `AppTest` | 148 automated unit, integration, and UI tests |

Docker is intentionally excluded from Version 1 and is not required to run this project. A historical `docker-compose.yml` file remains in the repository for reference only.

## Simulation-Based Implementation

All sensor data in Version 1 is generated by `simulator/virtual_sensor.py` (`source = "virtual_esp32_hcsr04"`). The default dashboard configuration creates four simulated bins under `V-ESP32-SIM-01`:

| Bin ID | Bin Depth (cm) | Target Distance (cm) | Simulated Condition | Expected Status |
| :--- | ---: | ---: | :--- | :--- |
| `BIN-001` | `100.0` | `72.0` | Valid noisy reading | `NORMAL` (~28%) |
| `BIN-002` | `100.0` | `38.0` | Valid noisy reading | `WARNING` (~62%) |
| `BIN-003` | `120.0` | `14.0` | Valid noisy reading | `FULL` (~88%) |
| `BIN-004` | `100.0` | `50.0` | Fault injection (`TIMEOUT`) | `UNKNOWN` (`N/A`) |

Because `VirtualHCSR04Sensor` satisfies the `DistanceSensor` Protocol (`read_distance() -> DistanceReading`), a future physical sensor implementation can be introduced without changing downstream validation, calculation, classification, notification, or dashboard layers.

## Proposed Hardware Architecture

The proposed physical deployment (not implemented or tested in Version 1) pairs an **ESP32 DevKit V1** (3.3 V GPIO logic) with an **HC-SR04** ultrasonic sensor (5 V power and 5 V `ECHO` output) mounted on the underside center of a bin lid facing downward:

| HC-SR04 Pin | Proposed ESP32 Connection | Intermediate Circuit | Notes |
| :--- | :--- | :--- | :--- |
| `VCC` | `VIN` (5 V) | Direct | 5 V sensor supply |
| `GND` | `GND` | Direct | Common ground |
| `TRIG` | `GPIO 5` | Direct | 3.3 V trigger pulse |
| `ECHO` | `GPIO 18` | Voltage divider (`R1 = 1 kOhm`, `R2 = 2 kOhm`) | Steps 5 V pulse down to ~3.33 V |

See [docs/HARDWARE_AND_CIRCUIT_DIAGRAM.md](docs/HARDWARE_AND_CIRCUIT_DIAGRAM.md) for the complete proposed wiring details and voltage divider calculation.

## Fill Percentage Calculation

The sensor measures the downward air-gap distance from the bin lid to the waste surface. A smaller distance means a fuller bin. `FillLevelCalculator` computes the fill percentage exclusively from `MeasuredDistance.filtered_distance_cm`:

```text
fill_percent = clamp(((bin_depth_cm - distance_cm) / bin_depth_cm) * 100, 0, 100)
```

| Bin Depth (cm) | Filtered Distance (cm) | Calculated Fill (%) | Behavior |
| ---: | ---: | ---: | :--- |
| `100.0` | `100.0` | `0.0%` | Empty bin |
| `100.0` | `72.0` | `28.0%` | Partially filled (`NORMAL`) |
| `100.0` | `38.0` | `62.0%` | Half-plus filled (`WARNING`) |
| `120.0` | `14.55` | `87.875%` | Critical level (`FULL`) |
| `100.0` | `110.0` | `0.0%` | Valid reading deeper than bin geometry, clamped to `0.0%` |

Invalid readings produce `fill_percent = None` and are never calculated from raw noisy readings or coerced to `0.0%`.

## Bin Status Classification

Version 1 uses fixed thresholds implemented in `backend/alert_classifier.py` with **no hysteresis**:

| Fill Percentage | Status | Operational Meaning |
| :--- | :--- | :--- |
| `0.0%` to below `50.0%` | `NORMAL` | Sufficient capacity remaining |
| `50.0%` to below `80.0%` | `WARNING` | Nearing capacity; plan collection |
| `80.0%` to `100.0%` | `FULL` | Critical level; collection notification triggered |
| Invalid / missing / non-finite / out-of-range | `UNKNOWN` | Reading unusable; never classified as `NORMAL` |

Each bin maintains independent transition history. When an invalid reading occurs, `UNKNOWN` is returned while preserving the bin's last known valid status internally so recovery compares against the true pre-outage state.

## Notification Lifecycle

`notifications/engine.py` consumes `BinStatusResult` objects and emits immutable `NotificationEvent` records shared by both `ConsoleNotificationChannel` and the Streamlit dashboard:

- **Initial or transition to `FULL`:** Emits one `COLLECTION_REQUIRED` event with a unique `event_id` and a correlation `notification_id`.
- **Repeated `FULL` readings (same session):** Suppressed to prevent duplicate alerts.
- **`FULL` to `WARNING` or `NORMAL`:** Emits a new immutable `COLLECTION_RESOLVED` event referencing the same `notification_id` (original event is never mutated).
- **`FULL` to `UNKNOWN`:** Preserves the active notification rather than falsely resolving it during a sensor outage.
- **Restart behavior (Version 1 limitation):** Historical events persist durably in SQLite (`notification_events`), but `NotificationEngine` active state is **in-memory only**. After an application restart, historical events remain visible, but active state is not restored, so a `FULL` reading may emit a new `COLLECTION_REQUIRED` event.

## MQTT Communication Architecture

The repository includes a local Eclipse Mosquitto configuration (`mosquitto/config/mosquitto.conf`, port `1883`) and documents a publish/subscribe telemetry architecture using topic:

```text
waste/bins/{bin_id}/telemetry
```

- **Current Version 1 status:** The running Python simulator operates **in-process** and does **not** publish live telemetry to MQTT.
- **Standalone verification:** A separate `paho-mqtt` QoS 1 loopback test against local native Mosquitto (`127.0.0.1:1883`) verified publish/subscribe message delivery on `waste/bins/BIN-SIM-01/telemetry`.

See [docs/MQTT_COMMUNICATION.md](docs/MQTT_COMMUNICATION.md) for topic design and broker configuration.

## SQLite Database and Persistence

`storage/database.py` and `storage/repositories.py` use Python's standard-library `sqlite3` module (zero external database dependencies) with default path `data/smart_waste.db` (overridable via `SQLITE_DB_PATH`).

- **Schema version:** `PRAGMA user_version = 1` (refuses to overwrite newer versions).
- **Concurrency and safety:** `PRAGMA journal_mode = WAL`, `PRAGMA busy_timeout = 5000`, parameterized `?` queries, context-managed transactions, explicit connection closure.
- **Tables:**
  - `telemetry_logs` (append-only): stores both `raw_distance_cm` and `filtered_distance_cm`, `bin_depth_cm`, `fill_percent`, `status`, `is_valid`, UTC timestamps, and `error_message` (invalid readings retained with `NULL` numeric fields).
  - `notification_events` (append-only): keyed by `event_id` primary key (prevents duplicate inserts), linked by `notification_id` correlation ID.
- **Git exclusion:** `data/smart_waste.db`, `*.db-wal`, and `*.db-shm` remain local and excluded via `.gitignore`.
- **Runtime verification snapshot:** Verified across separate process restarts with `772` telemetry rows, `5` notification events, `303104` bytes, and `PRAGMA integrity_check = ok`.

## Dashboard and Analytics

`dashboard/app.py` is a thin Streamlit presentation layer over `PipelineDashboardAdapter` (`dashboard/data_adapter.py`) and UI-free Pandas analytics (`dashboard/analytics.py`):

- **Live Monitoring:** Explicit simulation-only banner, KPI row, four bin status cards (`NORMAL`, `WARNING`, `FULL`, `UNKNOWN` with `N/A` for invalid readings), live fill-level bar chart (`50%` and `80%` threshold rules, `UNKNOWN` excluded), simulated active/resolved notification panels, and multi-bin overview table.
- **Sampling Controls:** Manual **Sample / refresh** button, optional `@st.fragment(run_every=...)` auto-refresh toggle (`1` to `60` seconds, default `3` seconds), and **Reset pipeline history** button (clears filter and classifier history only; does not alter sensor targets).
- **Historical Analytics (SQLite, Read-Only, Simulation-Derived):** Bin and UTC time-range filters (`All time`, `Last 1 hour`, `Last 24 hours`, `Last 7 days`), bounded SQL queries (`limit = 500`, max `2000`, truncation notice when hit), operational summary metrics, UTC fill-level trend line chart (invalid values left as gaps, never `0%`), status distribution bar chart (reading counts with sample counts disclosed), notification cycle chart grouped by `notification_id`, and historical telemetry/notification tables.

Live browser behavior (including `3 s` auto-refresh ON/OFF and filter non-sampling) was verified in Chrome.

## Project Directory Structure

```text
Smart-Waste-Management-Bin-Level-Detection-System/
├── backend/                  # Measurement runner, validation, median filter, fill calc, alert classifier
├── circuit_diagram/          # Reserved for hardware diagram assets (.gitkeep)
├── dashboard/                # Data adapter, UI-free analytics engine, Streamlit + Altair UI
├── data/                     # Local runtime database folder (.gitkeep tracked; *.db git-ignored)
├── docs/                     # Public technical documentation (14 Markdown files)
├── firmware/
│   └── esp32_smart_bin/      # Reserved for future ESP32 firmware (.gitkeep)
├── images/                   # Project screenshots, circuit schematic, and SCREENSHOT_INDEX.md
│   └── csv_logs/             # Read-only SQLite CSV exports (telemetry_logs.csv, notification_events.csv)
├── mosquitto/
│   └── config/               # Native Mosquitto broker configuration
├── notifications/            # Immutable models, NotificationEngine, ConsoleNotificationChannel
├── outputs/                  # Reserved for exports (.gitkeep)
├── reports/                  # Reserved for reports (.gitkeep)
├── simulator/                # Virtual ESP32 node and HC-SR04 sensor simulation
├── storage/                  # SQLite database lifecycle and repositories
├── tests/                    # 148 automated unit, integration, and AppTest tests
├── .env.example              # Environment variable template (placeholders only)
├── .gitignore                # Excludes .venv, .env, SQLite DBs, and private folders
├── docker-compose.yml        # Historical reference only (Docker excluded from Version 1)
├── LICENSE                   # MIT License (Copyright (c) 2026 Akash Das)
├── README.md                 # Project overview and usage guide
└── requirements.txt          # Python package manifest
```

## Installation and Environment Setup

### 1. Prerequisites

- Python `3.10` or newer (developed and verified on Python `3.11.0`).
- Windows PowerShell (equivalent activation commands apply on Linux/macOS).

### 2. Create and activate the virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 4. Verify environment

```powershell
python --version
python -m pip check
```

## Configuration

Copy `.env.example` to `.env` only if you want to override defaults locally (`.env` is git-ignored). Active Version 1 environment variables used by the running application:

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `SQLITE_DB_PATH` | `data/smart_waste.db` | Path to the local SQLite database file |
| `DASHBOARD_REFRESH_SECONDS` | `3` | Default Streamlit auto-refresh interval (`1` to `60` seconds) |

Alert thresholds (`50.0%` `WARNING`, `80.0%` `FULL`, no hysteresis) are fixed in `backend/alert_classifier.py` in Version 1. Broker variables in `.env.example` (`MQTT_BROKER_HOST`, `MQTT_BROKER_PORT`, `MQTT_TOPIC_PREFIX`) apply only to standalone Mosquitto setup/testing.

## Running the Application

Start the Streamlit monitoring dashboard from the project root:

```powershell
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```

Open the local URL printed by Streamlit (typically `http://localhost:8501`). Click **Sample / refresh** to execute a simulated sampling cycle or enable **Auto-refresh** in the sidebar.

### Optional: Native Mosquitto Broker (Standalone Loopback Only)

Running the dashboard does **not** require Mosquitto. For standalone MQTT testing against the documented `mosquitto/config/mosquitto.conf`, start native Eclipse Mosquitto locally on `127.0.0.1:1883`. Docker is not required.

## Executing Automated Tests

Run the full regression suite (`unittest`, isolated temporary databases):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Latest verified result: **148 / 148 tests OK** (`0` failures, `0` errors). All test suites override `SQLITE_DB_PATH` with temporary directories so `data/smart_waste.db` is never modified during testing.

## Screenshots and Visual Evidence

The complete visual evidence collection and capture-method classification are documented in [images/SCREENSHOT_INDEX.md](images/SCREENSHOT_INDEX.md). All data shown below is **simulated** or represents a **proposed hardware design**; no physical hardware testing is claimed.

### Main Dashboard (Real Chrome Screenshot)

![Main Dashboard](images/04_main_dashboard.png)

### Historical Analytics and Visualizations (Real Chrome Screenshot)

![Dashboard Analytics](images/05_dashboard_analytics.png)

### Simulated Alert Notification (Real Chrome Screenshot)

![Alert Notifications](images/06_alert_notifications.png)

### Proposed Hardware Circuit Diagram (Rendered Schematic, Not Physically Tested)

![Proposed Circuit Diagram](images/02_circuit_diagram.png)

### Simulated Sensor Output (Generated Terminal Evidence Panel)

![Simulated Sensor Output](images/03_simulated_sensor_output.png)

### Read-Only SQLite Database Inspection (Generated Database Evidence Panel)

![SQLite Database Inspection](images/09_sqlite_database.png)

Additional evidence files in `images/`:
- [01_project_structure.png](images/01_project_structure.png) (directory tree panel)
- [07_waste_monitoring_report.png](images/07_waste_monitoring_report.png) (real Chrome screenshot of summary and history tables)
- [08_csv_logs_preview.png](images/08_csv_logs_preview.png) (preview of read-only SQLite CSV exports in [`images/csv_logs/`](images/csv_logs/))
- [10_mqtt_communication.png](images/10_mqtt_communication.png) (standalone native Mosquitto QoS 1 loopback test, not live simulator integration)
- [11_notification_lifecycle.png](images/11_notification_lifecycle.png) (in-memory `COLLECTION_REQUIRED` to `COLLECTION_RESOLVED` correlation panel)
- [12_project_documentation.png](images/12_project_documentation.png) (documentation and license excerpt panel)

## Documentation

Detailed public technical documentation is maintained inside [`docs/`](docs/DOCUMENTATION_INDEX.md):

| Document | Contents |
| :--- | :--- |
| [DOCUMENTATION_INDEX.md](docs/DOCUMENTATION_INDEX.md) | Master catalog and phase roadmap |
| [SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md) | Layered architecture and design decisions |
| [DATA_FLOW.md](docs/DATA_FLOW.md) | End-to-end telemetry lifecycle and error paths |
| [HARDWARE_AND_CIRCUIT_DIAGRAM.md](docs/HARDWARE_AND_CIRCUIT_DIAGRAM.md) | Proposed ESP32 + HC-SR04 wiring and voltage divider |
| [SENSOR_MEASUREMENT_AND_CALIBRATION.md](docs/SENSOR_MEASUREMENT_AND_CALIBRATION.md) | Virtual sensor model, validation, median filter, fill formula |
| [MQTT_COMMUNICATION.md](docs/MQTT_COMMUNICATION.md) | Native Mosquitto config, topic design, standalone loopback test |
| [DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) | SQLite schema, indexes, WAL mode, repositories |
| [MODULES_AND_IMPLEMENTATION.md](docs/MODULES_AND_IMPLEMENTATION.md) | Module breakdown and actual file tracking |
| [ALERT_AND_NOTIFICATION_SYSTEM.md](docs/ALERT_AND_NOTIFICATION_SYSTEM.md) | Fixed thresholds, transitions, notification engine, restart note |
| [DASHBOARD_AND_ANALYTICS.md](docs/DASHBOARD_AND_ANALYTICS.md) | Streamlit UI, data adapter, Altair charts, correctness rules |
| [DEPENDENCIES_AND_CONFIGURATION.md](docs/DEPENDENCIES_AND_CONFIGURATION.md) | Python environment, installed versions, configuration keys |
| [EXECUTION_LOG.md](docs/EXECUTION_LOG.md) | Chronological development and audit log |
| [TESTING_REPORTS.md](docs/TESTING_REPORTS.md) | Test strategy, per-phase reports, browser & runtime evidence |
| [DEBUGGING_AND_KNOWN_ISSUES.md](docs/DEBUGGING_AND_KNOWN_ISSUES.md) | Issue register, accepted constraints, troubleshooting guide |
| [BEGINNER_SETUP_GUIDE.md](docs/BEGINNER_SETUP_GUIDE.md) | Step-by-step installation, execution, testing, and troubleshooting guide |

## Known Limitations

- **Simulation-only Version 1:** No physical ESP32 or HC-SR04 hardware has been connected or tested.
- **Standalone MQTT verification:** The simulator runs in-process and does not publish live telemetry to Mosquitto.
- **Fixed thresholds without hysteresis:** Readings oscillating directly at `50.0%` or `80.0%` can produce alternating transitions.
- **In-memory active notification state:** Historical notification events persist in SQLite, but `NotificationEngine` active state is not restored on restart, so a `FULL` reading after restart may emit a new `COLLECTION_REQUIRED` event.
- **No in-app CSV download button:** CSV files under `images/csv_logs/` were exported via Python stdlib `sqlite3` read-only access.
- **Docker excluded:** Containerization is deferred beyond Version 1.
- **Cosmetic browser console warnings:** Non-blocking Vega-Lite scale-conflict warnings appear on the layered live bar chart (tracked in `ISS-008`).

## Future Enhancements

The following items are proposed for future versions and are **not** implemented in Version 1:

- Physical ESP32 and HC-SR04 firmware implementation in `firmware/esp32_smart_bin/`.
- Live MQTT telemetry publishing from simulator/ESP32 to a dedicated backend subscriber worker.
- Persisted notification active-state hydration on startup, plus configurable hysteresis and alert cooldowns.
- In-app CSV export controls in the Streamlit dashboard.
- External notification dispatch channels (such as email or webhook integration).
- Production database migration (such as PostgreSQL) and TLS-authenticated MQTT for multi-site scaling.

## License

This project is licensed under the **MIT License**. See [LICENSE](LICENSE) for full details (Copyright (c) 2026 Akash Das).

## Author

- **Author:** Akash Das
- **Project:** Smart Waste Management & Bin Level Detection System
