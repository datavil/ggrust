"""``to_png_with_tooltips()``: one build gives the PNG of ``to_png`` and the tooltips of HTML."""

from __future__ import annotations

import dataclasses
import io
import json
import math
import re
import warnings
from decimal import Decimal

import numpy as np
import pytest
from ggrust import (
    GgrustWarning,
    PngWithTooltips,
    aes,
    geom_bar,
    geom_line,
    geom_point,
    gggrid,
    ggplot,
    ggsize,
    layer_tooltips,
    to_png_with_tooltips,
)
from ggrust.errors import ColumnNotFoundError, ExportError
from ggrust.plot.core import PlotSpec
from ggrust.plot.subplots import SupPlotsSpec
from PIL import Image

FRUIT = {"fruit": ["apple", "pear", "plum"], "kilos": [12, 7, 9], "price": [2.5, 3.1, 4.0]}


def scatter() -> PlotSpec:
    return (
        ggplot(FRUIT, aes("kilos", "price"))
        + geom_point(aes(color="fruit"), size=6)
        + ggsize(400, 300)
    )


def bars() -> PlotSpec:
    return (
        ggplot(FRUIT, aes("fruit", "kilos"))
        + geom_bar(stat="identity", tooltips=layer_tooltips().line("@fruit: @kilos kg"))
        + ggsize(400, 300)
    )


def grid() -> SupPlotsSpec:
    return gggrid([scatter(), bars()], ncol=2) + ggsize(800, 300)


def pixels(png: bytes) -> np.ndarray:
    """Decoded RGBA pixels of a PNG."""
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))


def plain_png(plot: PlotSpec | SupPlotsSpec, scale: float) -> bytes:
    buffer = io.BytesIO()
    plot.to_png(buffer, scale=scale)
    return buffer.getvalue()


def html_tooltips(plot: PlotSpec | SupPlotsSpec) -> dict:
    """The tooltip payload the HTML output embeds (``{"layers": []}`` when it has none)."""
    html = plot.to_html()
    assert html is not None
    found = re.search(r'vnd\.ggrust-tooltips\+json"[^>]*>(.*?)</script>', html, re.S)
    return json.loads(found.group(1)) if found else {"layers": []}


# --- the PNG ---------------------------------------------------------------------


@pytest.mark.parametrize("scale", [1.0, 2.0, 1.5])
@pytest.mark.parametrize("make", [scatter, bars, grid], ids=["scatter", "bars", "gggrid"])
def test_the_png_has_the_pixels_of_to_png(make, scale: float) -> None:
    result = to_png_with_tooltips(make(), scale=scale)
    assert result.png.startswith(b"\x89PNG")
    assert np.array_equal(pixels(result.png), pixels(plain_png(make(), scale)))


def test_the_default_scale_is_two_as_to_png() -> None:
    result = to_png_with_tooltips(scatter())
    assert result.scale == 2.0
    assert pixels(result.png).shape[:2] == (600, 800)
    assert np.array_equal(pixels(result.png), pixels(plain_png(scatter(), 2.0)))


# --- the tooltips ----------------------------------------------------------------


@pytest.mark.parametrize("make", [scatter, bars, grid], ids=["scatter", "bars", "gggrid"])
def test_the_tooltips_are_those_of_the_html_output(make) -> None:
    result = to_png_with_tooltips(make())
    assert result.tooltips == html_tooltips(make())
    assert result.tooltips["layers"]


def test_targets_are_in_layout_pixels_whatever_the_scale() -> None:
    small = to_png_with_tooltips(scatter(), scale=1.0)
    large = to_png_with_tooltips(scatter(), scale=3.0)
    assert small.tooltips == large.tooltips
    layer = large.tooltips["layers"][0]
    x, y, width, height = layer["panel"]
    assert x + width <= 400 and y + height <= 300
    targets = layer["targets"]
    assert targets["kind"] == "points"
    assert len(targets["x"]) == 3


def test_a_grid_has_one_entry_per_plot_layer_placed_side_by_side() -> None:
    layers = to_png_with_tooltips(grid()).tooltips["layers"]
    assert [layer["lookup"] for layer in layers] == ["nearest", "hover_x"]
    left, right = (layer["panel"] for layer in layers)
    assert left[0] + left[2] <= right[0]
    assert right[0] + right[2] <= 800


def test_the_text_of_every_row_is_included() -> None:
    layer = to_png_with_tooltips(bars()).tooltips["layers"][0]
    line = layer["lines"][0]
    texts = [line["values"][code] for code in line["codes"]]
    assert texts == ["apple: 12 kg", "pear: 7 kg", "plum: 9 kg"]


def test_dense_points_keep_their_targets_inline() -> None:
    # HTML may point dense point targets at its canvas batch; here they stay inline.
    n = 20_000
    data = {"x": np.arange(n, dtype=float), "y": np.sin(np.arange(n) / 100.0)}
    result = to_png_with_tooltips(ggplot(data, aes("x", "y")) + geom_point(), scale=1.0)
    targets = result.tooltips["layers"][0]["targets"]
    assert targets["kind"] == "points"
    assert len(targets["x"]) == len(targets["y"]) == len(targets["rows"]) == n


def test_an_empty_plot_has_no_tooltips() -> None:
    plot = ggplot() + ggsize(200, 100)
    result = to_png_with_tooltips(plot, scale=1.0)
    assert result.tooltips == {"layers": []}
    assert np.array_equal(pixels(result.png), pixels(plain_png(plot, 1.0)))
    assert pixels(result.png).shape[:2] == (100, 200)


def test_tooltips_none_gives_no_layers_but_the_same_pixels() -> None:
    plot = ggplot(FRUIT, aes("kilos", "price")) + geom_point(tooltips="none") + ggsize(300, 200)
    result = to_png_with_tooltips(plot, scale=1.0)
    assert result.tooltips == {"layers": []}
    assert np.array_equal(pixels(result.png), pixels(plain_png(plot, 1.0)))


def test_only_the_layers_with_tooltips_are_listed() -> None:
    plot = (
        ggplot(FRUIT, aes("kilos", "price"))
        + geom_line(tooltips="none")
        + geom_point()
        + ggsize(300, 200)
    )
    layers = to_png_with_tooltips(plot).tooltips["layers"]
    assert [layer["layer"] for layer in layers] == [1]


# --- the result ------------------------------------------------------------------


def test_the_result_is_a_frozen_dataclass() -> None:
    result = to_png_with_tooltips(scatter(), scale=1)
    assert isinstance(result, PngWithTooltips)
    assert isinstance(result.png, bytes)
    assert isinstance(result.tooltips, dict)
    assert result.scale == 1.0 and isinstance(result.scale, float)
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.scale = 2.0  # ty: ignore[invalid-assignment]


def test_numpy_scales_are_accepted() -> None:
    result = to_png_with_tooltips(scatter(), scale=np.float32(1.0))
    assert result.scale == 1.0 and type(result.scale) is float


# --- errors ----------------------------------------------------------------------


@pytest.mark.parametrize("plot", [None, "plot", {"kind": "plot"}, geom_point()])
def test_a_non_plot_is_an_export_error(plot: object) -> None:
    with pytest.raises(ExportError) as error:
        to_png_with_tooltips(plot)  # ty: ignore[invalid-argument-type]
    message = str(error.value)
    assert "to_png_with_tooltips(): 'plot' must be a PlotSpec or SupPlotsSpec" in message
    assert type(plot).__name__ in message


@pytest.mark.parametrize(
    "scale", [0, -1.0, math.nan, math.inf, True, "2", None, 10**400, Decimal("2")]
)
def test_a_bad_scale_is_an_export_error(scale: object) -> None:
    with pytest.raises(ExportError) as error:
        to_png_with_tooltips(scatter(), scale=scale)  # ty: ignore[invalid-argument-type]
    message = str(error.value)
    assert "'scale' must be a positive finite number" in message
    assert repr(scale) in message


def test_export_error_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="'scale'"):
        to_png_with_tooltips(scatter(), scale=0)


def test_scale_is_keyword_only() -> None:
    with pytest.raises(TypeError):
        to_png_with_tooltips(scatter(), 2.0)  # ty: ignore[too-many-positional-arguments]


def test_a_missing_column_names_the_column() -> None:
    plot = ggplot(FRUIT, aes("kilos", "weight")) + geom_point()
    with pytest.raises(ColumnNotFoundError, match="weight"):
        to_png_with_tooltips(plot)


def test_build_warnings_point_at_the_caller() -> None:
    plot = ggplot({"x": [1.0, 2.0], "y": [1.0, None]}, aes("x", "y")) + geom_point()
    expected = list(_warnings_of(lambda: plain_png(plot, 1.0)))
    assert expected, "the plot should warn about its missing value"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        to_png_with_tooltips(plot)
    found = [w for w in caught if issubclass(w.category, GgrustWarning)]
    assert [str(w.message) for w in found] == expected
    assert all(w.filename == __file__ for w in found)


def _warnings_of(action) -> list[str]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        action()
    return [str(w.message) for w in caught if issubclass(w.category, GgrustWarning)]
