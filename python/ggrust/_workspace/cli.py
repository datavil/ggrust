"""The ``ggrust`` console command: checks the platform, then runs the terminal workspace.

``ggrust`` opens the workspace app (``ggrust._workspace``) in the current terminal;
it needs the ``workspace`` extra (Textual), and without it falls back to the classic
workspace after saying how to install the extra. ``ggrust --classic`` opens the
classic one (``ggrust._workspace.classic.viewer``: a Ghostty window split into a REPL and a pane).
``ggrust run script.py [--watch]`` opens the workspace app with the script run in
its console (again on every save with ``--watch``); it needs the extra.
Both need a POSIX terminal and import ``fcntl``, ``termios`` and ``tty`` at the top,
so this entry point imports them only on macOS and Linux: on Windows ``ggrust``
exits with a message instead of a traceback. Experimental, versioned on its own
(``ggrust._workspace.classic.viewer.TERMINAL_VERSION``); not part of the public API.
"""

from __future__ import annotations

import os
import sys

_WINDOWS_MESSAGE = (
    "ggrust: the terminal workspace needs macOS or Linux (a POSIX terminal with Kitty "
    "graphics, such as Ghostty); it does not run on Windows"
)


def main(arguments: list[str] | None = None) -> None:
    """Run the ``ggrust`` command, or exit with code 1 on Windows.

    Parameters
    ----------
    arguments : list of str or None, default=None
        The command-line arguments; ``sys.argv[1:]`` when None.

    Raises
    ------
    SystemExit
        On Windows (code 1, with a message), and whenever the command exits early.
    """
    if os.name == "nt" or sys.platform == "win32":
        sys.exit(_WINDOWS_MESSAGE)
    from ggrust._workspace.classic import viewer as _viewer

    arguments = sys.argv[1:] if arguments is None else arguments
    if arguments in ([], ["--demo"]):
        if not _has_textual():
            print(_NO_TEXTUAL, file=sys.stderr)
            _viewer.main([])
            return
        from ggrust._workspace.app import main as run_app

        run_app(arguments)
    elif arguments[:1] == ["run"]:
        if not _has_textual():
            sys.exit(_NO_TEXTUAL.split("\nOpening")[0])
        from ggrust._workspace.app import main as run_app
        from ggrust._workspace.errors import ScriptError

        try:
            run_app(arguments)
        except ScriptError as error:
            sys.exit(f"ggrust: {type(error).__name__}: {error}")
    elif arguments == ["--classic"]:
        _viewer.main([])
    elif arguments and arguments[0] in ("-h", "--help"):
        print(usage(_viewer.TERMINAL_VERSION))
    else:
        _viewer.main(arguments)


_NO_TEXTUAL = (
    "ggrust: the workspace app needs the 'workspace' extra (Textual); install it with\n"
    "    pip install 'ggrust[workspace]'    (or: uv add 'ggrust[workspace]')\n"
    "Opening the classic workspace instead (ggrust --classic)."
)


def _has_textual() -> bool:
    """Whether Textual (the ``workspace`` extra) is installed."""
    import importlib.util

    return importlib.util.find_spec("textual") is not None


def usage(version: str) -> str:
    """Return the ``ggrust --help`` text.

    Parameters
    ----------
    version : str
        The terminal workspace's version.

    Returns
    -------
    str
        The usage text.
    """
    return f"""\
ggrust terminal workspace {version} (experimental)

usage: ggrust [--demo | run SCRIPT [--watch] | --classic | pane [auto|dark|light|none]]
       ggrust --version | --help

  ggrust            open the workspace in this terminal: console left, Plots, Data
                    and Help tabs right (needs the 'workspace' extra and a terminal
                    with Kitty graphics, such as Ghostty, Kitty or WezTerm)
  ggrust --demo     the same, with a few example plots
  ggrust run script.py [--watch]
                    the same, with script.py run in the console; --watch runs it
                    again on every save (from any editor) and its new plots replace
                    the last run's
  ggrust --classic  the classic workspace: a Ghostty window with Python's REPL left
                    and a plot pane right (macOS)
  ggrust pane       run only the classic plot pane in this terminal; plots typed in a
                    REPL with the same GGRUST_VIEWER_SOCKET show in it. The style picks
                    how plots without a flavor of their own look (default: auto)."""
