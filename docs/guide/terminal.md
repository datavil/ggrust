# Terminal workspace

The `ggrust` command opens a terminal workspace: a Python REPL on the left and a plot
pane on the right. Every plot you type at the prompt is drawn in the pane at the
pane's size, and drawn again when the pane is resized. The pane keeps a history of
pages (plots, data tables and help pages) that you page through with the arrow keys.

!!! warning "Experimental"

    The terminal workspace is experimental and has its own version (0.x, shown by
    `ggrust --version` and in the REPL banner). It is not covered by the
    [stability promise](stability.md#experimental-features): its commands, keys and
    socket protocol may change in any release.

## Requirements

- **macOS or Linux.** The workspace needs a POSIX terminal and Unix sockets; on
  Windows the `ggrust` command exits with a message.
- **A terminal with Kitty graphics**, such as [Ghostty](https://ghostty.org), Kitty or
  WezTerm. The pane draws plots as images with the Kitty graphics protocol. tmux is
  not supported.
- **Ghostty on macOS for the two-pane window.** `ggrust` opens a new Ghostty window
  through AppleScript. Elsewhere, run the pane and the REPL in two panes yourself
  (see below).

## Start it

In a project where ggrust is installed:

```bash
ggrust
```

or, with uv:

```bash
uv run ggrust
```

A Ghostty window opens with the REPL on the left and the pane on the right. The REPL
starts with `from ggrust import *` and `from ggrust.data import *` already run, so the
example datasets (`mpg`, `penguins`, `iris`, `economics`) are there:

```python
ggplot(mpg, aes("displ", "hwy", color="class")) + geom_point()
```

The plot shows in the pane, and the REPL says which page it went to.

Without Ghostty on macOS, start the pane alone in one terminal pane and a REPL in
another. Both must use the same socket, given by `GGRUST_VIEWER_SOCKET` (a path in a
directory of your own):

```bash
GGRUST_VIEWER_SOCKET=~/.ggrust-pane.sock ggrust pane
```

`ggrust pane` takes an optional style, `auto` (the default), `dark`, `light` or
`none`, see `style` below. `ggrust --help` lists the options.

## REPL commands

The workspace REPL has these names, also as methods of `pane` (type `pane` to list
them). They exist only in the workspace REPL; `from ggrust import *` does not add them.

| Command | What it does |
|---|---|
| `show(x)` | Show a plot, or a data frame (polars or pandas) as a table page. |
| `help(x)` | Show the help of a ggrust function or class as a page in the pane; other objects get Python's help. |
| `last()` | Return the plot on screen, to build on: `last() + theme_bw()`. |
| `save(filename, w=None, h=None)` | Save the plot on screen at the pane's size (or `w` x `h` pixels); the extension picks the format, as in `ggsave`. |
| `style(name)` | How plots with no flavor of their own look: `"dark"`, `"light"` or `"none"`. |
| `size(w, h)` | Draw plots at `w` x `h` pixels, fitted into the pane; `size()` fills the pane again. |
| `clear()` | Empty the pane's history. |

Plots that set no flavor get `flavor_high_contrast_dark()` (or the light one, when the
terminal background is light) and `flavor_transparent()`, so they sit on the
terminal's background. Their theme's own text colors give way to the flavor's, so
text a library colors near-black stays readable on a dark terminal; other colors
stay. `save` writes the plot as you made it, without that look.

`last()` brings back plots whose data is polars, numpy or plain Python. A plot that
holds anything else (pandas data, a function such as a `sec_axis` transform) stays in
the pane, but `last()` refuses it; keep such a plot in a variable instead.

## Pane keys

Click the pane (or move focus to it) first.

| Key | What it does |
|---|---|
| `←` `→` or `h` `l` | Previous and next page in the history. |
| `↑` `↓` or `k` `j` | Scroll a table or help page by a line. |
| `space` `b` (or Page Down, Page Up) | Scroll by a screen. |
| `g` `G` (or Home, End) | Jump to the top or the bottom. |
| `[` `]` | Scroll a table's columns left and right. |
| `o` | Open the plot on screen in the browser, as interactive HTML. |
| `q` | Quit the pane. |

## Security

The REPL and the pane talk over a Unix socket in a directory only you can open
(`$XDG_RUNTIME_DIR/ggrust` on Linux, else `ggrust-<uid>` in the temp directory, mode
0700). Before it connects, the REPL checks that the directory and the socket belong to
you and refuses with an `UnsafeSocketError` otherwise. Replies from the pane are read
with a restricted unpickler that only takes plots and plain values.
