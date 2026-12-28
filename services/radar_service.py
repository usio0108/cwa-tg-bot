import io
import math
from datetime import datetime
from PIL import Image  # noqa: F401 (used via io in get_region_radar)
from config.settings import RADAR_STATIONS, RADAR_BACKUP_ORDER, FORECAST_CROP_SIZE, TAIPEI, station_key_for
from services import nowcast, rain_gauge
from services.radar_fetch import fetch_radar_image
from services.radar_render import analyze_point_dbz, mark_location
from services.rain_text import describe_now



class RadarService:

    async def _pick_image(self, lat, lon):
        """Return (station, image, image time, dbz, is_blind) from the first station that can see the place."""
        key = station_key_for(lat)
        blind = None
        for station_key in [key, *RADAR_BACKUP_ORDER[key]]:
            station = RADAR_STATIONS[station_key]
            img_bytes, img_time_str = await fetch_radar_image(station["dataset_id"])
            if not img_bytes:
                continue
            dbz, in_range, is_blind = analyze_point_dbz(img_bytes, station, lat, lon)
            if in_range and not is_blind:
                return station, img_bytes, img_time_str, dbz, False
            if in_range and blind is None:
                blind = station, img_bytes, img_time_str, None, True
        return blind

    async def get_marked_radar(self, lat, lon):
        picked = await self._pick_image(lat, lon)
        if not picked:
            return None, None, None
        station, img_bytes, img_time_str, dbz, is_blind = picked
        print(f"[雷達] 使用者座標 ({lat}, {lon}) → {station['name']}{'（盲區）' if is_blind else ''}")

        now = datetime.now(TAIPEI)
        if is_blind:
            # No single station sees this place, but the 7-radar composite may
            dbz = nowcast.composite.current_dbz(lat, lon, now)
        else:
            dbz = dbz or 0
        rain_desc = describe_now(dbz, rain_gauge.nearest(lat, lon, now))
        marked = mark_location(img_bytes, station, lat, lon)
        return (marked, img_time_str, rain_desc) if marked else (None, None, None)

    async def get_forecast_radar(self, lat, lon, prediction, target):
        """Return the newest image with a line from where the clouds are now to the user."""
        picked = await self._pick_image(lat, lon)
        if not picked:
            return None
        station, img_bytes, img_time_str, _, _ = picked
        rain_from = None
        if prediction.east_kmh is not None:
            try:
                image_time = datetime.strptime(img_time_str, "%Y-%m-%d %H:%M").replace(tzinfo=TAIPEI)
            except ValueError:  # the image time is unknown
                image_time = datetime.now(TAIPEI)
            hours = (target - image_time).total_seconds() / 3600
            rain_from = (
                lat - prediction.north_kmh * hours / 110.8,
                lon - prediction.east_kmh * hours / (111.3 * math.cos(math.radians(lat))),
            )
        return mark_location(img_bytes, station, lat, lon, FORECAST_CROP_SIZE, 10, rain_from)

    async def get_region_radar(self, region_key):
        if region_key not in RADAR_STATIONS:
            return None, None

        station = RADAR_STATIONS[region_key]
        img_bytes, img_time_str = await fetch_radar_image(station["dataset_id"])
        if not img_bytes:
            return None, None

        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        output = io.BytesIO()
        img.save(output, format="PNG")
        return output.getvalue(), img_time_str
