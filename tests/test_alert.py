import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
import alert
from datetime import datetime, timedelta, timezone
from alert import check_reading
from unittest import mock


def rows(*heart_rates):
    """模擬 get_vitals() 的結果（最新在前，fall/motion 是 0/1）"""
    return [{"heart_rate": hr, "fall": 0, "motion": 1} for hr in heart_rates]


def reading(hr, fall=False):
    """模擬剛收到的 MQTT 資料（fall/motion 是 True/False）"""
    return {"device_id": "dev01", "heart_rate": hr, "fall": fall, "motion": not fall}


class TestCheckReading(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(check_reading(reading(80), rows(80, 75, 78)), [])

    def test_high_three_times(self):
        self.assertEqual(check_reading(reading(130), rows(130, 135, 128)), ["hr_high"])

    def test_high_only_once_is_ignored(self):
        self.assertEqual(check_reading(reading(130), rows(130, 80, 78)), [])

    def test_low_three_times(self):
        self.assertEqual(check_reading(reading(45), rows(45, 42, 48)), ["hr_low"])

    def test_fall_alerts_immediately(self):
        self.assertEqual(check_reading(reading(85, fall=True), rows(85)), ["fall"])

    def test_not_enough_history(self):
        self.assertEqual(check_reading(reading(130), rows(130, 135)), [])


class TestCooldown(unittest.TestCase):
    def setUp(self):
        alert._last_sent.clear()

    def test_second_alert_within_cooldown_is_skipped(self):
        self.assertTrue(alert.should_send("dev01", "fall", now=0))
        self.assertFalse(alert.should_send("dev01", "fall", now=10))
        self.assertTrue(alert.should_send("dev01", "fall", now=301))

    def test_cooldown_is_per_device_and_type(self):
        self.assertTrue(alert.should_send("dev01", "fall", now=0))
        self.assertTrue(alert.should_send("dev02", "fall", now=1))
        self.assertTrue(alert.should_send("dev01", "hr_high", now=2))

    def test_failed_send_releases_cooldown(self):
        self.assertTrue(alert.should_send("dev01", "fall", now=0))
        with mock.patch.object(alert, "_send_telegram", return_value=False):
            alert._deliver("dev01", "fall", [("123", "family")], sent_at=0)
        # 發送失敗 → 下一筆異常應該可以馬上重試
        self.assertTrue(alert.should_send("dev01", "fall", now=3))

    def test_successful_send_keeps_cooldown(self):
        self.assertTrue(alert.should_send("dev01", "fall", now=0))
        with mock.patch.object(alert, "_send_telegram", return_value=True):
            alert._deliver("dev01", "fall", [("123", "family")], sent_at=0)
        self.assertFalse(alert.should_send("dev01", "fall", now=3))

    def test_old_failure_does_not_clear_newer_cooldown(self):
        alert.should_send("dev01", "fall", now=0)
        alert.release_cooldown("dev01", "fall", 0)       # 第一次失敗
        alert.should_send("dev01", "fall", now=3)        # 第二次登記（假設成功）
        alert.release_cooldown("dev01", "fall", 0)       # 舊的失敗回報晚到
        self.assertFalse(alert.should_send("dev01", "fall", now=5))


class TestRecipients(unittest.TestCase):
    def setUp(self):
        alert._last_sent.clear()

    def test_uses_bound_recipients(self):
        rows = [{"telegram_chat_id": "111", "role": "family"},
                {"telegram_chat_id": "222", "role": "caregiver"}]
        with mock.patch("database.get_alert_recipients", return_value=rows), \
             mock.patch.dict("os.environ", {"TELEGRAM_CHAT_ID": "999"}):
            self.assertEqual(alert.get_recipients("dev01"),
                             [("111", "family"), ("222", "caregiver")])

    def test_fallback_when_nobody_bound(self):
        with mock.patch("database.get_alert_recipients", return_value=[]), \
             mock.patch.dict("os.environ", {"TELEGRAM_CHAT_ID": "999"}):
            self.assertEqual(alert.get_recipients("dev01"), [("999", "family")])

    def test_caregiver_message_does_not_ask_to_login(self):
        self.assertIn("登入", alert.build_message("dev01", "fall", "family"))
        self.assertNotIn("登入", alert.build_message("dev01", "fall", "caregiver"))

    def test_one_success_keeps_cooldown(self):
        alert.should_send("dev01", "fall", now=0)
        with mock.patch.object(alert, "_send_telegram", side_effect=[False, True]):
            alert._deliver("dev01", "fall", [("111", "family"), ("222", "caregiver")], sent_at=0)
        self.assertFalse(alert.should_send("dev01", "fall", now=3))

    def test_all_fail_releases_cooldown(self):
        alert.should_send("dev01", "fall", now=0)
        with mock.patch.object(alert, "_send_telegram", return_value=False):
            alert._deliver("dev01", "fall", [("111", "family"), ("222", "caregiver")], sent_at=0)
        self.assertTrue(alert.should_send("dev01", "fall", now=3))


class TestOffline(unittest.TestCase):
    def setUp(self):
        alert._offline.clear()
        self.now = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)

    def dev(self, device_id, seconds_ago):
        return {"device_id": device_id,
                "last_seen": (self.now - timedelta(seconds=seconds_ago)).isoformat()}

    def test_online_device_not_alerted(self):
        self.assertEqual(alert.check_offline([self.dev("dev01", 10)], self.now), [])

    def test_offline_device_alerted_once(self):
        devices = [self.dev("dev01", 120)]
        self.assertEqual(alert.check_offline(devices, self.now), ["dev01"])
        self.assertEqual(alert.check_offline(devices, self.now), [])

    def test_alert_again_after_recovery(self):
        alert.check_offline([self.dev("dev01", 120)], self.now)
        alert.check_offline([self.dev("dev01", 5)], self.now)       # 恢復
        self.assertEqual(alert.check_offline([self.dev("dev01", 120)], self.now), ["dev01"])

    def test_first_scan_does_not_alert_old_devices(self):
        devices = [self.dev("old-test-device", 86400)]
        self.assertEqual(alert.check_offline(devices, self.now, first_scan=True), [])
        self.assertEqual(alert.check_offline(devices, self.now), [])


if __name__ == "__main__":
    unittest.main()
