"""The workspace's kernel: runs code in its own namespace and renders plots.

Started by the app as ``python -m ggrust._workspace.worker <fd>`` with one end of a
socket pair. It answers one request at a time. Every request may carry the pane's
``width`` and ``height`` (device pixels), the plot ``style`` and the ``current``
plot (the one on screen), which the kernel remembers.

- ``run`` (``code``): runs a block; streams ``stream`` messages (stdout/stderr
  text), sends a ``plot`` message with PNG bytes for every plot value of a
  top-level expression, then ``done`` (``repr`` of the last value, ``error``
  traceback text or None, ``seconds``).
- ``help`` (``name``): looks a dotted name up (nothing is called), sends ``help``
  (``title``, ``text``) and ``done``.
- ``render`` (``plot``): re-renders a plot it holds, answered by ``plot``, or by
  ``render_error`` (``plot``, ``error``).

The console's commands (``show``, ``help``, ``last``, ``save``, ``style``,
``clear``) send ``table``, ``help``, ``style`` and ``clear`` messages to the app.
SIGINT interrupts running code (``KeyboardInterrupt``), never a message being
sent. This module does not know the UI.
"""

from __future__ import annotations

import ast
import builtins
import io
import os
import signal
import socket
import sys
import threading
import time
import traceback
import warnings
from typing import TYPE_CHECKING, Literal

from ggrust._pane_repl import dedent_block
from ggrust._workspace import protocol
from ggrust._workspace.errors import WorkspaceError

if TYPE_CHECKING:
    import polars as pl

    from ggrust.plot.core import PlotSpec
    from ggrust.plot.subplots import SupPlotsSpec

    Plot = PlotSpec | SupPlotsSpec

SCALE = 2.0  # device pixels per layout pixel, as in the current pane
MAX_TABLE_ROWS = 10_000  # rows of a frame sent to the Data tab
STYLES = ("dark", "light", "none")
_SHOW = "__ggrust_show__"


class _Worker:
    """The kernel's state: the connection, the user namespace and the plots it made."""

    def __init__(self, connection: socket.socket) -> None:
        self.connection = connection
        self.namespace: dict[str, object] = {"__name__": "__main__"}
        self.plots: list[Plot | None] = []
        self.last: object = None
        self.size = (800, 600)
        self.style: Literal["dark", "light", "none"] = "dark"
        self.current: int | None = None
        self.running = False  # SIGINT interrupts only while user code runs
        self.sent_plot: int | None = None  # the plot the last render sent

    def interrupt(self, number: int, frame: object) -> None:
        """SIGINT handler: interrupt user code; ignore an interrupt while idle."""
        if self.running:
            raise KeyboardInterrupt

    def send(self, header: protocol.Header, payload: bytes = b"") -> None:
        """Send one message with SIGINT blocked, so an interrupt cannot cut it in half."""
        data = protocol.encode(header, payload)
        old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
        try:
            self.connection.sendall(data)
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, old)

    def render(self, index: int) -> None:
        """Render plot ``index`` at the pane's size in its style and send it."""
        from ggrust._viewer import styled

        plot = self.plots[index]
        if plot is None:
            raise WorkspaceError(f"plot {index} was cleared")
        width, height = self.size
        start = time.perf_counter()
        buffer = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            styled(plot, self.style).to_png(
                buffer, w=width / SCALE, h=height / SCALE, unit="px", scale=SCALE
            )
        header: protocol.Header = {
            "kind": "plot",
            "plot": index,
            "width": width,
            "height": height,
            "style": self.style,
            "render_seconds": time.perf_counter() - start,
        }
        self.send(header, buffer.getvalue())
        self.sent_plot = index

    def show_value(self, value: object) -> None:
        """Record the value of a top-level expression; send it to the pane when a plot."""
        self.last = value  # a later None hides an earlier value, as in the REPL
        if _is_plot(value):
            self.add_plot(value)  # ty: ignore[invalid-argument-type]

    def add_plot(self, plot: Plot) -> None:
        """Keep ``plot``, render it and send it to the pane."""
        index = len(self.plots)
        self.plots.append(plot)
        try:
            self.render(index)
        except BaseException:
            if self.sent_plot != index:  # an interrupt after the send keeps it
                self.plots.pop()  # a plot that never reached the app
            raise

    def run(self, code: str) -> None:
        """Run a block and answer with ``done``."""
        self.last = None
        error: str | None = None
        start = time.perf_counter()
        stdout, stderr = sys.stdout, sys.stderr
        sys.stdout = _Stream(self, "stdout")
        sys.stderr = _Stream(self, "stderr")
        try:
            self.running = True  # from here on, so Ctrl-C while parsing counts too
            source = dedent_block(code)
            module = _show_every_expression(ast.parse(source, "<console>", "exec"))
            exec(compile(module, "<console>", "exec"), self.namespace)
        except BaseException as caught:  # the user's error, KeyboardInterrupt included
            if isinstance(caught, SystemExit):
                error = f"SystemExit: {caught.code}"
            else:
                error = _traceback(caught)
        finally:
            self.running = False
            for stream in (sys.stdout, sys.stderr):
                stream.flush()
            sys.stdout, sys.stderr = stdout, stderr
        shown: str | None = None
        if self.last is not None and not _is_plot(self.last):
            try:
                shown = repr(self.last)
            except BaseException as caught:  # a repr that raises, even KeyboardInterrupt
                shown = f"<repr failed: {type(caught).__name__}: {caught}>"
        self.send(
            {
                "kind": "done",
                "repr": shown,
                "error": error,
                "seconds": time.perf_counter() - start,
            }
        )

    def help_by_name(self, name: str) -> None:
        """Send the help page of a dotted name in the namespace, then ``done``."""
        from ggrust._pane_pages import help_text
        from ggrust._pane_repl import _Completer

        error = None
        try:
            target = _Completer(self.namespace, lambda: "").lookup(name)
        except Exception:  # a lookup must never take the kernel down
            target = None
        if target is None:
            error = f"NameError: no name {name!r} in the console"
        else:
            try:  # the object's own ``__doc__`` or signature may raise
                title, text = help_text(target)
            except Exception as caught:
                error = _traceback(caught)
            else:
                self.send({"kind": "help", "title": title, "text": text})
        self.send({"kind": "done", "repr": None, "error": error, "seconds": 0.0, "quiet": True})

    def serve(self) -> None:
        """Answer requests until the app closes the connection."""
        signal.signal(signal.SIGINT, self.interrupt)
        self.namespace[_SHOW] = self.show_value
        exec("from ggrust import *\nfrom ggrust.data import *", self.namespace)
        self.namespace.update(Commands(self).names())
        self.send({"kind": "ready", "pid": os.getpid()})
        while True:
            try:
                header, _ = protocol.receive(self.connection)
            except (EOFError, OSError, protocol.ProtocolError):
                return
            try:
                self.handle(header)
            except Exception as caught:  # a kernel bug costs one request, not the namespace
                self.send({"kind": "done", "repr": None, "error": _traceback(caught)})

    def handle(self, header: protocol.Header) -> None:
        """Run one request."""
        kind = header.get("kind")
        width, height = header.get("width"), header.get("height")
        if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
            self.size = (width, height)
        style = header.get("style")
        if style in STYLES:
            self.style = style  # ty: ignore[invalid-assignment]
        current = header.get("current")
        self.current = current if isinstance(current, int) else None
        if kind == "run":
            self.run(str(header.get("code", "")))
        elif kind == "help":
            self.help_by_name(str(header.get("name", "")))
        elif kind == "render":
            index = header.get("plot")
            if isinstance(index, int) and 0 <= index < len(self.plots):
                try:
                    self.render(index)
                except Exception as caught:
                    self.send({"kind": "render_error", "plot": index, "error": _traceback(caught)})
        else:
            self.send({"kind": "done", "repr": None, "error": f"unknown request {kind!r}"})


class Commands:
    """The console's workspace commands, bound to the kernel.

    The console gets each method as a bare name (``show``, ``help``, ``last``,
    ``save``, ``style``, ``clear``) and all of them as ``pane``.

    Parameters
    ----------
    worker : _Worker
        The kernel the commands talk through.

    Examples
    --------
    >>> show(mpg)                 # the data as a table in the Data tab
    >>> help(geom_point)          # the docstring, formatted, in the Help tab
    >>> last() + theme_bw()       # the plot on screen, to build on
    >>> save("plot.png")          # save it at the pane's size
    >>> style("light")            # restyle plots without a flavor
    >>> clear()                   # empty the plot history
    """

    def __init__(self, worker: _Worker) -> None:
        self._worker = worker

    def __repr__(self) -> str:
        return "\n".join(
            [
                "pane: the workspace's commands",
                "  show(mpg)            a data frame in the Data tab (a plot in Plots)",
                "  help(geom_point)     a docstring, formatted, in the Help tab",
                "  last()               the plot on screen",
                "  save('plot.png')     save it at the pane's size",
                "  style('light')       'dark', 'light' or 'none'",
                "  clear()              empty the plot history",
            ]
        )

    def names(self) -> dict[str, object]:
        """Return the bare names the console gets, and ``pane``.

        Returns
        -------
        dict of str to object
            ``show``, ``help``, ``last``, ``save``, ``style``, ``clear`` and ``pane``.
        """
        return {
            "show": self.show,
            "help": _Help(self),
            "last": self.last,
            "save": self.save,
            "style": self.style,
            "clear": self.clear,
            "pane": self,
        }

    def show(self, data: object, name: str | None = None) -> None:
        """Show a plot in the Plots tab, or a data frame as a table in the Data tab.

        Parameters
        ----------
        data : PlotSpec, SupPlotsSpec, polars.DataFrame, polars.LazyFrame or pandas.DataFrame
            What to show. Frames send their first 10,000 rows (a LazyFrame collects
            only those); the table says how many rows there are in all.
        name : str or None, default=None
            The table's title; the variable's name when None.

        Raises
        ------
        TypeError
            When ``data`` is neither a plot nor a data frame.
        """
        if _is_plot(data):
            self._worker.add_plot(data)  # ty: ignore[invalid-argument-type]
            return
        frame, total, nulls_of_all = _table(data)
        payload = io.BytesIO()
        frame.write_ipc(payload)
        title = name or _variable_name(self._worker.namespace, data) or "data"
        nulls = [int(count) for count in nulls_of_all]
        header: protocol.Header = {"kind": "table", "title": title, "rows": total, "nulls": nulls}
        self._worker.send(header, payload.getvalue())

    def help(self, target: object) -> None:
        """Show ``target``'s signature and docstring in the Help tab.

        Parameters
        ----------
        target : object
            A function, class or other object, such as ``geom_point``.
        """
        from ggrust._pane_pages import help_text

        title, text = help_text(target)
        self._worker.send({"kind": "help", "title": title, "text": text})

    def last(self) -> PlotSpec | SupPlotsSpec:
        """Return the plot on screen, to build on: ``last() + theme_bw()``.

        Returns
        -------
        PlotSpec or SupPlotsSpec
            The plot as you made it.

        Raises
        ------
        WorkspaceError
            When no plot of this kernel is on screen (none yet, or one made before
            a restart).
        """
        index = self._worker.current
        plots = self._worker.plots
        plot = plots[index] if index is not None and 0 <= index < len(plots) else None
        if plot is None:
            raise WorkspaceError(
                "no plot of this console is on screen; make one, or pick one with F2/F3 "
                "(plots made before a kernel restart cannot be taken back)"
            )
        return plot

    def save(
        self, filename: str | os.PathLike[str], w: float | None = None, h: float | None = None
    ) -> str:
        """Save the plot on screen to ``filename`` at the pane's size (or ``w`` x ``h``).

        The plot is saved as you made it, without the pane's high-contrast look.

        Parameters
        ----------
        filename : str or PathLike
            Where to save; the extension picks the format, as in ``ggsave``.
        w, h : float or None, default=None
            Size in pixels; the pane's plot area when None.

        Returns
        -------
        str
            The path written.

        Raises
        ------
        WorkspaceError
            When no plot of this console is on screen.
        """
        from ggrust import ggsave

        plot = self.last()
        width, height = self._worker.size
        path = ggsave(
            plot, filename, w=w or round(width / SCALE), h=h or round(height / SCALE), unit="px"
        )
        print(f"saved {path}")
        return path

    def style(self, name: Literal["dark", "light", "none"]) -> None:
        """Set how plots that have no flavor of their own look (F6 cycles them).

        Parameters
        ----------
        name : {"dark", "light", "none"}
            High contrast for a dark or light terminal, or plots as they are.

        Raises
        ------
        ValueError
            When the name is not one of these.
        """
        if name not in STYLES:
            raise ValueError(f"style must be one of {', '.join(map(repr, STYLES))}, got {name!r}")
        self._worker.style = name
        self._worker.send({"kind": "style", "style": name})

    def clear(self) -> None:
        """Empty the plot history (the plots are freed in the kernel too)."""
        self._worker.plots = [None] * len(self._worker.plots)  # numbers stay valid
        self._worker.send({"kind": "clear"})


class _Help:
    """``help`` in the console: help pages in the Help tab; ``help()`` is Python's."""

    def __init__(self, commands: Commands) -> None:
        self.commands = commands

    def __repr__(self) -> str:
        return "Type help(object) for its help in the Help tab (or F1 on a name)."

    def __call__(self, target: object = None, /) -> None:
        """Show ``target``'s help in the Help tab.

        Parameters
        ----------
        target : object, default=None
            What to explain; None explains how to get help (the console cannot run
            Python's interactive help, which reads from stdin).
        """
        if target is None:
            print(repr(self))
            return
        self.commands.help(target)


def _is_plot(value: object) -> bool:
    """Whether ``value`` is a plot or a grid of plots."""
    from ggrust.plot.core import PlotSpec
    from ggrust.plot.subplots import SupPlotsSpec

    return isinstance(value, PlotSpec | SupPlotsSpec)


def _variable_name(namespace: dict[str, object], value: object) -> str | None:
    """Return the name ``value`` has in the console's namespace, if any."""
    for name, candidate in namespace.items():
        if candidate is value and not name.startswith("_"):
            return name
    return None


def _table(data: object) -> tuple[pl.DataFrame, int, list[int]]:
    """Return the rows to show, the row count and each column's null count.

    Null counts are over the whole frame, except for a LazyFrame (its shown rows).

    Raises
    ------
    TypeError
        When ``data`` is no data frame.
    """
    import polars as pl

    if isinstance(data, pl.LazyFrame):  # one run of the query gives the rows and the count
        names = set(data.collect_schema().names())
        count = "__ggrust_rows"
        while count in names:
            count += "_"
        head = data.with_columns(pl.len().alias(count)).head(MAX_TABLE_ROWS).collect()
        total = int(head.get_column(count)[0]) if head.height else 0
        frame = head.drop(count)
        return frame, total, list(frame.null_count().row(0))
    if isinstance(data, pl.DataFrame):
        whole = data
    elif type(data).__module__.startswith("pandas"):
        converted = pl.from_pandas(data)
        whole = converted if isinstance(converted, pl.DataFrame) else converted.to_frame()
    else:
        raise TypeError(
            "show takes a plot or a data frame (polars DataFrame or LazyFrame, or "
            f"pandas DataFrame), got {type(data).__name__}"
        )
    nulls = list(whole.null_count().row(0)) if whole.width else []
    return whole.head(MAX_TABLE_ROWS), whole.height, nulls


class _Stream(io.TextIOBase):
    """A text stream that sends complete lines to the app as ``stream`` messages.

    A partial line waits for its newline, ``flush`` or the end of the run.
    """

    def __init__(self, worker: _Worker, name: str) -> None:
        self.worker = worker
        self.name = name
        self.pending = ""

    def write(self, text: str) -> int:
        self.pending += text
        if "\n" in self.pending:
            lines, self.pending = self.pending.rsplit("\n", 1)
            self.worker.send({"kind": "stream", "name": self.name, "text": lines + "\n"})
        return len(text)

    def flush(self) -> None:
        if self.pending:
            text, self.pending = self.pending, ""
            self.worker.send({"kind": "stream", "name": self.name, "text": text})

    def writable(self) -> bool:
        return True


def _show_every_expression(module: ast.Module) -> ast.Module:
    """Wrap each top-level expression as ``__ggrust_show__(x)``, keeping line numbers."""
    body: list[ast.stmt] = []
    for statement in module.body:
        if isinstance(statement, ast.Expr):
            call = ast.Call(ast.Name(_SHOW, ast.Load()), [statement.value], [])
            statement = ast.copy_location(ast.Expr(ast.copy_location(call, statement)), statement)
        body.append(statement)
    return ast.fix_missing_locations(ast.Module(body, module.type_ignores))


def _traceback(error: BaseException) -> str:
    """Format ``error`` without the kernel's own frames."""
    frames = traceback.extract_tb(error.__traceback__)
    user = [frame for frame in frames if frame.filename == "<console>"]
    lines = ["Traceback (most recent call last):\n", *traceback.format_list(user)] if user else []
    return "".join(lines + traceback.format_exception_only(error)).rstrip()


def main() -> None:
    """Serve the app on the socket whose file descriptor is the first argument."""
    connection = socket.socket(fileno=int(sys.argv[1]))
    threading.Thread(target=_exit_with_parent, args=(os.getppid(),), daemon=True).start()
    builtins.input = _no_input  # ty: ignore[invalid-assignment]
    _Worker(connection).serve()


def _no_input(prompt: object = "") -> str:
    """``input()`` in the console: there is no stdin to read from."""
    raise WorkspaceError("input() cannot read in the workspace console (it has no stdin)")


def _exit_with_parent(parent: int) -> None:
    """Exit when the app is gone (killed, window closed), even while user code runs."""
    while os.getppid() == parent:
        time.sleep(0.5)
    os._exit(0)


if __name__ == "__main__":
    main()
