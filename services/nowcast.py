import asyncio
import io
import math
from collections import deque
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Callable, NamedTuple
import cv2
import numpy as np
from PIL import Image
from config.settings import (
    BLIND_ZONE_COLORS, CWA_S3_BASE_URL, DBZ_COLOR_SCALE, IMAGE_CENTER_PX, IMAGE_SIZE,
    PIXEL_PER_KM, RADAR_BACKUP_ORDER, RADAR_STATIONS, TAIPEI, station_key_for,
)
from services.cwa_grid import CELL_DEG, fetch_grid, to_cell
from services.radar_fetch import refresh_radar_image
from services.radar_render import latlon_to_pixel
from services.rain_text import describe_forecast

RAIN_DBZ = 15
MIN_STEP = timedelta(minutes=4)  # over shorter steps clouds move about one cell, too little to measure speed
MOTION_RADIUS_KM = 50  # how far away echoes still say how clouds move here
MIN_ECHO_KM2 = 35
TREND_RADIUS_KM = 15
MIN_TREND_KM2 = 17
COMPASS = ("北", "東北", "東", "東南", "南", "西南", "西", "西北")


class Prediction(NamedTuple):
    dbz: float
    data_time: datetime
    east_kmh: float | None  # None when there are no echoes nearby to track
    north_kmh: float | None
    trend: str | None


class Tracker:
    """Follows echoes over recent frames of one radar product. Row 0 is in the south."""

    def __init__(
        self, km_per_row: float, km_per_col: float, locate: Callable[[float, float], tuple[int, int]],
        history: timedelta, max_age: timedelta,
    ):
        self.km_per_row, self.km_per_col, self.locate = km_per_row, km_per_col, locate
        self.cell_km2 = km_per_row * km_per_col
        self.history, self.max_age = history, max_age
        self.frames: deque[tuple[datetime, np.ndarray]] = deque()  # dBZ, 0 is no echo, NaN is not covered
        self.motion: tuple[np.ndarray, np.ndarray] | None = None  # echo weight, cells per minute * weight

    async def add(self, time: datetime, grid: np.ndarray) -> None:
        if self.frames and time <= self.frames[-1][0]:
            return
        if len(self.frames) > 1 and self.frames[-1][0] - self.frames[-2][0] < MIN_STEP:
            self.frames.pop()  # keep the newest frame, but space out the older ones
        self.frames.append((time, grid))
        while time - self.frames[0][0] > self.history:
            self.frames.popleft()
        self.motion = await asyncio.to_thread(self._estimate_motion, list(self.frames))

    def _estimate_motion(self, frames: list) -> tuple[np.ndarray, np.ndarray] | None:
        steps = [(a, b) for a, b in pairwise(frames) if b[0] - a[0] >= MIN_STEP]
        if not steps:
            return None
        weight = np.zeros(frames[0][1].shape, np.float32)
        flow_sum = np.zeros((*weight.shape, 2), np.float32)
        for (t0, a), (t1, b) in steps:
            images = [
                cv2.GaussianBlur((np.clip(np.nan_to_num(g), 0, 60) * 4).astype(np.uint8), (5, 5), 0)
                for g in (a, b)
            ]
            flow = cv2.calcOpticalFlowFarneback(*images, None, 0.5, 4, 25, 3, 7, 1.5, 0)
            echo = (a >= RAIN_DBZ).astype(np.float32)
            weight += echo
            flow_sum += flow * echo[..., None] / ((t1 - t0).total_seconds() / 60)
        return weight, flow_sum

    def _window(self, grid: np.ndarray, row: float, col: float, radius_km: float) -> np.ndarray:
        r, c = round(row), round(col)
        dr, dc = max(1, round(radius_km / self.km_per_row)), max(1, round(radius_km / self.km_per_col))
        return grid[max(0, r - dr):max(0, r + dr + 1), max(0, c - dc):max(0, c + dc + 1)]

    def _dbz_at(self, grid: np.ndarray, row: float, col: float) -> float | None:
        """Strongest echo within about 1 km, or None where the radar cannot see."""
        r, c = round(row), round(col)
        if not (0 <= r < grid.shape[0] and 0 <= c < grid.shape[1]) or np.isnan(grid[r, c]):
            return None
        return float(np.nanmax(self._window(grid, row, col, 1)))

    def _motion_at(self, row: int, col: int) -> tuple[float, float] | None:
        """Cloud motion as (cols, rows) per minute, averaged over nearby echoes."""
        echo_weight, flow_sum = self.motion
        rows, cols = np.ogrid[:echo_weight.shape[0], :echo_weight.shape[1]]
        km2 = ((rows - row) * self.km_per_row) ** 2 + ((cols - col) * self.km_per_col) ** 2
        nearness = echo_weight.astype(bool) * np.exp(-km2 / (2 * MOTION_RADIUS_KM ** 2))
        total = float((echo_weight * nearness).sum())
        if total * self.cell_km2 < MIN_ECHO_KM2:
            return None
        east, north = (flow_sum * nearness[..., None]).sum(axis=(0, 1)) / total
        return float(east), float(north)

    def current_dbz(self, lat: float, lon: float, now: datetime) -> float | None:
        """None without fresh data or where the radar cannot see."""
        if not self.frames or now - self.frames[-1][0] > self.max_age:
            return None
        return self._dbz_at(self.frames[-1][1], *self.locate(lat, lon))

    def predict(self, lat: float, lon: float, now: datetime, minutes: int) -> Prediction | None:
        """Move the newest echoes along their motion. None if the data is too old, too little or does not cover it."""
        current = self.current_dbz(lat, lon, now)
        if current is None or self.motion is None:
            return None
        data_time, latest = self.frames[-1]
        row, col = self.locate(lat, lon)
        motion = self._motion_at(row, col)
        if motion is None:
            return Prediction(current, data_time, None, None, None)

        east, north = motion
        # Radar data is already several minutes old, so the echoes travel for longer than the user asked
        travel = (now - data_time).total_seconds() / 60 + minutes
        from_row, from_col = row - north * travel, col - east * travel
        dbz = self._dbz_at(latest, from_row, from_col)
        if dbz is None:
            return None
        return Prediction(
            dbz, data_time, east * self.km_per_col * 60, north * self.km_per_row * 60,
            self._trend(from_row, from_col, east, north),
        )

    def _trend(self, row: float, col: float, east: float, north: float) -> str | None:
        """Follow the same cloud back to the oldest frame to see whether it grew."""
        (first_time, first), (last_time, last) = self.frames[0], self.frames[-1]
        age = (last_time - first_time).total_seconds() / 60
        after, before = (
            (self._window(grid, r, c, TREND_RADIUS_KM) >= RAIN_DBZ).sum() * self.cell_km2
            for grid, r, c in ((last, row, col), (first, row - north * age, col - east * age))
        )
        if max(before, after) < MIN_TREND_KM2:
            return None
        return "增強" if after > before * 1.25 else "減弱" if after < before * 0.8 else "大致不變"


# 7-radar composite: no blind zones over Taiwan, but only every 10 minutes and published late
COMPOSITE_URL = f"{CWA_S3_BASE_URL}/O-A0059-001.json"
COMPOSITE_ROWS, COMPOSITE_COLS = 881, 921
composite = Tracker(
    CELL_DEG * 110.8, CELL_DEG * 111.3 * math.cos(math.radians(23.7)),
    lambda lat, lon: to_cell(lat, lon, 18.0, 115.0),
    history=timedelta(minutes=45), max_age=timedelta(minutes=40),
)

# Single-station images: newer and more frequent, but with large blind zones
BLOCK_PX = 8
STATION_CELLS = IMAGE_SIZE // BLOCK_PX
RANGE_PX = 1780  # stay inside the range circle, the color legend is outside it


def _station_locator(station: dict) -> Callable[[float, float], tuple[int, int]]:
    def locate(lat: float, lon: float) -> tuple[int, int]:
        x, y = latlon_to_pixel(station["center_lat"], station["center_lon"], lat, lon)
        return STATION_CELLS - 1 - math.floor(y / BLOCK_PX), math.floor(x / BLOCK_PX)
    return locate


stations = {
    key: Tracker(
        BLOCK_PX / PIXEL_PER_KM, BLOCK_PX / PIXEL_PER_KM, _station_locator(station),
        history=timedelta(minutes=25), max_age=timedelta(minutes=20),
    )
    for key, station in RADAR_STATIONS.items()
}


def _rgb_code(colors) -> np.ndarray:
    colors = np.asarray(colors, np.uint32)
    return colors[..., 0] << 16 | colors[..., 1] << 8 | colors[..., 2]


_scale_codes = _rgb_code(DBZ_COLOR_SCALE)
_scale_order = np.argsort(_scale_codes)
_blind_codes = _rgb_code(sorted(BLIND_ZONE_COLORS))


def image_to_grid(img_bytes: bytes) -> np.ndarray:
    """Turn a station image into dBZ per block: 0 without echo, NaN where the station cannot see."""
    step = BLOCK_PX // 2
    codes = _rgb_code(np.asarray(Image.open(io.BytesIO(img_bytes)).convert("RGB"))[step // 2::step, step // 2::step])
    found = _scale_order[np.searchsorted(_scale_codes, codes, sorter=_scale_order).clip(max=len(_scale_codes) - 1)]
    dbz = np.where(_scale_codes[found] == codes, found, 0).astype(np.float32)
    blind = np.isin(codes, _blind_codes)

    def blocks(a):
        return a.reshape(STATION_CELLS, 2, STATION_CELLS, 2)

    grid = blocks(dbz).max(axis=(1, 3))
    grid[(blocks(blind).mean(axis=(1, 3)) >= 0.5) & (grid == 0)] = np.nan
    offsets = (np.arange(STATION_CELLS) + 0.5) * BLOCK_PX - IMAGE_CENTER_PX
    grid[np.hypot(offsets[:, None], offsets[None, :]) > RANGE_PX] = np.nan
    return grid[::-1]


async def update_composite() -> None:
    fetched = await asyncio.to_thread(fetch_grid, COMPOSITE_URL, COMPOSITE_ROWS, COMPOSITE_COLS)
    if fetched:
        await composite.add(fetched[0], np.maximum(fetched[1], 0))  # -99 and -999 both mean no echo


async def update_stations() -> None:
    for key, tracker in stations.items():
        img_bytes, img_time_str = await refresh_radar_image(RADAR_STATIONS[key]["dataset_id"])
        if not img_bytes:
            continue
        try:
            time = datetime.strptime(img_time_str, "%Y-%m-%d %H:%M").replace(tzinfo=TAIPEI)
        except ValueError:  # the image time is unknown
            continue
        if not tracker.frames or time > tracker.frames[-1][0]:
            await tracker.add(time, await asyncio.to_thread(image_to_grid, img_bytes))


def predict(lat: float, lon: float, now: datetime, minutes: int) -> Prediction | None:
    """Use the first station that sees both the place and where its rain comes from, else the composite."""
    key = station_key_for(lat)
    quiet = None
    for tracker in [*(stations[k] for k in (key, *RADAR_BACKUP_ORDER[key])), composite]:
        prediction = tracker.predict(lat, lon, now, minutes)
        if prediction and prediction.east_kmh is not None:
            return prediction
        # No echoes to track: keep it, but let sources with a wider view answer first
        quiet = prediction or quiet
    return quiet


def describe_motion(p: Prediction) -> str:
    if p.east_kmh is None:
        return "附近沒有可追蹤的雨雲"
    speed = math.hypot(p.east_kmh, p.north_kmh)
    heading = COMPASS[round(math.degrees(math.atan2(p.east_kmh, p.north_kmh)) / 45) % 8]
    moving = f"雨雲往{heading}移動，時速約 {speed:.0f} 公里" if speed >= 5 else "雨雲幾乎不動"
    return moving + (f"，雨區{p.trend}" if p.trend else "")


def next_hour(lat: float, lon: float, now: datetime) -> list[tuple[int, Prediction]]:
    """Return (minutes ahead, prediction) for the next hour. Empty if there is no forecast."""
    predictions = ((m, predict(lat, lon, now, m)) for m in range(5, 61, 5))
    return [(m, p) for m, p in predictions if p]


def outlook(ahead: list[tuple[int, Prediction]]) -> str:
    """Write next_hour() as plain text for the LLM."""
    if not ahead:
        return ""
    lines = [f"{m} 分鐘後：{describe_forecast(p.dbz)}" for m, p in ahead]
    return "\n".join([*lines, describe_motion(ahead[0][1])])
