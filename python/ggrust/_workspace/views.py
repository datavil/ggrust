"""The right side's tabs: Plots, Data, Help and Variables.

``PlotView`` holds the ``KittyImage`` and a message for when there is nothing to
show; ``DataView`` shows a polars frame in a ``DataTable`` with each column's type
and null count in the header, and asks for quick plots of the column under the
cursor (``h``, ``d``, ``b``, ``s``: ``QuickPlotAsked``); ``HelpView`` lays out a
help page with the classic pane's formatter (``ggrust._pane_pages.text_lines``) at
the tab's width; ``VariablesView`` lists the console's names and posts ``Opened``
on Enter. This module keeps no plot history and writes no code: the app does.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.geometry import Size
from textual.message import Message
from textual.widgets import Button, DataTable, Static

from ggrust._pane_pages import _dtype_name, _format_value, text_lines
from ggrust._workspace.kitty_image import KittyImage
from ggrust._workspace.quick_plots import KEYS, QuickPlot
from ggrust._workspace.variables import Variable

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
    """The Data tab: a title line, a scrollable table and a line of quick-plot keys.

    With the table focused, ``h``, ``d`` and ``b`` ask for a histogram, density or
    bar chart of the column under the cursor; ``s`` on one column then on another
    asks for a scatter of the two (Esc forgets the first).

    Attributes
    ----------
    frame : polars.DataFrame or None
        The rows shown.
    variable : str or None
        The frame's name in the console, when it has one.
    scatter_x : str or None
        The column chosen for x by a first ``s``.
    """

    DEFAULT_CSS = """
    DataView #data-title { height: 1; color: $text-muted; }
    DataView DataTable { height: 1fr; }
    DataView #data-keys { height: 1; color: $text-muted; }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("h", "quick('h')", "Histogram"),
        Binding("d", "quick('d')", "Density"),
        Binding("b", "quick('b')", "Bar"),
        Binding("s", "quick('s')", "Scatter"),
        Binding("escape", "forget_x", "Forget x", show=False),
    ]
    _KEYS_TEXT = "keys on a column: h histogram · d density · b bar · s scatter (s on x, then y)"

    class QuickPlotAsked(Message):
        """A quick plot of the shown frame was asked for.

        Parameters
        ----------
        plot : {"histogram", "density", "bar", "scatter"}
            What to draw.
        x : str
            The x column.
        y : str or None
            The y column (a scatter).
        """

        def __init__(self, plot: QuickPlot, x: str, y: str | None) -> None:
            super().__init__()
            self.plot: QuickPlot = plot
            self.x = x
            self.y = y

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.frame: pl.DataFrame | None = None
        self.variable: str | None = None
        self.scatter_x: str | None = None

    def compose(self) -> ComposeResult:
        """Make the title, the table and the keys line."""
        yield Static("No table yet: show(frame) puts a data frame here.", id="data-title")
        table: DataTable[str] = DataTable(id="table", zebra_stripes=True, cursor_type="column")
        table.header_height = 2
        yield table
        yield Static(self._KEYS_TEXT, id="data-keys")

    @property
    def column_under_cursor(self) -> str | None:
        """The name of the column the table's cursor is on, or None without a table."""
        if self.frame is None or not self.frame.width:
            return None
        column = self.query_one("#table", DataTable).cursor_column
        return self.frame.columns[min(max(column, 0), self.frame.width - 1)]

    def action_quick(self, key: str) -> None:
        """Ask for the quick plot of ``key`` on the column under the cursor.

        Parameters
        ----------
        key : {"h", "d", "b", "s"}
            The key pressed.
        """
        column = self.column_under_cursor
        plot = KEYS.get(key)
        if column is None or plot is None:
            return
        if plot != "scatter":
            self.post_message(self.QuickPlotAsked(plot, column, None))
            return
        if self.scatter_x is None or self.scatter_x == column:
            self.scatter_x = column
            self.query_one("#data-keys", Static).update(
                Text.assemble(
                    ("scatter: ", "bold"),
                    f"x = {column}; move to the y column and press s (Esc cancels)",
                )
            )
            return
        x, self.scatter_x = self.scatter_x, None
        self.query_one("#data-keys", Static).update(self._KEYS_TEXT)
        self.post_message(self.QuickPlotAsked("scatter", x, column))

    def action_forget_x(self) -> None:
        """Esc: forget the x column a first ``s`` chose."""
        self.scatter_x = None
        self.query_one("#data-keys", Static).update(self._KEYS_TEXT)

    def show(
        self,
        title: str,
        frame: pl.DataFrame,
        rows: int,
        nulls: list[int],
        variable: str | None = None,
    ) -> None:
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
        variable : str or None, default=None
            Its name in the console, for quick plots; None when it has none.
        """
        self.frame, self.variable = frame, variable
        self.action_forget_x()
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


class VariablesView(Vertical):
    """The Variables tab: the console's names, with type and a summary; Enter opens one.

    Attributes
    ----------
    items : list of Variable
        The names shown, in the console's order.
    """

    DEFAULT_CSS = """
    VariablesView #variables-title { height: 1; color: $text-muted; }
    VariablesView DataTable { height: 1fr; }
    """
    _KIND_STYLE: ClassVar[dict[str, str]] = {
        "frame": "cyan",
        "plot": "magenta",
        "module": "dim",
        "function": "yellow",
        "class": "yellow",
        "value": "",
    }

    class Opened(Message):
        """Enter on a name.

        Parameters
        ----------
        variable : Variable
            The name's description.
        """

        def __init__(self, variable: Variable) -> None:
            super().__init__()
            self.variable = variable

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.items: list[Variable] = []

    def compose(self) -> ComposeResult:
        """Make the title and the table."""
        yield Static(
            "No names yet: names made in the console are listed here.", id="variables-title"
        )
        table: DataTable[Text] = DataTable(id="variables", zebra_stripes=True, cursor_type="row")
        table.add_column("name", key="name")
        table.add_column("type", key="type")
        table.add_column("value", key="value")
        yield table

    def show(self, items: list[Variable]) -> None:
        """List ``items``, keeping the cursor on the same name when it is still there.

        Parameters
        ----------
        items : list of Variable
            The console's names.
        """
        table = self.query_one("#variables", DataTable)
        chosen = (
            self.items[table.cursor_row]["name"]
            if 0 <= table.cursor_row < len(self.items)
            else None
        )
        self.items = list(items)
        table.clear()
        for item in self.items:
            style = self._KIND_STYLE.get(item["kind"], "")
            table.add_row(
                Text(item["name"], style="bold"),
                Text(item["type"], style=style),
                Text(item["summary"]),
                key=item["name"],
            )
        names = [item["name"] for item in self.items]
        if chosen in names:
            table.move_cursor(row=names.index(chosen), animate=False)
        frames = sum(item["kind"] == "frame" for item in self.items)
        plots = sum(item["kind"] == "plot" for item in self.items)
        title = (
            f"{_count(len(self.items), 'name')} · {_count(frames, 'frame')} · "
            f"{_count(plots, 'plot')} · Enter opens"
            if self.items
            else "No names yet: names made in the console are listed here."
        )
        self.query_one("#variables-title", Static).update(title)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Enter (or a click) on a row: post ``Opened`` for its name."""
        event.stop()
        if 0 <= event.cursor_row < len(self.items):
            self.post_message(self.Opened(self.items[event.cursor_row]))


def _count(number: int, noun: str) -> str:
    """``1 frame``, ``2 frames``."""
    return f"{number} {noun}{'' if number == 1 else 's'}"
