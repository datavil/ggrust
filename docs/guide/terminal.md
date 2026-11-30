# Terminal workspace

The `ggrust` command opens a workspace in the terminal you run it in: a Python
console on the left, and Plots, Data, Help and Variables tabs on the right. Every
plot you type is drawn in the Plots tab at its size, and drawn again when the tab
changes size.

!!! warning "Experimental"

    The terminal workspace is experimental and has its own version (0.x, shown by
    `ggrust --version`). It is not covered by the
    [stability promise](stability.md#experimental-features): its commands, keys and
    protocol may change in any release.

## Requirements

- **macOS or Linux.** On Windows the `ggrust` command exits with a message.
- **The `workspace` extra**, which brings [Textual](https://textual.textualize.io)
  and tree-sitter (for syntax highlighting):

    ```bash
    pip install "ggrust[workspace]"
    ```

    or `uv add "ggrust[workspace]"`. Without it, `ggrust` says how to install it and
    opens the classic workspace (below) instead.
- **A terminal with Kitty graphics**, such as [Ghostty](https://ghostty.org), Kitty or
  WezTerm, to see plots. In other terminals the workspace runs, but the Plots tab
  says it cannot show images (`save` still works).

## Start it

In a project where ggrust is installed:

```bash
ggrust
```

`ggrust --demo` starts with a few example plots. The console starts with
`from ggrust import *` and `from ggrust.data import *` already run, so the example
datasets (`mpg`, `penguins`, `iris`, `economics`) are there:

```python
ggplot(mpg, aes("displ", "hwy", color="class")) + geom_point()
```

The plot shows in the Plots tab, and the console says `↳ plot 1`. Every plot of a
block is drawn, not only the last one.

### Run a script, again on every save

```bash
ggrust run analysis.py --watch
```

opens the workspace with `analysis.py` run in its console. With `--watch`, every
save (from any editor: vim, Zed, VS Code beside the workspace) runs it again, and its
new plots replace those of its last run; a run that fails keeps the last plots on
screen and shows the traceback with the script's line numbers. The script runs in
the console's namespace, so its names are in the Variables tab and the console can
work with them. Without `--watch`, the script runs once.

### Your session is kept

The input history and the plot list survive quitting: the next `ggrust` starts with
the last session's history (↑, Ctrl-R) and plots (F2/F3). Kept plots are drawn again
at the tab's size by the new kernel, and `last()` works on them once they are shown.
Up to 1,000 history entries and 50 plots (200 MB) are kept, the oldest dropped first,
in `~/Library/Application Support/ggrust/workspace` on macOS and
`~/.local/share/ggrust/workspace` on Linux (`$XDG_DATA_HOME`); set
`GGRUST_WORKSPACE_DATA` to use another folder. `clear()` deletes the kept plots too.
To redraw a plot, the workspace keeps a copy of it, data included (plots over 8 MB
keep only their image).

## The console

Type code in the editor at the bottom; the output log is above it. The editor
highlights Python and the bracket matching the one at the cursor.

| Key | What it does |
|---|---|
| Enter | Run the block when it is complete, as in Python's REPL; otherwise add a line, indented like the one before (one level more after a `:`). Inside an indented block, an empty line runs it. |
| Backspace | In a line's indentation, go back one level. |
| Tab | Complete: keyword arguments of the call being typed (`geom_point(si` gives `size=` and `size_unit=`), aesthetics in `aes()`, `geom_*()` and `stat_*()`, names (`geom_po`), the names you made in the console (`my_fr` gives `my_frame`, with its shape), and their methods when their type is a library's (`my_frame.fil` gives `filter(`). Each candidate shows its line of documentation. One candidate is inserted at once; several open a menu (↑ ↓ to pick, Tab or Enter to take, Esc to close). Tab in a line's indentation indents. |
| ↑ ↓ | On the first (last) line: the previous (next) block from the history; past the newest comes back what you were typing. |
| Ctrl-R | Search the history: type part of a block; Ctrl-R again for an older match, Enter to take it, Esc to cancel. |
| F1 | The help of the name under the cursor, in the Help tab. |
| Ctrl-C | Interrupt the running block; when nothing runs, copy the selection or empty the editor. |
| Ctrl-L | Empty the output log. |

A pasted block runs as one block, and a block that shares an indent (copied from
inside a function, say) has it removed first. Completion learns the console's names
after each block runs; it never waits for a running block.

## Console commands

The console has these names, also as methods of `pane` (type `pane` to list them).
They exist only in the workspace console; `from ggrust import *` does not add them.

| Command | What it does |
|---|---|
| `show(x)` | Show a data frame (polars or pandas) as a table in the Data tab, or a plot in the Plots tab. |
| `help(x)` | Show the help of a function or class, formatted, in the Help tab. |
| `last()` | Return the plot on screen, to build on: `last() + theme_bw()`. |
| `save(filename, w=None, h=None)` | Save the plot on screen at the tab's size (or `w` x `h` pixels); the extension picks the format, as in `ggsave`. |
| `style(name)` | How plots with no flavor of their own look: `"dark"`, `"light"` or `"none"`. |
| `clear()` | Empty the plot history. |

`input()` cannot read in the console (the kernel has no stdin) and raises
`WorkspaceError`.

## The tabs

**Plots** shows the plot on screen, with ◀ ▶ through the history, `save`, `zoom` and
the flavor button. Plots that set no flavor get `flavor_high_contrast_dark()` (or
the light one, when the terminal background is light) and `flavor_transparent()`, so
they sit on the terminal's background; their theme's own text colors give way to the
flavor's, so text a library colors near-black stays readable. `save` writes the plot
as you made it, without that look. The workspace keeps the images of the last 12
plots seen; older ones are drawn again when you go back to them.

**Data** shows `show(frame)` as a scrollable table: the frame's name, its row and
column count, and each column's type and null count in the header (in yellow when
it has nulls). Up to 10,000 rows are shown; a LazyFrame collects only those.

In the table, the cursor picks a column. Quick plots write their ggrust code into
the console and run it, so you see the grammar (and ↑ brings the code back to
edit):

| Key | Plot |
|---|---|
| h | A histogram of a numeric column: `ggplot(mpg, aes("hwy")) + geom_histogram()`. |
| d | A density of a numeric column. |
| b | A bar chart of a text, categorical, boolean or integer column (on its side with more than 8 levels). |
| s | A scatter: `s` on the x column, then `s` on the y column (Esc forgets x). |

Quick plots need a frame with a name in the console (`show(cars)`, not
`show(mpg.head())`), and say which key to press when a column does not suit the plot.

**Help** shows `help(x)` and F1: the signature, then the docstring with its
sections, parameters and examples set apart.

**Variables** lists the names you made in the console after every block: frames
with their shape, plots with their geoms, functions with their signature, and other
values with their type and a short value. Enter on a name opens it: a frame in the
Data tab, a plot in the Plots tab, the help of a function, class or module, and the
value of anything else (each runs its code in the console: `show(cars)`).

## Keys

| Key | What it does |
|---|---|
| F1 | Help on the name under the cursor. |
| F2 / F3 | Previous / next plot. |
| F4 | Zoom: the tabs take the whole screen (the plot is drawn again at that size); F4 again gives the console back. |
| F5 | Restart the kernel. |
| F6 | Next plot look: dark, light, none. |
| Ctrl-S | Save the plot on screen as `ggrust-plot-<n>.png` (runs `save(...)` in the console). |
| Ctrl-P | Command palette, with the same actions. |
| Ctrl-Q | Quit. |

## The kernel

Code runs in a separate process, the kernel, so a long or stuck computation never
freezes the workspace. The status line shows whether it is idle or busy, its memory
and the app's, and the last run time. Ctrl-C interrupts a running block with a
`KeyboardInterrupt`. F5 restarts the kernel: its names are gone, and plots made
before stay viewable; with the session kept (the default), the new kernel draws them
again at a new size and `last()` works on them. A kernel that dies (a crash, `os._exit`) is restarted on its own; one that
dies three times in a row while starting is left stopped, with its error output in
the console, until F5.

## Classic workspace

`ggrust --classic` opens the workspace of terminal workspace 0.1: a Ghostty window
(macOS, through AppleScript) with Python's own REPL on the left and a plot pane on
the right. It will be removed once the new workspace is accepted.

Without Ghostty on macOS, start the classic pane alone in one terminal pane and a
REPL in another. Both must use the same socket, given by `GGRUST_VIEWER_SOCKET` (a
path in a directory of your own):

```bash
GGRUST_VIEWER_SOCKET=~/.ggrust-pane.sock ggrust pane
```

`ggrust pane` takes an optional style, `auto` (the default), `dark`, `light` or
`none`. `ggrust --help` lists the options. tmux is not supported by the classic pane.

### REPL commands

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

### Pane keys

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

### Security

The REPL and the pane talk over a Unix socket in a directory only you can open
(`$XDG_RUNTIME_DIR/ggrust` on Linux, else `ggrust-<uid>` in the temp directory, mode
0700). Before it connects, the REPL checks that the directory and the socket belong to
you and refuses with an `UnsafeSocketError` otherwise. Replies from the pane are read
with a restricted unpickler that only takes plots and plain values.
