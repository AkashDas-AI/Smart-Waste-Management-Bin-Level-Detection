# Modules and Implementation

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Blueprint (Pre-Execution) |
| **Last Updated** | 2026-12-29 |

---

## 1. Current Implementation Status

**No application modules, firmware files, or scripts have been created yet.** This document defines the planned modular breakdown and will be updated with exact file paths, function signatures, and implementation notes as each development phase progresses.

---

## 2. Planned Module Catalog

| Module (Planned) | Layer | Primary Responsibility | Target Phase | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Configuration Module** | Core | Load broker host/port, DB path, thresholds, bin calibration, and notification settings from config/env | Phase 1 | Not Started |
| **ESP32 Ultrasonic Firmware** | Edge (Hardware) | Trigger HC-SR04, read echo pulse, filter noise, compute distance & fill percentage, publish MQTT JSON | Phase 2–5 | Not Started |
| **Sensor Calculation Utility** | Shared / Core | Distance conversion, fill percentage interpolation, clamping, and outlier filtering | Phase 3 | Not Started |
| **Python Bin Simulator** | Edge (Software) | Simulate multiple bins filling over time, periodic collection resets, and optional fault/noise injection over MQTT | Phase 5 | Not Started |
| **MQTT Subscriber Service** | Backend | Connect to MQTT broker, subscribe to `waste/bins/+/telemetry` and `+/status`, validate payloads, handle reconnects | Phase 6 | Not Started |
| **Database Access Layer** | Persistence | SQLite initialization, migrations, WAL setup, CRUD operations for bins, readings, alerts, notifications, collections | Phase 7 | Not Started |
| **Alert Evaluation Engine** | Backend | Classify readings into `NORMAL`, `WARNING`, `FULL`, or `FAULT` using thresholds and hysteresis; emit transitions | Phase 8 | Not Started |
| **Notification Service** | Backend | Deduplicate alerts, apply cooldown rules, format messages, dispatch waste collection alerts, log delivery | Phase 8 | Not Started |
| **Dashboard Application** | Presentation | Real-time bin status cards, live gauges, active alert banner, historical charts, filters, analytics views | Phase 9 | Not Started |
| **Validation & Test Suite** | Quality | Unit tests, MQTT integration tests, DB tests, alert logic tests, end-to-end verification | Phase 10 | Not Started |

---

## 3. Planned Module Interactions

```mermaid
flowchart TB
    CFG["Configuration Module"] --> SIM["Python Simulator"]
    CFG --> SUB["MQTT Subscriber"]
    CFG --> ALERT["Alert Engine"]
    CFG --> NOTIF["Notification Service"]
    CFG --> DB["Database Access Layer"]

    ESP["ESP32 Firmware"] --> BROKER["MQTT Broker"]
    SIM --> BROKER
    BROKER --> SUB

    SUB --> CALC["Sensor Calculation Utility"]
    CALC --> ALERT
    SUB --> DB
    ALERT --> DB
    ALERT --> NOTIF
    NOTIF --> DB
    DB --> DASH["Dashboard & Analytics"]
```

---

## 4. Implementation Tracking Log

When each phase is implemented, record the actual file path, key classes/functions, and links to validation tests here.

| Module | Actual File Path(s) | Key Functions / Classes | Verification Status |
| :--- | :--- | :--- | :--- |
| *Pending Phase 1* | — | — | Pending |

---

## 5. Git Version-Control Tracking

- **Repository Branch:** `main` (strictly local during Phases 1–9)
- **Remote Status:** Not configured (intentional — GitHub repository creation and upload strictly reserved for **Phase 10 — GitHub Upload**)
- **Push Status:** Not applicable until Phase 10
- **Commit Convention:** `type(scope): descriptive explanation`
- **Documentation Status:** All 14 technical documentation files tracked under `docs/`.
