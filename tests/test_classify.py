"""Feature classification: densities, industries, buildings, POIs."""

import pytest

from cs2carto import classify
from cs2carto.style import BUILDING, INDUSTRY, ZONE, ZONE_FALLBACK, darken

# --------------------------------------------------------------------------- #
# density
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("zone", "density"),
    [
        ("法国高密度办公楼", "High"),
        ("荷兰中密度联排住宅", "Medium"),
        ("北美低密度滨水住宅", "Low"),
        ("英国低密度联排住宅", "Low"),  # explicit density wins over the row-housing hint
        ("法国廉租住宅", "High"),  # low-rent housing is high density
        ("Low Rent Housing", "High"),
        ("High Density Residential", "High"),
        ("Medium Density Office", "Medium"),
        ("Low Density Commercial", "Low"),
        ("European Row Housing", "Medium"),
        ("UK Detached Housing", "Low"),
        ("中式合院住宅", "Medium"),  # no hint at all: default
        (None, "Medium"),
    ],
)
def test_density_of(zone, density):
    assert classify.density_of(zone) == density


# --------------------------------------------------------------------------- #
# industry
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("categories", "name", "key"),
    [
        ({"Farmland"}, "工业设施", "agri"),  # structured tag beats the generic name
        ({"Ranch"}, "", "agri"),
        ({"Forestry"}, "", "forest"),
        ({"Quarry"}, "", "mine"),
        ({"OilField"}, "", "oil"),
        ({"Fishery"}, "", "fish"),
        (set(), "农业区枢纽", "agri"),
        (set(), "林业区枢纽", "forest"),
        (set(), "采矿区枢纽", "mine"),
        (set(), "海上油井区域枢纽", "oil"),
        (set(), "捕鱼以及开放水域养鱼区域枢纽", "fish"),
        (set(), "Farming Hub", "agri"),
        (set(), "Ore Mining Area", "mine"),
        (set(), "Oil Drilling", "oil"),
        (set(), "Fishing Harbour", "fish"),
    ],
)
def test_special_industry(categories, name, key):
    assert classify.special_industry(categories, name) == INDUSTRY[key]


def test_special_industry_english_keywords_need_a_word_start():
    # "Store" contains "ore", "Moore" contains "oore": neither is a mine.
    assert classify.special_industry(set(), "Store Street Industry") is None
    assert classify.special_industry(set(), "工业设施") is None
    assert classify.industrial_colour("工业设施") == INDUSTRY["generic"]


# --------------------------------------------------------------------------- #
# zoning cells
# --------------------------------------------------------------------------- #


def test_zone_colour_uses_structured_zoning_and_density():
    assert (
        classify.zone_colour({"Zoning": "Residential", "Density": "High"})
        == ZONE["Residential"]["High"]
    )
    assert classify.zone_colour({"Zoning": "Office"}) == ZONE["Office"]["Medium"]
    assert (
        classify.zone_colour({"Zoning": "Commercial", "Density": "Generic"})
        == ZONE["Commercial"]["Medium"]
    )


def test_zone_colour_industrial_by_name_and_unknown_zoning():
    assert classify.zone_colour({"Zoning": "Industrial", "Name": "农业区枢纽"}) == INDUSTRY["agri"]
    assert classify.zone_colour({"Zoning": "Industrial", "Name": "工业设施"}) == INDUSTRY["generic"]
    assert classify.zone_colour({"Zoning": "Something"}) == ZONE_FALLBACK


# --------------------------------------------------------------------------- #
# buildings
# --------------------------------------------------------------------------- #


def test_building_style_service_categories():
    assert classify.building_style({"Category": "Public, Park"}) == BUILDING["park"]
    assert (
        classify.building_style({"Category": "Extension, Public, Transportation"})
        == BUILDING["transport"]
    )
    assert classify.building_style({"Category": "Public, Health"}) == BUILDING["health"]
    assert classify.building_style({"Category": "Public, Sewage, Water"}) == BUILDING["utility"]
    assert classify.building_style({"Category": "Public, Post"}) == BUILDING["civic"]
    assert classify.building_style({"Category": "Public, Parking, Post"}) == BUILDING["civic"]
    assert classify.building_style({"Category": "Extension, Parking"}) == BUILDING["parking"]
    assert classify.building_style({"Category": "Decoration"}) == BUILDING["building"]


def test_building_style_park_beats_transport():
    assert classify.building_style({"Category": "Public, Park, Transportation"}) == BUILDING["park"]


def test_building_style_extractor_and_zoned():
    farm = classify.building_style(
        {"Category": "Farmland", "Object": "Extractor", "Zone": "农业区枢纽"}
    )
    assert farm == (darken(INDUSTRY["agri"], 0.90), darken(INDUSTRY["agri"], 0.72), 20)
    generic = classify.building_style(
        {"Category": "Property", "Zoning": "Industrial", "Zone": "工业设施"}
    )
    assert generic == (darken(INDUSTRY["generic"], 0.92), darken(INDUSTRY["generic"], 0.74), 20)
    high = ZONE["Residential"]["High"]
    home = classify.building_style(
        {"Category": "Property", "Zoning": "Residential", "Zone": "北美高密度住宅"}
    )
    assert home == (darken(high, 0.85), darken(high, 0.68), 20)


# --------------------------------------------------------------------------- #
# signature buildings
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("props", "kind"),
    [
        ({"Level": 5, "Zoning": "Residential", "Asset": "EU_SignatureTower"}, "residential"),
        ({"Level": 5, "Zoning": "Residential, Commercial", "Asset": "Mixed Landmark"}, "mixed"),
        ({"Level": 5, "Zoning": "Office", "Asset": "FR_OfficeHigh01_L5_2x4"}, None),  # growable
        ({"Level": 5, "Zoning": "Commercial", "Asset": "UK Town Centre Shop 09 (L5)"}, None),
        ({"Level": 5, "Zoning": "Commercial", "Asset": "北美高层商业 01 - L5 2x2"}, None),
        ({"Level": 4, "Zoning": "Commercial", "Asset": "Unique Shop"}, None),  # not level 5
        ({"Level": 5, "Zoning": "None", "Asset": "Plaza"}, None),  # no real zoning
        ({"Level": 0, "Zoning": "None", "Asset": "Pack10-OHSignature04_Sub01"}, "office"),
        ({"Level": 0, "Zoning": "None", "Asset": "Pack10-RHSignature03_Sub02"}, "residential"),
        ({"Level": 0, "Zoning": "None", "Asset": "Pack10-MSignature01_Sub01"}, "mixed"),
    ],
)
def test_signature_kind(props, kind):
    assert classify.signature_kind(props) == kind


# --------------------------------------------------------------------------- #
# network
# --------------------------------------------------------------------------- #


def test_road_class():
    assert classify.road_class("Highway, Bus") == "Highway"
    assert classify.road_class("Medium, Bicycle, Tram") == "Medium"
    assert classify.road_class("Bicycle") == "Small"


def test_waterway_kind():
    assert classify.waterway_kind({"Asset": "Assets.NAME[Pier Boatway]", "Width": 46.0}) == "pier"
    assert classify.waterway_kind({"Asset": "普通航道", "Width": 210.0}) == "large"
    assert classify.waterway_kind({"Asset": "狭窄航道", "Width": 46.0}) == "narrow"
    assert classify.waterway_kind({}) == "narrow"


# --------------------------------------------------------------------------- #
# points of interest
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("category", "keys"),
    [
        ("BuildingPassengerTrain", ["train"]),
        ("BuildingPassengerTrain, StopBus", ["train", "bus"]),  # hub bus stops are still bus stops
        ("StopCargoTrain", ["cargo_train"]),
        ("BuildingSubway", ["metro"]),
        ("StopSubway", ["_substop"]),
        ("StopPassengerAirplane, BuildingBus", ["bus"]),  # gate stops are not airports
        ("BuildingPassengerAirplane", ["airport"]),
        # an airport with its own train station gets both markers
        (
            "BuildingBus, BuildingCargoAirplane, BuildingPassengerAirplane, BuildingPassengerTrain, BuildingTaxi",
            ["train", "airport", "bus"],
        ),
        ("SpaceCenter", ["space"]),
        ("Helipad", ["helipad"]),
        ("BuildingBicycle, Park", ["bike"]),
        ("StopTaxi", ["taxi"]),
        ("BuildingCargoShip", ["port_cargo"]),
        ("BuildingPassengerShip, BuildingFerry", ["port_pax", "ferry"]),
        ("StopFerry", ["_ferrystop"]),
        ("StopTram", ["tram"]),
        ("TrafficLight", []),
    ],
)
def test_transport_poi_keys(category, keys):
    assert classify.transport_poi_keys(category) == keys


@pytest.mark.parametrize(
    ("category", "name", "key"),
    [
        ("Health", "医院", "hospital"),
        ("Police", "", "police"),
        ("EducationUniversity", "", "uni"),
        ("EducationHigh", "", "middle"),
        ("EducationElementary", "", "elementary"),
        ("Education", "", "elementary"),
        ("Research", "", "research"),
        ("Attraction", "Westmont Tower", "landmark"),
        ("Park", "都市小公园", "landmark"),
        ("Park", "中型行人天桥", None),  # pedestrian bridge (Chinese export)
        ("Park", "Large Pedestrian Bridge", None),  # pedestrian bridge (English export)
        ("Park", "侧面入口", None),
        ("Park", "Side Entrance", None),
        ("Park", "Bicycle Parking", None),
        ("Parking", "", None),  # "Park" must not match "Parking"
        ("Post, Parking", "", "post"),
        ("Fire", "", "fire"),
        ("FireWatchTower", "", "firewatch"),
        ("Prison", "", "prison"),
        ("Maintenance", "", "maintenance"),
        ("Disaster", "", "disaster"),
        ("MortuaryCemetery", "", "mortuary"),
        ("MortuaryCrematorium", "", "mortuary"),
        ("TrafficLight", "", None),
    ],
)
def test_public_poi_key(category, name, key):
    assert classify.public_poi_key(category, name) == key


@pytest.mark.parametrize(
    ("obj", "category", "keys"),
    [
        ("POIUtility", "PowerSubstation", ["substation"]),
        ("POIUtility", "Communication, PowerSubstation", ["substation"]),
        ("POIUtility", "PowerBattery, PowerTurbine", ["powerplant"]),
        ("POIUtility", "PowerDam", ["powerplant"]),
        ("POIUtility", "UtilityPylon", ["pylon"]),
        ("POIUtility", "UtilityPole", []),
        ("POIUtility", "Sewage, Water", ["water"]),
        ("POIUtility", "Waste", ["waste"]),
        ("POIUtility", "Communication", ["comm"]),
        # power inside mixed public / transport buildings is still caught
        (
            "POIPublic",
            "Communication, Disaster, PowerBattery, PowerSubstation, StoreTelecom",
            ["substation"],
        ),
        ("POITransport", "PowerPlant, BuildingBus, BuildingPassengerTrain", ["powerplant"]),
        ("POIPublic", "Water, Park", []),
        ("POIPrivate", "StoreGasStation", []),
    ],
)
def test_utility_poi_keys(obj, category, keys):
    assert classify.utility_poi_keys(obj, category) == keys
