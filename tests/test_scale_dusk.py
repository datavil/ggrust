"""``scale_color_dusk`` / ``scale_fill_dusk``: ggrust's own palettes."""

import re

import pytest
from ggrust import (
    aes,
    geom_point,
    ggplot,
    scale_color_dusk,
    scale_colour_dusk,
    scale_fill_dusk,
)
from ggrust.errors import RenderError, SpecError, UnsupportedValueError


def _plot(values: list, scale) -> str:
    data = {"x": list(range(len(values))), "v": values}
    return (ggplot(data, aes("x", "x", color="v")) + geom_point() + scale).to_svg().lower()


def _used(svg: str, *colors: str) -> bool:
    return all(color in svg for color in colors)


def test_distinct_is_the_default():
    svg = _plot(["a", "b", "c"], scale_color_dusk())
    assert _used(svg, "#ef6505", "#0161bd", "#11cdb4")


def test_rich_by_position():
    assert _used(_plot(["a", "b", "c"], scale_color_dusk("rich")), "#06bfa8")


def test_fill_and_alias():
    assert scale_fill_dusk().as_dict()["aesthetic"] == "fill"
    assert scale_colour_dusk is scale_color_dusk


@pytest.mark.parametrize(("palette", "size"), [("rich", 8), ("distinct", 30)])
def test_categories_up_to_the_palette_size(palette, size):
    _plot([f"g{i}" for i in range(size)], scale_color_dusk(palette))
    with pytest.raises((SpecError, RenderError), match=f"{size} colors") as caught:
        _plot([f"g{i}" for i in range(size + 1)], scale_color_dusk(palette))
    assert re.search("distinct" if palette == "rich" else "Other", str(caught.value))


@pytest.mark.parametrize(
    ("palette", "ends"),
    [("blue", ("#b3d4ff", "#012854")), ("orange", ("#ffcab3", "#531e00"))],
)
def test_sequential_ends(palette, ends):
    assert _used(_plot([0.0, 1.0, 2.0], scale_color_dusk(palette)), *ends)
    assert _used(_plot(["a", "b", "c"], scale_color_dusk(palette)), *ends)


def test_diverging_midpoint():
    svg = _plot([2.0, 5.0, 8.0], scale_color_dusk("diverging", midpoint=5))
    assert _used(svg, "#003670", "#efece6", "#892d01")
    # Default midpoint 0: positive data stays on the orange arm.
    assert "#003670" not in _plot([2.0, 5.0, 8.0], scale_color_dusk("diverging"))


def test_diverging_midpoint_follows_the_transform():
    scale = scale_color_dusk("diverging", midpoint=10, trans="log10")
    assert _used(_plot([1.0, 10.0, 100.0], scale), "#003670", "#efece6", "#892d01")
    with pytest.raises((SpecError, RenderError), match=r"midpoint 0 \(the default\) is outside"):
        _plot([1.0, 10.0], scale_color_dusk("diverging", trans="log10"))


def test_diverging_transform_is_fine_on_categories():
    _plot(["a", "b"], scale_color_dusk("diverging", trans="log10"))


def test_huge_midpoint():
    with pytest.raises(SpecError, match="finite"):
        scale_color_dusk("diverging", midpoint=10**400)


def test_palette_errors():
    with pytest.raises(SpecError, match="did you mean 'orange'"):
        scale_color_dusk("ornage")
    with pytest.raises(UnsupportedValueError, match="expected a palette name"):
        scale_fill_dusk(3)


@pytest.mark.parametrize(
    ("options", "error", "message"),
    [
        ({"palette": "blue", "midpoint": 1}, SpecError, "'diverging' palette only"),
        ({"palette": "diverging", "midpoint": float("nan")}, SpecError, "finite"),
        ({"palette": "diverging", "midpoint": "0"}, UnsupportedValueError, "expected a number"),
    ],
)
def test_midpoint_errors(options, error, message):
    with pytest.raises(error, match=message):
        scale_color_dusk(**options)
