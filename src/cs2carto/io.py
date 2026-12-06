"""Locate and read a Carto export, and name versioned output files."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

Point = tuple[float, float]

GEOJSON_LAYERS: dict[str, str] = {
    "zoning": "Zoning_Boundary.json",
    "buildings": "Building_Boundary.json",
    "network": "Network_Centerline.json",
    "routes": "Route_Centerline.json",
    "poi": "POI_Location.json",
    "areas": "Area_Boundary.json",  # optional: districts / park districts
}
RASTER_LAYERS: dict[str, str] = {
    "elevation": "Elevation.tif",
    "depth": "Depth.tif",
}


class DataError(Exception):
    """A required part of the Carto export is missing or unreadable."""


class CartoData:
    """A Carto export directory with ``GeoJSON/`` and ``GeoTIFF/`` subfolders."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.geojson_dir = self.root / "GeoJSON"
        self.geotiff_dir = self.root / "GeoTIFF"

    def geojson_path(self, layer: str) -> Path:
        """Path of a vector layer by its short name (see :data:`GEOJSON_LAYERS`)."""
        return self.geojson_dir / GEOJSON_LAYERS[layer]

    def raster_path(self, layer: str) -> Path:
        """Path of a raster layer by its short name (see :data:`RASTER_LAYERS`)."""
        return self.geotiff_dir / RASTER_LAYERS[layer]

    def require(self, vectors: Iterable[str] = (), rasters: Iterable[str] = ()) -> None:
        """Raise :class:`DataError` listing every requested layer that is missing."""
        missing = [
            p
            for p in (*map(self.geojson_path, vectors), *map(self.raster_path, rasters))
            if not p.is_file()
        ]
        if not self.root.is_dir():
            raise DataError(
                f"Carto export directory not found: {self.root}\n"
                "Export your city with the Carto mod, or download carto-example-data.zip "
                "from the GitHub Releases page and unzip it, then pass the Carto/ folder "
                "with --data."
            )
        if missing:
            listing = "\n".join(f"  - {p}" for p in missing)
            raise DataError(f"Missing Carto layers:\n{listing}")

    def load_features(self, layer: str) -> list[dict[str, Any]]:
        """Read one GeoJSON layer and return its feature list."""
        path = self.geojson_path(layer)
        if not path.is_file():
            raise DataError(f"Missing Carto layer: {path}")
        started = time.time()
        with open(path, encoding="utf-8-sig") as fh:  # Carto writes a UTF-8 BOM
            feats = json.load(fh)["features"]
        log.info("read %s: %d features (%.1fs)", path.name, len(feats), time.time() - started)
        return feats


def rings_of(geometry: dict[str, Any] | None) -> list[list[Point]]:
    """Outer rings of a Polygon/MultiPolygon as ``(x, y)`` lists (z dropped)."""
    if not geometry:
        return []
    gtype, coords = geometry.get("type"), geometry.get("coordinates")
    if gtype == "Polygon":
        return [[(p[0], p[1]) for p in coords[0]]] if coords else []
    if gtype == "MultiPolygon":
        return [[(p[0], p[1]) for p in poly[0]] for poly in coords if poly]
    return []


def lines_of(geometry: dict[str, Any] | None) -> list[list[Point]]:
    """Parts of a LineString/MultiLineString as ``(x, y)`` lists (z dropped)."""
    if not geometry:
        return []
    gtype, coords = geometry.get("type"), geometry.get("coordinates")
    if gtype == "LineString":
        return [[(p[0], p[1]) for p in coords]] if coords else []
    if gtype == "MultiLineString":
        return [[(p[0], p[1]) for p in line] for line in coords if line]
    return []


_VERSION_RE = re.compile(r"^map_[A-Za-z0-9_]+_v(\d+)\.png$")


def next_version(out_dir: str | Path) -> int:
    """Next free ``vN`` for ``map_*_vN.png`` files in ``out_dir``.

    Every run writes a new version number so earlier renders are never
    overwritten.
    """
    versions = [
        int(m.group(1))
        for p in Path(out_dir).glob("map_*_v*.png")
        if (m := _VERSION_RE.match(p.name))
    ]
    return max(versions, default=0) + 1
