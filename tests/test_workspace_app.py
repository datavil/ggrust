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
from ggrust._workspace.terminal import TerminalInfo, parse_probe
from ggrust._workspace.views import DataView, HelpView
from textual.pilot import Pilot
from textual.widgets import DataTable, Static, TabbedContent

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


def test_terminal_without_graphics_says_so() -> None:
    async def scenario(app: Workspace, pilot: Pilot[None]) -> None:
        await _run_block(app, pilot, _POINTS)
        message = app.query_one("#plot-message", Static)
        assert message.display and "cannot show images" in str(message.render())

    _run(scenario)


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
    from ggrust import _cli, _viewer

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
