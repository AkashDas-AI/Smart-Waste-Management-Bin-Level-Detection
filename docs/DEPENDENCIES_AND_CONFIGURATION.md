# Dependencies and Configuration

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Installation Status** | **Nothing Installed Yet** (Pre-Execution Phase) |
| **Last Updated** | 2026-12-29 |

---

## 1. Planned Python Dependencies

> No packages have been installed yet. Exact pinned versions will be logged here when Phase 1 begins.

| Package (Planned) | Purpose | Target Phase | Installed? | Installed Version |
| :--- | :--- | :--- | :--- | :--- |
| `paho-mqtt` | MQTT client for Python simulator and backend subscriber | Phase 4–6 | No | — |
| `python-dotenv` | Load configuration from `.env` file | Phase 1 | No | — |
| `sqlite3` (stdlib) | SQLite database access (built into Python) | Phase 7 | Built-in | — |
| Dashboard / Analytics packages (TBD, e.g., `streamlit`, `pandas`, `plotly`) | Real-time dashboard & historical charts | Phase 9 | No | — |
| Testing framework (e.g., `pytest`) | Automated unit & integration tests | Phase 10 | No | — |

---

## 2. Planned ESP32 / Arduino Firmware Dependencies

| Library / Board Package (Planned) | Purpose | Target Phase | Installed? | Version |
| :--- | :--- | :--- | :--- | :--- |
| ESP32 Board Support Package (Arduino IDE / PlatformIO) | Compile and flash ESP32 firmware | Phase 2 | No | — |
| `WiFi.h` (ESP32 core) | Connect ESP32 to 2.4 GHz Wi-Fi network | Phase 5 | Built-in | — |
| `PubSubClient` | Lightweight MQTT client for ESP32 | Phase 5 | No | — |
| `ArduinoJson` | Serialize telemetry payloads to JSON | Phase 5 | No | — |

---

## 3. External Infrastructure / Tools (Planned)

| Tool | Purpose | Target Phase | Installed? | Version |
| :--- | :--- | :--- | :--- | :--- |
| Eclipse Mosquitto MQTT Broker | Local MQTT message broker (`localhost:1883`) | Phase 4 | No | — |
| MQTT Explorer / `mosquitto_sub` (optional) | Debug and inspect live MQTT traffic | Phase 4 | No | — |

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
| `WARNING_THRESHOLD_PCT` | `70.0` | Fill % threshold for `WARNING` state |
| `FULL_THRESHOLD_PCT` | `90.0` | Fill % threshold for `FULL` state |
| `HYSTERESIS_PCT` | `5.0` | Buffer to prevent threshold flapping |
| `NOTIFICATION_COOLDOWN_MINUTES` | `30` | Minimum interval between repeat alerts |
| `SIMULATOR_INTERVAL_SECONDS` | `5` | Publish interval for simulated telemetry |
| `DEFAULT_EMPTY_DISTANCE_CM` | `100.0` | Default empty bin sensor distance |
| `DEFAULT_FULL_DISTANCE_CM` | `10.0` | Default full bin sensor distance |
| `DASHBOARD_REFRESH_SECONDS` | `3` | Auto-refresh interval for live UI |

---

## 5. Configuration Change Log

| Date | Key / Dependency Changed | Old Value | New Value | Reason |
| :--- | :--- | :--- | :--- | :--- |
| 2026-12-29 | Initial documentation created | — | Blueprint only | Pre-execution documentation setup |
