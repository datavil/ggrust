"""The console's names, described for the Variables tab and for completion in the app.

The kernel calls ``user_names`` after every block: the names the user made or
rebound (not those of ``from ggrust import *`` and the datasets, unless rebound),
each described by ``describe`` as a small JSON-safe dict: its kind (frame, plot,
module, function, class or value), type, a one-line summary (a frame's shape, a
plot's geoms, a short ``repr``) and what the app needs to complete it (the type's
module and name, whether it is callable). Describing never runs a frame's query or
a long ``repr``: summaries are bounded. This module has no UI and sends nothing.
"""

from __future__ import annotations

import inspect
import reprlib
import types
from typing import Literal, TypedDict

Kind = Literal["frame", "plot", "module", "function", "class", "value"]
MAX_NAMES = 500  # names sent to the app at most (the newest kept)
_SUMMARY_LENGTH = 80  # characters of a value's summary


class Variable(TypedDict):
    """One name of the console, as the Variables tab and completion see it.

    Keys
    ----
    name : str
        The name.
    kind : {"frame", "plot", "module", "function", "class", "value"}
        What it is.
    type : str
        Its type's name, such as ``DataFrame``.
    summary : str
        One line: a frame's shape, a plot's geoms, a module's name or a short repr.
    callable : bool
        Whether calling it makes sense (completion adds ``(``).
    type_module, type_name : str
        Where its type lives (``polars.dataframe.frame``, ``DataFrame``), so the app
        can complete its attributes from the type when it has that module loaded.
    module : str or None
        For a module, its name (``polars``).
    plot : int or None
        For a plot, its index in the kernel's plot history when it is there.
    """

    name: str
    kind: Kind
    type: str
    summary: str
    callable: bool
    type_module: str
    type_name: str
    module: str | None
    plot: int | None


_REPR = reprlib.Repr()  # keyword arguments need Python 3.12
_REPR.maxstring = _REPR.maxother = _SUMMARY_LENGTH
_REPR.maxlevel = 2


def user_names(namespace: dict[str, object], baseline: dict[str, object]) -> list[str]:
    """Return the names the user made or rebound, in the order they were made.

    Parameters
    ----------
    namespace : dict of str to object
        The console's namespace.
    baseline : dict of str to object
        The names the console started with (``from ggrust import *``, the datasets,
        the workspace commands); a name bound to the same object is not the user's.

    Returns
    -------
    list of str
        At most ``MAX_NAMES`` names (the newest), none starting with ``_``.
    """
    names = [
        name
        for name, value in namespace.items()
        if not name.startswith("_") and (name not in baseline or baseline[name] is not value)
    ]
    return names[-MAX_NAMES:]


def describe(name: str, value: object, plots: list[object | None]) -> Variable:
    """Describe one name of the console.

    Parameters
    ----------
    name : str
        The name.
    value : object
        What it is bound to.
    plots : list of object or None
        The kernel's plot history, to find a plot's index in it.

    Returns
    -------
    Variable
        The description; never raises (a description that fails says so).
    """
    try:
        return _describe(name, value, plots)
    except Exception as error:  # odd objects: a raising __class__, __module__, metaclass
        return {
            "name": name,
            "kind": "value",
            "type": "?",
            "summary": f"<cannot describe: {type(error).__name__}>",
            "callable": False,
            "type_module": "",
            "type_name": "",
            "module": None,
            "plot": None,
        }


def _describe(name: str, value: object, plots: list[object | None]) -> Variable:
    kind: Kind
    module: str | None = None
    plot: int | None = None
    if isinstance(value, types.ModuleType):
        kind, module, summary = "module", value.__name__, f"module {value.__name__}"
    elif _is_frame(value):
        kind, summary = "frame", _frame_summary(value)
    elif _is_plot(value):
        kind, summary = "plot", _plot_summary(value)
        plot = next(
            (index for index in range(len(plots) - 1, -1, -1) if plots[index] is value), None
        )
    elif inspect.isclass(value):
        kind, summary = "class", f"class {value.__qualname__}"
    elif callable(value):
        kind, summary = "function", _signature(name, value)
    elif isinstance(value, set | frozenset):  # reprlib sorts a whole set: too slow
        kind, summary = "value", f"{type(value).__name__} of {len(value):,} items"
    else:
        kind, summary = "value", _short_repr(value)
    value_type = type(value)
    return {
        "name": name,
        "kind": kind,
        "type": value_type.__name__,
        "summary": summary,
        "callable": kind in ("function", "class"),
        "type_module": str(getattr(value_type, "__module__", "") or ""),
        "type_name": str(getattr(value_type, "__qualname__", value_type.__name__)),
        "module": module,
        "plot": plot,
    }


def _is_frame(value: object) -> bool:
    """Whether ``value`` is a polars DataFrame, LazyFrame or Series, or a pandas one."""
    module = str(type(value).__module__)
    return module.startswith(("polars.", "pandas.")) and type(value).__name__ in (
        "DataFrame",
        "LazyFrame",
        "Series",
    )


def _frame_summary(value: object) -> str:
    """Return a frame's shape (``234 x 11``), a Series' length, or ``lazy`` (nothing is run)."""
    kind = type(value).__name__
    try:
        if kind == "LazyFrame":
            return "lazy (its query has not run)"
        shape = value.shape  # ty: ignore[unresolved-attribute]
        if kind == "Series":
            return f"{shape[0]:,} values"
        return f"{shape[0]:,} rows x {shape[1]:,} columns"
    except Exception as error:  # a broken frame still lists
        return f"<{type(error).__name__}>"


def _is_plot(value: object) -> bool:
    """Whether ``value`` is a ggrust plot or grid of plots."""
    from ggrust.plot.core import PlotSpec
    from ggrust.plot.subplots import SupPlotsSpec

    return isinstance(value, PlotSpec | SupPlotsSpec)


def _plot_summary(value: object) -> str:
    """``ggplot: point, smooth`` for a plot; ``grid of 2 plots`` for a grid."""
    try:
        figures = getattr(value, "_SupPlotsSpec__figures", None)
        if figures is not None:
            return f"grid of {len(figures)} plots"
        layers = getattr(value, "_PlotSpec__layers", [])
        geoms = [str(layer.props().get("geom", layer.kind)) for layer in layers]
        return "ggplot: " + (", ".join(geoms) if geoms else "no layers")
    except Exception as error:
        return f"<{type(error).__name__}>"


def _signature(name: str, value: object) -> str:
    """``name(a, b=1)``, or ``name(...)`` when there is no signature."""
    try:
        text = f"{name}{inspect.signature(value)}"  # ty: ignore[invalid-argument-type]
    except Exception:  # no signature, or a raising ``__signature__``
        text = f"{name}(...)"
    return _clip(text)


def _short_repr(value: object) -> str:
    """Return a bounded ``repr`` (``reprlib``); a repr that raises says so."""
    try:
        text = _REPR.repr(value)
    except Exception as error:
        text = f"<repr failed: {type(error).__name__}>"
    return _clip(" ".join(text.split()))


def _clip(text: str) -> str:
    return text if len(text) <= _SUMMARY_LENGTH else text[: _SUMMARY_LENGTH - 1] + "…"
