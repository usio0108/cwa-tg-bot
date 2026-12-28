import unittest
from datetime import datetime

from config.settings import TAIPEI
from handlers.forecast import parse_minutes


class ParseMinutesTest(unittest.TestCase):
    def test_reads_what_people_type(self):
        now = datetime(2026, 6, 1, 14, 0, 30, tzinfo=TAIPEI)
        cases = {
            "40": 40, "40分鐘": 40, " 40 分鐘後 ": 40, "４０分": 40, "半小時": 30, "半個小時後": 30,
            "1小時": 60, "一個小時": 60, "1小時30分": 90, "0": 0, "999": 999,
            "14:40": 40, "14：40": 40, "2:40": 40, "14:00": 720, "13:00": 660,
            "台北": None, "": None, "-5": None, "25:00": None, "14:75": None, "3.5": None, "小時": None,
        }
        for text, expected in cases.items():
            with self.subTest(text):
                self.assertEqual(parse_minutes(text, now), expected)

    def test_clock_time_past_midnight(self):
        self.assertEqual(parse_minutes("0:10", datetime(2026, 6, 1, 23, 50, tzinfo=TAIPEI)), 20)


if __name__ == "__main__":
    unittest.main()
