"""Map Carto feature properties to map styles and marker groups."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from .style import BUILDING, INDUSTRY, ROAD_CLASSES, ZONE, ZONE_FALLBACK, BuildingStyle, darken

Props = Mapping[str, Any]

# --------------------------------------------------------------------------- #
# Density
# --------------------------------------------------------------------------- #

_DENSITY_RULES = (
    ("High", ("高密度", "High", "廉租")),
    ("Medium", ("中密度", "Medium", "联排")),
    ("Low", ("低密度", "Low", "独栋", "半独立")),
)


def density_of(zone_name: object) -> str:
    """Infer ``"Low"``/``"Medium"``/``"High"`` from a localised zone name.

    Buildings carry no structured density field, only the display name of
    their zone. Unknown names default to Medium.
    """
    name = str(zone_name)
    for density, words in _DENSITY_RULES:
        if any(word in name for word in words):
            return density
    return "Medium"


# --------------------------------------------------------------------------- #
# Industry specialisation
# --------------------------------------------------------------------------- #

_INDUSTRY_RULES: tuple[tuple[str, frozenset[str], tuple[str, ...]], ...] = (
    # (palette key, Category tags, name keywords)
    ("agri", frozenset({"Farmland", "Ranch"}), ("农业", "Farm")),
    ("forest", frozenset({"Forestry"}), ("林业", "Forest")),
    ("mine", frozenset({"Quarry"}), ("采矿", "矿", "Min")),
    ("oil", frozenset({"OilField"}), ("石油", "油井", "Oil")),
    ("fish", frozenset({"Fishery"}), ("养鱼", "捕鱼", "渔")),
)


def special_industry(categories: Iterable[str], name: object) -> str | None:
    """Return the palette colour of a specialised industry, or ``None``.

    ``categories`` are the building's ``Category`` tags (structured, checked
    first); ``name`` is the localised zone name used as a fallback.
    """
    cats = set(categories)
    text = str(name)
    for key, tags, words in _INDUSTRY_RULES:
        if cats & tags or any(w in text for w in words):
            return INDUSTRY[key]
    return None


def industrial_colour(name: object, categories: Iterable[str] = ()) -> str:
    """Colour of an industrial zone or building, generic industry if unknown."""
    return special_industry(categories, name) or INDUSTRY["generic"]


# --------------------------------------------------------------------------- #
# Zoning cells and buildings
# --------------------------------------------------------------------------- #


def zone_colour(props: Props) -> str:
    """Fill colour of a ``Zoning_Boundary`` cell."""
    zoning = props.get("Zoning", "")
    if zoning == "Industrial":
        return industrial_colour(props.get("Name", ""))
    family = ZONE.get(zoning)
    if not family:
        return ZONE_FALLBACK
    return family.get(props.get("Density", "Medium"), family["Medium"])


def categories_of(props: Props) -> set[str]:
    """Split a comma-separated ``Category`` property into a set of tags."""
    return set(str(props.get("Category", "")).split(", "))


_EXTRACTOR_TAGS = frozenset({"Farmland", "Forestry", "Quarry", "OilField", "Fishery", "Ranch"})
_UTILITY_TAGS = frozenset({"Power", "Sewage", "Water", "Waste", "Communication", "Maintenance"})
_CIVIC_TAGS = frozenset({"Post", "Research", "Disaster"})


def building_style(props: Props) -> BuildingStyle:
    """Fill, edge colour and zorder of a ``Building_Boundary`` polygon.

    Service buildings get the fixed :data:`~cs2carto.style.BUILDING` colours.
    Zoned (RICO) buildings take their zone family's colour by density,
    darkened a little so they read against the zoning cells beneath them.
    """
    cat = categories_of(props)
    if "Park" in cat:
        return BUILDING["park"]
    if "Transportation" in cat:
        return BUILDING["transport"]
    if "Health" in cat:
        return BUILDING["health"]
    if "Education" in cat:
        return BUILDING["education"]
    if "Police" in cat:
        return BUILDING["police"]
    if "Fire" in cat:
        return BUILDING["fire"]
    if "Admin" in cat:
        return BUILDING["admin"]
    if "Mortuary" in cat:
        return BUILDING["cemetery"]
    if cat & _UTILITY_TAGS:
        return BUILDING["utility"]
    name = props.get("Zone", "")
    if props.get("Object") == "Extractor" or cat & _EXTRACTOR_TAGS:
        colour = industrial_colour(name, cat)
        return (darken(colour, 0.90), darken(colour, 0.72), 20)
    if "Public" in cat or cat & _CIVIC_TAGS:
        return BUILDING["civic"]
    if "Parking" in cat:
        return BUILDING["parking"]
    zoning = props.get("Zoning", "")
    if zoning == "Industrial":
        colour = industrial_colour(name, cat)
        return (darken(colour, 0.92), darken(colour, 0.74), 20)
    family = ZONE.get(zoning)
    if family:
        colour = family[density_of(name)]
        return (darken(colour, 0.85), darken(colour, 0.68), 20)
    return BUILDING["building"]


# --------------------------------------------------------------------------- #
# Signature buildings
# --------------------------------------------------------------------------- #

GROWTH_RE = re.compile(r"(_L[1-5]|\(L[1-5]\)|\bL[1-5]\b|\b\d+x\d+\b| - L[1-5] | L[1-5] )")
"""Growth markers in asset names of ordinary (growable) buildings.

Covers the localised variants seen in exports: ``_L5_2x2``, ``(L4)``,
``农业 03 L3``, ``工业制造 01 - L1 2x2``.
"""

_SIGNATURE_PREFIX = {"R": "residential", "C": "commercial", "O": "office", "I": "industrial"}


def signature_kind(props: Props) -> str | None:
    """Classify a signature (unique) building by land use, or ``None``.

    CS2 signature buildings are level 5, sit in a real zoning and carry no
    growth marker in their asset name; cross-checked against the example
    city this identifies exactly the unique buildings. DLC signature parts
    (``Pack10-RHSignature03_Sub01``, zoning ``None``) are recognised by
    name and typed by the letter before ``Signature``.
    """
    asset = str(props.get("Asset", ""))
    zoning = str(props.get("Zoning") or "")
    structural = (
        str(props.get("Level")) == "5"
        and zoning not in ("", "None")
        and not GROWTH_RE.search(asset)
    )
    if not (structural or "Signature" in asset):
        return None
    if "," in zoning:
        return "mixed"
    if zoning == "Residential":
        return "residential"
    if zoning == "Commercial":
        return "commercial"
    if zoning == "Office":
        return "office"
    if zoning == "Industrial":
        return "industrial"
    match = re.search(r"([A-Za-z]+)Signature", asset)
    initial = match.group(1).upper()[:1] if match else "M"
    return _SIGNATURE_PREFIX.get(initial, "mixed")


# --------------------------------------------------------------------------- #
# Network features
# --------------------------------------------------------------------------- #


def road_class(category: str) -> str:
    """Road class (``Highway``/``Large``/``Medium``/``Small``) from ``Category``."""
    return next((c for c in ROAD_CLASSES if c in category), "Small")


def waterway_kind(props: Props) -> str:
    """``"pier"`` (service lanes around piers), ``"large"`` (>= 100 m) or ``"narrow"``."""
    if "Pier" in str(props.get("Asset", "")):
        return "pier"
    if (props.get("Width") or 0) >= 100:
        return "large"
    return "narrow"


# --------------------------------------------------------------------------- #
# Points of interest
# --------------------------------------------------------------------------- #

LANDMARK_EXCLUDE: tuple[str, ...] = ("天桥", "入口", "自行车")
"""Park/attraction POIs that are street furniture rather than landmarks."""


def transport_poi_keys(category: str) -> list[str]:
    """Marker groups of a ``POITransport`` feature.

    The primary hub type (train, metro, airport, port ...) is exclusive; bus,
    tram and ferry stops are additive because a hub's bus stop is still a
    bus stop. Keys starting with ``_`` are stand-alone stops merged into
    the matching building group later.
    """
    keys: list[str] = []
    if "Building" in category and "PassengerTrain" in category:
        keys.append("train")
    elif "CargoTrain" in category:
        keys.append("cargo_train")
    elif "Building" in category and "Subway" in category:
        keys.append("metro")
    elif "StopSubway" in category:
        keys.append("_substop")
    elif "PassengerAirplane" in category:
        keys.append("airport")
    elif "Building" in category and "CargoShip" in category:
        keys.append("port_cargo")
    elif "Building" in category and "PassengerShip" in category:
        keys.append("port_pax")
    if "Building" in category and "Ferry" in category:
        keys.append("ferry")
    elif "StopFerry" in category:
        keys.append("_ferrystop")
    if "StopBus" in category or "BuildingBus" in category:
        keys.append("bus")
    if "StopTram" in category:
        keys.append("tram")
    return keys


def public_poi_key(category: str, name: object) -> str | None:
    """Marker group of a ``POIPublic`` feature, or ``None`` if not drawn."""
    if "Health" in category:
        return "hospital"
    if "Police" in category:
        return "police"
    if "Fire" in category:
        return "fire"
    if "Admin" in category:
        return "gov"
    if "EducationUniversity" in category or "EducationCollege" in category:
        return "uni"
    if "EducationHigh" in category:
        return "middle"
    if "EducationElementary" in category:
        return "elementary"
    if "Research" in category:
        return "research"
    if "Education" in category:
        return "elementary"
    if "Attraction" in category or "Park" in category:
        text = str(name)
        if not any(word in text for word in LANDMARK_EXCLUDE):
            return "landmark"
    return None
