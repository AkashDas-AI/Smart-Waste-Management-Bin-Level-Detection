# Sensor Measurement and Calibration

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Blueprint (Pre-Execution) |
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

## 6. Calibration Record Table

| Bin ID | Empty Distance (cm) | Full Distance (cm) | Usable Depth (cm) | Measured Error (cm) | Calibrated On | Verified |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `BIN-001` (Planned) | TBD | TBD | TBD | TBD | Pending | No |
