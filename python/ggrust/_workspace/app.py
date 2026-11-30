"""The workspace app (W0 spike): console on the left, plot pane on the right.

The console is a code box (Enter runs the block once it is complete, as in the
REPL) over an output log. The pane shows the current plot through textual-image
(Kitty graphics in Ghostty) and asks the worker to re-render it at the pane's pixel
size whenever the pane changes size. Ctrl-C interrupts the worker; a worker that
dies is restarted. This module does not run user code itself.
"""

import asyncio
import codeop
import contextlib
import io
import os
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import ClassVar

from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.widget import Widget
from textual.widgets import Button, RichLog, Static, TextArea

from ggrust._workspace import protocol
from ggrust._workspace.kitty_image import KittyImage

_RESIZE_PAUSE = 0.12  # seconds without resize events before re-rendering
DEMO = """\
print("ggrust workspace spike")
ggplot(mpg, aes("displ", "hwy", color="class")) + geom_point(size=3)
ggplot(mpg, aes("class")) + geom_bar() + coord_flip()
ggplot(economics, aes("date", "unemploy")) + geom_line() + ggtitle("Unemployment")
ggplot(iris, aes("sepal_length", fill="species")) + geom_density(alpha=0.5)
"""


Layer = str  # "kitty" (our widget) or "textual-image"


def _image_widget(layer: Layer) -> Widget:
    """Return the plot widget of an image layer (``GGRUST_WORKSPACE_IMAGE`` picks the first).

    ``textual-image`` picks its renderer by probing the terminal; ``tgp`` and
    ``halfcell`` force one of its renderers; ``kitty`` is ``KittyImage``.
    """
    if layer == "kitty":
        return KittyImage(id="plot")
    import textual_image.widget as widgets

    chosen = {"tgp": widgets.TGPImage, "halfcell": widgets.HalfcellImage}.get(layer)
    return (chosen or widgets.Image)(id="plot")


def _set_textual_image(widget: Widget, image: io.BytesIO | None) -> None:
    """Set the image of a textual-image widget (None frees it in the terminal)."""
    from textual_image.widget._base import Image

    if isinstance(widget, Image):
        widget.image = image


@dataclass
class Plot:
    """A plot the worker made: its number there and the last PNG it sent."""

    index: int
    png: bytes
    width: int
    height: int
    generation: int  # which worker made it; older plots cannot be re-rendered


class CodeBox(TextArea):
    """A code box: Enter runs the block when it is complete, else adds a line."""

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            source = self.text
            try:
                complete = codeop.compile_command(source + "\n" if "\n" in source else source)
            except (SyntaxError, ValueError, OverflowError):
                complete = True  # let the worker report the error
            last_line = source.rsplit("\n", 1)[-1]
            if complete is not None and (not last_line.startswith((" ", "\t")) or not last_line):
                event.prevent_default()
                event.stop()
                self.app.run_code(source)  # ty: ignore[unresolved-attribute]
                return
        await super()._on_key(event)


class Workspace(App[None]):
    """The workspace spike."""

    CSS = """
    #console { width: 1fr; }
    #log { height: 1fr; border: round $primary-darken-2; }
    #code { height: 6; border: round $accent; }
    #pane { width: 1fr; border: round $primary-darken-2; }
    #plot { width: 1fr; height: 1fr; }
    #controls { height: 3; }
    #controls Button { min-width: 6; margin: 0 1 0 0; }
    #status { height: 1; background: $panel; }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+c", "interrupt", "Interrupt", priority=True),
        Binding("f2", "previous", "Previous plot"),
        Binding("f3", "next", "Next plot"),
        Binding("ctrl+q", "quit", "Quit", priority=True),
    ]

    def __init__(self, demo: bool = False) -> None:
        super().__init__()
        self.demo = demo
        self.plots: list[Plot] = []
        self.current = -1
        self.process: subprocess.Popen[bytes] | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.generation = 0
        self.busy = False
        self.queue: list[str] = []
        self.last_run = 0.0
        self.last_render = 0.0
        self.last_display = 0.0
        self.resize_timer: asyncio.TimerHandle | None = None
        self.render_asked: tuple[int, int, int] | None = None
        self.stopping = False
        self.ready = asyncio.Event()
        self.layer: Layer = os.environ.get("GGRUST_WORKSPACE_IMAGE", "textual-image")
        self.events: list[dict[str, object]] = []  # what happened, for tests and timing

    def compose(self) -> ComposeResult:
        with Horizontal():
            with Vertical(id="console"):
                yield RichLog(id="log", wrap=True, markup=False, highlight=True)
                yield CodeBox(id="code", language=None, show_line_numbers=False)
            with Vertical(id="pane"):
                yield _image_widget(self.layer)
                with Horizontal(id="controls"):
                    yield Button("◀", id="previous")
                    yield Button("▶", id="next")
                    yield Button("Interrupt", id="interrupt", variant="warning")
                    yield Button(self.layer, id="layer")
                    yield Static("", id="label")
        yield Static("", id="status")

    async def on_mount(self) -> None:
        self.query_one("#log", RichLog).border_title = "console"
        self.query_one("#pane").border_title = "plots"
        self.query_one("#code", CodeBox).focus()
        await self.start_worker()
        if self.demo:
            self.call_after_refresh(self.run_code, DEMO)
        self.set_interval(1.0, self.update_status)

    # --- worker ----------------------------------------------------------------

    async def start_worker(self) -> None:
        """Start a worker and a task that reads its messages."""
        ours, theirs = socket.socketpair()
        self.process = subprocess.Popen(
            [sys.executable, "-m", "ggrust._workspace.worker", str(theirs.fileno())],
            pass_fds=(theirs.fileno(),),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # the terminal's Ctrl-C never reaches it directly
        )
        theirs.close()
        self.generation += 1
        self.ready.clear()
        reader, self.writer = await asyncio.open_connection(sock=ours)
        self.run_worker(self.read_worker(reader, self.process, self.generation), exclusive=False)

    async def read_worker(
        self, reader: asyncio.StreamReader, process: subprocess.Popen[bytes], generation: int
    ) -> None:
        """Handle the worker's messages until it closes; restart it when it died."""
        try:
            while True:
                header, payload = await protocol.read(reader)
                self.handle(header, payload, generation)
        except (asyncio.IncompleteReadError, ConnectionError, protocol.ProtocolError):
            pass
        code = await asyncio.to_thread(process.wait)
        if self.stopping or generation != self.generation:
            return
        log = self.query_one("#log", RichLog)
        log.write(f"worker stopped (exit code {code}); starting a new one")
        self.events.append({"kind": "restart", "code": code})
        self.busy = False
        await self.start_worker()
        self.send_next()

    def send(self, header: protocol.Header) -> None:
        """Send a request to the worker."""
        if self.writer is not None:
            self.writer.write(protocol.encode(header))

    def handle(self, header: protocol.Header, payload: bytes, generation: int) -> None:
        """Act on one message of the worker."""
        log = self.query_one("#log", RichLog)
        kind = header.get("kind")
        self.events.append({k: v for k, v in header.items() if k != "text"})
        if kind == "ready":
            self.ready.set()
            self.send_next()
        elif kind == "stream":
            text = str(header.get("text", "")).removesuffix("\n")
            if text:
                log.write(text)
        elif kind == "plot":
            index = int(header["plot"])  # ty: ignore[invalid-argument-type]
            width, height = int(header["width"]), int(header["height"])  # ty: ignore[invalid-argument-type]
            self.last_render = float(header.get("render_seconds", 0.0))  # ty: ignore[invalid-argument-type]
            known = next(
                (
                    n
                    for n, p in enumerate(self.plots)
                    if p.index == index and p.generation == generation
                ),
                None,
            )
            plot = Plot(index, payload, width, height, generation)
            if known is None:
                self.plots.append(plot)
                self.current = len(self.plots) - 1
                log.write(f"↳ plot {len(self.plots)}")
            else:
                self.plots[known] = plot
            self.render_asked = None
            self.show_current()
        elif kind == "done":
            self.busy = False
            error = header.get("error")
            shown = header.get("repr")
            if shown is not None and not error:
                log.write(str(shown))
            if error:
                log.write(str(error))
            self.last_run = float(header.get("seconds", 0.0))  # ty: ignore[invalid-argument-type]
            log.write(f"── {'✗' if error else '✓'} {self.last_run:.2f}s ──")
            self.send_next()
            self.ask_render()  # a resize while busy

    def run_code(self, source: str) -> None:
        """Queue a block typed in the code box."""
        if not source.strip():
            return
        log = self.query_one("#log", RichLog)
        for number, line in enumerate(source.splitlines()):
            log.write(("\u276f " if number == 0 else "  ") + line)
        self.query_one("#code", CodeBox).text = ""
        self.queue.append(source)
        self.send_next()

    def send_next(self) -> None:
        """Send the next queued block when the worker is free."""
        if self.busy or not self.ready.is_set() or not self.queue:
            return
        self.busy = True
        width, height = self.pane_pixels()
        self.send({"kind": "run", "code": self.queue.pop(0), "width": width, "height": height})

    def action_interrupt(self) -> None:
        """Interrupt the running block (SIGINT to the worker)."""
        if self.busy and self.process is not None and self.process.poll() is None:
            self.queue.clear()
            with contextlib.suppress(ProcessLookupError):
                os.kill(self.process.pid, signal.SIGINT)

    # --- pane ------------------------------------------------------------------

    def pane_pixels(self) -> tuple[int, int]:
        """Return the plot area's size in device pixels."""
        from textual_image._terminal import get_cell_size

        cell = get_cell_size()
        size = self.query_one("#plot").content_size
        return max(size.width, 1) * cell.width, max(size.height, 1) * cell.height

    def show_current(self) -> None:
        """Put the current plot on the pane."""
        if not 0 <= self.current < len(self.plots):
            return
        plot = self.plots[self.current]
        start = time.perf_counter()
        widget = self.query_one("#plot")
        if isinstance(widget, KittyImage):
            from textual_image._terminal import get_cell_size

            cell = get_cell_size()
            widget.show(plot.png, plot.width // cell.width, plot.height // cell.height)
        else:
            _set_textual_image(widget, io.BytesIO(plot.png))
        self.last_display = time.perf_counter() - start
        self.query_one("#label", Static).update(f"plot {self.current + 1}/{len(self.plots)}")
        width, height = self.pane_pixels()
        if (plot.width, plot.height) != (width, height):
            self.ask_render()

    def ask_render(self) -> None:
        """Ask the worker to re-render the current plot at the pane's size (once per size)."""
        if not 0 <= self.current < len(self.plots) or self.busy:
            return
        plot = self.plots[self.current]
        if plot.generation != self.generation:
            return  # the worker that made it is gone
        width, height = self.pane_pixels()
        wanted = (plot.index, width, height)
        if (plot.width, plot.height) == (width, height) or self.render_asked == wanted:
            return
        self.render_asked = wanted
        self.events.append({"kind": "ask_render", "width": width, "height": height})
        self.send({"kind": "render", "plot": plot.index, "width": width, "height": height})

    def on_resize(self, event: events.Resize) -> None:
        if self.resize_timer is not None:
            self.resize_timer.cancel()
        self.resize_timer = asyncio.get_running_loop().call_later(_RESIZE_PAUSE, self.ask_render)

    def action_previous(self) -> None:
        if self.current > 0:
            self.current -= 1
            self.show_current()

    def action_next(self) -> None:
        if self.current < len(self.plots) - 1:
            self.current += 1
            self.show_current()

    @on(Button.Pressed)
    async def pressed(self, event: Button.Pressed) -> None:
        actions = {
            "previous": self.action_previous,
            "next": self.action_next,
            "interrupt": self.action_interrupt,
            "layer": self.switch_layer,
        }
        result = actions[str(event.button.id)]()
        if asyncio.iscoroutine(result):
            await result

    async def switch_layer(self) -> None:
        """Swap the image layer between ``KittyImage`` and textual-image (to compare them)."""
        old = self.query_one("#plot")
        if isinstance(old, KittyImage):
            old.clear()
        else:
            _set_textual_image(old, None)
        self.layer = "textual-image" if self.layer == "kitty" else "kitty"
        await old.remove()
        await self.query_one("#pane").mount(_image_widget(self.layer), before="#controls")
        self.query_one("#layer", Button).label = self.layer
        self.call_after_refresh(self.show_current)

    # --- status ----------------------------------------------------------------

    def update_status(self) -> None:
        """Show the worker's state, memory, and the last timings."""
        pids = [os.getpid()] + ([self.process.pid] if self.process else [])
        memory = _rss_megabytes(pids)
        state = "busy" if self.busy else "idle"
        app_mb, worker_mb = memory.get(pids[0], 0), memory.get(pids[-1], 0)
        self.query_one("#status", Static).update(
            f" worker {state} · app {app_mb:.0f} MB · worker {worker_mb:.0f} MB"
            f" · run {self.last_run:.2f}s · render {self.last_render * 1000:.0f} ms"
            f" · display {self.last_display * 1000:.0f} ms · {self.pane_pixels()} px"
            "   Ctrl-C interrupt · F2/F3 plots · Ctrl-Q quit"
        )

    async def action_quit(self) -> None:
        """Free the Kitty image in the terminal, then quit."""
        with contextlib.suppress(Exception):
            widget = self.query_one("#plot")
            if isinstance(widget, KittyImage):
                widget.clear()
            else:
                _set_textual_image(widget, None)
        self.exit()

    async def on_unmount(self) -> None:
        self.stopping = True
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()


def _rss_megabytes(pids: list[int]) -> dict[int, float]:
    """Return the resident memory of ``pids`` in MB (``ps``; empty when it fails)."""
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


def main() -> None:
    """Run the workspace spike in this terminal."""
    import textual_image.widget  # noqa: F401  # probes the terminal before Textual owns stdin

    Workspace(demo="--demo" in sys.argv[1:]).run()
