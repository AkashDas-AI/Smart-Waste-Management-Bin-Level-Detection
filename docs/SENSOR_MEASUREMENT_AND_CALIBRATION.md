# Sensor Measurement and Calibration

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Phase 4 Fill Level Calculation Implemented & Unit-Tested (Phase 4 Task 2) |
| **Last Updated** | 2026-12-29 |

---

## 1. How the HC-SR04 Measures Distance

The HC-SR04 ultrasonic sensor uses **acoustic Time-of-Flight (ToF)** to determine the air-gap distance between the sensor (mounted at the top of the bin) and the top surface of the garbage below.

### Measurement Sequence

1. ESP32 pulls `TRIG` **LOW** for `2 us` to ensure a clean starting state.
2. ESP32 pulls `TRIG` **HIGH** for `10 us` to initiate an ultrasonic burst.
3. The HC-SR04 transmits **8 cycles of 40 kHz** ultrasonic sound waves.
4. Sound travels downward, reflects off the garbage surface, and returns to the receiver transducer.
5. The HC-SR04 sets `ECHO` **HIGH** for the exact duration $t$ (in microseconds) of the round trip.
6. The ESP32 measures this pulse width (`pulseIn(ECHO_PIN, HIGH, timeout)`).

---

## 2. Distance Calculation Formula

The speed of sound in dry air at approximately `20 °C` is roughly **343 m/s**, which equals **0.0343 cm/us**.

Because the sound wave travels **to the garbage surface and back**, the measured time $t$ covers **twice** the distance:

$$d = \frac{t \times v}{2} = \frac{t \times 0.0343}{2} \approx t \times 0.01715\text{ cm}$$

Equivalently, since $1 / 0.01715 \approx 58.31$:

$$d_{\text{cm}} = \frac{t_{\mu\text{s}}}{58.31}$$

### Optional Temperature Compensation

If ambient temperature $T$ (in °C) varies significantly outdoors, speed of sound can be adjusted as:

$$v(T) = 331.3 + 0.606 \times T \quad (\text{m/s})$$

*(Note: Temperature sensor compensation is optional and not required unless a DHT/DS18B20 sensor is added.)*

---

## 3. Fill Percentage Calculation

Two calibrated distances define the bin geometry:

- **$D_{\text{empty}}$** (`EMPTY_DISTANCE_CM`): Distance from sensor to the **bottom of an empty bin**.
- **$D_{\text{full}}$** (`FULL_DISTANCE_CM`): Distance from sensor to the **top surface when the bin is considered 100% full** (accounting for the sensor's minimum blind zone and lid clearance).

The usable measurement depth is:

$$H_{\text{usable}} = D_{\text{empty}} - D_{\text{full}}$$

The raw fill percentage from a measured distance $d$ is:

$$\text{Fill}_{\text{raw}} (\%) = \frac{D_{\text{empty}} - d}{D_{\text{empty}} - D_{\text{full}}} \times 100$$

### Clamping & Edge Cases

Because uneven trash, noise, or objects close to the lid can push raw values outside `[0, 100]`, the final percentage is **clamped**:

$$\text{Fill} (\%) = \min\Big(100.0,\; \max\big(0.0,\; \text{Fill}_{\text{raw}}\big)\Big)$$

| Condition | Example (`D_empty = 100 cm`, `D_full = 10 cm`) | Raw Fill | Clamped Fill | Interpretation |
| :--- | :--- | :--- | :--- | :--- |
| Empty bin | `d = 100 cm` | `0.0%` | `0.0%` | Completely empty |
| Half full | `d = 55 cm` | `50.0%` | `50.0%` | Half capacity |
| Near full | `d = 19 cm` | `90.0%` | `90.0%` | Requires collection soon |
| Full bin | `d = 10 cm` | `100.0%` | `100.0%` | Full capacity |
| Overfilled / close object | `d = 5 cm` | `105.6%` | `100.0%` | Clamped to 100% (watch blind zone) |
| Lid open / timeout | `d > 100 cm` or `t = 0` | `< 0%` or invalid | Flag / `0%` | Reject timeout or clamp cautiously |

---

## 4. Noise Filtering & Stability Strategies

Real garbage surfaces are irregular (plastic bags, bottles, angled items), so single ultrasonic pings can spike. Planned filtering options:

1. **Median Filter (Recommended):** Take $N$ rapid readings (e.g., 5 samples spaced ~50 ms apart), sort them, and select the middle value to reject outlier spikes.
2. **Moving Average Filter:** Smooth recent valid readings over a sliding window to stabilize dashboard gauges.
3. **Timeout / Out-of-Range Rejection:** Discard readings with `duration == 0`, `distance < 2 cm` (sensor blind zone), or `distance > 400 cm` (HC-SR04 rated max range).

---

## 5. Calibration Procedure (For Phase 2 & Phase 3)

1. Mount the HC-SR04 firmly inside the target bin lid in its final operating orientation.
2. Ensure the bin is completely **empty** and record 10–20 stable distance readings; set their average as `EMPTY_DISTANCE_CM`.
3. Place a flat reference surface at the desired **full mark** (leaving safe clearance below the sensor, recommended $\ge 5\text{–}10\text{ cm}$); record readings and set `FULL_DISTANCE_CM`.
4. Test intermediate known heights (e.g., 25%, 50%, 75%) and record actual vs. calculated fill percentage.
5. Measure error percentage and record final calibration values in the table below.

---

## 6. Calibration Record Table (Future Physical Hardware Only)

| Bin ID | Empty Distance (cm) | Full Distance (cm) | Usable Depth (cm) | Measured Error (cm) | Calibrated On | Verified |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `BIN-001` (Future HW) | TBD | TBD | TBD | TBD | Not Applicable (V1 is Virtual) | No |

---

## 7. Version 1 Virtual Sensor Architecture & Specification

> **Mandatory V1 Constraint:** Version 1 is **entirely simulation-based**. No physical ESP32 or HC-SR04 hardware is present, connected, or physically validated. Sections 1–6 above document the acoustic physics and calibration model retained for future physical deployment.

### 7.1 Virtual Device & Sensor Responsibilities

- **Virtual ESP32 Node (`VirtualESP32Node`):** Represents a logical edge device with a unique `device_id` (e.g., `V-ESP32-BIN-001`), manages one or more virtual bin sensors, enforces the sampling interval, and attaches UTC timestamps and source metadata.
- **Virtual HC-SR04 Sensor (`VirtualHCSR04Sensor`):** Produces **raw distance measurements in centimeters (`distance_cm`) only**, modeling configurable bin depth, HC-SR04 range limits, optional Gaussian noise, and explicit validity/error states.
- **Strict Separation of Concerns:** The virtual sensor layer does **not** perform fill-percentage calculation (Phase 4), alert evaluation (Phase 5), MQTT publishing (later phase), SQLite logging (Phase 8), or dashboard rendering (Phase 6/9).

### 7.2 Default Sensor Configuration Parameters & Rationale

| Parameter | Type | Default | Rationale |
| :--- | :--- | :--- | :--- |
| `bin_id` | `str` | `"BIN-001"` | Unique logical bin identifier supporting multi-bin fleets |
| `device_id` | `str` | `"V-ESP32-BIN-001"` | Virtual ESP32 node identity mirroring future hardware naming |
| `source` | `str` | `"virtual_esp32_hcsr04"` | Explicitly distinguishes simulated readings from future `"esp32_hcsr04"` hardware |
| `bin_depth_cm` | `float` | `100.0` | Realistic standard utility bin depth measured by a **top-mounted sensor looking straight down to the bin floor/waste surface**; matches `.env.example` `DEFAULT_EMPTY_DISTANCE_CM` |
| `min_distance_cm` | `float` | `2.0` | HC-SR04 datasheet minimum measurable distance (blind zone) |
| `max_distance_cm` | `float` | `400.0` | HC-SR04 datasheet maximum rated range |
| `sampling_interval_s` | `float` | `5.0` | Matches `.env.example` `SIMULATOR_INTERVAL_SECONDS`. **Currently stored as validated configuration metadata only** — not enforced by sleeps/threads inside `read_distance()` so unit tests remain deterministic; periodic scheduling belongs to a future runner/publisher loop |
| `noise_enabled` | `bool` | `True` | Enables optional realistic jitter modeling irregular waste surfaces |
| `noise_std_dev_cm` | `float` | `0.5` | Small Gaussian noise representative of typical ultrasonic surface variation |
| `invalid_reading_probability` | `float` | `0.0` | Clean baseline by default; configurable (`> 0.0`) for fault-injection scenarios |
| `seed` | `int \| None` | `None` | Optional PRNG seed enabling repeatable, deterministic automated tests |

### 7.3 Python Software Interfaces (Implemented in `simulator/virtual_sensor.py`)

> **Design Refinement Note:** `DistanceReading.timestamp_utc` is implemented as a timezone-aware UTC `datetime` object (instead of a raw string) to guarantee strict UTC validation at construction time; downstream serializers (MQTT/SQLite) can format it as ISO-8601 when needed.

```python
class SensorStatus(Enum):
    OK = "OK"
    OUT_OF_RANGE = "OUT_OF_RANGE"
    TIMEOUT = "TIMEOUT"
    SENSOR_UNAVAILABLE = "SENSOR_UNAVAILABLE"
    HARDWARE_ERROR = "HARDWARE_ERROR"

@dataclass(frozen=True)
class VirtualSensorConfig:
    bin_id: str = "BIN-001"
    device_id: str = "V-ESP32-BIN-001"
    bin_depth_cm: float = 100.0
    min_distance_cm: float = 2.0
    max_distance_cm: float = 400.0
    sampling_interval_s: float = 5.0
    noise_enabled: bool = True
    noise_std_dev_cm: float = 0.5
    invalid_reading_probability: float = 0.0
    seed: int | None = None

@dataclass(frozen=True)
class DistanceReading:
    bin_id: str
    device_id: str
    source: str                      # "virtual_esp32_hcsr04" (future HW: "esp32_hcsr04")
    timestamp_utc: datetime          # Timezone-aware UTC datetime object
    distance_cm: float | None        # None when reading fails / unavailable
    is_valid: bool
    status: SensorStatus
    error_message: str | None = None

class DistanceSensor(Protocol):
    def read_distance(self) -> DistanceReading: ...
```

Downstream modules depend only on `DistanceSensor` and `DistanceReading`, allowing a future physical ESP32/HC-SR04 adapter to replace `VirtualHCSR04Sensor` without modifying downstream code.

### 7.4 Planned Simulation Scenarios (Not Physical Test Results)

> **Geometry Assumption:** All distances assume a **top-mounted sensor measuring downward to the waste surface** (larger distance = emptier bin; smaller distance = fuller bin). A **full-bin reading of approximately `10.0 cm`** is a **valid** measurement inside the proposed **`2.0–400.0 cm`** HC-SR04 range (safely above the `2.0 cm` blind zone).

| Scenario | Expected Virtual Distance Behavior | `is_valid` | `status` |
| :--- | :--- | :--- | :--- |
| **Empty bin** | Near `bin_depth_cm` (e.g., `~100.0 cm`) from top-mounted sensor to bin floor | `True` | `OK` |
| **Partially filled bin** | Mid-range distance (e.g., `~50.0–65.0 cm`) | `True` | `OK` |
| **Nearly full bin** | Small clearance above full mark (e.g., `~18.0–25.0 cm`) | `True` | `OK` |
| **Full bin** | Near full clearance (e.g., `~10.0 cm`; valid within `2.0–400.0 cm`) | `True` | `OK` |
| **Changing waste level** | Gradual decrease simulating accumulation + step increase simulating emptying | `True` | `OK` |
| **Measurement noise** | Small Gaussian spread (`±noise_std_dev_cm`) around target distance | `True` | `OK` |
| **Out-of-range reading** | Reading `< min_distance_cm` (`2.0 cm`) or `> max_distance_cm` (`400.0 cm`) | `False` | `OUT_OF_RANGE` |
| **Echo timeout** | Sensor triggered, but no echo returned before timeout window (`distance_cm = None`) | `False` | `TIMEOUT` |
| **Sensor unavailable** | Virtual sensor disabled, disconnected, or not initialized (`distance_cm = None`) | `False` | `SENSOR_UNAVAILABLE` |
| **Hardware error** | Simulated internal device/read fault distinct from timeout or availability (`distance_cm = None`) | `False` | `HARDWARE_ERROR` |

---

## 8. Phase 3 Distance Measurement Pipeline (Implemented in `backend/`)

> **Scope Boundary:** Phase 3 covers **distance acquisition, validation, per-bin median filtering, validated output, and controlled periodic execution only**. Fill-percentage calculation (Phase 4), alert thresholds (Phase 5), MQTT, SQLite, dashboard, and notifications are intentionally excluded.

### 8.1 Pipeline Stages & Responsibilities

```mermaid
flowchart LR
    ACQ["1. Acquisition (VirtualESP32Node / DistanceSensor)"] --> VAL["2. Validation (DistanceValidator)"]
    VAL -->|"Valid (OK)"| FIL["3. Per-Bin Median Filter (MedianDistanceFilter)"]
    VAL -->|"Invalid / Fault"| INV["Preserve raw, status, error; filtered = None"]
    FIL --> OUT["4. MeasuredDistance (raw + filtered cm)"]
    INV --> OUT
    RUN["5. MeasurementRunner (sampling_interval_s)"] --> ACQ
```

| Stage | Component (Planned) | Responsibility |
| :--- | :--- | :--- |
| **Acquisition** | `DistanceSensor` / `VirtualESP32Node` | Reuse Phase 2 interfaces synchronously (`read_distance()` / `read_all()`) |
| **Validation** | `DistanceValidator` | Verify finite numeric distance, range bounds (`min_distance_cm..max_distance_cm`), UTC timestamp, and `is_valid`/`status` consistency |
| **Filtering** | `MedianDistanceFilter` | Reject isolated spikes using an independent sliding window per `bin_id` |
| **Output** | `MeasuredDistance` | Immutable record exposing both `raw_distance_cm` and `filtered_distance_cm` plus filter metadata |
| **Periodic Runner** | `MeasurementRunner` | Execute deterministic multi-bin cycles using `sampling_interval_s`, isolate per-bin errors, and support graceful stop |

### 8.2 Median Filtering Strategy & Rationale

- **Algorithm Choice:** Configurable **median filter** (preferred over moving average because it rejects single-reading ultrasonic spikes without distorting step changes).
- **Window Size:** Default `window_size = 5` (odd integer `>= 1`; `window_size = 1` passes valid readings through unchanged).
- **Startup Behavior:** Before the window fills (`1 <= k < window_size`), computes the median over the `k` valid samples collected so far; reports `filter_sample_count = k`.
- **Invalid Readings:** **Excluded** from the sliding window so faults/timeouts never pollute filter state. Invalid readings pass through with `filtered_distance_cm = None`, `is_valid = False`, and original `raw_distance_cm` / `status` / `error_message` preserved.
- **Sudden Legitimate Changes:** Tested with `window_size = 5` stepping from five `10.0 cm` readings to `98.0 cm` (`[10.0, 10.0, 98.0, 98.0, 98.0]` when the buffer contains purely `10.0 cm` values; adaptation speed depends on prior history contents). Explicit `reset(bin_id)` / `reset_all()` methods clear state when needed.
- **Per-Bin Isolation:** Independent `collections.deque(maxlen=window_size)` keyed by `bin_id`.
- **Raw Value Access:** `raw_distance_cm` is always retained alongside `filtered_distance_cm`.

### 8.3 Periodic Runner Design (`MeasurementRunner`)

- **Execution Model:** Synchronous, single-threaded loop (no background threads or `asyncio` overhead; sensor models remain completely non-blocking).
- **Sampling Interval:** Reads `sampling_interval_s` (validated `> 0`, default `5.0 s`) and invokes an injectable `sleep_fn` (default `time.sleep`) so unit tests run instantaneously.
- **Multi-Bin Order:** Deterministic order matching `node.registered_bins`.
- **Error Isolation:** An exception or invalid reading from one bin is captured as an invalid `MeasuredDistance` (`is_valid = False`, descriptive `error_message`) without interrupting remaining bins.
- **Start / Stop / Graceful Shutdown:** Supports `run_once()`, `run(max_cycles=...)`, and `stop()` flag (plus clean `KeyboardInterrupt` handling for interactive CLI use).
- **Timestamps:** Preserves each sensor reading's timezone-aware UTC `timestamp_utc`.

### 8.4 Output Interface (`MeasuredDistance` — Blueprint)

```python
@dataclass(frozen=True)
class MeasuredDistance:
    bin_id: str
    device_id: str
    source: str
    timestamp_utc: datetime          # Timezone-aware UTC
    raw_distance_cm: float | None
    filtered_distance_cm: float | None
    is_valid: bool
    status: SensorStatus
    filter_name: str                 # "median" (or "none")
    filter_window_size: int
    filter_sample_count: int
    error_message: str | None = None
```

No fill-percentage or bin-status threshold fields exist on `MeasuredDistance`.

---

## 9. Phase 4 Fill Level Calculation (Implemented in `backend/fill_level_calculator.py`)

> **Scope Boundary:** Phase 4 converts validated, filtered Phase 3 `MeasuredDistance` outputs into `FillLevelResult` percentages (`0.0–100.0`). Status classification (`NORMAL`/`WARNING`/`FULL`), alerts, notifications, MQTT, SQLite, dashboard, and physical hardware remain strictly outside Phase 4.

### 9.1 Formula & Assumptions

Version 1 uses the single-depth formula:

$$\text{fill\_percent} = \min\!\left(100.0,\; \max\!\left(0.0,\; \frac{\text{bin\_depth\_cm} - \text{distance\_cm}}{\text{bin\_depth\_cm}} \times 100.0\right)\right)$$

- **Input Distance:** Uses `MeasuredDistance.filtered_distance_cm` **only** — never `raw_distance_cm`.
- **Sensor Geometry:** Assumes a top-mounted sensor looking downward to the waste surface.
- **Note vs. Section 3:** Section 3 documents the general two-point calibration (`EMPTY_DISTANCE_CM`, `FULL_DISTANCE_CM`) retained for future physical deployment; Phase 4 Version 1 uses `bin_depth_cm` directly per bin.

### 9.2 Output Data Model (`FillLevelResult` — Blueprint)

```python
@dataclass(frozen=True)
class FillLevelResult:
    bin_id: str
    device_id: str
    source: str
    timestamp_utc: datetime          # Preserved from MeasuredDistance (timezone-aware UTC)
    distance_cm: float | None        # Preserved filtered_distance_cm used in calculation
    bin_depth_cm: float | None       # Configured per-bin depth (None if unknown/missing)
    fill_percent: float | None       # Unrounded float in [0.0, 100.0], or None if invalid
    is_valid: bool
    error_message: str | None = None
```

Metadata (`bin_id`, `device_id`, `source`, `timestamp_utc`) is preserved verbatim from `MeasuredDistance`.

### 9.3 Validation & Edge-Case Decisions

| Condition | Expected `FillLevelResult` Behavior | Rationale |
| :--- | :--- | :--- |
| Invalid `MeasuredDistance` (`is_valid=False` / `status != OK`) | `is_valid=False`, `fill_percent=None`, preserve `error_message` | Never generate a fill % from an invalid sensor reading |
| Missing `filtered_distance_cm` (`None`) | `is_valid=False`, `fill_percent=None` | No filtered measurement available |
| Non-finite `distance_cm` (`NaN` / `inf`) | `is_valid=False`, `fill_percent=None` | Guard against malformed input |
| Zero, negative, or non-finite `bin_depth_cm` | Recorded in `invalid_bin_configs` per bin; calculation returns `is_valid=False`, `bin_depth_cm=None`, `fill_percent=None` | Isolates invalid bin configuration so correctly configured sibling bins continue operating |
| Valid `distance_cm > bin_depth_cm` | **`is_valid=True`, `fill_percent=0.0` (clamped)** | Sensor validity and bin geometry are separate; reading above depth (e.g., slight angle/lid open) is clamped to `0%`, not turned into a sensor fault |
| Distance below sensor valid min (`< 2.0 cm`) | Rejected upstream by Phase 3 `DistanceValidator` (`OUT_OF_RANGE`, `is_valid=False`) | Already prevented from producing a valid fill % |
| Different bin depths across multiple bins | Independent per-bin `bin_depths_cm: dict[str, float]` | Supports heterogeneous bin fleets cleanly |
| Missing / unknown `bin_id` configuration | `is_valid=False`, `bin_depth_cm=None`, `fill_percent=None`, explicit error | Avoid silent fallback to an incorrect depth |

### 9.4 Numerical Precision Policy

- **Internal Precision:** Full IEEE-754 double-precision `float` (no premature rounding).
- **Display Rounding:** Round only at presentation/reporting boundaries (e.g., `1` decimal place).
- **Test Tolerance:** Use `assertAlmostEqual(..., places=6)` or `math.isclose(..., rel_tol=1e-9, abs_tol=1e-6)`.
