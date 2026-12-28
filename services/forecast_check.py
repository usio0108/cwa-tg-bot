import asyncio
from datetime import datetime, timedelta
import numpy as np
from config.settings import CWA_S3_BASE_URL, CWA_S3_FORECAST_URL
from models import forecast_score
from services.cwa_grid import fetch_grid, to_cell

FORECAST_URL = f"{CWA_S3_FORECAST_URL}/F-B0046-001.json"  # rain in the next hour (mm)
ACTUAL_URL = f"{CWA_S3_BASE_URL}/O-B0045-001.json"        # rain in the past hour (mm)
LEAD = timedelta(hours=1)
THRESHOLDS_MM = (1.0, 10.0)
METHODS = ("cwa", "persistence")  # persistence: assume the past hour's rain repeats

GRID_ROWS, GRID_COLS = 561, 441
START_LAT, START_LON = 20.0, 118.0
# shortcut: a box around Taiwan that includes some sea, use a land mask if sea rain skews the scores
TAIWAN = (slice(148, 429), slice(156, 325))  # 21.85N to 25.35N, 119.95E to 122.05E

# shortcut: in memory only, so a restart loses up to an hour of checks, store in the DB if that matters
_predictions: dict[tuple[str, datetime], np.ndarray] = {}


def score(predicted: np.ndarray, actual: np.ndarray, threshold: float) -> tuple[int, int, int, int]:
    """Return cell counts: (hits, misses, false alarms, correct negatives)."""
    # Negative actual means no data. The forecast's -99 also covers echo-free areas, so it counts as dry.
    valid = actual >= 0
    p, a = predicted[valid] >= threshold, actual[valid] >= threshold
    return int((p & a).sum()), int((~p & a).sum()), int((p & ~a).sum()), int((~p & ~a).sum())


async def check_once() -> None:
    forecast = await asyncio.to_thread(fetch_grid, FORECAST_URL, GRID_ROWS, GRID_COLS)
    if forecast:
        _predictions["cwa", forecast[0]] = forecast[1]

    observed = await asyncio.to_thread(fetch_grid, ACTUAL_URL, GRID_ROWS, GRID_COLS)
    if not observed:
        return
    now, actual = observed
    _predictions["persistence", now] = actual

    base = now - LEAD
    due = {m: _predictions[m, base] for m in METHODS if (m, base) in _predictions}
    for key in [k for k in _predictions if k[1] <= base]:
        del _predictions[key]
    # Score both methods or neither, so they are always compared on the same hours
    if len(due) == len(METHODS):
        await forecast_score.save_scores([
            (base, method, threshold, *score(grid[TAIWAN], actual[TAIWAN], threshold))
            for method, grid in due.items()
            for threshold in THRESHOLDS_MM
        ])
        print(f"[預報比對] 已完成 {base:%Y-%m-%d %H:%M} 的預報")


def next_hour_rain(lat: float, lon: float, now: datetime) -> tuple[datetime, float] | None:
    """Return (start of the forecast hour, mm) from the newest CWA forecast, or None if there is none."""
    times = [t for method, t in _predictions if method == "cwa" and now - t < LEAD]
    row, col = to_cell(lat, lon, START_LAT, START_LON)
    if not times or not (0 <= row < GRID_ROWS and 0 <= col < GRID_COLS):
        return None
    start = max(times)
    return start, max(0.0, float(_predictions["cwa", start][row, col]))
