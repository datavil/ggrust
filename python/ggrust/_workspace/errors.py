"""Errors the workspace app and its console commands raise.

Experimental, part of the terminal workspace; not in ``ggrust.errors`` (the stable
error classes) until the workspace leaves 0.x.
"""


class WorkspaceError(RuntimeError):
    """A workspace command cannot do what was asked.

    Raised in the console, for example by ``last()`` or ``save()`` when no plot of
    this console is on screen, or by ``input()``, which has no stdin to read. The
    message says what to do instead.
    """


class KernelStartError(RuntimeError):
    """The console's kernel (the worker process) failed to start several times in a row.

    The app stops restarting it and shows the kernel's last error output; press F5
    (restart kernel) to try again once the cause is fixed.
    """


class QuickPlotError(ValueError):
    """A quick plot of the Data tab cannot be drawn from the chosen columns.

    Shown in the console, for example when ``h`` (histogram) is pressed on a text
    column, or when the frame shown has no name in the console. The message says
    which key or column to use instead.
    """


class ScriptError(ValueError):
    """``ggrust run`` was given a script it cannot run (missing, a folder, not readable).

    The message names the path and what was expected (an existing ``.py`` file).
    """
