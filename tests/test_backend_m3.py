import os
import sys
import secrets
import tempfile
from pathlib import Path
from datetime import datetime, timezone, timedelta

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "backend")
)

os.environ["FLASK_SECRET_KEY"] = secrets.token_hex(32)
os.environ["FLASK_COOKIE_SECURE"] = "0"
os.environ["ALERT_API_TOKEN"] = "test-alert-token"
os.environ["TELEGRAM_BIND_API_TOKEN"] = "test-binding-token"

import database as db
from app import app
from auth import hash_password, verify_password


passed = 0


def check(name, condition):
    global passed
    assert condition, name
    passed += 1
    print(f"[PASS] {name}")


def run_tests():

    with tempfile.TemporaryDirectory() as temp:

        db.DB_PATH = Path(temp) / "test.db"

        db.init_db()
        db.init_db()

        password = "TestPassword123"
        hashed = hash_password(password)

        check("bcrypt verification",
              verify_password(password, hashed))

        check("Wrong password rejected",
              not verify_password("WrongPassword", hashed))

        family = db.create_user("family01", hashed, "family")
        other = db.create_user("family02", hashed, "family")
        doctor = db.create_user("doctor01", hashed, "doctor")
        caregiver = db.create_user("caregiver01", hashed, "caregiver")

        now = db.get_server_time()

        for device in ["dev01", "dev02"]:
            db.save_vitals(device, {
                "timestamp": now,
                "heart_rate": 80,
                "fall": False,
                "motion": True
            }, now)

        check("Initial family assignment",
              db.assign_family_device(family, "dev01"))

        check("Second family assignment",
              db.assign_family_device(other, "dev02"))

        def login(client, username, pwd=password):
            return client.post("/api/login", json={
                "username": username,
                "password": pwd
            })

        a = app.test_client()
        d = app.test_client()
        c = app.test_client()
        anonymous = app.test_client()

        # Authentication and lockout

        check("Unauthenticated access rejected",
              anonymous.get("/api/devices").status_code == 401)

        check("Unknown account rejected",
              login(anonymous, "unknown").status_code == 401)

        for _ in range(5):
            assert login(
                a, "family01", "WrongPassword"
            ).status_code == 401

        check("Account lockout enforced",
              login(a, "family01").status_code == 401)

        conn = db.get_db()

        with conn:
            conn.execute(
                "UPDATE users SET locked_until = ? WHERE id = ?",
                (
                    (datetime.now(timezone.utc) -
                     timedelta(minutes=1)).isoformat(),
                    family
                )
            )

        conn.close()

        check("Login after lockout expiration",
              login(a, "family01").status_code == 200)

        check("Doctor login",
              login(d, "doctor01").status_code == 200)

        check("Caregiver login",
              login(c, "caregiver01").status_code == 200)

        # RBAC

        check("Family device isolation",
              [x["device_id"] for x in
               a.get("/api/devices").get_json()] == ["dev01"])

        check("Authorized health data accessible",
              a.get("/api/devices/dev01/vitals").status_code == 200)

        check("Cross-family access rejected",
              a.get("/api/devices/dev02/vitals").status_code == 403)

        check("Doctor without permission rejected",
              d.get("/api/devices/dev01/vitals").status_code == 403)

        doctor_url = f"/api/devices/dev01/permissions/{doctor}"
        caregiver_url = f"/api/devices/dev01/permissions/{caregiver}"

        check("Doctor permission granted",
              a.put(doctor_url).status_code == 200)

        check("Authorized doctor access",
              d.get("/api/devices/dev01/vitals").status_code == 200)

        check("Doctor permission revoked",
              a.delete(doctor_url).status_code == 200)

        check("Doctor access immediately revoked",
              d.get("/api/devices/dev01/vitals").status_code == 403)

        check("Caregiver permission granted",
              a.put(caregiver_url).status_code == 200)

        check("Caregiver cannot view health data",
              c.get("/api/devices/dev01/vitals").status_code == 403)

        # Telegram binding and recipient filtering

        code_url = "/api/telegram/bind/code"
        confirm_url = "/api/telegram/bind/confirm"

        alert_url = "/api/alert/recipients?device_id=dev01"

        bind_headers = {
            "Authorization": "Bearer test-binding-token"
        }

        alert_headers = {
            "Authorization": "Bearer test-alert-token"
        }

        def recipients():
            response = anonymous.get(
                alert_url, headers=alert_headers
            )
            assert response.status_code == 200
            return {x["id"] for x in response.get_json()}

        check("Unverified recipients excluded",
              recipients() == set())

        response = a.post(code_url, json={})
        assert response.status_code == 200
        code = response.get_json()["code"]

        check("Binding code generated",
              len(code) == 32)

        check("Unauthorized binding rejected",
              anonymous.post(confirm_url, json={
                  "code": code,
                  "chat_id": "123456789"
              }).status_code == 401)

        payload = {
            "code": code,
            "chat_id": "123456789"
        }

        check("Telegram binding confirmed",
              anonymous.post(
                  confirm_url,
                  json=payload,
                  headers=bind_headers
              ).status_code == 200)

        check("Binding code replay rejected",
              anonymous.post(
                  confirm_url,
                  json=payload,
                  headers=bind_headers
              ).status_code == 400)

        check("Verified alert recipient selected",
              recipients() == {family})

        check("Telegram binding removed",
              a.delete("/api/telegram/bind").status_code == 200)

        check("Unbound recipient excluded",
              recipients() == set())

        # Session revocation

        cookie_name = app.config["SESSION_COOKIE_NAME"]
        old_cookie = a.get_cookie(cookie_name).value

        check("Logout successful",
              a.post("/api/logout").status_code == 200)

        replay = app.test_client()
        replay.set_cookie(cookie_name, old_cookie)

        check("Revoked session replay rejected",
              replay.get("/api/me").status_code == 401)

        # Session expiration

        check("Reauthentication successful",
              login(a, "family01").status_code == 200)

        with a.session_transaction() as session:
            session_id = session["session_id"]

        conn = db.get_db()

        with conn:
            conn.execute(
                "UPDATE sessions SET expires_at = ? WHERE session_id = ?",
                (
                    (datetime.now(timezone.utc) -
                     timedelta(minutes=1)).isoformat(),
                    session_id
                )
            )

        conn.close()

        check("Expired session rejected",
              a.get("/api/me").status_code == 401)

        # Access logging

        conn = db.get_db()

        logs = [
            dict(row) for row in conn.execute(
                "SELECT * FROM access_logs"
            ).fetchall()
        ]

        conn.close()

        check("Access logs generated", len(logs) > 0)

        check("Forbidden requests recorded",
              any(row["status_code"] == 403 for row in logs))

        check("Service requests recorded",
              any(row["actor_type"] == "service" for row in logs))

        log_text = str(logs)

        check("Sensitive information excluded",
              all(secret not in log_text for secret in [
                  password,
                  hashed,
                  code,
                  session_id,
                  old_cookie,
                  "test-alert-token",
                  "test-binding-token",
                  "123456789"
              ]))

    print(f"\nAll {passed} M3 regression checks passed.")


if __name__ == "__main__":
    run_tests()