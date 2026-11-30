"""The workspace's kernel: runs code in its own namespace and renders plots (stdlib only).

Started by the app as ``python -m ggrust._workspace.worker <fd>`` with one end of a
socket pair. It runs one request at a time:

- ``run`` (``code``, ``width``, ``height``): runs a block; streams ``stream`` messages
  (stdout/stderr text), sends a ``plot`` message with PNG bytes for every plot value
  of a top-level expression, then ``done`` (``repr`` of the last value, ``error``
  traceback text or None, ``seconds``).
- ``render`` (``plot``, ``width``, ``height``): re-renders a plot it holds, answered
  by a ``plot`` message (or ``done`` with an ``error``).

SIGINT interrupts running code (``KeyboardInterrupt``), never a message being sent.
This module does not know the UI.
"""

import ast
import io
import os
import signal
import socket
import sys
import textwrap
import threading
import time
import traceback
import warnings

from ggrust._workspace import protocol

SCALE = 2.0  # device pixels per layout pixel, as in the current pane
_SHOW = "__ggrust_show__"


class _Worker:
    """The worker's state: the connection, the user namespace and the plots it made."""

    def __init__(self, connection: socket.socket) -> None:
        self.connection = connection
        self.namespace: dict[str, object] = {"__name__": "__main__"}
        self.plots: list[object] = []
        self.last: object = None
        self.size = (800, 600)
        self.running = False  # SIGINT interrupts only while user code runs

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

    def render(self, index: int, width: int, height: int) -> None:
        """Render plot ``index`` at ``width`` x ``height`` device pixels and send it."""
        plot = self.plots[index]
        start = time.perf_counter()
        buffer = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            plot.to_png(  # ty: ignore[unresolved-attribute]
                buffer, w=width / SCALE, h=height / SCALE, unit="px", scale=SCALE
            )
        header: protocol.Header = {
            "kind": "plot",
            "plot": index,
            "width": width,
            "height": height,
            "render_seconds": time.perf_counter() - start,
        }
        self.send(header, buffer.getvalue())

    def show(self, value: object) -> None:
        """Record the value of a top-level expression; send it to the pane when a plot."""
        from ggrust.plot.core import PlotSpec
        from ggrust.plot.subplots import SupPlotsSpec

        self.last = value  # a later None hides an earlier value, as in the REPL
        if isinstance(value, PlotSpec | SupPlotsSpec):
            self.plots.append(value)
            try:
                self.render(len(self.plots) - 1, *self.size)
            except BaseException:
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
            source = textwrap.dedent(code)
            module = _show_every_expression(ast.parse(source, "<console>", "exec"))
            self.running = True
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
        try:
            shown = None if self.last is None else repr(self.last)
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

    def serve(self) -> None:
        """Answer requests until the app closes the connection."""
        signal.signal(signal.SIGINT, self.interrupt)
        self.namespace[_SHOW] = self.show
        exec("from ggrust import *\nfrom ggrust.data import *", self.namespace)
        self.send({"kind": "ready"})
        while True:
            try:
                header, _ = protocol.receive(self.connection)
            except (EOFError, protocol.ProtocolError):
                return
            self.handle(header)

    def handle(self, header: protocol.Header) -> None:
        """Run one request."""
        kind = header.get("kind")
        width, height = header.get("width"), header.get("height")
        if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
            self.size = (width, height)
        if kind == "run":
            self.run(str(header.get("code", "")))
        elif kind == "render":
            index = header.get("plot")
            if isinstance(index, int) and 0 <= index < len(self.plots):
                try:
                    self.render(index, *self.size)
                except Exception as caught:
                    self.send({"kind": "done", "repr": None, "error": _traceback(caught)})
        else:
            self.send({"kind": "done", "repr": None, "error": f"unknown request {kind!r}"})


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
    """Format ``error`` without the worker's own frames."""
    frames = traceback.extract_tb(error.__traceback__)
    user = [frame for frame in frames if frame.filename == "<console>"]
    lines = ["Traceback (most recent call last):\n", *traceback.format_list(user)] if user else []
    return "".join(lines + traceback.format_exception_only(error)).rstrip()


def main() -> None:
    """Serve the app on the socket whose file descriptor is the first argument."""
    connection = socket.socket(fileno=int(sys.argv[1]))
    threading.Thread(target=_exit_with_parent, args=(os.getppid(),), daemon=True).start()
    _Worker(connection).serve()


def _exit_with_parent(parent: int) -> None:
    """Exit when the app is gone (killed, window closed), even while user code runs."""
    while os.getppid() == parent:
        time.sleep(0.5)
    os._exit(0)


if __name__ == "__main__":
    main()
