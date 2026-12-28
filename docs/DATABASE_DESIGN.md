# Database Design

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Database Engine** | SQLite 3 (`sqlite3` stdlib — **Implemented in `storage/`**) |
| **Document Status** | Phase 8 Storage Layer, Pipeline Persistence & Dashboard History Implemented & Tested |
| **Last Updated** | 2026-12-29 |

---

## 1. Design Goals

- **Simplicity & Portability:** Zero-server SQLite file requiring no external database daemon during local development.
- **Time-Series Efficiency:** Fast insertion of periodic telemetry and indexed retrieval by `bin_id` and `timestamp`.
- **Auditability:** Preserve historical readings, alert transitions, notifications, and waste collection events.
- **Relational Integrity:** Enforce foreign keys (`PRAGMA foreign_keys = ON;`) linking readings, alerts, and notifications to registered bins.

---

## 2. Entity-Relationship Diagram (Blueprint)

```mermaid
erDiagram
    BINS ||--o{ BIN_READINGS : logs
    BINS ||--o{ ALERTS : triggers
    ALERTS ||--o{ NOTIFICATIONS : dispatches
    BINS ||--o{ COLLECTION_EVENTS : emptied_in

    BINS {
        text bin_id PK
        text name
        text location
        real empty_distance_cm
        real full_distance_cm
        real current_fill_pct
        text current_status
        integer is_online
        text last_seen_at
        text created_at
    }

    BIN_READINGS {
        integer id PK
        text bin_id FK
        real distance_cm
        real fill_percentage
        text status
        text source
        text recorded_at
    }

    ALERTS {
        integer id PK
        text bin_id FK
        text previous_status
        text new_status
        real fill_percentage
        text message
        integer is_resolved
        text created_at
        text resolved_at
    }

    NOTIFICATIONS {
        integer id PK
        integer alert_id FK
        text bin_id FK
        text channel
        text recipient
        text subject
        text body
        text delivery_status
        text sent_at
    }

    COLLECTION_EVENTS {
        integer id PK
        text bin_id FK
        real fill_before_pct
        real fill_after_pct
        text collected_by
        text notes
        text collected_at
    }
```

---

## 3. Planned Table Definitions

### 3.1 `bins`
Stores master metadata, calibration parameters, and latest cached state for each bin.

- `bin_id` (`TEXT PRIMARY KEY`) — Unique identifier (e.g., `BIN-001`).
- `name` (`TEXT`) — Human-readable label (e.g., `Main Gate Bin`).
- `location` (`TEXT`) — Physical placement description / zone.
- `empty_distance_cm` (`REAL NOT NULL`) — Calibrated distance when empty.
- `full_distance_cm` (`REAL NOT NULL`) — Calibrated distance when full.
- `current_fill_pct` (`REAL`) — Most recent fill level (`0.0–100.0`).
- `current_status` (`TEXT`) — `NORMAL`, `WARNING`, `FULL`, `FAULT`, or `UNKNOWN`.
- `is_online` (`INTEGER DEFAULT 0`) — `1` online, `0` offline (updated via MQTT status/LWT).
- `last_seen_at` (`TEXT`) — ISO-8601 UTC timestamp of latest telemetry.
- `created_at` (`TEXT`) — Record creation timestamp.

### 3.2 `bin_readings`
Append-only time-series log of every valid sensor/simulator measurement.

- `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
- `bin_id` (`TEXT NOT NULL REFERENCES bins(bin_id)`)
- `distance_cm` (`REAL NOT NULL`)
- `fill_percentage` (`REAL NOT NULL`)
- `status` (`TEXT NOT NULL`)
- `source` (`TEXT`) — `"esp32"` or `"simulator"`.
- `recorded_at` (`TEXT NOT NULL`) — ISO-8601 UTC timestamp.

### 3.3 `alerts`
Tracks alert state transitions and active/resolved conditions.

- `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
- `bin_id` (`TEXT NOT NULL REFERENCES bins(bin_id)`)
- `previous_status` (`TEXT`)
- `new_status` (`TEXT NOT NULL`)
- `fill_percentage` (`REAL`)
- `message` (`TEXT`)
- `is_resolved` (`INTEGER DEFAULT 0`)
- `created_at` (`TEXT NOT NULL`)
- `resolved_at` (`TEXT`)

### 3.4 `notifications`
Records every waste collection notification generated from alerts.

- `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
- `alert_id` (`INTEGER REFERENCES alerts(id)`)
- `bin_id` (`TEXT NOT NULL REFERENCES bins(bin_id)`)
- `channel` (`TEXT NOT NULL`) — e.g., `console`, `log`, `email`, `webhook`, `dashboard`.
- `recipient` (`TEXT`)
- `subject` (`TEXT`)
- `body` (`TEXT`)
- `delivery_status` (`TEXT NOT NULL`) — e.g., `SENT`, `LOGGED`, `FAILED`.
- `sent_at` (`TEXT NOT NULL`)

### 3.5 `collection_events`
Logs when a full/near-full bin is emptied (either manually logged or inferred from a sharp fill drop).

- `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
- `bin_id` (`TEXT NOT NULL REFERENCES bins(bin_id)`)
- `fill_before_pct` (`REAL`)
- `fill_after_pct` (`REAL`)
- `collected_by` (`TEXT`)
- `notes` (`TEXT`)
- `collected_at` (`TEXT NOT NULL`)

---

## 4. Planned Indexing Strategy

| Index Name | Table & Columns | Purpose |
| :--- | :--- | :--- |
| `idx_readings_bin_time` | `bin_readings(bin_id, recorded_at DESC)` | Fast per-bin history queries & latest chart windows |
| `idx_readings_time` | `bin_readings(recorded_at DESC)` | System-wide time-range analytics |
| `idx_alerts_bin_status` | `alerts(bin_id, is_resolved, created_at DESC)` | Quick lookup of active/unresolved alerts |
| `idx_notifications_time` | `notifications(sent_at DESC)` | Notification history feed |

---

## 5. Historical Data Logging & Retrieval Patterns

1. **Latest Status:** Read directly from `bins` (or latest row per `bin_id` via `idx_readings_bin_time`).
2. **Time-Window Trend:** `SELECT recorded_at, fill_percentage, distance_cm FROM bin_readings WHERE bin_id = ? AND recorded_at >= ? ORDER BY recorded_at ASC`.
3. **Alert History:** Filter `alerts` by `bin_id`, `new_status`, or `is_resolved`.
4. **Concurrency Note:** Enable SQLite WAL mode (`PRAGMA journal_mode = WAL;`) if both the MQTT subscriber (writer) and dashboard (reader) access the database concurrently.
---

## 6. Phase 8 Version 1 Implementation Schema (Implemented in `storage/`)

> **Status:** **Implemented and tested** in `storage/database.py`, `storage/repositories.py`, `dashboard/data_adapter.py`, and `dashboard/app.py` (`6/6` storage unit tests + `3/3` integration tests passing with temporary DBs; **`148/148` full suite**). Current verified runtime database snapshot (`data/smart_waste.db`, git-ignored): **`303104` bytes**, **`772` telemetry rows**, **`5` notification rows**, `PRAGMA user_version = 1`, `PRAGMA integrity_check = ok`. Uses Python stdlib `sqlite3` (zero new dependencies) at `SQLITE_DB_PATH` (default `data/smart_waste.db`, git-ignored including `-wal`/`-shm` sidecars).

### 6.1 Integration Point

`PipelineDashboardAdapter.sample_once()` persists each `BinSnapshot` and any emitted `NotificationEvent` immediately after Phase 5/7 evaluation, without duplicating calculations or changing existing behavior. Viewing historical records in Streamlit executes read-only queries and **never triggers sensor sampling**.

### 6.2 Tables

#### `telemetry_logs` (append-only; **both valid and invalid readings stored**)
Invalid readings (`UNKNOWN` / outages) are stored with `is_valid = 0` and `NULL` for missing numeric fields so downtime is fully auditable.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` |
| `bin_id` | `TEXT` | `NOT NULL` |
| `device_id` | `TEXT` | `NOT NULL` |
| `source` | `TEXT` | `NOT NULL` (`"virtual_esp32_hcsr04"`) |
| `raw_distance_cm` | `REAL` | Nullable (`NULL` if unavailable; retained for audit, never used for fill %) |
| `filtered_distance_cm` | `REAL` | Nullable (`NULL` if invalid/missing) |
| `bin_depth_cm` | `REAL` | Nullable |
| `fill_percent` | `REAL` | Nullable (`NULL` if invalid/missing) |
| `status` | `TEXT` | `NOT NULL` (`NORMAL` / `WARNING` / `FULL` / `UNKNOWN`) |
| `is_valid` | `INTEGER` | `NOT NULL CHECK (is_valid IN (0, 1))` |
| `reading_timestamp_utc` | `TEXT` | `NOT NULL` (ISO-8601 UTC) |
| `logged_at_utc` | `TEXT` | `NOT NULL` (ISO-8601 UTC) |
| `error_message` | `TEXT` | Nullable |

#### `notification_events` (append-only; **never mutates required events**)
`COLLECTION_RESOLVED` is inserted as a separate row sharing `notification_id`.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `event_id` | `TEXT` | `PRIMARY KEY` (enforces duplicate prevention) |
| `notification_id` | `TEXT` | `NOT NULL` (shared correlation ID) |
| `bin_id` | `TEXT` | `NOT NULL` |
| `notification_type` | `TEXT` | `NOT NULL CHECK (notification_type IN ('COLLECTION_REQUIRED', 'COLLECTION_RESOLVED'))` |
| `message` | `TEXT` | `NOT NULL` |
| `fill_percent` | `REAL` | Nullable |
| `status` | `TEXT` | `NOT NULL` |
| `reading_timestamp_utc` | `TEXT` | `NOT NULL` (ISO-8601 UTC) |
| `generated_at_utc` | `TEXT` | `NOT NULL` (ISO-8601 UTC) |
| `source` | `TEXT` | `NOT NULL` |
| `logged_at_utc` | `TEXT` | `NOT NULL` (ISO-8601 UTC) |

### 6.3 Indexes

- `idx_telemetry_bin_time ON telemetry_logs(bin_id, reading_timestamp_utc DESC)`
- `idx_telemetry_time ON telemetry_logs(reading_timestamp_utc DESC)`
- `idx_telemetry_status_time ON telemetry_logs(status, reading_timestamp_utc DESC)`
- `idx_notif_bin_time ON notification_events(bin_id, generated_at_utc DESC)`
- `idx_notif_corr_id ON notification_events(notification_id)`

### 6.4 Lifecycle, Transactions & Failure Handling

- **Transactions:** Parameterized `?` SQL inside context-managed transactions (`with conn:`) with automatic rollback on error; `PRAGMA journal_mode = WAL;` and `PRAGMA busy_timeout = 5000;`.
- **Duplicate prevention:** `event_id PRIMARY KEY` rejects duplicate event writes cleanly.
- **Failure isolation:** `sqlite3.Error` / `OSError` failures are caught, recorded in `last_error`, and surfaced in the dashboard without crashing simulation or corrupting in-memory `NotificationEngine` state.
- **Multi-bin isolation:** Every row is keyed by `bin_id`; queries filter independently per bin.

### 6.5 Phase 9 Bounded Global Range Queries (Implemented — No Schema Change)

- **Schema version:** Remains `PRAGMA user_version = 1`; **no table or column migrations** were required.
- **Added repository methods (backward-compatible):**
  - `TelemetryRepository.get_by_range(bin_ids=None, start_utc=None, end_utc=None, limit=500)` — parameterized SQL `WHERE ... ORDER BY reading_timestamp_utc ASC, id ASC LIMIT ?`, using `idx_telemetry_time` / `idx_telemetry_bin_time`.
  - `NotificationRepository.get_by_range(bin_ids=None, start_utc=None, end_utc=None, limit=500)` — parameterized SQL `WHERE ... ORDER BY generated_at_utc ASC, rowid ASC LIMIT ?`, using `idx_notif_bin_time` / `idx_notif_corr_id`.
- **Optional future index:** `idx_notif_time ON notification_events(generated_at_utc DESC)` if global notification range scans grow large.
