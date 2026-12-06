"""Draw the base city map, its thematic overlays and the terrain maps.

Importing this module selects matplotlib's non-interactive ``Agg`` backend.
"""

from __future__ import annotations

import collections
import logging
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle
from matplotlib.path import Path as MplPath
from matplotlib.textpath import TextPath
from matplotlib.transforms import Affine2D

from . import classify
from .io import CartoData, lines_of, next_version, rings_of
from .layers import LayerResult, RoadFeature, compute_road_layers, merge_pts
from .raster import Extent, hillshade_rgba, terrain_rgb, water_rgba
from .style import (
    BUTT_CAP_CLASSES,
    FIGSIZE,
    LAND,
    MARKER_SCALE,
    ROAD,
    ROAD_CLASSES,
    ROAD_LAYER_ZORDER,
    ROUTE_DASH,
    ROUTE_PALETTE,
    SIGNATURE_COLOURS,
    SIGNATURE_EDGE,
    WIDTH_SCALE,
    darken,
)

log = logging.getLogger(__name__)

Point = tuple[float, float]
Line = list[Point]

OVERLAY_MAPS: tuple[str, ...] = (
    "metro", "train", "rail", "tram", "bus", "shipping", "waterway", "transit", "highway", "street",
)  # fmt: skip
TERRAIN_MAPS: tuple[str, ...] = ("terrain", "terrain180")
ALL_MAPS: tuple[str, ...] = ("city", *OVERLAY_MAPS, *TERRAIN_MAPS)

TITLES: dict[str, str] = {
    "city": "Cities: Skylines 2 — City Map",
    "metro": "Metro Lines",
    "train": "Railway Lines",
    "rail": "Metro & Rail",
    "tram": "Tram Lines",
    "bus": "Bus Lines",
    "shipping": "Shipping Routes",
    "waterway": "Waterways",
    "transit": "Public Transit",
    "highway": "Highways & Arterials",
    "street": "Street Map",
    "terrain": "Cities: Skylines 2 — Terrain",
    "terrain180": "Cities: Skylines 2 — Terrain (180°)",
}

# --------------------------------------------------------------------------- #
# matplotlib configuration
# --------------------------------------------------------------------------- #

_SANS_FONTS = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
_LETTER_FONTS = ["Segoe UI", "Arial"]
_configured = False
_letter_cache: dict[str, MplPath] = {}


def _installed(candidates: Sequence[str]) -> list[str]:
    names = {f.name for f in font_manager.fontManager.ttflist}
    found = [c for c in candidates if c in names]
    return found or list(candidates[-1:])


def configure_matplotlib() -> None:
    """Set the fonts used for labels and letter badges (idempotent)."""
    global _configured
    if _configured:
        return
    matplotlib.rcParams["font.sans-serif"] = _installed(_SANS_FONTS)
    matplotlib.rcParams["axes.unicode_minus"] = False
    matplotlib.rcParams["mathtext.fontset"] = "cm"  # thin strokes for letter badges
    _configured = True


def letter_marker(char: str) -> MplPath:
    """A centred, light-weight glyph path usable as a scatter marker."""
    marker = _letter_cache.get(char)
    if marker is None:
        prop = FontProperties(family=_installed(_LETTER_FONTS), weight="light")
        path = TextPath((0, 0), char, size=1.0, prop=prop)
        box = path.get_extents()
        marker = path.transformed(
            Affine2D().translate(-(box.x0 + box.x1) / 2, -(box.y0 + box.y1) / 2)
        )
        _letter_cache[char] = marker
    return marker


# --------------------------------------------------------------------------- #
# Options and scene state
# --------------------------------------------------------------------------- #


@dataclass
class RenderOptions:
    """What to render and how."""

    maps: Sequence[str] = ALL_MAPS
    dpi: int = 300
    """Resolution of the thematic and terrain maps."""
    base_dpi: int = 600
    """Resolution of the base city map (higher so the letter badges stay crisp)."""
    fill_merge: bool = True
    """Redraw branch ends over the main road at cross-layer junctions."""
    split_elev: bool = False
    """Split strokes at elevation jumps so a road's layer can change along it."""
    preview: bool = False
    """Only write a low-resolution base map and a crop of it, for checking badges."""


@dataclass
class Scene:
    """Geometry collected while drawing the base map, reused by the overlays."""

    water_rgba: Any = None
    extent: Extent = field(default_factory=list)
    buildings: list[Line] = field(default_factory=list)
    signatures: dict[str, list[Point]] = field(
        default_factory=lambda: collections.defaultdict(list)
    )
    roads: dict[str, list[Line]] = field(default_factory=lambda: collections.defaultdict(list))
    tunnels: dict[str, list[Line]] = field(default_factory=lambda: {c: [] for c in ROAD_CLASSES})
    rail: list[Line] = field(default_factory=list)
    rail_tunnel: list[Line] = field(default_factory=list)
    subway: list[Line] = field(default_factory=list)
    tram: list[Line] = field(default_factory=list)
    pathway: list[Line] = field(default_factory=list)
    runway: list[Line] = field(default_factory=list)
    taxiway: list[Line] = field(default_factory=list)
    waterway: dict[str, list[Line]] = field(
        default_factory=lambda: {"pier": [], "narrow": [], "large": []}
    )
    markers: dict[str, list[Point]] = field(default_factory=lambda: collections.defaultdict(list))
    routes: list[dict[str, Any]] = field(default_factory=list)


def _w(width: float) -> float:
    return width * WIDTH_SCALE


def _s(size: float) -> float:
    return size * MARKER_SCALE


# --------------------------------------------------------------------------- #
# Base map
# --------------------------------------------------------------------------- #


def draw_water_and_hillshade(ax: plt.Axes, data: CartoData, scene: Scene) -> None:
    """Water fill (zorder 5) and faint hillshade (zorder 28); fixes the map extent."""
    log.info("water and hillshade")
    rgba, extent = water_rgba(data)
    ax.imshow(rgba, extent=extent, origin="upper", zorder=5, interpolation="nearest")
    shade, shade_extent = hillshade_rgba(data)
    ax.imshow(shade, extent=shade_extent, origin="upper", zorder=28, interpolation="bilinear")
    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    scene.water_rgba, scene.extent = rgba, extent


def draw_zoning(ax: plt.Axes, data: CartoData) -> None:
    """Zoning cells coloured by land use and density (zorder 10)."""
    log.info("zoning")
    by_colour: dict[str, list[Line]] = collections.defaultdict(list)
    for feat in data.load_features("zoning"):
        by_colour[classify.zone_colour(feat["properties"])].extend(rings_of(feat["geometry"]))
    for colour, polys in by_colour.items():
        ax.add_collection(PolyCollection(polys, facecolors=colour, edgecolors="none", zorder=10))


def draw_park_districts(ax: plt.Axes, data: CartoData) -> None:
    """Park-district boundaries from the optional ``Area_Boundary`` layer.

    A faint green tint under the buildings (zorder 11) and a dashed outline
    above the roads (zorder 150). Administrative districts are not drawn.
    """
    if not data.geojson_path("areas").is_file():
        return
    polys: list[Line] = []
    for feat in data.load_features("areas"):
        if feat["properties"].get("Object") == "ParkDistrict":
            polys.extend(rings_of(feat["geometry"]))
    if polys:
        ax.add_collection(PolyCollection(polys, facecolors="#7fbf5a", edgecolors="none", alpha=0.10, zorder=11))  # fmt: skip
        ax.add_collection(PolyCollection(polys, facecolors="none", edgecolors="#3f8f2f", linewidths=_w(0.6), linestyles=[(0, (5, 3))], alpha=0.85, zorder=150))  # fmt: skip
    log.info("  %d park districts", len(polys))


def draw_buildings(ax: plt.Axes, data: CartoData, scene: Scene) -> None:
    """Building footprints by function; collects signature building centroids."""
    log.info("buildings")
    by_style: dict[tuple[str, str, int], list[Line]] = collections.defaultdict(list)
    for feat in data.load_features("buildings"):
        props = feat["properties"]
        rings = rings_of(feat["geometry"])
        by_style[classify.building_style(props)].extend(rings)
        scene.buildings.extend(rings)
        kind = classify.signature_kind(props)
        if kind and rings:
            xs = [x for x, _ in rings[0]]
            ys = [y for _, y in rings[0]]
            scene.signatures[kind].append((sum(xs) / len(xs), sum(ys) / len(ys)))
    for (fill, edge, z), polys in sorted(by_style.items(), key=lambda kv: kv[0][2]):
        ax.add_collection(
            PolyCollection(polys, facecolors=fill, edgecolors=edge, linewidths=_w(0.1), zorder=z)
        )
    n_sig = sum(len(v) for v in scene.signatures.values())
    log.info(
        "  %d building styles, %d footprints, %d signature buildings",
        len(by_style),
        sum(len(v) for v in by_style.values()),
        n_sig,
    )


def load_network(data: CartoData, scene: Scene) -> list[RoadFeature]:
    """Sort ``Network_Centerline`` into the scene's lists; returns the surface roads."""
    log.info("network")
    feats: list[RoadFeature] = []
    for feat in data.load_features("network"):
        props = feat["properties"]
        obj, form = props.get("Object"), props.get("Form")
        cat = str(props.get("Category", ""))
        lines = lines_of(feat["geometry"])
        if obj == "Road":
            cls = classify.road_class(cat)
            if form == "Tunnel":
                scene.tunnels[cls].extend(lines)
            else:
                elev = props.get("Elevation") or 0.0
                feats.extend(RoadFeature(ln, elev, cls) for ln in lines if len(ln) >= 2)
        elif obj == "Track":
            if "Train" in cat:
                (scene.rail_tunnel if form == "Tunnel" else scene.rail).extend(lines)
            elif "Subway" in cat:
                scene.subway.extend(lines)
            elif "Tram" in cat:
                scene.tram.extend(lines)
        elif obj == "Pathway":
            scene.pathway.extend(lines)
        elif obj == "Runway":
            scene.runway.extend(lines)
        elif obj == "Taxiway":
            scene.taxiway.extend(lines)
        elif obj == "Waterway":
            scene.waterway[classify.waterway_kind(props)].extend(lines)
    return feats


def draw_network_underlay(ax: plt.Axes, scene: Scene) -> None:
    """Waterways, paths, airport surfaces, tunnels and metro, below the roads."""
    ww = scene.waterway
    blue = "#2c5d8a"
    ax.add_collection(LineCollection(ww["pier"], colors=blue, linewidths=_w(0.4), alpha=0.35, linestyles=[(0, (4, 4))], zorder=25.8))  # fmt: skip
    ax.add_collection(LineCollection(ww["narrow"], colors=blue, linewidths=_w(0.7), alpha=0.55, linestyles=[(0, (7, 4))], zorder=26))  # fmt: skip
    ax.add_collection(LineCollection(ww["large"], colors=blue, linewidths=_w(1.3), alpha=0.55, linestyles=[(0, (8, 4))], zorder=26.5))  # fmt: skip
    ax.add_collection(LineCollection(scene.pathway, colors="#b7a589", linewidths=_w(0.28), linestyles=[(0, (1.5, 1.5))], zorder=30))  # fmt: skip
    ax.add_collection(LineCollection(scene.runway, colors="#c8c8c8", linewidths=_w(2.2), zorder=31))
    ax.add_collection(
        LineCollection(scene.taxiway, colors="#d9c97a", linewidths=_w(0.9), zorder=32)
    )
    ax.add_collection(LineCollection(scene.tram, colors="#8a8a8a", linewidths=_w(0.3), zorder=33))
    ax.add_collection(LineCollection(scene.rail_tunnel, colors="#777777", linewidths=_w(0.6), alpha=0.85, linestyles=[(0, (4, 3))], zorder=34))  # fmt: skip
    for i, cls in enumerate(reversed(ROAD_CLASSES)):
        style = ROAD[cls]
        ax.add_collection(LineCollection(scene.tunnels[cls], colors=style.fill, linewidths=_w(style.fill_width), linestyles=[(0, (4, 3))], alpha=0.8, zorder=35 + i * 0.1))  # fmt: skip
    ax.add_collection(LineCollection(scene.subway, colors="#6b6b6b", linewidths=_w(0.55), alpha=0.5, zorder=36))  # fmt: skip
    ax.add_collection(LineCollection(scene.subway, colors="#ffffff", linewidths=_w(0.4), alpha=0.5, linestyles=[(0, (4, 4))], zorder=36.1))  # fmt: skip


def draw_roads(
    ax: plt.Axes, feats: Sequence[RoadFeature], scene: Scene, opts: RenderOptions
) -> LayerResult:
    """Roads layer by layer (casings then fills), railways, and branch merges."""
    log.info("roads: constraint layering%s%s", " | split at elevation jumps" if opts.split_elev else "", " | branch merge" if opts.fill_merge else "")  # fmt: skip
    started = time.time()
    result = compute_road_layers(feats, split_elev=opts.split_elev)
    top = max(result.layers) if result.layers else 0
    by_layer_class: dict[tuple[int, str], list[Line]] = collections.defaultdict(list)
    for i, feat in enumerate(feats):
        by_layer_class[(result.layers[i], feat.cls)].append(list(feat.pts))
        scene.roads[feat.cls].append(list(feat.pts))

    def cap(cls: str) -> str:
        return "butt" if cls in BUTT_CAP_CLASSES else "round"

    for layer in range(top + 1):
        zc = ROAD_LAYER_ZORDER + layer * 10
        for i, cls in enumerate(reversed(ROAD_CLASSES)):
            style = ROAD[cls]
            ax.add_collection(LineCollection(by_layer_class.get((layer, cls), []), colors=style.casing, linewidths=_w(style.casing_width), zorder=zc + i, capstyle=cap(cls), joinstyle="round"))  # fmt: skip
        for i, cls in enumerate(reversed(ROAD_CLASSES)):
            style = ROAD[cls]
            ax.add_collection(LineCollection(by_layer_class.get((layer, cls), []), colors=style.fill, linewidths=_w(style.fill_width), zorder=zc + 5 + i, capstyle=cap(cls), joinstyle="round"))  # fmt: skip
        if layer == 0:  # railways sit above the ground layer and below elevated roads
            ax.add_collection(LineCollection(scene.rail, colors="#5f5f5f", linewidths=_w(0.85), zorder=zc + 9.3))  # fmt: skip
            ax.add_collection(LineCollection(scene.rail, colors="#ffffff", linewidths=_w(0.5), linestyles=[(0, (4, 4))], zorder=zc + 9.4))  # fmt: skip
    if opts.fill_merge:
        max_len = 0.0003  # long branch ends are clipped; this is enough to cover a casing
        merged: dict[tuple[str, int], list[Line]] = collections.defaultdict(list)
        for cls, hi, ex, ey, ax_, ay_ in result.merges:
            dx, dy = ax_ - ex, ay_ - ey
            length = (dx * dx + dy * dy) ** 0.5
            if length == 0:
                continue
            f = min(length, max_len) / length
            merged[(cls, hi)].append([(ex, ey), (ex + dx * f, ey + dy * f)])
        for (cls, hi), segs in merged.items():
            style = ROAD[cls]
            ax.add_collection(LineCollection(segs, colors=style.fill, linewidths=_w(style.fill_width), zorder=ROAD_LAYER_ZORDER + hi * 10 + 4, capstyle="round"))  # fmt: skip
    log.info("  %d roads -> %d layers, %d crossing constraints, %d cross-layer junctions (%.1fs)", len(feats), top + 1, result.n_constraints, len(result.merges), time.time() - started)  # fmt: skip
    log.info("  tunnels %d, rail %d, subway %d, tram %d, paths %d, waterways narrow %d / large %d / pier %d", sum(len(v) for v in scene.tunnels.values()), len(scene.rail), len(scene.subway), len(scene.tram), len(scene.pathway), len(scene.waterway["narrow"]), len(scene.waterway["large"]), len(scene.waterway["pier"]))  # fmt: skip
    return result


_MERGED_MARKERS = (
    "tram", "train", "cargo_train", "port_cargo", "port_pax", "ferry",
    "hospital", "police", "fire", "gov", "uni", "middle", "elementary", "research",
    "substation", "powerplant", "water", "waste", "comm", "prison", "post",
    "maintenance", "firewatch", "disaster", "mortuary", "space", "helipad",
)  # fmt: skip


def collect_markers(data: CartoData, scene: Scene) -> None:
    """Group POIs into marker lists; merges a station's parts into one point."""
    log.info("markers")
    mk = scene.markers
    for feat in data.load_features("poi"):
        props = feat["properties"]
        obj, cat = props.get("Object"), str(props.get("Category", ""))
        coords = feat["geometry"]["coordinates"]
        xy = (coords[0], coords[1])
        if obj == "POITransport":
            for key in classify.transport_poi_keys(cat):
                mk[key].append(xy)
        elif obj == "POIPublic":
            key = classify.public_poi_key(cat, props.get("Name", ""))
            if key:
                mk[key].append(xy)
        for key in classify.utility_poi_keys(obj, cat):
            mk[key].append(xy)

    def near(pt: Point, pts: Iterable[Point], tol: float) -> bool:
        return any(abs(pt[0] - u) < tol and abs(pt[1] - v) < tol for u, v in pts)

    # Stand-alone metro/ferry stops that are not part of a station building.
    mk["metro"] = mk["metro"] + [pt for pt in mk["_substop"] if not near(pt, mk["metro"], 0.0005)]
    mk.pop("_substop", None)
    mk["ferry"] = mk["ferry"] + [pt for pt in mk["_ferrystop"] if not near(pt, mk["ferry"], 0.0003)]
    mk.pop("_ferrystop", None)
    for key in _MERGED_MARKERS:  # main building + annexes -> one marker (not bus/metro)
        mk[key] = merge_pts(mk[key])


def draw_markers(ax: plt.Axes, scene: Scene) -> None:
    """Transport stations, civic badges, attractions and signature buildings."""
    mk = scene.markers

    def scat(
        key: str,
        marker: Any,
        colour: str,
        size: float,
        z: float,
        ec: str = "white",
        lw: float = 0.4,
    ) -> None:
        if mk[key]:
            xs, ys = zip(*mk[key], strict=True)
            ax.scatter(
                xs, ys, marker=marker, s=size, c=colour, edgecolors=ec, linewidths=lw, zorder=z
            )
        log.info("  %s: %d", key, len(mk[key]))

    def badge(key: str, letter: str, fill: str, shape: str = "o", size: float = _s(29)) -> None:
        # civic services: circle; schools: square; white letter on top
        if not mk[key]:
            log.info("  %s: 0", key)
            return
        xs, ys = zip(*mk[key], strict=True)
        ax.scatter(xs, ys, marker=shape, s=size, c=fill, edgecolors=darken(fill, 0.6), linewidths=0.3, zorder=153)  # fmt: skip
        ax.scatter(xs, ys, marker=letter_marker(letter), s=size * 0.33, c="white", zorder=153.1)
        log.info("  %s: %d", key, len(mk[key]))

    scat("bus", ".", "#666666", _s(2), 150, ec="none", lw=0)
    scat("tram", ".", "#9a6b9a", _s(2), 150, ec="none", lw=0)
    scat("train", "s", "#b5341f", _s(24), 151, ec="#2e2e2e", lw=0.25)
    scat("cargo_train", "s", "#5b3a1a", _s(19), 151, ec="#2e2e2e", lw=0.25)
    scat("metro", "o", "#1f6fb0", _s(11), 151, ec="#2e2e2e", lw=0.25)
    scat("airport", "^", "#7d3ca5", _s(30), 151, ec="#2e2e2e", lw=0.25)
    scat("port_cargo", "D", "#8a5a2b", _s(20), 151, ec="#2e2e2e", lw=0.25)
    scat("port_pax", "D", "#1f6f8f", _s(20), 151, ec="#2e2e2e", lw=0.25)
    scat("ferry", "d", "#36a0c8", _s(9), 151, ec="#2e2e2e", lw=0.25)
    scat("landmark", "*", "#e8a81a", _s(17), 152, ec="#6e4f00", lw=0.4)
    badge("hospital", "H", "#c62828", "o")
    badge("fire", "F", "#e65100", "o")
    badge("police", "P", "#1565c0", "o")
    badge("gov", "G", "#6a1b9a", "o")
    badge("uni", "U", "#1a237e", "s")
    badge("middle", "M", "#3949ab", "s")
    badge("elementary", "E", "#5c6bc0", "s")
    badge("research", "R", "#00695c", "s")
    # utilities: hexagon; other public services: circle
    scat("pylon", ".", "#888888", _s(3), 149, ec="none", lw=0)
    badge("substation", "S", "#c68000", "o")
    badge("powerplant", "W", "#c0392b", "o")
    badge("water", "A", "#0288d1", "h")  # water supply / sewage (Aqua)
    badge("waste", "T", "#6d4c41", "h")  # waste (Trash)
    badge("comm", "C", "#00897b", "h")  # communication / broadcast
    badge("post", "L", "#d4a017", "o")  # post office (Letter)
    badge("prison", "J", "#37474f", "o")  # prison (Jail)
    badge("maintenance", "K", "#78909c", "o")  # road maintenance
    badge("disaster", "D", "#ef6c00", "o")  # disaster shelter
    badge("mortuary", "+", "#5d6b5a", "o")  # cemetery / crematorium
    scat("firewatch", "^", "#e65100", _s(9), 152, ec="white", lw=0.3)
    # special transport
    scat("bike", ".", "#43a047", _s(2.5), 150, ec="none", lw=0)
    scat("taxi", ".", "#f9a825", _s(2.5), 150, ec="none", lw=0)
    scat("helipad", "o", "none", _s(7), 150.5, ec="#5c5c5c", lw=0.45)
    if mk["space"]:  # space center: dark disc with a white star
        xs, ys = zip(*mk["space"], strict=True)
        ax.scatter(xs, ys, marker="o", s=_s(60), c="#1b2a41", edgecolors="#e8a81a", linewidths=0.6, zorder=155)  # fmt: skip
        ax.scatter(xs, ys, marker="*", s=_s(26), c="white", zorder=155.1)
    log.info("  space: %d", len(mk["space"]))
    for kind, pts in scene.signatures.items():  # gold-edged diamonds coloured by land use
        xs, ys = zip(*pts, strict=True)
        ax.scatter(xs, ys, marker="D", s=_s(13), c=SIGNATURE_COLOURS[kind], edgecolors=SIGNATURE_EDGE, linewidths=0.4, zorder=154)  # fmt: skip
        log.info("  signature %s: %d", kind, len(pts))


def build_base_map(ax: plt.Axes, data: CartoData, opts: RenderOptions) -> Scene:
    """Draw every layer of the base city map onto ``ax``."""
    scene = Scene()
    draw_water_and_hillshade(ax, data, scene)
    draw_zoning(ax, data)
    draw_park_districts(ax, data)
    draw_buildings(ax, data, scene)
    feats = load_network(data, scene)
    draw_network_underlay(ax, scene)
    draw_roads(ax, feats, scene, opts)
    collect_markers(data, scene)
    draw_markers(ax, scene)
    ax.set_xlim(scene.extent[0], scene.extent[1])
    ax.set_ylim(scene.extent[2], scene.extent[3])
    ax.invert_xaxis()
    ax.invert_yaxis()  # the map is rotated 180 degrees; the title stays upright
    ax.set_title(TITLES["city"], fontsize=16, pad=10)
    return scene


# --------------------------------------------------------------------------- #
# Overlays
# --------------------------------------------------------------------------- #


class Overlay:
    """Helpers for drawing a thematic layer on top of the dimmed base map.

    Every artist added is recorded in :attr:`arts` so it can be removed
    again after saving, which lets all overlays reuse one rendered base.
    """

    def __init__(self, ax: plt.Axes, scene: Scene) -> None:
        self.ax = ax
        self.scene = scene
        self.arts: list[Any] = []

    def segments(self, transports: set[str], obj: str | None = None) -> list[Line]:
        """All route parts of the given transport types (and ``Object``)."""
        return [
            s
            for ft in self.scene.routes
            if ft["properties"].get("Transport") in transports
            and (obj is None or ft["properties"].get("Object") == obj)
            for s in lines_of(ft["geometry"])
        ]

    def lines_by_route(self, transports: set[str], obj: str | None = None) -> list[list[Line]]:
        """Route parts grouped per line, for per-line colouring."""
        groups: dict[tuple[Any, Any], list[Line]] = collections.defaultdict(list)
        for ft in self.scene.routes:
            pr = ft["properties"]
            if pr.get("Transport") in transports and (obj is None or pr.get("Object") == obj):
                groups[(pr.get("Route"), pr.get("Name"))].extend(lines_of(ft["geometry"]))
        return list(groups.values())

    def lines(self, segs: list[Line], colour: str, lw: float, z: float, ls: Any = "solid", alpha: float = 1.0) -> None:  # fmt: skip
        if segs:
            self.arts.append(self.ax.add_collection(LineCollection(segs, colors=colour, linewidths=lw, zorder=z, linestyles=ls, alpha=alpha, capstyle="round", joinstyle="round")))  # fmt: skip

    def per_line(self, groups: list[list[Line]], lw: float, z: float, ls: Any = "solid", casing: str = "white") -> None:  # fmt: skip
        """One colour per line from the route palette, over a common casing."""
        self.lines([s for g in groups for s in g], casing, lw + 1.8, z, alpha=0.9)
        for i, segs in enumerate(groups):
            self.lines(segs, ROUTE_PALETTE[i % len(ROUTE_PALETTE)], lw, z + 0.02, ls=ls)

    def stations(self, items: list[tuple[str, str, str, float]], ec: str = "white", lw: float = 0.9, z0: float = 240) -> None:  # fmt: skip
        """Station markers, 2.8x their base-map size."""
        for key, shape, colour, size in items:
            pts = self.scene.markers[key]
            if pts:
                xs, ys = zip(*pts, strict=True)
                self.arts.append(self.ax.scatter(xs, ys, marker=shape, s=size * 2.8, c=colour, edgecolors=ec, linewidths=lw, zorder=z0))  # fmt: skip

    def badge(self, key: str, letter: str, fill: str, size: float = _s(70)) -> None:
        pts = self.scene.markers[key]
        if pts:
            xs, ys = zip(*pts, strict=True)
            self.arts.append(self.ax.scatter(xs, ys, marker="o", s=size, c=fill, edgecolors="white", linewidths=1.0, zorder=241))  # fmt: skip
            self.arts.append(self.ax.scatter(xs, ys, marker=f"${letter}$", s=size * 0.34, c="white", zorder=241.1))  # fmt: skip

    def patch(self, colour: str, alpha: float, z: float) -> None:
        """Full-axes rectangle used to dim or replace the base map."""
        self.arts.append(self.ax.add_patch(Rectangle((0, 0), 1, 1, transform=self.ax.transAxes, facecolor=colour, alpha=alpha, zorder=z)))  # fmt: skip

    def water(self, z: float) -> None:
        self.arts.append(self.ax.imshow(self.scene.water_rgba, extent=self.scene.extent, origin="upper", zorder=z, interpolation="nearest"))  # fmt: skip

    def remove(self) -> None:
        for art in self.arts:
            art.remove()
        self.arts.clear()


def _metro(ov: Overlay) -> None:
    ov.per_line(ov.lines_by_route({"Subway"}), 2.6, 200)
    ov.stations([("metro", "o", "#1f6fb0", _s(22))])


def _train(ov: Overlay) -> None:
    ov.lines(ov.segments({"Train"}, "RouteCargo"), "#5b3a1a", 1.8, 199)  # cargo: dark brown
    ov.per_line(ov.lines_by_route({"Train"}, "RoutePassenger"), 2.4, 200)
    ov.stations([("cargo_train", "s", "#5b3a1a", _s(16)), ("train", "s", "#b5341f", _s(22))])


def _rail(ov: Overlay) -> None:  # metro + passenger rail, no cargo
    ov.per_line(ov.lines_by_route({"Subway"}), 2.4, 200)
    ov.per_line(ov.lines_by_route({"Train"}, "RoutePassenger"), 2.4, 202, casing="#111111")
    ov.stations([("metro", "o", "#1f6fb0", _s(20)), ("train", "s", "#b5341f", _s(20))])


def _tram(ov: Overlay) -> None:
    ov.per_line(ov.lines_by_route({"Tram"}), 1.8, 200)
    ov.stations([("tram", "o", "#9a4fc0", _s(16))], ec="#5e2f78", lw=0.5)


def _bus(ov: Overlay) -> None:
    ov.per_line(ov.lines_by_route({"Bus"}), 1.4, 200)
    ov.stations([("bus", "o", "#1aa3a3", _s(16))], ec="#0e5d5d", lw=0.5)


def _shipping(ov: Overlay) -> None:  # passenger + cargo ship routes
    ov.per_line(ov.lines_by_route({"Ship"}), 1.8, 200)
    ov.stations([("port_cargo", "D", "#8a5a2b", _s(16)), ("port_pax", "D", "#1f6f8f", _s(18))])


def _waterway(ov: Overlay) -> None:  # physical waterways incl. pier service lanes
    ww = ov.scene.waterway
    ov.lines(ww["pier"], "#3a78a8", 0.9, 200, ls=[(0, (4, 4))], alpha=0.85)
    ov.lines(ww["narrow"], "#2c5d8a", 1.4, 201, ls=[(0, (7, 4))])
    ov.lines(ww["large"], "#1f4e79", 2.6, 202, ls=[(0, (8, 4))])
    ov.stations([("port_cargo", "D", "#8a5a2b", _s(15)), ("port_pax", "D", "#1f6f8f", _s(15)), ("ferry", "d", "#36a0c8", _s(12))])  # fmt: skip


def _transit(ov: Overlay) -> None:  # metro on top, then rail, then everything else
    ov.lines(
        ov.segments({"Ship"}, "RoutePassenger"), "#2c5d8a", 0.9, 195.5, ls=ROUTE_DASH, alpha=0.7
    )
    ov.lines(ov.segments({"Ferry"}), "#2c5d8a", 0.7, 195.6, ls=ROUTE_DASH, alpha=0.7)
    ov.lines(ov.segments({"Bus"}), "#1aa3a3", 0.8, 196, alpha=0.75)
    ov.lines(ov.segments({"Tram"}), "#9a4fc0", 0.8, 196.2, alpha=0.75)
    ov.badge("airport", "A", "#7d3ca5", _s(64))
    ov.per_line(ov.lines_by_route({"Train"}, "RoutePassenger"), 2.2, 200, casing="#111111")
    ov.per_line(ov.lines_by_route({"Subway"}), 2.6, 204, ls="solid")
    ov.stations([("bus", ".", "#555555", _s(4)), ("port_pax", "D", "#1f6f8f", _s(16)), ("ferry", "d", "#36a0c8", _s(13))], z0=238)  # fmt: skip
    ov.stations([("train", "s", "#b5341f", _s(18))], z0=242)
    ov.stations([("metro", "o", "#1f6fb0", _s(20))], z0=246)


def _highway(ov: Overlay) -> None:  # clean land/water, black roads by width, highways in orange
    ov.patch("#f4f1ea", 1.0, 158)
    ov.water(159)
    roads, tunnels = ov.scene.roads, ov.scene.tunnels
    ov.lines(ov.scene.pathway, "#000000", 0.25, 160)
    ov.lines(roads["Small"] + tunnels["Small"], "#000000", 0.5, 161)
    ov.lines(roads["Medium"] + tunnels["Medium"], "#000000", 1.1, 162)
    ov.lines(roads["Large"] + tunnels["Large"], "#000000", 2.0, 163)
    hw = roads["Highway"] + tunnels["Highway"]
    ov.lines(hw, "#c06f12", 3.9, 164)
    ov.lines(hw, "#f29400", 2.7, 165)


def _street(ov: Overlay) -> None:  # minimal: land/water, grey buildings, uniform thin roads
    ov.patch("#f2efe8", 1.0, 160)
    ov.water(161)
    ov.arts.append(ov.ax.add_collection(PolyCollection(ov.scene.buildings, facecolors="#dcd3c2", edgecolors="none", zorder=162)))  # fmt: skip
    all_roads = [s for cls in ROAD_CLASSES for s in ov.scene.roads[cls]] + [s for cls in ROAD_CLASSES for s in ov.scene.tunnels[cls]]  # fmt: skip
    ov.arts.append(ov.ax.add_collection(LineCollection(all_roads, colors="#585858", linewidths=_w(0.5), zorder=163, capstyle="round", joinstyle="round")))  # fmt: skip
    ov.arts.append(ov.ax.add_collection(LineCollection(ov.scene.rail + ov.scene.rail_tunnel, colors="#9a9a9a", linewidths=_w(0.4), zorder=164)))  # fmt: skip


OVERLAY_BUILDERS: dict[str, Callable[[Overlay], None]] = {
    "metro": _metro,
    "train": _train,
    "rail": _rail,
    "tram": _tram,
    "bus": _bus,
    "shipping": _shipping,
    "waterway": _waterway,
    "transit": _transit,
    "highway": _highway,
    "street": _street,
}


def _save(fig: plt.Figure, path: Path, dpi: int) -> Path:
    fig.savefig(path, dpi=dpi, bbox_inches="tight", pad_inches=0.05, facecolor="white")
    log.info("wrote %s (%.1f MB)", path, path.stat().st_size / 1e6)
    return path


def render_overlays(
    fig: plt.Figure,
    ax: plt.Axes,
    scene: Scene,
    data: CartoData,
    names: Iterable[str],
    out_dir: Path,
    version: int,
    dpi: int,
) -> list[Path]:
    """Save one thematic map per name on top of the already drawn base map."""
    scene.routes = data.load_features("routes")
    written: list[Path] = []
    base_title = ax.get_title()
    for name in OVERLAY_MAPS:
        if name not in names:
            continue
        ov = Overlay(ax, scene)
        ov.patch("white", 0.72, 155)  # dim the base map
        OVERLAY_BUILDERS[name](ov)
        ax.set_title(TITLES[name], fontsize=16, pad=10)
        written.append(_save(fig, out_dir / f"map_{name}_v{version}.png", dpi))
        ov.remove()
        ax.set_title(base_title, fontsize=16, pad=10)
    return written


# --------------------------------------------------------------------------- #
# Terrain maps
# --------------------------------------------------------------------------- #


def render_terrain(data: CartoData, out_path: Path, dpi: int, rotate: bool = False) -> Path:
    """Hillshaded elevation map; ``rotate`` turns the content 180 degrees."""
    configure_matplotlib()
    rgb, (left, right, bottom, top) = terrain_rgb(data)
    fig, ax = plt.subplots(figsize=(FIGSIZE, FIGSIZE))
    ax.set_aspect("equal")
    ax.axis("off")
    ax.imshow(rgb, extent=[left, right, bottom, top], origin="upper")
    ax.set_xlim(left, right)
    ax.set_ylim(bottom, top)
    if rotate:
        ax.invert_xaxis()
        ax.invert_yaxis()
    ax.set_title(TITLES["terrain180" if rotate else "terrain"], fontsize=16, pad=10)
    _save(fig, out_path, dpi)
    plt.close(fig)
    return out_path


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def _preview(fig: plt.Figure, out_dir: Path, dpi: int) -> list[Path]:
    """Low-resolution base map plus a crop of its centre, to check badge sizes."""
    from PIL import Image

    full = _save(fig, out_dir / "_preview_base.png", dpi)
    with Image.open(full) as im:
        w, h = im.size
        crop = out_dir / "_logo_preview.png"
        im.crop((int(w * 0.42), int(h * 0.43), int(w * 0.51), int(h * 0.51))).save(crop)
    log.info("wrote %s", crop)
    return [full, crop]


def render_maps(data: CartoData, out_dir: str | Path, opts: RenderOptions) -> list[Path]:
    """Render the requested maps into ``out_dir`` and return the written paths."""
    configure_matplotlib()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    wanted = set(opts.maps)
    unknown = wanted - set(ALL_MAPS)
    if unknown:
        raise ValueError(f"unknown map(s): {', '.join(sorted(unknown))}")
    started = time.time()
    written: list[Path] = []
    version = next_version(out_dir)

    base_needed = wanted & ({"city"} | set(OVERLAY_MAPS))
    if base_needed or opts.preview:
        data.require(
            vectors=("zoning", "buildings", "network", "poi"), rasters=("elevation", "depth")
        )
        if wanted & set(OVERLAY_MAPS):
            data.require(vectors=("routes",))
        fig, ax = plt.subplots(figsize=(FIGSIZE, FIGSIZE))
        ax.set_facecolor(LAND)
        ax.set_aspect("equal")
        ax.axis("off")
        scene = build_base_map(ax, data, opts)
        if opts.preview:
            written += _preview(fig, out_dir, opts.dpi)
            plt.close(fig)
            log.info("preview done in %.1fs", time.time() - started)
            return written
        if "city" in wanted:
            written.append(_save(fig, out_dir / f"map_city_v{version}.png", opts.base_dpi))
        written += render_overlays(fig, ax, scene, data, wanted, out_dir, version, opts.dpi)
        plt.close(fig)

    if wanted & set(TERRAIN_MAPS):
        data.require(rasters=("elevation",))
    if "terrain" in wanted:
        written.append(render_terrain(data, out_dir / f"map_terrain_v{version}.png", opts.dpi))
    if "terrain180" in wanted:
        written.append(
            render_terrain(data, out_dir / f"map_terrain_180_v{version}.png", opts.dpi, rotate=True)
        )
    log.info("done in %.1fs", time.time() - started)
    return written
