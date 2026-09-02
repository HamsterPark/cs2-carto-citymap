"""Road layer assignment on small synthetic networks.

Coordinates are in arbitrary units; ``snap`` and ``cell`` are passed
explicitly so the tests do not depend on the degree-based defaults.
"""

import logging
import math

import pytest

from cs2carto.layers import (
    RoadFeature,
    compute_road_layers,
    merge_pts,
    seg_x,
    segment_grid,
)

SNAP = 1e-6
CELL = 0.5


def road(pts, elev=0.0, cls="Small"):
    return RoadFeature(pts=pts, elev=elev, cls=cls)


# --------------------------------------------------------------------------- #
# seg_x
# --------------------------------------------------------------------------- #


def test_seg_x_crossing_returns_intersection():
    assert seg_x((0, 0, 2, 0), (1, -1, 1, 1)) == pytest.approx((1.0, 0.0))


def test_seg_x_parallel_and_collinear_return_none():
    assert seg_x((0, 0, 1, 0), (0, 1, 1, 1)) is None
    assert seg_x((0, 0, 1, 0), (2, 0, 3, 0)) is None


def test_seg_x_touching_endpoint_is_not_a_crossing():
    # b starts on a's interior (a T-junction): u == 0, outside (eps, 1 - eps)
    assert seg_x((0, 0, 2, 0), (1, 0, 1, 1)) is None
    # shared endpoint
    assert seg_x((0, 0, 1, 0), (1, 0, 1, 1)) is None


def test_seg_x_respects_eps_margin():
    # crosses a at 1 % of its length: rejected at eps=0.01, accepted at eps=0.001
    assert seg_x((0, 0, 100, 0), (1, -1, 1, 1), eps=0.01) is None
    assert seg_x((0, 0, 100, 0), (1, -1, 1, 1), eps=0.001) == pytest.approx((1.0, 0.0))


# --------------------------------------------------------------------------- #
# segment_grid
# --------------------------------------------------------------------------- #


def test_segment_grid_registers_every_cell_along_a_segment():
    segs, grid = segment_grid([road([(0, 0), (2, 0)])], cell=CELL)
    assert segs == [(0, 0, 2, 0, 0)]
    assert set(grid) == {(0, 0), (1, 0), (2, 0), (3, 0), (4, 0)}
    assert all(set(grid[c]) == {0} for c in grid)  # a cell may list a segment twice


def test_segment_grid_indexes_by_feature():
    segs, grid = segment_grid([road([(0, 0), (1, 0), (1, 1)]), road([(5, 5), (6, 5)])], cell=CELL)
    assert [s[4] for s in segs] == [0, 0, 1]
    assert set(grid[(10, 10)]) == {2}


# --------------------------------------------------------------------------- #
# compute_road_layers
# --------------------------------------------------------------------------- #


def test_crossing_roads_get_different_layers():
    feats = [road([(0, 0), (2, 0)], elev=0.0), road([(1, -1), (1, 1)], elev=10.0)]
    result = compute_road_layers(feats, snap=SNAP, cell=CELL)
    assert result.layers == [0, 1]
    assert result.n_constraints == 1
    assert result.converged
    assert result.merges == []


def test_crossing_below_one_metre_is_ignored():
    feats = [road([(0, 0), (2, 0)], elev=0.0), road([(1, -1), (1, 1)], elev=0.5)]
    result = compute_road_layers(feats, snap=SNAP, cell=CELL)
    assert result.layers == [0, 0]
    assert result.n_constraints == 0


def test_t_junction_adds_no_constraint():
    feats = [road([(0, 0), (2, 0)], elev=0.0), road([(1, 0), (1, 1)], elev=10.0)]
    result = compute_road_layers(feats, snap=SNAP, cell=CELL)
    assert result.layers == [0, 0]
    assert result.n_constraints == 0


def test_connected_features_share_one_layer():
    # A three-piece straight road bridges over `under`; only the middle piece
    # crosses it, but the whole stroke must be lifted so the ramp is never cut.
    chain = [
        road([(0, 0), (1, 0)], elev=10.0, cls="Large"),
        road([(1, 0), (2, 0)], elev=10.0, cls="Large"),
        road([(2, 0), (3, 0)], elev=10.0, cls="Large"),
    ]
    under = road([(1.5, -1), (1.5, 1)], elev=0.0)
    result = compute_road_layers([*chain, under], snap=SNAP, cell=CELL)
    assert result.layers == [1, 1, 1, 0]
    assert result.n_constraints == 1


def test_sharp_turn_starts_a_new_stroke():
    # The branch leaves the node at 90 degrees, so it is not a continuation
    # and keeps the ground layer; its end is reported for the branch-merge pass.
    chain = [road([(0, 0), (1, 0)], elev=10.0), road([(1, 0), (2, 0)], elev=10.0)]
    branch = road([(1, 0), (1, 1)], elev=10.0, cls="Medium")
    under = road([(0.5, -1), (0.5, 1)], elev=0.0)
    result = compute_road_layers([*chain, branch, under], snap=SNAP, cell=CELL)
    assert result.layers == [1, 1, 0, 0]
    assert result.merges == [("Medium", 1, 1, 0, 1, 1)]


def test_snapping_joins_slightly_misaligned_endpoints():
    chain = [road([(0, 0), (1, 0)], elev=10.0), road([(1 + 1e-7, 0), (2, 0)], elev=10.0)]
    under = road([(0.5, -1), (0.5, 1)], elev=0.0)
    result = compute_road_layers([*chain, under], snap=SNAP, cell=CELL)
    assert result.layers == [1, 1, 0]


def test_split_elev_breaks_the_stroke_at_an_elevation_jump():
    chain = [road([(0, 0), (1, 0)], elev=0.0), road([(1, 0), (2, 0)], elev=10.0)]
    under = road([(1.5, -1), (1.5, 1)], elev=0.0)
    joined = compute_road_layers([*chain, under], snap=SNAP, cell=CELL)
    split = compute_road_layers([*chain, under], split_elev=True, snap=SNAP, cell=CELL)
    assert joined.layers == [1, 1, 0]
    assert split.layers == [0, 1, 0]


def test_stacked_crossings_count_upwards():
    ground = road([(0, 0), (4, 0)], elev=0.0)
    first = road([(1, -1), (1, 1)], elev=10.0)  # over ground
    second = road([(0, -0.5), (4, -0.5)], elev=20.0)  # over `first`
    result = compute_road_layers([ground, first, second], snap=SNAP, cell=CELL)
    assert result.layers == [0, 1, 2]
    assert result.n_constraints == 2


def _arc(start, heading_deg, turns, length=1.0):
    """Polyline of unit segments turning by ``turns`` degrees at each node."""
    pts = [start]
    heading = heading_deg
    headings = []
    for turn in turns:
        heading += turn
        headings.append(heading)
        x, y = pts[-1]
        pts.append(
            (
                x + length * math.cos(math.radians(heading)),
                y + length * math.sin(math.radians(heading)),
            )
        )
    return pts


def test_cycle_saturates_at_max_layer_and_warns(caplog):
    # Stroke S1 lies on the x axis; its first half is high, its second half low.
    s1 = [road([(0, 0), (1.5, 0)], elev=10.0), road([(1.5, 0), (3, 0)], elev=0.0)]
    # Stroke S2 arcs over the x axis with 50-degree bends (still "straight on"
    # for the stroke builder), crossing S1 twice: first below it, then above.
    pts = _arc((0.3, -0.5), 75.0, [0, -50, -50, -50])
    elevs = [0.0, 5.0, 10.0, 20.0]
    s2 = [road([pts[i], pts[i + 1]], elev=elevs[i]) for i in range(4)]
    with caplog.at_level(logging.WARNING, logger="cs2carto.layers"):
        result = compute_road_layers([*s1, *s2], snap=SNAP, cell=CELL, maxlayer=3)
    assert result.n_constraints == 2
    assert not result.converged
    assert result.layers == [3] * 6
    assert "could not be satisfied within 3 layers" in caplog.text


# --------------------------------------------------------------------------- #
# merge_pts
# --------------------------------------------------------------------------- #


def test_merge_pts_averages_close_points():
    merged = merge_pts([(0, 0), (0.1, 0.1), (5, 5)], thr=0.5)
    assert merged == [pytest.approx((0.05, 0.05)), (5, 5)]


def test_merge_pts_keeps_order_and_handles_empty():
    assert merge_pts([]) == []
    assert merge_pts([(1, 1), (3, 3)], thr=0.5) == [(1, 1), (3, 3)]
