"""``ggsave()``: write a plot to a file chosen by its extension.

Ported from lets-plot's ``lets_plot/export/ggsave_.py`` (MIT, see THIRD_PARTY_NOTICES.md).
Supported: svg, png, jpg/jpeg, tif/tiff, pdf (vector), html/htm, gif, and ggrs (a plot
file ``ggload`` opens). JPEG and TIFF are ggplot2 formats lets-plot does not write. A plot
with a transition (gganimate) is animated in gif, png (APNG) and html.

``to_png_with_tooltips()``: a PNG and its hover tooltips from one build, for front ends
that show plots as images and draw tooltips themselves. ggrust-only.
"""

from __future__ import annotations

import json
import math
import numbers
import os
from dataclasses import dataclass
from typing import Any, cast

from ggrust.errors import ExportError, SpecError, did_you_mean
from ggrust.plot.core import FeatureSpec, PlotSpec
from ggrust.plot.subplots import SupPlotsSpec

__all__ = ["PngWithTooltips", "ggsave", "to_png_with_tooltips"]


def ggsave(
    plot: PlotSpec | SupPlotsSpec,
    filename: str | os.PathLike[str],
    *,
    path: str | os.PathLike[str] | None = None,
    iframe: bool = True,
    scale: float | None = None,
    w: float | None = None,
    h: float | None = None,
    unit: str | None = None,
    dpi: int | None = None,
    quality: int | None = None,
    metadata: bool = True,
    bg: str | None = None,
) -> str:
    """Save a plot to ``filename`` (inside ``path`` if given); the extension picks the format.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The figure.
    filename : str
        File name with extension: ``.svg``, ``.png``, ``.jpg`` / ``.jpeg``, ``.tif`` /
        ``.tiff``, ``.pdf``, ``.html``, ``.htm``, ``.gif``, or ``.ggrs`` for a plot file that
        ``ggload`` opens again: the whole plot with its data and registered fonts, never
        code (a plot holding a Python function, such as a ``sec_axis`` transform, raises
        ``ExportError``).
    path : str, optional
        Directory to join in front of ``filename``. When None, ``filename`` is used as
        given: relative to the current working directory, or absolute. lets_plot writes
        into ``./lets-plot-images`` instead.
    iframe : bool, default True
        HTML only: write an ``<iframe srcdoc>`` sized to the plot (as lets_plot).
    scale : float, optional
        PNG / JPEG / TIFF / PDF pixel scale (see ``PlotSpec.to_png``).
    w, h : float, optional
        Output size (svg, png, jpeg, tiff, pdf); give both.
    unit : {"in", "cm", "mm", "px"}, optional
        Unit of ``w`` and ``h``; inches when None.
    dpi : int, optional
        PNG / JPEG / TIFF / PDF resolution; 300 by default for physical sizes. Raster
        files record it (TIFF in ``XResolution``, JPEG in the JFIF header).
    quality : int, optional
        JPEG only: quality from 1 to 100; 75 (R's ``jpeg()`` default, as ggplot2's
        ``ggsave``) when None. Raise it to avoid blur around text.
    metadata : bool, default True
        Record which ggrust made the file, as plain text ``ggrust vX.Y.Z``: the
        ``Software`` field of PNG and TIFF, a JPEG comment, the PDF ``Producer``, an
        SVG comment, the HTML ``generator`` meta tag. Never drawn, and nothing about
        you or your machine. Pass False to leave it out (not for ``.ggrs``). Not in
        lets_plot.
    bg : str, optional
        Background color of the file, such as ``"transparent"`` or ``"white"``. Every
        background the theme fills with its paper color (the plot, panel, legend,
        legend key and strip backgrounds when white) takes ``bg``; backgrounds with a
        color of their own (the grey panel of ``theme_grey()``), borders and blank
        backgrounds stay. ``bg="transparent"`` matches ``flavor_transparent()``. When
        None, the theme's backgrounds are used. JPEG and GIF have no transparency and
        show white. Not for ``.ggrs``. Not in lets_plot;
        ggplot2's ``bg`` paints only under the plot background (see ``deviations.md``).

    Notes
    -----
    A plot with a transition (``transition_manual()``) animates with ``animate()``'s
    defaults in ``.gif``, ``.png`` (an animated PNG) and ``.html`` (the player), at a
    pixel scale of 1 unless ``scale`` or ``dpi`` says otherwise. Other formats draw it
    as a still plot with a warning. ``.gif`` needs a transition. Use ``animate()`` and
    ``anim_save()`` for other frame counts or speeds.

    Raises
    ------
    ExportError
        If ``plot`` is not a plot, the extension is missing or unsupported, or an
        option does not apply to the format, or ``bg`` is not a color.

    Returns
    -------
    str
        Absolute path of the written file.

    Examples
    --------
    >>> from ggrust import *
    >>> import tempfile
    >>> data = {"weight": [2.6, 2.9, 3.2, 3.4, 3.6, 4.1], "mpg": [31, 28, 24, 22, 19, 15]}
    >>> plot = ggplot(data, aes("weight", "mpg")) + geom_point()
    >>> path = ggsave(plot, "fuel.svg", path=tempfile.mkdtemp())

    A TIFF at 600 dpi, 3 by 2 inches (1800 x 1200 pixels):

    >>> path = ggsave(plot, "fuel.tiff", path=tempfile.mkdtemp(), w=3, h=2, dpi=600)

    A PNG with a transparent plot background:

    >>> path = ggsave(plot, "fuel.png", path=tempfile.mkdtemp(), bg="transparent")
    """
    if not isinstance(plot, PlotSpec | SupPlotsSpec):
        message = (
            f"ggsave(): 'plot' must be a PlotSpec or SupPlotsSpec (from ggplot() or gggrid()), "
            f"got {type(plot).__name__}"
        )
        raise ExportError(message)
    filename = os.fspath(filename).strip()
    name, extension = os.path.splitext(filename)
    if not name:
        message = f"ggsave(): filename {filename!r} has no name; pass e.g. 'plot.png'"
        raise ExportError(message)
    if not extension:
        message = (
            f"ggsave(): filename {filename!r} has no extension; add one of "
            "'.svg', '.png', '.jpg', '.tiff', '.pdf', '.html', '.ggrs' (e.g. 'plot.png')"
        )
        raise ExportError(message)
    pathname = filename if path is None else os.path.join(path, filename)
    extension = extension[1:].lower()
    if quality is not None and extension not in ["jpg", "jpeg"]:
        message = f"ggsave(): 'quality' applies to .jpg / .jpeg only, not .{extension}; remove it"
        raise ExportError(message)
    if not metadata and extension == "ggrs":
        message = (
            "ggsave(): 'metadata' applies to rendered files, not .ggrs plot files "
            "(they hold the plot, not an output); remove it"
        )
        raise ExportError(message)
    if bg is not None:
        if extension == "ggrs":
            message = (
                "ggsave(): 'bg' applies to rendered files, not .ggrs plot files; "
                "add flavor_transparent() or theme(plot_background=...) to the plot instead"
            )
            raise ExportError(message)
        plot = _with_background(plot, bg)
    try:
        _export(plot, pathname, extension, iframe, scale, w, h, unit, dpi, quality, metadata)
    except SpecError as error:
        if bg is not None and f"invalid color {bg!r}" in str(error):
            message = (
                f"ggsave(): 'bg' {bg!r} is not a color; use a color name ('white', "
                "'transparent'), '#rrggbb', 'rgb(r, g, b)' or 'rgba(r, g, b, opacity)'"
            )
            raise ExportError(message) from error
        raise
    return os.path.abspath(pathname)


@dataclass(frozen=True, slots=True)
class PngWithTooltips:
    """A plot rendered as PNG together with its hover tooltips (``to_png_with_tooltips``).

    Parameters
    ----------
    png : bytes
        The PNG: the same pixels as ``plot.to_png(path, scale=scale)``.
    tooltips : dict
        The hover tooltips, ``{"layers": [...]}``: the payload the HTML output's
        tooltips read, with every target in layout pixels (the PNG's pixels divided by
        ``scale``). Its shape is provisional; see the stability guide for its fields.
        ``{"layers": []}`` when the plot shows no tooltips.
    scale : float
        PNG pixels per layout pixel.

    Examples
    --------
    >>> from ggrust import *
    >>> data = {"weight": [2.6, 2.9, 3.2], "mpg": [31, 28, 24]}
    >>> result = to_png_with_tooltips(ggplot(data, aes("weight", "mpg")) + geom_point())
    >>> result.png[1:4]
    b'PNG'
    >>> layer = result.tooltips["layers"][0]
    >>> layer["targets"]["kind"]
    'points'
    """

    png: bytes
    tooltips: dict[str, Any]
    scale: float


def to_png_with_tooltips(plot: PlotSpec | SupPlotsSpec, *, scale: float = 2.0) -> PngWithTooltips:
    """Render a plot to PNG and return its hover tooltips too, from one build.

    For front ends that show a plot as an image and draw its tooltips themselves (a
    terminal or GUI viewer): the tooltips are the same ones the HTML output shows,
    with targets in layout pixels, so a cursor at PNG pixel ``(px, py)`` looks up
    ``(px / scale, py / scale)``. The plot is built once, so the targets always match
    the pixels. ggrust-only: lets_plot and ggplot2 have no equivalent.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot (``ggplot()``) or grid of plots (``gggrid()``). Its size is its
        ``ggsize()``.
    scale : float, default=2.0
        PNG pixels per layout pixel, as ``PlotSpec.to_png(scale=...)`` (whose default
        is also 2). The PNG records 96 dpi, as ``to_png`` does without ``dpi``.

    Returns
    -------
    PngWithTooltips
        ``png`` (bytes), ``tooltips`` (dict, provisional shape) and ``scale``.

    Raises
    ------
    ExportError
        If ``plot`` is not a ``PlotSpec`` or ``SupPlotsSpec``, or ``scale`` is not a
        positive finite number.
    SpecError
        If the plot spec is invalid (the message names the spec path).
    DataError
        If the data does not fit the spec (for example a missing column).

    Examples
    --------
    >>> from ggrust import *
    >>> data = {"fruit": ["apple", "pear", "plum"], "kilos": [12, 7, 9]}
    >>> plot = ggplot(data, aes("fruit", "kilos")) + geom_bar(stat="identity") + ggsize(400, 300)
    >>> result = to_png_with_tooltips(plot, scale=2.0)
    >>> int.from_bytes(result.png[16:20], "big")  # PNG width: 400 layout px * 2
    800
    >>> [layer["lookup"] for layer in result.tooltips["layers"]]
    ['hover_x']
    """
    if not isinstance(plot, PlotSpec | SupPlotsSpec):
        message = (
            "to_png_with_tooltips(): 'plot' must be a PlotSpec or SupPlotsSpec (from ggplot() "
            f"or gggrid()), got {type(plot).__name__}"
        )
        raise ExportError(message)
    if not _is_positive_finite(scale):
        message = (
            f"to_png_with_tooltips(): 'scale' must be a positive finite number such as 1 or 2, "
            f"got {scale!r}"
        )
        raise ExportError(message)
    from ggrust._render import render_png_and_tooltips

    png, tooltips = render_png_and_tooltips(plot, float(scale))
    return PngWithTooltips(png=png, tooltips=json.loads(tooltips), scale=float(scale))


def _is_positive_finite(value: object) -> bool:
    """Whether ``value`` is a real number (not a bool) that is finite and above zero."""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return False
    try:
        number = float(value)
    except OverflowError:  # an int too large for a float
        return False
    return math.isfinite(number) and number > 0


def _with_background(plot: PlotSpec | SupPlotsSpec, bg: str) -> PlotSpec | SupPlotsSpec:
    """Return ``plot`` with its paper-colored backgrounds set to ``bg`` (``ggsave(bg=)``)."""
    if not isinstance(bg, str):
        message = f"ggsave(): 'bg' must be a color string such as 'white', got {type(bg).__name__}"
        raise ExportError(message)
    if not bg.strip():
        message = "ggsave(): 'bg' is empty; pass a color such as 'transparent' or 'white'"
        raise ExportError(message)
    return plot + FeatureSpec("theme", name=None, background_fill=bg)


def _export(
    plot: PlotSpec | SupPlotsSpec,
    pathname: str,
    extension: str,
    iframe: bool,
    scale: float | None,
    w: float | None,
    h: float | None,
    unit: str | None,
    dpi: int | None,
    quality: int | None,
    metadata: bool,
) -> None:
    """Write ``plot`` to ``pathname`` in the format of ``extension`` (no leading dot)."""
    from ggrust._render import (
        export_html,
        export_pdf,
        export_png,
        export_raster,
        export_svg,
        is_animated,
    )

    if extension == "gif" or (extension in ["png", "apng"] and is_animated(plot)):
        _save_animation(plot, pathname, extension, scale, w, h, unit, dpi, metadata)
    elif extension == "svg":
        export_svg(plot, pathname, w=w, h=h, unit=unit, metadata=metadata)
    elif extension in ["html", "htm"]:
        export_html(plot, pathname, iframe, metadata=metadata)
    elif extension == "png":
        export_png(plot, pathname, scale=scale, w=w, h=h, unit=unit, dpi=dpi, metadata=metadata)
    elif extension in ["jpg", "jpeg"]:
        export_raster(
            plot,
            pathname,
            "jpeg",
            scale=scale,
            w=w,
            h=h,
            unit=unit,
            dpi=dpi,
            quality=quality,
            metadata=metadata,
        )
    elif extension in ["tif", "tiff"]:
        export_raster(
            plot,
            pathname,
            "tiff",
            scale=scale,
            w=w,
            h=h,
            unit=unit,
            dpi=dpi,
            metadata=metadata,
        )
    elif extension == "pdf":
        export_pdf(plot, pathname, scale=scale, w=w, h=h, unit=unit, dpi=dpi, metadata=metadata)
    elif extension == "ggrs":
        from ggrust.plot_file import write_plot_file

        write_plot_file(plot, pathname)
    else:
        extensions = [
            "svg", "png", "jpg", "jpeg", "tif", "tiff", "pdf", "html", "htm", "ggrs", "gif",
        ]  # fmt: skip
        message = (
            f"ggsave(): unsupported file extension {extension!r}; use one of 'svg', 'png', "
            f"'jpg', 'jpeg', 'tif', 'tiff', 'pdf', 'html', 'htm', "
            f"'ggrs', 'gif'{did_you_mean(extension, extensions)}"
        )
        raise ExportError(message)


def _save_animation(
    plot: PlotSpec | SupPlotsSpec,
    pathname: str,
    extension: str,
    scale: float | None,
    w: float | None,
    h: float | None,
    unit: str | None,
    dpi: int | None,
    metadata: bool,
) -> None:
    """Write a plot with a transition as GIF or APNG, with ``animate()``'s defaults.

    Sizes follow ``PlotSpec.to_png`` except the default pixel scale, which is 1.
    """
    from ggrust._render import (
        _raster_options,
        _write,
        is_animated,
        is_animation_frame,
        render_animation_bytes,
    )

    if is_animation_frame(plot):
        message = (
            f"ggsave(): one frame of an animation is a still plot; a .{extension} file "
            "needs the whole animation: save the Animation (anim.save(...)), or save the "
            "frame as .png, .svg or .pdf"
        )
        raise ExportError(message)
    if not is_animated(plot):
        if not isinstance(plot, PlotSpec):
            # A grid: an animated subplot fails here with the engine's own error.
            plot.to_svg()
        message = (
            f"ggsave(): a .{extension} file needs an animated plot; add a transition, "
            "e.g. + transition_manual('year'), or save as .png"
        )
        raise ExportError(message)
    size, pixel_scale, resolution = _raster_options(
        w, h, unit, dpi, 1.0 if scale is None else scale
    )
    output = "gif" if extension == "gif" else "apng"
    encoded = render_animation_bytes(
        cast("PlotSpec", plot),
        output,
        {},
        scale=pixel_scale,
        size=size,
        dpi=resolution,
        metadata=metadata,
    )
    _write(pathname, encoded)
