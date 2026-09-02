"""GeoJSON geometry helpers, data directory checks and output versioning."""

import json

import pytest

from cs2carto.io import CartoData, DataError, lines_of, next_version, rings_of


def test_rings_of_polygon_drops_z_and_holes():
    geom = {
        "type": "Polygon",
        "coordinates": [
            [[0, 0, 9], [1, 0, 9], [1, 1, 9], [0, 0, 9]],
            [[0.2, 0.2, 9], [0.3, 0.2, 9], [0.2, 0.3, 9]],
        ],
    }
    assert rings_of(geom) == [[(0, 0), (1, 0), (1, 1), (0, 0)]]


def test_rings_of_multipolygon_keeps_each_outer_ring():
    geom = {
        "type": "MultiPolygon",
        "coordinates": [[[[0, 0], [1, 0], [0, 1]]], [], [[[5, 5], [6, 5], [5, 6]]]],
    }
    assert rings_of(geom) == [[(0, 0), (1, 0), (0, 1)], [(5, 5), (6, 5), (5, 6)]]


def test_rings_of_rejects_other_geometries():
    assert rings_of(None) == []
    assert rings_of({"type": "Polygon", "coordinates": []}) == []
    assert rings_of({"type": "LineString", "coordinates": [[0, 0], [1, 1]]}) == []


def test_lines_of():
    assert lines_of({"type": "LineString", "coordinates": [[0, 0, 1], [1, 1, 2]]}) == [
        [(0, 0), (1, 1)]
    ]
    multi = {"type": "MultiLineString", "coordinates": [[[0, 0], [1, 0]], [], [[2, 2], [3, 3]]]}
    assert lines_of(multi) == [[(0, 0), (1, 0)], [(2, 2), (3, 3)]]
    assert lines_of({"type": "Point", "coordinates": [0, 0]}) == []
    assert lines_of(None) == []


def test_next_version_counts_every_map_family(tmp_path):
    assert next_version(tmp_path) == 1
    (tmp_path / "map_city_v3.png").touch()
    (tmp_path / "map_metro_v7.png").touch()
    (tmp_path / "map_terrain_180_v2.png").touch()
    (tmp_path / "unrelated_v99.png").touch()
    assert next_version(tmp_path) == 8


def test_require_reports_missing_root(tmp_path):
    with pytest.raises(DataError, match="not found"):
        CartoData(tmp_path / "nowhere").require(vectors=("zoning",))


def test_require_lists_missing_layers(tmp_path):
    (tmp_path / "GeoJSON").mkdir()
    (tmp_path / "GeoJSON" / "POI_Location.json").write_text("{}")
    data = CartoData(tmp_path)
    with pytest.raises(DataError) as info:
        data.require(vectors=("poi", "zoning"), rasters=("depth",))
    message = str(info.value)
    assert "Zoning_Boundary.json" in message
    assert "Depth.tif" in message
    assert "POI_Location.json" not in message


def test_load_features_reads_utf8_bom(tmp_path):
    (tmp_path / "GeoJSON").mkdir()
    payload = {
        "type": "FeatureCollection",
        "features": [{"properties": {"Name": "公园"}, "geometry": None}],
    }
    (tmp_path / "GeoJSON" / "POI_Location.json").write_text(
        json.dumps(payload), encoding="utf-8-sig"
    )
    feats = CartoData(tmp_path).load_features("poi")
    assert feats[0]["properties"]["Name"] == "公园"


def test_load_features_missing_file(tmp_path):
    with pytest.raises(DataError, match="Missing Carto layer"):
        CartoData(tmp_path).load_features("routes")
