"""A Textual widget that shows a PNG through Kitty graphics, sent once, as is.

The PNG goes to the terminal untouched (``f=100``, no decode, no resize, no
re-encode) through Textual's own driver, so it is ordered with screen updates.
It is shown by a virtual placement (``U=1``) and Unicode placeholder cells,
the cells the widget renders, so Textual's layout, scrolling, tabs and redraws
move or hide it like text. A repaint never sends the image again. The last few
images stay in the terminal by key, so going back to a plot places it again
instead of sending it again. The image keeps its own size in cells until a new
PNG comes (cropped to the widget, never stretched). This module does not render
plots.
"""

from __future__ import annotations

import base64
import itertools
import random
from collections import OrderedDict
from collections.abc import Hashable

from rich.segment import Segment
from rich.style import Style
from textual.strip import Strip
from textual.widget import Widget

from ggrust._workspace.terminal import _wrap_for_tmux

_PLACEHOLDER = "\U0010eeee"
_CHUNK = 4096  # base64 bytes per graphics command, as the protocol asks
KEPT_IN_TERMINAL = 8  # images the terminal keeps for quick re-placement
_ids = itertools.count(random.randint(1, 1 << 20) * 16)  # ids fit 24 bits: no 4th diacritic

# Kitty's row/column diacritics (``rowcolumn-diacritics.txt``), as inclusive code point
# ranges: the n-th code point marks row or column n of a placeholder cell.
_DIACRITIC_RANGES = (
    (0x0305, 0x0305), (0x030D, 0x030E), (0x0310, 0x0310), (0x0312, 0x0312),
    (0x033D, 0x033F), (0x0346, 0x0346), (0x034A, 0x034C), (0x0350, 0x0352),
    (0x0357, 0x0357), (0x035B, 0x035B), (0x0363, 0x036F), (0x0483, 0x0487),
    (0x0592, 0x0595), (0x0597, 0x0599), (0x059C, 0x05A1), (0x05A8, 0x05A9),
    (0x05AB, 0x05AC), (0x05AF, 0x05AF), (0x05C4, 0x05C4), (0x0610, 0x0617),
    (0x0657, 0x065B), (0x065D, 0x065E), (0x06D6, 0x06DC), (0x06DF, 0x06E2),
    (0x06E4, 0x06E4), (0x06E7, 0x06E8), (0x06EB, 0x06EC), (0x0730, 0x0730),
    (0x0732, 0x0733), (0x0735, 0x0736), (0x073A, 0x073A), (0x073D, 0x073D),
    (0x073F, 0x0741), (0x0743, 0x0743), (0x0745, 0x0745), (0x0747, 0x0747),
    (0x0749, 0x074A), (0x07EB, 0x07F1), (0x07F3, 0x07F3), (0x0816, 0x0819),
    (0x081B, 0x0823), (0x0825, 0x0827), (0x0829, 0x082D), (0x0951, 0x0951),
    (0x0953, 0x0954), (0x0F82, 0x0F83), (0x0F86, 0x0F87), (0x135D, 0x135F),
    (0x17DD, 0x17DD), (0x193A, 0x193A), (0x1A17, 0x1A17), (0x1A75, 0x1A7C),
    (0x1B6B, 0x1B6B), (0x1B6D, 0x1B73), (0x1CD0, 0x1CD2), (0x1CDA, 0x1CDB),
    (0x1CE0, 0x1CE0), (0x1DC0, 0x1DC1), (0x1DC3, 0x1DC9), (0x1DCB, 0x1DCC),
    (0x1DD1, 0x1DE6), (0x1DFE, 0x1DFE), (0x20D0, 0x20D1), (0x20D4, 0x20D7),
    (0x20DB, 0x20DC), (0x20E1, 0x20E1), (0x20E7, 0x20E7), (0x20E9, 0x20E9),
    (0x20F0, 0x20F0), (0x2CEF, 0x2CF1), (0x2DE0, 0x2DFF), (0xA66F, 0xA66F),
    (0xA67C, 0xA67D), (0xA6F0, 0xA6F1), (0xA8E0, 0xA8F1), (0xAAB0, 0xAAB0),
    (0xAAB2, 0xAAB3), (0xAAB7, 0xAAB8), (0xAABE, 0xAABF), (0xAAC1, 0xAAC1),
    (0xFE20, 0xFE26), (0x10A0F, 0x10A0F), (0x10A38, 0x10A38), (0x1D185, 0x1D189),
    (0x1D1AA, 0x1D1AD), (0x1D242, 0x1D244),
)  # fmt: skip
DIACRITICS = tuple(chr(code) for low, high in _DIACRITIC_RANGES for code in range(low, high + 1))


class KittyImage(Widget):
    """Show PNG bytes of a known cell size through Kitty graphics placeholders.

    Parameters
    ----------
    id : str or None, default=None
        The widget's id.

    Attributes
    ----------
    image_id : int or None
        The Kitty image shown, or None.
    bytes_sent : int
        Graphics bytes written to the terminal so far (for tests and timing).
    """

    DEFAULT_CSS = "KittyImage { width: 1fr; height: 1fr; }"

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.image_id: int | None = None
        self.columns = 0
        self.rows = 0
        self.bytes_sent = 0
        self._kept: OrderedDict[Hashable, tuple[int, int, int]] = OrderedDict()
        self._lines: list[str] = []

    def write(self, data: str) -> None:
        """Write to the terminal through Textual's driver (nothing when headless).

        Parameters
        ----------
        data : str
            Escape sequences to write.
        """
        driver = self.app._driver
        if driver is not None and not driver.is_headless:
            driver.write(data)
        self.bytes_sent += len(data)

    def show(self, png: bytes, columns: int, rows: int, key: Hashable | None = None) -> bool:
        """Show ``png`` on ``columns`` x ``rows`` cells.

        Parameters
        ----------
        png : bytes
            The image, sent as is.
        columns, rows : int
            Cells the image covers.
        key : Hashable or None, default=None
            Names this image (a plot and its size): showing the same key again while
            the terminal still keeps it places it without sending the PNG again.

        Returns
        -------
        bool
            True when the PNG was sent, False when a kept copy was placed again.
        """
        columns = max(min(columns, len(DIACRITICS)), 0)
        rows = max(min(rows, len(DIACRITICS)), 0)
        kept = self._kept.get(key) if key is not None else None
        sent = kept is None or kept[1:] != (columns, rows)
        if kept is not None and not sent:
            self._kept.move_to_end(key)
            image_id = kept[0]
        else:
            image_id = next(_ids) & 0xFFFFFF or 1
            self.write(self._transmit(png, image_id, columns, rows))
            if kept is not None:
                self._forget(key)  # the same plot at its old size
            self._kept[key if key is not None else ("unkeyed", image_id)] = (
                image_id,
                columns,
                rows,
            )
            while len(self._kept) > KEPT_IN_TERMINAL:
                self._forget(next(iter(self._kept)))
        self.image_id = image_id
        self.columns, self.rows = columns, rows
        self._lines = [
            "".join(
                _PLACEHOLDER + DIACRITICS[row] + DIACRITICS[column] for column in range(columns)
            )
            for row in range(rows)
        ]
        self.refresh()
        return sent

    @staticmethod
    def _transmit(png: bytes, image_id: int, columns: int, rows: int) -> str:
        """Return the commands that send ``png`` and make its virtual placement."""
        data = base64.b64encode(png).decode()
        parts = [data[start : start + _CHUNK] for start in range(0, len(data), _CHUNK)] or [""]
        commands = []
        for number, part in enumerate(parts):
            more = int(number < len(parts) - 1)
            keys = f"a=t,f=100,i={image_id},q=2,m={more}" if number == 0 else f"m={more},q=2"
            commands.append(_wrap_for_tmux(f"\x1b_G{keys};{part}\x1b\\"))
        commands.append(
            _wrap_for_tmux(f"\x1b_Ga=p,U=1,i={image_id},c={columns},r={rows},C=1,q=2\x1b\\")
        )
        return "".join(commands)

    def _forget(self, key: Hashable) -> None:
        """Delete a kept image from the terminal."""
        image_id = self._kept.pop(key)[0]
        self.write(_wrap_for_tmux(f"\x1b_Ga=d,d=I,i={image_id},q=2\x1b\\"))

    def blank(self) -> None:
        """Show nothing, keeping the images in the terminal."""
        self.image_id = None
        self._lines = []
        self.refresh()

    def clear(self) -> None:
        """Delete every image this widget sent from the terminal."""
        for image_id, _, _ in self._kept.values():
            self.write(_wrap_for_tmux(f"\x1b_Ga=d,d=I,i={image_id},q=2\x1b\\"))
        self._kept.clear()
        self.blank()

    def render_line(self, y: int) -> Strip:
        """Render row ``y``: placeholder cells colored with the image id, cropped to the widget.

        Parameters
        ----------
        y : int
            The row.

        Returns
        -------
        Strip
            The row's cells.
        """
        width = self.size.width
        if self.image_id is None or y >= len(self._lines):
            return Strip.blank(width)
        style = Style(color=f"#{self.image_id:06x}")
        shown = min(self.columns, width)
        text = self._lines[y][: shown * 3]
        return Strip([Segment(text, style), Segment(" " * (width - shown))], width)
