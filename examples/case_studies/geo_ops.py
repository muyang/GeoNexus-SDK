"""Small raster and vector helpers used by the handlers of cases 4 and 5 (needs the `geo` extra)."""

from __future__ import annotations

import numpy as np
import rasterio
from pyproj import Geod
from rasterio.features import rasterize
from rasterio.transform import Affine
from shapely.geometry import shape

GEOD = Geod(ellps="WGS84")


def area_km2(geometry: dict) -> float:
    return abs(GEOD.geometry_area_perimeter(shape(geometry))[0]) / 1e6


def coverage(geometry: dict, transform: Affine, shape_: tuple[int, int], k: int = 10) -> np.ndarray:
    """Share of each cell inside the polygon, from a k x k supersample (sums stay exact for counts)."""
    fine = rasterize(
        [(geometry, 1)],
        out_shape=(shape_[0] * k, shape_[1] * k),
        transform=transform * Affine.scale(1 / k),
        fill=0,
        dtype="uint8",
        all_touched=False,
    )
    return fine.reshape(shape_[0], k, shape_[1], k).mean(axis=(1, 3))


def zonal_sum(tif_path, features: list[dict], key: str) -> dict[str, float]:
    """Sum of a count raster (e.g. people) inside each polygon, weighted by cell coverage."""
    with rasterio.open(tif_path) as src:
        a = src.read(1, masked=True).filled(0).astype("float64")
        return {
            f["properties"][key]: float((a * coverage(f["geometry"], src.transform, a.shape)).sum())
            for f in features
        }
