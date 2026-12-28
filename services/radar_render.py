import io
from PIL import Image, ImageDraw
from pyproj import Transformer
from config.settings import (
    IMAGE_SIZE, IMAGE_CENTER_PX, PIXEL_PER_KM,
    MARKER_RADIUS, MARKER_COLOR, MARKER_OUTLINE, MARKER_OUTLINE_WIDTH,
    CROP_SIZE, DBZ_COLOR_SCALE, BLIND_ZONE_COLORS,
)

_dbz_color_to_value: dict = {color: dbz for dbz, color in enumerate(DBZ_COLOR_SCALE)}


def latlon_to_pixel(center_lat, center_lon, user_lat, user_lon):
    transformer = Transformer.from_crs(
        "EPSG:4326",
        f"+proj=aeqd +lat_0={center_lat} +lon_0={center_lon} +datum=WGS84",
        always_xy=True,
    )
    x_meters, y_meters = transformer.transform(user_lon, user_lat)
    px_x = IMAGE_CENTER_PX + (x_meters / 1000.0) * PIXEL_PER_KM
    px_y = IMAGE_CENTER_PX - (y_meters / 1000.0) * PIXEL_PER_KM
    return px_x, px_y


def match_dbz_from_color(rgb: tuple) -> int | None:
    if rgb in _dbz_color_to_value:
        return _dbz_color_to_value[rgb]

    nearest_dbz, nearest_dist = None, None
    r, g, b = rgb
    for dbz, (cr, cg, cb) in enumerate(DBZ_COLOR_SCALE):
        dist = (r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2
        if nearest_dist is None or dist < nearest_dist:
            nearest_dist, nearest_dbz = dist, dbz

    if nearest_dist is not None and nearest_dist <= 100:
        return nearest_dbz
    return None


def analyze_point_dbz(img_bytes: bytes, station: dict, user_lat: float, user_lon: float):
    px_x, px_y = latlon_to_pixel(
        station["center_lat"], station["center_lon"], user_lat, user_lon
    )
    if not (0 <= px_x < IMAGE_SIZE and 0 <= px_y < IMAGE_SIZE):
        return None, False, False

    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    x = max(0, min(IMAGE_SIZE - 1, int(round(px_x))))
    y = max(0, min(IMAGE_SIZE - 1, int(round(px_y))))
    # Strongest echo within about 1 km, so light rain next to the point is not missed
    colors = img.crop((x - 12, y - 12, x + 13, y + 13)).getcolors()
    dbz = max((d for _, color in colors if (d := match_dbz_from_color(color)) is not None), default=None)
    # Look around the point, because map lines can cover the shading
    around = img.crop((x - 3, y - 3, x + 4, y + 4)).getcolors()
    is_blind_zone = dbz is None and any(color in BLIND_ZONE_COLORS for _, color in around)
    return dbz, True, is_blind_zone


def mark_location(
    img_bytes: bytes, station: dict, user_lat: float, user_lon: float,
    crop_size: int = CROP_SIZE, radius: int = MARKER_RADIUS,
    rain_from: tuple[float, float] | None = None,
) -> bytes | None:
    """Mark the user. rain_from is the (lat, lon) of the clouds that will reach them, joined by a line."""
    px_x, px_y = latlon_to_pixel(
        station["center_lat"], station["center_lon"], user_lat, user_lon
    )
    print(f"  [標註] 像素座標: ({px_x:.1f}, {px_y:.1f})")
    if not (0 <= px_x < IMAGE_SIZE and 0 <= px_y < IMAGE_SIZE):
        print("  [警告] 座標超出雷達圖範圍！")
        return None

    img = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    r = radius
    if rain_from:
        from_x, from_y = latlon_to_pixel(station["center_lat"], station["center_lon"], *rain_from)
        for color, width in (("black", 10), ("white", 5)):
            draw.line([from_x, from_y, px_x, px_y], fill=color, width=width)
            ring = 26 + width // 2
            draw.ellipse([from_x - ring, from_y - ring, from_x + ring, from_y + ring], outline=color, width=width)
    draw.ellipse(
        [px_x - r, px_y - r, px_x + r, px_y + r],
        fill=MARKER_COLOR, outline=MARKER_OUTLINE, width=MARKER_OUTLINE_WIDTH,
    )

    half = crop_size // 2
    left = max(0, min(IMAGE_SIZE - crop_size, int(px_x) - half))
    top = max(0, min(IMAGE_SIZE - crop_size, int(px_y) - half))
    img_cropped = img.crop((left, top, left + crop_size, top + crop_size))

    output = io.BytesIO()
    img_cropped.convert("RGB").save(output, format="PNG")
    return output.getvalue()
