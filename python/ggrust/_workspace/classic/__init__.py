"""The classic terminal workspace: a Ghostty window split into a REPL and a plot pane.

Opened by ``ggrust --classic`` (macOS). Modules: ``viewer`` (the plot pane process,
its socket and the Ghostty split), ``pane_repl`` (the REPL side: ``show``, ``help``,
completion), ``terminal`` (Kitty graphics escapes). The workspace app borrows a few
helpers from ``pane_repl`` (completion, ``dedent_block``) and ``viewer`` (``styled``,
``_title``). The page formatter both workspaces share is ``ggrust._workspace.pane_pages``.
Experimental; not part of the public API.
"""
