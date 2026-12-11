import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from alert import check_reading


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


if __name__ == "__main__":
    unittest.main()
