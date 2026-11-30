"""The terminal plot pane (``ggrust._workspace.classic.viewer``): unit tests and pty-driven runs.

The pty tests start a real pane as a child process on a pseudo-terminal, send it
plots over its socket and read what it writes. A reader thread drains the pty
the whole time, or the pane would block writing large Kitty escapes.
"""

from __future__ import annotations

import fcntl
import itertools
import os
import pickle
import re
import socket
import stat
import struct
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if sys.platform == "win32":  # pragma: no cover
    pytest.skip("the plot pane needs POSIX ttys and Unix sockets", allow_module_level=True)

import pty

from ggrust._workspace.classic import viewer as _viewer
from ggrust._workspace.pane_pages import Page

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from ggrust.plot.core import PlotSpec

# The reader threads make pytest multi-threaded; each forked child only calls execve.
pytestmark = pytest.mark.filterwarnings("ignore:This process .* is multi-threaded")

_COUNTER = itertools.count()
_ROOT = Path(__file__).resolve().parent.parent


def _short_socket() -> str:
    """A short, unused socket path (AF_UNIX paths are capped at about 104 bytes)."""
    path = f"/tmp/ggr-t-{os.getpid()}-{next(_COUNTER)}.sock"
    Path(path).unlink(missing_ok=True)
    return path


def _plot(title: str | None = None) -> PlotSpec:
    from ggrust import aes, geom_point, ggplot, ggtitle

    plot = ggplot({"x": [1.0, 2.0, 3.0], "y": [3.0, 1.0, 2.0]}, aes("x", "y")) + geom_point()
    return plot + ggtitle(title) if title is not None else plot


def _wait(condition: Callable[[], bool], timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


class _Pane:
    """A plot pane running on a pty, with a thread that keeps reading its output."""

    def __init__(
        self,
        socket_file: str | None,
        size: tuple[int, int, int, int] = (30, 100, 1000, 600),
        environment: dict[str, str] | None = None,
    ) -> None:
        env = dict(os.environ, BROWSER="true", TERM="xterm-kitty", **(environment or {}))
        env.pop("GGRUST_VIEWER_SOCKET", None)
        if socket_file is not None:
            env["GGRUST_VIEWER_SOCKET"] = socket_file
        self.socket = socket_file
        pid, fd = pty.fork()
        if pid == 0:  # child: become the pane
            try:
                os.chdir(_ROOT)
                os.execve(
                    sys.executable,
                    [sys.executable, "-m", "ggrust._workspace.classic.viewer", "dark"],
                    env,
                )
            finally:
                os._exit(127)
        self.pid, self.fd = pid, fd
        self.resize(*size)
        self.output = b""
        self.status: int | None = None
        self.lock = threading.Lock()
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self) -> None:
        while True:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                return
            if not data:
                return
            with self.lock:
                self.output += data

    def text(self) -> bytes:
        with self.lock:
            return self.output

    def resize(self, rows: int, columns: int, width: int, height: int) -> None:
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, width, height))

    def type(self, data: bytes) -> None:
        os.write(self.fd, data)

    def alive(self) -> bool:
        if self.status is not None:
            return False
        pid, status = os.waitpid(self.pid, os.WNOHANG)
        if pid == 0:
            return True
        self.status = status
        return False

    def ready(self) -> bool:
        return b"waiting for a plot" in self.text()

    def images(self) -> int:
        return self.text().count(b"a=T")

    def stop(self) -> None:
        if self.alive():
            os.kill(self.pid, 9)
            os.waitpid(self.pid, 0)
            self.status = -9
        os.close(self.fd)


@pytest.fixture
def pane_factory() -> Iterator[Callable[..., _Pane]]:
    panes: list[_Pane] = []

    def start(socket_file: str | None = "new", **options: object) -> _Pane:
        path = _short_socket() if socket_file == "new" else socket_file
        pane = _Pane(path, **options)  # type: ignore[arg-type]
        panes.append(pane)
        assert _wait(pane.ready), pane.text()[-500:]
        return pane

    yield start
    for pane in panes:
        pane.stop()
        if pane.socket:
            Path(pane.socket).unlink(missing_ok=True)


def _send_to(path: str, plot: object) -> bool:
    previous = os.environ.get("GGRUST_VIEWER_SOCKET")
    os.environ["GGRUST_VIEWER_SOCKET"] = path
    try:
        return _viewer.send(plot)  # type: ignore[arg-type]
    finally:
        if previous is None:
            os.environ.pop("GGRUST_VIEWER_SOCKET")
        else:
            os.environ["GGRUST_VIEWER_SOCKET"] = previous


def _raw_send(path: str, data: bytes) -> None:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.connect(path)
        connection.sendall(data)


# --- unit tests -----------------------------------------------------------------------------


def test_clean_label_strips_control_characters() -> None:
    assert _viewer._clean_label("A\x1b]0;PWNED\x07B") == "A]0;PWNEDB"
    assert _viewer._clean_label("a\x9bb\x7fc") == "abc"  # C1 CSI and DEL
    assert _viewer._clean_label("two\n  lines") == "two lines"


def test_cells_counts_wide_characters_twice() -> None:
    assert _viewer._cells("abc") == 3
    assert _viewer._cells("東京") == 4  # Tokyo in kanji
    assert _viewer._cells("é") == 1  # combining accent
    assert _viewer._cut("東京", 3) == "東"


def _visible_lines(frame: str) -> list[str]:
    import re

    return [re.sub(r"\x1b\[[0-9;]*m", "", line) for line in re.split(r"\x1b\[\d+;1H", frame)[1:]]


@pytest.mark.parametrize("columns", [3, 4, 5, 6, 8, 12, 40])
@pytest.mark.parametrize("title", ["plot 1/1", "plot 1/1 · 東京の天気"])
def test_frame_edges_are_exactly_the_pane_width(columns: int, title: str) -> None:
    lines = _visible_lines(_viewer._frame(4, columns, title))
    assert len(lines) == 4
    for line in lines:
        assert _viewer._cells(line) == columns, (columns, line)


def test_frame_drops_escapes_from_titles() -> None:
    frame = _viewer._frame(5, 60, "plot 1/1 · A\x1b]0;PWNED\x07B")
    assert "\x1b]" not in frame
    assert "\x07" not in frame
    assert "A]0;PWNEDB" in frame


def test_split_keys_handles_batched_and_split_input() -> None:
    assert _viewer._split_keys("hq") == (["h", "q"], "")
    assert _viewer._split_keys("\x1b[D\x1b[D") == (["\x1b[D", "\x1b[D"], "")
    assert _viewer._split_keys("h\x1b") == (["h"], "\x1b")
    assert _viewer._split_keys("\x1b[") == ([], "\x1b[")
    assert _viewer._split_keys("\x1bq") == (["\x1b", "q"], "")
    reader = _viewer._KeyReader()
    assert reader.feed(b"\x1b") == []
    assert reader.feed(b"[Dl") == ["\x1b[D", "l"]


def test_alt_keys_do_not_hold_back_later_keys() -> None:
    for alt in ("\x1bX", "\x1bP", "\x1b_", "\x1b]"):
        tokens, pending = _viewer._split_keys(alt + "q")
        assert tokens[-1] == "q", alt
        assert pending == ""


def test_clean_label_strips_format_characters() -> None:
    assert _viewer._clean_label("\u202eabc") == "abc"
    assert "\u202e" not in _viewer._frame(3, 12, "\u202eabc")


def test_empty_socket_variable_uses_the_private_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GGRUST_VIEWER_SOCKET", "")
    assert _viewer.socket_path() == _viewer._runtime_directory() / "viewer.sock"


def test_listen_keeps_a_socket_it_cannot_check(monkeypatch: pytest.MonkeyPatch) -> None:
    path = Path(_short_socket())
    holder = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    holder.bind(str(path))
    holder.close()

    def refuse(self: socket.socket, address: str) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    try:
        with pytest.raises(_viewer.PaneError, match="could not check the socket"):
            _viewer._listen(path)
        assert path.exists()
    finally:
        path.unlink(missing_ok=True)


def test_key_reader_swallows_split_osc_replies() -> None:
    reader = _viewer._KeyReader()
    reply = b"\x1b]11;rgb:ffff/ffff/ffff\x1b\\"
    assert reader.feed(reply[:7]) == []
    tokens = reader.feed(reply[7:] + b"h")
    assert tokens == [reply.decode(), "h"]
    viewer = _viewer._Viewer()
    assert viewer.key(tokens[0]) is True  # an OSC reply is no key


def test_load_plot_rejects_junk_and_non_plots() -> None:
    with pytest.raises(_viewer.MessageError, match="not a pickled plot"):
        _viewer._load_plot(b"junk!")
    with pytest.raises(_viewer.MessageError, match="expected a PlotSpec or SupPlotsSpec, got dict"):
        _viewer._load_plot(pickle.dumps({"a": 1}))
    assert _viewer._title(_viewer._load_plot(pickle.dumps(_plot("hi")))) == "hi"


def test_open_in_browser_files_are_removed_at_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(_viewer.webbrowser, "open", lambda url: opened.append(url) or True)
    monkeypatch.setattr(_viewer._Viewer, "write_footer", lambda self: None)
    viewer = _viewer._Viewer()
    viewer.pages, viewer.index = [Page("plot", "", plot=_plot())], 0
    viewer.open_in_browser()
    directory = viewer.html_directory
    assert directory is not None
    assert (directory / "plot-1.html").exists()
    assert opened == [(directory / "plot-1.html").as_uri()]
    viewer.cleanup()
    assert not directory.exists()


def test_workspace_quotes_python_and_gives_each_window_a_socket(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    scripts: list[str] = []
    runtime = Path(f"/tmp/ggr-t-{os.getpid()}-ws")
    monkeypatch.setattr(_viewer, "_runtime_directory", lambda: runtime)
    monkeypatch.setattr(_viewer.sys, "executable", "/opt/my python/bin/python3")
    monkeypatch.setattr(
        _viewer.subprocess, "run", lambda command, check: scripts.append(command[2])
    )
    try:
        _viewer.workspace()
        _viewer.workspace()
        assert "'/opt/my python/bin/python3' -q" in scripts[0]
        assert "'/opt/my python/bin/python3' -m ggrust._workspace.classic.viewer" in scripts[0]
        sockets = [script.split("GGRUST_VIEWER_SOCKET=")[1].split('"')[0] for script in scripts]
        assert sockets[0] != sockets[1]
        assert all(len(path) < 104 for path in sockets)
        assert stat.S_IMODE(runtime.stat().st_mode) == 0o700
        startup = runtime / "startup.py"
        assert stat.S_IMODE(startup.stat().st_mode) == 0o600
        assert "from ggrust._workspace.classic.pane_repl import" in startup.read_text()
    finally:
        for file in runtime.glob("*"):
            file.unlink()
        runtime.rmdir()


def test_private_directory_refuses_a_symlink(monkeypatch: pytest.MonkeyPatch) -> None:
    target = Path(f"/tmp/ggr-t-{os.getpid()}-target")
    link = Path(f"/tmp/ggr-t-{os.getpid()}-link")
    target.mkdir(exist_ok=True)
    link.unlink(missing_ok=True)
    link.symlink_to(target)
    monkeypatch.setattr(_viewer, "_runtime_directory", lambda: link)
    try:
        with pytest.raises(_viewer.PaneError, match="not a directory owned by you"):
            _viewer._private_directory()
    finally:
        link.unlink()
        target.rmdir()


def _bound_socket(path: Path) -> None:
    holder = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    holder.bind(str(path))
    holder.close()


def _private_runtime(name: str) -> Path:
    directory = Path(f"/tmp/ggr-t-{os.getpid()}-{name}")
    directory.mkdir(mode=0o700, exist_ok=True)
    directory.chmod(0o700)
    return directory


def _remove_tree(directory: Path) -> None:
    for file in directory.iterdir():
        file.unlink()
    directory.rmdir()


def test_runtime_directory_prefers_an_own_xdg_runtime_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert _viewer._runtime_directory() == tmp_path / "ggrust"
    for unusable in ("", "relative/path", str(tmp_path / "missing")):
        monkeypatch.setenv("XDG_RUNTIME_DIR", unusable)
        assert _viewer._runtime_directory().name == f"ggrust-{os.getuid()}"
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(os, "getuid", lambda: os.geteuid() + 1)  # someone else's directory
    assert _viewer._runtime_directory().name == f"ggrust-{os.geteuid() + 1}"


def test_client_accepts_its_own_private_socket_and_reports_no_pane() -> None:
    directory = _private_runtime("own")
    try:
        assert _viewer._check_socket(directory / "viewer.sock", private=True) is False
        _bound_socket(directory / "viewer.sock")
        assert _viewer._check_socket(directory / "viewer.sock", private=True) is True
    finally:
        _remove_tree(directory)


def test_client_refuses_a_private_directory_open_to_others() -> None:
    directory = _private_runtime("open")
    try:
        _bound_socket(directory / "viewer.sock")
        directory.chmod(0o755)
        with pytest.raises(_viewer.UnsafeSocketError, match=r"mode 0700.*mode 755"):
            _viewer._check_socket(directory / "viewer.sock", private=True)
    finally:
        _remove_tree(directory)


def test_client_refuses_a_foreign_directory_and_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    directory = _private_runtime("foreign")
    try:
        _bound_socket(directory / "viewer.sock")
        monkeypatch.setattr(os, "getuid", lambda: os.geteuid() + 1)  # as if it were not ours
        with pytest.raises(_viewer.UnsafeSocketError, match="not a directory of your own"):
            _viewer._check_socket(directory / "viewer.sock", private=True)
        socket_file = Path(_short_socket())  # /tmp is sticky: only the socket is checked
        _bound_socket(socket_file)
        try:
            with pytest.raises(_viewer.UnsafeSocketError, match="not a socket of your own"):
                _viewer._check_socket(socket_file, private=False)
        finally:
            socket_file.unlink()
    finally:
        _remove_tree(directory)


def test_client_refuses_a_file_that_is_no_socket_and_a_shared_directory() -> None:
    directory = _private_runtime("shared")
    try:
        (directory / "viewer.sock").write_text("not a socket")
        with pytest.raises(_viewer.UnsafeSocketError, match="not a socket of your own"):
            _viewer._check_socket(directory / "viewer.sock", private=True)
        directory.chmod(0o777)  # writable by everyone and not sticky
        with pytest.raises(_viewer.UnsafeSocketError, match="written by other users"):
            _viewer._check_socket(directory / "viewer.sock", private=False)
    finally:
        directory.chmod(0o700)
        _remove_tree(directory)


def test_request_refuses_an_unsafe_socket_without_connecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    directory = _private_runtime("request")
    try:
        _bound_socket(directory / "viewer.sock")
        directory.chmod(0o750)
        monkeypatch.delenv("GGRUST_VIEWER_SOCKET", raising=False)
        monkeypatch.setattr(_viewer, "_runtime_directory", lambda: directory)

        def connect(self: socket.socket, address: str) -> None:
            raise AssertionError("connected to an unsafe socket")

        monkeypatch.setattr(socket.socket, "connect", connect)
        with pytest.raises(_viewer.UnsafeSocketError):
            _viewer.request("control", ("state", None))
    finally:
        directory.chmod(0o700)
        _remove_tree(directory)


def test_paths_where_no_socket_can_be_mean_no_pane(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("")
    assert _viewer._check_socket(tmp_path / "file" / "viewer.sock", private=False) is False
    long_name = tmp_path / ("x" * 300) / "viewer.sock"
    assert _viewer._check_socket(long_name, private=False) is False


def test_request_refuses_a_socket_swapped_after_the_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    directory = _private_runtime("swap")
    try:
        _bound_socket(directory / "viewer.sock")
        monkeypatch.setenv("GGRUST_VIEWER_SOCKET", str(directory / "viewer.sock"))

        def connect_then_swap(self: socket.socket, address: str) -> None:
            Path(address).unlink()  # the pane went away; someone else's socket is there now
            _bound_socket(Path(address))

        monkeypatch.setattr(socket.socket, "connect", connect_then_swap)
        with pytest.raises(_viewer.UnsafeSocketError, match="changed while connecting"):
            _viewer.request("control", ("state", None))
    finally:
        _remove_tree(directory)


def test_plot_hook_reports_an_unsafe_socket_in_one_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from ggrust._workspace.classic import pane_repl as _pane_repl

    def unsafe(kind: str, body: object) -> None:
        raise _viewer.UnsafeSocketError("the socket is not yours")

    monkeypatch.setattr(_pane_repl, "request", unsafe)
    _pane_repl._report_plot(_plot())
    assert "not sent to the pane: the socket is not yours" in capsys.readouterr().out


def test_replies_never_allocate_from_a_size_they_name() -> None:
    import numpy as np

    class Sized:  # the attack form: a constructor called with a size, here a tiny one
        def __init__(self, build: Callable[..., object], *arguments: object) -> None:
            self.build, self.arguments = build, arguments

        def __reduce__(self) -> tuple[Callable[..., object], tuple[object, ...]]:
            return (self.build, self.arguments)

    sized = (Sized(bytearray, 8), Sized(np.ndarray, (8,)))
    # Tiny sizes: the refusal is by name, before anything is built.
    for value in (*sized, np.array([None, 1], dtype=object), np.arange(4)[::2]):
        reply = _viewer._load_reply(pickle.dumps(_viewer.Reply(value=value)))
        assert reply is not None and reply.value is None and reply.error is not None
    for name in (("builtins", "bytearray"), ("numpy", "ndarray")):
        assert name not in _viewer._REPLY_GLOBALS
    assert not [name for name in _viewer._REPLY_GLOBALS if name[1] == "_reconstruct"]
    kept = _viewer._load_reply(pickle.dumps(_viewer.Reply(value=np.arange(4.0))))
    assert kept is not None and kept.error is None and list(kept.value) == [0, 1, 2, 3]


def test_request_does_not_read_a_reply_longer_than_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    directory = _private_runtime("long-reply")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        server.bind(str(directory / "viewer.sock"))
        server.listen()

        def answer() -> None:
            connection, _ = server.accept()
            with connection:
                connection.sendall(struct.pack(">Q", _viewer._MAX_REPLY + 1) + b"x" * 64)

        thread = threading.Thread(target=answer, daemon=True)
        thread.start()
        monkeypatch.setenv("GGRUST_VIEWER_SOCKET", str(directory / "viewer.sock"))
        assert _viewer.request("control", ("state", None), timeout=5) is None
        thread.join(5)
    finally:
        server.close()
        _remove_tree(directory)


def test_replies_only_unpickle_plots_and_plain_values() -> None:
    import datetime

    import polars as pl
    from ggrust import theme_bw

    class Payload:
        def __reduce__(self) -> tuple[object, tuple[str]]:
            return (os.system, ("echo unsafe",))

    plot = _plot("kept") + theme_bw()
    for value in (plot, {"size": (1.0, 2.0), "style": "dark"}, pl.DataFrame({"x": [1]})):
        reply = _viewer._load_reply(pickle.dumps(_viewer.Reply(1, 1, None, value)))
        assert reply is not None and reply.error is None
        assert type(reply.value) is type(value)
    dated = _viewer.Reply(value=[datetime.date(2020, 1, 1)])
    assert _viewer._load_reply(pickle.dumps(dated)) == dated
    refused = _viewer._load_reply(pickle.dumps(_viewer.Reply(value=Payload())))
    assert refused is not None and refused.value is None
    assert refused.error is not None and "system, which the REPL does not take" in refused.error
    refused = _viewer._load_reply(pickle.dumps(_viewer.Reply(value=_viewer._Viewer)))
    assert refused is not None and "ggrust._workspace.classic.viewer._Viewer" in (
        refused.error or ""
    )
    assert _viewer._load_reply(b"junk") is None
    assert _viewer._load_reply(pickle.dumps(("not", "a reply"))) is None


# --- pty tests ------------------------------------------------------------------------------


def test_pane_draws_a_framed_plot(pane_factory: Callable[..., _Pane]) -> None:
    pane = pane_factory()
    assert pane.socket is not None
    assert _send_to(pane.socket, _plot("Fuel use"))
    assert _wait(lambda: pane.images() >= 1)
    assert b"plot 1/1 \xc2\xb7 Fuel use" in pane.text()
    assert b"\x1b[?1049h\x1b[?7l" in pane.text()  # alternate screen, no autowrap
    assert stat.S_IMODE(os.stat(pane.socket).st_mode) == 0o600


def test_idle_client_does_not_freeze_the_pane(pane_factory: Callable[..., _Pane]) -> None:
    pane = pane_factory()
    assert pane.socket is not None
    idle = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    idle.connect(pane.socket)
    try:
        started = time.monotonic()
        result: list[bool] = []
        sender = threading.Thread(target=lambda: result.append(_send_to(pane.socket, _plot())))
        sender.start()
        assert _wait(lambda: pane.images() >= 1, timeout=_viewer._RECEIVE_TIMEOUT + 15)
        assert time.monotonic() - started < _viewer._RECEIVE_TIMEOUT + 10
        sender.join(10)
        assert result == [True]
        assert b"timed out" in pane.text()
    finally:
        idle.close()


def test_huge_length_header_is_refused(pane_factory: Callable[..., _Pane]) -> None:
    pane = pane_factory()
    assert pane.socket is not None
    _raw_send(pane.socket, struct.pack(">Q", 2**63))
    assert _wait(lambda: b"refused a" in pane.text())
    assert _send_to(pane.socket, _plot())
    assert _wait(lambda: pane.images() >= 1)


def test_bad_payloads_do_not_kill_the_pane(pane_factory: Callable[..., _Pane]) -> None:
    pane = pane_factory()
    assert pane.socket is not None
    _raw_send(pane.socket, struct.pack(">Q", 5) + b"junk!")
    assert _wait(lambda: b"not a pickled plot" in pane.text())
    payload = pickle.dumps({"not": "a plot"})
    _raw_send(pane.socket, struct.pack(">Q", len(payload)) + payload)
    assert _wait(lambda: b"got dict" in pane.text())
    _raw_send(pane.socket, struct.pack(">Q", 100) + b"short")  # hangs up mid-message
    assert _wait(lambda: b"hung up" in pane.text())
    assert pane.alive()
    assert _send_to(pane.socket, _plot())
    assert _wait(lambda: pane.images() >= 1)
    assert pane.alive()


def test_title_escapes_do_not_reach_the_terminal(pane_factory: Callable[..., _Pane]) -> None:
    pane = pane_factory()
    assert pane.socket is not None
    assert _send_to(pane.socket, _plot("A\x1b]0;PWNED\x07B"))
    assert _wait(lambda: pane.images() >= 1)
    assert b"]0;PWNEDB" in pane.text()
    assert b"\x1b]0;PWNED" not in pane.text()


def test_batched_and_split_keys_page_the_history(pane_factory: Callable[..., _Pane]) -> None:
    pane = pane_factory()
    assert pane.socket is not None
    for number in range(3):
        assert _send_to(pane.socket, _plot(f"p{number}"))
    assert _wait(lambda: b"plot 3/3" in pane.text())

    def after(action: bytes, marker: bytes) -> None:
        start = len(pane.text())
        pane.type(action)
        assert _wait(lambda: marker in pane.text()[start:]), (action, pane.text()[start:][-300:])

    after(b"hh", b"plot 1/3")
    after(b"\x1b[C\x1b[C", b"plot 3/3")
    pane.type(b"\x1b")  # an arrow split across two reads
    time.sleep(0.3)
    after(b"[D", b"plot 2/3")
    pane.type(b"\x1b]11;rgb:0000/0000/0000\x07")  # a late OSC 11 reply is no key
    after(b"lq", b"plot 3/3")
    assert _wait(lambda: not pane.alive())


def test_pane_renders_without_a_pixel_size(pane_factory: Callable[..., _Pane]) -> None:
    pane = pane_factory(size=(30, 100, 0, 0))
    assert pane.socket is not None
    assert _send_to(pane.socket, _plot())
    assert _wait(lambda: pane.images() >= 1)
    assert b"could not draw" not in pane.text()


def test_second_pane_refuses_a_live_socket(pane_factory: Callable[..., _Pane]) -> None:
    first = pane_factory()
    assert first.socket is not None
    second = _Pane(first.socket)
    try:
        assert _wait(lambda: not second.alive())
        assert b"already running" in second.text()
    finally:
        second.stop()
    assert _send_to(first.socket, _plot())  # the first pane still has its socket
    assert _wait(lambda: first.images() >= 1)


def test_stale_socket_is_replaced(pane_factory: Callable[..., _Pane]) -> None:
    path = _short_socket()
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(path)
    stale.close()  # leaves the file, with nobody listening
    pane = pane_factory(path)
    assert _send_to(path, _plot())
    assert _wait(lambda: pane.images() >= 1)


def test_quitting_pane_leaves_a_newer_panes_socket(pane_factory: Callable[..., _Pane]) -> None:
    old = pane_factory()
    assert old.socket is not None
    Path(old.socket).unlink()  # as if someone else took the path over
    new = pane_factory(old.socket)
    old.type(b"q")
    assert _wait(lambda: not old.alive())
    assert Path(old.socket).exists()
    assert _send_to(old.socket, _plot())
    assert _wait(lambda: new.images() >= 1)


def test_default_socket_lives_in_a_private_directory(
    pane_factory: Callable[..., _Pane],
) -> None:
    temporary = Path(f"/tmp/ggr-t-{os.getpid()}-tmpdir")
    temporary.mkdir(exist_ok=True)
    try:
        environment = {"TMPDIR": str(temporary), "XDG_RUNTIME_DIR": ""}
        pane = pane_factory(None, environment=environment)
        directory = temporary / f"ggrust-{os.getuid()}"
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700
        assert stat.S_IMODE((directory / "viewer.sock").stat().st_mode) == 0o600
        pane.type(b"q")
        assert _wait(lambda: not pane.alive())
        assert not (directory / "viewer.sock").exists()
    finally:
        for file in temporary.rglob("*"):
            if not file.is_dir():
                file.unlink()
        for folder in sorted(temporary.rglob("*"), reverse=True):
            folder.rmdir()
        temporary.rmdir()


def test_pane_without_a_terminal_fails_cleanly() -> None:
    path = _short_socket()
    result = subprocess.run(
        [sys.executable, "-m", "ggrust._workspace.classic.viewer", "dark"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env=dict(os.environ, GGRUST_VIEWER_SOCKET=path),
        cwd=_ROOT,
        timeout=60,
        check=False,
    )
    assert result.returncode != 0
    assert "needs a terminal" in result.stderr
    assert not Path(path).exists()


# --- pages, messages and the REPL side ------------------------------------------

_SGR = re.compile(r"\x1b\[[0-9;]*m")


def _plain(line: str) -> str:
    return _SGR.sub("", line)


def _request(path: str, kind: str, body: object) -> _viewer.Reply | None:
    previous = os.environ.get("GGRUST_VIEWER_SOCKET")
    os.environ["GGRUST_VIEWER_SOCKET"] = path
    try:
        return _viewer.request(kind, body, timeout=20)  # type: ignore[arg-type]
    finally:
        if previous is None:
            os.environ.pop("GGRUST_VIEWER_SOCKET")
        else:
            os.environ["GGRUST_VIEWER_SOCKET"] = previous


def test_table_lines_show_names_types_and_rows_within_the_width() -> None:
    import polars as pl
    from ggrust._workspace.pane_pages import table_lines

    frame = pl.DataFrame({"name": ["a", "bb", None], "value": [2.0, 0.5, 3.25], "n": [1, 2, 3]})
    page = Page("table", "frame", frame=frame, total_rows=3)
    lines = [_plain(line) for line in table_lines(page, 10, 40)]
    assert lines[0].split() == ["name", "value", "n"]
    assert lines[1].split() == ["str", "f64", "i64"]
    assert lines[3].split() == ["1", "a", "2.0", "1"]  # floats keep their decimal point
    assert "null" in lines[5]
    assert all(_viewer._cells(line) <= 40 for line in lines)
    narrow = [_plain(line) for line in table_lines(page, 10, 12)]
    assert all(_viewer._cells(line) <= 12 for line in narrow)


def test_table_columns_scroll_from_left() -> None:
    import polars as pl
    from ggrust._workspace.pane_pages import table_lines, visible_columns

    frame = pl.DataFrame({f"column_{index}": [index] for index in range(10)})
    page = Page("table", "wide", frame=frame, total_rows=1)
    shown = visible_columns(page, 40)
    assert shown.start == 0 and 0 < len(shown) < 10
    page.left = 5
    assert _plain(table_lines(page, 4, 40)[0]).split()[0] == "column_5"


def test_help_page_reflows_and_styles_a_numpy_docstring() -> None:
    from ggrust import geom_point
    from ggrust._workspace.pane_pages import help_text, text_lines

    title, text = help_text(geom_point)
    assert title == "geom_point"
    assert text.startswith("geom_point(mapping=None, *, data=None")  # no type hints
    lines = text_lines(text, 60)
    plain = [_plain(line) for line in lines]
    assert "Parameters" in plain and "----------" not in plain
    assert "\x1b[1mParameters" in lines[plain.index("Parameters")]
    assert any(line.startswith("mapping : ") for line in plain)
    assert all(_viewer._cells(line) <= 60 for line in plain)
    assert "\x1b" not in "".join(_plain(line) for line in text_lines("a\x1b]0;x\x07b", 20))


def test_open_call_finds_the_innermost_open_call() -> None:
    from ggrust._workspace.classic.pane_repl import _open_call

    assert _open_call("geom_point(") == "geom_point"
    assert _open_call("ggplot(mpg, aes('x', 'y')) + geom_point(size=2, ") == "geom_point"
    assert _open_call("ggplot(mpg, aes('x', ") == "aes"
    assert _open_call("x = [1, ") is None
    assert _open_call("print(1)") is None


def test_completer_offers_keywords_of_the_open_call() -> None:
    from ggrust import geom_point
    from ggrust._workspace.classic.pane_repl import _Completer

    namespace: dict[str, object] = {"geom_point": geom_point, "sample": 1}
    line = ""
    completer = _Completer(namespace, lambda: line)

    def matches(text: str) -> list[str]:
        found: list[str] = []
        while (match := completer.complete(text, len(found))) is not None:
            found.append(match)
        return found

    line = "geom_point(s"
    assert set(matches("s")) == {"stat=", "show_legend=", "sampling=", "size_unit="}
    line = "geom_point(sa"
    assert matches("sa") == ["sampling="]
    line = "geom_point(sam"
    assert "sample" not in matches("sam")  # a matching keyword wins
    line = "geom_point(x, sampl"
    assert matches("sampl") == ["sampling="]
    line = "samp"
    assert matches("samp") == ["sample"]  # outside a call: names as usual


def test_controls_change_the_pane_and_last_skips_failed_plots() -> None:
    viewer = _viewer._Viewer("dark")
    good = _plot("good")
    viewer.handle("plot", good)
    bad = ggplot_bad = _plot() + __import__("ggrust").aes(y="missing")
    reply = viewer.handle("plot", ggplot_bad)
    assert reply.error is not None and "missing" in reply.error
    assert reply.index == 2 and reply.total == 2
    assert viewer.handle("control", ("last", None)).value is good  # plot 2 failed
    del bad
    viewer.handle("control", ("style", "light"))
    assert viewer.style == "light"
    viewer.handle("control", ("size", (400, 300)))
    assert viewer.fixed_size == (400.0, 300.0)
    state = viewer.handle("control", ("state", None)).value
    assert isinstance(state, dict) and state["size"] == (400.0, 300.0)
    viewer.handle("control", ("size", None))
    assert viewer.fixed_size is None
    viewer.handle("control", ("clear", None))
    assert viewer.pages == [] and viewer.index == -1
    for body in [("style", "neon"), ("size", (0, 1)), ("nope", None), "junk"]:
        with pytest.raises(_viewer.MessageError):
            viewer.handle("control", body)


def test_pane_replies_with_page_numbers_and_shows_tables_and_help(
    pane_factory: Callable[..., _Pane],
) -> None:
    import polars as pl

    pane = pane_factory()
    assert pane.socket is not None
    first = _request(pane.socket, "plot", _plot("first"))
    assert first is not None and (first.index, first.total, first.error) == (1, 1, None)
    frame = pl.DataFrame({"species": ["Adelie", "Gentoo"] * 100, "mass": [3700.0, 5000.0] * 100})
    table = _request(pane.socket, "table", ("penguins", frame, 344))  # taller than the pane
    assert table is not None and table.index == 2
    assert _wait(lambda: b"data 2/2" in pane.text() and b"Adelie" in pane.text())
    assert _wait(lambda: b"344" in pane.text())
    help_page = _request(pane.socket, "text", ("geom_point", "geom_point()\n\nScatter points."))
    assert help_page is not None and help_page.index == 3
    assert _wait(lambda: b"help 3/3" in pane.text())
    pane.type(b"h")  # back to the table, then scroll it
    pane.type(b"j")
    assert _wait(lambda: b"rows 2-" in pane.text())
    refused = _request(pane.socket, "control", ("bogus", None))
    assert refused is not None and refused.error is not None and "unknown control" in refused.error
    assert pane.alive()


def test_divider_shows_number_failure_and_time_at_full_width(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ggrust._workspace.classic.pane_repl import divider

    monkeypatch.setenv("NO_COLOR", "1")
    line = divider(3, 0.24, failed=False, columns=40)
    assert line.startswith("╰─ 3 ") and line.endswith(" 0.24s ─")
    assert len(line) == 40
    assert "✗" in divider(4, 75.0, failed=True, columns=40)
    assert "1m 15s" in divider(4, 75.0, failed=True, columns=40)


def test_blocks_time_repl_code_only_and_skip_empty_lines(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from ggrust._workspace.classic.pane_repl import _Blocks

    monkeypatch.setenv("NO_COLOR", "1")
    blocks = _Blocks()
    blocks.audit("exec", (compile("x = 1", "startup.py", "exec"),))  # not typed: no block
    blocks.finish()
    blocks.audit("exec", (compile("pass", "<console>", "single"),))  # an empty line
    blocks.finish()
    assert capsys.readouterr().out == ""
    blocks.audit("exec", (compile("x = 1", "<python-input-0>", "single"),))
    blocks.audit("open", ("file", "r", 0))
    blocks.finish()
    assert "╰─ 1 " in capsys.readouterr().out
    blocks.finish()  # nothing ran since: no second divider
    assert capsys.readouterr().out == ""


# --- second bug-hunt round -------------------------------------------------------------------


def test_column_names_are_cleaned_of_escapes() -> None:
    import polars as pl
    from ggrust._workspace.pane_pages import table_lines

    frame = pl.DataFrame({"a\x1b]0;pwned\x07b": [1], "c‮d": [2]})
    lines = table_lines(Page("table", "t", frame=frame, total_rows=1), 6, 60)
    assert all("\x1b]" not in line and "\x07" not in line and "‮" not in line for line in lines)
    assert "a]0;pwnedb" in _plain(lines[0]) and "cd" in _plain(lines[0])


def test_column_widths_are_measured_only_for_columns_on_screen() -> None:
    import polars as pl
    from ggrust._workspace.pane_pages import table_lines

    frame = pl.DataFrame({f"column{i}": list(range(10_000)) for i in range(200)})
    page = Page("table", "t", frame=frame, total_rows=10_000)
    lines = table_lines(page, 10, 80)
    assert 0 < len(page.widths) < 20
    assert "column0" in _plain(lines[0])
    page.left = 150
    table_lines(page, 10, 80)
    assert 150 in page.widths and 100 not in page.widths


def _exchange(viewer: _viewer._Viewer, data: bytes) -> tuple[_viewer.Reply, Exception | None]:
    """Run ``viewer.receive`` on one end of a socket pair that ``data`` was sent into."""
    client, server = socket.socketpair()
    with client:
        client.sendall(data)
        failure: Exception | None = None
        try:
            viewer.receive(server)
        except Exception as error:
            failure = error
        client.settimeout(5)
        header = client.recv(8, socket.MSG_WAITALL)
        (length,) = struct.unpack(">Q", header)
        answer = b""
        while len(answer) < length:
            answer += client.recv(length - len(answer))
    return pickle.loads(answer), failure


def _framed(message: object) -> bytes:
    payload = pickle.dumps(message)
    return struct.pack(">Q", len(payload)) + payload


def test_refused_messages_still_get_a_reply() -> None:
    viewer = _viewer._Viewer("none")
    reply, failure = _exchange(viewer, _framed((_viewer._PROTOCOL, "nope", None)))
    assert isinstance(failure, _viewer.MessageError)
    assert reply.error is not None and "unknown message kind 'nope'" in reply.error
    reply, failure = _exchange(viewer, struct.pack(">Q", _viewer._MAX_PAYLOAD + 1))
    assert isinstance(failure, _viewer.MessageError)
    assert reply.error is not None and "refused" in reply.error


def test_a_page_that_fails_to_draw_is_taken_back_and_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    viewer = _viewer._Viewer("none")
    viewer.handle("text", ("first", "first()\n\nText."))

    def broken(page: Page, rows: int, cells: int) -> list[str]:
        raise RuntimeError("cannot lay it out")

    monkeypatch.setattr(_viewer, "table_lines", broken)
    import polars as pl

    message = (_viewer._PROTOCOL, "table", ("t", pl.DataFrame({"a": [1]}), 1))
    reply, failure = _exchange(viewer, _framed(message))
    assert isinstance(failure, RuntimeError)
    assert reply.error == "RuntimeError: cannot lay it out"
    assert [page.title for page in viewer.pages] == ["first"] and viewer.index == 0


@pytest.mark.parametrize(
    "size", [(float("inf"), 100), (100, float("nan")), (True, 100), (1e9, 1), (10**400, 5)]
)
def test_size_refuses_infinite_bool_and_huge_sides(size: tuple[float, float]) -> None:
    from ggrust._workspace.classic.pane_repl import Pane

    viewer = _viewer._Viewer("none")
    with pytest.raises(_viewer.MessageError, match=r"size\(\)"):
        viewer.handle("control", ("size", size))
    assert viewer.fixed_size is None
    expected = TypeError if any(isinstance(side, bool) for side in size) else ValueError
    with pytest.raises(expected, match=r"size\(\)"):
        Pane().size(*size)  # refused before anything is sent


def test_table_scrolling_stops_with_the_last_row_at_the_bottom() -> None:
    import polars as pl
    from ggrust._workspace.pane_pages import table_rows_on_screen

    viewer = _viewer._Viewer("none")
    viewer.handle("table", ("t", pl.DataFrame({"a": range(200)}), 200))
    end = 200 - table_rows_on_screen(viewer.inner_rows())
    viewer.key("G")
    assert viewer.page is not None and viewer.page.top == end
    viewer.key("j")
    viewer.key(" ")
    assert viewer.page.top == end
    viewer.handle("table", ("small", pl.DataFrame({"a": range(3)}), 3))
    viewer.key("G")
    viewer.key("j")
    assert viewer.page.top == 0  # it all fits: nothing to scroll


def test_completer_binds_methods_and_classmethods() -> None:
    from ggrust._workspace.classic.pane_repl import Pane, _Completer, _keywords

    class Maker:
        @classmethod
        def make(cls, first: int, second: int = 1) -> None: ...

        @staticmethod
        def build(third: int) -> None: ...

    namespace: dict[str, object] = {"pane": Pane(), "Maker": Maker, "maker": Maker()}
    completer = _Completer(namespace, lambda: "")
    assert _keywords(completer.lookup("pane.save")) == ["filename", "w", "h"]
    assert _keywords(completer.lookup("Maker.make")) == ["first", "second"]
    assert _keywords(completer.lookup("maker.make")) == ["first", "second"]
    assert _keywords(completer.lookup("maker.build")) == ["third"]


def test_show_runs_a_lazy_query_once(monkeypatch: pytest.MonkeyPatch) -> None:
    import polars as pl
    from ggrust._workspace.classic import pane_repl as _pane_repl

    runs: list[int] = []

    def count(frame: pl.DataFrame) -> pl.DataFrame:
        runs.append(1)
        return frame

    sent: list[object] = []
    monkeypatch.setattr(
        _pane_repl, "_ask", lambda kind, body: (sent.append(body), _viewer.Reply(1, 1))[1]
    )
    lazy = pl.LazyFrame({"a": range(50_000), "__ggrust_rows": 0}).map_batches(count)
    _pane_repl.Pane().show(lazy, name="lazy")
    title, frame, total = sent[0]  # type: ignore[misc]
    assert len(runs) == 1 and total == 50_000 and title == "lazy"
    assert frame.height == _viewer._MAX_TABLE_ROWS and frame.columns == ["a", "__ggrust_rows"]
    _pane_repl.Pane().show(pl.LazyFrame({"a": [1]}).filter(pl.col("a") > 5))
    assert sent[1][2] == 0  # type: ignore[index]


def test_open_call_ignores_strings_and_comments_and_typed_keywords_are_not_offered() -> None:
    from ggrust import geom_point
    from ggrust._workspace.classic.pane_repl import _Completer, _open_call

    assert _open_call('geom_point(label="(", s') == "geom_point"
    assert _open_call("geom_point(label=')', ") == "geom_point"
    assert _open_call('geom_point(label="a\\"(", ') == "geom_point"
    assert _open_call("geom_point(size=2,  # f(") == "geom_point"
    assert _open_call('geom_point(label="(') is None  # inside a string
    line = ""
    completer = _Completer({"geom_point": geom_point}, lambda: line)
    line = "geom_point(size=2, aes(stat=1), s"
    found: list[str] = []
    while (match := completer.complete("s", len(found))) is not None:
        found.append(match)
    assert "size=" not in found and "stat=" in found  # stat= was given to aes, not here


def test_text_wraps_by_cells_and_narrow_widths_keep_every_character() -> None:
    from ggrust._workspace.pane_pages import _cells, text_lines

    text = "sig()\n\n" + "日本語のテキスト " * 6
    for cells in (3, 5, 11, 30):
        lines = [_plain(line) for line in text_lines(text, cells)]
        assert all(_cells(line) <= cells for line in lines)
        assert "".join(lines[2:]).replace(" ", "") == "日本語のテキスト" * 6
    lines = [_plain(line) for line in text_lines("sig()\n\nhello wonderful world", 4)]
    assert "".join(lines[2:]).replace(" ", "") == "hellowonderfulworld"


def test_emoji_sequences_take_two_cells() -> None:
    from ggrust._workspace.pane_pages import _cells, _cut

    assert _cells("❤️") == 2  # heart with VS16
    assert _cells("\U0001f1f9\U0001f1f7") == 2  # a flag
    assert _cells("\U0001f469‍\U0001f4bb") == 2  # ZWJ sequence
    assert _cells("a❤b") == 3  # text presentation stays 1
    assert _cut("a\U0001f1f9\U0001f1f7b", 2) == "a"  # a flag is never split


def test_a_client_that_does_not_read_its_reply_does_not_stall_the_pane() -> None:
    client, server = socket.socketpair()
    data = b"x" * (32 << 20)
    started = time.monotonic()
    _viewer._send_reply(server, data)
    assert time.monotonic() - started < 0.5
    client.settimeout(10)
    received = 0
    while chunk := client.recv(1 << 20):
        received += len(chunk)
    client.close()
    assert received == len(data)  # the rest still arrives, from the background


def test_help_signature_stays_on_one_line_with_a_multiline_default() -> None:
    from ggrust._workspace.pane_pages import _blocks, help_text

    class Odd:
        def __repr__(self) -> str:
            return "Odd(\n  1\n)"

    def function(a: int, b: object = Odd(), c: str = "x  y") -> None:
        """Do it."""

    _, text = help_text(function)
    kind, _, signature = _blocks(text)[0]
    assert kind == "signature" and "function(a, b=Odd( 1 ), c='x  y')" in signature


def test_repl_gets_bare_names_and_help_falls_back_to_python(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import builtins

    from ggrust import geom_point
    from ggrust._workspace.classic.pane_repl import Pane, names

    assert "globals().update(_names(pane))" in _viewer._STARTUP
    pane = Pane()
    bound = names(pane)
    assert set(bound) == {"show", "help", "last", "save", "style", "size", "clear"}
    assert bound["show"] == pane.show and bound["clear"] == pane.clear
    import ggrust
    import ggrust.data

    exported = set(ggrust.__all__) | set(getattr(ggrust.data, "__all__", dir(ggrust.data)))
    assert not exported & set(bound)  # star imports never shadow them

    asked: list[tuple[object, ...]] = []
    monkeypatch.setattr(builtins, "help", lambda *target: asked.append(target))
    monkeypatch.setenv("GGRUST_VIEWER_SOCKET", str(tmp_path / "none.sock"))  # no pane
    bound["help"](geom_point)
    bound["help"]()
    assert asked == [(geom_point,), ()]
    shown: list[object] = []
    monkeypatch.setattr(Pane, "help", lambda self, target: shown.append(target))
    bound["help"](geom_point)
    assert shown == [geom_point] and len(asked) == 2  # a running pane gets it
    assert "help()" in repr(bound["help"])


def test_prompt_is_a_dim_marker_with_a_blank_continuation(monkeypatch: pytest.MonkeyPatch) -> None:
    from ggrust._workspace.classic import pane_repl as _pane_repl

    monkeypatch.setenv("NO_COLOR", "1")
    assert _pane_repl.prompts() == (_pane_repl._MARKER, "  ")
    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    first, continuation = _pane_repl.prompts()
    assert re.sub(r"\x01.*?\x02", "", first) == _pane_repl._MARKER and "\x1b[2m" in first
    assert continuation == "  "
    monkeypatch.setattr(sys, "ps1", ">>> ", raising=False)
    monkeypatch.setattr(sys, "ps2", "... ", raising=False)
    _pane_repl.install_prompt()
    assert ">>>" not in str(sys.ps1) and str(sys.ps2) == "  "


def test_dedent_block_removes_the_shared_indent_of_copied_lines() -> None:
    from ggrust._workspace.classic.pane_repl import dedent_block

    assert dedent_block("  x = 1\n  y = [1,\n       2]\n") == "x = 1\ny = [1,\n     2]\n"
    assert (
        dedent_block("\n   for i in range(2):\n       print(i)")
        == "\nfor i in range(2):\n    print(i)"
    )
    code = "if True:\n    x = 1\n"
    assert dedent_block(code) == code  # valid code is never changed
    assert dedent_block("x = '''\n  a\n'''") == "x = '''\n  a\n'''"
    assert dedent_block("") == ""


def test_console_runs_a_block_pasted_with_a_shared_indent() -> None:
    from ggrust._workspace.classic.pane_repl import _Console

    namespace: dict[str, object] = {}
    console = _Console(namespace)
    for line in ["  total = 0", "  for i in range(3):", "      total += i", ""]:
        console.push(line)
    assert namespace["total"] == 3


def test_new_repl_input_is_dedented(monkeypatch: pytest.MonkeyPatch) -> None:
    simple_interact = pytest.importorskip("_pyrepl.simple_interact")
    from ggrust._workspace.classic import pane_repl as _pane_repl

    seen: list[str] = []

    def read(more_lines: object, ps1: object, ps2: object) -> str:
        seen.append(str(more_lines("  if True:")))  # ty: ignore[call-non-callable]
        return "  a = 1\n  b = 2"

    monkeypatch.setattr(simple_interact, "multiline_input", read)
    assert _pane_repl.install_dedent()
    assert (
        simple_interact.multiline_input(lambda text: text.startswith("if"), "", "")
        == "a = 1\nb = 2"
    )
    assert seen == ["True"]  # the completeness check sees the dedented text


def test_new_repl_sends_every_plot_of_a_block(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    console_module = pytest.importorskip("_pyrepl.console")
    import builtins

    from ggrust import geom_bar, geom_line, geom_point, ggplot
    from ggrust._workspace.classic import pane_repl as _pane_repl

    sent: list[object] = []
    monkeypatch.setattr(_pane_repl, "_report_plot", sent.append)
    monkeypatch.setattr(sys, "displayhook", sys.displayhook)
    monkeypatch.setattr(builtins, "_", None, raising=False)
    monkeypatch.setattr(builtins, "__ggrust_send_plot__", None, raising=False)
    monkeypatch.setattr(
        console_module.InteractiveColoredConsole,
        "runsource",
        console_module.InteractiveColoredConsole.runsource,
    )
    _pane_repl.install_displayhook()
    assert _pane_repl.install_every_plot()

    first = ggplot() + geom_point()
    second = ggplot() + geom_line()
    third = ggplot() + geom_bar()
    namespace = {"first": first, "second": second, "third": third}
    console = console_module.InteractiveColoredConsole(namespace)
    console.runsource("first\nx = 1\n41 + 1\nsecond; third\nx")
    assert sent == [first, second, third]  # in order, each once
    assert capsys.readouterr().out == "1\n"  # other values: only the last is printed
    assert namespace["x"] == 1

    console.runsource("first\n1 / 0\nsecond")
    assert sent[-1] is first  # the block stops at the error, as before
    assert "line 2" in capsys.readouterr().err  # tracebacks keep their line numbers


def test_pane_style_replaces_the_text_colors_a_plot_sets() -> None:
    from ggrust import element_rect, element_text, flavor_darcula, gggrid, ggplot, theme

    text = element_text(color="#1f1f1f", family="Arial")
    plot = ggplot() + theme(
        text=text,
        axis_title_x=element_text(color="#3f3f3f"),
        panel_border=element_rect(color="red"),
    )
    dressed = _viewer.styled(plot, "dark").as_dict()["theme"]
    assert dressed["flavor"] == "high_contrast_dark"
    assert dressed["text"] == {"family": "Arial", "blank": False}  # the flavor's ink now
    assert "color" not in dressed["axis_title_x"]
    assert dressed["panel_border"]["color"] == "red"  # only text loses its color
    assert plot.as_dict()["theme"]["text"]["color"] == "#1f1f1f"  # the plot is unchanged

    own = plot + flavor_darcula()
    assert _viewer.styled(own, "dark") is own  # a plot with its own flavor stays as it is
    assert _viewer.styled(plot, "none") is plot

    grid = gggrid([plot, None, own]) + theme(title=element_text(color="#111111"))
    figures = _viewer.styled(grid, "light").as_dict()
    assert "color" not in figures["theme"]["title"]
    assert "color" not in figures["figures"][0]["theme"]["text"]
    assert figures["figures"][2]["theme"]["text"]["color"] == "#1f1f1f"  # its own flavor
    assert grid.as_dict()["theme"]["title"]["color"] == "#111111"
