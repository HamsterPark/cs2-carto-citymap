# Road layering: grade separation without fragmenting ramps

This note documents the one genuinely hard problem in the renderer: drawing
a road network so that overpasses visibly stack on top of the roads they
cross **and** every connected road, above all a climbing on-ramp, stays a
continuous line. The two goals fight each other in a 2-D renderer, and it
took six attempts to find an approach that satisfies both. The final
algorithm lives in [`src/cs2carto/layers.py`](../src/cs2carto/layers.py).

## The problem

Carto exports the road network as `Network_Centerline`: about 15,000
`LineString` features for roads alone in the example city. Each feature
carries

| property    | values                                   | note                                              |
|-------------|------------------------------------------|---------------------------------------------------|
| `Category`  | `Highway` / `Large` / `Medium` / `Small` | road class                                        |
| `Form`      | `Normal` / `Elevated` / `Tunnel`         | relation to the ground                            |
| `Elevation` | float, metres                            | **one absolute value per feature**, terrain included |
| geometry    | vertices in EPSG:4326                    | features are split at junctions                   |

There is no OSM-style integer `layer` tag, and the single elevation value
per feature says nothing about where along a ramp the height changes.

Roads are drawn the classic way: a wide dark *casing* under a narrower
*fill*. When two roads meet, matplotlib's `zorder` decides which one covers
the other. A "cut" appears whenever the casing of road A is drawn above the
fill of the road B that joins it: the casing colour shows through at the
seam and B looks chopped. The standard remedy is a **global two-pass** —
all casings first, then all fills — which is seamless, but only if every
road is on the same layer. The moment some roads must cover others, the
same mechanism that produces an overpass also produces cuts.

## What did not work

Each attempt failed for the same underlying reason: the layer was a
property of a point or of a single feature, not of the whole road.

1. **Elevation as `zorder`.** Casing at `z = elevation`, fill at
   `z = elevation + ε`. One parameter ε is simultaneously the casing/fill
   gap, the overpass threshold and the cut tolerance; no value serves all
   three. Ramps were cut wherever neighbouring features differed by more
   than ε.
2. **Discrete 6 m elevation bins.** Hard seams at every bin border; a ramp
   spanning several bins looked segmented.
3. **Union-find over elevated features.** One shared layer per connected
   structure removed most internal cuts, but the ground-to-structure
   transition still cut, and imprecise endpoint coordinates fractured
   structures that should have been one.
4. **Flatten everything.** Zero cuts, zero overpasses.
5. **Per-crossing bridge caps.** Draw the map flat, detect every pair of
   segments that cross strictly in their interiors (a genuine grade
   separation, since planar junctions share a node) and paint a short cap
   of the higher road over the crossing. Correct in theory, but in a dense
   interchange a lower ramp is hole-punched by every road above it and
   shatters.
6. **Three layers by `Form`** (tunnel / ground / elevated). Clean and
   seam-free within each layer, but every elevated-over-elevated crossing
   collapses into one plane, so stacked interchanges lose their over/under.

The diagnosis that follows from (5) and (6): the layer must be a consistent
integer assigned to an entire connected road, derived from all crossings at
once.

## The algorithm

The layer assignment is a small system of *difference constraints*, solved
before anything is drawn.

### 1. Build strokes by good continuation

Feature endpoints are snapped to a grid (`snap = 6e-6°`, roughly 0.7 m near
the equator, where Carto georeferences the map). At every node the ends of
the incident features are paired greedily: the pair whose unit tangents are
closest to opposite is joined first, and a pair is only joined when the dot
product of the tangents is at most -0.5 (a deflection of at most 60°).
Joined features are merged with union-find. The result is a set of
*strokes*: roads that a driver would perceive as one continuous line, which
is exactly the unit that must never be cut.

`--split-elev` optionally refuses to join two features whose elevation
differs by 7.5 m or more, so that a stroke's layer can change along its
length. It is off by default because the branch-merge pass below handles
the transition better.

### 2. Detect true crossings

Every segment of every feature is hashed into a coarse spatial grid
(`cell = 0.0006°`, about 65 m). For each pair of segments sharing a cell, a
strict interior intersection test is run: the intersection parameters must
lie in `(0.01, 0.99)` on both segments. Shared endpoints and T-junctions are
therefore never crossings. Pairs inside the same stroke are ignored, and so
are pairs whose elevations differ by less than 1 m.

### 3. Constraints

Each remaining crossing yields one constraint between strokes:

```
layer(higher) >= layer(lower) + 1
```

using the feature elevations to decide which road is on top. Connectivity
was already folded into the strokes, so no equality constraints are needed.

### 4. Solve

A system of difference constraints is a longest-path problem. Starting
from all layers at zero, the constraints are relaxed Bellman-Ford style
until nothing changes, with the layer clamped at `maxlayer = 5` and the
sweep count bounded by `maxlayer + 2`. Feasible systems converge to the
minimum-range integer layering; infeasible ones (see limitations) saturate
at the clamp.

### 5. Render layer by layer

For each layer in ascending order, all casings are drawn, then all fills,
at `zorder = 40 + 10·L` and `40 + 10·L + 5` respectively, with road classes
ordered Small → Medium → Large → Highway inside each pass. Within a layer
the two-pass rule keeps every junction seamless; across layers a higher
layer cleanly occludes a lower one, including elevated-over-elevated.
Tunnels are dashed underneath everything, and railways sit between the
ground layer and the first elevated layer.

Two details remove the seams that remain where a road changes layer:

- `Highway`, `Large` and `Medium` roads use `butt` line caps, so a
  feature's end never pokes out from under the fill of its neighbour on
  the next layer.
- **Branch merge.** At every node where strokes of different layers meet,
  the last segment (at most `0.0003°`, about 33 m) of each lower stroke is
  redrawn in its fill colour at the higher layer's fill `zorder`. The branch
  appears to flow into the main road instead of ending at its casing.

On the example city this takes about 16 s in pure Python: 14,817 road
features become 6 layers from 1,152 crossing constraints, with 2,181
cross-layer junctions patched by the branch-merge pass.

## Known limitations

- **Cycles.** A spiral ramp or a loop that climbs over itself yields a
  positive cycle in the constraint graph, which no single integer layering
  can satisfy. The solver simply saturates those strokes at `maxlayer` and
  logs a warning. The principled fix is a minimum feedback-arc-set
  relaxation that drops the fewest crossing constraints inside the
  offending component and resolves those crossings with local caps.
- **Units are degrees.** All tolerances are in longitude/latitude degrees
  and assume Carto's near-equator georeferencing; a differently
  georeferenced export would need them rescaled.
- **One elevation per feature.** The over/under decision at a crossing
  uses whole-feature elevations, which is reliable for relative order but
  cannot locate where along a feature the height changes.
- **Grid snapping.** Endpoints that fall on either side of a snap-grid
  boundary land in different nodes. It has not been observed on the example
  city, but a KD-tree radius query would be more robust.
- **Missed corner crossings.** A segment is registered in the cells of
  sample points spaced one cell apart, so a segment that clips a cell's
  corner between two samples can be missed. Rare, and only ever costs a
  constraint.

## References

- Cormen, Leiserson, Rivest, Stein, *Introduction to Algorithms*, §24.4
  "Difference constraints and shortest paths".
- Thomson, R. C. and Richardson, D. E. (1999), "The 'good continuation'
  principle of perceptual organization applied to the generalization of
  road networks", *Proc. 19th International Cartographic Conference*.
- Eades, P., Lin, X. and Smyth, W. F. (1993), "A fast and effective
  heuristic for the feedback arc set problem", *Information Processing
  Letters* 47(6).
- OpenStreetMap Carto / osm2pgsql, whose `z_order = 10 × layer + class`
  ordering the per-layer `zorder` scheme mirrors.
