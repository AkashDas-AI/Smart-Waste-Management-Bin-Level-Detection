# Alert and Notification System

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Phase 5 Classifier Implemented & Integration-Tested (Phase 5 Task 4) |
| **Last Updated** | 2026-12-29 |

---

## 1. Phase 5 Version 1 Classification Thresholds (Approved Specification)

The Phase 5 classifier evaluates validated Phase 4 `FillLevelResult` records using **exact thresholds without hysteresis** (Version 1 scope; no configurable thresholds in Phase 5):

| `BinStatus` | Fill Percentage Range | Indicator Color (Planned) | Operational Meaning |
| :--- | :--- | :--- | :--- |
| **`NORMAL`** | `0.0% <= fill_percent < 50.0%` | Green | Sufficient capacity remaining |
| **`WARNING`** | `50.0% <= fill_percent < 80.0%` | Amber / Yellow | Nearing capacity; plan collection |
| **`FULL`** | `80.0% <= fill_percent <= 100.0%` | Red | Critical level; collection needed |
| **`UNKNOWN`** | Invalid / out-of-range / non-finite / `is_valid=False` | Gray | Cannot classify safely (never coerced to `NORMAL`) |

- Exact **`50.0%`** → **`WARNING`**.
- Exact **`80.0%`** → **`FULL`**.
- Exact **`100.0%`** → **`FULL`**.
- Values outside **`[0.0, 100.0]`** or non-finite (`NaN`/`inf`) → rejected as **`UNKNOWN`** (`is_valid=False`).

### Output Data Model (`BinStatusResult` — Implemented in `backend/alert_classifier.py`)

```python
class BinStatus(Enum):
    NORMAL = "NORMAL"
    WARNING = "WARNING"
    FULL = "FULL"
    UNKNOWN = "UNKNOWN"

@dataclass(frozen=True)
class BinStatusResult:
    bin_id: str
    fill_percent: float | None
    status: BinStatus
    is_valid: bool
    previous_status: BinStatus | None
    status_changed: bool
    timestamp_utc: datetime
    error_message: str | None = None
```

---

## 2. Alert State Machine & Transition Logic (Phase 5)

```mermaid
stateDiagram-v2
    [*] --> NORMAL: initial fill < 50.0%
    [*] --> WARNING: initial 50.0% <= fill < 80.0%
    [*] --> FULL: initial fill >= 80.0%
    NORMAL --> WARNING: fill >= 50.0%
    WARNING --> FULL: fill >= 80.0%
    NORMAL --> FULL: fill >= 80.0%
    FULL --> WARNING: 50.0% <= fill < 80.0%
    WARNING --> NORMAL: fill < 50.0%
    FULL --> NORMAL: fill < 50.0%
```

- **Initial valid classification (no prior valid state):** `previous_status=None`, `status_changed=False` (baseline established; no prior state to transition from).
- **Repeated identical valid status:** `previous_status == status`, `status_changed=False` (no duplicate transition event).
- **Valid status change (`NORMAL↔WARNING`, `WARNING↔FULL`, `NORMAL↔FULL`):** `previous_status=<old valid>`, `status=<new valid>`, `status_changed=True`.
- **Invalid `FillLevelResult`:** Returns `status=BinStatus.UNKNOWN`, `is_valid=False`, `fill_percent=None`, `previous_status=<last known valid status or None>`, `status_changed=False`. **Last known valid status is preserved internally** without emitting a fake transition.
- **Recovery after invalid readings:** First valid reading is compared against the **last known valid status**:
  - If same as before outage → `status_changed=False`.
  - If different from before outage → `status_changed=True`.
- **Multi-bin isolation:** Independent `_last_valid_status: dict[str, BinStatus]` per `bin_id`; one bin's invalid reading never affects another bin. Unknown/new bins start with `previous_status=None`.
- **State reset:** `reset(bin_id)` and `reset_all()` clear stored history for tests and restarts.

---

## 3. Hysteresis Decision (Version 1)

**Version 1 uses exact thresholds (`50.0%` and `80.0%`) without hysteresis or runtime-configurable thresholds.**

- **Known Trade-off:** Readings hovering immediately around `50.0%` or `80.0%` (e.g., `49.9% ↔ 50.0%`) can trigger alternating transitions.
- **Future Enhancement (Not in Phase 5):** Hysteresis buffers (e.g., `5%`), debounce counts, and cooldown windows remain documented as future enhancements for Phase 7+ / Version 2.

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
