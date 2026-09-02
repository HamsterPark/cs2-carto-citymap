"""Water, hillshade and terrain layers from Carto's GeoTIFFs.

Carto writes the rasters in a UTM projection while the GeoJSON layers are
in EPSG:4326, so every raster is reprojected to EPSG:4326 on read.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from matplotlib.colors import LightSource

from .io import CartoData
from .style import WATER, hex_to_rgb

Extent = list[float]
"""``[left, right, bottom, top]`` in degrees, as matplotlib's ``imshow`` wants it."""


@contextlib.contextmanager
def _quiet_gdal() -> Iterator[None]:
    """Silence GDAL's complaint about the trailing directory pointer in Carto's TIFFs.

    Carto's GeoTIFFs end with a next-directory offset that points nowhere;
    GDAL logs an error for it on every open but reads the image itself
    without trouble. Genuine read failures still raise exceptions.
    """
    logger = logging.getLogger("rasterio._env")
    level = logger.level
    logger.setLevel(logging.CRITICAL)
    try:
        yield
    finally:
        logger.setLevel(level)


@dataclass
class Raster:
    """A single-band raster in EPSG:4326."""

    data: np.ndarray
    nodata: float | None
    transform: object
    extent: Extent

    @property
    def valid(self) -> np.ndarray:
        """Boolean mask of cells that hold data."""
        if self.nodata is None:
            return ~np.isnan(self.data)
        return self.data != self.nodata


def read_wgs84(
    path: str | Path,
    resampling: str = "nearest",
    like: Raster | None = None,
) -> Raster:
    """Read band 1 of a GeoTIFF reprojected to EPSG:4326.

    With ``like`` the raster is warped onto that raster's grid instead of
    its own default grid, so the two can be combined cell by cell. Rasters
    without a declared nodata value use NaN.
    """
    import rasterio
    from rasterio.transform import array_bounds
    from rasterio.warp import Resampling, calculate_default_transform, reproject

    with _quiet_gdal(), rasterio.open(path) as src:
        if like is None:
            transform, width, height = calculate_default_transform(
                src.crs, "EPSG:4326", src.width, src.height, *src.bounds
            )
        else:
            transform = like.transform
            height, width = like.data.shape
        nodata = src.nodata
        fill = np.nan if nodata is None else nodata
        data = np.full((height, width), fill, dtype="float32")
        reproject(
            rasterio.band(src, 1),
            data,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=transform,
            dst_crs="EPSG:4326",
            dst_nodata=fill,
            resampling=getattr(Resampling, resampling),
        )
    left, bottom, right, top = array_bounds(height, width, transform)
    return Raster(data, nodata, transform, [left, right, bottom, top])


def water_rgba(data: CartoData) -> tuple[np.ndarray, Extent]:
    """Opaque water colour wherever the depth raster has data."""
    depth = read_wgs84(data.raster_path("depth"), "nearest")
    rgba = np.zeros((*depth.data.shape, 4))
    rgba[depth.valid] = (*hex_to_rgb(WATER), 1.0)
    return rgba, depth.extent


def hillshade_rgba(data: CartoData, strength: float = 0.18) -> tuple[np.ndarray, Extent]:
    """Very faint terrain shading (dark side only) to lay over the land.

    The depth raster is warped onto the elevation grid so water is left
    unshaded.
    """
    elev = read_wgs84(data.raster_path("elevation"), "bilinear")
    depth = read_wgs84(data.raster_path("depth"), "nearest", like=elev)
    valid = elev.valid
    low = float(np.nanmin(elev.data[valid])) if np.any(valid) else 0.0
    filled = np.where(valid, elev.data, low)
    shade = LightSource(azdeg=315, altdeg=45).hillshade(filled, vert_exag=2.0, dx=7, dy=7)
    rgba = np.zeros((*elev.data.shape, 4))
    alpha = (1.0 - shade) * strength
    alpha[depth.valid] = 0.0
    rgba[..., 3] = alpha
    return rgba, elev.extent


def terrain_rgb(data: CartoData) -> tuple[np.ndarray, Extent]:
    """Colour-ramped, hillshaded elevation for the stand-alone terrain maps."""
    import matplotlib.pyplot as plt

    elev = read_wgs84(data.raster_path("elevation"), "bilinear")
    arr = np.where(elev.valid, elev.data, np.nan)
    low = float(np.nanmin(arr))
    rgb = LightSource(azdeg=315, altdeg=45).shade(
        np.nan_to_num(arr, nan=low), cmap=plt.cm.terrain, blend_mode="soft", vert_exag=3
    )
    return rgb, elev.extent
