# Alert and Notification System

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Phase 5 & Phase 7 Audited; Phase 8 SQLite Event Persistence Active |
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

## 4. Phase 7 Waste Collection Notification Subsystem (Implemented in `notifications/`)

> **Status:** **Implemented** — Both **console** and **Streamlit dashboard** channels consume the exact same immutable `NotificationEvent` emitted by one shared `NotificationEngine`. Events are **never mutated** after creation; `COLLECTION_RESOLVED` references the original `notification_id`.

### 4.1 Implemented Module Layout (`notifications/`)

- `notifications/__init__.py` — Public exports.
- `notifications/models.py` — `NotificationType` (`COLLECTION_REQUIRED`, `COLLECTION_RESOLVED`) and immutable `NotificationEvent`.
- `notifications/engine.py` — `NotificationEngine` consuming `BinStatusResult` without reimplementing status classification.
- `notifications/console_channel.py` — `ConsoleNotificationChannel` displaying formatted collection alerts safely on stdout/stream.

### 4.2 Planned Event Contract (`NotificationEvent`)

```python
class NotificationType(Enum):
    COLLECTION_REQUIRED = "COLLECTION_REQUIRED"
    COLLECTION_RESOLVED = "COLLECTION_RESOLVED"

@dataclass(frozen=True)
class NotificationEvent:
    event_id: str
    bin_id: str
    notification_type: NotificationType
    message: str
    fill_percent: float | None
    status: BinStatus
    reading_timestamp_utc: datetime    # Sensor reading time
    generated_at_utc: datetime         # Notification generation time
    source: str                        # "virtual_esp32_hcsr04"
    is_active: bool                    # True for active alert, False when resolved
    resolved_at_utc: datetime | None = None
```

### 4.3 Exact Notification Lifecycle & Duplicate Prevention

| Transition / Condition | Notification Action |
| :--- | :--- |
| `NORMAL → WARNING` | No collection notification |
| `WARNING → FULL` / `NORMAL → FULL` / initial `FULL` | Emit **one** `COLLECTION_REQUIRED` (`is_active=True`) if none active |
| `FULL → FULL` | Suppress duplicate (no new event, no repeated console print) |
| `FULL → WARNING` / `FULL → NORMAL` | Resolve active notification (`COLLECTION_RESOLVED`, `is_active=False`, set `resolved_at_utc`) |
| `WARNING → NORMAL` | Keep resolved (no duplicate resolution event) |
| `FULL → UNKNOWN` | No new event; **preserve existing active notification** (never falsely claim bin is empty) |
| `UNKNOWN → FULL` | Compare against preserved active state; suppress duplicate if already active |
| `reset(bin_id)` / `reset_all()` | Explicitly clear in-memory active state & history |

### 4.4 Shared Delivery, State & Error Handling

- **Single emission per cycle:** `PipelineDashboardAdapter.sample_once()` passes each `BinStatusResult` into `NotificationEngine.process()` once; ordinary Streamlit reruns only read stored events (no duplicate alerts or repeated console output).
- **Restart behavior (known Version 1 limitation):** Historical `NotificationEvent` rows are persisted durably in SQLite (`notification_events`), whereas `NotificationEngine` active state is **in-memory only**. Historical events survive application restarts, but active notification state is **not** restored after restart—therefore a `FULL` reading after restart may generate another `COLLECTION_REQUIRED` event with a new `event_id` and `notification_id`. This is an intentional Version 1 design limitation, not a database persistence defect.
- **Channel error isolation:** Console write/encoding errors are caught without corrupting `NotificationEngine` state or blocking dashboard display.
- **Out of scope:** No MQTT, email, SMS, WhatsApp, external APIs, SQLite, or physical hardware.

---

## 5. Collection Reset & Alert Resolution

When a bin is emptied and its fill percentage drops significantly (e.g., from `≥ 85%` down to `< 20%`), the system:

1. Transitions the bin state back to `NORMAL`.
2. Marks the open `alerts` record as resolved (`is_resolved = 1`, sets `resolved_at`).
3. Optionally records a `collection_events` entry capturing `fill_before_pct` and `fill_after_pct` for analytics.
