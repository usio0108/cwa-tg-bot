import asyncio
import itertools
import types
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from config.settings import TAIPEI
from services import llm_service, rain_gauge
from services.rain_text import ADVICE, NOW, default_advice, describe_now

TIME = datetime(2026, 6, 1, 12, 0, tzinfo=TAIPEI)


def near(past_10min, past_hour):
    return rain_gauge.Gauge("板橋", 25.0, 121.45, TIME, past_10min, past_hour), 1.2


class DescribeNowTest(unittest.TestCase):
    def test_level_follows_the_wetter_of_radar_and_gauge(self):
        cases = [
            (0, None, "沒有下雨"),
            (0, near(0, 0), "沒有下雨"),
            (5, near(0, 0), "毛毛雨"),
            (0, near(0.1, 0.1), "毛毛雨"),
            (0, near(0, 0.5), "可能還有毛毛雨"),
            (0, near(0.5, 0.5), "小雨"),
            (20, near(0, 0), "還沒測到雨"),
            (20, near(0, 0.5), "正在下小雨"),
            (35, near(0, 0), "雨勢明顯"),
            (20, near(3, 8), "雨勢明顯"),
            (50, None, "強降雨"),
            (None, None, "無法判斷"),
            (None, near(0, 0), "沒有測到雨"),
            (None, near(0.5, 2), "小雨"),
        ]
        for dbz, gauge, expected in cases:
            with self.subTest(dbz=dbz, gauge=gauge):
                self.assertIn(expected, describe_now(dbz, gauge).split("\n")[0])


class DefaultAdviceTest(unittest.TestCase):
    DBZ = (0, 8, 20, 35, 50)  # one value per rain level

    def advice(self, now, *levels):
        return default_advice(NOW[now], [(m, self.DBZ[x]) for m, x in zip((15, 30, 60), levels)])

    def test_typical_cases(self):
        cases = [
            ((0, 0, 0, 0), "1 小時內不會下雨"),
            ((0, 0, 1, 3), "約 30 分鐘後可能有毛毛雨，之後可能變成明顯的雨"),
            ((1, 1, 1, 1), "雨勢差不多"),
            ((1, 1, 2, 2), "約 30 分鐘後雨勢會變大，可能有小雨"),
            ((2, 1, 0, 0), "約 30 分鐘後就不會下雨"),
            ((2, 0, 1, 0), "約 60 分鐘後就不會下雨"),
            ((3, 2, 2, 1), "會變小，但還不會停"),
        ]
        for levels, expected in cases:
            with self.subTest(levels):
                self.assertIn(expected, self.advice(*levels))

    def test_never_understates_any_combination(self):
        for now, *future in itertools.product(range(5), repeat=4):
            text = self.advice(now, *future)
            with self.subTest(now=now, future=future):
                self.assertIn(ADVICE[max(now, *future)], text)  # advice matches the worst rain
                self.assertEqual("1 小時內不會下雨" in text, now == 0 and not any(future))
                if future[-1]:
                    self.assertNotIn("就不會下雨", text)

    def test_without_forecast_or_radar(self):
        self.assertEqual(default_advice(describe_now(20, None), []), ADVICE[2])
        self.assertIn("看一下窗外", default_advice(describe_now(None, None), [(15, 0)]))
        self.assertIn("騎車", default_advice(describe_now(0, near(0, 0.5)), []))


class GaugeTest(unittest.TestCase):
    def test_nearest_skips_old_and_far_gauges(self):
        g = rain_gauge.Gauge("近", 25.0, 121.5, TIME, 0, 0)
        old = g._replace(name="舊", lat=25.001, time=TIME - timedelta(hours=2))
        with patch.object(rain_gauge, "_gauges", [old, g]):
            self.assertEqual(rain_gauge.nearest(25.002, 121.5, TIME)[0].name, "近")
            self.assertIsNone(rain_gauge.nearest(24.0, 121.5, TIME))


class LlmTest(unittest.TestCase):
    def ask(self, judged, reply):
        client = types.SimpleNamespace(models=types.SimpleNamespace(
            generate_content=lambda **k: types.SimpleNamespace(text=reply)))
        with patch.object(llm_service, "_get_client", lambda: client):
            return asyncio.run(llm_service.analyze_rainfall("板橋", "12:00", judged))

    def test_drops_text_that_denies_the_rain(self):
        for reply in ("目前沒有下雨，放心出門。", "目前無明顯降雨。", "現在沒什麼雨。"):
            self.assertIsNone(self.ask("🌦️ 有毛毛雨", reply))
        self.assertIsNotNone(self.ask("🌦️ 有毛毛雨", "外面飄著毛毛雨，帶把傘。"))
        self.assertIsNotNone(self.ask("🌧️ 正在下小雨", "現在下著小雨。半小時後看起來就不會下雨了。"))
        self.assertIsNotNone(self.ask("☀️ 目前沒有下雨", "目前沒有下雨。"))


if __name__ == "__main__":
    unittest.main()
