import re
import time
import asyncio
import threading
from functools import lru_cache
import requests

# Usage policy (max 1 request per second, cache results, show attribution):
# https://operations.osmfoundation.org/policies/nominatim/
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "tw-rain-radar-telegram-bot/1.0"
MIN_INTERVAL = 1.1  # seconds

_rate_lock = threading.Lock()
_last_request = 0.0


def _wait_turn():
    global _last_request
    with _rate_lock:
        time.sleep(max(0.0, _last_request + MIN_INTERVAL - time.monotonic()))
        _last_request = time.monotonic()


def _candidates(place: str) -> list[str]:
    # OSM has few Taiwan house numbers, so fall back to the lane, then the road
    without_number = re.sub(r"\s*\d+(?:\s*[-之]\s*\d+)?\s*號.*$", "", place)
    road_only = re.sub(r"\s*\d+\s*[巷弄].*$", "", without_number)
    return [q for q in dict.fromkeys([place, without_number, road_only]) if q]


@lru_cache(maxsize=1024)
def _search(query: str) -> tuple[float, float, str] | None:
    _wait_turn()
    response = requests.get(
        NOMINATIM_URL,
        params={
            "q": query,
            "format": "jsonv2",
            "countrycodes": "tw",
            "accept-language": "zh-TW",
            "limit": 1,
        },
        headers={"User-Agent": USER_AGENT},
        timeout=8,
    )
    response.raise_for_status()
    results = response.json()
    if not results:
        return None
    top = results[0]
    return float(top["lat"]), float(top["lon"]), top["display_name"]


async def geocode(place: str) -> tuple[float, float, str] | None:
    """Return (lat, lon, matched place name), or None if not found. Raises requests.RequestException on outage."""
    for query in _candidates(place.strip()):
        found = await asyncio.to_thread(_search, query)
        if found:
            return found
    return None
