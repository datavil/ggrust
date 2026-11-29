"""The ``ggrust`` console command: checks the platform, then runs the terminal workspace.

The workspace (``ggrust._viewer``) needs a POSIX terminal and Unix sockets, and imports
``fcntl``, ``termios`` and ``tty`` at the top. This entry point imports it only on
macOS and Linux, so on Windows ``ggrust`` exits with a message instead of a traceback.
Experimental, versioned on its own (``ggrust._viewer.TERMINAL_VERSION``); not part of
the public API.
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
    from ggrust import _viewer

    _viewer.main(arguments)
