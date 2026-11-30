"""What the workspace needs to know about its terminal: cell size, Kitty graphics, background.

``probe`` asks the terminal once, before Textual takes over the terminal, whether it
speaks the Kitty graphics protocol and whether its background is dark or light.
``cell_size`` reads the size of a cell in device pixels whenever it is needed (the
kernel reports it, so it follows font changes and resizes). This module does not
draw anything.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import re
import select
import struct
import sys
import termios
import time
import tty
from dataclasses import dataclass
from typing import Literal

Style = Literal["dark", "light", "none"]

FALLBACK_CELL = (10.0, 20.0)  # device pixels per cell when the terminal reports none
# ``rgb:R/G/B``, or ``rgba:R/G/B/A`` (Ghostty), each part 1-4 hex digits
_BACKGROUND = re.compile(
    rb"\x1b\]11;rgba?:([0-9a-fA-F]{1,4})/([0-9a-fA-F]{1,4})/([0-9a-fA-F]{1,4})"
)
_KITTY_REPLY = re.compile(rb"\x1b_Gi=31;([^\x1b]*)\x1b\\")
_DEVICE_ATTRIBUTES = re.compile(rb"\x1b\[\?[\d;]*c")


@dataclass(frozen=True)
class TerminalInfo:
    """What the probe found.

    Attributes
    ----------
    kitty : bool
        The terminal shows images through the Kitty graphics protocol.
    style : {"dark", "light"}
        The plot look that suits the terminal's background.
    """

    kitty: bool
    style: Literal["dark", "light"]


def _style_of(reply: bytes) -> Literal["dark", "light"] | None:
    """Return the style for a background color reply (OSC 11), or None when there is none."""
    match = _BACKGROUND.search(reply)
    if match is None:
        return None
    red, green, blue = (int(part, 16) / (16 ** len(part) - 1) for part in match.groups())
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return "dark" if luminance < 0.5 else "light"


def parse_probe(reply: bytes) -> TerminalInfo:
    """Read the terminal's answers to ``probe``'s queries.

    Parameters
    ----------
    reply : bytes
        Everything the terminal sent back.

    Returns
    -------
    TerminalInfo
        Kitty graphics when the terminal answered the graphics query with ``OK``;
        the style from the background color, ``"dark"`` when it did not say.
    """
    kitty = _KITTY_REPLY.search(reply)
    return TerminalInfo(
        kitty=kitty is not None and kitty.group(1) == b"OK",
        style=_style_of(reply) or "dark",
    )


def _wrap_for_tmux(sequence: str) -> str:
    """Wrap an escape sequence for tmux passthrough when inside tmux."""
    if not os.environ.get("TMUX"):
        return sequence
    return "\x1bPtmux;" + sequence.replace("\x1b", "\x1b\x1b") + "\x1b\\"


def probe(timeout: float = 0.5) -> TerminalInfo:
    """Ask the terminal on stdin/stdout about Kitty graphics and its background.

    Sends a Kitty graphics query, a background color query (OSC 11) and a device
    attributes query (DA1), which every terminal answers, so the wait ends as soon
    as the terminal has said all it will. ``GGRUST_WORKSPACE_KITTY=0`` or ``1``
    overrides the graphics answer.

    Parameters
    ----------
    timeout : float, default=0.5
        Seconds to wait for the answers.

    Returns
    -------
    TerminalInfo
        What the terminal said; no Kitty graphics and ``"dark"`` when stdin or
        stdout is not a terminal.
    """
    forced = os.environ.get("GGRUST_WORKSPACE_KITTY")
    info = TerminalInfo(kitty=False, style="dark")
    if sys.stdin.isatty() and sys.stdout.isatty():
        info = parse_probe(_ask_terminal(timeout))
    if forced in ("0", "1"):
        info = TerminalInfo(kitty=forced == "1", style=info.style)
    return info


def _ask_terminal(timeout: float) -> bytes:
    """Send the probe's queries and return what came back before DA1's answer or ``timeout``."""
    stdin = sys.stdin.fileno()
    saved = termios.tcgetattr(stdin)
    reply = b""
    try:
        tty.setcbreak(stdin, termios.TCSANOW)
        queries = (
            _wrap_for_tmux("\x1b_Gi=31,s=1,v=1,a=q,t=d,f=24;AAAA\x1b\\")
            + "\x1b]11;?\x1b\\"
            + "\x1b[c"
        )
        os.write(sys.stdout.fileno(), queries.encode())
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            ready, _, _ = select.select([stdin], [], [], left)
            if not ready:
                break
            reply += os.read(stdin, 1024)
            if _DEVICE_ATTRIBUTES.search(reply):
                break
    except OSError:
        pass
    finally:
        with contextlib.suppress(termios.error):
            termios.tcsetattr(stdin, termios.TCSAFLUSH, saved)
    return reply


def cell_size() -> tuple[float, float]:
    """Return a cell's width and height in device pixels (``FALLBACK_CELL`` when unknown).

    Read from the terminal's window size (``TIOCGWINSZ``), which Ghostty, Kitty and
    WezTerm fill with pixels too.

    Returns
    -------
    tuple of (float, float)
        Width and height of one cell.
    """
    for stream in (sys.__stdout__, sys.__stdin__):
        if stream is None:
            continue
        try:
            packed = fcntl.ioctl(stream.fileno(), termios.TIOCGWINSZ, b"\0" * 8)
        except (OSError, ValueError):
            continue
        rows, columns, width, height = struct.unpack("HHHH", packed)
        if rows and columns and width and height:
            return width / columns, height / rows
    return FALLBACK_CELL
