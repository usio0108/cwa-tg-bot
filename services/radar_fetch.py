import time
import asyncio
import requests
from datetime import datetime
from config.settings import CACHE_TTL, CWA_S3_BASE_URL

_cache: dict = {}  # {dataset_id: (image_bytes, timestamp, img_time_str, etag)}


async def fetch_radar_image(dataset_id: str):
    if dataset_id in _cache:
        img_bytes, timestamp, img_time_str, _ = _cache[dataset_id]
        if time.time() - timestamp < CACHE_TTL:
            print(f"  [快取命中] {dataset_id} (已快取 {time.time() - timestamp:.0f} 秒)")
            return img_bytes, img_time_str
    return await refresh_radar_image(dataset_id)


async def refresh_radar_image(dataset_id: str):
    """Get the newest image. Downloads it only if it has changed."""
    try:
        s3_img_url = f"{CWA_S3_BASE_URL}/{dataset_id}.png"
        s3_json_url = f"{CWA_S3_BASE_URL}/{dataset_id}.json"

        cached = _cache.get(dataset_id)
        headers = {"If-None-Match": cached[3]} if cached else {}
        img_response = await asyncio.to_thread(requests.get, s3_img_url, headers=headers, timeout=15)
        if cached and img_response.status_code == 304:
            _cache[dataset_id] = (cached[0], time.time(), cached[2], cached[3])
            return cached[0], cached[2]
        img_response.raise_for_status()
        img_bytes = img_response.content
        print(f"  [S3] 已下載 {s3_img_url}")

        img_time_str = "未知時間"
        try:
            json_response = await asyncio.to_thread(requests.get, s3_json_url, timeout=15)
            if json_response.status_code == 200:
                data = json_response.json()
                dt_str = data["cwaopendata"]["dataset"]["DateTime"]
                img_time_str = datetime.fromisoformat(dt_str).strftime("%Y-%m-%d %H:%M")
        except Exception as e:
            print(f"  [時間解析失敗] {e}")

        _cache[dataset_id] = (img_bytes, time.time(), img_time_str, img_response.headers["ETag"])
        return img_bytes, img_time_str

    except Exception as e:
        print(f"  [S3 失敗] {e}")
        return None, None
