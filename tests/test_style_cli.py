"""Colour helpers and the command line parser."""

import pytest

from cs2carto.cli import build_parser, main
from cs2carto.style import BUILDING, ROAD, ROAD_CLASSES, darken, hex_to_rgb


def test_darken():
    assert darken("#ffffff", 0.5) == "#7f7f7f"
    assert darken("#102030", 1.0) == "#102030"
    assert darken("#c5b9a3", 0.0) == "#000000"


def test_hex_to_rgb():
    assert hex_to_rgb("#ff0080") == pytest.approx((1.0, 0.0, 128 / 255))


def test_road_styles_narrow_down_the_hierarchy():
    widths = [ROAD[c].casing_width for c in ROAD_CLASSES]
    assert widths == sorted(widths, reverse=True)
    assert all(ROAD[c].casing_width > ROAD[c].fill_width for c in ROAD_CLASSES)


def test_building_zorders_put_services_above_generic_buildings():
    assert BUILDING["building"][2] < BUILDING["park"][2] < BUILDING["health"][2]


def test_parser_defaults():
    args = build_parser().parse_args([])
    assert args.data == "Carto"
    assert args.out == "."
    assert args.dpi == 300
    assert args.base_dpi == 600
    assert args.maps == ["all"]
    assert args.fill_merge is True
    assert args.split_elev is False
    assert args.preview is False


def test_parser_flags():
    args = build_parser().parse_args(
        [
            "--data",
            "d",
            "--out",
            "o",
            "--dpi",
            "50",
            "--maps",
            "metro",
            "bus",
            "--no-fill-merge",
            "--split-elev",
        ]
    )
    assert (args.data, args.out, args.dpi) == ("d", "o", 50)
    assert args.maps == ["metro", "bus"]
    assert args.fill_merge is False
    assert args.split_elev is True


def test_parser_rejects_unknown_map():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--maps", "moon"])


def test_main_reports_missing_data(tmp_path, capsys):
    code = main(["--data", str(tmp_path / "missing"), "--out", str(tmp_path), "--maps", "city"])
    assert code == 2
    assert "not found" in capsys.readouterr().err
