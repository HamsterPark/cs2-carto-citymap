"""Colour palettes, road-class line styles and marker sizes.

Colours are hex strings understood by matplotlib. Line widths are in points
and are multiplied by :data:`WIDTH_SCALE` when drawn.
"""

from __future__ import annotations

from dataclasses import dataclass

FIGSIZE = 16
"""Figure size in inches (square)."""

WIDTH_SCALE = 1.0
"""Global multiplier applied to every line width."""

MARKER_SCALE = 0.78
"""Global multiplier applied to every marker size."""

LAND = "#f3efe7"
WATER = "#a9cfe3"

ZONE: dict[str, dict[str, str]] = {
    # Residential / commercial / office / mixed, shaded light to dark by density.
    "Residential": {"Low": "#efe6d2", "Medium": "#ddcaa6", "High": "#c9b083"},
    "Commercial": {"Low": "#f3d8cf", "Medium": "#e8b5a2", "High": "#d9947d"},
    "Office": {"Low": "#dbe7f2", "Medium": "#b1cbe6", "High": "#7ea8d4"},
    "Residential, Commercial": {"Low": "#f7e3c4", "Medium": "#edcb95", "High": "#dfb36a"},
}
ZONE_FALLBACK = "#e2ddd2"

INDUSTRY: dict[str, str] = {
    "generic": "#d9c7e0",
    "agri": "#cdd86a",
    "forest": "#6ba86a",
    "mine": "#c9a96b",
    "oil": "#8f8270",
    "fish": "#74c7bb",
}

BuildingStyle = tuple[str, str, int]
"""``(fill colour, edge colour, zorder)`` of a building polygon."""

BUILDING: dict[str, BuildingStyle] = {
    "building": ("#c5b9a3", "#b0a48d", 20),
    "parking": ("#d8d6cb", "#c1bdaf", 21),
    "park": ("#9ccf6b", "#79b04a", 22),
    "cemetery": ("#bcc7a8", "#9fae86", 22),
    "utility": ("#a9aa90", "#8f9075", 23),
    "transport": ("#9fb4c8", "#7d96ac", 24),  # transport facilities, desaturated
    "education": ("#e9cf85", "#cdae57", 25),
    "admin": ("#c2a0cf", "#a37cb5", 25),
    "civic": ("#cdb06a", "#ab8e44", 25),
    "police": ("#8f9fd0", "#6c7cb5", 26),
    "fire": ("#d97d63", "#bb5b41", 26),
    "health": ("#e29191", "#c66a6a", 26),
}


@dataclass(frozen=True)
class RoadStyle:
    """Fill and casing colour/width of one road class."""

    fill: str
    casing: str
    fill_width: float
    casing_width: float


ROAD_CLASSES: tuple[str, ...] = ("Highway", "Large", "Medium", "Small")
"""Road classes from most to least important."""

ROAD: dict[str, RoadStyle] = {
    "Highway": RoadStyle("#f29400", "#c06f12", 0.85, 1.45),
    "Large": RoadStyle("#fbc24f", "#d99e2c", 0.65, 1.10),
    "Medium": RoadStyle("#fde9a9", "#d6c47e", 0.50, 0.85),
    "Small": RoadStyle("#ffffff", "#cdc7ba", 0.36, 0.62),
}

BUTT_CAP_CLASSES = frozenset({"Highway", "Large", "Medium"})
"""Classes drawn with ``butt`` caps so layer transitions leave no seam."""

ROAD_LAYER_ZORDER = 40
"""zorder of the ground layer's casings; each layer above adds 10."""

SIGNATURE_COLOURS: dict[str, str] = {
    "residential": "#2e8b57",
    "commercial": "#1f6fb0",
    "office": "#7d3ca5",
    "industrial": "#b5912a",
    "mixed": "#d2691e",
}
SIGNATURE_EDGE = "#e8a81a"

ROUTE_PALETTE: list[str] = [
    "#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#42a5d4", "#f032e6", "#7cb342",
    "#00897b", "#9a6324", "#8e44ad", "#c0392b", "#16a085", "#d35400", "#2c3e50", "#e67e22",
]  # fmt: skip
ROUTE_DASH = [(0, (6, 3))]


def hex_to_rgb(colour: str) -> tuple[float, float, float]:
    """Convert ``#rrggbb`` to an ``(r, g, b)`` triple in the 0-1 range."""
    return tuple(int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def darken(colour: str, factor: float) -> str:
    """Scale each RGB channel of ``#rrggbb`` by ``factor`` (0-1)."""
    r, g, b = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return f"#{int(r * factor):02x}{int(g * factor):02x}{int(b * factor):02x}"
