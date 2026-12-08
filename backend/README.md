# Elderly Health Monitor - Backend

English | [繁體中文](README.zh-TW.md)

## M1: Backend Prototype

### Features

- Flask HTTP server
- MQTT client using paho-mqtt
- SQLite database
- Vitals and heartbeat message processing
- Server-side last_seen tracking in UTC
- JSON payload validation
- Device ID consistency validation
- Parameterized SQL queries
- Automatic MQTT reconnection

### Requirements

- Python 3.12 (development version)
- Mosquitto MQTT Broker
- Flask
- paho-mqtt

### Installation

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Linux / macOS:

```bash
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

### Run

Start the MQTT broker, then run:

```bash
python app.py
```

The Flask server runs at:

http://127.0.0.1:5000

### Configuration

| Environment variable | Default |
|---|---|
| MQTT_HOST | 127.0.0.1 |
| MQTT_PORT | 1883 |

Port 1883 is for local development only.
TLS will be implemented in M2.

### MQTT Topics

- elder/+/vitals
- elder/+/heartbeat

Vitals payload example:

```json
{
    "device_id": "device01",
    "timestamp": "2026-12-08T20:00:00+08:00",
    "heart_rate": 80,
    "fall": false,
    "motion": true
}
```

Heartbeat payload example:

```json
{
    "device_id": "device01"
}
```

### Database

The SQLite database is automatically initialized
when the backend starts.

Tables:

- devices: device_id and last_seen
- vitals: device health records

The last_seen field uses server-side UTC time,
not the device-provided timestamp.

### API

| Method | Endpoint | Description |
|---|---|---|
| GET | / | Backend service status |
| GET | /api/health | Health check |

### M1 Test Results

- [x] Flask server startup
- [x] MQTT connection and subscription
- [x] Vitals storage
- [x] Heartbeat processing
- [x] Server-side last_seen update
- [x] Missing field rejection
- [x] Device ID mismatch rejection
- [x] Invalid JSON rejection
- [x] Invalid heart rate rejection

### Upcoming Milestones

M2:

- MQTT TLS client authentication
- Login and bcrypt
- Dashboard API
- Alert recipient API

M3:

- Login lockout
- Role-based access control (RBAC)
- Family permission management
- Access logging
