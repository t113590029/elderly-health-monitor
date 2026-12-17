
# Elderly Health Monitor - Backend

English | [繁體中文](README.zh-TW.md)

## Overview

The backend provides MQTT-based health monitoring, SQLite data storage, user authentication, role-based access control, dashboard APIs, access logging, and secure Telegram account binding for the Elderly Health Monitor system.

## Implemented Features

### M1: Backend Prototype

- Flask HTTP server
- MQTT client using paho-mqtt
- SQLite database
- Vitals and heartbeat message processing
- Server-side last_seen tracking in UTC
- JSON payload validation
- Device ID consistency validation
- Parameterized SQL queries
- Automatic MQTT reconnection

### M2: Security and API Development

- MQTT mutual TLS (mTLS) client configuration
- CA certificate and client certificate loading
- TLS server identity verification
- Device ID format and length validation
- MQTT message exception handling
- bcrypt password hashing and verification
- Session-based user authentication
- Shared authentication decorator
- Authenticated dashboard APIs
- Token-protected alert recipient API
- SQLite schema migration

### M3: Security Enhancements

- Account lockout after five consecutive failed login attempts
- Automatic account unlock after 15 minutes
- Server-side session expiration and revocation
- 30-minute session lifetime
- Login timing-based user enumeration mitigation
- Minimum password length validation
- Role-based access control (RBAC)
- Device-level authorization
- Family permission management
- Device-specific alert recipient filtering
- Automatic API access logging
- Secure Telegram account binding
- Single-use binding codes with five-minute expiration
- Account and device provisioning CLI

## Requirements

- Python 3.12
- Mosquitto MQTT Broker
- Flask
- paho-mqtt
- bcrypt
- SQLite (included with Python)

## Installation

Run the following commands from the backend directory.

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

## Configuration

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| MQTT_HOST | 127.0.0.1 | MQTT broker hostname |
| MQTT_PORT | 8883 | MQTT broker port |
| FLASK_SECRET_KEY | Required | Session signing key |
| FLASK_COOKIE_SECURE | 1 | Require HTTPS for session cookies |
| ALERT_API_TOKEN | Not configured | Alert recipient service token |
| TELEGRAM_BIND_API_TOKEN | Not configured | Telegram binding service token |

Generate a secret key for local development:

```powershell
$env:FLASK_SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
```

For local HTTP testing only:

```powershell
$env:FLASK_COOKIE_SECURE = "0"
```

Generate independent service tokens:

```powershell
$env:ALERT_API_TOKEN = python -c "import secrets; print(secrets.token_hex(32))"

$env:TELEGRAM_BIND_API_TOKEN = python -c "import secrets; print(secrets.token_hex(32))"
```

The two service tokens must be different. Share them securely with the corresponding service administrator.

Secret keys and service tokens must not be committed to Git.

### MQTT Mutual TLS

The backend uses port 8883 by default.

Required certificate files:

```text
certs/
├── ca.crt
├── backend.crt
└── backend.key
```

Certificate paths are resolved relative to the project directory.

The backend verifies the broker certificate and hostname and presents its client certificate for mutual TLS authentication.

Port 1883 remains available for transitional local development only:

```powershell
$env:MQTT_PORT = "1883"
```

There is no automatic fallback from TLS to unencrypted MQTT.

Private keys must never be committed to Git.

The transitional port must be disabled in the final deployment after successful mTLS integration.

## Run

Configure the required environment variables and start the MQTT broker.

From the backend directory:

```bash
python app.py
```

The local Flask server runs at:

```text
http://127.0.0.1:5000
```

The Flask development server is intended for local testing only.

Production deployment must use HTTPS, an appropriate WSGI server, and suitable access controls.

## MQTT Topics

- `elder/+/vitals`
- `elder/+/heartbeat`

### Vitals Payload

```json
{
    "device_id": "device01",
    "timestamp": "2026-12-08T20:00:00+08:00",
    "heart_rate": 80,
    "fall": false,
    "motion": true
}
```

### Heartbeat Payload

```json
{
    "device_id": "device01"
}
```

Device IDs must contain 1-32 characters using letters, digits, underscores, or hyphens.

The device ID in the payload must match the MQTT topic.

Retained messages received with the retain flag set are ignored.

## Database

The SQLite database is automatically initialized when the backend starts.

### Tables

| Table | Description |
|---|---|
| devices | Device IDs and last_seen timestamps |
| vitals | Device health records |
| users | User accounts and authentication information |
| sessions | Server-side session records |
| device_permissions | User-to-device permission mappings |
| access_logs | API access and security event records |
| telegram_bind_codes | Single-use Telegram binding code hashes |

### Users Table

| Column | Type | Description |
|---|---|---|
| id | INTEGER | Primary key |
| username | TEXT | Unique username |
| password_hash | TEXT | bcrypt password hash |
| role | TEXT | User role |
| created_at | TEXT | Account creation time in UTC |
| telegram_chat_id | TEXT | Optional Telegram chat ID |
| telegram_verified_at | TEXT | Telegram binding verification time |
| failed_attempts | INTEGER | Consecutive failed login attempts |
| locked_until | TEXT | Account lockout expiration time |

Existing databases are migrated automatically during initialization.

The last_seen and received_at fields use server-side UTC time, not the device-provided timestamp.

Passwords are stored as bcrypt hashes rather than plaintext.

## Authentication and Session Security

### Password Policy

- Minimum password length: 8 characters for newly created passwords
- Maximum bcrypt input length: 72 UTF-8 bytes
- bcrypt cost factor: 12
- Unicode passwords are supported within the byte limit

Existing short passwords remain compatible with password verification and should be replaced before deployment.

### Account Lockout

Accounts are temporarily locked after five consecutive failed login attempts.

- Lockout duration: 15 minutes
- Successful authentication resets the failed attempt counter
- Expired lockouts allow authentication again
- Attempts during an active lockout do not extend its duration

Authentication failures return a generic error message.

### Login Timing Protection

Unknown usernames and locked accounts also perform bcrypt verification against a dummy password hash.

This reduces timing differences between authentication failure paths but does not guarantee identical response times.

### Session Management

Sessions are stored in SQLite and identified by randomly generated session IDs.

- Fixed session lifetime: 30 minutes
- Session validity is checked on protected API requests
- Expired and revoked sessions are rejected
- Logout removes the server-side session record
- Successful reauthentication revokes the previous session associated with that browser

Session cookies use HttpOnly and SameSite=Lax.

Secure cookies are enabled by default.

## Role-Based Access Control

The system defines three application roles.

| Permission | Family | Doctor | Caregiver |
|---|:---:|:---:|:---:|
| Login and logout | Yes | Yes | Yes |
| View authorized devices | Yes | Yes | No |
| View authorized health records | Yes | Yes | No |
| Manage owned device permissions | Yes | No | No |
| Receive authorized emergency alerts | Yes | No | Yes |
| Access other families' health records | No | No | No |

### Device-Level Authorization

Access permissions are stored in the device_permissions table.

- Family users may access and manage their assigned devices.
- Doctors may view only explicitly authorized devices.
- Caregivers may receive alerts for authorized devices but cannot view health records.
- Initial family-device assignments are created through the trusted provisioning CLI.
- Family users may grant or revoke doctor and caregiver permissions for their own devices.
- Revoked permissions are checked on subsequent API requests, including requests using an existing authenticated session.

Only the family, doctor, and caregiver roles are supported for newly created accounts.

Legacy M2 admin test accounts must be replaced with appropriate application roles for the final demonstration.

## Account and Device Provisioning

The manage_users.py utility provides trusted local account management.

Run the following commands from the project root.

### Create Accounts

```bash
python backend/manage_users.py create-user --username family01 --role family

python backend/manage_users.py create-user --username doctor01 --role doctor

python backend/manage_users.py create-user --username caregiver01 --role caregiver
```

Passwords are entered interactively and are not supplied as command-line arguments.

### Assign an Existing Device

```bash
python backend/manage_users.py assign-device --username family01 --device-id dev01
```

The device must already exist in the database.

Only family accounts may receive initial device ownership through this command.

The utility is intended for trusted host administrators and is not exposed as a public HTTP API.

## HTTP API

| Method | Endpoint | Authorization |
|---|---|---|
| GET | / | Public |
| GET | /api/health | Public |
| POST | /api/login | Username and password |
| POST | /api/logout | Clears and revokes session |
| GET | /api/me | Valid session |
| GET | /api/devices | Family or doctor |
| GET | /api/devices/{device_id}/vitals | Authorized family or doctor |
| GET | /api/devices/{device_id}/permissions | Owning family |
| PUT | /api/devices/{device_id}/permissions/{user_id} | Owning family |
| DELETE | /api/devices/{device_id}/permissions/{user_id} | Owning family |
| GET | /api/alert/recipients?device_id={device_id} | Alert service token |
| POST | /api/telegram/bind/code | Family or caregiver |
| POST | /api/telegram/bind/confirm | Telegram binding service token |
| DELETE | /api/telegram/bind | Family or caregiver |

### Login

`POST /api/login`

Example request:

```json
{
    "username": "family01",
    "password": "ExamplePassword"
}
```

Successful authentication returns HTTP 200 and establishes a session.

Invalid credentials and active account lockouts return HTTP 401.

Invalid request formats return HTTP 400.

### Dashboard APIs

`GET /api/devices`

Returns only devices authorized for the authenticated user.

`GET /api/devices/{device_id}/vitals`

Returns up to 100 recent health records for the specified authorized device.

An authorized device without records returns an empty array.

Unauthenticated requests return HTTP 401.

Unauthorized roles, unauthorized devices, and unknown device IDs return HTTP 403 where applicable.

Successful dashboard responses include `Cache-Control: no-store`.

### Family Permission Management

List authorized users:

```text
GET /api/devices/dev01/permissions
```

Grant permission to user ID 3:

```text
PUT /api/devices/dev01/permissions/3
```

Revoke permission from user ID 3:

```text
DELETE /api/devices/dev01/permissions/3
```

Only family users assigned to the corresponding device may perform these operations.

Permission lists exclude password hashes and Telegram chat IDs.

### Alert Recipient API

```text
GET /api/alert/recipients?device_id=dev01
```

Required header:

```text
Authorization: Bearer <ALERT_API_TOKEN>
```

Example response:

```json
[
    {
        "id": 1,
        "username": "family01",
        "role": "family",
        "telegram_chat_id": "123456789"
    }
]
```

Recipients must meet all of the following conditions:

- Authorized for the specified device
- Family or caregiver role
- Non-empty Telegram chat ID
- Successfully verified Telegram binding

| Condition | HTTP Status |
|---|---|
| Valid request | 200 |
| Missing or invalid service token | 401 |
| Missing, duplicate, or invalid device ID | 400 |
| Service token not configured | 503 |

Responses include `Cache-Control: no-store`.

A user session alone does not grant access to this endpoint.

## Telegram Account Binding

Telegram binding verifies control of a Telegram account through a trusted bot service.

### 1. Request a Binding Code

```text
POST /api/telegram/bind/code
Content-Type: application/json
```

Request body:

```json
{}
```

Example response:

```json
{
    "code": "<32-character-binding-code>",
    "expires_in": 300
}
```

### 2. Confirm Binding Through the Bot

The user sends the code to the Telegram Bot through a private conversation.

The Bot retrieves the actual chat ID from the received Telegram message and calls:

```text
POST /api/telegram/bind/confirm
Authorization: Bearer <TELEGRAM_BIND_API_TOKEN>
Content-Type: application/json
```

Request body:

```json
{
    "code": "<binding-code>",
    "chat_id": "123456789"
}
```

The backend validates the code and establishes the verified binding.

### 3. Remove Binding

```text
DELETE /api/telegram/bind
```

Users may remove only their own bindings.

Removing a binding also invalidates pending binding codes.

### Binding Security

- Cryptographically generated random binding codes
- SHA-256 code hashes stored in SQLite
- Five-minute expiration
- Single-use verification
- Previous codes invalidated when a new code is requested
- Transactional verification and code consumption
- Duplicate verified chat binding prevention
- Independent service token authentication
- Unverified Telegram accounts excluded from alert recipients

Previously configured Telegram chat IDs must be verified through the new binding workflow.

Actual Telegram Bot integration remains subject to end-to-end testing.

## Access Logging

API requests under /api/ are automatically recorded in the access_logs table.

Recorded information includes:

- Server-side UTC timestamp
- Actor type: anonymous, user, or service
- Authenticated user ID and role
- HTTP method
- API route template
- Device ID, where applicable
- Target user ID, where applicable
- HTTP status code
- Connection source IP address

Access logs record successful and rejected requests, including authentication failures and permission changes.

Passwords, password hashes, session IDs, cookies, service tokens, binding codes, Telegram chat IDs, and health data contents are excluded from the application access log.

Log write failures are reported through the application logger without replacing the original API response. Therefore, database failures may result in missing audit records.

The recorded source IP may represent the reverse proxy unless trusted proxy handling is configured correctly during deployment.

## Security Measures

- MQTT mutual TLS client authentication
- TLS certificate and hostname verification
- MQTT topic and payload validation
- Device ID format validation
- Parameterized SQL queries
- bcrypt password hashing
- Account lockout
- Login timing protection
- Server-side session expiration and revocation
- Role-based access control
- Device-level permission enforcement
- Secure session cookie settings
- Independent service tokens
- Timing-resistant service token comparison
- Telegram account control verification
- Access logging
- Sensitive response cache prevention

## Test Results

### M1

- Flask server startup
- MQTT connection and subscription
- Vitals storage
- Heartbeat processing
- Server-side last_seen updates
- Invalid payload rejection
- Device ID consistency validation

### M2

| Test Group | Passed |
|---|---:|
| Login and session authentication | 8/8 |
| Dashboard APIs | 10/10 |
| Alert recipient database operations | 9/9 |
| Alert recipient API | 9/9 |
| **Total** | **36/36** |

Additional checks included certificate validity, private key matching, CA signature verification, MQTT TLS client initialization, and MQTT input validation.

### M3

| Test Group | Passed |
|---|---:|
| Account lockout | 16/16 |
| Session expiration and revocation | 11/11 |
| Login timing protection | 5/5 |
| Password policy | 12/12 |
| RBAC database operations | 27/27 |
| RBAC API integration | 31/31 |
| Access logging | 18/18 |
| Telegram binding | 25/25 |
| Account and device provisioning | 16/16 |
| **Total** | **161/161** |

These results are cumulative local development test results obtained during individual implementation stages using Flask Test Client, temporary SQLite databases, and simulated service requests.

They do not represent a single final regression test run or a complete system security assessment.

## Pending Integration and Hardening

- End-to-end MQTT mutual TLS connection on port 8883
- Removal of transitional MQTT port 1883 support
- Abnormal reading and heartbeat monitoring integration
- Telegram Bot binding and notification delivery
- HTTPS deployment and secure cookie verification
- Dashboard permission management integration
- Dedicated CSRF protection review and implementation
- Database file permission hardening
- Final regression and attack testing

Real health data must not be used until the required integration and security verification have been completed.

## Upcoming Milestones

### M4: Deployment and Security Testing

- Ubuntu VM deployment
- Database file permission hardening
- End-to-end system testing
- Security attack simulation and validation
- Screenshot and test evidence collection

### M5: Final Documentation and Presentation

- Final system verification
- Integration documentation
- Demonstration preparation
- Final report and presentation

## Development Guidelines

- Develop features in dedicated feature branches.
- Submit changes through reviewed pull requests.
- Never commit private keys, credentials, service tokens, databases, or Python virtual environments.
- Use TLS-protected MQTT and HTTPS for production deployment.
- Use temporary databases and synthetic data during development.

### Final M3 Regression Test

36/36 regression checks passed on the latest local backend version.

Run the regression test from the project root:

python tests/test_backend_m3.py

End-to-end MQTT, HTTPS, and Telegram Bot integration
remain pending.