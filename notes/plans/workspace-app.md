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
