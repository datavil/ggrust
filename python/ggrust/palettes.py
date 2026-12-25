"""The named color palettes the scales accept, listed from the engine's own tables.

Not in lets-plot or ggplot2. ``palettes()`` is for menus, previews and picking a
palette in code; the names and colors live in the engine (``scale/style/``), so a
palette added there is listed here.
"""

from __future__ import annotations

import polars as pl

from ggrust._ggrust import palettes as _palettes
from ggrust.errors import SpecError

__all__ = ["palettes"]

_MOST_COLORS = 10_000
"""The largest ``n``; far above any number of categories a plot can show."""


def palettes(n: int | None = None) -> pl.DataFrame:
    """List every named color palette the color and fill scales accept.

    Each row is one palette of ``scale_color_<scale>()`` and ``scale_fill_<scale>()``,
    with the colors that scale gives to ``n`` categories.

    Parameters
    ----------
    n : int, default=None
        How many colors to list for each palette, 1 to 10000. By default all the
        colors of a palette that has a fixed number, and 9 of a gradient.

    Returns
    -------
    polars.DataFrame
        One row per palette:

        - ``scale``: the scale, such as ``"brewer"``, ``"viridis"``, ``"npg"`` or
          ``"dusk"``.
        - ``palette``: the name to pass as ``palette`` (``option`` for ``viridis``).
        - ``kind``: ``"qualitative"``, ``"sequential"`` or ``"diverging"``. The viridis
          maps are all ``"sequential"``, also ``"twilight"``, which ends in the color it
          starts with.
        - ``size``: how many colors the palette has, null for a gradient. The scale makes up
          colors past it. (ggsci's ``igv`` ``default`` repeats two of its 51.)
        - ``colors``: a list of ``"#rrggbb"`` colors. Past ``size`` they are made up as
          the scale does (its default ``overflow``), except that the qualitative
          ``dusk`` palettes stop at ``size``, as their scale refuses more categories.

    Raises
    ------
    ggrust.errors.SpecError
        If ``n`` is not a whole number from 1 to 10000.

    Notes
    -----
    ``scale_*_distiller`` takes the ``brewer`` palettes. The matplotlib color maps of
    ``scale_*_cmapmpl`` are matplotlib's and not listed, nor are the short viridis
    names (``"A"`` to ``"E"``).

    Examples
    --------
    >>> import polars as pl
    >>> from ggrust import *
    >>> listing = palettes(3)
    >>> listing.columns
    ['scale', 'palette', 'kind', 'size', 'colors']
    >>> listing.row(by_predicate=(pl.col("palette") == "Set2"))
    ('brewer', 'Set2', 'qualitative', 8, ['#66c2a5', '#fc8d62', '#8da0cb'])
    """
    if n is not None and (
        isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= _MOST_COLORS
    ):
        reason = f"expected a whole number from 1 to {_MOST_COLORS}, or None, got {n!r}"
        raise SpecError(f"invalid palettes argument at 'n': {reason}", path="n", reason=reason)
    return pl.DataFrame(
        _palettes(n),
        schema={
            "scale": pl.String,
            "palette": pl.String,
            "kind": pl.String,
            "size": pl.Int64,
            "colors": pl.List(pl.String),
        },
        orient="row",
    )
