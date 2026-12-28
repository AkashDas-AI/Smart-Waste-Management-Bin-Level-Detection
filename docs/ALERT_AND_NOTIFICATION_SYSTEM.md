# Alert and Notification System

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Blueprint (Pre-Execution) |
| **Last Updated** | 2026-12-29 |

---

## 1. Alert Classification Thresholds (Planned Defaults)

The Alert Engine evaluates each validated `fill_percentage` reading and assigns one of the operational states below. Thresholds will be configurable so operators can tune them without modifying logic code.

| Bin State | Default Fill Range | Indicator Color | Operational Meaning |
| :--- | :--- | :--- | :--- |
| **NORMAL** | `0% – 69.9%` | Green | Sufficient capacity remaining; no collection required |
| **WARNING** | `70.0% – 89.9%` | Amber / Yellow | Bin is nearing capacity; schedule collection soon |
| **FULL** | `90.0% – 100.0%` | Red | Critical fill level; immediate waste collection required |
| **FAULT** | Invalid / out-of-range | Gray / Purple | Sensor timeout, abnormal distance, or hardware fault |
| **OFFLINE** | No heartbeat / LWT | Dark Gray | Device disconnected from MQTT broker |

---

## 2. Alert State Machine

```mermaid
stateDiagram-v2
    [*] --> NORMAL
    NORMAL --> WARNING: fill >= 70%
    WARNING --> FULL: fill >= 90%
    NORMAL --> FULL: fill >= 90% (rapid jump)

    FULL --> WARNING: fill < 85% (hysteresis)
    WARNING --> NORMAL: fill < 65% (hysteresis)
    FULL --> NORMAL: fill < 65% (bin emptied)

    NORMAL --> FAULT: invalid sensor reading
    WARNING --> FAULT: invalid sensor reading
    FULL --> FAULT: invalid sensor reading
    FAULT --> NORMAL: valid reading recovered
```

---

## 3. Hysteresis & Debounce Strategy

When garbage levels hover right around a threshold (e.g., `69.8%` ↔ `70.2%`), naive threshold checks spam rapid duplicate alerts. To prevent flickering:

1. **Hysteresis Buffer (e.g., 5%):**
   - Escalate to `WARNING` at `≥ 70%`, but only clear back to `NORMAL` when fill drops below `65%`.
   - Escalate to `FULL` at `≥ 90%`, but only step down to `WARNING` when fill drops below `85%`.
2. **Consecutive Reading Confirmation (Optional):** Require `N` consecutive readings (e.g., 2–3) before triggering a state transition to filter out brief lid-open or acoustic glitches.
3. **Notification Cooldown:** Avoid re-notifying the same bin for the exact same uncollected `FULL` state within a configurable cooldown interval (e.g., 30–60 minutes).

---

## 4. Waste Collection Notification Workflow

```mermaid
flowchart LR
    EVAL["Alert Engine detects transition"] --> CHECK{"Actionable? (WARNING / FULL / FAULT)"}
    CHECK -- No --> LOGONLY["Update bin state only"]
    CHECK -- Yes --> COOL{"Within cooldown window?"}
    COOL -- Yes --> SUPPRESS["Suppress duplicate notification"]
    COOL -- No --> BUILD["Compose notification message"]
    BUILD --> SEND["Dispatch via enabled channel(s)"]
    SEND --> SAVE["Persist record in notifications table"]
```

### Planned Notification Channels

| Channel | Description | Phase Target |
| :--- | :--- | :--- |
| **Console / Application Log** | Structured stdout/file alert logging (always available for dev/test) | Phase 8 |
| **Dashboard Alert Feed** | Live active-alerts panel and visual status banners | Phase 9 |
| **Email / Webhook (Optional)** | SMTP email or HTTP webhook to municipal/facility staff | Optional / Phase 8 |

### Example Notification Payload

```text
Subject: [FULL BIN ALERT] BIN-001 requires immediate collection (94.2%)
Body:
  Bin ID:      BIN-001
  Fill Level:  94.2% (Distance: 15.2 cm)
  Status:      FULL (previous: WARNING)
  Detected At: 2026-12-29T10:30:00Z
  Action:      Dispatch waste collection team.
```

---

## 5. Collection Reset & Alert Resolution

When a bin is emptied and its fill percentage drops significantly (e.g., from `≥ 85%` down to `< 20%`), the system:

1. Transitions the bin state back to `NORMAL`.
2. Marks the open `alerts` record as resolved (`is_resolved = 1`, sets `resolved_at`).
3. Optionally records a `collection_events` entry capturing `fill_before_pct` and `fill_after_pct` for analytics.
