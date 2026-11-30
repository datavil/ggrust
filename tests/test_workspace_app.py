"""Headless tests of the workspace spike (``ggrust._workspace``) through Textual's pilot."""

import asyncio
import sys
import time

import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_image")

if sys.platform == "win32":
    pytest.skip("the workspace needs a POSIX system", allow_module_level=True)

from ggrust._workspace.app import CodeBox, Workspace

_PNG = b"\x89PNG\r\n\x1a\n"


async def _until(condition: object, timeout: float = 30.0) -> None:
    """Wait until ``condition()`` is true, or fail after ``timeout`` seconds."""
    deadline = time.monotonic() + timeout
    while not condition():  # ty: ignore[call-non-callable]
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for the workspace")
        await asyncio.sleep(0.05)


def _done(app: Workspace) -> int:
    return sum(1 for event in app.events if event.get("kind") == "done")


async def _type_and_run(app: Workspace, pilot: object, code: str) -> None:
    box = app.query_one("#code", CodeBox)
    box.text = code
    box.move_cursor(box.document.end)
    await pilot.press("enter")  # ty: ignore[unresolved-attribute]


def test_block_sends_every_plot_and_output() -> None:
    async def scenario() -> None:
        app = Workspace()
        async with app.run_test(size=(160, 48)) as pilot:
            await _until(app.ready.is_set)
            code = (
                "print('hello')\n"
                "ggplot(mpg, aes('displ', 'hwy')) + geom_point()\n"
                "ggplot(mpg, aes('class')) + geom_bar()\n"
                "1 + 1"
            )
            await _type_and_run(app, pilot, code)
            await _until(lambda: _done(app) == 1)
            assert len(app.plots) == 2
            assert all(plot.png.startswith(_PNG) for plot in app.plots)
            width, height = app.pane_pixels()
            assert (app.plots[1].width, app.plots[1].height) == (width, height)
            assert app.current == 1
            done = next(event for event in app.events if event["kind"] == "done")
            assert done["repr"] == "2" and done["error"] is None
            streams = [e for e in app.events if e["kind"] == "stream"]
            assert streams and streams[0]["name"] == "stdout"

    asyncio.run(scenario())


def test_incomplete_block_waits_for_more_lines() -> None:
    async def scenario() -> None:
        app = Workspace()
        async with app.run_test(size=(120, 40)) as pilot:
            await _until(app.ready.is_set)
            await _type_and_run(app, pilot, "for i in range(2):")
            await pilot.pause()
            assert app.query_one("#code", CodeBox).text.count("\n") == 1
            assert _done(app) == 0

    asyncio.run(scenario())


def test_resize_re_renders_at_the_new_size() -> None:
    async def scenario() -> None:
        app = Workspace()
        async with app.run_test(size=(120, 40)) as pilot:
            await _until(app.ready.is_set)
            await _type_and_run(app, pilot, "ggplot(mpg, aes('displ', 'hwy')) + geom_point()")
            await _until(lambda: _done(app) == 1)
            before = (app.plots[0].width, app.plots[0].height)
            await pilot.resize_terminal(180, 50)
            await _until(lambda: (app.plots[0].width, app.plots[0].height) != before)
            assert (app.plots[0].width, app.plots[0].height) == app.pane_pixels()

    asyncio.run(scenario())


def test_interrupt_and_restart_keep_the_app_up() -> None:
    async def scenario() -> None:
        app = Workspace()
        async with app.run_test(size=(120, 40)) as pilot:
            await _until(app.ready.is_set)
            await _type_and_run(app, pilot, "import time\ntime.sleep(30)\n")
            await _until(lambda: app.busy)
            await asyncio.sleep(0.3)
            started = time.monotonic()
            await pilot.press("ctrl+c")
            await _until(lambda: _done(app) == 1, timeout=5)
            assert time.monotonic() - started < 2
            done = [e for e in app.events if e["kind"] == "done"][-1]
            assert "KeyboardInterrupt" in str(done["error"])

            first = app.process.pid if app.process else None
            await _type_and_run(app, pilot, "import os\nos._exit(1)\n")
            await _until(lambda: any(e["kind"] == "restart" for e in app.events), timeout=10)
            await _until(app.ready.is_set)
            assert app.process is not None and app.process.pid != first
            await _type_and_run(app, pilot, "40 + 2")
            await _until(lambda: _done(app) == 2)
            assert [e for e in app.events if e["kind"] == "done"][-1]["repr"] == "42"

    asyncio.run(scenario())
