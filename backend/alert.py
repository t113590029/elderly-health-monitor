"""異常偵測與警報（M2）"""

HR_HIGH = 120        # 心率過高門檻（bpm）
HR_LOW = 50          # 心率過低門檻（bpm）
CONFIRM_COUNT = 3    # 心率需「連續」異常幾次才警報，避免誤報


def check_reading(data, history):
    """
    判斷是否需要警報。

    data:    剛收到、已通過驗證的資料（fall 是 True/False）
    history: get_vitals() 的結果，最新的在最前面，且已包含 data 這一筆
    回傳:    警報類型的 list，例如 ["fall"]、["hr_high"]；沒有異常回傳 []
    """
    alerts = []

    # 1. 跌倒：緊急事件，一次就立刻警報
    if data["fall"]:
        alerts.append("fall")

    # 2. 心率：最近 CONFIRM_COUNT 筆「全部」異常才警報
    recent = [row["heart_rate"] for row in history[:CONFIRM_COUNT]]
    if len(recent) == CONFIRM_COUNT:
        if all(hr > HR_HIGH for hr in recent):
            alerts.append("hr_high")
        elif all(hr < HR_LOW for hr in recent):
            alerts.append("hr_low")

    return alerts


# ──────────────── Telegram 警報（M2 第二部分）────────────────
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

COOLDOWN_SECONDS = 300     # 同一台裝置、同一種警報，5 分鐘內只通知一次
TW_TIME = timezone(timedelta(hours=8))

ALERT_TEXT = {
    "fall": "偵測到跌倒",
    "hr_high": "心率持續過高",
    "hr_low": "心率持續過低",
}

_last_sent = {}            # {(device_id, alert_type): 上次通知的時間}
_lock = threading.Lock()


def _load_env():
    """讀取 backend/.env（不覆蓋已經設定的環境變數）。"""
    env_file = Path(__file__).resolve().parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_env()


def should_send(device_id, alert_type, now=None):
    """冷卻時間檢查：在 COOLDOWN_SECONDS 內重複的警報就不再發送。"""
    now = time.monotonic() if now is None else now
    key = (device_id, alert_type)
    with _lock:
        last = _last_sent.get(key)
        if last is not None and now - last < COOLDOWN_SECONDS:
            return False
        _last_sent[key] = now
        return True


def build_message(device_id, alert_type):
    """資料最小化：只放裝置、狀況、時間，不放心率等健康數值。"""
    now = datetime.now(TW_TIME).strftime("%Y-%m-%d %H:%M:%S")
    return (
        "⚠️ 長者健康警報\n"
        f"裝置：{device_id}\n"
        f"狀況：{ALERT_TEXT.get(alert_type, alert_type)}\n"
        f"時間：{now}\n"
        "請登入系統查看詳細資料。"
    )


def _send_telegram(chat_id, text):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token or not chat_id:
        print("[Alert] Telegram 未設定，略過發送")
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    try:
        with urllib.request.urlopen(url, data=body, timeout=10) as response:
            ok = json.load(response).get("ok")
        print(f"[Alert] Telegram 發送結果：{ok}")
    except Exception as error:
        # 只印錯誤類型：錯誤訊息裡可能含有帶 token 的網址
        print(f"[Alert] Telegram 發送失敗：{type(error).__name__}")


def send_alert(device_id, alert_type):
    """發送警報（背景執行緒，不會卡住 MQTT 接收）。"""
    if not should_send(device_id, alert_type):
        print(f"[Alert] 冷卻中，略過：{device_id} {alert_type}")
        return
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    text = build_message(device_id, alert_type)
    threading.Thread(target=_send_telegram, args=(chat_id, text), daemon=True).start()
