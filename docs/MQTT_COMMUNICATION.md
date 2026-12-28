# MQTT Communication

| Field | Details |
| :--- | :--- |
| **Project** | Smart Waste Management & Bin Level Detection System |
| **Author** | Akash Das |
| **Document Status** | Blueprint (Pre-Execution) |
| **Last Updated** | 2026-12-29 |

---

## 1. Role of MQTT in the System

**MQTT (Message Queuing Telemetry Transport)** serves as the lightweight publish/subscribe messaging backbone between field devices (ESP32 or Python simulator) and the backend ingestion service.

- **Publishers:** ESP32 microcontroller node(s) and Python telemetry simulator.
- **Broker:** Central message router (planned: local **Eclipse Mosquitto** or configurable MQTT broker).
- **Subscriber:** Python backend service listening to bin telemetry and status topics.

---

## 2. Planned Broker Configuration

| Parameter | Planned Default | Notes |
| :--- | :--- | :--- |
| Broker Host | `localhost` (or LAN IP for ESP32) | ESP32 must use the broker machine's LAN IP, not `localhost` |
| Port | `1883` (unencrypted dev) | TLS (`8883`) optional for production deployments |
| Protocol | MQTT v3.1.1 | Broad compatibility with ESP32 `PubSubClient` and `paho-mqtt` |
| Authentication | Configurable (username/password) | Optional in local sandbox; recommended beyond localhost |
| Keep-Alive | `60` seconds | Used by broker to detect dropped connections |

---

## 3. Topic Hierarchy Design

All topics follow a structured, hierarchical naming convention:

| Topic Pattern | Direction | Purpose | QoS (Planned) | Retain (Planned) |
| :--- | :--- | :--- | :--- | :--- |
| `waste/bins/{bin_id}/telemetry` | Edge → Broker → Backend | Periodic distance & fill-level JSON readings | `1` (At least once) | `false` |
| `waste/bins/{bin_id}/status` | Edge → Broker → Backend | Device online/offline heartbeat (`LWT`) | `1` | `true` |
| `waste/bins/{bin_id}/alert` | Backend → Broker (optional) | Published alert transitions for downstream listeners | `1` | `false` |
| `waste/bins/{bin_id}/command` | Backend → Edge (optional) | Future remote commands (interval change, force read) | `1` | `false` |

Backend subscribes using the wildcard topic:

```text
waste/bins/+/telemetry
waste/bins/+/status
```

---

## 4. Telemetry JSON Payload Schema

Both the **ESP32** and the **Python simulator** must publish the same JSON structure to ensure seamless interoperability:

```json
{
  "bin_id": "BIN-001",
  "distance_cm": 34.5,
  "fill_percentage": 72.8,
  "status": "WARNING",
  "source": "simulator",
  "timestamp": "2026-12-29T00:00:00Z"
}
```

### Field Definitions

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `bin_id` | `string` | Yes | Unique bin identifier matching `{bin_id}` in the topic |
| `distance_cm` | `float` | Yes | Measured distance from sensor to waste surface in centimeters |
| `fill_percentage` | `float` | Yes | Calculated fill percentage (`0.0` to `100.0`) |
| `status` | `string` | Optional | Edge-side hint (`NORMAL`, `WARNING`, `FULL`); backend remains authoritative |
| `source` | `string` | Optional | Origin identifier (`"esp32"` or `"simulator"`) |
| `timestamp` | `string` (ISO-8601 UTC) | Optional | Reading timestamp; backend assigns current UTC time if omitted |

---

## 5. Last Will & Testament (LWT) / Device Health

To detect silent power loss or Wi-Fi disconnection on a bin node:

- On connect, each publisher registers an **LWT message** on `waste/bins/{bin_id}/status` with payload `{"bin_id": "BIN-001", "online": false}` and `retain = true`.
- Immediately after connecting, the publisher sends `{"bin_id": "BIN-001", "online": true}` with `retain = true`.
- If the broker stops receiving pings past the keep-alive grace period, it automatically publishes the offline LWT payload to subscribers.

---

## 6. ESP32 vs. Python Simulator Communication Comparison

| Aspect | ESP32 Node | Python Simulator |
| :--- | :--- | :--- |
| Network | Wi-Fi (2.4 GHz) | Localhost / OS network stack |
| Planned Client Library | `PubSubClient` + `ArduinoJson` (or equivalent) | `paho-mqtt` |
| Reading Source | Physical HC-SR04 ultrasonic sensor | Synthetic generator (gradual fill + collection resets) |
| Publish Target | Same broker & topic hierarchy | Same broker & topic hierarchy |
| Payload Format | Identical JSON contract | Identical JSON contract |

---

## 7. Reconnection Strategy (Planned)

1. If Wi-Fi drops (ESP32), attempt reconnect with bounded backoff before retrying MQTT.
2. If MQTT broker connection drops, retry connection periodically without blocking sensor health checks indefinitely.
3. On successful reconnect, re-subscribe (for backend subscriber) and re-publish `online: true` status (for publishers).
