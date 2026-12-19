import os
import json
import paho.mqtt.client as mqtt
import sqlite3
from datetime import datetime
import re
import ssl
from pathlib import Path

from database import (
    get_server_time,
    save_vitals,
    save_heartbeat,
    get_vitals
)
from alert import check_reading, send_alert

# MQTT Broker 設定
MQTT_HOST = os.getenv("MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.getenv("MQTT_PORT", "8883"))
MQTT_KEEPALIVE = 60
CERT_DIR = Path(__file__).resolve().parent.parent / "certs"

CA_CERT = CERT_DIR / "ca.crt"
CLIENT_CERT = CERT_DIR / "backend.crt"
CLIENT_KEY = CERT_DIR / "backend.key"
# 訂閱的 Topic
VITALS_TOPIC = "elder/+/vitals"
HEARTBEAT_TOPIC = "elder/+/heartbeat"


def on_connect(client, userdata, flags, reason_code, properties):
    """成功連線後訂閱 Topic。"""
    if reason_code == 0:
        print("[MQTT] Connected to broker.")

        client.subscribe([
            (VITALS_TOPIC, 1),
            (HEARTBEAT_TOPIC, 1)
        ])

    else:
        print(f"[MQTT] Connection failed: {reason_code}")


def on_subscribe(client, userdata, mid, reason_codes, properties):
    """確認 Broker 已接受訂閱。"""
    if any(code.is_failure for code in reason_codes):
        print("[MQTT] Subscription failed.")
    else:
        print("[MQTT] Subscription successful.")
        print(f"[MQTT] Topic: {VITALS_TOPIC}")
        print(f"[MQTT] Topic: {HEARTBEAT_TOPIC}")


def on_connect_fail(client, userdata):
    """無法連線時顯示訊息。"""
    print("[MQTT] Broker unavailable. Retrying...")


def on_disconnect(client, userdata, flags, reason_code, properties):
    """處理 MQTT 斷線。"""
    print(f"[MQTT] Disconnected: {reason_code}")

def validate_vitals(data):
    """驗證健康資料格式。"""
    required_fields = [
        "device_id",
        "timestamp",
        "heart_rate",
        "fall",
        "motion"
    ]

    for field in required_fields:
        if field not in data:
            raise ValueError(f"Missing field: {field}")

    if not isinstance(data["timestamp"], str):
        raise ValueError("Invalid timestamp.")

    timestamp = datetime.fromisoformat(data["timestamp"])

    if timestamp.tzinfo is None:
        raise ValueError("Timestamp must include timezone.")

    if type(data["heart_rate"]) is not int:
        raise ValueError("Heart rate must be an integer.")

    if not 0 <= data["heart_rate"] <= 300:
        raise ValueError("Heart rate out of range.")

    if type(data["fall"]) is not bool:
        raise ValueError("Fall must be a boolean.")

    if type(data["motion"]) is not bool:
        raise ValueError("Motion must be a boolean.")
def on_message(client, userdata, message):
    """接收、驗證並儲存 MQTT 訊息。"""

    # 記錄伺服器收到訊息的時間
    received_at = get_server_time()

    try:
        # 避免舊的 retained 訊息被當成新資料
        if message.retain:
            print("[MQTT] Retained message ignored.")
            return

        data = json.loads(message.payload.decode("utf-8"))

        if not isinstance(data, dict):
            raise ValueError("Payload must be a JSON object.")

        parts = message.topic.split("/")

        if len(parts) != 3 or parts[0] != "elder":
            raise ValueError("Invalid topic.")

        device_id = parts[1]
        message_type = parts[2]

        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", device_id):
            raise ValueError("Invalid device ID.")

        if data.get("device_id") != device_id:
            raise ValueError("Device ID mismatch.")

        if message_type == "vitals":
            validate_vitals(data)
            save_vitals(device_id, data, received_at)

            # 異常偵測 → Telegram 警報
            for alert_type in check_reading(data, get_vitals(device_id)):
                send_alert(device_id, alert_type)

        elif message_type == "heartbeat":
            save_heartbeat(device_id, received_at)

        else:
            raise ValueError("Invalid message type.")

        print(f"[MQTT] Device: {device_id}")
        print(f"[MQTT] Type: {message_type}")
        print(f"[MQTT] Received at: {received_at}")

    except (UnicodeError, ValueError) as error:
        print(f"[MQTT] Invalid message: {error}")

    except sqlite3.Error as error:
        print(f"[Database] Error: {error}")

    except Exception as error:
        print(f"[MQTT] Unexpected error: {type(error).__name__}")

def create_mqtt_client():
    """建立並設定 MQTT Client。"""
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="health-monitor-backend"
    )

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_connect_fail = on_connect_fail
    client.on_disconnect = on_disconnect
    client.on_message = on_message

    client.reconnect_delay_set(min_delay=1, max_delay=30)

    if MQTT_PORT == 8883:
        client.tls_set(
            ca_certs=str(CA_CERT),
            certfile=str(CLIENT_CERT),
            keyfile=str(CLIENT_KEY),
            tls_version=ssl.PROTOCOL_TLS_CLIENT
        )
        client.tls_insecure_set(False)
        print("[MQTT] TLS enabled.")

    elif MQTT_PORT == 1883:
        print("[MQTT] WARNING: Using unencrypted MQTT.")

    else:
        raise ValueError("Unsupported MQTT port.")

    return client


def start_mqtt():
    """在背景啟動 MQTT Client。"""
    client = create_mqtt_client()

    print(f"[MQTT] Connecting to {MQTT_HOST}:{MQTT_PORT}")

    client.connect_async(
        MQTT_HOST,
        MQTT_PORT,
        MQTT_KEEPALIVE
    )

    client.loop_start()

    return client


def stop_mqtt(client):
    """停止 MQTT Client。"""
    client.disconnect()
    client.loop_stop()
