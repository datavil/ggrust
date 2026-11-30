"""ggrust's own workspace app (W0 spike, experimental, not wired to the ``ggrust`` command).

A full-screen Textual app: a console (input box and output log) on the left and a
plot pane on the right. Code runs in a separate worker process (``worker``), which
renders every plot of a block with ggrust at the pane's pixel size. Launch it with
``python -m ggrust._workspace``; it needs the ``workspace`` extra (Textual and
textual-image). See ``notes/plans/workspace-app.md`` (W0 results).

This package does not touch the current workspace (``_viewer``, ``_pane_repl``).
"""
