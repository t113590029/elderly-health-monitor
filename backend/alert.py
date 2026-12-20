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
    "offline": "裝置離線（超過 1 分鐘沒有收到資料）",
}

OFFLINE_SECONDS = 60       # heartbeat 每 10 秒一次，超過 60 秒沒消息視為離線
OFFLINE_CHECK_EVERY = 15   # 每 15 秒檢查一次
_offline = set()           # 已經通知過「這一次離線」的裝置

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


# 依角色決定最後一行：照護者（caregiver）沒有 dashboard 權限，不叫他登入
NEXT_STEP = {
    "family": "請登入系統查看詳細資料。",
    "caregiver": "請立即前往查看或聯絡家屬。",
}


def build_message(device_id, alert_type, role="family"):
    """資料最小化：只放裝置、狀況、時間，不放心率等健康數值。"""
    now = datetime.now(TW_TIME).strftime("%Y-%m-%d %H:%M:%S")
    return (
        "⚠️ 長者健康警報\n"
        f"裝置：{device_id}\n"
        f"狀況：{ALERT_TEXT.get(alert_type, alert_type)}\n"
        f"時間：{now}\n"
        f"{NEXT_STEP.get(role, NEXT_STEP['family'])}"
    )


def get_recipients(device_id):
    """收件人 = 對這台裝置有權限、且已驗證 Telegram 綁定的家屬／照護者。
    回傳 [(chat_id, role), ...]。
    沒有任何人綁定時，才退回 .env 的 TELEGRAM_CHAT_ID（Demo／管理者用）。"""
    try:
        from database import get_alert_recipients
        rows = get_alert_recipients(device_id)
    except Exception as error:
        print(f"[Alert] 查詢收件人失敗：{type(error).__name__}")
        rows = []
    recipients = [(str(r["telegram_chat_id"]), r["role"]) for r in rows]
    if not recipients:
        fallback = os.getenv("TELEGRAM_CHAT_ID")
        if fallback:
            print(f"[Alert] {device_id} 沒有已綁定的收件人，改用預設 TELEGRAM_CHAT_ID")
            recipients = [(fallback, "family")]
    return recipients


def release_cooldown(device_id, alert_type, sent_at):
    """發送失敗時取消冷卻，讓下一筆異常資料可以重試。
    只取消「這一次」的紀錄：如果期間已有更新的成功發送，就不動它。"""
    key = (device_id, alert_type)
    with _lock:
        if _last_sent.get(key) == sent_at:
            del _last_sent[key]


def _send_telegram(chat_id, text):
    """回傳 True 表示 Telegram 確認收到（ok=true），其他情況都回傳 False。"""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token or not chat_id:
        print("[Alert] Telegram 未設定，略過發送")
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    try:
        with urllib.request.urlopen(url, data=body, timeout=10) as response:
            ok = json.load(response).get("ok") is True
        print(f"[Alert] Telegram 發送結果：{ok}")
        return ok
    except Exception as error:
        # 只印錯誤類型：錯誤訊息裡可能含有帶 token 的網址
        print(f"[Alert] Telegram 發送失敗：{type(error).__name__}")
        return False


def _deliver(device_id, alert_type, recipients, sent_at):
    """發給每一位收件人；全部失敗才取消冷卻（至少一人收到就算通知成功）。"""
    results = [
        _send_telegram(chat_id, build_message(device_id, alert_type, role))
        for chat_id, role in recipients
    ]
    if not any(results):
        release_cooldown(device_id, alert_type, sent_at)
        print(f"[Alert] 發送失敗，已取消冷卻，下一筆異常會重試：{device_id} {alert_type}")


def send_alert(device_id, alert_type):
    """發送警報（背景執行緒，不會卡住 MQTT 接收）。
    先登記冷卻再發送，避免同時進來的多筆資料重複通知；發送失敗時再取消。"""
    sent_at = time.monotonic()
    if not should_send(device_id, alert_type, sent_at):
        print(f"[Alert] 冷卻中，略過：{device_id} {alert_type}")
        return
    recipients = get_recipients(device_id)
    if not recipients:
        release_cooldown(device_id, alert_type, sent_at)
        print(f"[Alert] {device_id} 沒有任何收件人，略過")
        return
    threading.Thread(
        target=_deliver,
        args=(device_id, alert_type, recipients, sent_at),
        daemon=True,
    ).start()


# ==================== 裝置離線警報 ====================

def check_offline(devices, now, first_scan=False):
    """回傳「剛變成離線」、需要通知的裝置。
    每次離線只通知一次；裝置恢復後再離線才會再通知。
    first_scan=True：backend 剛啟動時本來就離線的裝置（例如舊的測試裝置）只記錄、不通知。"""
    to_alert = []
    for device in devices:
        device_id = device["device_id"]
        try:
            last_seen = datetime.fromisoformat(device["last_seen"])
        except (TypeError, ValueError):
            continue
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        if (now - last_seen).total_seconds() > OFFLINE_SECONDS:
            if device_id not in _offline:
                _offline.add(device_id)
                if not first_scan:
                    to_alert.append(device_id)
        else:
            _offline.discard(device_id)      # 恢復連線
    return to_alert


def _offline_loop(stop_event):
    from database import get_devices
    first_scan = True
    while not stop_event.is_set():
        try:
            now = datetime.now(timezone.utc)
            for device_id in check_offline(get_devices(), now, first_scan):
                print(f"[Alert] 裝置離線：{device_id}")
                send_alert(device_id, "offline")
            first_scan = False
        except Exception as error:
            print(f"[Alert] 離線檢查失敗：{type(error).__name__}")
        stop_event.wait(OFFLINE_CHECK_EVERY)


def start_offline_watcher():
    """在背景定期檢查裝置是否離線；回傳 Event，set() 後停止。"""
    stop_event = threading.Event()
    threading.Thread(target=_offline_loop, args=(stop_event,), daemon=True).start()
    print(f"[Alert] 離線偵測啟動：超過 {OFFLINE_SECONDS} 秒沒資料就通知")
    return stop_event
