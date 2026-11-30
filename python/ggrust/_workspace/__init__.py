"""ggrust's own workspace app, opened by the ``ggrust`` command (experimental).

A full-screen Textual app in the current terminal: a console (output log and code
editor) on the left, Plots, Data and Help tabs on the right, and a status line.
Code runs in a separate kernel process (``worker``), which renders every plot of a
block with ggrust at the Plots tab's pixel size. Needs the ``workspace`` extra
(Textual, tree-sitter for highlighting) and a terminal with Kitty graphics.

Modules: ``app`` (the app), ``editor`` (the code editor), ``completion``
(completion and help lookups), ``views`` (the tabs), ``kitty_image`` (the image
widget), ``terminal`` (terminal probe and cell size), ``kernel`` (the app's side
of the kernel), ``worker`` (the kernel), ``protocol`` (message framing),
``errors``, ``cli`` (the ``ggrust`` command), ``pane_pages`` (text and table
pages, shared with the classic pane) and ``classic`` (the classic Ghostty pane).
See ``notes/plans/workspace-app.md`` and ``docs/guide/terminal.md``. Versioned with
the terminal workspace (``TERMINAL_VERSION`` in ``ggrust._workspace.classic.viewer``).
"""
