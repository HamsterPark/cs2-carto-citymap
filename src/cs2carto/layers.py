"""Integer layer assignment for roads (grade separation).

The problem and the algorithm are described in ``docs/road-layering.md``.
In short: connect features into strokes by good continuation, detect true
crossings on a spatial hash grid, turn each crossing into the difference
constraint ``layer(higher) >= layer(lower) + 1`` and solve by longest-path
relaxation. All coordinates and tolerances are in degrees (EPSG:4326).
"""

from __future__ import annotations

import collections
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

Point = tuple[float, float]
Segment = tuple[float, float, float, float, int]
"""``(x0, y0, x1, y1, feature index)``."""

SNAP = 6e-6
"""Endpoint snapping grid, about 0.7 m near the equator."""

CELL = 6e-4
"""Spatial hash cell size for crossing detection, about 65 m."""

MAX_LAYER = 5
"""Layers are clamped to ``0..MAX_LAYER``."""

ELEVATION_JUMP = 7.5
"""Metres; ``split_elev`` refuses to join features differing by this much."""

MIN_CROSSING_GAP = 1.0
"""Metres; crossings with a smaller elevation difference are ignored."""

STRAIGHT_DOT = -0.5
"""Ends join into one stroke only if their tangents' dot product is below this."""


@dataclass
class RoadFeature:
    """One road centreline with its whole-feature elevation and class."""

    pts: Sequence[Point]
    elev: float
    cls: str


@dataclass
class LayerResult:
    """Output of :func:`compute_road_layers`."""

    layers: list[int]
    """Integer layer of each input feature (0 = ground)."""

    n_constraints: int
    """Number of crossing constraints."""

    merges: list[tuple[str, int, float, float, float, float]] = field(default_factory=list)
    """``(class, higher layer, end x, end y, adjacent x, adjacent y)`` of every
    lower-layer stroke end that meets a higher-layer stroke; the renderer
    redraws these ends so branches flow into the main road."""

    converged: bool = True
    """False if the constraints could not be satisfied within ``MAX_LAYER``."""


def seg_x(a: Sequence[float], b: Sequence[float], eps: float = 0.01) -> Point | None:
    """Intersection of two segments if they cross strictly inside both.

    ``a`` and ``b`` are ``(x0, y0, x1, y1)``. Returns ``None`` for parallel
    segments and for intersections within ``eps`` of an endpoint, so shared
    nodes and T-junctions never count as crossings.
    """
    ax0, ay0, ax1, ay1 = a[:4]
    bx0, by0, bx1, by1 = b[:4]
    rx, ry = ax1 - ax0, ay1 - ay0
    sx, sy = bx1 - bx0, by1 - by0
    d = rx * sy - ry * sx
    if d == 0:
        return None
    t = ((bx0 - ax0) * sy - (by0 - ay0) * sx) / d
    u = ((bx0 - ax0) * ry - (by0 - ay0) * rx) / d
    if eps < t < 1 - eps and eps < u < 1 - eps:
        return (ax0 + rx * t, ay0 + ry * t)
    return None


def segment_grid(
    feats: Sequence[RoadFeature], cell: float = CELL
) -> tuple[list[Segment], dict[tuple[int, int], list[int]]]:
    """Split features into segments and hash them into ``cell``-sized bins.

    Each segment is registered in the cells of sample points spaced at most
    one cell apart along its longer axis. Returns the segment list and a
    mapping from cell to the indices of the segments registered in it.
    """
    grid: dict[tuple[int, int], list[int]] = collections.defaultdict(list)
    segs: list[Segment] = []
    for i, feat in enumerate(feats):
        pts = feat.pts
        for k in range(len(pts) - 1):
            j = len(segs)
            x0, y0 = pts[k][0], pts[k][1]
            x1, y1 = pts[k + 1][0], pts[k + 1][1]
            segs.append((x0, y0, x1, y1, i))
            steps = int(max(abs(x1 - x0), abs(y1 - y0)) / cell) + 1
            for t in range(steps + 1):
                cx = int((x0 + (x1 - x0) * t / steps) / cell)
                cy = int((y0 + (y1 - y0) * t / steps) / cell)
                grid[(cx, cy)].append(j)
    return segs, grid


def _unit(vx: float, vy: float) -> Point:
    m = (vx * vx + vy * vy) ** 0.5
    return (vx / m, vy / m) if m else (0.0, 0.0)


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        parent = self.parent
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


End = tuple[int, Point, Point, Point]
"""``(feature index, unit tangent leaving the node, end point, adjacent point)``."""


def _collect_ends(feats: Sequence[RoadFeature], snap: float) -> dict[tuple[int, int], list[End]]:
    """Group feature ends by snapped node."""

    def node_key(pt: Point) -> tuple[int, int]:
        return (round(pt[0] / snap), round(pt[1] / snap))

    node_ends: dict[tuple[int, int], list[End]] = collections.defaultdict(list)
    for i, feat in enumerate(feats):
        pts = feat.pts
        first, second, last, before_last = pts[0], pts[1], pts[-1], pts[-2]
        node_ends[node_key(first)].append(
            (i, _unit(second[0] - first[0], second[1] - first[1]), first, second)
        )
        node_ends[node_key(last)].append(
            (i, _unit(before_last[0] - last[0], before_last[1] - last[1]), last, before_last)
        )
    return node_ends


def _build_strokes(
    feats: Sequence[RoadFeature],
    node_ends: dict[tuple[int, int], list[End]],
    split_elev: bool,
) -> _UnionFind:
    """Join feature ends that continue straight through a node (good continuation)."""
    uf = _UnionFind(len(feats))
    for ends in node_ends.values():
        if len(ends) < 2:
            continue
        candidates = []
        for a in range(len(ends)):
            for b in range(a + 1, len(ends)):
                ia, ta = ends[a][0], ends[a][1]
                ib, tb = ends[b][0], ends[b][1]
                if ia == ib:
                    continue
                if split_elev and abs(feats[ia].elev - feats[ib].elev) >= ELEVATION_JUMP:
                    continue  # let the stroke's layer change at an elevation jump
                candidates.append((ta[0] * tb[0] + ta[1] * tb[1], ia, ib))  # -1 = straight on
        candidates.sort()
        used: set[int] = set()
        for dot, ia, ib in candidates:
            if dot > STRAIGHT_DOT:
                break  # the rest are turns, not continuations
            if ia in used or ib in used:
                continue
            uf.union(ia, ib)
            used.add(ia)
            used.add(ib)
    return uf


def _crossing_constraints(
    feats: Sequence[RoadFeature], uf: _UnionFind, cell: float
) -> set[tuple[int, int]]:
    """Directed ``(lower stroke, higher stroke)`` pairs for every true crossing."""
    segs, grid = segment_grid(feats, cell)
    edges: set[tuple[int, int]] = set()
    seen: set[tuple[int, int]] = set()
    for ids in grid.values():
        for a in range(len(ids)):
            for b in range(a + 1, len(ids)):
                ja, jb = ids[a], ids[b]
                pair = (ja, jb) if ja < jb else (jb, ja)
                if pair in seen:
                    continue
                seen.add(pair)
                fa, fb = segs[ja][4], segs[jb][4]
                if uf.find(fa) == uf.find(fb):
                    continue
                if seg_x(segs[ja], segs[jb]) is None:
                    continue
                ea, eb = feats[fa].elev, feats[fb].elev
                if abs(ea - eb) < MIN_CROSSING_GAP:
                    continue
                hi, lo = (fa, fb) if ea > eb else (fb, fa)
                edges.add((uf.find(lo), uf.find(hi)))
    return edges


def _solve_layers(edges: set[tuple[int, int]], maxlayer: int) -> tuple[dict[int, int], bool]:
    """Longest-path relaxation of ``layer[hi] >= layer[lo] + 1``, clamped."""
    layer: dict[int, int] = collections.defaultdict(int)
    edge_list = list(edges)
    changed = False
    for _ in range(maxlayer + 2):
        changed = False
        for lo, hi in edge_list:
            if layer[hi] < layer[lo] + 1:
                layer[hi] = min(layer[lo] + 1, maxlayer)
                changed = True
        if not changed:
            break
    return layer, not changed


def compute_road_layers(
    feats: Sequence[RoadFeature],
    split_elev: bool = False,
    snap: float = SNAP,
    cell: float = CELL,
    maxlayer: int = MAX_LAYER,
) -> LayerResult:
    """Assign an integer layer (0 = ground) to every road feature.

    1. Ends are snapped to a ``snap`` grid and joined into strokes where a
       road continues straight through a node.
    2. Segment pairs sharing a ``cell`` of the spatial hash are tested for a
       strict interior crossing; pairs in the same stroke or with less than
       1 m of elevation difference are ignored.
    3. Each crossing gives ``layer(higher) >= layer(lower) + 1``; the system
       is solved by Bellman-Ford style relaxation and clamped to ``maxlayer``.

    An infeasible system (a spiral ramp crossing itself, or a stack deeper
    than ``maxlayer``) is reported through :attr:`LayerResult.converged`
    and a warning; the affected strokes saturate at ``maxlayer``.
    """
    n = len(feats)
    node_ends = _collect_ends(feats, snap)
    uf = _build_strokes(feats, node_ends, split_elev)
    edges = _crossing_constraints(feats, uf, cell)
    layer, converged = _solve_layers(edges, maxlayer)
    out = [layer[uf.find(i)] for i in range(n)]
    if not converged:
        saturated = sum(1 for value in out if value >= maxlayer)
        log.warning(
            "Layer constraints could not be satisfied within %d layers "
            "(a ramp crossing itself, or a stack deeper than the limit); "
            "%d road features are clamped at the top layer.",
            maxlayer,
            saturated,
        )

    # Ends of lower strokes at nodes shared with a higher stroke; the renderer
    # redraws them so the branch appears to flow into the main road.
    merges: list[tuple[str, int, float, float, float, float]] = []
    for ends in node_ends.values():
        if len(ends) < 2:
            continue
        levels = [out[end[0]] for end in ends]
        top = max(levels)
        if min(levels) == top:
            continue
        for fi, _tangent, coord, adj in ends:
            if out[fi] < top:
                merges.append((feats[fi].cls, top, coord[0], coord[1], adj[0], adj[1]))
    return LayerResult(layers=out, n_constraints=len(edges), merges=merges, converged=converged)


def merge_pts(pts: Sequence[Point], thr: float = 4e-4) -> list[Point]:
    """Merge points closer than ``thr`` (about 44 m) into their centroid.

    Used to collapse the platforms and entrances of one station into a
    single marker. Greedy: each point joins the first cluster within reach.
    """
    clusters: list[tuple[float, float, int]] = []
    for x, y in pts:
        for i, (cx, cy, count) in enumerate(clusters):
            if abs(x - cx) < thr and abs(y - cy) < thr:
                clusters[i] = (
                    (cx * count + x) / (count + 1),
                    (cy * count + y) / (count + 1),
                    count + 1,
                )
                break
        else:
            clusters.append((x, y, 1))
    return [(cx, cy) for cx, cy, _ in clusters]
