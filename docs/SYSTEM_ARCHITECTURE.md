# System Architecture

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Phase 7 Notification Subsystem Implemented (Phase 7 Task 2 — Simulation-Only) |
| **Last Updated** | 2026-12-29 |

---

## 1. Architectural Overview

The **Smart Waste Management & Bin Level Detection System** follows a standard multi-layer **IoT architecture** designed to measure garbage bin fill levels in real time, transmit telemetry reliably over MQTT, persist historical readings in SQLite, detect threshold-based alert conditions, notify collection operators, and display live and analytical views on a dashboard.

> **Version 1 Scope Constraint:** **Version 1 is 100% simulation-based.** No physical ESP32, HC-SR04, or other hardware is connected or validated in Version 1. The **Virtual ESP32 + Virtual HC-SR04** Python layer implements the perception interface, while the physical ESP32 + HC-SR04 design is retained strictly as the **intended future deployment architecture**.

To support seamless evolution from simulation to future hardware deployment, the **Perception Layer** defines a common `DistanceSensor` interface so downstream modules remain decoupled from the physical/virtual source:

- **Version 1 (Active Scope — Virtual):** Python-based Virtual ESP32 node & Virtual HC-SR04 ultrasonic sensor (`source = "virtual_esp32_hcsr04"`).
- **Future Deployment Design (Not Implemented in V1):** Physical ESP32 microcontroller paired with an HC-SR04 ultrasonic sensor (`source = "esp32_hcsr04"`).

---

## 2. Layered Architecture Diagram

```mermaid
flowchart TB
    subgraph Perception["1. Perception / Edge Layer"]
        VSIM["V1 (Active Scope): Virtual ESP32 + Virtual HC-SR04 (Python)"]
        HW["Future Deployment: Physical ESP32 + HC-SR04"]
    end

    subgraph Transport["2. Communication / Broker Layer"]
        MQTT["MQTT Broker (e.g., Eclipse Mosquitto)"]
    end

    subgraph Processing["3. Backend / Processing Layer"]
        SUB["MQTT Subscriber & Validator"]
        CALC["Distance & Fill Calculation Module"]
        ALERT["Alert Engine (Normal / Warning / Full)"]
        NOTIF["Waste Collection Notification Service"]
        API["Data Service / Backend API"]
    end

    subgraph Storage["4. Persistence Layer"]
        DB["SQLite Database"]
    end

    subgraph Presentation["5. Presentation / Analytics Layer"]
        DASH["Real-Time Monitoring Dashboard"]
        ANALYTICS["Historical Data Visualization & Analytics"]
    end

    VSIM -- "MQTT Publish (JSON)" --> MQTT
    HW -. "Future: Same JSON Contract" .-> MQTT
    MQTT -- "MQTT Subscribe" --> SUB
    SUB --> CALC
    CALC --> ALERT
    CALC --> DB
    ALERT --> DB
    ALERT --> NOTIF
    DB --> API
    API --> DASH
    API --> ANALYTICS
```

---

## 3. Layer Responsibilities

| Layer | Responsibility | Key Components | Current Status |
| :--- | :--- | :--- | :--- |
| **Perception / Edge** | Measure air-gap distance from sensor to waste surface, optionally compute fill level, package JSON telemetry, and publish over MQTT. | ESP32 firmware, HC-SR04 sensor, Python simulator | Planned |
| **Communication** | Decouple publishers from consumers via lightweight publish/subscribe messaging over TCP/IP. | MQTT Broker (`Mosquitto` planned) | Planned |
| **Backend / Processing** | Subscribe to telemetry topics, validate payloads, normalize measurements, evaluate alert thresholds, trigger notifications, and expose data for the UI. | Subscriber, validator, alert engine, notification service | Planned |
| **Persistence** | Store bin metadata, time-series sensor readings, alert state transitions, notifications, and collection logs durably. | SQLite database | Planned |
| **Presentation** | Display live bin fill levels, status badges, active alerts, historical trends, and waste collection analytics. | Web dashboard & charts | Planned |

---

## 4. Planned Technology Stack

> **Note:** Nothing in this table is installed or configured yet. Exact versions will be recorded in [DEPENDENCIES_AND_CONFIGURATION.md](DEPENDENCIES_AND_CONFIGURATION.md) during implementation.

| Concern | Planned Choice | Rationale |
| :--- | :--- | :--- |
| Microcontroller | ESP32 | Built-in Wi-Fi, dual-core MCU, 3.3V GPIO, low cost, strong MQTT library ecosystem |
| Distance Sensor | HC-SR04 Ultrasonic Sensor | Affordable, non-contact measurement suited for bin lid mounting |
| Messaging Protocol | MQTT (v3.1.1) | Lightweight pub/sub ideal for constrained IoT devices and decoupled ingestion |
| Simulator & Backend | Python 3 | Rapid prototyping, clean MQTT client (`paho-mqtt`), built-in `sqlite3` support |
| Database | SQLite | Zero-configuration, serverless relational DB suited for local/prototype IoT deployments |
| Dashboard | To be finalized in Phase 9 | Live bin cards, gauges, historical charts, and alert overview |

---

## 5. Key Architectural Design Principles

1. **Hardware/Simulator Parity:** Both the ESP32 and Python simulator publish identical JSON schemas to the same MQTT topic structure, allowing downstream modules to run unchanged.
2. **Loose Coupling via MQTT:** Producers do not need to know how data is stored, alerted on, or visualized.
3. **Single Source of Truth for Persistence:** Historical telemetry and alert records are persisted in SQLite so the dashboard always reflects auditable state.
4. **Defensive Validation:** Every incoming reading is checked for missing fields, invalid sensor ranges, and out-of-bounds values before triggering alerts.
5. **Graceful Offline Handling:** Planned MQTT keep-alive and Last Will & Testament (LWT) allow detection of offline bins without crashing the backend.
