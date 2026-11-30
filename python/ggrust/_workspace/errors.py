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
