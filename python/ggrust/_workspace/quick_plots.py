"""Quick plots from the Data tab: the ggrust code for a column (or two) of a frame.

``quick_plot_code`` writes the code the console then runs, so the user sees the
grammar: ``h`` a histogram and ``d`` a density of a numeric column, ``b`` a bar
chart of a discrete one, ``s`` a scatter of two columns. It checks the columns'
types first and says what to press instead. This module has no UI and runs nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from ggrust._workspace.errors import QuickPlotError
from ggrust._workspace.pane_pages import _dtype_name

if TYPE_CHECKING:
    import polars as pl

QuickPlot = Literal["histogram", "density", "bar", "scatter"]
KEYS: dict[str, QuickPlot] = {"h": "histogram", "d": "density", "b": "bar", "s": "scatter"}
FLIP_ABOVE = 8  # a bar chart with more levels than this lies on its side
_GEOMS: dict[QuickPlot, str] = {
    "histogram": "geom_histogram()",
    "density": "geom_density()",
    "bar": "geom_bar()",
    "scatter": "geom_point()",
}


def column_kind(dtype: pl.DataType) -> Literal["continuous", "discrete", "other"]:
    """Return how a column of type ``dtype`` can be plotted.

    Parameters
    ----------
    dtype : polars.DataType
        The column's type.

    Returns
    -------
    {"continuous", "discrete", "other"}
        ``continuous`` for numbers, dates and times; ``discrete`` for strings,
        categoricals, enums and booleans; ``other`` for nested and binary types.
    """
    if dtype.is_numeric() or dtype.is_temporal():
        return "continuous"
    if type(dtype).__name__ in ("String", "Utf8", "Categorical", "Enum", "Boolean"):
        return "discrete"
    return "other"


def quick_plot_code(
    variable: str | None,
    frame: pl.DataFrame,
    plot: QuickPlot,
    x: str,
    y: str | None = None,
) -> str:
    """Return the ggrust code for a quick plot of ``frame``'s columns.

    Parameters
    ----------
    variable : str or None
        The frame's name in the console; None when it has none.
    frame : polars.DataFrame
        The rows the Data tab shows (for the columns' types and, for a bar chart,
        how many levels there are).
    plot : {"histogram", "density", "bar", "scatter"}
        What to draw.
    x : str
        The column for x.
    y : str or None, default=None
        The column for y (a scatter only).

    Returns
    -------
    str
        One line, such as ``ggplot(mpg, aes("hwy")) + geom_histogram()``.

    Raises
    ------
    QuickPlotError
        When the frame has no name in the console, a column is missing, or a
        column's type does not suit the plot (the message says which key does).
    """
    if not variable or not variable.isidentifier():
        raise QuickPlotError(
            "quick plots need a frame with a name in the console: bind it first, "
            "for example cars = <your frame>; then show(cars)"
        )
    used = {"ggplot", "aes", _GEOMS[plot].removesuffix("()"), "coord_flip"}
    if variable in used:
        raise QuickPlotError(
            f"the frame is named {variable!r}, which hides ggrust's {variable}() in the "
            f"console; bind it to another name first, for example data = {variable}"
        )
    for column in (x, y):
        if column is not None and column not in frame.columns:
            raise QuickPlotError(f"column {column!r} is not in {variable}")
    kind = column_kind(frame.schema[x])
    if plot in ("histogram", "density") and kind != "continuous":
        raise QuickPlotError(
            f"a {plot} needs a numeric column; {x!r} is {_dtype_name(frame.schema[x])}: "
            "press b for a bar chart"
        )
    if plot == "bar" and kind == "other":
        raise QuickPlotError(
            f"a bar chart needs a discrete column; {x!r} is {_dtype_name(frame.schema[x])}"
        )
    if plot == "bar" and frame.schema[x].is_float():
        raise QuickPlotError(
            f"a bar chart counts each value; {x!r} holds decimals: press h for a histogram"
        )
    if plot == "scatter":
        if y is None:
            raise QuickPlotError("a scatter needs two columns: press s on x, then on y")
        for column in (x, y):
            if column_kind(frame.schema[column]) == "other":
                raise QuickPlotError(
                    f"{column!r} is {_dtype_name(frame.schema[column])}, "
                    "which a scatter cannot place"
                )
    mapping = f"aes({_quoted(x)}, {_quoted(y)})" if y is not None else f"aes({_quoted(x)})"
    code = f"ggplot({variable}, {mapping}) + {_GEOMS[plot]}"
    if plot == "bar" and frame.get_column(x).n_unique() > FLIP_ABOVE:
        code += " + coord_flip()"
    return code


def _quoted(text: str | None) -> str:
    """``text`` as a Python string literal, in double quotes when it can be."""
    literal = repr(text)
    if literal.startswith("'") and '"' not in str(text):
        return '"' + literal[1:-1] + '"'
    return literal
