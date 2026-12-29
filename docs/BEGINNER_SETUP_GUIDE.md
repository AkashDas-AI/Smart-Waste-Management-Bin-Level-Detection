# Beginner Setup Guide

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Repository** | https://github.com/AkashDas-AI/Smart-Waste-Management-Bin-Level-Detection |
| **Supported Python** | Python `3.11` (compatible with `3.10+`) |
| **License** | MIT License ([`../LICENSE`](../LICENSE)) |

---

## A. Project Introduction

The **Smart Waste Management & Bin Level Detection System** (Version 1) is a **100% simulation-based** IoT monitoring project written in Python. It simulates an ESP32 node with four HC-SR04 ultrasonic sensors measuring garbage bin levels, validates and median-filters the readings, computes fill percentages, classifies bin statuses (`NORMAL`, `WARNING`, `FULL`, `UNKNOWN`), generates deduplicated waste collection notifications, logs telemetry and events to a local SQLite database, and displays live and historical analytics in a Streamlit dashboard.

You do **not** need any physical hardware, sensors, cloud accounts, API keys, or Docker to run or test this project.

---

## B. Prerequisites

| Tool | Requirement | Purpose |
| :--- | :--- | :--- |
| **Python 3.11** | Required | Runs the simulator, backend, dashboard, and tests |
| **Git** | Required | Clones the repository from GitHub |
| **Web Browser** | Required | Views the local Streamlit dashboard |
| **Eclipse Mosquitto** | Optional | Only for standalone local MQTT loopback testing (not required to run the dashboard) |
| **Docker** | Not required | Intentionally excluded from Version 1 |
| **ESP32 / HC-SR04 hardware** | Not required | Proposed future deployment only; not used in Version 1 |

---

## C. Clone the Repository

Open PowerShell (Windows) or Terminal (Linux/macOS), navigate to the folder where you want to store the project, and run:

```bash
git clone https://github.com/AkashDas-AI/Smart-Waste-Management-Bin-Level-Detection.git
cd Smart-Waste-Management-Bin-Level-Detection
```

---

## D. Virtual Environment Setup

Using an isolated virtual environment (`.venv`) keeps project packages separate from your system Python.

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
```

When active, your shell prompt will show `(.venv)` at the start of the line.

---

## E. Dependency Installation

With `.venv` activated, upgrade `pip` and install the required packages:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Verify that there are no dependency conflicts:

```bash
python -m pip check
```

Expected output:

```text
No broken requirements found.
```

---

## F. Application Configuration

The application works immediately with built-in defaults; creating a `.env` file is optional.

Only two environment variables are used by the running Version 1 dashboard:

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `SQLITE_DB_PATH` | `data/smart_waste.db` | Local path where the SQLite database file is created |
| `DASHBOARD_REFRESH_SECONDS` | `3` | Default auto-refresh interval (`1` to `60` seconds) |

Note: Alert thresholds (`50.0%` `WARNING`, `80.0%` `FULL`, no hysteresis) are fixed in `backend/alert_classifier.py`. Never commit a real `.env` file (it is excluded by `.gitignore`).

---

## G. Running the Application

Start the Streamlit monitoring dashboard from the project root:

### Windows (PowerShell)

```powershell
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```

### Linux / macOS

```bash
.venv/bin/python -m streamlit run dashboard/app.py
```

Open the URL printed in your terminal (typically `http://localhost:8501`).

1. On initial load, historical charts/tables read from SQLite without generating new samples.
2. Click **Sample / refresh** in the sidebar to run one simulated sampling cycle for all four bins (`BIN-001` `NORMAL`, `BIN-002` `WARNING`, `BIN-003` `FULL`, `BIN-004` `UNKNOWN` with `TIMEOUT`).
3. Toggle **Auto-refresh** on to sample periodically at the configured interval, and toggle it off to stop.

Press `Ctrl + C` in the terminal to stop the server cleanly.

---

## H. Running Automated Tests

Execute the full `unittest` suite (uses temporary databases so your local `data/smart_waste.db` is never touched):

### Windows (PowerShell)

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Linux / macOS

```bash
.venv/bin/python -m unittest discover -s tests -v
```

A successful run ends with `Ran 148 tests in ...s` followed by `OK`.

---

## I. Understanding the Project Structure

| Directory | Contents & Responsibility |
| :--- | :--- |
| `simulator/` | `virtual_sensor.py` — `VirtualESP32Node`, `VirtualHCSR04Sensor`, `DistanceSensor` Protocol, noise & fault injection |
| `backend/` | `measurement_runner.py`, `measurement_pipeline.py` (validation & median filter), `fill_level_calculator.py`, `alert_classifier.py` |
| `notifications/` | `models.py`, `engine.py`, `console_channel.py` — immutable correlated notification events |
| `storage/` | `database.py`, `repositories.py` — SQLite 3 schema (`WAL`, `PRAGMA user_version = 1`) and parameterized repositories |
| `dashboard/` | `data_adapter.py`, `analytics.py` (UI-free Pandas), `app.py` (Streamlit + Altair UI) |
| `tests/` | 148 automated unit, integration, and headless Streamlit `AppTest` tests |
| `docs/` | Public technical documentation (14 core docs + this setup guide) |
| `images/` | Project screenshots, schematic, `SCREENSHOT_INDEX.md`, and read-only CSV exports in `images/csv_logs/` |

---

## J. Database and Runtime Files

- The local SQLite database is created automatically at `data/smart_waste.db` on the first run of the dashboard.
- `*.db`, `*.db-wal`, and `*.db-shm` are intentionally excluded by `.gitignore` so personal runtime data is never pushed to GitHub.
- If you delete `data/smart_waste.db` locally, simply restart the dashboard and click **Sample / refresh** to regenerate a fresh database automatically.

---

## K. Troubleshooting

| Issue | Solution |
| :--- | :--- |
| `python` not found | Install Python 3.11 and ensure **Add Python to PATH** is checked; on Windows you can also try `py -3.11`. |
| PowerShell blocks `Activate.ps1` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or invoke `.\.venv\Scripts\python.exe` directly without activating. |
| Dependency install fails | Ensure `.venv` is active, upgrade `pip` (`python -m pip install --upgrade pip`), and retry `python -m pip install -r requirements.txt`. |
| Port `8501` already in use | Stop the previous Streamlit process (`Ctrl + C`) or pass `--server.port 8502`. |
| Missing `data/smart_waste.db` | Start the dashboard normally; it initializes the schema automatically on startup. |
| Dashboard fails to import modules | Always run `streamlit run dashboard/app.py` from the **project root directory**, not from inside `dashboard/`. |

---

## L. Simulation Limitations

- **No physical hardware:** Version 1 contains no physical ESP32 or HC-SR04 testing; all readings are generated in Python (`source = "virtual_esp32_hcsr04"`).
- **No live MQTT integration:** The simulator runs in-process. Native Eclipse Mosquitto was verified via a separate standalone loopback test on `waste/bins/BIN-SIM-01/telemetry` (QoS 1).
- **In-memory notification state:** Historical notification events persist in SQLite, but `NotificationEngine` active state resets when the app restarts, so a `FULL` reading after restart may emit a new `COLLECTION_REQUIRED` event.
- **No hysteresis:** Thresholds are fixed at `50.0%` (`WARNING`) and `80.0%` (`FULL`).
