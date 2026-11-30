"""The app's side of the kernel: starts the worker process and talks to it.

``Kernel`` starts ``python -m ggrust._workspace.worker`` on one end of a socket
pair, reads its messages in an asyncio task and hands each to a callback, sends
requests, interrupts (SIGINT, only while busy) and restarts it. Each worker gets a
new ``generation`` number, so messages and plots of a dead worker can be told
apart. The worker's own stderr goes to a temporary file, shown when it fails to
start. This module knows the message framing, not what the messages mean.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import IO

from ggrust._workspace import protocol

OnMessage = Callable[[protocol.Header, bytes, int], None]
_STDERR_TAIL = 2000  # characters of the worker's stderr shown when it fails to start


@dataclass(frozen=True)
class Exit:
    """How a worker ended.

    Attributes
    ----------
    generation : int
        Which worker it was.
    code : int
        Its exit code (negative: killed by that signal).
    ready : bool
        Whether it had said ``ready`` (False: it died while starting).
    stderr : str
        The end of its own error output (not the user's, which goes to the console).
    expected : bool
        True when the app stopped it (restart or quit).
    """

    generation: int
    code: int
    ready: bool
    stderr: str
    expected: bool


OnExit = Callable[[Exit], None]


class Kernel:
    """One worker process at a time, with the connection to it.

    Parameters
    ----------
    on_message : callable
        Called with ``(header, payload, generation)`` for every message.
    on_exit : callable
        Called with an ``Exit`` when a worker's connection closes.

    Attributes
    ----------
    generation : int
        The current worker's number (0 before the first start).
    busy : bool
        A request that answers with ``done`` is running.
    ready : asyncio.Event
        Set once the current worker said ``ready``.
    command : list of str
        How to start a worker; the socket's file descriptor is added at the end.
    environment : dict of str to str
        Variables added to the worker's environment (each start reads them again).
    """

    def __init__(self, on_message: OnMessage, on_exit: OnExit) -> None:
        self.on_message = on_message
        self.on_exit = on_exit
        self.process: subprocess.Popen[bytes] | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.generation = 0
        self.busy = False
        self.ready = asyncio.Event()
        self.started_at = 0.0
        self.command = [sys.executable, "-m", "ggrust._workspace.worker"]
        self.environment: dict[str, str] = {}
        self._stderr: IO[bytes] | None = None
        self._stopping: set[int] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def pid(self) -> int | None:
        """The worker's process id, or None."""
        return None if self.process is None else self.process.pid

    async def start(self) -> None:
        """Start a new worker and the task that reads its messages."""
        ours, theirs = socket.socketpair()
        self._stderr = tempfile.TemporaryFile()  # noqa: SIM115  # closed when the worker exits
        environment = dict(os.environ, PYTHONUNBUFFERED="1", **self.environment)
        self.process = subprocess.Popen(
            [*self.command, str(theirs.fileno())],
            pass_fds=(theirs.fileno(),),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=self._stderr,
            start_new_session=True,  # the terminal's Ctrl-C never reaches it directly
            env=environment,
        )
        theirs.close()
        self.generation += 1
        self.busy = False
        self.ready.clear()
        self.started_at = time.monotonic()
        reader, self.writer = await asyncio.open_connection(sock=ours)
        task = asyncio.create_task(self._read(reader, self.process, self.generation, self._stderr))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _read(
        self,
        reader: asyncio.StreamReader,
        process: subprocess.Popen[bytes],
        generation: int,
        stderr: IO[bytes],
    ) -> None:
        """Hand the worker's messages on until it closes, then report how it ended."""
        ready = False
        try:
            while True:
                header, payload = await protocol.read(reader)
                if header.get("kind") == "ready" and generation == self.generation:
                    ready = True
                    self.ready.set()
                if generation == self.generation:
                    try:
                        self.on_message(header, payload, generation)
                    except Exception:  # never stop reading: a lost ``done`` leaves it busy
                        if header.get("kind") == "done":
                            self.busy = False
        except (asyncio.IncompleteReadError, ConnectionError, protocol.ProtocolError):
            pass
        code = await asyncio.to_thread(process.wait)
        text = ""
        with contextlib.suppress(OSError, ValueError):
            stderr.seek(0, os.SEEK_END)
            size = stderr.tell()
            stderr.seek(max(size - _STDERR_TAIL * 4, 0))
            text = stderr.read().decode(errors="replace")[-_STDERR_TAIL:]
            stderr.close()
        expected = generation in self._stopping
        self._stopping.discard(generation)
        if generation == self.generation:
            self.busy = False
            self.writer = None
        with contextlib.suppress(Exception):  # the app may be gone already
            self.on_exit(Exit(generation, code, ready, text.strip(), expected))

    def send(self, header: protocol.Header) -> bool:
        """Send a request; ``run`` and ``help`` make the kernel busy until ``done``.

        Parameters
        ----------
        header : dict
            The request.

        Returns
        -------
        bool
            False when there is no connection to send on.
        """
        if self.writer is None or self.writer.is_closing():
            return False
        if header.get("kind") in ("run", "help"):
            self.busy = True
        self.writer.write(protocol.encode(header))
        return True

    def finished(self) -> None:
        """Note that the request running got its ``done``."""
        self.busy = False

    def interrupt(self) -> bool:
        """Interrupt the running request (SIGINT); nothing while idle.

        Returns
        -------
        bool
            True when a signal was sent.
        """
        if not self.busy or self.process is None or self.process.poll() is not None:
            return False
        with contextlib.suppress(ProcessLookupError):
            os.kill(self.process.pid, signal.SIGINT)
        return True

    def stop(self) -> None:
        """Stop the current worker (SIGKILL); its ``Exit`` is marked expected."""
        if self.process is not None and self.process.poll() is None:
            self._stopping.add(self.generation)
            with contextlib.suppress(ProcessLookupError):
                self.process.kill()
        if self.writer is not None:
            self.writer.close()
            self.writer = None
        self.busy = False
        self.ready.clear()

    async def restart(self) -> None:
        """Stop the current worker and start a new one."""
        self.stop()
        await self.start()
