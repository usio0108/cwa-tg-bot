import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import numpy as np

from services import forecast_check as fc

T0 = datetime(2026, 6, 1, 12, 0, tzinfo=timezone(timedelta(hours=8)))


class ScoreTest(unittest.TestCase):
    def test_counts_each_outcome_and_skips_missing_actuals(self):
        predicted = np.array([5, -99, 2, -99, 5])
        actual = np.array([3, 4, 0, 0.9, -1])
        self.assertEqual(fc.score(predicted, actual, 1.0), (1, 1, 1, 1))


class CheckTest(unittest.TestCase):
    def setUp(self):
        fc._predictions.clear()

    def run_checks(self, minutes):
        """Forecast says rain, the past hour is dry until 60 minutes in."""
        def fetch(url, rows, cols):
            t = T0 + timedelta(minutes=self.now)
            if url == fc.FORECAST_URL:
                return t, np.full((1, 1), 5.0)
            return t, np.full((1, 1), 5.0 if self.now >= 60 else 0.0)

        save = AsyncMock()
        with patch.object(fc, "TAIWAN", ...), patch.object(fc, "fetch_grid", fetch), patch.object(fc.forecast_score, "save_scores", save):
            for self.now in minutes:
                asyncio.run(fc.check_once())
        return [row for call in save.call_args_list for row in call.args[0]]

    def test_scores_forecast_against_rain_one_hour_later(self):
        rows = self.run_checks(range(0, 61, 10))
        self.assertEqual({r[0] for r in rows}, {T0})
        by_method = {r[1]: r[3:] for r in rows if r[2] == 1.0}
        self.assertEqual(by_method, {"cwa": (1, 0, 0, 0), "persistence": (0, 1, 0, 0)})

    def test_skips_hours_without_a_matching_forecast(self):
        self.assertEqual(self.run_checks([0, 70]), [])

    def test_memory_stays_bounded(self):
        self.run_checks(range(0, 600, 10))
        self.assertLessEqual(len(fc._predictions), 12)


if __name__ == "__main__":
    unittest.main()
