"""Command line interface: ``cs2carto --data Carto --out out``."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from . import __version__
from .io import CartoData, DataError


def build_parser() -> argparse.ArgumentParser:
    """The argument parser, kept separate so docs and tests can inspect it."""
    from .render import ALL_MAPS

    parser = argparse.ArgumentParser(
        prog="cs2carto",
        description=(
            "Render Cities: Skylines II city maps from a Carto mod export. "
            "Writes map_<name>_vN.png files; N increases on every run so nothing is overwritten."
        ),
    )
    parser.add_argument("--data", default="Carto", metavar="DIR", help="Carto export folder containing GeoJSON/ and GeoTIFF/ (default: ./Carto)")  # fmt: skip
    parser.add_argument("--out", default=".", metavar="DIR", help="output folder (default: current directory)")  # fmt: skip
    parser.add_argument("--dpi", type=int, default=300, help="resolution of the thematic and terrain maps (default: 300)")  # fmt: skip
    parser.add_argument("--base-dpi", type=int, default=600, help="resolution of the base city map (default: 600)")  # fmt: skip
    parser.add_argument("--maps", nargs="+", choices=("all", *ALL_MAPS), default=["all"], metavar="MAP", help="maps to render: all or any of " + ", ".join(ALL_MAPS))  # fmt: skip
    parser.add_argument("--preview", action="store_true", help="only write a low-resolution base map and a crop of its centre")  # fmt: skip
    parser.add_argument("--fill-merge", action=argparse.BooleanOptionalAction, default=True, help="redraw branch ends over the main road at cross-layer junctions")  # fmt: skip
    parser.add_argument("--split-elev", action=argparse.BooleanOptionalAction, default=False, help="split road strokes at elevation jumps of 7.5 m or more")  # fmt: skip
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the ``cs2carto`` console script."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(message)s",
        stream=sys.stdout,
    )
    from .render import ALL_MAPS, RenderOptions, render_maps

    maps = ALL_MAPS if "all" in args.maps else tuple(dict.fromkeys(args.maps))
    opts = RenderOptions(
        maps=maps,
        dpi=args.dpi,
        base_dpi=args.base_dpi,
        fill_merge=args.fill_merge,
        split_elev=args.split_elev,
        preview=args.preview,
    )
    try:
        render_maps(CartoData(args.data), args.out, opts)
    except DataError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
