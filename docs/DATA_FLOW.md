# Data Flow Documentation

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Phase 8 Pipeline Persistence & Dashboard History Implemented (Phase 8 Task 3) |
| **Last Updated** | 2026-12-29 |

---

## 1. End-to-End Data Flow Summary

> **Version 1 Scope Note:** In Version 1, Step 1 (`Measure`) is executed exclusively by the **Virtual ESP32 + Virtual HC-SR04** Python sensor layer (`source = "virtual_esp32_hcsr04"`). The implemented pipeline through **Phase 8 Task 3** is:
>
> `VirtualESP32Node` → **Phase 3 Validation/Filtering** → **Phase 4 Fill Calc** → **Phase 5 Status Classification** → **Phase 7 Notification Engine** → **Phase 8 SQLite Repositories (`storage/`)** → **`telemetry_logs` & `notification_events`** (read-only queries back to Streamlit dashboard history views).
>
> Historical charts/analytics (Phase 9), MQTT publishing, and physical hardware remain outside Phase 8.
>
> **Phase 9 Read-Only Analytics Extension (Implemented — Task 2):**
> `telemetry_logs` & `notification_events` → bounded `get_by_range()` repository queries → `dashboard/analytics.py` (Pandas aggregation & `notification_id` cycle grouping) → Altair charts & operational summary metrics in `dashboard/app.py`. Live `BinSnapshot` data feeds only the live comparison bar chart and is never mixed into historical series.

Telemetry moves through the system in a deterministic pipeline from virtual distance sensing (or future physical sensing) to persistent storage, alerting, notification, and visualization:

1. **Measure:** The HC-SR04 emits an ultrasonic pulse and measures echo return duration (or the Python simulator generates a synthetic distance).
2. **Calculate:** Distance (cm) is computed from pulse duration, then mapped to fill percentage (`0%–100%`) using calibrated empty and full distances.
3. **Package:** The edge node formats a structured JSON message containing `bin_id`, `distance_cm`, `fill_percentage`, `timestamp`, and optional metadata (`source`, `status`).
4. **Publish:** The ESP32 or Python simulator publishes the JSON message to the MQTT broker under the bin's telemetry topic.
5. **Subscribe & Ingest:** The backend MQTT subscriber receives the message from the broker.
6. **Validate & Normalize:** Incoming fields are checked for type, schema completeness, and physical range plausibility.
7. **Evaluate Alert State:** The Alert Engine compares `fill_percentage` against configured thresholds to classify the bin as **Normal**, **Warning**, or **Full** (plus optional sensor fault/offline checks).
8. **Persist:** Validated readings and any alert transitions are written to SQLite.
9. **Notify:** If a threshold condition warrants action (e.g., transition to **Full** or sustained **Warning**), the Notification Service records and dispatches a waste collection notification.
10. **Visualize:** The dashboard queries live state and historical time-series data from SQLite/backend to render gauges, tables, alerts, and analytics charts.

---

## 2. Sequence Diagram

```mermaid
sequenceDiagram
    participant Sensor as HC-SR04 / Simulator
    participant Edge as ESP32 / Python Publisher
    participant Broker as MQTT Broker
    participant Backend as Backend Subscriber
    participant Alert as Alert Engine
    participant DB as SQLite Database
    participant Notify as Notification Service
    participant UI as Dashboard UI

    Sensor->>Edge: Echo duration / simulated reading
    Edge->>Edge: Calculate distance (cm) & fill (%)
    Edge->>Broker: PUBLISH waste/bins/{bin_id}/telemetry (JSON)
    Broker->>Backend: Deliver MQTT message
    Backend->>Backend: Validate JSON schema & value ranges
    Backend->>Alert: Evaluate fill level against thresholds
    Alert-->>Backend: State (NORMAL / WARNING / FULL) + transition flag
    Backend->>DB: INSERT bin_readings (+ update bin state)
    opt Alert transition detected
        Backend->>DB: INSERT alerts record
        Backend->>Notify: Trigger waste collection notification
        Notify->>DB: INSERT notifications log
    end
    UI->>DB: Query latest bin status & historical readings
    DB-->>UI: Telemetry, alerts, and analytics datasets
```

---

## 3. Data Transformation Stages

| Stage | Input | Processing | Output |
| :--- | :--- | :--- | :--- |
| **Raw Sensing** | Acoustic reflection | `pulseIn()` echo timing | Duration in microseconds (`us`) |
| **Distance Conversion** | Duration (`us`) | Time-of-flight formula | `distance_cm` (float) |
| **Fill Estimation** | `distance_cm` + calibration values | Linear interpolation & clamping `[0, 100]` | `fill_percentage` (float) |
| **Serialization** | Local measurement struct | JSON encoding | UTF-8 MQTT payload string |
| **Ingestion** | Raw MQTT message bytes | Decode UTF-8, parse JSON, validate | Validated telemetry object |
| **Classification** | `fill_percentage` + previous state | Threshold + hysteresis check | `NORMAL`, `WARNING`, or `FULL` |
| **Persistence** | Telemetry + alert objects | SQL `INSERT` / `UPDATE` | Durable rows in SQLite |
| **Presentation** | SQLite query result sets | Aggregation & chart formatting | Live dashboard widgets & graphs |

---

## 4. Planned Telemetry Payload Lifecycle

| Field | Producer | Validator Check | Stored In | Displayed As |
| :--- | :--- | :--- | :--- | :--- |
| `bin_id` | ESP32 / Simulator | Non-empty string, matches topic | `bins`, `bin_readings`, `alerts` | Bin identifier badge |
| `distance_cm` | ESP32 / Simulator | Positive numeric, within sensor range | `bin_readings` | Air-gap distance (cm) |
| `fill_percentage` | Edge or Backend | Numeric, clamped `0.0–100.0` | `bin_readings` | Progress bar / gauge (%) |
| `status` | Backend Alert Engine | Enum (`NORMAL`, `WARNING`, `FULL`, `FAULT`) | `bin_readings`, `bins`, `alerts` | Color-coded status indicator |
| `timestamp` | Edge / Backend (UTC ISO-8601) | Valid timestamp (server fallback if absent) | `bin_readings`, `alerts`, `notifications` | Time-series X-axis & logs |
| `source` | ESP32 / Simulator | `"esp32"` or `"simulator"` | `bin_readings` | Source tag (hardware vs. sim) |

---

## 5. Invalid Data & Error Handling Path

```mermaid
flowchart LR
    MSG["Incoming MQTT Message"] --> PARSE{"Valid JSON?"}
    PARSE -- No --> DROP["Log malformed payload & discard"]
    PARSE -- Yes --> SCHEMA{"Required fields present?"}
    SCHEMA -- No --> DROP
    SCHEMA -- Yes --> RANGE{"Distance within valid range?"}
    RANGE -- No --> FAULT["Flag SENSOR_FAULT & log warning"]
    RANGE -- Yes --> OK["Persist reading & evaluate alert state"]
```

Implementation details for validation rules will be updated once the backend ingestion module is built in Phase 6.
