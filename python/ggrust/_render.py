"""Bridge from plot specs to the Rust engine: one place for spec JSON, data and output."""

from __future__ import annotations

import datetime
import json
import math
import numbers
import os
import re
import secrets
import sys
import warnings
from typing import TYPE_CHECKING, Any, Literal, cast

from ggrust._data import as_arrow
from ggrust._ggrust import (
    inspect,
    referenced_columns,
    render,
    render_animation,
    render_png_with_tooltips,
    tooltip_columns,
)
from ggrust.errors import DataError, ExportError, UnsupportedValueError, did_you_mean

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from ggrust._data import ArrowStreamExportable
    from ggrust._typing import GuideKeys, Number, PanelBox, PanelScales, PlotBuild, Target
    from ggrust.plot.core import PlotSpec
    from ggrust.plot.subplots import SupPlotsSpec

DEFAULT_PNG_SCALE = 2.0  # lets-plot's default
SCREEN_DPI = 96.0  # layout pixels per inch (CSS), lets-plot's PNG default resolution
PRINT_DPI = 300.0  # lets-plot's resolution for sizes in physical units
MAX_UNITLESS_SIZE = 20.0  # lets-plot: larger w / h without a unit look like pixels, not inches
INCHES_PER_UNIT = {"in": 1.0, "cm": 1 / 2.54, "mm": 1 / 25.4}


class GgrustWarning(UserWarning):
    """Something in the plot was ignored or adjusted; the message says what and where.

    Examples
    --------
    >>> from ggrust import *
    >>> import warnings
    >>> data = {"weight": [2.6, 2.9, None], "mpg": [31, 28, 20]}
    >>> chart = ggplot(data, aes("weight", "mpg")) + geom_point()
    >>> with warnings.catch_warnings(record=True) as caught:
    ...     warnings.simplefilter("always")
    ...     svg = chart.to_svg()
    >>> caught[0].category is GgrustWarning
    True
    """


def render_bytes(
    plot: PlotSpec | SupPlotsSpec,
    output: str,
    scale: float = 1.0,
    size: tuple | None = None,
    dpi: float | None = None,
    quality: int | None = None,
    metadata: bool = True,
) -> bytes:
    """Build ``plot`` in Rust and return the encoded output.

    Parameters
    ----------
    plot : PlotSpec
        The plot.
    output : {"svg", "png", "jpeg", "tiff", "pdf", "html", "html_page", "html_iframe"}
        Output format. HTML outputs get a fresh element id on every call, so one plot
        displayed twice on a page keeps its ids apart.
    scale : float
        PNG / PDF pixel scale.
    size : tuple of float, optional
        ``(width, height)`` overriding ``ggsize``.
    dpi : float, optional
        Raster resolution metadata and PDF page resolution (96 when None).
    quality : int, optional
        JPEG quality, 1 to 100 (75 when None).
    metadata : bool, default True
        Record ``ggrust vX.Y.Z`` in the output's metadata (PNG / TIFF ``Software``,
        JPEG comment, PDF ``Producer``, SVG comment, HTML ``generator``).

    Returns
    -------
    bytes
        SVG or HTML (UTF-8), or PNG / JPEG / TIFF / PDF bytes.
    """
    spec_json, exported, functions = _engine_input(plot, size, output.startswith("html"))
    encoded, messages = render(
        spec_json,
        exported,
        output,
        float(scale),
        _display_id() if output.startswith("html") else None,
        None if dpi is None else float(dpi),
        functions,
        quality,
        metadata,
    )
    for message in messages:
        warnings.warn(message, GgrustWarning, stacklevel=4)
    return encoded


def render_png_and_tooltips(plot: PlotSpec | SupPlotsSpec, scale: float) -> tuple[bytes, str]:
    """Build ``plot`` once and return its PNG and its hover tooltips JSON.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot or grid of plots.
    scale : float
        PNG pixels per layout pixel (96 dpi).

    Returns
    -------
    tuple of (bytes, str)
        The PNG and the tooltips payload HTML output embeds (``{"layers": [...]}``).
    """
    spec_json, exported, functions = _engine_input(plot, None, True)
    png, tooltips, messages = render_png_with_tooltips(spec_json, exported, float(scale), functions)
    for message in messages:
        # user -> to_png_with_tooltips -> here
        warnings.warn(message, GgrustWarning, stacklevel=3)
    return png, tooltips


def _engine_input(
    plot: PlotSpec | SupPlotsSpec,
    size: tuple | None,
    tooltips: bool,
    animation: dict[str, Any] | None = None,
) -> tuple[str, list[ArrowStreamExportable], list[Callable[..., Any]]]:
    """Return the spec JSON, the Arrow tables it refers to and its axis functions.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot.
    size : tuple of float, optional
        ``(width, height)`` overriding ``ggsize``.
    tooltips : bool
        Also export the columns HTML tooltips read.
    animation : dict, optional
        Keys merged into the plot's ``"animation"`` (``animate()`` options).
    """
    spec, frames = split_data(plot.as_dict())
    spec, functions = split_functions(spec)
    if size is not None:
        spec["ggsize"] = {"width": size[0], "height": size[1]}
    if animation is not None:
        spec["animation"] = {**spec.get("animation", {}), **animation}
    if animation is not None:
        _check_state_column(spec, frames)
    spec_json = to_json(spec)
    columns = set(referenced_columns(spec_json))
    extra = set(tooltip_columns(spec_json)) - columns if tooltips else set()
    exported = []
    for data, path in frames:
        arrow, dropped = _export_with_tooltips(data, columns, extra, path)
        exported.append(arrow)
        for name in dropped:
            message = f"at '{path}': the tooltip column {name!r} could not be read and is not shown"
            warnings.warn(message, GgrustWarning, stacklevel=4)
    return spec_json, exported, functions


def _check_state_column(spec: dict[str, Any], frames: list[tuple[Any, str]]) -> None:
    """Fail early when no data of the plot has the transition's column.

    Only referenced columns reach the engine, so its error could not list the others.
    """
    transition = spec.get("animation", {}).get("transition", {})
    if not isinstance(transition, dict) or not frames:
        return
    # The state column's option: transition_manual(frames), transition_states(states),
    # transition_time(time), transition_reveal(along).
    keys = ("frames", "states", "time", "along")
    key = next((key for key in keys if key in transition), "frames")
    name = transition.get(key)
    if not isinstance(name, str):
        return
    available: list[str] = []
    for data, _ in frames:
        names = _column_names(data)
        if not names:
            return  # a data kind whose columns are unknown here: the engine checks
        available.extend(column for column in names if column not in available)
    if name in available:
        return
    from ggrust.errors import SpecError

    reason = (
        f"no layer has the column {name!r}{did_you_mean(name, available)}; "
        f"available columns: {', '.join(available)}"
    )
    path = f"animation.transition.{key}"
    raise SpecError(f"at '{path}': {reason}", path=path, reason=reason)


def render_animation_bytes(
    plot: PlotSpec,
    output: Literal["gif", "apng", "html", "html_page", "html_iframe", "info"],
    options: dict[str, Any],
    scale: float = 1.0,
    size: tuple[float, float] | None = None,
    dpi: float | None = None,
    metadata: bool = True,
) -> bytes:
    """Plan and render the animation of ``plot`` in Rust.

    Parameters
    ----------
    plot : PlotSpec
        A plot with a transition.
    output : {"gif", "apng", "html", "html_page", "html_iframe", "info"}
        Output format; ``"info"`` is JSON describing the planned frames.
    options : dict
        ``animate()`` options (``nframes``, ``fps``, ...; None values left out).
    scale : float, default=1.0
        Pixel scale of GIF / APNG frames.
    size : tuple of float, optional
        ``(width, height)`` overriding ``ggsize``.
    dpi : float, optional
        APNG resolution metadata (96 when None).
    metadata : bool, default=True
        Record ``ggrust vX.Y.Z`` in the output.

    Returns
    -------
    bytes
        The encoded output (UTF-8 for HTML and ``"info"``).
    """
    animate = {key: value for key, value in options.items() if value is not None}
    spec_json, exported, functions = _engine_input(
        plot, size, False, animation={"animate": animate}
    )
    encoded, messages = render_animation(
        spec_json,
        exported,
        output,
        float(scale),
        _display_id() if output.startswith("html") else None,
        None if dpi is None else float(dpi),
        functions,
        metadata,
    )
    for message in messages:
        warnings.warn(message, GgrustWarning, stacklevel=4)
    return encoded


def is_animated(plot: object) -> bool:
    """Whether ``plot`` is a plot with a transition (gganimate) that draws frames.

    One frame of an animation (``Animation.frame(i)``) is a still plot.

    Parameters
    ----------
    plot : object
        Any figure.
    """
    return _animation_props(plot).get("transition") is not None and not is_animation_frame(plot)


def is_animation_frame(plot: object) -> bool:
    """Whether ``plot`` is one frame of an animation (``Animation.frame(i)``).

    Parameters
    ----------
    plot : object
        Any figure.
    """
    return _animation_props(plot).get("frame") is not None


def _animation_props(plot: object) -> dict[str, Any]:
    """Return the ``"animation"`` options of ``plot``; empty when it has none."""
    from ggrust.plot.core import PlotSpec

    if not isinstance(plot, PlotSpec):
        return {}
    animation = plot.props().get("animation")
    # ``ease_aes()`` alone sets the easing but no transition: a still plot.
    props = animation.props() if hasattr(animation, "props") else animation
    return props if isinstance(props, dict) else {}


def build_plot(plot: PlotSpec) -> PlotBuild:
    """Run the engine's stats, positions, scales and layout on ``plot``, draw nothing.

    Parameters
    ----------
    plot : PlotSpec
        A single plot.

    Returns
    -------
    PlotBuild
        One polars frame per layer and the x and y scales of every panel. Build
        warnings are emitted as ``GgrustWarning``, as when rendering.
    """
    import polars as pl

    tables, panels, guides, messages, _ = _inspect(plot)
    for message in messages:
        warnings.warn(message, GgrustWarning, stacklevel=4)
    layers = [pl.DataFrame(table) for table in tables]
    return {
        "layers": layers,
        "panels": cast("list[PanelScales]", panels),
        "guides": cast("list[GuideKeys]", guides),
    }


def inspect_panels(plot: PlotSpec) -> list[PanelBox]:
    """Return every panel's pixel box and data-to-pixel mapping (``PlotSpec.panels()``).

    Parameters
    ----------
    plot : PlotSpec
        A single plot.

    Returns
    -------
    list of PanelBox
        Per panel: index, box, flip, and the data axes' domains and directions.
        Build warnings are emitted as ``GgrustWarning``, as when rendering.

    Raises
    ------
    SpecError
        If the plot's coordinate system does not map positions linearly.
    """
    from ggrust.errors import SpecError

    _, panels, _, messages, nonlinear = _inspect(plot)
    if nonlinear is not None:
        message = (
            f"panels: {nonlinear} does not map data to pixels linearly, so a panel has "
            "no box-and-domain mapping; use coord_cartesian() or coord_flip(), or a scale "
            "transform (scale_x_log10()) instead of coord_trans()"
        )
        raise SpecError(message, path="coord")
    for message in messages:
        warnings.warn(message, GgrustWarning, stacklevel=4)
    return [
        {
            "panel": index,
            "box": panel["box"],
            "flipped": panel["flipped"],
            "x": {"domain": panel["x"]["domain"], "reversed": panel["x"]["reversed"]},
            "y": {"domain": panel["y"]["domain"], "reversed": panel["y"]["reversed"]},
        }
        for index, panel in enumerate(panels)
    ]


def plot_warnings(plot: PlotSpec) -> list[str]:
    """Return the warnings building ``plot`` gives, without emitting them or drawing.

    Parameters
    ----------
    plot : PlotSpec
        A single plot.

    Returns
    -------
    list of str
        The messages rendering would emit as ``GgrustWarning``.
    """
    return _inspect(plot)[3]


def plot_columns(plot: PlotSpec) -> tuple[str, ...]:
    """Return the sorted names of every column ``plot`` reads, tooltips included.

    Parameters
    ----------
    plot : PlotSpec
        A single plot.

    Returns
    -------
    tuple of str
        Column names, sorted.
    """
    spec, _ = split_data(plot.as_dict())
    spec, _ = split_functions(spec)
    spec_json = to_json(spec)
    names = {*referenced_columns(spec_json), *tooltip_columns(spec_json)}
    return tuple(
        sorted(name for name in names if not (name.startswith("..") and name.endswith("..")))
    )


def _inspect(
    plot: PlotSpec,
) -> tuple[list[Any], list[dict[str, Any]], list[dict[str, Any]], list[str], str | None]:
    """Run the engine on ``plot``: its tables, panels, guides, warnings and non-linearity."""
    spec, frames = split_data(plot.as_dict())
    spec, functions = split_functions(spec)
    spec_json = to_json(spec)
    columns = set(referenced_columns(spec_json))
    exported = [_export(data, columns, path) for data, path in frames]
    return inspect(spec_json, exported, functions)


def _display_id() -> str:
    """Return a fresh root element id for one HTML display (48 random bits)."""
    return f"ggrust-{secrets.token_hex(6)}"


def split_data(spec: dict[str, Any]) -> tuple[dict, list[tuple[Any, str]]]:
    """Replace inline data with frame references (sent as JSON; data goes as Arrow).

    Every ``data`` value of the figure (plot, layers, nested figures) becomes
    ``{"frame": i, "columns": [...]}``. The same object used twice (by identity) is
    one frame, so a ``gggrid`` of plots on one frame exports it once. ``columns``
    names every column of the data (only referenced ones are exported): the engine
    names list mappings (``aes(x=[1, 2])``) around them, as lets-plot does.

    Parameters
    ----------
    spec : dict
        The figure's ``as_dict()``.

    Returns
    -------
    tuple
        ``(spec with references, [(data, path of its first use), ...])``.
    """
    frames: list[tuple[object, str]] = []
    index_by_id: dict[int, int] = {}

    def reference(data: object, path: str) -> dict[str, Any]:
        index = index_by_id.get(id(data))
        if index is None:
            index = index_by_id[id(data)] = len(frames)
            frames.append((data, path))
        return {"frame": index, "columns": _column_names(data)}

    def split(figure: dict[str, Any], prefix: str) -> dict[str, Any]:
        figure = dict(figure)
        if figure.get("data") is not None:
            figure["data"] = reference(figure["data"], f"{prefix}data")
        layers = []
        for index, layer in enumerate(figure.get("layers", [])):
            layer = dict(layer)
            if layer.get("data") is not None:
                layer["data"] = reference(layer["data"], f"{prefix}layers[{index}].data")
            layers.append(layer)
        if "layers" in figure:
            figure["layers"] = layers
        if "figures" in figure:
            figure["figures"] = [
                None if child is None else split(child, f"{prefix}figures[{index}].")
                for index, child in enumerate(figure["figures"])
            ]
        if "insets" in figure:
            figure["insets"] = [
                {**inset, "figure": split(inset["figure"], f"{prefix}insets[{index}].figure.")}
                for index, inset in enumerate(figure["insets"])
            ]
        return figure

    return split(spec, ""), frames


def split_functions(
    spec: dict[str, Any],
) -> tuple[dict[str, Any], list[Callable[..., object]]]:
    """Replace secondary axis transforms, rescalers and labellers with list indexes.

    Every ``sec_axis`` of the figure (any scale, nested figures and insets) whose
    ``transform`` is a callable, every scale ``rescaler``, and every facet
    ``labeller`` whose ``function`` is one, gets the callable's index instead; the
    callables go to the engine beside the JSON, which calls them once per value
    (a rescaler once per mapping, wrapped by ``_rescaler_call``).

    Parameters
    ----------
    spec : dict
        The figure's spec (``as_dict()``, data already split).

    Returns
    -------
    tuple
        ``(spec with indexes, [callable, ...])``. The spec is copied where changed.
    """
    functions: list[Callable[..., object]] = []

    def scale(item: object) -> object:
        if not isinstance(item, dict):
            return item
        if callable(item.get("rescaler")):
            functions.append(_rescaler_call(item["rescaler"]))
            item = {**item, "rescaler": len(functions) - 1}
        axis = item.get("sec_axis")
        if not isinstance(axis, dict) or not callable(axis.get("transform")):
            return item
        functions.append(axis["transform"])
        return {**item, "sec_axis": {**axis, "transform": len(functions) - 1}}

    def facet(item: object) -> object:
        if not isinstance(item, dict):
            return item
        labeller = item.get("labeller")
        if not isinstance(labeller, dict) or not callable(labeller.get("function")):
            return item
        functions.append(labeller["function"])
        return {**item, "labeller": {**labeller, "function": len(functions) - 1}}

    def walk(figure: object) -> object:
        if not isinstance(figure, dict):
            return figure
        figure = dict(figure)
        if "facet" in figure:
            figure["facet"] = facet(figure["facet"])
        if isinstance(figure.get("scales"), list):
            figure["scales"] = [scale(item) for item in figure["scales"]]
        if isinstance(figure.get("figures"), list):
            figure["figures"] = [walk(child) for child in figure["figures"]]
        if isinstance(figure.get("insets"), list):
            figure["insets"] = [
                {**inset, "figure": walk(inset.get("figure"))} if isinstance(inset, dict) else inset
                for inset in figure["insets"]
            ]
        return figure

    return cast("dict[str, Any]", walk(spec)), functions


def _rescaler_call(
    function: Callable[..., Any],
) -> Callable[[list[float], tuple[float, float], tuple[float, float]], list[float]]:
    """Wrap a scale ``rescaler`` so the engine can call it with plain lists.

    The engine calls the wrapper with the finite values (transformed units), ``to``
    and ``from``; the user's function gets ``x`` as a polars ``Series`` (ggplot2
    passes a vector) and may return a ``Series``, a numpy array or a list.

    Parameters
    ----------
    function : callable
        ``rescaler(x, to, from_)``.

    Returns
    -------
    callable
        ``(values, to, from_) -> list of float``.
    """
    import polars as pl

    def call(
        values: list[float], to: tuple[float, float], from_: tuple[float, float]
    ) -> list[float]:
        result = function(pl.Series("x", values, dtype=pl.Float64), to, from_)
        try:
            series = pl.Series("x", result, dtype=pl.Float64)
        except (TypeError, ValueError) as error:
            reason = (
                f"rescaler(x, to, from_) returned {type(result).__name__}; return a "
                "Series, array or list with one number per value of x"
            )
            raise UnsupportedValueError(
                f"scale_*(rescaler=...): {reason}", path="rescaler", reason=reason
            ) from error
        return [math.nan if value is None else float(value) for value in series.to_list()]

    return call


def _column_names(data: object) -> list[str]:
    """Names of every column of ``data``, without reading any values."""
    import polars as pl

    pandas = sys.modules.get("pandas")
    pyarrow = sys.modules.get("pyarrow")
    if isinstance(data, pl.DataFrame | pl.LazyFrame):
        names = data.collect_schema().names()
    elif pandas is not None and isinstance(data, pandas.DataFrame):
        names = data.columns
    elif pyarrow is not None and isinstance(data, pyarrow.Table):
        names = data.column_names
    elif isinstance(data, dict):
        names = data
    else:
        return []
    return [str(name) for name in names]


def _export_with_tooltips(
    data: object, columns: set[str], extra: set[str], path: str
) -> tuple[ArrowStreamExportable, list[str]]:
    """Export the referenced columns plus the tooltip columns ``extra`` (HTML only).

    A tooltip column that cannot be exported never fails the plot: it is left out
    and returned in the dropped names (the tooltip line then warns as unknown).
    """
    present = extra & set(_column_names(data))
    if not present:
        return _export(data, columns, path), []
    try:
        return as_arrow(_select(data, columns | present)), []
    except Exception:
        dropped = []
        for name in sorted(present):
            try:
                as_arrow(_select(data, {name}))
            except Exception:
                dropped.append(name)
        kept = columns | (present - set(dropped))
        return _export(data, kept, path), dropped


def _export(data: object, columns: set[str], path: str) -> ArrowStreamExportable:
    """Arrow export of the referenced columns of ``data``."""
    try:
        return as_arrow(_select(data, columns))
    except TypeError:
        raise
    except Exception as error:
        message = f"at '{path}': could not read the data columns {sorted(columns)}: {error}"
        raise DataError(message) from error


def _select(data: object, columns: set[str]) -> object:
    """Keep only ``columns`` (in the data's own order) when the type allows it.

    A frame needs at least one column to carry its row count (the engine merges plot
    and layer data by row count), so when none is referenced its first column stays.
    """
    import polars as pl

    def keep(names: Iterable[str]) -> list[str]:
        names = list(names)
        kept = [name for name in names if name in columns]
        return kept or names[:1]

    pandas = sys.modules.get("pandas")
    pyarrow = sys.modules.get("pyarrow")
    if isinstance(data, pl.DataFrame | pl.LazyFrame):
        return data.select(keep(data.collect_schema().names()))
    if pandas is not None and isinstance(data, pandas.DataFrame):
        kept = keep(data.columns)
        if len(kept) != len(set(kept)):
            return data  # duplicate names: let the engine report them
        return data[kept]
    if pyarrow is not None and isinstance(data, pyarrow.Table):
        return data.select(keep(data.column_names))
    if isinstance(data, dict):
        columns_by_name = cast("dict[str, object]", data)
        kept = set(keep(columns_by_name))
        return {key: value for key, value in columns_by_name.items() if key in kept}
    return data


# Deeper option values than this are certainly a mistake (and would recurse forever
# for self-referencing containers).
MAX_DEPTH = 64

# Layer constants that are positions: an infinite one is drawn at the panel edge
# (ggplot2), so it is sent as {"$float": "inf"} instead of null.
_INFINITE_POSITION = re.compile(
    r"(?:^|\.)layers\[\d+\]\.(?:x|y|xmin|xmax|ymin|ymax|xend|yend|xintercept|yintercept)$"
)


def to_json(spec: dict[str, Any]) -> str:
    """Serialise a spec to JSON.

    NaN/inf become null, numpy values become plain values, and datetimes become epoch
    milliseconds (as lets-plot sends them).

    Parameters
    ----------
    spec : dict
        The spec, with data replaced by frame references.

    Returns
    -------
    str
        The JSON text.

    Raises
    ------
    TypeError
        If a value cannot be sent to the engine; the message names its spec path.
    """
    return json.dumps(_plain(spec, "", 0), allow_nan=False)


def _plain(value: object, path: str, depth: int) -> object:
    if depth > MAX_DEPTH:
        reason = f"value is nested more than {MAX_DEPTH} levels deep"
        raise UnsupportedValueError(f"at '{path}': {reason}", path=path, reason=reason)
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        if math.isfinite(value):
            return value
        if math.isinf(value) and _INFINITE_POSITION.search(path):
            return {"$float": "inf" if value > 0 else "-inf"}
        return None
    if isinstance(value, dict):
        plain = {}
        for key, item in value.items():
            name = str(key)
            if name in plain:
                reason = f"keys {key!r} and {name!r} collide as JSON keys; rename one"
                raise UnsupportedValueError(f"at '{path}': {reason}", path=path, reason=reason)
            plain[name] = _plain(item, f"{path}.{key}" if path else name, depth + 1)
        return plain
    if isinstance(value, list | tuple):
        return [_plain(item, f"{path}[{index}]", depth + 1) for index, item in enumerate(value)]
    if isinstance(value, datetime.datetime | datetime.date | datetime.timedelta):
        return _epoch_milliseconds(value)
    numpy = sys.modules.get("numpy")
    if numpy is not None:
        if isinstance(value, numpy.ndarray):
            return _plain(value.tolist(), path, depth + 1)
        if isinstance(value, numpy.datetime64):
            return float(value.astype("datetime64[us]").astype("int64")) / 1000.0
        if isinstance(value, numpy.timedelta64):
            return float(value.astype("timedelta64[us]").astype("int64")) / 1000.0
        if isinstance(value, numpy.generic):
            return _plain(value.item(), path, depth + 1)
    reason = (
        f"cannot send a value of type {type(value).__name__} to the engine; use numbers, "
        "texts, booleans, lists, dicts or dates"
    )
    raise UnsupportedValueError(f"at '{path}': {reason}", path=path, reason=reason)


def _epoch_milliseconds(value: datetime.date | datetime.timedelta) -> float:
    """Milliseconds since the Unix epoch (naive datetimes are taken as UTC)."""
    if isinstance(value, datetime.timedelta):
        return value.total_seconds() * 1000.0
    if not isinstance(value, datetime.datetime):
        value = datetime.datetime(value.year, value.month, value.day)
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.UTC)
    return value.timestamp() * 1000.0


def _unit(unit: str | None) -> str | None:
    """Lower-case and check ``unit``: one of ``in``, ``cm``, ``mm``, ``px``, or None."""
    if unit is None:
        return None
    normalized = str(unit).strip().lower()
    if normalized not in (*INCHES_PER_UNIT, "px"):
        units = ["in", "cm", "mm", "px"]
        message = (
            f"unsupported unit {unit!r}; use one of 'in', 'cm', 'mm', 'px'"
            f"{did_you_mean(normalized, units)}"
        )
        raise ExportError(message)
    return normalized


def _given_size(
    w: float | None, h: float | None, unit: str | None
) -> tuple[float, float, str] | None:
    """``(w, h, unit)`` when both sides are given (a missing unit is inches), else None."""
    if w is None and h is None:
        return None
    if w is None or h is None:
        message = f"give both 'w' and 'h', or neither; got w={w}, h={h}"
        raise ExportError(message)
    w, h = float(w), float(h)
    if not (math.isfinite(w) and math.isfinite(h) and w > 0 and h > 0):
        message = f"'w' and 'h' must be positive numbers, got w={w}, h={h}"
        raise ExportError(message)
    if unit is None:
        if max(w, h) >= MAX_UNITLESS_SIZE:
            message = (
                "The image size was interpreted as inches, but it seems unusually large. "
                "Please specify the size unit explicitly (px, cm, mm, in)."
            )
            raise ExportError(message)
        unit = "in"
    return w, h, unit


def _raster_options(
    w: float | None,
    h: float | None,
    unit: str | None,
    dpi: float | None,
    scale: float | None,
) -> tuple[tuple[float, float] | None, float, float]:
    """Layout size override, pixel scale and resolution of a PNG / PDF, as lets-plot.

    - ``w`` and ``h`` in px: that many pixels times ``scale`` (default 1); ``dpi`` is
      metadata only.
    - ``w`` and ``h`` in in / cm / mm (or no unit: inches): laid out at 96 px per inch,
      rendered at ``dpi`` (300 by default) times ``scale`` (default 1).
    - Otherwise the plot's own size times ``dpi / 96`` (when ``dpi`` is given, or 300
      for a physical ``unit``) times ``scale`` (2 by default, 1 once ``dpi`` or ``unit``
      is given).
    """
    unit = _unit(unit)
    if dpi is not None and not (math.isfinite(float(dpi)) and float(dpi) > 0):
        message = f"'dpi' must be a positive number, got {dpi}"
        raise ExportError(message)
    if scale is not None and not (math.isfinite(float(scale)) and float(scale) > 0):
        message = f"'scale' must be a positive number, got {scale}"
        raise ExportError(message)
    given = _given_size(w, h, unit)
    if given is not None:
        w, h, unit = given
        factor = 1.0 if scale is None else float(scale)
        if unit == "px":
            return (w, h), factor, SCREEN_DPI if dpi is None else float(dpi)
        inches = INCHES_PER_UNIT[unit]
        resolution = PRINT_DPI if dpi is None else float(dpi)
        size = (w * inches * SCREEN_DPI, h * inches * SCREEN_DPI)
        return size, factor * resolution / SCREEN_DPI, resolution
    resolution = float(dpi) if dpi is not None else PRINT_DPI if unit in INCHES_PER_UNIT else None
    if scale is None:
        scale = DEFAULT_PNG_SCALE if dpi is None and unit is None else 1.0
    density = 1.0 if resolution is None else resolution / SCREEN_DPI
    return None, density * float(scale), SCREEN_DPI if resolution is None else resolution


def _svg_size(svg: str, w: float, h: float, unit: str) -> str:
    """Give the root ``<svg>`` a physical ``width`` / ``height`` (its viewBox keeps pixels)."""
    start = svg.index("<svg")
    end = svg.index(">", start)
    root = svg[start:end]
    for name, value in (("width", w), ("height", h)):
        prefix = f' {name}="'
        position = root.index(prefix) + len(prefix)
        close = root.index('"', position)
        root = root[:position] + f"{value}{unit}" + root[close:]
    return svg[:start] + root + svg[end:]


def _write(target: Target, content: bytes | str) -> str | None:
    if isinstance(target, str | os.PathLike):
        path = os.path.abspath(target)
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        if isinstance(content, bytes):
            with open(path, "wb") as binary_file:
                binary_file.write(content)
        else:
            with open(path, "w", encoding="utf-8") as text_file:
                text_file.write(content)
        return path
    target.write(content if isinstance(content, bytes) else content.encode())
    return None


def export_svg(
    plot: PlotSpec | SupPlotsSpec,
    path: Target | None = None,
    w: Number | None = None,
    h: Number | None = None,
    unit: str | None = None,
    metadata: bool = True,
) -> str | None:
    """See ``PlotSpec.to_svg``.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot or grid of plots.
    path : str or file-like, optional
        Where to write: a file path or a binary file-like object.
    w : float, optional
        Width.
    h : float, optional
        Height.
    unit : str, optional
        Unit of ``w`` and ``h``: ``"in"``, ``"cm"``, ``"mm"`` or ``"px"``.
    metadata : bool, default True
        Record ``ggrust vX.Y.Z`` in the file's metadata (never drawn).
    """
    given = _given_size(w, h, _unit(unit))
    if given is None or given[2] == "px":
        size = None if given is None else given[:2]
        svg = render_bytes(plot, "svg", size=size, metadata=metadata).decode()
    else:
        w, h, unit = given
        inches = INCHES_PER_UNIT[unit]
        svg = render_bytes(
            plot,
            "svg",
            size=(w * inches * SCREEN_DPI, h * inches * SCREEN_DPI),
            metadata=metadata,
        ).decode()
        svg = _svg_size(svg, w, h, unit)
    return svg if path is None else _write(path, svg)


def export_png(
    plot: PlotSpec | SupPlotsSpec,
    path: Target,
    scale: Number | None = None,
    w: Number | None = None,
    h: Number | None = None,
    unit: str | None = None,
    dpi: Number | None = None,
    metadata: bool = True,
) -> str | None:
    """See ``PlotSpec.to_png``.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot or grid of plots.
    path : str or file-like
        Where to write: a file path or a binary file-like object.
    scale : float, optional
        Multiplier of the pixel size.
    w : float, optional
        Width.
    h : float, optional
        Height.
    unit : str, optional
        Unit of ``w`` and ``h``: ``"in"``, ``"cm"``, ``"mm"`` or ``"px"``.
    dpi : float, optional
        Resolution in dots per inch.
    metadata : bool, default True
        Record ``ggrust vX.Y.Z`` in the file's metadata (never drawn).
    """
    size, pixel_scale, resolution = _raster_options(w, h, unit, dpi, scale)
    png = render_bytes(plot, "png", scale=pixel_scale, size=size, dpi=resolution, metadata=metadata)
    return _write(path, png)


def export_raster(
    plot: PlotSpec | SupPlotsSpec,
    path: Target,
    output: Literal["jpeg", "tiff"],
    scale: Number | None = None,
    w: Number | None = None,
    h: Number | None = None,
    unit: str | None = None,
    dpi: Number | None = None,
    quality: int | None = None,
    metadata: bool = True,
) -> str | None:
    """Write a JPEG or TIFF, sized exactly as ``PlotSpec.to_png`` sizes a PNG.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot or grid of plots.
    path : str or file-like
        Where to write: a file path or a binary file-like object.
    output : {"jpeg", "tiff"}
        The format.
    scale : float, optional
        Multiplier of the pixel size.
    w : float, optional
        Width.
    h : float, optional
        Height.
    unit : str, optional
        Unit of ``w`` and ``h``: ``"in"``, ``"cm"``, ``"mm"`` or ``"px"``.
    dpi : float, optional
        Resolution in dots per inch.
    quality : int, optional
        JPEG only: quality from 1 to 100; 75 (R's ``jpeg()`` default) when None.
    metadata : bool, default True
        Record ``ggrust vX.Y.Z`` in the file's metadata (never drawn).

    Raises
    ------
    ExportError
        If ``quality`` is not an integer from 1 to 100, or is given for a TIFF.
    """
    if quality is not None:
        if output != "jpeg":
            message = f"'quality' applies to JPEG only, not {output.upper()}; remove it"
            raise ExportError(message)
        if isinstance(quality, bool) or not isinstance(quality, numbers.Integral):
            message = f"'quality' must be an integer from 1 to 100, got {quality!r}"
            raise ExportError(message)
        quality = int(quality)
        if not 1 <= quality <= 100:
            message = f"'quality' must be an integer from 1 to 100, got {quality!r}"
            raise ExportError(message)
    size, pixel_scale, resolution = _raster_options(w, h, unit, dpi, scale)
    image = render_bytes(
        plot,
        output,
        scale=pixel_scale,
        size=size,
        dpi=resolution,
        quality=quality,
        metadata=metadata,
    )
    return _write(path, image)


def export_pdf(
    plot: PlotSpec | SupPlotsSpec,
    path: Target,
    scale: Number | None = None,
    w: Number | None = None,
    h: Number | None = None,
    unit: str | None = None,
    dpi: Number | None = None,
    metadata: bool = True,
) -> str | None:
    """See ``PlotSpec.to_pdf``.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot or grid of plots.
    path : str or file-like
        Where to write: a file path or a binary file-like object.
    scale : float, optional
        Multiplier of the pixel size.
    w : float, optional
        Width.
    h : float, optional
        Height.
    unit : str, optional
        Unit of ``w`` and ``h``: ``"in"``, ``"cm"``, ``"mm"`` or ``"px"``.
    dpi : float, optional
        Resolution in dots per inch.
    metadata : bool, default True
        Record ``ggrust vX.Y.Z`` in the file's metadata (never drawn).
    """
    size, pixel_scale, resolution = _raster_options(w, h, unit, dpi, scale)
    pdf = render_bytes(plot, "pdf", scale=pixel_scale, size=size, dpi=resolution, metadata=metadata)
    return _write(path, pdf)


def export_html(
    plot: PlotSpec | SupPlotsSpec,
    path: Target | None = None,
    iframe: bool | None = None,
    metadata: bool = True,
) -> str | None:
    """See ``PlotSpec.to_html``.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot or grid of plots.
    path : str or file-like, optional
        Where to write: a file path or a binary file-like object.
    iframe : bool, optional
        Return an ``<iframe srcdoc>`` sized to the plot instead of a page.
    metadata : bool, default True
        Record ``ggrust vX.Y.Z`` in the file's metadata (never drawn).
    """
    output = "html_iframe" if iframe else "html_page"
    if is_animated(plot):
        from ggrust.animation import animate

        return animate(cast("PlotSpec", plot)).to_html(path, iframe=iframe, metadata=metadata)
    page = render_bytes(plot, output, metadata=metadata).decode()
    return page if path is None else _write(path, page)


def render_notebook_html(plot: PlotSpec | SupPlotsSpec) -> str:
    """HTML for Jupyter's ``_repr_html_``, in the mode set by ``ggrust.display``.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot or grid of plots.
    """
    from ggrust._display import current_display

    mode = current_display()
    if mode == "html" or is_animated(plot):
        return render_interactive_html(plot)
    if mode == "svg":
        return render_bytes(plot, "svg").decode()
    if mode == "png":
        import base64

        encoded = base64.b64encode(render_bytes(plot, "png")).decode()
        return f'<img src="data:image/png;base64,{encoded}">'
    return render_interactive_html(plot)


def render_interactive_html(plot: PlotSpec | SupPlotsSpec) -> str:
    """Return the interactive notebook HTML (tooltips, zoom/pan), whatever the display mode.

    Animated plots get the animation player.

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot or grid of plots.
    """
    if is_animated(plot):
        from ggrust.animation import animate

        return animate(cast("PlotSpec", plot))._repr_html_()
    return render_bytes(plot, "html").decode()


def show(plot: PlotSpec | SupPlotsSpec) -> None:
    """Show a plot: inline in a running IPython/Jupyter session, else in the browser.

    lets_plot prints the spec dict outside IPython; ggrust opens the interactive
    HTML page in the default browser instead (as lets_plot's ``setup_show_ext``).

    Parameters
    ----------
    plot : PlotSpec or SupPlotsSpec
        The plot or grid of plots.
    """
    try:
        from IPython import get_ipython
        from IPython.display import display
    except ImportError:
        get_ipython = None
    if get_ipython is not None and get_ipython() is not None:
        display(plot)
        return
    import tempfile
    import webbrowser

    with tempfile.NamedTemporaryFile(
        "w", suffix=".html", prefix="ggrust-", delete=False, encoding="utf-8"
    ) as page:
        page.write(cast(str, export_html(plot, None, False)))
    webbrowser.open(f"file://{page.name}")
