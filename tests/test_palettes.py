"""``palettes()``: the listing covers every palette the scales accept, with their colors."""

from __future__ import annotations

import inspect
import re
from typing import get_args

import ggrust
import polars as pl
import pytest
from ggrust import aes, geom_tile, ggplot, palettes, scale_fill_brewer, scale_fill_viridis
from ggrust.errors import SpecError
from ggrust.plot import scale_dusk, scale_ggsci

LISTING = palettes()

# Scales with a palette argument whose names are not theirs to list.
BORROWED = {
    "distiller": "takes the brewer palettes",
    "cmapmpl": "takes matplotlib's color maps",
}


def _names(scale: str) -> set[str]:
    return set(LISTING.filter(pl.col("scale") == scale)["palette"])


def _tiles(n: int) -> ggrust.plot.core.PlotSpec:
    levels = [f"level {index:03}" for index in range(n)]
    return ggplot({"x": list(range(n)), "level": levels}, aes("x", fill="level")) + geom_tile(y=0)


def test_every_scale_with_named_palettes_is_listed():
    """A new ``scale_fill_*`` with a palette argument must be listed (or borrowed)."""
    scales = {
        name.removeprefix("scale_fill_")
        for name in ggrust.__all__
        if name.startswith("scale_fill_")
        and {"palette", "option", "cmap"} & set(inspect.signature(getattr(ggrust, name)).parameters)
    }
    assert scales - set(BORROWED) == set(LISTING["scale"])


def test_names_match_the_scales_own():
    for family, names in scale_ggsci._PALETTES.items():
        assert _names(family) == set(names)
    assert _names("dusk") == set(get_args(scale_dusk.DuskPalette))


@pytest.mark.parametrize(
    ("scale", "option", "listed"),
    [(scale_fill_brewer, "palette", "brewer"), (scale_fill_viridis, "option", "viridis")],
)
def test_names_match_what_the_engine_says_it_accepts(scale, option, listed):
    with pytest.raises(SpecError) as error:
        (_tiles(2) + scale(**{option: "no such palette"})).to_svg()
    quoted = set(re.findall(r"['\"]([^'\"]+)['\"]", error.value.reason))
    accepted = {name for name in quoted if len(name) > 1} - {"no such palette"}
    assert accepted == _names(listed)


@pytest.mark.filterwarnings("ignore:.*overflow colors")
@pytest.mark.parametrize("n", [1, 2, 5, 14])
def test_colors_are_what_the_scale_draws(n):
    for scale, palette, _, size, colors in palettes(n).iter_rows():
        if scale == "dusk" and size is not None and n > size:
            assert len(colors) == size
            continue
        function = getattr(ggrust, f"scale_fill_{scale}")
        option = "option" if scale == "viridis" else "palette"
        plot = _tiles(n) + function(**{option: palette}, guide="none")
        svg = plot.to_svg().lower()
        assert len(colors) == n
        for color in colors:
            assert color in svg, (scale, palette, color)


def test_default_lists_whole_palettes_and_nine_of_a_gradient():
    counts = LISTING["colors"].list.len()
    assert (counts == LISTING["size"].fill_null(9)).all()
    assert set(LISTING["kind"]) == {"qualitative", "sequential", "diverging"}
    assert not LISTING.select("scale", "palette").is_duplicated().any()


def test_known_rows():
    rows = {(scale, name): rest for scale, name, *rest in palettes(2).iter_rows()}
    assert rows["brewer", "RdBu"][:2] == ["diverging", 11]
    assert rows["npg", "nrc"] == ["qualitative", 10, ["#e64b35", "#4dbbd5"]]
    assert rows["viridis", "viridis"] == ["sequential", None, ["#440154", "#fde725"]]
    assert rows["dusk", "distinct"] == ["qualitative", 30, ["#ef6505", "#0161bd"]]
    assert rows["dusk", "diverging"][:2] == ["diverging", None]


@pytest.mark.parametrize("n", [0, -1, 10_001, 2**70, 2.0, True, "3"])
def test_bad_count(n):
    with pytest.raises(SpecError, match="whole number from 1 to 10000") as error:
        palettes(n)
    assert error.value.path == "n"
