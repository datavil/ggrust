"""The workspace app: a console on the left, Plots, Data, Help and Variables tabs on the right.

The console is an output log over a code editor (``editor.CodeEditor``); code runs
in a separate kernel process (``kernel.Kernel`` running ``worker``), so a hang or
crash never takes the app down: Ctrl-C interrupts, F5 restarts, and a kernel that
dies is restarted (three failed starts in a row stop that). The Plots tab shows
the current plot through Kitty graphics, rendered by the kernel at the tab's pixel
size and again whenever it changes size; the app keeps the PNGs of the last
``KEPT_PNGS`` plots seen and asks the kernel for the others again. ``show(frame)``
fills the Data tab (whose keys write quick plots into the console), ``help(x)`` and
F1 the Help tab; the Variables tab lists the kernel's names after every block, and
completion sees them. With a data folder, the input history and the plot list
(PNGs, plus pickled specs so a new kernel can re-render them) survive a restart
(``session.SessionStore``). ``ggrust run script.py [--watch]`` runs a script in the
console, again on every save. This module does not run user code itself.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import os
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal

from rich.rule import Rule
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text
from textual import on
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Input, RichLog, Static, TabbedContent, TabPane

from ggrust._pane_repl import _call_at_end, _duration
from ggrust._workspace import protocol
from ggrust._workspace.completion import KernelName, code_before, kernel_namespace, lookup, word_at
from ggrust._workspace.editor import CodeEditor, CompletionMenu, HistorySearch
from ggrust._workspace.errors import KernelStartError, QuickPlotError, ScriptError
from ggrust._workspace.kernel import Exit, Kernel
from ggrust._workspace.quick_plots import quick_plot_code
from ggrust._workspace.session import SessionStore, StoredPlot, data_folder
from ggrust._workspace.terminal import Style, TerminalInfo, cell_size, probe
from ggrust._workspace.variables import Variable
from ggrust._workspace.views import DataView, HelpView, PlotView, VariablesView

KEPT_PNGS = 12  # plots whose PNG the app keeps in memory
STARTS_BEFORE_GIVING_UP = 3  # kernel starts in a row that die before ``ready``
_RESIZE_PAUSE = 0.12  # seconds without resize events before re-rendering
_WATCH_EVERY = 0.25  # seconds between looks at a watched script
_STYLES: tuple[Style, ...] = ("dark", "light", "none")
Tab = Literal["plots-tab", "data-tab", "help-tab", "variables-tab"]
DEMO = """\
print("ggrust workspace demo")
ggplot(mpg, aes("displ", "hwy", color="class")) + geom_point(size=3)
ggplot(mpg, aes("class")) + geom_bar() + coord_flip()
ggplot(economics, aes("date", "unemploy")) + geom_line() + ggtitle("Unemployment")
ggplot(iris, aes("sepal_length", fill="species")) + geom_density(alpha=0.5)
"""


@dataclass(eq=False)
class Plot:
    """A plot in the history: where it lives in its kernel and its last PNG.

    Attributes
    ----------
    number : int
        Its number in the app (1 for the first plot of the session).
    index : int
        Its number in the kernel that made it.
    generation : int
        Which kernel made it; plots of a stopped kernel cannot be re-rendered.
    png : bytes or None
        The last PNG, or None when it was dropped to save memory.
    width, height : int
        The PNG's size in device pixels.
    style : {"dark", "light", "none"}
        The look it was rendered in.
    seen : int
        When it was last on screen (a counter), to drop the oldest PNGs first.
    spec_file : str or None
        Its pickled spec, from which any kernel can re-render it; None when there is
        none (no data folder, or a plot too large to keep).
    stored : StoredPlot or None
        Its entry in the session store, when kept between sessions.
    origin : str or None
        The script whose run made it (``ggrust run``), else None.
    script_run : int
        Which run of that script made it.
    restore : int or None
        The id of a pending ``adopt`` request for it (a new kernel taking it on).
    """

    number: int
    index: int
    generation: int
    png: bytes | None
    width: int
    height: int
    style: Style
    seen: int = 0
    spec_file: str | None = None
    stored: StoredPlot | None = None
    origin: str | None = None
    script_run: int = 0
    restore: int | None = None


class Workspace(App[None]):
    """The workspace app.

    Parameters
    ----------
    terminal : TerminalInfo or None, default=None
        What the terminal supports; no Kitty graphics and a dark background when None
        (as in tests).
    demo : bool, default=False
        Run a few example plots at start.
    data : Path or None, default=None
        The data folder that keeps the history and the plots between sessions
        (``session.data_folder()`` in the ``ggrust`` command); nothing is kept when
        None (as in tests).
    script : Path or None, default=None
        A script to run in the console once the kernel is ready (``ggrust run``).
    watch : bool, default=False
        Run ``script`` again whenever it is saved; its new plots replace those of
        its last run.
    """

    TITLE = "ggrust workspace"
    CSS = """
    #main { height: 1fr; }
    #console { width: 1fr; }
    #log { height: 1fr; border: round $primary-darken-2; scrollbar-size-vertical: 1;
        overflow-x: hidden; }
    #code { height: auto; min-height: 3; max-height: 50%; border: round $accent; }
    #side { width: 1fr; }
    #status { height: 1; background: $panel; padding: 0 1; }
    Screen.zoomed #console { display: none; }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+c", "interrupt", "Interrupt", priority=True),
        Binding("f1", "help_word", "Help", priority=True),
        Binding("f2", "previous", "◀ Plot", priority=True),
        Binding("f3", "next", "Plot ▶", priority=True),
        Binding("f4", "zoom", "Zoom", priority=True),
        Binding("f5", "restart", "Restart kernel", priority=True),
        Binding("f6", "flavor", "Flavor", priority=True),
        Binding("ctrl+s", "save", "Save plot", priority=True),
        Binding("ctrl+l", "clear_log", "Clear log", show=False),
        Binding("ctrl+q", "quit", "Quit", priority=True),
    ]

    def __init__(
        self,
        terminal: TerminalInfo | None = None,
        *,
        demo: bool = False,
        data: Path | None = None,
        script: Path | None = None,
        watch: bool = False,
    ) -> None:
        super().__init__()
        self.terminal = terminal or TerminalInfo(kitty=False, style="dark")
        self.demo = demo
        self.style: Style = self.terminal.style
        self.kernel = Kernel(self.handle, self.kernel_exited)
        self.store: SessionStore | None = None
        self.store_error: str | None = None
        if data is not None:
            try:
                self.store = SessionStore(data)
            except OSError as error:
                self.store_error = f"could not use {data} to keep the session: {error}"
            else:
                self.kernel.environment = {
                    "GGRUST_WORKSPACE_SPECS": str(self.store.plots_folder),
                    "GGRUST_WORKSPACE_TOKEN": uuid.uuid4().hex[:12],
                }
        self.script_path = script.resolve() if script is not None else None
        self.script_watched = watch and script is not None
        self.script_runs = 0
        self.script_stamp: tuple[int, int, int] | None = None
        self.script_pending: tuple[int, int, int] | None = None
        self.running_request: protocol.Header | None = None
        self.replaced_run: tuple[str, int] | None = (
            None  # the script run whose plots replaced older ones
        )
        self.variables: list[Variable] = []
        self._restores = 0
        self.plots: list[Plot] = []
        self.current = -1
        self.queue: list[protocol.Header] = []
        self.blocks = 0
        self.last_run = 0.0
        self.last_render = 0.0
        self.failed_starts = 0
        self.gave_up = False
        self.zoomed = False
        self.memory = (0.0, 0.0)
        self.quitting = False
        self.saved_paths: set[Path] = set()
        self._seen = 0
        self._plot_resize_timer: asyncio.TimerHandle | None = None
        self._render_asked: tuple[int, int, int, int, str] | None = None
        self.events: list[dict[str, object]] = []  # what happened, for tests and timing

    # --- layout ------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        """Make the console, the tabs, the status line and the footer."""
        with Horizontal(id="main"):
            with Vertical(id="console"):
                yield RichLog(id="log", wrap=True, markup=False, highlight=False, min_width=20)
                yield CompletionMenu(id="menu")
                yield HistorySearch(id="search")
                yield CodeEditor(id="code")
            with TabbedContent(id="side", initial="plots-tab"):
                with TabPane("Plots", id="plots-tab"):
                    yield PlotView(id="plots")
                with TabPane("Data", id="data-tab"):
                    yield DataView(id="data")
                with TabPane("Help", id="help-tab"):
                    yield HelpView(id="help")
                with TabPane("Variables", id="variables-tab"):
                    yield VariablesView(id="variables-view")
        yield Static("", id="status")
        yield Footer()

    @property
    def log_view(self) -> RichLog:
        """The console's output log."""
        return self.query_one("#log", RichLog)

    @property
    def editor(self) -> CodeEditor:
        """The console's code editor."""
        return self.query_one("#code", CodeEditor)

    @property
    def plot_view(self) -> PlotView:
        """The Plots tab."""
        return self.query_one("#plots", PlotView)

    async def on_mount(self) -> None:
        """Start the kernel and the status line."""
        self.log_view.border_title = "console"
        self.editor.border_title = "\u276f Enter runs · Tab completes · ↑ history · Ctrl-R search"
        self.editor.focus()
        self.plot_view.message("No plots yet: type a ggplot expression in the console.")
        self.query_one("#flavor", Button).label = self.style
        self.restore_session()
        if self.demo:
            self.run_code(DEMO)
        if self.script_path is not None:
            self.script_stamp = _stamp(self.script_path)
            self.run_script()
            if self.script_watched:
                self.set_interval(_WATCH_EVERY, self.look_at_script)
        await self.kernel.start()
        self.update_status()
        self.set_interval(1.0, self.update_status)
        self.set_interval(2.0, self.measure_memory)

    # --- session -----------------------------------------------------------------

    def restore_session(self) -> None:
        """Take the history and the plots kept by an earlier session."""
        if self.store_error:
            self.write_error(self.store_error)
        if self.store is None:
            return
        self.editor.run_history.load(self.store.load_history())
        for stored in self.store.load_plots():
            self.plots.append(
                Plot(
                    stored.number,
                    -1,
                    0,  # no kernel's: re-rendered by adoption, or shown as it was
                    None,
                    stored.width,
                    stored.height,
                    stored.style,
                    spec_file=self.store.spec_path(stored),
                    stored=stored,
                )
            )
        if self.plots:
            self.current = len(self.plots) - 1
            self.show_current()
        entries = len(self.editor.run_history.entries)
        if self.plots or entries:
            self.log_view.write(
                Text(
                    f"↳ from the last session: {len(self.plots)} plots (F2/F3), "
                    f"{entries} history entries (↑, Ctrl-R)",
                    style="dim",
                )
            )

    def save_history(self) -> None:
        """Write the input history to the session store (when there is one)."""
        if self.store is not None:
            with contextlib.suppress(OSError):
                self.store.save_history(self.editor.run_history.entries)

    # --- scripts -----------------------------------------------------------------

    def run_script(self) -> None:
        """Run the script (``ggrust run``) in the console; a run still queued gets the new text."""
        path = self.script_path
        if path is None:
            return
        try:
            code = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            self.write_error(f"{ScriptError.__name__}: cannot read {path}: {error}")
            return
        for request in self.queue:
            if request.get("filename") == str(path):
                request["code"] = code  # saved again before its run started
                return
        if self.gave_up:
            self.write_error("the kernel is not running; press F5 to start it")
            self.script_stamp = None  # run it once the kernel is back
            return
        self.script_runs += 1
        self.log_view.write(
            Rule(
                Text(f" ▶ {path.name} · run {self.script_runs} ", style="bold cyan"),
                align="left",
                style="dim",
            ),
            expand=True,
        )
        self.queue.append(
            {"kind": "run", "code": code, "filename": str(path), "script_run": self.script_runs}
        )
        self.send_next()

    def drop_queue(self) -> None:
        """Drop the queued requests; a watched script queued runs again on the next look."""
        if any(request.get("filename") for request in self.queue):
            self.script_stamp = None
        self.queue.clear()

    def look_at_script(self) -> None:
        """Run the watched script again once a save has settled (two looks agree)."""
        if self.script_path is None:
            return
        stamp = _stamp(self.script_path)
        if stamp is None or stamp == self.script_stamp:
            self.script_pending = None
            return
        if stamp != self.script_pending:
            self.script_pending = stamp  # still being written, perhaps: look again
            return
        self.script_stamp, self.script_pending = stamp, None
        self.run_script()

    def get_system_commands(self, screen: Screen) -> list[SystemCommand]:
        """Add the workspace's actions to the command palette (Ctrl-P)."""
        commands = list(super().get_system_commands(screen))
        commands += [
            SystemCommand(
                "Restart kernel", "Stop the console's kernel, start a new one", self.action_restart
            ),
            SystemCommand("Interrupt", "Interrupt the running block", self.action_interrupt),
            SystemCommand("Zoom plot", "The plot tabs take the whole screen", self.action_zoom),
            SystemCommand("Save plot", "Save the plot on screen as a PNG", self.action_save),
            SystemCommand("Next flavor", "dark, light or none for plots", self.action_flavor),
            SystemCommand("Clear log", "Empty the console's output", self.action_clear_log),
        ]
        return commands

    # --- kernel ------------------------------------------------------------------

    def kernel_exited(self, exit: Exit) -> None:
        """Log how the kernel ended; restart it unless it keeps dying at start."""
        self.events.append({"kind": "exit", "code": exit.code, "expected": exit.expected})
        if exit.generation == self.kernel.generation:
            self.running_request = None
        if exit.expected or self.quitting:
            return
        if exit.ready:
            self.failed_starts = 0
        else:
            self.failed_starts += 1
        if self.failed_starts >= STARTS_BEFORE_GIVING_UP:
            self.gave_up = True
            self.drop_queue()
            error = KernelStartError(
                f"the kernel died {self.failed_starts} times while starting (exit code "
                f"{exit.code}); press F5 to try again"
            )
            self.write_error(f"{type(error).__name__}: {error}\n{exit.stderr}".rstrip())
            self.events.append({"kind": "gave_up"})
            return
        self.write_error(f"kernel stopped (exit code {exit.code}); starting a new one")
        self.events.append({"kind": "restart", "code": exit.code})
        self.run_worker(self._start_kernel(), exclusive=False)

    async def _start_kernel(self) -> None:
        await self.kernel.start()
        self.update_status()

    def handle(self, header: protocol.Header, payload: bytes, generation: int) -> None:
        """Act on one message of the kernel; a message it cannot use is logged, not fatal."""
        try:
            self._handle(header, payload, generation)
        except Exception as error:
            if header.get("kind") == "done":
                self.kernel.finished()
                self.send_next()
            self.write_error(
                f"could not use the kernel's {header.get('kind')!r} message: {error!r}"
            )

    def _handle(self, header: protocol.Header, payload: bytes, generation: int) -> None:
        kind = header.get("kind")
        self.events.append({k: v for k, v in header.items() if k != "text"})
        if kind == "ready":
            self.send_next()
        elif kind == "stream":
            text = str(header.get("text", "")).removesuffix("\n")
            if text:
                self.log_view.write(
                    Text(text, style="red" if header.get("name") == "stderr" else "")
                )
        elif kind == "plot":
            self.got_plot(header, payload, generation)
        elif kind == "render_error":
            self._render_asked = None
            restore = header.get("restore")
            if restore is not None:  # a kept plot no kernel can load: show its PNG as it is
                for plot in self.plots:
                    if plot.restore == restore:
                        plot.restore, plot.spec_file = None, None
            self.write_error(f"could not re-render the plot:\n{header.get('error')}")
        elif kind == "done":
            self.got_done(header)
        elif kind == "table":
            self.got_table(header, payload)
        elif kind == "help":
            self.query_one("#help", HelpView).show(
                str(header.get("title")), str(header.get("text"))
            )
            self.show_tab("help-tab")
            self.log_view.write(Text(f"↳ help for {header.get('title')}", style="dim"))
        elif kind == "style":
            self.set_style(str(header.get("style")))  # ty: ignore[invalid-argument-type]
        elif kind == "clear":
            self.plots.clear()
            self.current = -1
            self.plot_view.image.clear()
            if self.store is not None:
                self.store.clear()
            self.show_current()
            self.log_view.write(Text("↳ plot history cleared", style="dim"))
        elif kind == "variables":
            self.got_variables(header)

    def got_plot(self, header: protocol.Header, payload: bytes, generation: int) -> None:
        """Keep a new plot, or the new PNG of one the history has."""
        index = int(header["plot"])  # ty: ignore[invalid-argument-type]
        width, height = int(header["width"]), int(header["height"])  # ty: ignore[invalid-argument-type]
        style = str(header.get("style", self.style))
        self.last_render = float(header.get("render_seconds", 0.0))  # ty: ignore[invalid-argument-type]
        restore = header.get("restore")
        if restore is not None:  # a kept plot this kernel took on
            adopted = next((p for p in self.plots if p.restore == restore), None)
            if adopted is not None:
                adopted.index, adopted.generation, adopted.restore = index, generation, None
                adopted.png, adopted.width, adopted.height = payload, width, height
                adopted.style = style  # ty: ignore[invalid-assignment]
            self._render_asked = None
            self.drop_old_pngs()
            self.show_current()
            return
        spec_file = header.get("spec_file")
        spec_file = spec_file if isinstance(spec_file, str) else None
        known = next(
            (
                n
                for n, p in enumerate(self.plots)
                if p.index == index and p.generation == generation
            ),
            None,
        )
        if known is None:
            origin, script_run = self.replace_script_plots()
            number = max((p.number for p in self.plots), default=0) + 1
            plot = Plot(number, index, generation, payload, width, height, style)  # ty: ignore[invalid-argument-type]
            plot.spec_file, plot.origin, plot.script_run = spec_file, origin, script_run
            if self.store is not None:
                plot.stored = self.store.add_plot(number, payload, width, height, style, spec_file)  # ty: ignore[invalid-argument-type]
                self.forget_dropped_plots()
            self.plots.append(plot)
            self.current = len(self.plots) - 1
            self.log_view.write(Text(f"↳ plot {number}", style="dim"))
            self.show_tab("plots-tab")
        else:
            plot = self.plots[known]
            plot.png, plot.width, plot.height, plot.style = payload, width, height, style  # ty: ignore[invalid-assignment]
        self._render_asked = None
        self.drop_old_pngs()
        self.show_current()

    def replace_script_plots(self) -> tuple[str | None, int]:
        """For a new plot of a script run, drop the plots of that script's earlier runs.

        Returns
        -------
        tuple of (str or None, int)
            The script and run that make the plot; ``(None, 0)`` for console code.
        """
        request = self.running_request or {}
        origin = request.get("filename")
        if not isinstance(origin, str):
            return None, 0
        script_run = int(request.get("script_run", 0))  # ty: ignore[invalid-argument-type]
        if self.replaced_run != (origin, script_run):
            self.replaced_run = (origin, script_run)
            old = [p for p in self.plots if p.origin == origin and p.script_run < script_run]
            if old:
                doomed = {id(p) for p in old}
                self.plots = [p for p in self.plots if id(p) not in doomed]
                if self.store is not None:
                    self.store.remove([p.stored for p in old if p.stored is not None])
        return origin, script_run

    def forget_dropped_plots(self) -> None:
        """Drop the plots the session store no longer keeps (past its bounds)."""
        if self.store is None:
            return
        kept = {id(stored) for stored in self.store.plots}
        dropped = [p for p in self.plots if p.stored is not None and id(p.stored) not in kept]
        for plot in dropped:
            plot.stored = None  # still in this session; only not kept for the next one
            plot.spec_file = None  # the store deleted it

    def got_variables(self, header: protocol.Header) -> None:
        """Show the kernel's names in the Variables tab and let completion see them."""
        items = header.get("items")
        self.variables = (
            [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []
        )
        self.query_one("#variables-view", VariablesView).show(self.variables)
        with contextlib.suppress(Exception):  # on failure, completion keeps the names it had
            self.editor.completion_namespace = kernel_namespace(self.variables)

    def got_done(self, header: protocol.Header) -> None:
        """Log the end of a block: its value or error, and a divider with its run time."""
        self.kernel.finished()
        self.running_request = None
        error = header.get("error")
        shown = header.get("repr")
        if shown is not None and not error:
            self.log_view.write(str(shown))
        if error:
            self.write_error(str(error))
        if not header.get("quiet"):
            self.blocks += 1
            self.last_run = float(header.get("seconds", 0.0))  # ty: ignore[invalid-argument-type]
            mark = "✗" if error else "✓"
            title = Text(
                f" {self.blocks} {mark} {_duration(self.last_run)} ",
                style="red" if error else "green",
            )
            self.log_view.write(Rule(title, align="right", style="dim"), expand=True)
        self.send_next()
        self.ask_render()  # a resize while busy
        self.update_status()

    def got_table(self, header: protocol.Header, payload: bytes) -> None:
        """Show a frame the kernel sent in the Data tab."""
        import polars as pl

        frame = pl.read_ipc(io.BytesIO(payload))
        title = str(header.get("title", "data"))
        rows = int(header.get("rows", frame.height))  # ty: ignore[invalid-argument-type]
        nulls = [int(count) for count in header.get("nulls", [])]  # ty: ignore[not-iterable]
        variable = header.get("variable")
        variable = variable if isinstance(variable, str) else None
        self.query_one("#data", DataView).show(title, frame, rows, nulls, variable)
        self.show_tab("data-tab")
        self.log_view.write(Text(f"↳ {title} in the Data tab: {rows:,} rows", style="dim"))

    def write_error(self, text: str) -> None:
        """Write ``text`` to the log in red."""
        self.log_view.write(Text(text, style="red"))

    def run_code(self, source: str) -> None:
        """Echo a block in the log and queue it for the kernel.

        Parameters
        ----------
        source : str
            The block as typed.
        """
        if not source.strip():
            return
        highlighted = Syntax(
            source.rstrip("\n"),
            "python",
            theme="ansi_dark" if self.style != "light" else "ansi_light",
            background_color="default",
        ).highlight(source.rstrip("\n"))
        self.log_view.write(echo_of(highlighted), expand=True)
        if self.gave_up:
            self.write_error("the kernel is not running; press F5 to start it")
            return
        self.queue.append({"kind": "run", "code": source})
        self.send_next()

    def send_next(self) -> None:
        """Send the next queued request when the kernel is free."""
        if self.kernel.busy or not self.kernel.ready.is_set() or not self.queue:
            return
        request = self.queue.pop(0)
        if self.kernel.send({**request, **self.pane_state()}) and request.get("kind") == "run":
            self.running_request = request
        self.update_status()

    def pane_state(self) -> protocol.Header:
        """Return what every request tells the kernel: pane size, style and the plot on screen."""
        width, height = self.pane_pixels()
        current = None
        if 0 <= self.current < len(self.plots):
            plot = self.plots[self.current]
            current = plot.index if plot.generation == self.kernel.generation else None
        return {"width": width, "height": height, "style": self.style, "current": current}

    @on(CodeEditor.Submitted)
    def submitted(self, message: CodeEditor.Submitted) -> None:
        """Run the block the editor sent, and keep the history."""
        self.run_code(message.source)
        self.save_history()

    @on(DataView.QuickPlotAsked)
    def quick_plot(self, message: DataView.QuickPlotAsked) -> None:
        """Write the code of a quick plot of the Data tab into the console, and run it."""
        view = self.query_one("#data", DataView)
        if view.frame is None:
            return
        try:
            code = quick_plot_code(view.variable, view.frame, message.plot, message.x, message.y)
        except QuickPlotError as error:
            self.write_error(f"{type(error).__name__}: {error}")
            return
        self.editor.run_history.add(code)  # ↑ brings it back to edit
        self.save_history()
        self.run_code(code)

    @on(VariablesView.Opened)
    def variable_opened(self, message: VariablesView.Opened) -> None:
        """Enter in the Variables tab: a frame to Data, a plot to Plots, help for code."""
        item = message.variable
        name, kind = item["name"], item["kind"]
        if kind == "plot":
            index = item.get("plot")
            found = next(
                (
                    n
                    for n, p in enumerate(self.plots)
                    if p.index == index and p.generation == self.kernel.generation
                ),
                None,
            )
            if index is not None and found is not None:
                self.current = found
                self.show_tab("plots-tab")
                self.show_current()
                return
            self.run_code(f"show({name})")
        elif kind == "frame":
            self.run_code(f"show({name})")
        elif kind in ("module", "function", "class"):
            self.run_code(f"help({name})")
        else:
            self.run_code(name)

    @on(Input.Changed, "#search")
    def search_changed(self, message: Input.Changed) -> None:
        """Show the history entry matching the search box."""
        self.editor.show_match(self.query_one("#search", HistorySearch))

    @on(HistorySearch.Done)
    def search_done(self, message: HistorySearch.Done) -> None:
        """Close the history search."""
        self.editor.end_search(self.query_one("#search", HistorySearch), message.accepted)

    @on(Input.Submitted, "#search")
    def search_submitted(self, message: Input.Submitted) -> None:
        """Take the history entry shown."""
        self.editor.end_search(self.query_one("#search", HistorySearch), True)

    def action_interrupt(self) -> None:
        """Ctrl-C: interrupt a running block, else copy a selection, else empty the editor."""
        if self.kernel.interrupt():
            self.drop_queue()
            self.events.append({"kind": "interrupt"})
            return
        editor = self.editor
        if isinstance(self.focused, HistorySearch):
            editor.end_search(self.focused, accepted=False)
        elif self.focused is editor and not editor.selection.is_empty:
            editor.action_copy()
        elif editor.text:
            editor.text = ""

    async def action_restart(self) -> None:
        """F5: stop the kernel and start a new one (its names are gone)."""
        self.drop_queue()
        self.failed_starts = 0
        self.gave_up = False
        self._render_asked = None
        self.running_request = None
        await self.kernel.restart()
        self.log_view.write(
            Rule(
                Text(
                    " kernel restarted: names are gone, earlier plots stay viewable ",
                    style="yellow",
                ),
                style="dim",
            ),
            expand=True,
        )
        self.events.append({"kind": "restarted"})
        self.update_status()

    # --- plots -------------------------------------------------------------------

    def pane_pixels(self) -> tuple[int, int]:
        """Return the plot area's size in device pixels (even, so scale 2 is exact)."""
        cell_width, cell_height = cell_size()
        size = self.plot_view.area
        width = int(max(size.width, 1) * cell_width) // 2 * 2
        height = int(max(size.height, 1) * cell_height) // 2 * 2
        return max(width, 2), max(height, 2)

    def drop_old_pngs(self) -> None:
        """Keep at most ``KEPT_PNGS`` PNGs; drop re-renderable ones first, oldest seen first."""
        kept = [
            n for n, plot in enumerate(self.plots) if plot.png is not None and n != self.current
        ]
        extra = len(kept) + (self.current >= 0) - KEPT_PNGS
        if extra <= 0:
            return
        kept.sort(
            key=lambda n: (self.plots[n].generation != self.kernel.generation, self.plots[n].seen)
        )
        for n in kept[:extra]:
            self.plots[n].png = None

    def show_current(self) -> None:
        """Put the current plot on the Plots tab (or say why it cannot be shown)."""
        view = self.plot_view
        if not 0 <= self.current < len(self.plots):
            view.label("")
            view.message("No plots yet: type a ggplot expression in the console.")
            return
        plot = self.plots[self.current]
        self._seen += 1
        plot.seen = self._seen
        view.label(f"plot {plot.number}  ({self.current + 1}/{len(self.plots)})")
        alive = plot.generation == self.kernel.generation
        if plot.png is None and plot.stored is not None and self.store is not None:
            plot.png = self.store.png(plot.stored)  # dropped from memory, kept on disk
        renderable = alive or plot.spec_file is not None
        if plot.png is None:
            if renderable:
                view.message(f"drawing plot {plot.number}…")
                self.ask_render()
            else:
                view.message(
                    f"Plot {plot.number} was made by a kernel that stopped; "
                    "run its code again to see it."
                )
            return
        if not self.terminal.kitty:
            view.message(self._no_graphics_text(plot.number))
        else:
            start = time.perf_counter()
            columns, rows = self.cells_for(plot)
            view.message(None)
            key = (plot.generation, plot.index, plot.width, plot.height, plot.style)
            sent = view.image.show(plot.png, columns, rows, key=key)
            self.events.append(
                {"kind": "display", "sent": sent, "seconds": time.perf_counter() - start}
            )
        if renderable and (
            (plot.width, plot.height) != self.pane_pixels() or plot.style != self.style
        ):
            self.ask_render()

    def cells_for(self, plot: Plot) -> tuple[int, int]:
        """Return the cells ``plot``'s PNG covers: its size, shrunk to fit the plot area."""
        cell_width, cell_height = cell_size()
        columns = plot.width / cell_width
        rows = plot.height / cell_height
        area = self.plot_view.area
        if columns and rows and area.width and area.height:
            shrink = min(1.0, area.width / columns, area.height / rows)
            columns, rows = columns * shrink, rows * shrink
        return max(round(columns), 1), max(round(rows), 1)

    def _no_graphics_text(self, number: int | None = None) -> str:
        what = f"Plot {number} is ready" if number else "Plots will be drawn"
        return (
            f"{what}, but this terminal cannot show images: the workspace needs Kitty "
            "graphics (Ghostty, Kitty or WezTerm). save('plot.png') still works."
        )

    def ask_render(self) -> None:
        """Ask the kernel to re-render the current plot at the pane's size and style."""
        if (
            not 0 <= self.current < len(self.plots)
            or self.kernel.busy
            or not self.kernel.ready.is_set()
        ):
            return
        plot = self.plots[self.current]
        alive = plot.generation == self.kernel.generation
        if not alive and plot.spec_file is None:
            return  # the kernel that made it is gone, and nothing to re-render it from
        width, height = self.pane_pixels()
        if plot.png is not None and (plot.width, plot.height, plot.style) == (
            width,
            height,
            self.style,
        ):
            return
        if not alive:  # a new kernel takes it on from its pickled spec
            if plot.restore is None:
                self._restores += 1
                plot.restore = self._restores
            wanted = (-1, plot.restore, width, height, self.style)
            if self._render_asked == wanted:
                return
            self._render_asked = wanted
            self.events.append({"kind": "ask_adopt", "width": width, "height": height})
            self.kernel.send(
                {
                    "kind": "adopt",
                    "spec_file": plot.spec_file,
                    "restore": plot.restore,
                    **self.pane_state(),
                }
            )
            return
        wanted = (plot.generation, plot.index, width, height, self.style)
        if self._render_asked == wanted:
            return
        self._render_asked = wanted
        self.events.append({"kind": "ask_render", "width": width, "height": height})
        self.kernel.send({"kind": "render", "plot": plot.index, **self.pane_state()})

    @on(PlotView.Resized)
    def plot_resized(self, message: PlotView.Resized) -> None:
        """Re-render once the plot area stops changing size."""
        if self._plot_resize_timer is not None:
            self._plot_resize_timer.cancel()
        self._plot_resize_timer = asyncio.get_running_loop().call_later(
            _RESIZE_PAUSE, self.ask_render
        )

    def action_previous(self) -> None:
        """F2: the previous plot."""
        if self.current > 0:
            self.current -= 1
            self.show_tab("plots-tab")
            self.show_current()

    def action_next(self) -> None:
        """F3: the next plot."""
        if self.current < len(self.plots) - 1:
            self.current += 1
            self.show_tab("plots-tab")
            self.show_current()

    def action_zoom(self) -> None:
        """F4: the tabs take the whole screen, or give the console back."""
        self.zoomed = not self.zoomed
        self.screen.set_class(self.zoomed, "zoomed")
        self.query_one("#zoom", Button).label = "unzoom" if self.zoomed else "zoom"
        if not self.zoomed:
            self.editor.focus()
        self.update_status()

    def action_flavor(self) -> None:
        """F6: the next plot look (dark, light, none)."""
        self.set_style(_STYLES[(_STYLES.index(self.style) + 1) % len(_STYLES)])

    def set_style(self, style: Style) -> None:
        """Use ``style`` for plots without a flavor of their own, and redraw the plot."""
        if style not in _STYLES:
            return
        self.style = style
        self.query_one("#flavor", Button).label = style
        self.show_current()
        self.update_status()

    def action_save(self) -> None:
        """Ctrl-S: save the plot on screen, through the console's ``save()`` (so it is shown)."""
        if not 0 <= self.current < len(self.plots):
            self.write_error("no plot to save yet")
            return
        number = self.plots[self.current].number
        path = Path(f"ggrust-plot-{number}.png")
        suffix = 2
        while path.exists() or path in self.saved_paths:  # a save still queued counts
            path = Path(f"ggrust-plot-{number}-{suffix}.png")
            suffix += 1
        self.saved_paths.add(path)
        self.run_code(f"save({str(path)!r})")

    def action_help_word(self) -> None:
        """F1: the help page of the name under the editor's cursor."""
        from ggrust._pane_pages import help_text

        row, column = self.editor.cursor_location
        word = word_at(self.editor.document.get_line(row), column)
        if not word:  # just inside a call: the call's name
            cleaned = code_before(self.editor.text_before_cursor)
            call = _call_at_end(cleaned) if cleaned is not None else None
            word = call[0] if call is not None else ""
        if not word:
            self.write_error(
                "F1 shows the help of the name under the cursor; the cursor is on none"
            )
            return
        target = lookup(word, self.editor.completion_namespace)
        if target is not None and not isinstance(target, KernelName):
            title, text = help_text(target)
            self.query_one("#help", HelpView).show(title, text)
            self.show_tab("help-tab")
        elif not self.gave_up:
            self.queue.append({"kind": "help", "name": word})
            self.send_next()

    def action_clear_log(self) -> None:
        """Ctrl-L: empty the console's output log."""
        self.log_view.clear()

    def show_tab(self, tab: Tab) -> None:
        """Bring a tab to the front."""
        self.query_one("#side", TabbedContent).active = tab

    @on(Button.Pressed)
    async def pressed(self, event: Button.Pressed) -> None:
        """Run the action of a Plots tab button."""
        actions = {
            "previous": self.action_previous,
            "next": self.action_next,
            "save": self.action_save,
            "zoom": self.action_zoom,
            "flavor": self.action_flavor,
        }
        action = actions.get(str(event.button.id))
        if action is not None:
            action()

    # --- status ------------------------------------------------------------------

    def update_status(self) -> None:
        """Show the kernel's state, its memory and the last run time."""
        if self.gave_up:
            state = Text("● kernel stopped (F5)", style="bold red")
        elif not self.kernel.ready.is_set():
            state = Text("● kernel starting", style="bold yellow")
        elif self.kernel.busy:
            state = Text("● kernel busy (Ctrl-C)", style="bold yellow")
        else:
            state = Text("● kernel idle", style="bold green")
        app_mb, kernel_mb = self.memory
        parts = [
            f"kernel {kernel_mb:.0f} MB · app {app_mb:.0f} MB",
            f"last run {_duration(self.last_run)}",
            f"render {self.last_render * 1000:.0f} ms",
            f"plots: {self.style}",
        ]
        if self.queue:
            parts.append(f"{len(self.queue)} queued")
        if self.zoomed:
            parts.append("zoomed (F4)")
        status = Text.assemble(state, "  ", Text(" · ".join(parts), style="dim"))
        self.query_one("#status", Static).update(status)

    async def measure_memory(self) -> None:
        """Measure the app's and the kernel's resident memory (in a thread)."""
        pid = self.kernel.pid
        pids = [os.getpid()] + ([pid] if pid else [])
        found = await asyncio.to_thread(rss_megabytes, pids)
        self.memory = (found.get(pids[0], 0.0), found.get(pid, 0.0) if pid else 0.0)

    async def action_quit(self) -> None:
        """Free the Kitty images in the terminal, stop the kernel, then quit."""
        self.quitting = True
        self.plot_view.image.clear()
        self.kernel.stop()
        self.exit()

    async def on_unmount(self) -> None:
        """Stop the kernel when the app goes, however it goes."""
        self.quitting = True
        self.kernel.stop()


def _stamp(path: Path) -> tuple[int, int, int] | None:
    """Return a file's change stamp (modification time, size, inode); None when missing."""
    try:
        status = path.stat()
    except OSError:
        return None
    return status.st_mtime_ns, status.st_size, status.st_ino


def echo_of(highlighted: Text) -> Table:
    r"""Return the echo of a block: a prompt column and the code, wrapped inside its column.

    A long line wraps under its own start (not at column 0), as in an editor.

    Parameters
    ----------
    highlighted : Text
        The block, highlighted, lines split by ``\n``.

    Returns
    -------
    Table
        A two-column grid: the prompt (then blanks) and one row per line.
    """
    grid = Table.grid(expand=True)
    grid.add_column(width=2, no_wrap=True)
    grid.add_column(ratio=1, overflow="fold")
    for number, line in enumerate(highlighted.split("\n")):
        prompt = Text("\u276f ", style="bold green") if number == 0 else Text("  ")
        grid.add_row(prompt, line)
    return grid


def rss_megabytes(pids: list[int]) -> dict[int, float]:
    """Return the resident memory of ``pids`` in MB (``ps``; empty when it fails).

    Parameters
    ----------
    pids : list of int
        Process ids.

    Returns
    -------
    dict of int to float
        Memory per process found.
    """
    try:
        output = subprocess.run(
            ["ps", "-o", "pid=,rss=", "-p", ",".join(map(str, pids))],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    found: dict[int, float] = {}
    for line in output.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            found[int(parts[0])] = int(parts[1]) / 1024
    return found


def script_argument(arguments: list[str]) -> tuple[Path, bool]:
    """Read ``run SCRIPT [--watch]`` and check the script.

    Parameters
    ----------
    arguments : list of str
        The arguments after ``ggrust``, starting with ``run``.

    Returns
    -------
    tuple of (Path, bool)
        The script and whether to watch it.

    Raises
    ------
    ScriptError
        When there is no script, more than one, an unknown option, or the path is
        not a readable file.
    """
    rest = arguments[1:]
    watch = "--watch" in rest
    paths = [argument for argument in rest if argument != "--watch"]
    unknown = [argument for argument in paths if argument.startswith("-")]
    if unknown:
        raise ScriptError(
            f"unknown option {unknown[0]!r} for ggrust run; the one option is --watch"
        )
    if len(paths) != 1:
        raise ScriptError("ggrust run takes one script: ggrust run script.py [--watch]")
    path = Path(paths[0]).expanduser()
    if not path.is_file():
        what = "a folder" if path.is_dir() else "missing"
        raise ScriptError(f"cannot run {str(path)!r}: it is {what}; give the path of a .py file")
    if not os.access(path, os.R_OK):
        raise ScriptError(f"cannot run {str(path)!r}: it is not readable")
    return path, watch


def main(arguments: list[str] | None = None) -> None:
    """Run the workspace in this terminal.

    Parameters
    ----------
    arguments : list of str or None, default=None
        ``--demo`` runs a few example plots; ``run script.py [--watch]`` runs a
        script in the console (again on every save with ``--watch``);
        ``sys.argv[1:]`` when None.

    Raises
    ------
    ScriptError
        When ``run`` is given no readable script.
    """
    arguments = sys.argv[1:] if arguments is None else arguments
    script, watch = script_argument(arguments) if arguments[:1] == ["run"] else (None, False)
    terminal = probe()
    Workspace(
        terminal, demo="--demo" in arguments, data=data_folder(), script=script, watch=watch
    ).run()
