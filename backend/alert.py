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
