"""Land/sea mask (see ../make_land_mask.py): lets the bundling keep the trajectories off the land."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

OFFSHORE = 0.05  # share of the distance to the shore added beyond it
MASK = Path(__file__).resolve().parent / "data" / "land_mask.npz"


@lru_cache(maxsize=1)
def _load():
    data = np.load(MASK)
    shape = tuple(int(s) for s in data["shape"])
    land = np.unpackbits(data["bits"], count=shape[0] * shape[1]).reshape(shape).astype(bool)
    return land, float(data["lon0"]), float(data["lat1"]), float(data["step"])


def on_land(lon, lat) -> np.ndarray:
    """True where (lon, lat) falls on land. Outside the mask counts as sea."""
    land, lon0, lat1, step = _load()
    col = np.floor((np.asarray(lon, float) - lon0) / step).astype(int)
    row = np.floor((lat1 - np.asarray(lat, float)) / step).astype(int)
    inside = (col >= 0) & (col < land.shape[1]) & (row >= 0) & (row < land.shape[0])
    out = np.zeros(np.shape(col), dtype=bool)
    out[inside] = land[row[inside], col[inside]]
    return out


@lru_cache(maxsize=8)
def _tree(lat0: float):
    centres = _shore()
    return cKDTree(np.column_stack([centres[:, 0] * np.cos(np.radians(lat0)), centres[:, 1]]))


@lru_cache(maxsize=1)
def _shore():
    """Centres (lon, lat) of the sea cells touching land."""
    land, lon0, lat1, step = _load()
    pad = np.pad(land, 1, constant_values=False)
    touching = (pad[:-2, 1:-1] | pad[2:, 1:-1] | pad[1:-1, :-2] | pad[1:-1, 2:]) & ~land
    rows, cols = np.nonzero(touching)
    centres = np.column_stack([lon0 + (cols + 0.5) * step, lat1 - (rows + 0.5) * step])
    return centres


def to_sea(lon, lat, lat0: float):
    """(lon, lat) with the points that are on land moved to the nearest sea cell touching the coast (the others stay), a little beyond it (``OFFSHORE``).
    Distances are measured on the plane of ``bundling.to_plane`` (longitude scaled by cos(lat0))."""
    lon, lat = np.array(lon, float), np.array(lat, float)
    wet = on_land(lon, lat)
    if wet.any():
        centres = _shore()
        tree = _tree(round(lat0, 1))
        cos0 = np.cos(np.radians(round(lat0, 1)))
        _, nearest = tree.query(np.column_stack([lon[wet] * cos0, lat[wet]]))
        # the nearest shore cell, plus a little further out to sea along the same line: distinct points stay distinct
        # (a snap onto the cell centre alone would stack them, and the layout needs distance between nodes)
        c = centres[nearest]
        lon[wet], lat[wet] = c[:, 0] + OFFSHORE * (c[:, 0] - lon[wet]), c[:, 1] + OFFSHORE * (c[:, 1] - lat[wet])
    return lon, lat
