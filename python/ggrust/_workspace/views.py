"""The right side's tabs: Plots (image and controls), Data (a table) and Help (a page).

``PlotView`` holds the ``KittyImage`` and a message for when there is nothing to
show; ``DataView`` shows a polars frame in a ``DataTable`` with each column's type
and null count in the header; ``HelpView`` lays out a help page with the classic
pane's formatter (``ggrust._pane_pages.text_lines``) at the tab's width. This
module keeps no plot history: the app does.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.geometry import Size
from textual.message import Message
from textual.widgets import Button, DataTable, Static

from ggrust._pane_pages import _dtype_name, _format_value, text_lines
from ggrust._workspace.kitty_image import KittyImage

if TYPE_CHECKING:
    import polars as pl


class PlotView(Vertical):
    """The Plots tab: the plot image, or a message, over a row of controls."""

    DEFAULT_CSS = """
    PlotView #plot-area { height: 1fr; }
    PlotView #plot-message { width: 1fr; height: 1fr; content-align: center middle;
        color: $text-muted; }
    PlotView #controls { height: 3; }
    PlotView #controls Button { min-width: 5; margin: 0 1 0 0; }
    PlotView #plot-label { width: 1fr; height: 3; content-align: left middle; }
    """

    class Resized(Message):
        """The plot area changed size."""

    def compose(self) -> ComposeResult:
        """Make the image, the message and the controls."""
        with Container(id="plot-area"):
            yield KittyImage(id="plot")
            yield Static(
                "No plots yet: type a ggplot expression in the console.", id="plot-message"
            )
        with Horizontal(id="controls"):
            yield Button("◀", id="previous", tooltip="Previous plot (F2)")
            yield Button("▶", id="next", tooltip="Next plot (F3)")
            yield Static("", id="plot-label")
            yield Button("save", id="save", tooltip="Save the plot (Ctrl-S)")
            yield Button("zoom", id="zoom", tooltip="Plot takes the screen (F4)")
            yield Button("dark", id="flavor", tooltip="Plot look: dark, light, none (F6)")

    @property
    def image(self) -> KittyImage:
        """The image widget."""
        return self.query_one("#plot", KittyImage)

    @property
    def area(self) -> Size:
        """The plot area's size in cells (the image's room, shown or not)."""
        return self.query_one("#plot-area").content_size

    def message(self, text: str | None) -> None:
        """Show ``text`` instead of the image, or the image again when None.

        Parameters
        ----------
        text : str or None
            The message.
        """
        label = self.query_one("#plot-message", Static)
        if text is None:
            label.display = False
            self.image.display = True
        else:
            self.image.blank()
            self.image.display = False
            label.update(text)
            label.display = True

    def label(self, text: str) -> None:
        """Set the text beside the arrows (``plot 2/5``).

        Parameters
        ----------
        text : str
            The label.
        """
        self.query_one("#plot-label", Static).update(text)

    def on_resize(self, event: events.Resize) -> None:
        """Tell the app the plot area changed size."""
        self.post_message(self.Resized())


def column_label(name: str, dtype: object, nulls: int) -> Text:
    """Return a two-line column header: the name, then the type and null count.

    Parameters
    ----------
    name : str
        The column's name.
    dtype : polars.DataType
        Its type.
    nulls : int
        Its null count.

    Returns
    -------
    Text
        The header.
    """
    label = Text(name, style="bold")
    detail = _dtype_name(dtype) + (f" · {nulls:,} null" if nulls else "")
    label.append("\n" + detail, style="dim" if not nulls else "yellow")
    return label


class DataView(Vertical):
    """The Data tab: a title line and a scrollable table."""

    DEFAULT_CSS = """
    DataView #data-title { height: 1; color: $text-muted; }
    DataView DataTable { height: 1fr; }
    """

    def compose(self) -> ComposeResult:
        """Make the title and the table."""
        yield Static("No table yet: show(frame) puts a data frame here.", id="data-title")
        table: DataTable[str] = DataTable(id="table", zebra_stripes=True)
        table.header_height = 2
        yield table

    def show(self, title: str, frame: pl.DataFrame, rows: int, nulls: list[int]) -> None:
        """Show ``frame``.

        Parameters
        ----------
        title : str
            Its name.
        frame : polars.DataFrame
            The rows to show.
        rows : int
            The row count of the whole frame.
        nulls : list of int
            Each column's null count.
        """
        table = self.query_one("#table", DataTable)
        table.clear(columns=True)
        for index, (name, dtype) in enumerate(frame.schema.items()):
            count = nulls[index] if index < len(nulls) else 0
            table.add_column(column_label(name, dtype, count), key=str(index))
        table.add_rows([_format_value(value) for value in row] for row in frame.iter_rows())
        shown = f", first {frame.height:,} shown" if frame.height < rows else ""
        self.query_one("#data-title", Static).update(
            Text.assemble((title, "bold"), f"  {rows:,} rows x {frame.width:,} columns{shown}")
        )


class HelpView(VerticalScroll):
    """The Help tab: a help page laid out at the tab's width."""

    DEFAULT_CSS = "HelpView #help-text { width: 1fr; }"

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.title_text = ""
        self.page = ""
        self._width = 0

    def compose(self) -> ComposeResult:
        """Make the page."""
        yield Static(
            "No help yet: help(geom_point) or F1 on a name shows its help here.", id="help-text"
        )

    def show(self, title: str, text: str) -> None:
        """Show the help page ``text`` (a signature, then a docstring).

        Parameters
        ----------
        title : str
            The page's name.
        text : str
            The page.
        """
        self.title_text, self.page = title, text
        self._width = 0
        self.lay_out()
        self.scroll_home(animate=False)

    def lay_out(self) -> None:
        """Lay the page out again when the width changed."""
        width = max(self.scrollable_content_region.width, 20)
        if not self.page or width == self._width:
            return
        self._width = width
        lines = text_lines(self.page, width - 1)
        self.query_one("#help-text", Static).update(Text.from_ansi("\n".join(lines)))

    def on_resize(self, event: events.Resize) -> None:
        """Rewrap the page at the new width."""
        self.lay_out()
