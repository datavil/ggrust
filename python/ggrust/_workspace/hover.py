"""Hover tooltips of a plot in the terminal: find what is under the cursor, say what it is.

The kernel builds the tooltips payload the HTML output embeds
(``ggrust._ggrust.render_png_with_tooltips``: hover targets in scene pixels and every row's
text, formatted by the Rust core). ``HoverIndex`` reads it once and answers
``lookup(x, y)`` the way ``js/ggrust.js`` does (same constants and rules: nearest
point within its reach, every shape under the cursor, bars and lines along x, one
layer, the closest, wins), with a grid of 32 px cells so a large scatter answers in
microseconds. ``Tooltip`` is the text to show (title, label/value lines, side values,
marker color). This module does not draw: the app's ``TooltipBox`` does.

Not here (as yet): ``anchor`` placement, ``min_width``, and the interactive legend's
hidden keys (the terminal has no legend toggles).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Literal, TypedDict

from ggrust._workspace.errors import HoverError

# lets-plot constants, as in js/ggrust.js (TooltipDefaults, LocatedTargetsPicker)
POINT_REACH = 5.1  # px beyond a point's radius
CUTOFF = 30.0  # px: nearest targets farther away are ignored
AREA_DISTANCE = 15.0  # shapes under the cursor rank behind close points
CELL = 32.0  # px per grid cell of the index
MAX_HITS = 8  # boxes shown at once (stacked bars), as the terminal has little room

Lookup = Literal["nearest", "hover", "hover_x"]


class TextColumn(TypedDict, total=False):
    """A dictionary-encoded text column of the payload: ``values[codes[row]]``."""

    label: str | None
    values: list[str]
    codes: list[int]


@dataclass(frozen=True)
class Line:
    """One line of a tooltip.

    Attributes
    ----------
    label : str or None
        The bold label (an aesthetic's scale name), or None for a value alone.
    value : str
        The value, formatted by the Rust core.
    """

    label: str | None
    value: str


@dataclass(frozen=True)
class Tooltip:
    """What one target's tooltip shows.

    Attributes
    ----------
    title : str or None
        The bold title line.
    lines : tuple of Line
        The general lines.
    side : tuple of str
        Side values (boxplot statistics), top to bottom.
    marker : str or None
        The CSS color of the marker bar (``#rrggbb`` or ``rgba(...)``).
    x, y : float
        The point the tooltip points at, in scene pixels.
    axis_x, axis_y : str or None
        The text of the axis tooltips (lets-plot shows them on the panel's bottom
        and left edges), or None.
    panel : tuple of float
        The panel's ``(x, y, width, height)`` in scene pixels, where the axis
        tooltips sit.
    """

    title: str | None
    lines: tuple[Line, ...]
    side: tuple[str, ...]
    marker: str | None
    x: float
    y: float
    axis_x: str | None = None
    axis_y: str | None = None
    panel: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    @property
    def is_empty(self) -> bool:
        """Whether there is nothing to show, axis tooltips included."""
        return (
            self.title is None
            and not self.lines
            and not self.side
            and self.axis_x is None
            and self.axis_y is None
        )


def _text(column: TextColumn | None, row: int) -> str | None:
    """Return the text of ``row`` in a dictionary-encoded column, or None."""
    if not column:
        return None
    codes = column.get("codes") or []
    if not 0 <= row < len(codes):
        return None
    code = codes[row]
    values = column.get("values") or []
    return values[code] if 0 <= code < len(values) else None


def _floats(value: object, path: str) -> list[float]:
    if not isinstance(value, list) or not all(
        isinstance(item, int | float) and not isinstance(item, bool) for item in value
    ):
        raise HoverError(f"tooltips payload: {path} is not a list of numbers")
    return [float(item) for item in value]


def _ints(value: object, path: str) -> list[int]:
    if not isinstance(value, list) or not all(
        isinstance(item, int) and not isinstance(item, bool) for item in value
    ):
        raise HoverError(f"tooltips payload: {path} is not a list of integers")
    return list(value)


@dataclass
class LayerIndex:
    """One layer in one panel: its targets, text and grid.

    Attributes
    ----------
    panel : tuple of float
        ``(x, y, width, height)`` in scene pixels.
    lookup : {"nearest", "hover", "hover_x"}
        How targets are found.
    kind : {"points", "rects", "vertices", "polygons"}
        The targets' shape.
    content : dict
        The payload's layer (text columns).
    """

    panel: tuple[float, float, float, float]
    lookup: Lookup
    kind: str
    content: dict[str, object]
    x: list[float] = field(default_factory=list)
    y: list[float] = field(default_factory=list)
    radius: list[float] = field(default_factory=list)
    width: list[float] = field(default_factory=list)
    height: list[float] = field(default_factory=list)
    line: list[int] = field(default_factory=list)
    rings: list[list[float]] = field(default_factory=list)
    rows: list[int] = field(default_factory=list)
    cells: dict[tuple[int, int], list[int]] = field(default_factory=dict)
    vertex_lines: list[list[int]] = field(default_factory=list)

    def extent(self, index: int) -> tuple[float, float, float, float]:
        """Target ``index`` as ``(x0, y0, x1, y1)``, its reach included."""
        if self.kind == "points":
            reach = self.radius[index] + POINT_REACH
            return (
                self.x[index] - reach,
                self.y[index] - reach,
                self.x[index] + reach,
                self.y[index] + reach,
            )
        if self.kind == "vertices":
            return (
                self.x[index] - POINT_REACH,
                self.y[index] - POINT_REACH,
                self.x[index] + POINT_REACH,
                self.y[index] + POINT_REACH,
            )
        if self.kind == "rects":
            return (
                self.x[index],
                self.y[index],
                self.x[index] + self.width[index],
                self.y[index] + self.height[index],
            )
        ring = self.rings[index]
        xs, ys = ring[0::2], ring[1::2]
        if not xs or not ys:
            return (math.inf, math.inf, -math.inf, -math.inf)
        return (min(xs), min(ys), max(xs), max(ys))

    def build(self) -> None:
        """Bucket every target's extent (clipped to the panel) into grid cells."""
        along_x = self.lookup == "hover_x"
        left, top, width, height = self.panel
        for index in range(len(self.rows)):
            x0, y0, x1, y1 = self.extent(index)
            x0, y0 = max(x0, left), max(y0, top)
            x1, y1 = min(x1, left + width), min(y1, top + height)
            if not (x0 <= x1 and y0 <= y1):
                continue
            r0 = 0 if along_x else math.floor(y0 / CELL)
            r1 = 0 if along_x else math.floor(y1 / CELL)
            for column in range(math.floor(x0 / CELL), math.floor(x1 / CELL) + 1):
                for row in range(r0, r1 + 1):
                    self.cells.setdefault((column, row), []).append(index)
        if along_x and self.kind == "vertices":
            lines: dict[int, list[int]] = {}
            for index, number in enumerate(self.line):
                lines.setdefault(number, []).append(index)
            self.vertex_lines = [sorted(v, key=lambda i: self.x[i]) for v in lines.values()]

    def contains(self, x: float, y: float) -> bool:
        """Whether ``(x, y)`` is inside the panel."""
        left, top, width, height = self.panel
        return left <= x <= left + width and top <= y <= top + height

    def search(self, x: float, y: float) -> tuple[float, list[tuple[int, float, float]]] | None:
        """Return the hits at ``(x, y)``: ``(distance, [(target, x, y), ...])``, or None."""
        if self.lookup == "hover_x" and self.vertex_lines:
            return self._search_lines(x)
        key = (math.floor(x / CELL), 0 if self.lookup == "hover_x" else math.floor(y / CELL))
        candidates = self.cells.get(key, [])
        if self.lookup == "nearest":
            nearest, distance = None, math.inf
            for index in candidates:
                d = math.hypot(self.x[index] - x, self.y[index] - y)
                reach = (self.radius[index] if self.kind == "points" else 0.0) + POINT_REACH
                if d <= reach and d < distance:
                    nearest, distance = index, d
            if nearest is None or distance > CUTOFF:
                return None
            return distance, [(nearest, self.x[nearest], self.y[nearest])]
        hits: list[tuple[int, float, float]] = []
        for index in candidates:
            if self.kind == "rects":
                inside_x = self.x[index] <= x <= self.x[index] + self.width[index]
                inside_y = self.y[index] <= y <= self.y[index] + self.height[index]
                if inside_x and (inside_y or self.lookup == "hover_x"):
                    top = self.y[index] if self.lookup == "hover_x" else y
                    hits.append((index, self.x[index] + self.width[index] / 2, top))
            elif self.kind == "polygons" and _inside_polygon(self.rings[index], x, y):
                hits.append((index, x, y))
        if not hits:
            return None
        if self.lookup == "hover":
            hits = [hits[-1]]  # the topmost shape
        return AREA_DISTANCE, hits

    def _search_lines(self, x: float) -> tuple[float, list[tuple[int, float, float]]] | None:
        """Along-x lookup on lines: the vertex nearest to ``x`` of every line spanning it."""
        hits: list[tuple[int, float, float]] = []
        best = math.inf
        for vertices in self.vertex_lines:
            low, high = 0, len(vertices) - 1
            while low < high:
                middle = (low + high) // 2
                if self.x[vertices[middle]] < x:
                    low = middle + 1
                else:
                    high = middle
            chosen = vertices[low]
            if low > 0 and abs(self.x[vertices[low - 1]] - x) <= abs(self.x[chosen] - x):
                chosen = vertices[low - 1]
            first, last = self.x[vertices[0]], self.x[vertices[-1]]
            if x < first - POINT_REACH or x > last + POINT_REACH:
                continue
            hits.append((chosen, self.x[chosen], self.y[chosen]))
            best = min(best, abs(self.x[chosen] - x))
        hits = [hit for hit in hits if abs(hit[1] - x) <= best]
        return (best, hits) if hits else None

    def tooltip(self, target: int, x: float, y: float) -> Tooltip:
        """Return the tooltip of target ``target`` (pointing at ``(x, y)``)."""
        row = self.rows[target]
        content = self.content
        lines: list[Line] = []
        for column in content.get("lines") or []:  # ty: ignore[not-iterable]
            value = _text(column, row)
            if value is not None:
                lines.append(Line(column.get("label"), value))
        side: list[tuple[float, str]] = []
        for item in content.get("side_tooltips") or []:  # ty: ignore[not-iterable]
            value = _text(item.get("text"), row)
            at = item.get("at") or []
            position = at[row] if 0 <= row < len(at) else None
            if value is not None and isinstance(position, int | float):
                side.append((float(position), value))
        side.sort()
        return Tooltip(
            title=_text(content.get("title"), row),  # ty: ignore[invalid-argument-type]
            lines=tuple(lines),
            side=tuple(value for _, value in side),
            marker=_text(content.get("marker"), row),  # ty: ignore[invalid-argument-type]
            x=x,
            y=y,
            axis_x=_text(content.get("axis_x"), row),  # ty: ignore[invalid-argument-type]
            axis_y=_text(content.get("axis_y"), row),  # ty: ignore[invalid-argument-type]
            panel=self.panel,
        )


def _inside_polygon(ring: list[float], x: float, y: float) -> bool:
    """Even-odd test of ``(x, y)`` against a flat ``[x0, y0, x1, y1, ...]`` ring."""
    inside = False
    count = len(ring) // 2
    j = count - 1
    for i in range(count):
        xi, yi, xj, yj = ring[2 * i], ring[2 * i + 1], ring[2 * j], ring[2 * j + 1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


class HoverIndex:
    """The hover targets of one rendered plot, ready for ``lookup``.

    Parameters
    ----------
    payload : str or bytes
        The tooltips JSON of ``ggrust._ggrust.render_png_with_tooltips``.

    Raises
    ------
    HoverError
        When the payload is not that JSON (a field missing or of the wrong type).
    """

    def __init__(self, payload: str | bytes) -> None:
        try:
            data = json.loads(payload)
        except (ValueError, UnicodeDecodeError) as error:
            raise HoverError(f"tooltips payload is not JSON: {error}") from error
        if not isinstance(data, dict) or not isinstance(data.get("layers"), list):
            raise HoverError("tooltips payload: 'layers' (a list) is missing")
        self.layers: list[LayerIndex] = [
            _layer(layer, f"layers[{number}]") for number, layer in enumerate(data["layers"])
        ]

    def __len__(self) -> int:
        return len(self.layers)

    def lookup(self, x: float, y: float) -> list[Tooltip]:
        """Return the tooltips at scene pixel ``(x, y)``: those of the closest layer's hits.

        Parameters
        ----------
        x, y : float
            The cursor, in scene pixels (the plot's layout pixels).

        Returns
        -------
        list of Tooltip
            At most ``MAX_HITS``, empty when nothing is under the cursor.
        """
        best: tuple[float, LayerIndex, list[tuple[int, float, float]]] | None = None
        for layer in self.layers:
            if not layer.contains(x, y):
                continue
            found = layer.search(x, y)
            if found is not None and (best is None or found[0] < best[0]):
                best = (found[0], layer, found[1])
        if best is None:
            return []
        _, layer, hits = best
        tooltips = [layer.tooltip(*hit) for hit in hits[:MAX_HITS]]
        return [tooltip for tooltip in tooltips if not tooltip.is_empty]


def _layer(raw: object, path: str) -> LayerIndex:
    """Read one payload layer and index it."""
    if not isinstance(raw, dict):
        raise HoverError(f"tooltips payload: {path} is not an object")
    panel = _floats(raw.get("panel"), f"{path}.panel")
    if len(panel) != 4:
        raise HoverError(f"tooltips payload: {path}.panel has {len(panel)} numbers, not 4")
    lookup = raw.get("lookup")
    if lookup not in ("nearest", "hover", "hover_x"):
        raise HoverError(f"tooltips payload: {path}.lookup is {lookup!r}")
    targets = raw.get("targets")
    if not isinstance(targets, dict):
        raise HoverError(f"tooltips payload: {path}.targets is not an object")
    kind = targets.get("kind")
    where = f"{path}.targets"
    layer = LayerIndex(
        panel=(panel[0], panel[1], panel[2], panel[3]),
        lookup=lookup,
        kind=str(kind),
        content=raw,
        rows=_ints(targets.get("rows"), f"{where}.rows"),
    )
    count = len(layer.rows)
    if kind == "points":
        layer.x = _floats(targets.get("x"), f"{where}.x")
        layer.y = _floats(targets.get("y"), f"{where}.y")
        layer.radius = _floats(targets.get("radius"), f"{where}.radius")
        sizes = (len(layer.x), len(layer.y), len(layer.radius))
    elif kind == "rects":
        layer.x = _floats(targets.get("x"), f"{where}.x")
        layer.y = _floats(targets.get("y"), f"{where}.y")
        layer.width = _floats(targets.get("width"), f"{where}.width")
        layer.height = _floats(targets.get("height"), f"{where}.height")
        sizes = (len(layer.x), len(layer.y), len(layer.width), len(layer.height))
    elif kind == "vertices":
        layer.x = _floats(targets.get("x"), f"{where}.x")
        layer.y = _floats(targets.get("y"), f"{where}.y")
        layer.line = _ints(targets.get("line"), f"{where}.line")
        sizes = (len(layer.x), len(layer.y), len(layer.line))
    elif kind == "polygons":
        rings = targets.get("rings")
        if not isinstance(rings, list):
            raise HoverError(f"tooltips payload: {where}.rings is not a list")
        layer.rings = [_floats(ring, f"{where}.rings[{n}]") for n, ring in enumerate(rings)]
        sizes = (len(layer.rings),)
    else:
        raise HoverError(f"tooltips payload: {where}.kind is {kind!r}")
    if any(size != count for size in sizes):
        raise HoverError(f"tooltips payload: {where} has lists of different lengths")
    layer.build()
    return layer
