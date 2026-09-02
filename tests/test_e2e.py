"""End-to-end render of the bundled mini export (a 660 m square of the example city)."""

import logging
from pathlib import Path

import numpy as np
import pytest

from cs2carto.cli import main
from cs2carto.io import CartoData
from cs2carto.render import ALL_MAPS, RenderOptions, render_maps

FIXTURE = Path(__file__).parent / "fixtures" / "carto-mini"

pytestmark = pytest.mark.skipif(not FIXTURE.is_dir(), reason="mini Carto export not present")


def _png(path: Path) -> np.ndarray:
    from PIL import Image

    with Image.open(path) as im:
        assert im.format == "PNG"
        return np.asarray(im.convert("RGB"))


def test_render_every_map(tmp_path, caplog):
    with caplog.at_level(logging.INFO, logger="cs2carto"):
        written = render_maps(CartoData(FIXTURE), tmp_path, RenderOptions(dpi=40, base_dpi=40))
    names = sorted(p.name for p in written)
    assert names == sorted(
        f"map_{'terrain_180' if m == 'terrain180' else m}_v1.png" for m in ALL_MAPS
    )
    for path in written:
        img = _png(path)
        assert img.shape[0] > 100 and img.shape[1] > 100
        assert img.min() < 200, f"{path.name} is blank"  # something dark was drawn
    assert "crossing constraints" in caplog.text
    assert "signature" in caplog.text


def test_second_run_gets_a_new_version(tmp_path):
    opts = RenderOptions(maps=("city",), dpi=30, base_dpi=30)
    first = render_maps(CartoData(FIXTURE), tmp_path, opts)
    second = render_maps(CartoData(FIXTURE), tmp_path, opts)
    assert [p.name for p in first] == ["map_city_v1.png"]
    assert [p.name for p in second] == ["map_city_v2.png"]
    assert first[0].exists() and second[0].exists()


def test_cli_subset_and_flags(tmp_path):
    code = main(
        [
            "--data", str(FIXTURE), "--out", str(tmp_path), "--dpi", "30", "--base-dpi", "30",
            "--maps", "metro", "terrain", "--no-fill-merge", "--split-elev",
        ]
    )  # fmt: skip
    assert code == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["map_metro_v1.png", "map_terrain_v1.png"]


def test_preview_writes_base_and_crop(tmp_path):
    written = render_maps(CartoData(FIXTURE), tmp_path, RenderOptions(dpi=30, preview=True))
    assert [p.name for p in written] == ["_preview_base.png", "_logo_preview.png"]
    assert all(p.stat().st_size > 0 for p in written)
