"""A Textual widget that shows a PNG through Kitty graphics, sent once, as is.

The PNG goes to the terminal untouched (``f=100``, no decode, no resize, no
re-encode) through Textual's own driver, so it is ordered with screen updates.
It is shown by a virtual placement (``U=1``) and Unicode placeholder cells,
the cells the widget renders, so Textual's layout, scrolling and redraws move it
like text. A repaint never sends the image again; only a new PNG does. The
image keeps its own size in cells until a new PNG comes (cropped to the widget,
never stretched). This module does not render plots.
"""

import base64
import itertools
import os
import random

from rich.segment import Segment
from rich.style import Style
from textual.strip import Strip
from textual.widget import Widget

_PLACEHOLDER = "\U0010eeee"
_CHUNK = 4096  # base64 bytes per graphics command, as the protocol asks
_ids = itertools.count(random.randint(1, 1 << 20) * 16)  # ids fit 24 bits: no 4th diacritic


def _diacritics() -> list[str]:
    """Return Kitty's row/column diacritics (from textual-image's copy of the table)."""
    from textual_image.renderable.tgp import _NUMBER_TO_DIACRITIC

    return [chr(code) for code in _NUMBER_TO_DIACRITIC]


def _wrap(sequence: str) -> str:
    """Wrap a graphics command for tmux passthrough when inside tmux."""
    if not os.environ.get("TMUX"):
        return sequence
    return "\x1bPtmux;" + sequence.replace("\x1b", "\x1b\x1b") + "\x1b\\"


class KittyImage(Widget):
    """Show PNG bytes of a known cell size through Kitty graphics placeholders."""

    DEFAULT_CSS = "KittyImage { width: 1fr; height: 1fr; }"

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.image_id: int | None = None
        self.columns = 0
        self.rows = 0
        self.bytes_sent = 0
        self._marks = _diacritics()
        self._lines: list[str] = []

    def write(self, data: str) -> None:
        """Write to the terminal through Textual's driver (nothing when headless)."""
        driver = self.app._driver
        if driver is not None and not driver.is_headless:
            driver.write(data)
            self.bytes_sent += len(data)

    def show(self, png: bytes, columns: int, rows: int) -> None:
        """Send ``png`` and show it on ``columns`` x ``rows`` cells, replacing the last one."""
        columns = min(columns, len(self._marks))
        rows = min(rows, len(self._marks))
        old = self.image_id
        self.image_id = next(_ids) & 0xFFFFFF or 1
        data = base64.b64encode(png).decode()
        parts = [data[start : start + _CHUNK] for start in range(0, len(data), _CHUNK)] or [""]
        commands = []
        for number, part in enumerate(parts):
            more = int(number < len(parts) - 1)
            keys = f"a=t,f=100,i={self.image_id},q=2,m={more}" if number == 0 else f"m={more},q=2"
            commands.append(_wrap(f"\x1b_G{keys};{part}\x1b\\"))
        commands.append(
            _wrap(f"\x1b_Ga=p,U=1,i={self.image_id},c={columns},r={rows},C=1,q=2\x1b\\")
        )
        if old is not None:
            commands.append(_wrap(f"\x1b_Ga=d,d=I,i={old},q=2\x1b\\"))
        self.write("".join(commands))
        self.columns, self.rows = columns, rows
        marks = self._marks
        self._lines = [
            "".join(_PLACEHOLDER + marks[row] + marks[column] for column in range(columns))
            for row in range(rows)
        ]
        self.refresh()

    def clear(self) -> None:
        """Delete the image from the terminal."""
        if self.image_id is not None:
            self.write(_wrap(f"\x1b_Ga=d,d=I,i={self.image_id},q=2\x1b\\"))
            self.image_id = None
            self._lines = []
            self.refresh()

    def render_line(self, y: int) -> Strip:
        """Render row ``y``: placeholder cells colored with the image id, cropped to the widget."""
        width = self.size.width
        if self.image_id is None or y >= len(self._lines):
            return Strip.blank(width)
        style = Style(color=f"#{self.image_id:06x}")
        line = self._lines[y]
        shown = min(self.columns, width)
        text = line[: shown * 3]
        return Strip([Segment(text, style), Segment(" " * (width - shown))], width)
