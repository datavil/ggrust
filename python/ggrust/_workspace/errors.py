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
    """A script cannot be run, opened or saved.

    Raised by ``ggrust run`` for a script it cannot run (missing, a folder, not
    readable), and shown in the console when the Script editor cannot open a file
    (a folder, too large, not UTF-8) or save it (missing folder, no permission).
    The message names the path and what was expected.
    """


class PreviewError(ValueError):
    """A plot's half-block preview cannot be made from the PNG the kernel sent.

    Shown in the Plots tab of a terminal without Kitty graphics, for example for a
    damaged PNG or one in a format the preview does not read; ``browse()`` still
    opens the plot in the browser.
    """


class HoverError(ValueError):
    """The hover tooltips of a plot cannot be read from what the kernel sent.

    Shown once in the console when hovering a plot whose tooltips payload is
    malformed (a field missing or of the wrong type); the plot itself is fine, and
    ``browse()`` shows its tooltips in the browser.
    """
