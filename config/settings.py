from datetime import timedelta, timezone

TAIPEI = timezone(timedelta(hours=8))

# Radar stations (dataset ID, station name, center longitude, center latitude)
RADAR_STATIONS = {
    "north": {
        "dataset_id": "O-A0084-001",
        "name": "北部(樹林)",
        "center_lon": 121.400,
        "center_lat": 25.000,
    },
    "central": {
        "dataset_id": "O-A0084-002",
        "name": "中部(南屯)",
        "center_lon": 120.579,
        "center_lat": 24.144,
    },
    "south": {
        "dataset_id": "O-A0084-003",
        "name": "南部(林園)",
        "center_lon": 120.379,
        "center_lat": 22.526,
    },
}

# Latitude boundaries used to pick a region
REGION_LAT_BOUNDARIES = {
    "north": 24.6,   # lat > 24.6: north
    "central": 23.3, # 23.3 < lat <= 24.6: central
    # lat <= 23.3: south
}

IMAGE_SIZE = 3600           # radar images are 3600 x 3600 px
IMAGE_CENTER_PX = 1800      # 3600 / 2
PIXEL_PER_KM = 11.96        # pixels per kilometer

CACHE_TTL = 300  # 5 minutes

CWA_S3_BASE_URL = "https://cwaopendata.s3.ap-northeast-1.amazonaws.com/Observation"
CWA_S3_FORECAST_URL = "https://cwaopendata.s3.ap-northeast-1.amazonaws.com/Forecast"

# Marker style
MARKER_RADIUS = 3      # red dot radius (px)
MARKER_COLOR = "red"
MARKER_OUTLINE = "white"
MARKER_OUTLINE_WIDTH = 1

FORECAST_CROP_SIZE = 1200  # crop size (px) for forecasts, about 100 km
CROP_SIZE = 450  # crop size (px), centered on the user's location

# dBZ color scale (the index is the dBZ value)
DBZ_COLOR_SCALE = [
    (0, 255, 255), (0, 236, 255), (0, 218, 255), (0, 200, 255), (0, 182, 255),
    (0, 163, 255), (0, 145, 255), (0, 127, 255), (0, 109, 255), (0, 91, 255),
    (0, 72, 255), (0, 54, 255), (0, 36, 255), (0, 18, 255), (0, 0, 255),
    (0, 255, 0), (0, 244, 0), (0, 233, 0), (0, 222, 0), (0, 211, 0),
    (0, 200, 0), (0, 190, 0), (0, 180, 0), (0, 170, 0), (0, 160, 0),
    (0, 150, 0), (51, 171, 0), (102, 192, 0), (153, 213, 0), (204, 234, 0),
    (255, 255, 0), (255, 244, 0), (255, 233, 0), (255, 222, 0), (255, 211, 0),
    (255, 200, 0), (255, 184, 0), (255, 168, 0), (255, 152, 0), (255, 136, 0),
    (255, 120, 0), (255, 96, 0), (255, 72, 0), (255, 48, 0), (255, 24, 0),
    (255, 0, 0), (244, 0, 0), (233, 0, 0), (222, 0, 0), (211, 0, 0),
    (200, 0, 0), (190, 0, 0), (180, 0, 0), (170, 0, 0), (160, 0, 0),
    (150, 0, 0), (171, 0, 51), (192, 0, 102), (213, 0, 153), (234, 0, 204),
    (255, 0, 255), (234, 0, 255), (213, 0, 255), (192, 0, 255), (171, 0, 255),
    (150, 0, 255),
]

# Shading over areas one station cannot see (sea, land)
BLIND_ZONE_COLORS = {(231, 236, 241), (210, 215, 220)}

# Backup station order when a location is in one station's blind zone
RADAR_BACKUP_ORDER = {
    "north": ["central", "south"],
    "central": ["north", "south"],
    "south": ["central", "north"],
}


def station_key_for(lat: float) -> str:
    if lat > REGION_LAT_BOUNDARIES["north"]:
        return "north"
    elif lat > REGION_LAT_BOUNDARIES["central"]:
        return "central"
    else:
        return "south"
