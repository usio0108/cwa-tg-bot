import asyncio
import io
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image
from config.settings import DBZ_COLOR_SCALE, RADAR_STATIONS, TAIPEI
from services import nowcast as nc

T0 = datetime(2026, 6, 1, 12, 0, tzinfo=TAIPEI)
LAT, LON = 24.0, 121.0
SHAPES = {"composite": (nc.COMPOSITE_ROWS, nc.COMPOSITE_COLS), "central": (nc.STATION_CELLS, nc.STATION_CELLS)}


class NowcastTest(unittest.TestCase):
    def setUp(self):
        for tracker in (nc.composite, *nc.stations.values()):
            tracker.frames.clear()
            tracker.motion = None

    def feed(self, name, step_minutes, radii_km, kmh=40, start_km=-40):
        """A 40 dBZ cloud starts west of the user and moves east."""
        tracker = nc.composite if name == "composite" else nc.stations[name]
        row, col = tracker.locate(LAT, LON)
        for i, radius in enumerate(radii_km):
            grid = np.zeros(SHAPES[name], np.float32)
            x = col + (start_km + kmh * step_minutes * i / 60) / tracker.km_per_col
            cv2.circle(grid, (round(x), row), round(radius / tracker.km_per_row), 40, -1)
            asyncio.run(tracker.add(T0 + timedelta(minutes=step_minutes * i), grid))
        return tracker, T0 + timedelta(minutes=step_minutes * (len(radii_km) - 1))

    def test_moving_cloud_arrives(self):
        for name, step in (("composite", 10), ("central", 5)):
            with self.subTest(name):
                self.setUp()
                tracker, now = self.feed(name, step, [10, 10, 10, 10])
                arrival = 60 - 3 * step  # 40 km at 40 km/h, minus the time the frames took
                self.assertLess(nc.predict(LAT, LON, now, 5).dbz, 15)
                p = nc.predict(LAT, LON, now, arrival)
                self.assertGreaterEqual(p.dbz, 15)
                self.assertAlmostEqual(p.east_kmh, 40, delta=6)
                self.assertIn("往東移動", nc.describe_motion(p))
                self.assertEqual(p.trend, "大致不變")
                # Older data means the cloud has already travelled further
                self.assertGreaterEqual(nc.predict(LAT, LON, now + timedelta(minutes=10), arrival - 10).dbz, 15)

    def test_frames_one_minute_apart_do_not_distort_the_speed(self):
        tracker, now = self.feed("central", 1, [10] * 16)
        self.assertLessEqual(len(tracker.frames), 5)
        self.assertAlmostEqual(nc.predict(LAT, LON, now, 5).east_kmh, 40, delta=6)

    def test_reports_growth(self):
        _, now = self.feed("composite", 10, [6, 9, 12])
        self.assertEqual(nc.predict(LAT, LON, now, 40).trend, "增強")

    def test_prefers_station_and_falls_back_when_the_rain_comes_from_a_blind_zone(self):
        self.feed("composite", 10, [10, 10, 10])
        station, now = self.feed("central", 5, [10, 10, 10, 10, 10])
        self.assertEqual(nc.predict(LAT, LON, now, 30).data_time, now)
        station.frames[-1][1][:, :station.locate(LAT, LON)[1] - 5] = np.nan
        self.assertEqual(nc.predict(LAT, LON, now, 30).data_time, nc.composite.frames[-1][0])

    def test_dry_without_echoes(self):
        for minutes in (0, 10):
            asyncio.run(nc.composite.add(T0 + timedelta(minutes=minutes), np.zeros(SHAPES["composite"], np.float32)))
        p = nc.predict(LAT, LON, T0 + timedelta(minutes=10), 30)
        self.assertEqual((p.dbz, p.east_kmh), (0, None))

    def test_refuses_without_enough_fresh_data(self):
        _, now = self.feed("composite", 10, [10])
        self.assertIsNone(nc.predict(LAT, LON, now, 10))
        _, now = self.feed("composite", 10, [10, 10, 10])
        self.assertIsNone(nc.predict(LAT, LON, now + timedelta(hours=1), 10))
        self.assertIsNone(nc.predict(35.7, 139.7, now, 10))

    def test_outlook_lists_the_next_hour(self):
        self.assertEqual(nc.outlook(nc.next_hour(LAT, LON, T0)), "")
        _, now = self.feed("composite", 10, [10, 10, 10, 10])
        lines = nc.outlook(nc.next_hour(LAT, LON, now)).split("\n")
        self.assertEqual(len(lines), 13)
        self.assertIn("5 分鐘後：☀️", lines[0])
        self.assertIn("30 分鐘後：⛈️", lines[5])
        self.assertIn("往東移動", lines[-1])

    def test_next_hour_catches_a_short_shower(self):
        _, now = self.feed("central", 5, [3] * 5, kmh=50)  # 6 km wide: over the user for about 7 minutes
        wet = [m for m, p in nc.next_hour(LAT, LON, now) if p.dbz >= 15]
        self.assertTrue(wet)
        self.assertLessEqual(len(wet), 3)

    def test_reads_station_images(self):
        lat, lon = 24.3, 120.7
        station = RADAR_STATIONS["central"]
        x, y = map(round, nc.latlon_to_pixel(station["center_lat"], station["center_lon"], lat, lon))
        pixels = np.full((3600, 3600, 3), 255, np.uint8)
        pixels[y - 20:y + 20, x - 20:x + 20] = DBZ_COLOR_SCALE[33]
        pixels[:, :1000] = (231, 236, 241)
        pixels[3000:3500, 3450:3500] = DBZ_COLOR_SCALE[50]  # the color legend must not count as rain
        out = io.BytesIO()
        Image.fromarray(pixels).save(out, "PNG")
        grid = nc.image_to_grid(out.getvalue())
        self.assertEqual(grid[nc.stations["central"].locate(lat, lon)], 33)
        self.assertEqual(np.nanmax(grid), 33)
        self.assertTrue(np.isnan(grid[225, 60]))

    def test_station_update_skips_images_without_a_time(self):
        async def fake(dataset_id):
            return b"x", "未知時間"
        with patch.object(nc, "refresh_radar_image", fake):
            asyncio.run(nc.update_stations())
        self.assertFalse(nc.stations["north"].frames)


if __name__ == "__main__":
    unittest.main()
