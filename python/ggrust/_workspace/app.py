"""The workspace app: a console on the left, Plots, Data and Help tabs on the right.

The console is an output log over a code editor (``editor.CodeEditor``); code runs
in a separate kernel process (``kernel.Kernel`` running ``worker``), so a hang or
crash never takes the app down: Ctrl-C interrupts, F5 restarts, and a kernel that
dies is restarted (three failed starts in a row stop that). The Plots tab shows
the current plot through Kitty graphics, rendered by the kernel at the tab's pixel
size and again whenever it changes size; the app keeps the PNGs of the last
``KEPT_PNGS`` plots seen and asks the kernel for the others again. ``show(frame)``
fills the Data tab, ``help(x)`` and F1 the Help tab. This module does not run user
code itself.
"""

from __future__ import annotations

import asyncio
import io
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal

from rich.rule import Rule
from rich.syntax import Syntax
from rich.text import Text
from textual import on
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Input, RichLog, Static, TabbedContent, TabPane

from ggrust._pane_repl import _call_at_end, _duration
from ggrust._workspace import protocol
from ggrust._workspace.completion import code_before, lookup, word_at
from ggrust._workspace.editor import CodeEditor, CompletionMenu, HistorySearch
from ggrust._workspace.errors import KernelStartError
from ggrust._workspace.kernel import Exit, Kernel
from ggrust._workspace.terminal import Style, TerminalInfo, cell_size, probe
from ggrust._workspace.views import DataView, HelpView, PlotView

KEPT_PNGS = 12  # plots whose PNG the app keeps in memory
STARTS_BEFORE_GIVING_UP = 3  # kernel starts in a row that die before ``ready``
_RESIZE_PAUSE = 0.12  # seconds without resize events before re-rendering
_STYLES: tuple[Style, ...] = ("dark", "light", "none")
Tab = Literal["plots-tab", "data-tab", "help-tab"]
DEMO = """\
print("ggrust workspace demo")
ggplot(mpg, aes("displ", "hwy", color="class")) + geom_point(size=3)
ggplot(mpg, aes("class")) + geom_bar() + coord_flip()
ggplot(economics, aes("date", "unemploy")) + geom_line() + ggtitle("Unemployment")
ggplot(iris, aes("sepal_length", fill="species")) + geom_density(alpha=0.5)
"""


@dataclass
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
    """

    number: int
    index: int
    generation: int
    png: bytes | None
    width: int
    height: int
    style: Style
    seen: int = 0


class Workspace(App[None]):
    """The workspace app.

    Parameters
    ----------
    terminal : TerminalInfo or None, default=None
        What the terminal supports; no Kitty graphics and a dark background when None
        (as in tests).
    demo : bool, default=False
        Run a few example plots at start.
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

    def __init__(self, terminal: TerminalInfo | None = None, *, demo: bool = False) -> None:
        super().__init__()
        self.terminal = terminal or TerminalInfo(kitty=False, style="dark")
        self.demo = demo
        self.style: Style = self.terminal.style
        self.kernel = Kernel(self.handle, self.kernel_exited)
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
        if self.demo:
            self.run_code(DEMO)
        await self.kernel.start()
        self.update_status()
        self.set_interval(1.0, self.update_status)
        self.set_interval(2.0, self.measure_memory)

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
        if exit.expected or self.quitting:
            return
        if exit.ready:
            self.failed_starts = 0
        else:
            self.failed_starts += 1
        if self.failed_starts >= STARTS_BEFORE_GIVING_UP:
            self.gave_up = True
            self.queue.clear()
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
            self.show_current()
            self.log_view.write(Text("↳ plot history cleared", style="dim"))

    def got_plot(self, header: protocol.Header, payload: bytes, generation: int) -> None:
        """Keep a new plot, or the new PNG of one the history has."""
        index = int(header["plot"])  # ty: ignore[invalid-argument-type]
        width, height = int(header["width"]), int(header["height"])  # ty: ignore[invalid-argument-type]
        style = str(header.get("style", self.style))
        self.last_render = float(header.get("render_seconds", 0.0))  # ty: ignore[invalid-argument-type]
        known = next(
            (
                n
                for n, p in enumerate(self.plots)
                if p.index == index and p.generation == generation
            ),
            None,
        )
        if known is None:
            number = self.plots[-1].number + 1 if self.plots else 1
            self.plots.append(Plot(number, index, generation, payload, width, height, style))  # ty: ignore[invalid-argument-type]
            self.current = len(self.plots) - 1
            self.log_view.write(Text(f"↳ plot {number}", style="dim"))
            self.show_tab("plots-tab")
        else:
            plot = self.plots[known]
            plot.png, plot.width, plot.height, plot.style = payload, width, height, style  # ty: ignore[invalid-assignment]
        self._render_asked = None
        self.drop_old_pngs()
        self.show_current()

    def got_done(self, header: protocol.Header) -> None:
        """Log the end of a block: its value or error, and a divider with its run time."""
        self.kernel.finished()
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
        self.query_one("#data", DataView).show(title, frame, rows, nulls)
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
        echo = Text()
        for number, line in enumerate(highlighted.split("\n")):
            echo.append(
                "\u276f " if number == 0 else "  ", style="bold green" if number == 0 else "dim"
            )
            echo.append_text(line)
            echo.append("\n")
        echo.rstrip()
        self.log_view.write(echo)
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
        self.kernel.send({**request, **self.pane_state()})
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
        """Run the block the editor sent."""
        self.run_code(message.source)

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
            self.queue.clear()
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
        self.queue.clear()
        self.failed_starts = 0
        self.gave_up = False
        self._render_asked = None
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
        if plot.png is None:
            if alive:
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
            cell_width, cell_height = cell_size()
            columns = round(plot.width / cell_width)
            rows = round(plot.height / cell_height)
            view.message(None)
            key = (plot.generation, plot.index, plot.width, plot.height, plot.style)
            sent = view.image.show(plot.png, columns, rows, key=key)
            self.events.append(
                {"kind": "display", "sent": sent, "seconds": time.perf_counter() - start}
            )
        if alive and ((plot.width, plot.height) != self.pane_pixels() or plot.style != self.style):
            self.ask_render()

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
        if plot.generation != self.kernel.generation:
            return  # the kernel that made it is gone
        width, height = self.pane_pixels()
        if plot.png is not None and (plot.width, plot.height, plot.style) == (
            width,
            height,
            self.style,
        ):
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
        target = lookup(word)
        if target is not None:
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


def main(arguments: list[str] | None = None) -> None:
    """Run the workspace in this terminal.

    Parameters
    ----------
    arguments : list of str or None, default=None
        ``--demo`` runs a few example plots; ``sys.argv[1:]`` when None.
    """
    arguments = sys.argv[1:] if arguments is None else arguments
    terminal = probe()
    Workspace(terminal, demo="--demo" in arguments).run()
