# Dependencies and Configuration

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Installation Status** | **Phase 1 Core Python Dependencies Installed** inside `.venv` |
| **Last Updated** | 2026-12-29 |

---

## 1. Python Environment & Installed Dependencies

- **Python Version:** `Python 3.11.0`
- **Virtual Environment:** `.venv/` (project root)
- **Executable Path:** `D:\Projects\Internet of Things (IoT)\Smart Waste Management & Bin Level Detection System\.venv\Scripts\python.exe`
- **Pip Version:** `pip 26.3.1` (upgraded from `22.3`)
- **Activation (Windows PowerShell):** `.\.venv\Scripts\Activate.ps1`
- **Activation (Windows CMD):** `.venv\Scripts\activate.bat`
- **Activation (Linux/macOS):** `source .venv/bin/activate`
- **Dependency Check (`python -m pip check`):** `No broken requirements found.`

### Direct Dependencies (`requirements.txt`)

| Package | Purpose | Target Phase | Installed? | Installed Version | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `paho-mqtt` | MQTT client for Python simulator and backend subscriber | Phase 1+ | Yes | `2.2.0` | Implemented and tested (installed) |
| `streamlit` | Real-time monitoring dashboard framework | Phase 1+ | Yes | `1.69.0` | Implemented and tested (installed) |
| `pandas` | Tabular data handling and analytics | Phase 1+ | Yes | `3.1.2` | Implemented and tested (installed) |
| `sqlite3` (stdlib) | SQLite database access (built into Python) | Phase 8 | Built-in | stdlib | Implemented and tested (`storage/`) |
| `python-dotenv` | Optional `.env` loader (not yet required) | TBD | No | — | Pending |
| `pytest` | Automated unit & integration testing (not yet required) | TBD | No | — | Pending |

### Transitive Key Dependencies Verified via `pip list`

`altair 6.4.0`, `anyio 4.16.0`, `numpy 2.4.6`, `pillow 13.0.0`, `protobuf 7.37.1`, `pyarrow 26.0.1`, `pydeck 0.9.4`, `requests 2.34.2`, `starlette 1.11.2`, `uvicorn 0.58.0`, `watchdog 7.1.1`, `websockets 17.4` (full check passed with zero conflicts).

---

## 2. Planned ESP32 / Arduino Firmware Dependencies

| Library / Board Package (Planned) | Purpose | Target Phase | Installed? | Version |
| :--- | :--- | :--- | :--- | :--- |
| ESP32 Board Support Package (Arduino IDE / PlatformIO) | Compile and flash ESP32 firmware | Phase 2 | No | — |
| `WiFi.h` (ESP32 core) | Connect ESP32 to 2.4 GHz Wi-Fi network | Phase 5 | Built-in | — |
| `PubSubClient` | Lightweight MQTT client for ESP32 | Phase 5 | No | — |
| `ArduinoJson` | Serialize telemetry payloads to JSON | Phase 5 | No | — |

---

## 3. External Infrastructure / Tools

| Tool | Purpose | Target Phase | Installed? | Version / Notes |
| :--- | :--- | :--- | :--- | :--- |
| Eclipse Mosquitto MQTT Broker (Native) | Local MQTT message broker (`127.0.0.1:1883`) | Phase 1+ | Yes | `2.1.2` (`C:\Program Files\mosquitto\mosquitto.exe`); live on `127.0.0.1:1883` and verified via `paho-mqtt 2.2.0` |
| Docker & Docker Compose | Intentionally excluded from Version 1 (deferred) | Deferred | No | Not required to run the project; native Mosquitto is the selected broker approach (historical `docker-compose.yml` kept for reference) |
| MQTT Explorer / `mosquitto_sub` (optional) | Debug and inspect live MQTT traffic | Optional | Not verified | Used temporary `.venv` `paho-mqtt` test client instead |

---

## 4. Planned Environment / Configuration Keys

Sensitive values (Wi-Fi passwords, broker credentials, SMTP passwords) must never be hardcoded into source files or committed to version control. Use a `.env` file (excluded from git) or firmware config header template.

| Configuration Key | Example Default | Description |
| :--- | :--- | :--- |
| `MQTT_BROKER_HOST` | `localhost` | MQTT broker hostname or LAN IP |
| `MQTT_BROKER_PORT` | `1883` | MQTT broker TCP port |
| `MQTT_USERNAME` | *(optional)* | Broker authentication username |
| `MQTT_PASSWORD` | *(optional)* | Broker authentication password |
| `MQTT_TOPIC_PREFIX` | `waste/bins` | Root topic prefix for bin messages |
| `SQLITE_DB_PATH` | `data/smart_waste.db` | Path to SQLite database file |
| `WARNING_THRESHOLD_PCT` / `FULL_THRESHOLD_PCT` / `HYSTERESIS_PCT` | *Removed from `.env.example`* | Version 1 uses fixed `50.0%` (`WARNING`) and `80.0%` (`FULL`) thresholds with **no hysteresis** in `backend/alert_classifier.py` (not env-configurable) |
| `NOTIFICATION_COOLDOWN_MINUTES` | `30` | Minimum interval between repeat alerts |
| `SIMULATOR_INTERVAL_SECONDS` | `5` | Publish interval for simulated telemetry |
| `DEFAULT_EMPTY_DISTANCE_CM` | `100.0` | Default empty bin sensor distance |
| `DEFAULT_FULL_DISTANCE_CM` | `10.0` | Default full bin sensor distance |
| `DASHBOARD_REFRESH_SECONDS` | `3` | Default auto-refresh interval (`1–60 s`) for Phase 6 Streamlit UI (`dashboard/app.py`; uses installed `streamlit 1.69.0` & `pandas 3.1.2`, no new packages) |

---

## 5. Git Ignore & Root Configuration Files

- **`.gitignore`:** Excludes `.venv/`, `venv/`, `__pycache__/`, `*.py[cod]`, `.env`, `*.db`, `*.db-wal`, `*.db-shm`, `*.sqlite`, `*.sqlite-wal`, `*.sqlite-shm`, `*.sqlite3`, `*.sqlite3-wal`, `*.sqlite3-shm`, `.vscode/`, `.idea/`, `*.tmp`, `*.log`, `.DS_Store`, `Thumbs.db`. Verified with `git check-ignore -v .venv` → `.gitignore:2:.venv/	.venv`.
- **`.env.example`:** Placeholder template for MQTT, SQLite, alert threshold, notification, simulator, and dashboard variables.
- **`docker-compose.yml`:** Defines local `eclipse-mosquitto:2` container bound strictly to `127.0.0.1:1883:1883` (no external exposure; unnecessary WebSockets port `9001` removed), mounting `./mosquitto/config/mosquitto.conf`.
- **`mosquitto/config/mosquitto.conf`:** Minimal local development broker listener configuration (`listener 1883`, `allow_anonymous true`, `persistence false`, `log_dest stdout`).
- **`README.md`:** Project overview, author (**Akash Das**), structure, `.venv` setup, and 10-phase roadmap.
- **`LICENSE`:** MIT License — Copyright (c) 2026 **Akash Das**.

---

## 6. Configuration Change Log

| Date | Key / Dependency Changed | Old Value | New Value | Reason |
| :--- | :--- | :--- | :--- | :--- |
| 2026-12-29 | Initial documentation created | — | Blueprint only | Pre-execution documentation setup |
| 2026-12-29 | Python `.venv` & `requirements.txt` | Not created | Python `3.11.0`, `pip 26.3.1`, `paho-mqtt 2.2.0`, `streamlit 1.69.0`, `pandas 3.1.2` | Phase 1 Task 1 environment setup |
| 2026-12-29 | `.gitignore`, `.env.example`, `docker-compose.yml`, `mosquitto.conf`, `README.md` | Not present | Created | Phase 1 Task 1 scaffolding |
| 2026-12-29 | `docker-compose.yml` & `mosquitto.conf` | `1883:1883`, `9001:9001` | `127.0.0.1:1883:1883` only | Restrict broker to localhost; remove unused WebSockets port `9001` |
