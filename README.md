# CS2 Carto City Map Renderer

[![CI](https://github.com/HamsterPark/cs2-carto-citymap/actions/workflows/ci.yml/badge.svg)](https://github.com/HamsterPark/cs2-carto-citymap/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

**English** · [中文说明](README.zh-CN.md)

Turn a **Cities: Skylines II** save into print-quality city maps with nothing but
**matplotlib**. The input is the GeoJSON/GeoTIFF export of the third-party
[Carto](https://github.com/taipei-native/Carto) mod; the output is one detailed
base map plus twelve thematic maps. No QGIS, no geopandas, no shapely.

![Base city map](gallery/city.webp)

## Gallery

| Highways & arterials | Public transit | Metro lines | Railway lines |
|:---:|:---:|:---:|:---:|
| ![highway](gallery/highway.webp) | ![transit](gallery/transit.webp) | ![metro](gallery/metro.webp) | ![train](gallery/train.webp) |
| **Tram lines** | **Bus lines** | **Waterways** | **Terrain** |
| ![tram](gallery/tram.webp) | ![bus](gallery/bus.webp) | ![waterway](gallery/waterway.webp) | ![terrain](gallery/terrain.webp) |

The [`gallery/`](gallery/) folder also has the metro-and-rail, shipping,
street and 180°-rotated terrain maps. All previews are 1000 px WebP
downscales; the renderer writes the base map at 600 DPI (about 9600 px).

## Features

- **Road grade separation that does not cut ramps.** Overpasses are resolved
  by assigning every connected road stroke an integer layer from a system of
  difference constraints (`higher ≥ lower + 1` at each true crossing), solved
  by longest-path relaxation. Roads are then drawn layer by layer with a
  casing/fill two-pass, so flyovers stack correctly and on-ramps stay
  continuous. The algorithm and the five approaches it replaced are written
  up in [docs/road-layering.md](docs/road-layering.md).
- **Classic cartographic styling.** Zoning coloured by land use and density,
  four road classes with graded widths and casings, dashed tunnels, railway,
  metro and tram palettes, half-transparent shipping lanes, letter badges for
  hospitals, schools and other civic services, and a faint hillshade under the
  land.
- **Utilities, public services and special transport.** Badges for power
  (substation, generation/storage/dam, pylons), water and sewage, waste and
  communication (hexagons), post offices, prisons, maintenance depots,
  disaster shelters, cemeteries and crematoria (circles), plus fire-watch
  towers, the space center, helipads, bicycle and taxi stops. Power is read
  from the POI `Category` whatever its `Object`, so a plant inside a mixed
  building is still found.
- **Park districts.** `ParkDistrict` boundaries from the optional
  `Area_Boundary.json` are drawn as dashed green outlines.
- **Signature buildings and landmarks.** CS2 signature (unique) buildings are
  identified structurally (level 5, real zoning, no growth marker in the asset
  name) and drawn as diamonds coloured by land use; attractions become stars.
- **Thirteen maps from one run.** Ten thematic overlays reuse the rendered base
  map (dim it, draw the theme, save, remove), so the whole set costs little more
  than the base map alone. Per-line colouring with casings for metro, rail,
  tram, bus and shipping routes.
- **Terrain from GeoTIFF.** Elevation and water depth are reprojected from
  Carto's UTM rasters, hillshaded and composited, including a 180°-rotated
  variant with an upright title.
- **Versioned output.** Every run writes `map_<name>_vN.png` with a fresh `N`;
  nothing is ever overwritten.
- **Small dependency set.** `matplotlib`, `numpy` and `rasterio` only.

## Install

Python 3.10 or newer.

```bash
pip install git+https://github.com/HamsterPark/cs2-carto-citymap.git
```

or, from a clone:

```bash
git clone https://github.com/HamsterPark/cs2-carto-citymap.git
cd cs2-carto-citymap
pip install .
```

Either way you get a `cs2carto` command. On Windows the `rasterio` wheel
bundles GDAL, so no separate install is needed.

## Quick start

Download **`carto-example-data.zip`** (37 MB) from the
[Releases](../../releases) page, unzip it so that you have a `Carto/` folder
with `GeoJSON/` and `GeoTIFF/` inside, then:

```bash
cs2carto --data Carto --out out
```

This writes all thirteen maps into `out/`. Useful options:

```text
--maps city highway transit   render only some maps (see --help for the names)
--dpi 150 --base-dpi 300      faster, smaller output (defaults: 300 / 600)
--preview                     just the base map at low resolution plus a centre crop
--no-fill-merge               skip the branch-merge pass at cross-layer junctions
--split-elev                  let a road's layer change at elevation jumps of 7.5 m
```

Rendering the example city (246k zoning cells, 18k buildings, 21k network
features) takes about 1½ minutes at `--dpi 100 --base-dpi 100` and about
3½ minutes at the default resolution on a desktop CPU, single-threaded. At
the default resolution the base map is a 29 MB PNG and the thematic maps
4–8 MB each. Peak memory is around 6 GB, most of it the 244 MB
`Zoning_Boundary.json` parsed into Python objects.

## Using your own city

1. In Cities: Skylines II, install **Carto** from Paradox Mods and export your
   city. Carto writes GeoJSON, GeoTIFF and Shapefile layers.
2. Point `--data` at the export folder. The renderer reads

   ```text
   Carto/
   ├── GeoJSON/  Zoning_Boundary.json  Building_Boundary.json  Network_Centerline.json
   │             Route_Centerline.json  POI_Location.json
   └── GeoTIFF/  Elevation.tif  Depth.tif
   ```

3. `cs2carto --data <that folder> --out <where you want the maps>`

Carto's GeoJSON is EPSG:4326 with a UTF-8 BOM and its GeoTIFFs are UTM; both
are handled (BOM-aware reads, on-the-fly reprojection of the rasters onto the
same grid). A missing layer produces a short error listing what is absent.

## How it works

```text
Carto export ──► io.py        read GeoJSON layers, drop z, versioned output names
             ──► classify.py  properties → colours, styles, marker groups
             ──► layers.py    strokes → crossings → difference constraints → integer layers
             ──► raster.py    reproject Elevation/Depth, water mask, hillshade
             ──► render.py    base map, ten overlays on the same figure, terrain maps
             ──► cli.py       argparse front end
```

- **Layering** (`layers.py`). Feature ends are snapped and joined into strokes
  by good continuation (tangents within 60° of straight on). Segment pairs
  sharing a cell of a spatial hash are tested for a strict interior crossing;
  each crossing with at least 1 m of elevation difference gives one constraint
  between strokes. Bellman-Ford style relaxation yields the minimal integer
  layering, clamped at five layers. High-class roads get `butt` caps and every
  lower branch ending at a higher stroke is redrawn over it, which is what
  keeps junctions seamless.
- **Classification** (`classify.py`). Carto's structured fields come first:
  building and POI `Category` tags, zoning `Density`, network `Object`/`Form`/
  `Width`. Only a building's density and the specialisation of an industrial
  zoning cell exist solely as localised names, and for those a keyword fallback
  covers English and Chinese exports.
- **Overlays** (`render.py`). The base map is drawn once. Each thematic map
  adds a translucent white rectangle, its own artists and a title, saves, and
  removes them again.
- **Rasters** (`raster.py`). Both GeoTIFFs are warped to EPSG:4326 with
  `rasterio`; depth is warped onto the elevation grid so the hillshade can
  leave water unshaded.

## Development

```bash
git clone https://github.com/HamsterPark/cs2-carto-citymap.git
cd cs2-carto-citymap
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check . && ruff format --check .
pytest
```

The test suite runs in a few seconds. It covers the geometry and layering
code on synthetic networks, the classifiers, IO and the CLI, and renders all
thirteen maps end to end from `tests/fixtures/carto-mini`, a 660 m square of
the example city (650 KB). `scripts/make_fixture.py` regenerates that fixture
from a full export. CI runs the same checks on Python 3.10 to 3.13.

## Limitations

- **Localised names.** Building density and industrial specialisation are
  read from display names; exports in languages other than English or Chinese
  fall back to medium density and generic industry.
- **Degree coordinates.** The map is drawn in EPSG:4326 with an equal aspect
  ratio, and all tolerances are in degrees. This is exact for Carto's
  georeferencing at 0° N; an export placed elsewhere would be stretched.
- **Layer limit and cycles.** Layers are clamped to five. A ramp that crosses
  itself, or a stack deeper than that, cannot be satisfied; the solver logs a
  warning and saturates the affected strokes (the example city triggers this
  on 529 of 14,817 road features).
- **Fonts.** Labels use Microsoft YaHei and the letter badges Segoe UI Light
  when installed; elsewhere matplotlib falls back to DejaVu Sans and the badges
  look heavier.
- **Single-threaded.** Pure Python; the example city takes minutes, not
  seconds, and needs a few gigabytes of RAM.

## License

- Code: [MIT](LICENSE).
- Gallery images, the example city data and the test fixture:
  [CC BY 4.0](LICENSE-ASSETS).

## Acknowledgements

- [Carto](https://github.com/taipei-native/Carto), the independent third-party
  mod that exports the GeoJSON/GeoTIFF layers. This project only renders its
  output.
- Cities: Skylines II © Colossal Order / Paradox Interactive. This is an
  unofficial fan project.
- Developed with the help of Claude Code (Anthropic).
