from datetime import datetime
import numpy as np
import requests

CELL_DEG = 0.0125
# CWA grids use TWD67. Shift from WGS84 in Taiwan, about 850 m (pyproj has no exact TWD67 transform built in)
TWD67_LAT_SHIFT, TWD67_LON_SHIFT = 0.0018, -0.0081

_etags: dict[str, str] = {}


def fetch_dataset(url: str) -> dict | None:
    """Return the dataset part of a CWA file, or None if the file has not changed since the last call."""
    headers = {"If-None-Match": _etags[url]} if url in _etags else {}
    response = requests.get(url, headers=headers, timeout=30)
    if response.status_code == 304:
        return None
    response.raise_for_status()
    dataset = response.json()["cwaopendata"]["dataset"]
    _etags[url] = response.headers["ETag"]
    return dataset


def fetch_grid(url: str, rows: int, cols: int) -> tuple[datetime, np.ndarray] | None:
    """Return (data time, grid with row 0 in the south), or None if the file has not changed."""
    dataset = fetch_dataset(url)
    if dataset is None:
        return None
    data_time = datetime.fromisoformat(dataset["datasetInfo"]["parameterSet"]["DateTime"])
    # reshape raises ValueError if the grid size ever changes
    grid = np.array(dataset["contents"]["content"].split(","), dtype=np.float32).reshape(rows, cols)
    return data_time, grid


def to_cell(lat: float, lon: float, start_lat: float, start_lon: float) -> tuple[int, int]:
    """WGS84 position to (row, col). The result can be outside the grid."""
    return (
        round((lat + TWD67_LAT_SHIFT - start_lat) / CELL_DEG),
        round((lon + TWD67_LON_SHIFT - start_lon) / CELL_DEG),
    )
