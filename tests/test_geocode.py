import asyncio
import time
import unittest
from unittest.mock import Mock, patch

import requests
from services import geocode as geo

HIT = [{"lat": "25.03", "lon": "121.56", "display_name": "市府路, 臺北市"}]


def reply(results):
    return Mock(json=Mock(return_value=results), raise_for_status=Mock())


class GeocodeTest(unittest.TestCase):
    def setUp(self):
        geo._search.cache_clear()
        patcher = patch.object(geo, "MIN_INTERVAL", 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def lookup(self, place, replies):
        with patch.object(geo.requests, "get", side_effect=replies) as get:
            result = asyncio.run(geo.geocode(place))
        return result, [c.kwargs["params"]["q"] for c in get.call_args_list]

    def test_falls_back_to_lane_then_road(self):
        cases = {
            "市府路1號": ["市府路1號", "市府路"],
            "台灣大道三段99之1號5樓": ["台灣大道三段99之1號5樓", "台灣大道三段"],
            "中山路12巷3弄4號": ["中山路12巷3弄4號", "中山路12巷3弄", "中山路"],
            "台北101": ["台北101"],
            "5號": ["5號"],
        }
        for place, expected in cases.items():
            with self.subTest(place):
                geo._search.cache_clear()
                result, asked = self.lookup(place, [reply([])] * 3)
                self.assertIsNone(result)
                self.assertEqual(asked, expected)

    def test_returns_first_match_and_caches_it(self):
        result, asked = self.lookup("市府路1號", [reply([]), reply(HIT)])
        self.assertEqual(result, (25.03, 121.56, "市府路, 臺北市"))
        again, asked = self.lookup("市府路1號", [])
        self.assertEqual(again, result)
        self.assertEqual(asked, [])

    def test_outage_raises_and_is_not_cached(self):
        with self.assertRaises(requests.RequestException):
            self.lookup("台北101", [requests.ConnectionError()])
        result, _ = self.lookup("台北101", [reply(HIT)])
        self.assertIsNotNone(result)

    def test_parallel_lookups_are_spaced_out(self):
        sent = []

        def fake_get(*args, **kwargs):
            sent.append(time.monotonic())
            return reply(HIT)

        async def run():
            await asyncio.gather(*(geo.geocode(p) for p in ("甲", "乙", "丙")))

        with patch.object(geo, "MIN_INTERVAL", 0.2), patch.object(geo.requests, "get", fake_get):
            asyncio.run(run())
        self.assertGreater(max(sent) - min(sent), 0.35)


if __name__ == "__main__":
    unittest.main()
