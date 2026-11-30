"""The ``ggrust`` console entry point (``ggrust._workspace.cli``): platform check and version label.

Runs on every platform, unlike ``test_viewer.py``, so Windows CI checks the clean exit.
"""

from __future__ import annotations

import os
import sys

import pytest
from ggrust._workspace import cli as _cli


@pytest.mark.parametrize("by", ["os.name", "sys.platform"])
def test_windows_exits_with_a_message_before_importing_the_workspace(
    monkeypatch: pytest.MonkeyPatch, by: str
) -> None:
    import ggrust._workspace.classic as classic

    monkeypatch.delitem(sys.modules, "ggrust._workspace.classic.viewer", raising=False)
    monkeypatch.delattr(classic, "viewer", raising=False)  # so an import would show
    with monkeypatch.context() as platform:
        if by == "os.name":
            platform.setattr(os, "name", "nt")
        else:
            platform.setattr(sys, "platform", "win32")
        with pytest.raises(SystemExit) as raised:
            _cli.main([])
    assert raised.value.code == _cli._WINDOWS_MESSAGE
    assert "needs macOS or Linux" in str(raised.value.code)
    assert "ggrust._workspace.classic.viewer" not in sys.modules


@pytest.mark.skipif(sys.platform == "win32", reason="the workspace needs a POSIX terminal")
def test_version_and_help_name_the_experimental_terminal_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from ggrust._workspace.classic import viewer as _viewer

    _cli.main(["--version"])
    output = capsys.readouterr().out
    assert f"terminal workspace {_viewer.TERMINAL_VERSION} (experimental" in output
    _cli.main(["--help"])
    output = capsys.readouterr().out
    assert _viewer.TERMINAL_VERSION in output and "--version" in output
    assert _viewer.TERMINAL_VERSION.startswith("0.")


@pytest.mark.skipif(sys.platform == "win32", reason="the workspace needs a POSIX terminal")
def test_repl_banner_shows_the_terminal_version(monkeypatch: pytest.MonkeyPatch) -> None:
    from ggrust._workspace.classic import pane_repl as _pane_repl
    from ggrust._workspace.classic import viewer as _viewer

    monkeypatch.setenv("NO_COLOR", "1")
    assert f"workspace {_viewer.TERMINAL_VERSION} (experimental)" in _pane_repl.repl_banner()
