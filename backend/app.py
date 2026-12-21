import os
import re
from functools import wraps
from flask import Flask, jsonify, request, session, g
from database import init_db, get_user_by_username, get_devices, get_vitals, get_alert_recipients
from mqtt_client import start_mqtt, stop_mqtt
from alert import start_offline_watcher
from auth import verify_password, DUMMY_PASSWORD_HASH
from database import create_session, validate_session, revoke_session
from database import get_authorized_devices, get_authorized_vitals
import hmac
from datetime import datetime, timezone
from database import record_failed_login, reset_failed_login
from database import ROLE_FAMILY, ROLE_DOCTOR, ROLE_CAREGIVER
from database import grant_device_permission, revoke_device_permission
from database import get_device_permissions
import sqlite3
from database import write_access_log   
from database import (
    create_telegram_bind_code,
    confirm_telegram_binding,
    set_telegram_chat_id,
    TELEGRAM_BIND_DURATION_MINUTES
)
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("FLASK_SECRET_KEY"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("FLASK_COOKIE_SECURE", "1") == "1"
)

if not app.config["SECRET_KEY"]:
    raise RuntimeError("FLASK_SECRET_KEY is required.")

# ==================================================
# Authentication Decorator
# ==================================================

def login_required(func):
    """確認使用者已登入且 Session 有效。"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        user_id = session.get("user_id")
        username = session.get("username")
        session_id = session.get("session_id")

        if user_id is None or username is None or session_id is None:
            session.clear()
            return jsonify({"error": "Unauthorized."}), 401

        if not validate_session(session_id, user_id):
            session.clear()
            return jsonify({"error": "Unauthorized."}), 401

        user = get_user_by_username(username)

        if user is None or user["id"] != user_id:
            session.clear()
            return jsonify({"error": "Unauthorized."}), 401

        g.current_user = {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"]
        }

        return func(*args, **kwargs)

    return wrapper

# ==================================================
# Role-Based Access Control (RBAC)
# ==================================================

def role_required(*allowed_roles):
    """確認使用者已登入且具有指定角色權限。"""

    def decorator(func):

        @login_required
        @wraps(func)
        def wrapper(*args, **kwargs):

            if g.current_user["role"] not in allowed_roles:
                return jsonify({"error": "Forbidden."}), 403

            return func(*args, **kwargs)

        return wrapper

    return decorator

# ==================================================
# Automatic Access Logging
# ==================================================

@app.after_request
def log_api_access(response):

    if not request.path.startswith("/api/"):
        return response

    user = getattr(g, "current_user", None)

    actor_type = "anonymous"
    user_id = None
    role = None

    if user is not None:
        actor_type = "user"
        user_id = user["id"]
        role = user["role"]

    elif getattr(g, "service_authenticated", False):
        actor_type = "service"

    # Record the route template instead of the raw URL
    endpoint = (
        request.url_rule.rule
        if request.url_rule
        else "/api/<unmatched>"
    )

    view_args = request.view_args or {}

    device_id = view_args.get("device_id")

    if device_id is None:
        device_id = getattr(g, "alert_device_id", None)

    if device_id is not None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", device_id):
            device_id = None

    target_user_id = view_args.get("target_user_id")

    if target_user_id is not None:
        if not 1 <= target_user_id <= 2**63 - 1:
            target_user_id = None

    try:
        write_access_log(
            actor_type=actor_type,
            user_id=user_id,
            role=role,
            method=request.method,
            endpoint=endpoint,
            device_id=device_id,
            target_user_id=target_user_id,
            status_code=response.status_code,
            source_ip=request.remote_addr
        )

    except sqlite3.Error:
        app.logger.error("Access log write failed.")

    return response
@app.route("/", methods=["GET"])

def index():
    return jsonify({
        "service": "Elderly Health Monitor",
        "status": "running"
    })


@app.route("/api/health", methods=["GET"])


def health_check():
    return jsonify({
        "status": "ok"
    }), 200


# -------------------- Login --------------------

@app.route("/api/login", methods=["POST"])

def login():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid request."}), 400

    username = data.get("username")
    password = data.get("password")

    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify({"error": "Invalid credentials."}), 400

    if not username or not 1 <= len(password.encode("utf-8")) <= 72:
        return jsonify({"error": "Invalid credentials."}), 400

    # -------------------- Credential Verification --------------------

    user = get_user_by_username(username)

    if user is None:
        verify_password(password, DUMMY_PASSWORD_HASH)
        return jsonify({"error": "Invalid username or password."}), 401

    if user["locked_until"]:
        locked_until = datetime.fromisoformat(user["locked_until"])

        if locked_until > datetime.now(timezone.utc):
            verify_password(password, DUMMY_PASSWORD_HASH)
            return jsonify({"error": "Invalid username or password."}), 401

    if not verify_password(password, user["password_hash"]):
        record_failed_login(user["id"])

        return jsonify({"error": "Invalid username or password."}), 401

    if not reset_failed_login(user["id"]):
        return jsonify({"error": "Invalid username or password."}), 401

    # -------------------- Session Creation --------------------

    old_session_id = session.get("session_id")

    if old_session_id:
        revoke_session(old_session_id)

    new_session_id = create_session(user["id"])

    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["session_id"] = new_session_id
    # Identify the authenticated user for access logging
    g.current_user = {
        "id": user["id"],
        "username": user["username"],
        "role": user["role"]
    }
    return jsonify({
        "message": "Login successful.",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"]
        }
    }), 200

# ==================================================
# Logout
# ==================================================

@app.route("/api/logout", methods=["POST"])
def logout():

    session_id = session.get("session_id")
    user_id = session.get("user_id")
    username = session.get("username")

    # Verify identity before clearing the session
    if session_id and user_id is not None and username:

        if validate_session(session_id, user_id):
            user = get_user_by_username(username)

            if user is not None and user["id"] == user_id:
                g.current_user = {
                    "id": user["id"],
                    "username": user["username"],
                    "role": user["role"]
                }

    if session_id:
        revoke_session(session_id)

    session.clear()

    return jsonify({
        "message": "Logout successful."
    }), 200

@app.route("/api/me", methods=["GET"])
@login_required
def current_user():
    return jsonify(g.current_user), 200

# -------------------- Authorized Devices API --------------------

@app.route("/api/devices", methods=["GET"])
@role_required(ROLE_FAMILY, ROLE_DOCTOR)
def devices():
    user_id = g.current_user["id"]

    response = jsonify(get_authorized_devices(user_id))
    response.headers["Cache-Control"] = "no-store"

    return response, 200

# -------------------- Authorized Vitals API --------------------

@app.route("/api/devices/<device_id>/vitals", methods=["GET"])
@role_required(ROLE_FAMILY, ROLE_DOCTOR)
def device_vitals(device_id):
    user_id = g.current_user["id"]

    records = get_authorized_vitals(user_id, device_id)

    if records is None:
        return jsonify({"error": "Forbidden."}), 403

    response = jsonify(records)
    response.headers["Cache-Control"] = "no-store"

    return response, 200

# ==================================================
# Family Permission Management API
# ==================================================

@app.route(
    "/api/devices/<device_id>/permissions/<int:target_user_id>",
    methods=["PUT", "DELETE"]
)
@role_required(ROLE_FAMILY)
def manage_device_permission(device_id, target_user_id):

    family_id = g.current_user["id"]

    if not 1 <= target_user_id <= 2**63 - 1:
        return jsonify({"error": "Invalid user ID."}), 400

    if request.method == "PUT":
        success = grant_device_permission(
            family_id,
            target_user_id,
            device_id
        )

        message = "Permission granted."

    else:
        success = revoke_device_permission(
            family_id,
            target_user_id,
            device_id
        )

        message = "Permission revoked."

    if not success:
        return jsonify({
            "error": "Permission operation denied."
        }), 403

    return jsonify({
        "message": message
    }), 200

# -------------------- Permission List API --------------------

@app.route(
    "/api/devices/<device_id>/permissions",
    methods=["GET"]
)
@role_required(ROLE_FAMILY)
def list_device_permissions(device_id):

    family_id = g.current_user["id"]

    permissions = get_device_permissions(
        family_id,
        device_id
    )

    if permissions is None:
        return jsonify({"error": "Forbidden."}), 403

    response = jsonify(permissions)
    response.headers["Cache-Control"] = "no-store"

    return response, 200
# ==================================================
# Telegram Binding API
# ==================================================

@app.route("/api/telegram/bind/code", methods=["POST"])
@role_required(ROLE_FAMILY, ROLE_CAREGIVER)
def request_telegram_bind_code():

    if not isinstance(request.get_json(silent=True), dict):
        return jsonify({"error": "Invalid request."}), 400

    user_id = g.current_user["id"]

    code = create_telegram_bind_code(user_id)

    if code is None:
        return jsonify({"error": "Forbidden."}), 403

    response = jsonify({
        "code": code,
        "expires_in": TELEGRAM_BIND_DURATION_MINUTES * 60
    })

    response.headers["Cache-Control"] = "no-store"

    return response, 200

@app.route("/api/alert/recipients", methods=["GET"])

def alert_recipients():
    expected_token = os.getenv("ALERT_API_TOKEN")

    if not expected_token:
        return jsonify({"error": "Service unavailable."}), 503

    authorization = request.headers.get("Authorization", "")
    expected = f"Bearer {expected_token}"

    if not hmac.compare_digest(
        authorization.encode("utf-8"),
        expected.encode("utf-8")
    ):
        return jsonify({"error": "Unauthorized."}), 401
    g.service_authenticated = True
    # -------------------- Device ID Validation --------------------

    device_ids = request.args.getlist("device_id")

    if (
        len(device_ids) != 1
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", device_ids[0])
    ):
        return jsonify({"error": "Invalid or missing device ID."}), 400
    device_id = device_ids[0]
    g.alert_device_id = device_id

    response = jsonify(get_alert_recipients(device_id))
    response.headers["Cache-Control"] = "no-store"

    return response, 200

# -------------------- Confirm Telegram Binding API --------------------

@app.route("/api/telegram/bind/confirm", methods=["POST"])
def confirm_telegram_bind():

    expected_token = os.getenv("TELEGRAM_BIND_API_TOKEN")

    if not expected_token:
        return jsonify({"error": "Service unavailable."}), 503

    authorization = request.headers.get("Authorization", "")
    expected = f"Bearer {expected_token}"

    if not hmac.compare_digest(
        authorization.encode("utf-8"),
        expected.encode("utf-8")
    ):
        return jsonify({"error": "Unauthorized."}), 401

    g.service_authenticated = True

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid request."}), 400

    code = data.get("code")
    chat_id = data.get("chat_id")

    if not confirm_telegram_binding(code, chat_id):
        return jsonify({
            "error": "Invalid or expired binding request."
        }), 400

    return jsonify({
        "message": "Telegram binding successful."
    }), 200

# -------------------- Remove Telegram Binding API --------------------

@app.route("/api/telegram/bind", methods=["DELETE"])
@role_required(ROLE_FAMILY, ROLE_CAREGIVER)
def remove_telegram_binding():

    user_id = g.current_user["id"]

    if not set_telegram_chat_id(user_id, None):
        return jsonify({"error": "Forbidden."}), 403

    return jsonify({
        "message": "Telegram binding removed."
    }), 200

if __name__ == "__main__":

    # 初始化 SQLite
    init_db()

    # 啟動 MQTT 背景執行緒
    mqtt_client = start_mqtt()

    # 啟動裝置離線偵測（長時間沒有 heartbeat → Telegram 通知）
    offline_watcher = start_offline_watcher()

    try:
        # 啟動 Flask
        app.run(
            host="127.0.0.1",
            port=5000,
            debug=False
        )

    finally:
        # 結束程式時關閉離線偵測與 MQTT
        offline_watcher.set()
        stop_mqtt(mqtt_client)
