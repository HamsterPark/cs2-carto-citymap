"""Cut a small, self-contained Carto export out of a full one.

The result has the same layout as a real export (``GeoJSON/`` and
``GeoTIFF/``) but only keeps the features inside a bounding box, the
properties the renderer reads, and a window of each raster. It is used as
the end-to-end test fixture in ``tests/fixtures/carto-mini``.

Example::

    python scripts/make_fixture.py --data Carto --out tests/fixtures/carto-mini

The default bounding box is a 660 m square at the centre of the example
city (Carto georeferences the map at 0° N, 0° E) with elevated roads, a
metro station, bus and tram stops, schools, a fire station, signature
buildings and a stretch of water.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

GEOJSON_KEEP = {
    "Zoning_Boundary.json": ("Zoning", "Density", "Name"),
    "Building_Boundary.json": ("Object", "Category", "Zoning", "Zone", "Level", "Asset"),
    "Network_Centerline.json": ("Object", "Category", "Form", "Elevation", "Width", "Asset"),
    "Route_Centerline.json": ("Object", "Transport", "Route", "Name"),
    "POI_Location.json": ("Object", "Category", "Name"),
}
RASTERS = ("Elevation.tif", "Depth.tif")
DEFAULT_BBOX = (0.0, 0.0, 0.006, 0.006)  # lon0, lat0, lon1, lat1


def inside(pt: list[float], bbox: tuple[float, float, float, float]) -> bool:
    return bbox[0] <= pt[0] <= bbox[2] and bbox[1] <= pt[1] <= bbox[3]


def rounded(pt: list[float], ndigits: int) -> list[float]:
    return [round(pt[0], ndigits), round(pt[1], ndigits)]


def clip_line(
    coords: list[list[float]], bbox: tuple[float, float, float, float]
) -> list[list[list[float]]]:
    """Runs of consecutive vertices inside ``bbox`` (each becomes its own line)."""
    runs: list[list[list[float]]] = []
    current: list[list[float]] = []
    for pt in coords:
        if inside(pt, bbox):
            current.append(pt)
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    return [r for r in runs if len(r) >= 2]


def crop_geojson(src: Path, dst: Path, keep: tuple[str, ...], bbox, ndigits: int) -> int:
    with open(src, encoding="utf-8-sig") as fh:
        feats = json.load(fh)["features"]
    out = []
    for ft in feats:
        geom = ft.get("geometry") or {}
        gtype, coords = geom.get("type"), geom.get("coordinates")
        props = {k: ft["properties"].get(k) for k in keep if k in ft["properties"]}
        if gtype == "Point":
            if inside(coords, bbox):
                out.append(
                    {
                        "type": "Feature",
                        "properties": props,
                        "geometry": {"type": "Point", "coordinates": rounded(coords, ndigits)},
                    }
                )
        elif gtype == "Polygon":
            ring = coords[0] if coords else []
            if ring and all(inside(p, bbox) for p in ring):
                out.append(
                    {
                        "type": "Feature",
                        "properties": props,
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [[rounded(p, ndigits) for p in ring]],
                        },
                    }
                )
        elif gtype == "LineString":
            for run in clip_line(coords, bbox):
                out.append(
                    {
                        "type": "Feature",
                        "properties": props,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [rounded(p, ndigits) for p in run],
                        },
                    }
                )
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "w", encoding="utf-8") as fh:
        json.dump(
            {"type": "FeatureCollection", "features": out},
            fh,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    return len(out)


def crop_raster(src: Path, dst: Path, bbox) -> tuple[int, int]:
    import rasterio
    from rasterio.warp import transform_bounds
    from rasterio.windows import from_bounds

    with rasterio.open(src) as ds:
        left, bottom, right, top = transform_bounds(
            "EPSG:4326", ds.crs, bbox[0], bbox[1], bbox[2], bbox[3]
        )
        window = from_bounds(left, bottom, right, top, ds.transform).round_offsets().round_lengths()
        data = ds.read(1, window=window)
        profile = ds.profile
        profile.update(
            height=data.shape[0],
            width=data.shape[1],
            transform=ds.window_transform(window),
            compress="deflate",
            tiled=False,
        )
        profile.pop("blockxsize", None)
        profile.pop("blockysize", None)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(dst, "w", **profile) as out:
        out.write(data, 1)
    return data.shape


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--data", default="Carto", help="full Carto export (default: ./Carto)")
    parser.add_argument(
        "--out", default="tests/fixtures/carto-mini", help="fixture directory to write"
    )
    parser.add_argument(
        "--bbox",
        nargs=4,
        type=float,
        default=DEFAULT_BBOX,
        metavar=("LON0", "LAT0", "LON1", "LAT1"),
    )
    parser.add_argument(
        "--digits", type=int, default=6, help="coordinate decimals to keep (6 is about 0.1 m)"
    )
    args = parser.parse_args(argv)

    data, out, bbox = Path(args.data), Path(args.out), tuple(args.bbox)
    total = 0
    for name, keep in GEOJSON_KEEP.items():
        n = crop_geojson(data / "GeoJSON" / name, out / "GeoJSON" / name, keep, bbox, args.digits)
        size = os.path.getsize(out / "GeoJSON" / name)
        total += size
        print(f"{name:28s} {n:6d} features  {size / 1024:7.0f} KB")
    for name in RASTERS:
        shape = crop_raster(data / "GeoTIFF" / name, out / "GeoTIFF" / name, bbox)
        size = os.path.getsize(out / "GeoTIFF" / name)
        total += size
        print(f"{name:28s} {shape[1]}x{shape[0]} px  {size / 1024:7.0f} KB")
    print(f"total {total / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
