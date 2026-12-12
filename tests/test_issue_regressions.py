"""Regressions for bugs reported as GitHub issues, checked through the Python API."""

from __future__ import annotations

import ggrust as gg
import pytest

HUNDREDTHS = [index / 100 for index in range(101)]


@pytest.mark.parametrize(
    ("label_format", "value", "label"),
    [(".0f", 0.7, ">1<"), (".2f", 0.009, ">0.01<"), (".0%", 0.007, ">1%<"), (".0f", 0.4, ">0<")],
)
def test_labels_below_the_last_digit_round(label_format: str, value: float, label: str) -> None:
    """Issue 2."""
    data = {"x": [1.0], "y": [1.0], "value": [value]}
    plot = gg.ggplot(data, gg.aes("x", "y", label="value"))
    plot += gg.geom_text(label_format=label_format) + gg.theme_void()
    assert label in plot.to_svg()


def test_histogram_density_divides_by_the_bin_width() -> None:
    """Issue 3."""
    plot = gg.ggplot({"x": [0.5, 2.0]}, gg.aes("x"))
    plot += gg.geom_histogram(gg.aes(y="..density.."), breaks=[0, 1, 3])
    assert plot.layer_data(0)["density"].to_list() == pytest.approx([0.5, 0.25])


@pytest.mark.parametrize(("bins", "boundary"), [(1, 2.876), (2, 0.06), (3, 1.0)])
def test_few_anchored_bins_keep_every_value(bins: int, boundary: float) -> None:
    """Issue 4."""
    plot = gg.ggplot({"x": HUNDREDTHS, "y": HUNDREDTHS}, gg.aes("x"))
    histogram = plot + gg.geom_histogram(bins=bins, boundary=boundary)
    assert histogram.layer_data(0)["count"].sum() == len(HUNDREDTHS)
    summary = plot + gg.stat_summary_bin(
        gg.aes(y="y"), fun="count", geom="point", bins=bins, boundary=boundary
    )
    assert summary.layer_data(0)["y"].sum() == len(HUNDREDTHS)


@pytest.mark.parametrize("anchor", [{"boundary": 0}, {"center": 0}])
def test_anchored_bins_over_a_single_value_are_drawn(anchor: dict[str, float]) -> None:
    """The same plot as without an anchor; the bins were NaN."""
    plot = gg.ggplot({"x": [5.0] * 3, "y": [1.0, 2.0, 3.0]}, gg.aes("x"))
    assert (plot + gg.geom_histogram(**anchor)).to_svg() == (plot + gg.geom_histogram()).to_svg()
    summary = plot + gg.stat_summary_bin(gg.aes(y="y"), fun="mean", geom="point", **anchor)
    frame = summary.layer_data(0).drop_nans("y").drop_nulls("y")
    assert frame.select("x", "y").rows() == [(5.0, 2.0)]


def test_boxplot_of_huge_values_is_finite() -> None:
    """Issue 5."""
    data = {"x": ["a", "a"], "y": [-1e308, 1e308]}
    plot = gg.ggplot(data, gg.aes("x", "y")) + gg.geom_boxplot()
    box = plot.layer_data(0)
    assert box["lower"][0] == pytest.approx(-5e307)
    assert box["middle"][0] == 0.0
    assert box["upper"][0] == pytest.approx(5e307)
    assert (box["ymin"][0], box["ymax"][0]) == (-1e308, 1e308)
