"""ggrust's own ``dusk`` palettes: ``scale_color_dusk`` / ``scale_fill_dusk``.

In neither lets-plot nor ggplot2. The colors live in the engine
(``scale/style/dusk.rs``), which also knows how many categories there are.
"""

from __future__ import annotations

import math
from numbers import Real
from typing import TYPE_CHECKING, Literal, TypeAlias

from ggrust.errors import SpecError, UnsupportedValueError, did_you_mean
from ggrust.plot.scale import _scale

if TYPE_CHECKING:
    from ggrust._typing import Breaks, Color, Guide, Labels, Limits, Oob, Transform
    from ggrust.plot.core import FeatureSpec

__all__ = ["scale_color_dusk", "scale_fill_dusk"]

DuskPalette: TypeAlias = Literal["distinct", "rich", "blue", "orange", "diverging"]
"""The ``dusk`` palettes."""

_PALETTES = ("distinct", "rich", "blue", "orange", "diverging")


def _dusk(
    aesthetic: Literal["color", "fill"],
    palette: DuskPalette,
    *,
    name: str | None,
    breaks: Breaks | None,
    labels: Labels | None,
    lablim: int | None,
    limits: Limits | None,
    midpoint: float | None,
    na_value: Color | None,
    guide: Guide | None,
    trans: Transform | None,
    format: str | None,
    oob: Oob | None,
) -> FeatureSpec:
    """Build a dusk scale spec, checking ``palette`` and ``midpoint`` early.

    Raises
    ------
    SpecError
        If ``palette`` is not a dusk palette, ``midpoint`` is not finite, or it
        is given for a palette other than ``"diverging"``.
    UnsupportedValueError
        If ``palette`` is not a string or ``midpoint`` is not a number.
    """
    function = f"scale_{aesthetic}_dusk"
    accepted = ", ".join(f"'{item}'" for item in _PALETTES)
    if not isinstance(palette, str):
        reason = f"expected a palette name ({accepted}), got {type(palette).__name__}"
        raise UnsupportedValueError(
            f"{function}(palette={palette!r}): {reason}", path="palette", reason=reason
        )
    if palette not in _PALETTES:
        reason = (
            f"dusk palette '{palette}' was not found; use {accepted}"
            f"{did_you_mean(palette, _PALETTES)}"
        )
        raise SpecError(f"{function}(palette={palette!r}): {reason}", path="palette", reason=reason)
    if midpoint is not None:
        # numpy scalars are Real too; bool is, but is never a data value.
        if isinstance(midpoint, bool) or not isinstance(midpoint, Real):
            reason = f"expected a number, got {type(midpoint).__name__}"
            raise UnsupportedValueError(
                f"{function}(midpoint={midpoint!r}): {reason}", path="midpoint", reason=reason
            )
        reason = ""
        try:
            finite = math.isfinite(midpoint)
        except OverflowError:
            finite = False
        if not finite:
            reason = f"expected a finite number, got {midpoint}"
        elif palette != "diverging":
            reason = (
                f"'midpoint' applies to the 'diverging' palette only, not '{palette}'; "
                "drop it or use palette='diverging'"
            )
        if reason:
            raise SpecError(
                f"{function}(midpoint={midpoint!r}): {reason}", path="midpoint", reason=reason
            )
    return _scale(
        aesthetic,
        name=name,
        breaks=breaks,
        labels=labels,
        lablim=lablim,
        limits=limits,
        na_value=na_value,
        guide=guide,
        trans=trans,
        format=format,
        oob=oob,
        scale_mapper_kind="color_dusk",
        palette=palette,
        midpoint=None if midpoint is None else float(midpoint),
    )


def scale_color_dusk(
    palette: DuskPalette = "distinct",
    *,
    name: str | None = None,
    breaks: Breaks | None = None,
    labels: Labels | None = None,
    lablim: int | None = None,
    limits: Limits | None = None,
    midpoint: float | None = None,
    na_value: Color | None = None,
    guide: Guide | None = None,
    trans: Transform | None = None,
    format: str | None = None,
    oob: Oob | None = None,
) -> FeatureSpec:
    """Map ``color`` with ggrust's ``dusk`` palettes, built on an orange and a blue.

    Not in lets-plot or ggplot2.

    Parameters
    ----------
    palette : {"distinct", "rich", "blue", "orange", "diverging"}, default="distinct"
        ``"distinct"``: up to 30 categories, chosen to stay apart; the first 8 are
        also apart for red-green color blindness. ``"rich"``: up to 8 hand-picked
        colors (red and green are hard to tell apart for some readers). Both start
        with the same orange and blue. ``"blue"`` and ``"orange"``: sequential,
        light to dark. ``"diverging"``: blue, off-white, orange.
    name : str, optional
        Legend title.
    breaks : list, optional
        Values that get a legend key or a colorbar tick.
    labels : list of str or dict, optional
        One label per break (a dict maps breaks to labels).
    lablim : int, optional
        Maximum label length in characters for discrete data; longer labels are cut.
    limits : list, optional
        ``[low, high]`` data range of a continuous scale, or the levels (and their
        order) of a discrete one. Data outside the limits gets ``na_value``.
    midpoint : float, optional
        Data value of the off-white middle color of ``"diverging"``, 0 if not
        given. Equal distances from it get equally strong colors, as in ggplot2's
        ``scale_*_gradient2()``. Not used on discrete data. With a ``trans`` that
        has no 0, such as ``"log10"``, give it; dates need it too (epoch
        milliseconds).
    na_value : str, optional
        Color drawn for missing data and data outside ``limits``.
    guide : str or FeatureSpec, optional
        ``"legend"``, ``"colorbar"`` (continuous color), ``"none"``, or a
        ``guide_legend()`` / ``guide_colorbar()`` spec.
    trans : str, optional
        Transformation of continuous data, such as ``"log10"`` or ``"sqrt"``.
    format : str, optional
        Label format: a number format (``".2f"``, ``","``, ``"%"``) or a template
        (``"{.1f} %"``). ``labels`` take precedence.
    oob : {"censor", "squish"}, optional
        What continuous data outside ``limits`` maps to: ``"censor"`` (the
        default) draws ``na_value``, ``"squish"`` clamps it to the nearest limit.

    Returns
    -------
    FeatureSpec
        The scale.

    Raises
    ------
    SpecError
        If ``palette`` is not a dusk palette, or ``midpoint`` is not finite or is
        given for another palette than ``"diverging"``. At render time, if the
        data has more categories than ``"distinct"`` (30) or ``"rich"`` (8) has
        colors.
    UnsupportedValueError
        If ``palette`` is not a string or ``midpoint`` is not a number.

    Examples
    --------
    >>> from ggrust import *
    >>> data = {"age": [1, 3, 5, 7, 2, 4, 6, 8, 3, 9],
    ...         "weight": [4, 6, 6, 7, 8, 12, 14, 15, 2, 3],
    ...         "pet": ["cat"] * 4 + ["dog"] * 4 + ["rabbit"] * 2}
    >>> base = ggplot(data, aes("age", "weight", color="pet")) + geom_point(size=6)
    >>> plot = base + scale_color_dusk()

    The hand-picked set:

    >>> plot = base + scale_color_dusk("rich")

    A sequential palette for numbers:

    >>> numbers = ggplot(data, aes("age", "weight", color="weight")) + geom_point(size=6)
    >>> plot = numbers + scale_color_dusk("blue")

    A diverging palette centered on a value:

    >>> plot = numbers + scale_color_dusk("diverging", midpoint=8)
    """
    return _dusk("color", **locals())


def scale_fill_dusk(
    palette: DuskPalette = "distinct",
    *,
    name: str | None = None,
    breaks: Breaks | None = None,
    labels: Labels | None = None,
    lablim: int | None = None,
    limits: Limits | None = None,
    midpoint: float | None = None,
    na_value: Color | None = None,
    guide: Guide | None = None,
    trans: Transform | None = None,
    format: str | None = None,
    oob: Oob | None = None,
) -> FeatureSpec:
    """Map ``fill`` with ggrust's ``dusk`` palettes, built on an orange and a blue.

    See ``scale_color_dusk`` for the parameters. Not in lets-plot or ggplot2.

    Parameters
    ----------
    palette : {"distinct", "rich", "blue", "orange", "diverging"}, default="distinct"
        The dusk palette.
    name : str, optional
        Legend title.
    breaks : list, optional
        Values that get a legend key or a colorbar tick.
    labels : list of str or dict, optional
        One label per break (a dict maps breaks to labels).
    lablim : int, optional
        Maximum label length in characters for discrete data.
    limits : list, optional
        The data range or the levels of the scale.
    midpoint : float, optional
        Data value of the middle color of ``"diverging"``, 0 if not given.
    na_value : str, optional
        Color drawn for missing data and data outside ``limits``.
    guide : str or FeatureSpec, optional
        The legend or colorbar.
    trans : str, optional
        Transformation of continuous data.
    format : str, optional
        Label format.
    oob : {"censor", "squish"}, optional
        What continuous data outside ``limits`` maps to.

    Returns
    -------
    FeatureSpec
        The scale.

    Raises
    ------
    SpecError
        As ``scale_color_dusk``.
    UnsupportedValueError
        As ``scale_color_dusk``.

    Examples
    --------
    >>> from ggrust import *
    >>> data = {"day": ["Mon", "Tue", "Wed"] * 2, "cups": [3, 5, 4, 2, 1, 6],
    ...         "drink": ["coffee"] * 3 + ["tea"] * 3}
    >>> plot = ggplot(data, aes("day", "cups", fill="drink"))
    >>> plot = plot + geom_bar(stat="identity") + scale_fill_dusk()

    A diverging heatmap:

    >>> grid = {"x": [1, 2, 3] * 2, "y": [1] * 3 + [2] * 3, "change": [-4, -1, 0, 1, 2, 3]}
    >>> plot = ggplot(grid, aes("x", "y", fill="change")) + geom_tile()
    >>> plot = plot + scale_fill_dusk("diverging")
    """
    return _dusk("fill", **locals())
