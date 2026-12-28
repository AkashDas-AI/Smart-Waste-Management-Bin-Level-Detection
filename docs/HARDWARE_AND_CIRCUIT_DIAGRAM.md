# Hardware and Circuit Diagram

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Proposed Hardware Design — Not Physically Tested in Version 1 |
| **Last Updated** | 2026-12-29 |

---

## 1. Hardware Bill of Materials (Planned)

| Component | Model / Spec | Quantity | Purpose |
| :--- | :--- | :--- | :--- |
| Microcontroller | ESP32 DevKit V1 (30/38 pin, 3.3V logic) | 1 | Sensor control, Wi-Fi connectivity, MQTT publishing |
| Ultrasonic Sensor | HC-SR04 (5V operating voltage) | 1 | Non-contact distance measurement to waste surface |
| Resistor (R1) | 1 kΩ (1/4W) | 1 | Upper resistor in voltage divider for ECHO line |
| Resistor (R2) | 2 kΩ (1/4W) | 1 | Lower resistor in voltage divider for ECHO line |
| Power Supply | 5V USB / Regulated 5V adapter | 1 | Powers ESP32 (via VIN/USB) and HC-SR04 (VCC) |
| Prototyping | Breadboard + jumper wires | 1 set | Bench assembly and testing |
| Optional Indicators | Status LEDs (Green/Yellow/Red) + resistors, or buzzer | Optional | Local visual/audio bin status indication |

> **Important Electrical Safety Note:** The HC-SR04 outputs a **5V** signal on its `ECHO` pin, whereas ESP32 GPIO pins are **3.3V logic** and are not officially 5V-tolerant. A voltage divider on the `ECHO` line is **required** before connecting `ECHO` to the ESP32.

---

## 2. Pin-to-Pin Connection Table

| HC-SR04 Pin | Connected To | Wire / Intermediate Circuit | Notes |
| :--- | :--- | :--- | :--- |
| `VCC` | ESP32 `VIN` (5V) | Direct | Powers ultrasonic module at 5V (when ESP32 is USB-powered) |
| `GND` | ESP32 `GND` | Direct (common ground) | Must share ground with ESP32 and voltage divider |
| `TRIG` | ESP32 `GPIO 5` (proposed) | Direct | 3.3V output from ESP32 triggers HC-SR04 reliably |
| `ECHO` | ESP32 `GPIO 18` (proposed) | Via voltage divider (`R1 = 1 kΩ`, `R2 = 2 kΩ`) | Steps 5V ECHO pulse down to ~3.33V |

*GPIO assignments (`GPIO 5` for `TRIG`, `GPIO 18` for `ECHO`) are proposed defaults and will be confirmed/finalized in Phase 2 when firmware is written.*

---

## 3. Voltage Divider Calculation (ECHO Protection)

Using resistors $R_1 = 1\text{ k}\Omega$ (connected from `ECHO` to the junction node) and $R_2 = 2\text{ k}\Omega$ (connected from the junction node to `GND`):

$$V_{\text{out}} = V_{\text{in}} \times \frac{R_2}{R_1 + R_2} = 5.0\text{ V} \times \frac{2000}{1000 + 2000} \approx 3.33\text{ V}$$

This safely drops the 5V ECHO pulse into the ESP32's 3.3V logic high region without damaging the GPIO pin.

---

## 4. Circuit Diagram

### 4.1 Schematic Diagram (ASCII)

```text
                +---------------------------+
                |      ESP32 DevKit V1      |
                |                           |
   5V USB ----->| VIN (5V)                  |
   Common GND --| GND                       |
                |                    GPIO 5 |-----> TRIG (HC-SR04)
                |                   GPIO 18 |<--+
                +---------------------------+   |
                                                |
                +---------------------------+   |
                |         HC-SR04           |   |
                |                           |   |
   From VIN --->| VCC                       |   |
   To GND ----->| GND                       |   |
   From GPIO5 ->| TRIG                      |   |
                | ECHO |---[ R1: 1 kΩ ]---------+
                +---------------------------+   |
                                                |
                                          [ R2: 2 kΩ ]
                                                |
                                               GND
```

### 4.2 Block Connection Diagram (Mermaid)

```mermaid
flowchart LR
    PWR["5V Power Supply / USB"] --> ESP["ESP32 DevKit V1"]
    PWR --> VCC["HC-SR04 VCC (5V)"]
    ESP -- "GPIO 5 (3.3V Trigger Pulse)" --> TRIG["HC-SR04 TRIG"]
    ECHO["HC-SR04 ECHO (5V Pulse)"] --> R1["R1: 1 kΩ"]
    R1 --> NODE["Divider Node (~3.33V)"]
    NODE --> R2["R2: 2 kΩ"]
    R2 --> GND["Common GND"]
    NODE --> ESP_ECHO["ESP32 GPIO 18 (ECHO Input)"]
    ESP --- GND
    HC_GND["HC-SR04 GND"] --- GND
```

---

## 5. Mounting & Enclosure Considerations

1. **Sensor Orientation:** Mount the HC-SR04 horizontally on the underside center of the bin lid pointing straight down toward the waste surface.
2. **Minimum Dead Zone:** HC-SR04 cannot measure reliably below ~2–3 cm. Ensure the `FULL` threshold leaves at least a small physical clearance below the transducer face.
3. **Moisture & Dust Protection:** Waste bins are humid and dusty environments. Consider sealing the sensor housing around the transducers (without blocking the acoustic mesh).
4. **Wide Cone Angle:** Ultrasonic waves spread (~15° effective cone). Avoid mounting too close to bin sidewalls to prevent false side-wall reflections.
5. **Lid Open Events:** Opening the bin lid causes sudden invalid or sky-high distance readings; firmware/backend filtering or optional lid-switch detection can reduce false readings.

---

## 6. Hardware Configuration Log

| Parameter | Planned Value | Verified Value | Phase Verified |
| :--- | :--- | :--- | :--- |
| ESP32 Board Variant | ESP32 DevKit V1 | Pending | Phase 2 |
| `TRIG_PIN` | `GPIO 5` | Pending | Phase 2 |
| `ECHO_PIN` | `GPIO 18` | Pending | Phase 2 |
| Logic Divider `R1 / R2` | `1 kΩ / 2 kΩ` | Pending | Phase 2 |
| Supply Voltage (`VCC`) | `5.0 V` | Pending | Phase 2 |
| Sampling Interval | TBD (e.g., 5–30 seconds) | Pending | Phase 2 / 5 |
