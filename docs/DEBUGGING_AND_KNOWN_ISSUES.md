# Debugging and Known Issues

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Active Issues** | 2 Open (`ISS-003`, `ISS-004` constraint) · 3 Resolved (`ISS-001`, `ISS-005`, `ISS-006`) · 1 Scope Decision (`ISS-002`) |
| **Last Updated** | 2026-12-29 |

---

## 1. Active Issues Tracker

| Issue ID | Severity | Component | Description | Root Cause | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `ISS-001` | Low | Repository Metadata | `LICENSE` file not created yet | Pending license choice by author **Akash Das** | **Resolved** — MIT License (Copyright (c) 2026 Akash Das) added at root `LICENSE` |
| `ISS-002` | Informational | Broker Runtime (Docker) | Docker and Docker Compose are not installed on this machine | Intentional Version 1 scope decision (not a defect or blocker) | **Deferred / Scope Decision** — Docker excluded from Version 1; native Mosquitto `2.1.2` is the selected broker approach (historical `docker-compose.yml` retained for reference) |
| `ISS-003` | Medium (Verification Limitation) | Broker Identity & Binding | Could not identify the owning PID, process name, or exact interface binding on port `1883` from the sandbox | `Get-Service` failed with `Cannot open Service Control Manager on computer '.'`; `Get-NetTCPConnection`, `netstat -ano`, and `Get-Process` returned empty inside sandbox isolation | Open — Recommended quick host-terminal check (`netstat -ano | findstr :1883`) before LAN/hardware testing |
| `ISS-004` | Informational (Project Constraint) | Hardware Availability | No physical ESP32 or HC-SR04 hardware available for Version 1 | Version 1 is intentionally 100% simulation-based | Active Constraint (Mitigated via Virtual ESP32 + Virtual HC-SR04 implementation in `simulator/`) |
| `ISS-005` | Informational (Design Note) | Periodic Sampling | `sampling_interval_s` is metadata only in Phase 2 sensor layer | Kept synchronous for deterministic tests; scheduled enforcement now implemented in `backend/measurement_runner.py` (`MeasurementRunner`) | Resolved / Addressed in Phase 3 Task 2 & Verified in Task 3 |
| `ISS-006` | Low (Verification Limitation) | Dashboard Auto-Refresh | Live wall-clock `@st.fragment(run_every=...)` timer cadence and toggle-off stop behavior | Previously tested via headless `AppTest` only | **Resolved (2026-12-29)** — Verified in real Chrome browser at `http://127.0.0.1:8501`: `Auto-refresh` ON (`3 s`) incremented `Logged readings` `40 → 44 → 48` over `~8.02 s` with notifications held at `3`; OFF stopped at `60 → 60 → 60` over `~6.03 s` |
| `ISS-007` | Informational (Design Note) | Notifications (Restart) | `NotificationEngine` active state is in-memory only; historical events persist in SQLite | Version 1 design decision | Active Constraint — After restart, active state is not restored, so a `FULL` reading may emit another `COLLECTION_REQUIRED` event (not a SQLite persistence defect) |
| `ISS-008` | Low (Console Warning) | Live Bar Chart (Vega-Lite) | Browser DevTools logged 6 Vega-Lite warnings about conflicting scale domains/ranges when overlaying status bars and `50%`/`80%` threshold rules, plus 1 form-label accessibility notice | Altair layer combining two categorical `color` scales | Open (Cosmetic / Non-Blocking) — Zero JS or UI runtime errors; chart renders correctly |

---

## 2. Resolved Issues Archive

| Issue ID | Component | Summary | Resolution | Resolved Date |
| :--- | :--- | :--- | :--- | :--- |
| `RES-001` | Environment Setup | `pip install` failed inside default sandbox (`Could not find a version that satisfies the requirement paho-mqtt`) | Re-ran `pip install --upgrade pip` and `pip install -r requirements.txt` with network access outside sandbox; succeeded cleanly | 2026-12-29 |
| `RES-002` | MQTT Broker Security | `docker-compose.yml` originally mapped `1883:1883` and `9001:9001` on all interfaces | Hardened to `127.0.0.1:1883:1883` only and removed unnecessary WebSockets listener `9001` | 2026-12-29 |

---

## 3. Pre-Emptive Troubleshooting Guide

Common IoT failure modes anticipated for this architecture, kept ready for Phases 2–10:

### 3.1 HC-SR04 / ESP32 Hardware Issues
- **Constant `0 cm` or timeout reading:** Check `VCC` is powered at `5V` (not `3.3V`), verify common `GND`, confirm `TRIG`/`ECHO` pins match firmware definitions, and ensure the voltage divider is wired properly (`R1` from `ECHO` to node, `R2` from node to `GND`).
- **Erratic or jumping distance spikes:** Irregular garbage surfaces absorb or scatter sound. Apply a median filter (5 samples), avoid mounting close to bin walls, and ignore readings `< 2 cm` or `> 400 cm`.
- **ESP32 pin damage risk:** Never connect the HC-SR04 `ECHO` pin (5V) directly to an ESP32 GPIO without the `1 kΩ / 2 kΩ` voltage divider.

### 3.2 MQTT Communication Issues
- **ESP32 cannot connect to broker on `localhost`:** `localhost` on the ESP32 refers to itself, not the PC. Always configure the ESP32 with the broker host machine's LAN IP address and ensure Windows Firewall allows TCP port `1883`.
- **Messages published but not saved:** Verify topic names match `waste/bins/+/telemetry`, inspect live payloads with a CLI subscriber, and check backend logs for JSON validation errors.
- **Frequent disconnects:** Check 2.4 GHz Wi-Fi signal strength (ESP32 does not support 5 GHz Wi-Fi) and verify keep-alive settings and client ID uniqueness (duplicate MQTT `client_id` values kick each other off the broker).

### 3.3 SQLite & Backend Issues
- **`database is locked` errors:** Enable SQLite WAL mode (`PRAGMA journal_mode = WAL;`), use short transactions, and set a busy timeout when subscriber and dashboard share the same database file.
- **Timestamp mismatches:** Always store timestamps in **UTC ISO-8601** format and convert to local timezone only when displaying on the dashboard.

### 3.4 Alerting & Notification Issues
- **Alert spam around 70% or 90%:** Confirm hysteresis buffer (e.g., `5%`) and notification cooldown are active.
- **Missing collection reset:** Verify `fill_after_pct` threshold and alert resolution logic trigger when a bin drops sharply back to `NORMAL`.

---

## 4. Debugging Notes Log

- **2026-12-29 (Phase 8 Task 4 Audit):** Fixed a defect in `dashboard/data_adapter.py` (`sample_once()`) where a successful `telemetry_repo.insert()` could clear `self._last_storage_error` set by a failed `notification_repo.insert()` in the same cycle; tracked `cycle_storage_error` across the full cycle so write failures are never masked. Also updated stale simulation-banner text in `dashboard/app.py` and module docstring in `dashboard/data_adapter.py` to accurately reflect local notifications and SQLite logging.
