# Smart Waste Management & Bin Level Detection System

**Project Author:** Akash Das  
**Current Phase:** Phase 1 — Environment Setup (In Progress)  
**Repository Mode:** Local Development Only (GitHub Upload scheduled in Phase 10)

---

## Overview

The **Smart Waste Management & Bin Level Detection System** is a modular IoT project designed to measure garbage bin fill levels using an **ESP32** microcontroller paired with an **HC-SR04** ultrasonic sensor (or an interchangeable Python telemetry simulator), transmit readings over **MQTT**, persist historical data in **SQLite**, evaluate threshold-based alerts (`NORMAL`, `WARNING`, `FULL`), trigger waste collection notifications, and visualize real-time and historical insights in a **Streamlit** dashboard.

## Objectives

- Measure air-gap distance between the bin lid sensor and garbage surface reliably.
- Convert distance readings into calibrated fill percentages (`0%–100%`).
- Support both physical ESP32 hardware and a Python simulator using the same MQTT JSON contract.
- Detect `NORMAL`, `WARNING`, and `FULL` conditions with hysteresis and avoid duplicate alert spam.
- Store historical readings, alerts, and collection events in SQLite for analytics and visualization.
- Provide a clean real-time monitoring dashboard.

## Planned Technology Stack

- **Hardware / Edge:** ESP32 DevKit V1, HC-SR04 Ultrasonic Sensor (with voltage divider on `ECHO`)
- **Communication:** MQTT v3.1.1 (Eclipse Mosquitto broker, `paho-mqtt`)
- **Backend & Simulator:** Python 3.11
- **Database:** SQLite 3
- **Dashboard & Analytics:** Streamlit, Pandas
- **Version Control:** Local Git (`main` branch; remote upload reserved for Phase 10)

## Project Structure

```text
Smart Waste Management & Bin Level Detection System/
├── firmware/
│   └── esp32_smart_bin/      # ESP32 Arduino firmware (Phase 2+)
├── simulator/                # Python virtual bin telemetry simulator
├── backend/                  # MQTT ingestion, processing, alert & DB logic
├── dashboard/                # Streamlit monitoring dashboard
├── mosquitto/
│   └── config/               # Local MQTT broker configuration
├── tests/                    # Automated tests
├── data/                     # Local SQLite database and app data
├── outputs/                  # Generated exports and outputs
├── images/                   # Screenshots and visual assets
├── circuit_diagram/          # Wiring and circuit diagram assets
├── reports/                  # Final project reports
├── docs/                     # Complete technical documentation
├── .venv/                    # Isolated Python virtual environment (git-ignored)
├── .env.example              # Environment variable template (placeholders only)
├── .gitignore                # Git exclusion rules
├── requirements.txt          # Python dependency manifest
├── docker-compose.yml        # Local Mosquitto broker definition
└── README.md                 # Project overview and setup guide
```

## Python Virtual Environment Setup

### 1. Create the virtual environment

```powershell
python -m venv .venv
```

### 2. Activate the virtual environment

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\Activate.ps1
```

**Windows (Command Prompt):**

```cmd
.venv\Scripts\activate.bat
```

**Linux / macOS:**

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 4. Verify environment

```powershell
python --version
python -m pip --version
python -m pip check
```

## Ten-Phase Development Roadmap

| Phase | Focus Area | Status |
| :--- | :--- | :--- |
| Phase 1 | Environment Setup | In Progress |
| Phase 2 | Sensor Setup | Not Started |
| Phase 3 | Distance Measurement | Not Started |
| Phase 4 | Fill Level Calculation | Not Started |
| Phase 5 | Alert Logic | Not Started |
| Phase 6 | Dashboard Integration | Not Started |
| Phase 7 | Waste Collection Notification | Not Started |
| Phase 8 | Data Logging | Not Started |
| Phase 9 | Visualization | Not Started |
| Phase 10 | GitHub Upload | Not Started |

## Documentation

All detailed technical documentation is maintained exclusively inside [`docs/`](docs/DOCUMENTATION_INDEX.md).

## License

Pending selection by project author **Akash Das**.
