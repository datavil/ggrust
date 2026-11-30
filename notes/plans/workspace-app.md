# Plan: ggrust's own workspace app (draft, awaiting approval)

Status: proposal, 2026-11-30. Replaces the current workspace (a Ghostty window
split by AppleScript into Python's REPL plus a separate pane process) with one
full-screen terminal app that ggrust owns end to end.

## Why

The current workspace is built from parts we do not control:

- Python's `_pyrepl` (a private API) patched at four points: prompt, dividers,
  dedent of pasted blocks, every plot of a block. Each Python release can break it.
- Two processes in two terminal splits glued by AppleScript: macOS and Ghostty only.
- The pane cannot see the REPL (no variables list, no "plot this column"), and the
  REPL cannot see the pane (no size, no click-through).

Others have shown how far a terminal app can go: whole Chromium browsers run in
Ghostty and Kitty through the Kitty graphics protocol (terminal-browser, awrit,
casty), and Jupyter has full notebook TUIs (euporie, jupyter-tui). An RStudio- or
Positron-like workspace is well within reach.

## What exists (survey)

| Project | What it is | What we take from it |
|---|---|---|
| Positron (Posit) | Desktop IDE: console, plots pane with history, variables, help; interpreter in its own process | The layout and the separate-process kernel (a crash or hang does not take the IDE down) |
| euporie | Jupyter notebook and console TUI (prompt_toolkit), Kitty/Sixel images | Proof that terminal graphics + a kernel work well; its console is the closest REPL prior art |
| jupyter-tui | Rust/ratatui notebook TUI, Kitty images in Ghostty | A Rust TUI is possible, but young |
| harlequin | SQL IDE in the terminal on Textual, million-row result table | Textual handles an IDE-sized app and big tables |
| textual-image | Kitty TGP / Sixel image widget for Textual | The image layer, if it holds up in the spike |
| plotui, ratatui-image | Kitty plot / image widgets for ratatui and Textual | Alternatives for the image layer |
| terminal-browser, awrit, casty | Chromium in the terminal via Kitty graphics + mouse forwarding | Pixel mouse input in the terminal works, so hover tooltips on plots are feasible |
| kittyplot, matplotlib-backend-kitty, kitcat | Inline plots in Kitty | Static images only: the gap we can fill |

## Proposal

One command, `ggrust`, opens a full-screen app in the **current** terminal (any
terminal with the Kitty graphics protocol: Ghostty, Kitty, WezTerm; over SSH too).
No AppleScript, no second window.

```
┌ console ─────────────────────────┬ Plots │ Data │ Help │ Variables ┐
│ ❯ ggplot(mpg, aes(...)) + ...    │                                  │
│   ↳ plot 3                       │        (plot, re-rendered at     │
│ ── 3 ✓ ──────────── 0.12s ─      │         the pane's pixel size)   │
│ ❯ █                              │  ◀ 3/5 ▶   [save] [zoom]         │
└ kernel: idle · 412 MB ───────────┴──────────────────────────────────┘
```

### Architecture

- **UI: Textual (Python).** Mature, async, has a code editor widget (TextArea with
  tree-sitter Python highlighting), DataTable, tabs, and a headless test pilot,
  so agents can test the UI in `pytest` without a terminal. Optional extra:
  `pip install ggrust[workspace]`, so the library itself gains no dependency.
- **Kernel: our own small worker process** (stdlib only), not Jupyter. The UI
  starts it, sends code, gets back stdout/stderr, values' reprs, and plots.
  Ctrl-C sends SIGINT to the worker; a crash or `os._exit` restarts the worker
  while the UI stays up. Reuses today's socket protocol and safe unpickler.
- **Plots: rendered in the worker by ggrust at the pane's pixel size**, sent as
  PNG bytes. On resize the UI asks the worker to re-render (sharp, never scaled).
- **One compile path for code**: we parse each block with `ast` ourselves, so
  "every plot of a block reaches the pane", dedent of pasted blocks and timing
  are plain code, not patches on `_pyrepl`.

### Ideas, by value

Must (MVP):

1. Console with a real editor: multi-line input, syntax highlighting,
   auto-indent, bracket matching, history (Up, Ctrl-R search), paste as a block.
2. Keyword completion popup for `geom_*`, `aes`, `theme` (today's completer),
   with the parameter's docstring line beside it.
3. Plots tab: history ◀ ▶, re-render on resize, `zoom` (pane takes the whole
   screen), save, dark/light flavor (today's `styled`, text recolor included).
4. Help tab: today's help pages, plus F1 on the word under the cursor.
5. Data tab: `show(frame)` as a scrollable table (polars), column types and
   null counts in the header.
6. Kernel safety: Ctrl-C interrupts, "restart kernel" command, status bar with
   busy/idle, memory and last run time.

Should:

7. Variables tab (RStudio's Environment): frames with shape, plots, other
   names; Enter opens a frame in Data or a plot in Plots.
8. Quick plots from the Data tab: select a column, press `h` for a histogram,
   `s` for a scatter against another column. ggrust code for it is pasted into
   the console, so the user learns the grammar.
9. `ggrust run script.py --watch`: re-runs a script on save and refreshes the
   plot. Works with any editor (vim, Zed, VS Code) beside the app.
10. Session persistence: input history and the plot list survive a restart.

Could (later, each its own step):

11. **Hover tooltips on plots**: the Kitty pixel mouse mode gives the cursor's
    pixel position; the Rust core already builds the interaction index for HTML
    tooltips; the UI shows the tooltip in a small overlay. No browser needed.
12. Side-by-side compare of two plots from the history.
13. Script tab: open a `.py` file and send the line or selection to the console
    (Ctrl-Enter), like RStudio.
14. Fallback for terminals without Kitty graphics: half-block preview and
    "open in browser" (the existing HTML output).

Not worth it (proposed): embedding a browser (awrit-style) to show our HTML
output; a Jupyter kernel dependency; a Rust/ratatui UI (more work for the same
result, and embedding Python in a Rust UI couples a user hang to the UI).

## Phases (one session each)

- **W0 spike** (go/no-go): Textual app with an input box, a worker process and a
  plot shown through textual-image in Ghostty. Check placement, resize, scroll,
  redraw speed, tmux behaviour. If textual-image does not hold up, write our own
  Textual widget on today's Kitty code in `_viewer.py`.
- **W1 MVP**: ideas 1-6. `ggrust` opens the new app; the old split stays behind
  `ggrust --classic` until W1 is accepted, then is removed.
- **W2**: ideas 7-10.
- **W3+**: ideas 11-14 on request.

Each phase: Textual pilot tests, render and inspect, bug-hunter pass, docs in
`docs/guide/terminal.md`, workspace version bump (`TERMINAL_VERSION`).

## Decisions needed

1. Textual (Python UI) vs ratatui (Rust UI). Proposed: Textual.
2. Own worker kernel vs Jupyter kernel. Proposed: own.
3. Replace the Ghostty split, or keep both. Proposed: replace after W1.
4. `ggrust[workspace]` optional extra for Textual. Proposed: yes.

## W0 results (spike, 2026-11-30)

Code: `python/ggrust/_workspace/` (`python -m ggrust._workspace [--demo]`), kept apart
from the `ggrust` command, `_viewer.py` and `_pane_repl.py`. Extra: `ggrust[workspace]`
(textual, textual-image; also in the dev group so the pilot tests run in `make check`).
Tests: `tests/test_workspace_app.py` (Textual pilot, about 2 s).

What it is: console (output log + code box, Enter runs a complete block) on the left,
plot pane on the right, status bar with worker state, memory and timings. A stdlib
worker (`worker.py`) runs code in its own namespace over a socketpair (JSON header +
raw PNG payload, no pickle), renders every plot of a top-level expression at the
pane's pixel size, and re-renders on resize (0.12 s debounce). Two image layers,
switchable with a button: textual-image, and our own `KittyImage` (`kitty_image.py`).

### Numbers

Headless (pilot) and in our own pty (Kitty traffic counted from the byte stream):

| What | textual-image | own `KittyImage` |
|---|---|---|
| Work per shown plot after ggrust's PNG | PIL decode + resize + PNG re-encode: 40-50 ms | base64 only: 0.2 ms |
| ggrust render, 1280x1536 / 2400x2600 px | 12 ms / 29 ms | same |
| Images sent for a 4-step resize burst | 4 (stretched copies, then the sharp one) | 1 (the sharp re-render) |
| Image re-sent while typing / scrolling the log | no | no |
| How it writes to the terminal | `sys.__stdout__` directly, past Textual's writer thread (can interleave) | Textual's driver (ordered with screen updates) |
| Image deleted on quit | yes (after a fix: deleting on unmount was too late) | yes |

- Interrupt: Ctrl-C stops `time.sleep(30)` in under 2 s (pilot test). SIGINT only
  interrupts user code; an interrupt while idle is ignored (see bugs below).
- Recovery: `os._exit(1)` in the worker: the app logs it, starts a new worker, next
  block runs (pilot test). Plots of the dead worker stay viewable but cannot be
  re-rendered at a new size (the spec lived in the worker).
- Memory (ps RSS): at start app 100 MB, worker 70 MB; after 8 plots app 115 MB,
  worker 100 MB. The app keeps every PNG (50-110 KB each at 980x1080 px).
- ggrust PNGs are larger than PIL's `compress_level=2` re-encode (127 KB vs about
  75 KB); irrelevant locally, a point for SSH later.

### Ghostty

Seen (Ghostty, macOS retina, textual-image layer, `--demo`): the plot is placed
exactly in the pane, sharp, rendered at the pane's device pixels (1472x1428 px,
cell size from the probe was right); render 17 ms; 4 demo plots in 0.14 s; app
122 MB, worker 107 MB after the demo. Syntax-highlighted echo of the block and the
log look right.

Clicked through (full-screen control):
- Plot switching (◀ ▶, plots 4 to 1 and back) with both layers: the new plot is in
  place within 0.5 s, no flicker or stale image seen in the screenshots.
- Resize (window to full screen, pane 1472x1428 to 1472x1666 px): the plot came back
  sharp at the new size, re-render 16 ms, done well within 1.5 s (the debounce is
  0.12 s); zoomed crop shows crisp text and points, no stretching left behind.
- Layer switch to our `KittyImage` in Ghostty: same placement and sharpness, plots
  re-rendered at the new size on switch (15 ms), display 0-1 ms.
- Memory after these clicks: app 161 MB, worker 126-130 MB (the app keeps every PNG).

PENDING (user, needs typing): Ctrl-C of `time.sleep`, `os._exit(1)`, leftovers after
Ctrl-Q. All three are covered by the pilot tests and the pty check headless.
tmux: not installed here, not tested.

### Bugs found by the bug-hunter (fixed in the spike)

1. SIGINT while the worker was idle in `receive` lost bytes of a message: the next
   read parsed garbage lengths and the worker died (25/125 randomized runs). Now a
   SIGINT handler raises only while user code runs, and the app sends SIGINT only
   when busy. Same fix stops a second `done` for one request.
2. A killed app (window closed) left a busy worker orphaned at 100% CPU (own session,
   no SIGHUP). Now a worker thread exits when its parent changes.
3. `print('a', 'b')` came out as three log lines: streams now send complete lines.
4. The shown value was stale (`5` then `print()` showed `5`); now as in the REPL.
5. A plot that failed to render stayed in the worker's list; now dropped.

Left for W1: no restart backoff if the worker dies on start; a render error answered
with `done` can clear `busy` early; odd pixel sizes come back 1 px larger (scale 2);
an indented last line needs an extra Enter (design question for the real editor).

### Verdict

Go. Textual + our own worker works: pilot tests can
drive the whole loop (type, run, plot arrives, resize re-renders, interrupt,
restart), so W1 can be tested by agents. Recommended image layer for W1: our own
`KittyImage` (send ggrust's PNG as is, placeholders through Textual's driver), not
textual-image: it re-encodes every image (slower than rendering it), sends stretched
intermediates on resize and writes past Textual's output. W1 needs from
textual-image only its terminal probe (cell size, Kitty support), which is small
enough to own as well. W1 should also keep recent images in the terminal (by id)
so switching plots re-places instead of re-sending.

## W1 results (MVP, 2026-11-30)

`ggrust` now opens the workspace app in the current terminal; `ggrust --classic`
keeps the Ghostty split until the user accepts W1. Without textual, `ggrust` says how
to install `ggrust[workspace]` and falls back to classic. `TERMINAL_VERSION` is 0.2.0.

### What was built (ideas 1-6)

1. Console editor (`editor.py`): tree-sitter highlighting, auto-indent, dedent on
   Backspace, Enter runs a complete block (`codeop` in exec mode, an open compound
   statement waits for a blank line), history on Up/Down and Ctrl-R, pasted blocks
   run as one with their shared indent removed.
2. Completion (`completion.py`): keyword arguments of the open call first, then
   names, each with its docstring line; aesthetics inside `aes(`, `geom_*(`,
   `stat_*(`. Nothing inside strings, comments or right after `=`. Runs in the app,
   over ggrust's own names (names made in the kernel are not seen; W2).
3. Plots tab: history (F2/F3), re-render on resize (debounced), zoom (F4), save
   (Ctrl-S, unique names), dark/light/none flavor (F6), only the last 12 PNGs kept
   in memory (older ones re-render on demand), the last 8 kept in the terminal by
   id so switching plots re-places instead of re-sending.
4. Help tab: `help(x)` and F1 on the word under the cursor (or the open call).
5. Data tab: `show(frame)` as a `DataTable`, header with type and null count,
   first 10,000 rows (polars, LazyFrame or pandas).
6. Kernel safety: Ctrl-C interrupts (SIGINT only while busy), F5 restarts, the
   app gives up after 3 failed starts and shows the worker's stderr; status bar
   with busy/idle, memory, last run and render time.

Decisions taken: our own `KittyImage` and terminal probe (textual-image dropped),
`tree-sitter` + `tree-sitter-python` added to the extra for highlighting.

### Numbers (Ghostty, demo block)

Kernel 99 MB, app 101 MB, render 10-11 ms per plot at pane size.

### Bugs found by the bug-hunters (fixed, with tests)

UI: Enter on indented continuations, completion inside comments and multi-line
strings, mid-word accept, keywords offered after `=`, non-ASCII names, Ctrl-C in the
search box, `#` inside a string breaking auto-indent, F1 right after `(`, double
Ctrl-S reusing a name, the menu not refreshing on Backspace. Kernel: a raising
`__doc__` killed the kernel on F1, an unguarded message callback, an interrupt lost
before exec, a sent plot dropped on interrupt. Found while checking: RichLog's
default `min_width=78` cropped narrow logs (now 20, rules expand).

### Known gaps (W2 or later)

Ghostty's OSC 11 `rgba:` reply falls back to dark; completion does not see kernel
names; continuation lines of the echo wrap to column 0.

## W2 results (2026-11-30)

`TERMINAL_VERSION` is 0.3.0. New modules: `variables.py` (describe the kernel's
names), `quick_plots.py` (code of a quick plot), `session.py` (what survives a
restart).

### What was built (ideas 7-10)

7. Variables tab: after every block (and after `ready`) the kernel sends
   `variables`: the names the user made or rebound (not those of the star imports,
   unless rebound), at most 500, each with kind (frame, plot, module, function,
   class, value), type and a bounded summary (shape, geoms, signature, `reprlib`).
   Enter: a frame runs `show(name)`, a plot already in the history is switched to
   (else `show(name)`), code objects run `help(name)`, values run `name`.
8. Quick plots: the Data table's cursor picks a column; `h` histogram, `d` density,
   `b` bar (flipped above 8 levels), `s` on x then `s` on y for a scatter. The code
   (`ggplot(mpg, aes("hwy")) + geom_histogram()`) is added to the history and run
   in the console. Type checks raise `QuickPlotError` with the key to use instead;
   frames without a name in the console are refused (the kernel now says the
   frame's variable name in `table`).
9. `ggrust run script.py [--watch]` opens the **full app** (decided: the console
   shows errors and the Variables tab the script's names; a plots-only view would
   be a second layout for little gain). The script runs in the console's namespace
   with its own file name (tracebacks show its lines, its folder is importable).
   `--watch` polls the file (0.25 s, a save must settle over two looks); a save
   while a run is queued updates that run's code; the first new plot of a run
   replaces the plots of the script's earlier runs, so a failing save keeps the
   last plots. Bad arguments raise `ScriptError` (`ggrust: ScriptError: ...`).
10. Session persistence (`SessionStore`, per-user data folder, mode 0700,
    `GGRUST_WORKSPACE_DATA` overrides): history (1,000 blocks, each at most 20,000
    characters) and plots (50, 200 MB: the PNG plus the plot pickled by the kernel,
    when under 8 MB). Writes are atomic renames; unreadable or odd index entries
    are skipped (bare file names only); unreferenced files go after a day. Kept
    plots come back as generation 0; when shown, the kernel `adopt`s the pickle
    and re-renders at the pane's size, after which `last()` works. The same path
    re-renders plots of a kernel stopped by F5 (W1 could not). PNGs larger than
    the pane are shrunk to fit while the re-render is on its way.

### W1 gaps closed

- Completion sees kernel names: `kernel_namespace` turns `variables` into stand-ins
  (`KernelName`) whose doc line is the summary; their attributes come from their
  type when the app has the type's module loaded (`mpg.fil` gives `filter(`, with
  `self` dropped from keywords); modules the app has loaded are themselves. F1 on a
  kernel name asks the kernel.
- OSC 11 replies in `rgba:R/G/B/A` form are parsed too. Checked in Ghostty (dark
  theme): it replied `rgb:2929/2a2a/3030`, read as dark, so the W1 report may have
  come from another setup; a light Ghostty theme is still to be checked by the user.
- The echo is a two-column grid, so wrapped lines stay under the code.

### Bugs found by the bug-hunters (fixed, with tests)

Kernel and session: one object `describe` could not handle (a class with
`__module__ = None`, a raising `__signature__`) dropped every name for the rest of
the session (now each name is described on its own and `describe` never raises); a
junk `plots/index.json` field (`"png": 5`, `"spec": "index.json"`) crashed the app
at start (every field is checked now); Ctrl-C or F5 lost a queued `--watch` re-run
(the script runs again on the next look); `reprlib` sorted whole sets after every
block (1 s for 3M strings; sets now show their size), and slow custom reprs ran
again each block (library and user objects bound to the same name reuse their
description); tracebacks of a script hid the frames of modules beside it (kept now,
installed packages still hidden); the kernel kept every replaced `--watch` plot
(freed when the new run's first plot comes); a data folder owned by another user
is refused (its pickles would be loaded).
UI: Enter on a polars Series in Variables failed (`show` takes a Series now); a
classmethod of a kernel name lost its `(`; a kernel value of a type the app lacks
offered the stand-in's own members; a user function named `geom_*` got aesthetic
keywords; a frame named `aes` (or `ggplot`, the geom, `coord_flip`) wrote broken
quick-plot code (refused, with a hint to rebind).

### Known gaps (later, or on request)

- The Data tab keeps the frame it showed; if its name is rebound, a quick plot uses
  the new object (the column check was on the old one). Aliases (`m = mpg;
  show(m)`) show the first name bound to the frame.
- `--watch` re-runs in the console's namespace: names of deleted lines stay, and
  edited helper modules stay imported (as with `%run -i`).
- Plots restored from an earlier session are not replaced by a watched script's
  new run.
- Typed checks in Ghostty are the user's (Ghostty is click-only for agents).
