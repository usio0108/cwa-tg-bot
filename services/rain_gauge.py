import asyncio
import math
from datetime import datetime, timedelta
from typing import NamedTuple
from config.settings import CWA_S3_BASE_URL
from services.cwa_grid import fetch_dataset

GAUGE_URL = f"{CWA_S3_BASE_URL}/O-A0002-001.json"  # about 1,200 stations, every 10 minutes
MAX_KM = 5
MAX_AGE = timedelta(minutes=40)


class Gauge(NamedTuple):
    name: str
    lat: float
    lon: float
    time: datetime
    past_10min: float
    past_hour: float


_gauges: list[Gauge] = []


def _mm(element: dict) -> float:
    value = element["Precipitation"]
    return 0.1 if value == "T" else float(value)  # T: trace, too little to measure


def _parse(stations: list[dict]) -> list[Gauge]:
    gauges = []
    for s in stations:
        wgs84 = next(c for c in s["GeoInfo"]["Coordinates"] if c["CoordinateName"] == "WGS84")
        gauge = Gauge(
            s["StationName"], float(wgs84["StationLatitude"]), float(wgs84["StationLongitude"]),
            datetime.fromisoformat(s["ObsTime"]["DateTime"]),
            _mm(s["RainfallElement"]["Past10Min"]), _mm(s["RainfallElement"]["Past1hr"]),
        )
        if gauge.past_10min >= 0 and gauge.past_hour >= 0:  # negative: broken or missing
            gauges.append(gauge)
    return gauges


async def update() -> None:
    dataset = await asyncio.to_thread(fetch_dataset, GAUGE_URL)
    if dataset:
        _gauges[:] = _parse(dataset["Station"])


def nearest(lat: float, lon: float, now: datetime) -> tuple[Gauge, float] | None:
    """Return (gauge, distance in km), or None without a recent gauge close by."""
    def km(g: Gauge) -> float:
        return math.hypot((g.lat - lat) * 110.8, (g.lon - lon) * 111.3 * math.cos(math.radians(lat)))

    fresh = [g for g in _gauges if now - g.time < MAX_AGE]
    if not fresh:
        return None
    gauge = min(fresh, key=km)
    return (gauge, km(gauge)) if km(gauge) <= MAX_KM else None
