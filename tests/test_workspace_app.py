"""Headless tests of the workspace app (``ggrust._workspace``) through Textual's pilot.

Each scenario starts the app with a real kernel process, types through the pilot and
waits for the kernel's messages. Pure helpers (editor rules, completion, the probe
parser, the image widget's cache) are tested directly.
"""

from __future__ import annotations

import asyncio
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

pytest.importorskip("textual")

if sys.platform == "win32":
    pytest.skip("the workspace needs a POSIX system", allow_module_level=True)

from ggrust._workspace import app as app_module
from ggrust._workspace.app import Workspace
from ggrust._workspace.completion import candidates, parameter_lines, word_at
from ggrust._workspace.editor import (
    CodeEditor,
    CompletionMenu,
    History,
    HistorySearch,
    completeness,
    next_indent,
    wants_run,
)
from ggrust._workspace.kitty_image import DIACRITICS, KEPT_IN_TERMINAL, KittyImage
from ggrust._workspace.script import next_statement_row, statement_at
from ggrust._workspace.terminal import TerminalInfo, parse_probe
from ggrust._workspace.views import DataView, HelpView, VariablesView
from textual.pilot import Pilot
from textual.widgets import DataTable, Static, TabbedContent
from textual.widgets.text_area import Selection

_PNG = b"\x89PNG\r\n\x1a\n"
_POINTS = "ggplot(mpg, aes('displ', 'hwy')) + geom_point()"
Scenario = Callable[[Workspace, Pilot[None]], Awaitable[None]]


async def _until(condition: Callable[[], object], timeout: float = 30.0) -> None:
    """Wait until ``condition()`` is true, or fail after ``timeout`` seconds."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for the workspace")
        await asyncio.sleep(0.05)


async def _click_plot_action(app: Workspace, pilot: Pilot[None], action: str) -> None:
    """Click a word in the plot frame's bottom edge (``◀ ▶ save zoom ...``) by its action."""
    region = app.query_one("#plot-area").region
    row = region.bottom - 1
    for column in range(region.x, region.right):
        if app.screen.get_style_at(column, row).meta.get("@click") == f"app.{action}":
            await pilot.click(offset=(column, row))
            return
    raise AssertionError(f"no {action!r} word in the plot frame's bottom edge")


def _run(scenario: Scenario, size: tuple[int, int] = (160, 48), **options: object) -> None:
    """Run ``scenario`` in a started app whose kernel is ready."""

    async def body() -> None:
        app = Workspace(**options)  # ty: ignore[invalid-argument-type]
        async with app.run_test(size=size) as pilot:
            await _until(app.kernel.ready.is_set)
            await scenario(app, pilot)

    asyncio.run(body())


def _done(app: Workspace) -> int:
    return sum(1 for event in app.events if event.get("kind") == "done")


def _last_done(app: Workspace) -> dict[str, object]:
    return [event for event in app.events if event["kind"] == "done"][-1]


async def _type(app: Workspace, pilot: Pilot[None], code: str) -> None:
    """Put ``code`` in the editor with the cursor at its end, and press Enter."""
    editor = app.editor
    editor.focus()
    editor.set_text(code)
    await pilot.press("enter")


async def _run_block(app: Workspace, pilot: Pilot[None], code: str) -> dict[str, object]:
    """Run ``code`` and return its ``done`` message."""
    before = _done(app)
    await _type(app, pilot, code)
    await _until(lambda: _done(app) > before)
    await pilot.pause()
    return _last_done(app)


def _active_tab(app: Workspace) -> str:
    return str(app.query_one("#side", TabbedContent).active)


# --- pure helpers ------------------------------------------------------------------


def test_enter_runs_complete_blocks_and_continues_open_ones() -> None:
    assert completeness("x = 1") == "complete"
    assert completeness("for i in range(2):") == "incomplete"
    assert completeness("x = (1,") == "incomplete"
    assert completeness("def f(:") == "invalid"
    assert wants_run("x = 1", 0)
    assert wants_run("x = 1\ny = 2", 1)
    assert not wants_run("for i in range(2):", 0)
    assert not wants_run("for i in r:\n    print(i)", 1)  # still inside the block
    assert wants_run("for i in r:\n    print(i)\n", 2)  # an empty line ends it
    assert wants_run("    x = 1\n    y = 2", 1)  # a pasted block's shared indent
    assert not wants_run("x = 1\ny = 2", 0)  # cursor not on the last line
    assert wants_run("def f(:", 0)  # the kernel reports the syntax error
    assert not wants_run("   ", 0)
    # bracket and backslash continuations are no blocks: they run at once
    for source in ["foo(1,\n    2)", "p = (ggplot(mpg)\n     + geom_point())", "x = 1 + \\\n    2"]:
        assert wants_run(source, source.count("\n")), source
    assert not wants_run("def f():\n    x = (1,\n        2)", 2)
    assert not wants_run("@decorator\ndef f():\n    pass", 2)


def test_auto_indent_follows_colons_and_block_ends() -> None:
    assert next_indent("for i in r:") == "    "
    assert next_indent("    x = 1") == "    "
    assert next_indent("    if x:  # comment") == "        "
    assert next_indent("        return x") == "    "
    assert next_indent("x = 1") == ""
    assert next_indent("    y = 'a:#'") == "    "  # ``#`` in a string is no comment


def test_history_walks_back_and_keeps_the_draft() -> None:
    history = History()
    for block in ["a = 1", "b = 2", "b = 2", "c = 3"]:
        history.add(block)
    assert history.entries == ["a = 1", "b = 2", "c = 3"]
    assert history.previous("draft") == "c = 3"
    assert history.previous("c = 3") == "b = 2"
    assert history.next() == "c = 3"
    assert history.next() == "draft"
    assert history.next() is None
    assert history.search("= ") == 2
    assert history.search("= ", before=2) == 1
    assert history.search("zzz") is None


def test_completion_offers_keywords_aesthetics_and_names_with_docs() -> None:
    found = {candidate.text: candidate.detail for candidate in candidates("geom_point(si")}
    assert set(found) == {"size_unit=", "size="}
    assert found["size_unit="].startswith("Size relative to one axis unit")
    assert "aesthetic" in found["size="]
    multi_line = candidates("geom_point(\n    size=2,  # (\n    al")
    assert [candidate.text for candidate in multi_line] == ["alpha="]
    names = [candidate.text for candidate in candidates("x = geom_poi")]
    assert "geom_point(" in names and "geom_pointrange(" in names
    assert candidates("x = 'geom_po") == []  # inside a string
    assert "size=" not in [c.text for c in candidates("geom_point(size=1, s")]
    assert candidates("x = 1  # geom_po") == []  # inside a comment
    assert candidates('s = """\ngeom_po') == []  # inside a string opened earlier
    assert candidates("geom_point(size=") == []  # a value comes next
    assert [c.text for c in candidates("geom_point(size=mp")] == ["mpg"]
    assert candidates("\u00e9a") == []  # a non-ASCII name is one fragment

    def sample(w: float, h: float, *, name: str = "", **other: object) -> None:
        """Do something.

        Parameters
        ----------
        w, h : float
            Size in pixels.
        name : str, default=""
            A name; second line
            of the description.
        **other
            Anything else.

        Returns
        -------
        None
        """

    assert parameter_lines(sample) == {
        "w": "Size in pixels.",
        "h": "Size in pixels.",
        "name": "A name; second line",
        "other": "Anything else.",
    }


def test_word_at_finds_dotted_names() -> None:
    line = "ggplot(mpg) + geom_point(size=2) + ggrust.ggsave"
    assert word_at(line, 17) == "geom_point"
    assert word_at(line, 24) == "geom_point"  # just after the name
    assert word_at(line, len(line)) == "ggrust.ggsave"
    assert word_at("   ", 1) == ""


def test_probe_reads_kitty_support_and_background() -> None:
    dark = parse_probe(b"\x1b_Gi=31;OK\x1b\\\x1b]11;rgb:1e1e/1e1e/2e2e\x1b\\\x1b[?62;22c")
    assert dark == TerminalInfo(kitty=True, style="dark")
    light = parse_probe(b"\x1b]11;rgb:ffff/ffff/ffff\x07\x1b[?1;2c")
    assert light == TerminalInfo(kitty=False, style="light")
    refused = parse_probe(b"\x1b_Gi=31;ENOTSUPPORTED:\x1b\\\x1b[?1c")
    assert not refused.kitty
    assert len(DIACRITICS) == 297 and DIACRITICS[0] == "\u0305"


def test_kitty_image_places_kept_images_again_without_sending() -> None:
    async def scenario() -> None:
        from textual.app import App, ComposeResult

        class Host(App[None]):
            def compose(self) -> ComposeResult:
                yield KittyImage(id="image")

        host = Host()
        async with host.run_test(size=(40, 20)):
            image = host.query_one(KittyImage)
            assert image.show(_PNG + b"a", 10, 5, key="a")
            first = image.image_id
            assert image.show(_PNG + b"b", 10, 5, key="b")
            sent = image.bytes_sent
            assert not image.show(_PNG + b"a", 10, 5, key="a")  # placed again
            assert image.image_id == first and image.bytes_sent == sent
            assert image.show(_PNG + b"a", 12, 6, key="a")  # same key, new size: sent
            for number in range(20):  # the oldest are deleted from the terminal
                image.show(_PNG, 4, 4, key=number)
            assert len(image._kept) == KEPT_IN_TERMINAL

    asyncio.run(scenario())


# --- console ------------------------------------------------------------------------


def test_block_sends_every_plot_and_output() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        code = f"print('hello')\n{_POINTS}\nggplot(mpg, aes('class')) + geom_bar()\n1 + 1"
        done = await _run_block(app, pilot, code)
        assert done["repr"] == "2" and done["error"] is None
        assert len(app.plots) == 2
        assert all(plot.png is not None and plot.png.startswith(_PNG) for plot in app.plots)
        assert (app.plots[1].width, app.plots[1].height) == app.pane_pixels()
        assert all(side % 2 == 0 for side in app.pane_pixels())
        assert app.current == 1 and _active_tab(app) == "plots-tab"
        streams = [e for e in app.events if e["kind"] == "stream"]
        assert streams and streams[0]["name"] == "stdout"
        assert app.editor.text == ""
        assert app.editor.run_history.entries == [code]

    _run(scenario)


def test_editor_indents_and_runs_blocks_like_the_repl() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        editor = app.editor
        await _type(app, pilot, "for i in range(3):")
        assert editor.text == "for i in range(3):\n    " and _done(app) == 0
        await pilot.press(*"total = i")
        await pilot.press("enter")
        assert editor.text.endswith("total = i\n    ") and _done(app) == 0
        await pilot.press("backspace")  # back one indent level
        assert editor.text.endswith("total = i\n")
        await pilot.press("enter")
        await _until(lambda: _done(app) == 1)
        done = await _run_block(app, pilot, "total")
        assert done["repr"] == "2"
        # a block pasted with a shared indent runs as one block
        pasted = "    a = 10\n    b = 5\n    a + b"
        done = await _run_block(app, pilot, pasted)
        assert done["repr"] == "15" and done["error"] is None

    _run(scenario)


def test_history_keys_and_search() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        editor = app.editor
        await _run_block(app, pilot, "alpha = 1")
        await _run_block(app, pilot, "beta = 2")
        await pilot.press("up")
        assert editor.text == "beta = 2"
        await pilot.press("up")
        assert editor.text == "alpha = 1"
        await pilot.press("down", "down")
        assert editor.text == ""
        await pilot.press("ctrl+r")
        search = app.query_one("#search", HistorySearch)
        assert search.display and app.focused is search
        await pilot.press(*"= ")
        await pilot.pause()
        assert editor.text == "beta = 2"
        await pilot.press("ctrl+r")
        await pilot.pause()
        assert editor.text == "alpha = 1"
        await pilot.press("enter")
        await pilot.pause()
        assert not search.display and app.focused is editor and editor.text == "alpha = 1"
        await pilot.press("ctrl+r", "z", "escape")
        await pilot.pause()
        assert editor.text == "alpha = 1"
        await pilot.press("ctrl+r", "b")
        await pilot.pause()
        await pilot.press("ctrl+c")  # Ctrl-C in the search box cancels the search
        await pilot.pause()
        assert not search.display and editor.text == "alpha = 1"

    _run(scenario)


def test_completion_popup_shows_docs_and_inserts() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        editor = app.editor
        menu = app.query_one("#menu", CompletionMenu)
        editor.set_text("geom_point(si")
        await pilot.press("tab")
        assert menu.display and [c.text for c in menu.found] == ["size_unit=", "size="]
        await pilot.press("down", "tab")
        assert editor.text == "geom_point(size=" and not menu.display
        editor.set_text("ggplot(mpg) + geom_hist")
        await pilot.press("tab")  # one candidate: inserted at once
        assert editor.text == "ggplot(mpg) + geom_histogram("
        editor.set_text("theme(axis_te")
        await pilot.press("tab")
        assert menu.display
        await pilot.press("x", "t", "_", "x")  # typing narrows the menu
        assert [c.text for c in menu.found] == ["axis_text_x="]
        await pilot.press("escape")
        assert not menu.display
        editor.set_text("    ")
        await pilot.press("tab")  # Tab in indentation indents
        assert editor.text == "        "
        editor.set_text("x = geom_point(size=1)")
        editor.move_cursor((0, 11))  # inside the name: the whole name is replaced
        await pilot.press("tab")
        await pilot.press("enter")
        assert editor.text == "x = geom_point(size=1)"

    _run(scenario)


# --- help and data -------------------------------------------------------------------


def test_help_from_f1_and_the_help_command() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        help_view = app.query_one("#help", HelpView)
        app.editor.set_text("ggplot(mpg) + geom_point(size=2)")
        app.editor.move_cursor((0, 18))
        await pilot.press("f1")
        await pilot.pause()
        assert _active_tab(app) == "help-tab" and help_view.title_text == "geom_point"
        assert "Parameters" in help_view.page
        app.show_tab("plots-tab")
        await _run_block(
            app,
            pilot,
            "def area(r):\n    'Area of a circle of radius r.'\n    return 3.14 * r * r\n",
        )
        app.editor.set_text("area(2)")
        app.editor.move_cursor((0, 1))
        await pilot.press("f1")  # not a ggrust name: the kernel looks it up
        await _until(lambda: help_view.title_text == "area")
        assert "Area of a circle" in help_view.page
        app.editor.set_text("geom_line(")
        await pilot.press("f1")  # just inside a call: the call's help
        await pilot.pause()
        assert help_view.title_text == "geom_line"
        app.editor.set_text("")
        await _run_block(app, pilot, "help(aes)")
        assert help_view.title_text == "aes" and _active_tab(app) == "help-tab"
        bad = (
            "class Bad:\n    @property\n    def __doc__(self):\n"
            "        raise RuntimeError('boom')\n\nbad = Bad()\n"
        )
        await _run_block(app, pilot, bad)
        generation = app.kernel.generation
        app.editor.set_text("bad")
        await pilot.press("f1")  # its docstring raises: an error, the kernel stays
        await _until(lambda: "boom" in str(_last_done(app).get("error")))
        assert app.kernel.generation == generation
        done = await _run_block(app, pilot, "type(bad).__name__")
        assert done["repr"] == "'Bad'"
        app.editor.set_text("nothing_here")
        await pilot.press("f1")
        await _until(lambda: "no name 'nothing_here'" in str(_last_done(app).get("error")))

    _run(scenario)


def test_show_puts_a_frame_in_the_data_tab() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        code = (
            "import polars as pl\n"
            "frame = pl.DataFrame({'name': ['a', None, 'c'], 'value': [1.5, 2.0, None]})\n"
            "show(frame)"
        )
        done = await _run_block(app, pilot, code)
        assert done["error"] is None and _active_tab(app) == "data-tab"
        view = app.query_one("#data", DataView)
        table = view.query_one("#table", DataTable)
        assert table.row_count == 3
        labels = [column.label.plain for column in table.columns.values()]
        assert labels == ["name\nstr · 1 null", "value\nf64 · 1 null"]
        assert table.get_row_at(1) == ["null", "2.0"]
        # The two-line headers (name, then type) draw no lines: an underline would run
        # under both lines and the cell's padding.
        for component in ("header", "header-cursor", "header-hover"):
            assert not table.get_component_rich_style(f"datatable--{component}").underline
        title = str(view.query_one("#data-title", Static).render())
        assert "frame" in title and "3 rows x 2 columns" in title
        done = await _run_block(app, pilot, "show(pl.LazyFrame({'x': range(20_000)}), name='big')")
        assert done["error"] is None and table.row_count == 10_000
        assert "first 10,000 shown" in str(view.query_one("#data-title", Static).render())
        done = await _run_block(app, pilot, "show(5)")
        assert "TypeError: show takes a plot or a data frame" in str(done["error"])

    _run(scenario)


# --- plots -----------------------------------------------------------------------------


def test_resize_and_zoom_re_render_at_the_new_size() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, _POINTS)
        before = (app.plots[0].width, app.plots[0].height)
        await pilot.resize_terminal(180, 50)
        await _until(lambda: (app.plots[0].width, app.plots[0].height) != before)
        assert (app.plots[0].width, app.plots[0].height) == app.pane_pixels()
        normal = app.plots[0].width
        await pilot.press("f4")
        await _until(lambda: app.plots[0].width > normal * 1.5)
        assert app.zoomed and (app.plots[0].width, app.plots[0].height) == app.pane_pixels()
        await pilot.press("f4")
        await _until(lambda: app.plots[0].width == normal)
        assert not app.zoomed

    _run(scenario, size=(120, 40))


def test_history_flavor_save_and_png_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app_module, "KEPT_PNGS", 3)

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        code = "\n".join(
            f"ggplot(mpg, aes('displ', 'hwy')) + geom_point(size={n})" for n in range(5)
        )
        await _run_block(app, pilot, code)
        assert len(app.plots) == 5 and app.current == 4
        assert sum(plot.png is not None for plot in app.plots) == 3
        assert app.plots[0].png is None
        for _ in range(4):
            await pilot.press("f2")
        assert app.current == 0
        await _until(lambda: app.plots[0].png is not None)  # rendered again
        assert sum(plot.png is not None for plot in app.plots) <= 3
        await pilot.press("f2")
        assert app.current == 0  # stays at the first
        await pilot.press("f6")
        assert app.style == "light"
        await _until(lambda: app.plots[0].style == "light")
        await pilot.press("ctrl+s")
        await _until(lambda: (tmp_path / "ggrust-plot-1.png").exists())
        assert (tmp_path / "ggrust-plot-1.png").read_bytes().startswith(_PNG)
        await _until(lambda: _done(app) == 2)
        await pilot.press("f6", "f6")
        assert app.style == "dark"
        done = await _run_block(app, pilot, "p = last()\np.as_dict()['layers'][0]['size']")
        assert done["repr"] == "0"
        done = await _run_block(app, pilot, "style('none')")
        assert done["error"] is None and app.style == "none"
        await _run_block(app, pilot, "clear()")
        assert app.plots == [] and app.current == -1

    _run(scenario)


def test_kitty_terminal_shows_plots_and_reuses_kept_images() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, f"{_POINTS}\n{_POINTS} + ggtitle('two')")
        image = app.plot_view.image
        assert image.display and image.image_id is not None
        await pilot.press("f2")
        await pilot.press("f3")
        displays = [e for e in app.events if e["kind"] == "display"]
        assert displays[-1]["sent"] is False  # placed again, not sent

    _run(scenario, terminal=TerminalInfo(kitty=True, style="dark"))


def test_terminal_without_graphics_shows_a_half_block_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = tmp_path / "opened.txt"
    browser = tmp_path / "browser.sh"
    browser.write_text(f'#!/bin/sh\necho "$1" > {opened}\n')
    browser.chmod(0o755)
    monkeypatch.setenv("BROWSER", f"{browser} %s")  # the kernel inherits it

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, _POINTS)
        await _until(lambda: app.plots[0].preview is not None)
        await pilot.pause()
        preview = app.query_one("#plot-preview", Static)
        assert preview.display and not app.query_one("#plot-message", Static).display
        columns, rows = app.preview_cells()
        assert app.plots[0].preview_key == (columns, rows, "dark")
        preview_text = app.plots[0].preview
        assert preview_text is not None
        lines = preview_text.plain.split("\n")
        assert len(lines) <= rows and max(map(len, lines)) <= columns
        assert max(map(len, lines)) >= columns - 1 or len(lines) >= rows - 1  # fills one side
        asks = sum(e["kind"] == "ask_render" for e in app.events)
        await pilot.pause(0.3)
        assert sum(e["kind"] == "ask_render" for e in app.events) == asks  # no render loop
        # a new size makes a new preview
        await pilot.resize_terminal(140, 44)
        await _until(lambda: app.plots[0].preview_key == (*app.preview_cells(), "dark"))
        assert app.preview_cells() != (columns, rows)
        await pilot.press("f7")  # compare needs images
        assert app.pinned is None
        await _click_plot_action(app, pilot, "browse")
        await _until(lambda: opened.exists() and opened.read_text().strip())
        assert opened.read_text().strip().endswith(".html")
        page = Path(opened.read_text().strip().removeprefix("file://"))
        assert page.exists() and "ggrust-tooltips" in page.read_text()

    _run(scenario)


def test_decode_png_undoes_every_filter_and_reads_rgb() -> None:
    import struct
    import zlib

    from ggrust._workspace.errors import PreviewError
    from ggrust._workspace.half_blocks import decode_png, half_block_text

    width, height = 5, 5
    rows = [
        bytes(
            value
            for x in range(width)
            for value in (x * 40, y * 50, (x * y * 13) % 256, 255 if x != 2 else 128)
        )
        for y in range(height)
    ]

    def filtered(kind: int, line: bytes, previous: bytes) -> bytes:
        out = bytearray()
        for i, value in enumerate(line):
            a = line[i - 4] if i >= 4 else 0
            b = previous[i]
            c = previous[i - 4] if i >= 4 else 0
            p = a + b - c
            paeth = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
            predictor = [0, a, b, (a + b) >> 1, paeth][kind]
            out.append((value - predictor) & 0xFF)
        return bytes(out)

    previous = bytes(width * 4)
    raw = b""
    for kind, line in enumerate(rows):
        raw += bytes([kind]) + filtered(kind, line, previous)
        previous = line

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    assert decode_png(png) == (width, height, rows)
    text = half_block_text(png)
    assert text.plain == "\n".join(["▀" * width] * 3)
    with pytest.raises(PreviewError, match="not a PNG"):
        decode_png(b"GIF89a")
    with pytest.raises(PreviewError, match="8-bit RGB or RGBA"):
        header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
        decode_png(png.replace(header, struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0)))


# --- kernel safety ---------------------------------------------------------------------


def test_interrupt_restart_and_recovery_keep_the_app_up() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        status = app.query_one("#status", Static)
        await _type(app, pilot, "import time\ntime.sleep(30)\n")
        await _until(lambda: app.kernel.busy)
        app.update_status()
        assert "kernel busy" in str(status.render())
        await asyncio.sleep(0.3)
        started = time.monotonic()
        await pilot.press("ctrl+c")
        await _until(lambda: _done(app) == 1, timeout=5)
        assert time.monotonic() - started < 2
        assert "KeyboardInterrupt" in str(_last_done(app)["error"])
        app.update_status()
        assert "kernel idle" in str(status.render()) and "last run" in str(status.render())

        app.editor.set_text("half typed")
        await pilot.press("ctrl+c")  # idle: Ctrl-C empties the editor
        assert app.editor.text == ""

        await _run_block(app, pilot, f"kept = 1\n{_POINTS}")
        first = app.kernel.pid
        await _type(app, pilot, "import os\nos._exit(1)\n")
        await _until(lambda: any(e["kind"] == "restart" for e in app.events), timeout=10)
        await _until(app.kernel.ready.is_set)
        assert app.kernel.pid != first
        done = await _run_block(app, pilot, "40 + 2")
        assert done["repr"] == "42"

        await pilot.press("f5")
        await _until(lambda: any(e["kind"] == "restarted" for e in app.events))
        await _until(app.kernel.ready.is_set)
        done = await _run_block(app, pilot, "kept")
        assert "NameError" in str(done["error"])
        done = await _run_block(app, pilot, "last()")  # the plot on screen is the old kernel's
        assert "WorkspaceError" in str(done["error"])
        assert len(app.plots) == 1 and app.plots[0].png is not None  # still viewable

    _run(scenario)


def test_kernel_that_dies_at_start_is_given_up_then_f5_retries() -> None:
    async def scenario() -> None:
        app = Workspace()
        app.kernel.command = [
            sys.executable,
            "-c",
            "import sys; sys.stderr.write('boom'); sys.exit(3)",
        ]
        async with app.run_test(size=(120, 40)) as pilot:
            await _until(lambda: any(e["kind"] == "gave_up" for e in app.events), timeout=20)
            assert app.gave_up
            app.update_status()
            assert "kernel stopped" in str(app.query_one("#status", Static).render())
            await _type(app, pilot, "1 + 1")
            assert app.queue == []
            app.kernel.command = [sys.executable, "-m", "ggrust._workspace.worker"]
            await pilot.press("f5")
            await _until(app.kernel.ready.is_set)
            assert not app.gave_up
            done = await _run_block(app, pilot, "2 + 2")
            assert done["repr"] == "4"

    asyncio.run(scenario())


def test_cli_without_textual_falls_back_to_the_classic_workspace(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from ggrust._workspace import cli as _cli
    from ggrust._workspace.classic import viewer as _viewer

    calls: list[list[str]] = []
    monkeypatch.setattr(_viewer, "main", lambda arguments=None: calls.append(list(arguments or [])))
    monkeypatch.setattr(_cli, "_has_textual", lambda: False)
    _cli.main([])
    assert calls == [[]]
    assert "pip install 'ggrust[workspace]'" in capsys.readouterr().err
    _cli.main(["--classic"])
    assert calls == [[], []]


def test_editor_is_highlighted_as_python() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        editor = app.query_one(CodeEditor)
        assert editor.language == "python" and editor.match_cursor_bracket

    _run(scenario)


# --- W2: variables, quick plots, completion of kernel names ------------------------


def test_describe_and_user_names_skip_the_starting_names() -> None:
    import polars as pl
    from ggrust import geom_point, ggplot
    from ggrust._workspace.variables import describe, user_names

    namespace: dict[str, object] = {"ggplot": ggplot, "mpg": 1, "_private": 2}
    baseline = dict(namespace)
    namespace["mpg"] = 3  # rebound: the user's now
    namespace["frame"] = pl.DataFrame({"a": [1, 2]})
    assert user_names(namespace, baseline) == ["mpg", "frame"]
    frame = describe("frame", namespace["frame"], [])
    assert (frame["kind"], frame["summary"], frame["type"]) == (
        "frame",
        "2 rows x 1 columns",
        "DataFrame",
    )
    plot_value = ggplot() + geom_point()
    plot = describe("p", plot_value, [None, plot_value])
    assert (plot["kind"], plot["summary"], plot["plot"]) == ("plot", "ggplot: point", 1)
    long = describe("text", "x" * 500, [])
    assert long["kind"] == "value" and len(long["summary"]) <= 80
    function = describe("f", lambda a, b=1: a, [])
    assert function["callable"] and function["summary"] == "f(a, b=1)"


def test_completion_sees_kernel_names_and_their_attributes() -> None:
    import polars as pl
    from ggrust._workspace.completion import kernel_namespace
    from ggrust._workspace.variables import describe

    namespace = kernel_namespace(
        [describe("cars", pl.DataFrame({"a": [1]}), []), describe("fit", lambda x: x, [])]
    )
    found = candidates("car", namespace)
    assert [c.text for c in found] == ["cars"] and "1 rows x 1 columns" in found[0].detail
    assert "cars.filter(" in [c.text for c in candidates("cars.fil", namespace)]
    assert [c.text for c in candidates("cars.head(", namespace)] == ["n="]
    assert [c.text for c in candidates("fi", namespace) if c.text.startswith("fit")] == ["fit("]
    assert candidates("geom_poi", namespace)[0].text == "geom_point("  # ggrust's still there


def test_variables_tab_lists_names_and_opens_them() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        code = (
            "import polars as pl\n"
            "cars = pl.DataFrame({'speed': [1.0, 2.0, 3.0], 'kind': ['a', 'b', 'a']})\n"
            f"p = {_POINTS}\n"
            "count = 42"
        )
        done = await _run_block(app, pilot, code)
        assert done["error"] is None
        view = app.query_one("#variables-view", VariablesView)
        names = {item["name"]: item for item in view.items}
        assert set(names) == {"pl", "cars", "p", "count"}
        assert names["cars"]["summary"] == "3 rows x 2 columns"
        assert names["p"]["kind"] == "plot" and names["count"]["summary"] == "42"
        # completion in the editor sees them
        app.editor.set_text("car")
        await pilot.press("tab")
        assert app.editor.text == "cars"
        app.editor.set_text("")
        # Enter on the frame: show(cars) in the Data tab
        app.show_tab("variables-tab")
        table = view.query_one("#variables", DataTable)
        table.focus()
        table.move_cursor(row=[item["name"] for item in view.items].index("cars"))
        await pilot.press("enter")
        await _until(lambda: _active_tab(app) == "data-tab")
        assert app.query_one("#data", DataView).variable == "cars"
        # Enter on the plot: shown (it becomes a plot of the history), then switched to
        app.show_tab("variables-tab")
        table.focus()
        table.move_cursor(row=[item["name"] for item in view.items].index("p"))
        await pilot.press("enter")
        await _until(lambda: len(app.plots) == 1)
        await _until(lambda: any(i["name"] == "p" and i["plot"] == 0 for i in view.items))
        app.show_tab("variables-tab")
        table.focus()
        table.move_cursor(row=[item["name"] for item in view.items].index("p"))
        await pilot.press("enter")
        await pilot.pause()
        assert len(app.plots) == 1 and _active_tab(app) == "plots-tab"  # no second copy
        app.editor.focus()
        await _run_block(app, pilot, "del count")
        assert "count" not in [item["name"] for item in view.items]

    _run(scenario)


def test_quick_plot_code_checks_column_types() -> None:
    import polars as pl
    from ggrust._workspace.errors import QuickPlotError
    from ggrust._workspace.quick_plots import quick_plot_code

    frame = pl.DataFrame(
        {"hwy": [1.5, 2.0], "class": ["a", "b"], "year": [1999, 2008], "it's": [1, 2]}
    )
    assert quick_plot_code("mpg", frame, "histogram", "hwy") == (
        'ggplot(mpg, aes("hwy")) + geom_histogram()'
    )
    assert quick_plot_code("mpg", frame, "bar", "class") == 'ggplot(mpg, aes("class")) + geom_bar()'
    assert quick_plot_code("mpg", frame, "scatter", "year", "hwy") == (
        'ggplot(mpg, aes("year", "hwy")) + geom_point()'
    )
    assert quick_plot_code("mpg", frame, "density", "it's") == (
        'ggplot(mpg, aes("it\'s")) + geom_density()'
    )
    many = pl.DataFrame({"letter": list("abcdefghij")})
    assert quick_plot_code("m", many, "bar", "letter").endswith("+ coord_flip()")
    with pytest.raises(QuickPlotError, match="press b for a bar chart"):
        quick_plot_code("mpg", frame, "histogram", "class")
    with pytest.raises(QuickPlotError, match="press h for a histogram"):
        quick_plot_code("mpg", frame, "bar", "hwy")
    with pytest.raises(QuickPlotError, match="a name in the console"):
        quick_plot_code(None, frame, "histogram", "hwy")


def test_quick_plots_from_the_data_tab_run_their_code() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, "show(mpg)")
        view = app.query_one("#data", DataView)
        table = view.query_one("#table", DataTable)
        table.focus()
        columns = view.frame.columns if view.frame is not None else []
        table.move_cursor(column=columns.index("hwy"))
        before = _done(app)
        await pilot.press("h")
        await _until(lambda: _done(app) > before and len(app.plots) == 1)
        assert app.editor.run_history.entries[-1] == 'ggplot(mpg, aes("hwy")) + geom_histogram()'
        # scatter: s on x, then s on y
        app.show_tab("data-tab")
        table.focus()
        table.move_cursor(column=columns.index("displ"))
        await pilot.press("s")
        assert view.scatter_x == "displ"
        table.move_cursor(column=columns.index("hwy"))
        await pilot.press("s")
        await _until(lambda: len(app.plots) == 2)
        assert (
            app.editor.run_history.entries[-1] == 'ggplot(mpg, aes("displ", "hwy")) + geom_point()'
        )
        # a histogram of a text column says what to press instead
        app.show_tab("data-tab")
        table.focus()
        table.move_cursor(column=columns.index("class"))
        await pilot.press("h")
        await pilot.pause()
        assert len(app.plots) == 2
        log = " ".join(strip.text.strip() for strip in app.log_view.lines)
        assert "QuickPlotError" in log and "'class' is str" in log and "bar chart" in log

    _run(scenario)


# --- W2: session persistence ------------------------------------------------------------


def test_session_store_bounds_and_survives_junk(tmp_path: Path) -> None:
    from ggrust._workspace import session

    store = session.SessionStore(tmp_path)
    store.save_history([f"x = {n}" for n in range(session.MAX_HISTORY + 5)] + ["y" * 30_000])
    history = store.load_history()
    assert len(history) == session.MAX_HISTORY and history[-1] == f"x = {session.MAX_HISTORY + 4}"
    for number in range(session.MAX_PLOTS + 3):
        store.add_plot(number + 1, _PNG, 10, 10, "dark", None)
    assert len(store.load_plots()) == session.MAX_PLOTS
    assert store.load_plots()[0].number == 4
    assert len(list(store.plots_folder.glob("*.png"))) == session.MAX_PLOTS
    (tmp_path / "history.json").write_text("{not json")
    (store.plots_folder / "index.json").write_text(
        '[{"number": 1, "png": "../../etc/passwd", "width": 1, "height": 1, "style": "dark"}]'
    )
    assert store.load_history() == [] and store.load_plots() == []
    store.clear()


def test_history_and_plots_survive_a_restart(tmp_path: Path) -> None:
    async def first(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, "answer = 42")
        await _run_block(app, pilot, _POINTS)
        assert app.plots[0].spec_file is not None and app.plots[0].stored is not None

    async def second(app: Workspace, pilot: Pilot[None]) -> None:
        assert app.editor.run_history.entries == ["answer = 42", _POINTS]
        assert len(app.plots) == 1 and app.plots[0].stored is not None
        # the kept plot is taken on by the new kernel once it is ready (not only after a
        # resize: that raced with a slow kernel start) and re-rendered at the pane's size
        assert any(e["kind"] == "ask_adopt" for e in app.events)
        await _until(lambda: app.plots[0].generation == app.kernel.generation)
        assert (app.plots[0].width, app.plots[0].height) == app.pane_pixels()
        done = await _run_block(app, pilot, "last() + theme_bw()")
        assert done["error"] is None and len(app.plots) == 2
        await _run_block(app, pilot, "clear()")
        assert app.store is not None and app.store.plots == []

    _run(first, data=tmp_path)
    _run(second, size=(150, 44), data=tmp_path)
    assert not list((tmp_path / "plots").glob("*.png"))


# --- W2: ggrust run --watch ------------------------------------------------------------


def test_watched_script_runs_again_on_save_and_replaces_its_plots(tmp_path: Path) -> None:
    script = tmp_path / "plots.py"
    script.write_text(f"n = 1\n{_POINTS}\n")

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _until(lambda: len(app.plots) == 1 and _done(app) >= 1)
        await _run_block(app, pilot, "print(n)")
        time.sleep(0.01)  # a new modification time on coarse clocks
        script.write_text(
            f"n = 2\n{_POINTS} + ggtitle('again')\nggplot(mpg, aes('hwy')) + geom_histogram()\n"
        )
        await _until(lambda: app.script_runs == 2 and _done(app) >= 3)
        await _until(lambda: len(app.plots) == 2)
        assert [plot.script_run for plot in app.plots] == [2, 2]
        script.write_text("raise ValueError('broken')\n")  # a broken save keeps the plots
        await _until(lambda: app.script_runs == 3 and _done(app) >= 4)
        error = str(_last_done(app)["error"])
        assert "ValueError: broken" in error and "plots.py" in error
        assert len(app.plots) == 2

    _run(scenario, script=script, watch=True)


def test_run_arguments_are_checked(tmp_path: Path) -> None:
    from ggrust._workspace.errors import ScriptError

    script = tmp_path / "s.py"
    script.write_text("x = 1\n")
    assert app_module.script_argument(["run", str(script), "--watch"]) == (script, True)
    with pytest.raises(ScriptError, match="it is missing"):
        app_module.script_argument(["run", str(tmp_path / "nope.py")])
    with pytest.raises(ScriptError, match="it is a folder"):
        app_module.script_argument(["run", str(tmp_path)])
    with pytest.raises(ScriptError, match="unknown option"):
        app_module.script_argument(["run", str(script), "--fast"])
    with pytest.raises(ScriptError, match="takes one script"):
        app_module.script_argument(["run"])


def test_probe_reads_ghosttys_rgba_background() -> None:
    light = parse_probe(b"\x1b]11;rgba:ffff/ffff/ffff/ffff\x1b\\\x1b[?62;22c")
    dark = parse_probe(b"\x1b]11;rgba:1e1e/1e1e/2e2e/ffff\x07\x1b[?1;2c")
    assert (light.style, dark.style) == ("light", "dark")


def test_echo_shows_the_code_without_a_prompt_and_folds_long_lines() -> None:
    """The echo is the code as typed (no prompt glyph); no rule after a block."""

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        long = "x = " + " + ".join(["1"] * 60)
        await _run_block(app, pilot, f"if True:\n    {long}\n")
        lines = [strip.text for strip in app.log_view.lines]
        start = next(n for n, line in enumerate(lines) if line.startswith("if True:"))
        assert lines[start + 1].startswith("    x = 1")
        assert "".join(lines[start + 1 : start + 4]).replace(" ", "").startswith("x=1+1+1")
        assert not any("\u276f" in line or "\u2500" in line for line in lines)
        assert lines[-1].strip().startswith("1 \u2713")  # the block's number and time

    _run(scenario, size=(100, 40))


# --- W2 bug-hunt regressions ------------------------------------------------------------


def test_describe_never_raises_and_skips_sorting_sets() -> None:
    from ggrust._workspace.variables import describe

    class Odd:
        pass

    Odd.__module__ = None  # ty: ignore[invalid-assignment]

    class BadSignature:
        @property
        def __signature__(self) -> object:
            raise RuntimeError("no")

        def __call__(self) -> None:
            pass

    assert describe("odd", Odd(), [])["kind"] == "value"
    assert describe("f", BadSignature(), [])["summary"] == "f(...)"
    start = time.perf_counter()
    big = describe("s", {str(n) for n in range(1_000_000)}, [])
    assert big["summary"] == "set of 1,000,000 items" and time.perf_counter() - start < 0.2


def test_completion_fixes_for_kernel_names() -> None:
    import pathlib

    from ggrust._workspace.completion import kernel_namespace
    from ggrust._workspace.variables import describe

    class Mine:
        pass

    namespace = kernel_namespace(
        [
            describe("p", pathlib.Path("."), []),
            describe("thing", Mine(), []),
            describe("geom_mine", lambda: None, []),
        ]
    )
    texts = [c.text for c in candidates("p.cw", namespace)]
    assert texts == ["p.cwd("]  # a classmethod keeps its ``(``
    assert candidates("thing.", namespace) == []  # no stand-in internals
    assert "color=" not in [c.text for c in candidates("geom_mine(", namespace)]


def test_quick_plot_refuses_a_frame_named_like_ggrust() -> None:
    import polars as pl
    from ggrust._workspace.errors import QuickPlotError
    from ggrust._workspace.quick_plots import quick_plot_code

    with pytest.raises(QuickPlotError, match="hides ggrust's aes"):
        quick_plot_code("aes", pl.DataFrame({"a": ["x"]}), "bar", "a")


def test_session_index_with_junk_fields_is_skipped(tmp_path: Path) -> None:
    import json

    from ggrust._workspace import session

    store = session.SessionStore(tmp_path)
    (store.plots_folder / "a.png").write_bytes(_PNG)
    good = {"number": 1, "png": "a.png", "width": 2, "height": 2, "style": "dark"}
    junk = [
        {**good, "png": 5},
        {**good, "number": "x"},
        {**good, "height": None},
        {**good, "style": "pink"},
        "not a dict",
    ]
    index = [*junk, {**good, "spec": "index.json"}]
    (store.plots_folder / "index.json").write_text(json.dumps(index))
    plots = store.load_plots()
    assert len(plots) == 1 and plots[0].spec is None


def test_show_takes_a_series_and_interrupt_keeps_a_watched_save(tmp_path: Path) -> None:
    script = tmp_path / "slow.py"
    script.write_text("import time\ntime.sleep(30)\n")

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _until(lambda: app.kernel.busy)
        script.write_text("ran_again = True\n")
        await _until(lambda: len(app.queue) == 1)
        await pilot.press("ctrl+c")
        await _until(lambda: any(i["name"] == "ran_again" for i in app.variables))
        done = await _run_block(app, pilot, "import polars as pl\nshow(pl.Series('a', [1, 2]))")
        assert done["error"] is None and _active_tab(app) == "data-tab"

    _run(scenario, script=script, watch=True)


def test_script_tracebacks_keep_frames_of_modules_beside_it(tmp_path: Path) -> None:
    from ggrust._workspace.worker import _traceback

    (tmp_path / "helper.py").write_text("def f():\n    return 1 / 0\n")
    script = tmp_path / "main.py"
    sys.path.insert(0, str(tmp_path))
    try:
        import helper  # ty: ignore[unresolved-import]

        code = compile("helper.f()\n", str(script), "exec")
        try:
            exec(code, {"helper": helper})
        except ZeroDivisionError as error:
            text = _traceback(error, str(script))
    finally:
        sys.path.remove(str(tmp_path))
        sys.modules.pop("helper", None)
    assert "main.py" in text and "helper.py" in text and "return 1 / 0" in text


# --- W3: compare, script tab, fallback, hover ----------------------------------------------


def test_compare_pins_a_plot_and_renders_both_at_half_width() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await pilot.press("f7")
        assert app.pinned is None  # one plot or none: nothing to compare
        await _run_block(app, pilot, f"{_POINTS}\n{_POINTS} + ggtitle('two')")
        full = app.pane_pixels()
        assert (app.plots[1].width, app.plots[1].height) == full
        await pilot.press("f7")
        assert app.pinned is app.plots[1] and app.current == 0
        half = app.pane_pixels()
        assert half[0] < full[0] * 0.55 and half[1] == full[1]
        await _until(lambda: all((p.width, p.height) == half for p in app.plots))
        await pilot.pause()
        view = app.plot_view
        assert view.comparing and view.left_image.display
        assert view.left_image.image_id is not None and view.image.image_id is not None
        assert view.left_image.image_id != view.image.image_id
        assert str(app.query_one("#plot-area").border_title).startswith("plot 2/2 │ plot 1/2")
        # a new plot comes at half width, on the right; the pinned one stays
        await _run_block(app, pilot, f"{_POINTS} + ggtitle('three')")
        assert app.current == 2 and app.pinned is app.plots[1]
        assert (app.plots[2].width, app.plots[2].height) == half
        await pilot.press("f7")
        assert app.pinned is None and not view.comparing
        await _until(lambda: (app.plots[2].width, app.plots[2].height) == full)
        await pilot.press("f7")
        await _run_block(app, pilot, "clear()")
        assert app.pinned is None and not view.comparing

    _run(scenario, terminal=TerminalInfo(kitty=True, style="dark"))


def test_statement_at_takes_whole_blocks_and_decorators() -> None:
    source = (
        "import math\n\n@decorator\ndef f(x):\n    return x\n# note\n"
        "for i in range(3):\n    print(i)\n"
    )
    assert statement_at(source, 0) == (0, 0)
    assert statement_at(source, 2) == (2, 4)  # the decorator belongs to its function
    assert statement_at(source, 4) == (2, 4)
    assert statement_at(source, 5) == (5, 5)  # a comment between statements: itself
    assert statement_at(source, 7) == (6, 7)
    assert statement_at("for i in (:\n    pass\n", 1) == (1, 1)  # no parse: the line
    assert next_statement_row(source, 4) == 6  # skips the comment
    assert next_statement_row(source, 7) == 8


def test_script_editor_sends_statements_and_saves(tmp_path: Path) -> None:
    script = tmp_path / "analysis.py"
    script.write_text("total = 0\nfor n in range(4):\n    total += n\n\nmissing = 1\n")

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, f"edit({str(script)!r})")
        await _until(lambda: app.script.path == script)
        await pilot.pause()
        editor = app.script
        assert editor.display and app.focused is editor
        before = _done(app)
        await pilot.press("ctrl+enter")  # line 1
        await _until(lambda: _done(app) > before)
        assert editor.cursor_location == (1, 0)
        before = _done(app)
        await pilot.press("f9")  # the for block, both lines
        await _until(lambda: _done(app) > before)
        assert editor.cursor_location == (4, 0)
        done = await _run_block(app, pilot, "total")
        assert done["repr"] == "6"
        assert app.editor.run_history.entries[-2] == "for n in range(4):\n    total += n"
        # a selection is sent as it is
        editor.focus()
        editor.selection = Selection((4, 0), (4, 7))
        before = _done(app)
        await pilot.press("ctrl+enter")
        await _until(lambda: _done(app) > before)
        assert "NameError" in str(_last_done(app)["error"])  # `missing` alone
        # edit, save, close
        editor.focus()
        editor.move_cursor((4, 0))
        editor.insert("# edited\n")
        await pilot.pause()
        assert editor.modified and "●" in str(editor.border_title)
        await pilot.press("ctrl+s")
        assert (
            script.read_text().startswith("total = 0\nfor") and "# edited\n" in script.read_text()
        )
        assert not editor.modified
        editor.insert("x = 1\n")
        await pilot.press("ctrl+w")
        assert editor.path == script  # unsaved: only a warning
        await pilot.press("ctrl+w")
        assert editor.path is None and not editor.display
        assert "x = 1" not in script.read_text()
        # errors are typed and said in the console
        await _run_block(app, pilot, f"edit({str(tmp_path)!r})")
        await _until(lambda: "it is a folder" in _log_text(app))
        assert "ScriptError" in _log_text(app)
        done = await _run_block(app, pilot, "edit(5)")
        assert "TypeError" in str(done["error"])

    _run(scenario)


def _log_text(app: Workspace) -> str:
    return "\n".join(strip.text for strip in app.log_view.lines)


def test_hover_index_finds_points_bars_and_lines_like_the_runtime() -> None:
    import json

    from ggrust._workspace.errors import HoverError
    from ggrust._workspace.hover import HoverIndex

    def column(values: list[str], label: str | None = None) -> dict[str, object]:
        distinct = sorted(set(values))
        return {"label": label, "values": distinct, "codes": [distinct.index(v) for v in values]}

    panel = [0, 0, 200, 100]
    payload = {
        "layers": [
            {
                "panel": panel,
                "layer": 0,
                "lookup": "nearest",
                "targets": {
                    "kind": "points",
                    "x": [10, 50],
                    "y": [10, 50],
                    "radius": [2, 2],
                    "rows": [0, 1],
                },
                "lines": [column(["a", "b"], "name")],
                "marker": column(["#ff0000", "#00ff00"]),
                "axis_x": column(["1", "5"]),
            },
            {
                "panel": panel,
                "layer": 1,
                "lookup": "hover_x",
                "targets": {
                    "kind": "rects",
                    "x": [100, 100],
                    "y": [60, 30],
                    "width": [20, 20],
                    "height": [40, 30],
                    "rows": [0, 1],
                },
                "lines": [column(["3", "4"], "count")],
            },
            {
                "panel": panel,
                "layer": 2,
                "lookup": "hover_x",
                "targets": {
                    "kind": "vertices",
                    "x": [150, 170, 190, 150, 190],
                    "y": [10, 20, 30, 80, 90],
                    "line": [0, 0, 0, 1, 1],
                    "rows": [0, 1, 2, 3, 4],
                },
                "lines": [column(["p", "q", "r", "s", "t"])],
            },
        ]
    }
    index = HoverIndex(json.dumps(payload))
    [hit] = index.lookup(12, 11)  # within radius + 5.1 px
    assert hit.lines[0].label == "name" and hit.lines[0].value == "a"
    assert hit.marker == "#ff0000" and hit.axis_x == "1" and (hit.x, hit.y) == (10, 10)
    assert index.lookup(30, 30) == []  # between points, out of reach
    assert index.lookup(250, 10) == []  # outside the panel
    stacked = index.lookup(110, 5)  # along x: every bar segment, pointing at its top
    assert [t.lines[0].value for t in stacked] == ["3", "4"] and stacked[0].y == 60
    lines = index.lookup(171, 50)  # the nearest vertex of each line spanning x...
    assert [t.lines[0].value for t in lines] == ["q"]  # ...kept only when aligned
    with pytest.raises(HoverError, match="layers"):
        HoverIndex("{}")
    payload["layers"][0]["targets"]["radius"] = [2]
    with pytest.raises(HoverError, match="different lengths"):
        HoverIndex(json.dumps(payload))


def test_hover_over_a_plot_shows_its_tooltip_and_respects_none() -> None:
    from textual.geometry import Offset

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(
            app,
            pilot,
            "frame = {'x': [1.0, 2.0, 3.0], 'y': [1.0, 3.0, 2.0], 'name': ['ant', 'bee', 'cat']}\n"
            "ggplot(frame, aes('x', 'y')) + geom_point(size=8, "
            "tooltips=layer_tooltips().line('@name'))",
        )
        await pilot.pause()
        image = app.plot_view.image
        plot = app.plots[0]
        app.hover_at = (image, 0.5, 0.5, time.perf_counter())
        app.update_hover()  # asks for the targets
        await _until(lambda: plot.hover is not None)
        assert plot.hover is not None
        index = plot.hover[1]
        layer = index.layers[0]
        # hover the middle point ('bee') through a real mouse move, at its cell
        from ggrust._workspace.worker import SCALE

        width, height = plot.width / SCALE, plot.height / SCALE
        column = layer.x[1] / width * image.columns
        row = layer.y[1] / height * image.rows
        await pilot.hover("#plot", offset=Offset(int(column), int(row)))
        await pilot.pause()
        box = app.query_one("#hover", Static)
        assert box.display and "bee" in str(box.render())
        assert app.query_one("#hover-x", Static).display  # axis tooltips on the edges
        hovers = [e for e in app.events if e["kind"] == "hover"]
        assert hovers and hovers[-1]["hits"] == 1
        await pilot.hover("#status")  # leaving the image hides it
        await pilot.pause()
        assert not box.display
        # tooltips="none": no targets, nothing shown
        await _run_block(app, pilot, "ggplot(frame, aes('x', 'y')) + geom_point(tooltips='none')")
        await pilot.pause()
        plot = app.plots[1]
        app.hover_at = (image, 0.5, 0.5, time.perf_counter())
        app.update_hover()
        await _until(lambda: plot.hover is not None)
        assert plot.hover is not None and len(plot.hover[1]) == 0
        await pilot.hover("#plot", offset=Offset(10, 10))
        await pilot.pause()
        assert not box.display

    _run(scenario, terminal=TerminalInfo(kitty=True, style="dark"))


def test_write_script_keeps_links_modes_and_line_endings(tmp_path: Path) -> None:
    import os
    import stat

    from ggrust._workspace.script import newline_of, read_script, write_script

    real = tmp_path / "real.py"
    real.write_text("a = 1\n")
    link = tmp_path / "link.py"
    link.symlink_to(real)
    write_script(link, "a = 2\n")
    assert link.is_symlink() and real.read_text() == "a = 2\n"  # the target is written
    new = tmp_path / "new.py"
    write_script(new, "b = 1\n")
    umask = os.umask(0)
    os.umask(umask)
    assert stat.S_IMODE(new.stat().st_mode) == 0o666 & ~umask  # not private
    windows = tmp_path / "windows.py"
    windows.write_bytes(b"a = 1\r\nb = 2\r\n")
    text = read_script(windows)
    assert newline_of(text) == "\r\n" and newline_of("a\nb\r\n") == "\n"
    write_script(windows, text.replace("\r\n", "\n") + "c = 3\n", "\r\n")
    assert windows.read_bytes() == b"a = 1\r\nb = 2\r\nc = 3\r\n"


def test_decode_png_refuses_a_short_header() -> None:
    import struct
    import zlib

    from ggrust._workspace.errors import PreviewError
    from ggrust._workspace.half_blocks import decode_png

    body = b"\x00\x00\x01"
    chunk = struct.pack(">I", len(body)) + b"IHDR" + body + struct.pack(">I", zlib.crc32(body))
    with pytest.raises(PreviewError, match="header chunk has 3 bytes"):
        decode_png(b"\x89PNG\r\n\x1a\n" + chunk)


def test_unsaved_warning_is_given_again_after_a_new_edit(tmp_path: Path) -> None:
    script = tmp_path / "s.py"
    script.write_text("x = 1\n")

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, f"edit({str(script)!r})")
        await _until(lambda: app.script.path == script)
        editor = app.script
        editor.focus()
        editor.insert("y = 2\n")
        await pilot.pause()
        await pilot.press("ctrl+q")  # warns only
        assert app.is_running and app.unsaved_warned
        editor.insert("z = 3\n")  # a new edit: the next Ctrl-W warns again
        await pilot.pause()
        await pilot.press("ctrl+w")
        assert editor.path == script

    _run(scenario)


def test_hover_asks_again_after_the_plot_comes_back_or_changes_look() -> None:
    from textual.geometry import Offset

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, f"{_POINTS}\n{_POINTS} + ggtitle('two')")
        await pilot.pause()

        async def hover_ready() -> None:
            await pilot.hover("#plot", offset=Offset(3, 3))
            plot = app.plots[app.current]
            await _until(
                lambda: (
                    plot.hover is not None
                    and plot.hover[0] == (plot.width, plot.height, plot.style)
                )
            )

        await hover_ready()
        await pilot.press("f2")
        await hover_ready()
        await pilot.press("f3")
        await pilot.press("f2")  # back: its targets were dropped, so asked again
        await hover_ready()
        for _ in range(3):  # dark, light, none, dark again
            await pilot.press("f6")
            await _until(lambda: app.plots[app.current].style == app.style)
            await hover_ready()

    _run(scenario, terminal=TerminalInfo(kitty=True, style="dark"))


def test_hover_after_a_restart_adopts_the_kept_plot(tmp_path: Path) -> None:
    from textual.geometry import Offset

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, _POINTS)
        await pilot.pause()
        await pilot.press("f5")
        await _until(app.kernel.ready.is_set)
        plot = app.plots[0]
        await pilot.hover("#plot", offset=Offset(3, 3))  # adopts it
        await _until(lambda: plot.generation == app.kernel.generation)
        await pilot.hover("#plot", offset=Offset(4, 4))  # then asks for its targets
        await _until(lambda: plot.hover is not None)

    _run(scenario, terminal=TerminalInfo(kitty=True, style="dark"), data=tmp_path)


def test_preview_of_a_plot_nothing_can_redraw_says_so() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, _POINTS)
        plot = app.plots[0]
        plot.generation, plot.spec_file, plot.preview, plot.preview_key = -5, None, None, None
        app.show_current()
        await pilot.pause()
        message = app.query_one("#plot-message", Static)
        assert "kernel that stopped" in str(message.render())

    _run(scenario)


def test_the_look_follows_the_terminal_and_frames_every_region() -> None:
    """ANSI theme per terminal background, framed regions with titles, words that act."""
    from ggrust._workspace.app import THEMES
    from rich.markup import escape

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        assert app.theme == THEMES["light"].name and app.current_theme.ansi
        for name in ("#console-frame", "#plot-area", "#data", "#help", "#variables-view"):
            assert app.query_one(name).has_class("frame"), name
        assert str(app.query_one("#console-frame").border_title) == "console"
        area = app.query_one("#plot-area")
        await _run_block(app, pilot, f"{_POINTS} + ggtitle('[bold]miles[/bold]')")
        # drawn as typed, not read as markup
        assert str(area.border_title) == escape("plot 1/1 · [bold]miles[/bold]")
        assert "light" in str(area.border_subtitle)  # the plot look, last word
        await _click_plot_action(app, pilot, "zoom")
        assert app.zoomed and "unzoom" in str(area.border_subtitle)
        await _click_plot_action(app, pilot, "flavor")
        assert app.style == "none" and "none" in str(area.border_subtitle)

    _run(scenario, terminal=TerminalInfo(kitty=False, style="light"))


def test_a_dark_terminal_gets_the_dark_ansi_theme() -> None:
    """A dark terminal gets the dark theme; the input has its own frame, grows and shrinks."""
    from ggrust._workspace.app import THEMES

    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        assert app.theme == THEMES["dark"].name
        editor = app.editor
        assert not app.query("#prompt") and editor.has_class("frame")  # its own compartment
        assert "Enter runs" in str(editor.border_subtitle)
        assert editor.size.height == 1  # one line inside its frame
        editor.set_text("a = 1\nb = 2\nc = 3")
        await pilot.pause()
        assert editor.size.height == 3  # the input grows with its lines
        await pilot.press("enter")  # a complete block runs
        await _until(lambda: not editor.text)
        await pilot.pause()
        assert editor.size.height == 1  # and shrinks back

    _run(scenario)
