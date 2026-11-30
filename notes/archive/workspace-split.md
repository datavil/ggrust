# Splitting the terminal workspace into its own repo

Status: done, 2026-11-30. All four stages done; the workspace now lives in ggtui (github.com/datavil/ggtui). Follows [workspace-app.md](workspace-app.md)
(W0 to W3, workspace 0.4.0 on `prototype/terminal-graphics`).

## Goal

The terminal workspace (the Textual app, the classic Ghostty pane, the `ggrust`
command) becomes its own package in its own repo, working name **ggtui**. ggrust stays
a plotting library: no Textual, no terminal code, no console command.

## Why

- **Scope.** AGENTS.md defines ggrust as a plotting library. A full-screen app is a
  separate product with its own dependencies (Textual, tree-sitter) and release pace.
- **Stability.** ggrust's public API is frozen (`docs/guide/stability.md`). The app
  changes weekly and should not bump ggrust or live under its rules (golden images,
  lets-plot parity, deviations).
- **Agent cost.** Sessions on the app would not load ggrust's Rust build, goldens and
  rule set, and ggrust sessions would not carry about 10k lines of app code.

## Where things stand

Main has none of the terminal code (the merge was reverted in cfb280f). Everything is
on `prototype/terminal-graphics`, so the split never has to remove anything from a
released ggrust. The branch touches ggrust proper in three places:

| Piece | Lines | Ends up |
|---|---|---|
| `python/ggrust/_workspace/` (app, kernel, worker, hover, views, ...) | ~6.7k | ggtui |
| `_cli.py`, `_viewer.py`, `_pane_repl.py`, `_pane_pages.py`, `_terminal.py` (classic pane, `ggrust` command) | ~2k | ggtui (or dropped, see decisions) |
| `grid::png_with_tooltips` + `render_png_with_tooltips` binding | ~50 Rust | ggrust, made public |

What the workspace imports from ggrust today, besides public API (`ggsave`,
`PlotSpec`, `SupPlotsSpec`, `from ggrust import *`, `ggrust.data`):

- `ggrust._ggrust.render_png_with_tooltips` (private Rust binding)
- `ggrust._render._engine_input` (private: spec to engine input)
- `ggrust._viewer.styled`, `_title` (pane flavor, plot title)
- `ggrust._pane_repl._Completer`, `_call_at_end`, `_typed_keywords`, `_duration`, `dedent_block`
- `ggrust._pane_pages.help_text`, `text_lines`, `_format_value`, `_dtype_name`

All of those except the first two are terminal code that moves to ggtui anyway. So
**the one real boundary is "render a plot to a PNG plus its hover targets"**.

## Stages

Each stage is one session, one commit, tests green. Stages 1 and 2 are worth doing even
if the split itself is postponed.

### Stage 1: one package boundary (on the branch) [x]

- Move `_viewer`, `_pane_repl`, `_pane_pages`, `_terminal`, `_cli` under
  `python/ggrust/_workspace/` (classic pane as `_workspace/classic/`).
- Rewrite every workspace import so the only ggrust names it uses are public ones plus
  `render_png_with_tooltips` and `_engine_input`.
- Add a test that fails if `_workspace` imports any other private `ggrust._*` name
  (an AST scan of its imports), so the boundary stays put.
- Check `styled()` and `_without_text_colors` build only on public functions
  (`flavor_*`, `theme`). If they need a private helper, list it here before moving on.

Done when: `make check` is green and the boundary test passes.

**Result (2026-11-30):** done. Layout: `_workspace/cli.py` (the `ggrust` command,
`[project.scripts]` now `ggrust._workspace.cli:main`), `_workspace/pane_pages.py`
(text and table pages: shared by the app and the classic pane, imports neither, so it
sits at the top), and `_workspace/classic/` with `viewer.py`, `pane_repl.py` and
`terminal.py` (the Kitty escape, used only by the classic pane). `pane_repl` stays in
`classic/` although the app borrows `_Completer`, `_call_at_end`, `_typed_keywords`,
`_duration` and `dedent_block` from it, because it is the classic REPL and imports
the classic `viewer`. If decision 2 drops the classic pane, move those helpers out
first. The same goes for `styled` and `_title` in `classic/viewer.py`. Boundary test:
`tests/test_workspace_boundary.py` (AST scan, file:line:name on failure; it does not
see `importlib` or attribute access, and nothing in the workspace uses either).
`styled()` and `_without_text_colors` use only public API (`as_dict`, `props()`,
`PlotSpec.duplicate`, `SupPlotsSpec.duplicate`/`figures`/`with_figure`, `flavor_*`,
`+`), so no private helper is needed. `make check`: 4822 passed.

### Stage 2: one public function in ggrust (on main) [x]

- Add a ggrust-only public function returning the PNG and the hover targets from one
  build. Proposed: `ggrust.export.to_png_with_tooltips(plot, *, scale=..., dpi=...)`
  returning a small typed result (`png: bytes`, `tooltips: dict`), with NumPy
  docstring, typed errors, and a section in the docs.
- It takes a `PlotSpec` / `SupPlotsSpec`, so `_engine_input` stays private.
- Document the tooltips JSON shape as **provisional** (like animation in
  `stability.md`), since the JS runtime may change it.
- Public API snapshot re-blessed (an addition), CHANGELOG entry, `deviations.md`
  row if lets-plot has no equivalent (it has none: it is a ggrust-only export).
- Ships in a ggrust release, so ggtui can depend on `ggrust>=<that version>`.

Done when: released on PyPI with the new function, `cargo test` and pytest green.

### Stage 3: new repo [x]

- `datavil/ggtui`: pure Python package (`ggtui`), uv + ruff + ty + pytest, same naming
  and docstring rules as ggrust, its own short AGENTS.md (it does not inherit
  ggrust's parity and golden rules).
- Move `_workspace/` there with history (`git filter-repo --path ...` on a copy of the
  branch), rename imports to `ggtui`, switch to the stage-2 public function.
- Command: `ggtui` (and `ggtui run script.py [--watch]`).
- Plot pane hook: the pane takes any object that renders to PNG through a small
  renderer interface, with ggrust as the built-in renderer (hover only where the
  renderer gives targets). That leaves room for matplotlib and others later, since
  ggtui may become general purpose.
  Notes for later (2026-11-30, not decided, to think about after the split):
  - the hook replaces `_is_plot` in `worker.py` and `variables.py` with a table of
    "recognise this type, render to PNG at w x h px";
  - matplotlib through `savefig(format="png")` with the figure sized to the pane, plus
    a worker matplotlib backend so `plt.show()` lands in the pane; plotnine through
    `draw()` then the same; lets-plot through its PNG export (older versions need
    `cairosvg`);
  - other libraries get no hover and no ggrust flavor (a dark matplotlib style could
    stand in), and resize re-renders are slower;
  - the console's `from ggrust import *` owns `ggplot`, so others go by module
    (`import plotnine as p9`).
- Tests: `test_workspace_app.py`, the classic pane tests from `test_viewer.py`.
- **Hover parity test.** It runs `js/ggrust.js` in node today. ggtui pins a copy of
  that file with the ggrust version it came from; the test skips with a clear message
  when the installed ggrust is newer, so a JS change upstream is noticed, not missed.
- `memory/textual_workspace_traps.md` moves along.

Done when: `uv tool install ggtui` gives a working app against released ggrust,
checked by hand in Ghostty (plots, hover, typed features).

**Result (2026-11-30, in the ggtui repo, local only):** the repo was made with
`git filter-repo` from `prototype/terminal-graphics` (b7fc599), keeping the workspace
files with their history (`python/ggrust/_workspace/` renamed to `src/ggtui/`), its
three tests, the Textual traps memory and these two plans. Decisions by the user:
the classic pane is dropped (decision 2; its helpers the app used moved to
`completion.py`, `text.py` and `style.py`), and the inline Kitty `show()` goes to
neither package (decision 3). The worker renders through
`ggrust.to_png_with_tooltips` (scale 2.0, as before) with the pane size as
`+ ggsize(...)`; the boundary test now refuses every private `ggrust._*` name. The
hover parity test runs a pinned copy of `js/ggrust.js` (ggrust 1.1.0, 43e34ab) and
skips on a newer ggrust. Dense plots: above 200,000 data rows (all frames of the
plot, each counted once) the pane renders with `to_png` and shows no hover. The
renderer hook for other libraries is not part of this stage. Since then: ggrust 1.2.0
is on PyPI with `to_png_with_tooltips`, the repo is public at github.com/datavil/ggtui,
and ggtui 0.5.0 is on PyPI (trusted publishing from a `v*` tag). Not done: the hand
check in Ghostty.

### Stage 4: close out the ggrust side [x]

- Drop `prototype/terminal-graphics` once ggtui has its history (tag it first, e.g.
  `archive/terminal-graphics`, so nothing is lost).
- ggrust docs: `docs/guide/terminal.md` becomes a short pointer to ggtui.
- Archive `notes/plans/workspace-app.md` and this file in `notes/archive/`.
- Decide whether ggrust keeps any terminal helper (see decisions).

**Result (2026-11-30):** `prototype/terminal-graphics` was tagged
`archive/terminal-graphics` (b7fc599), the tag pushed, and the branch removed locally
and on GitHub. `docs/guide/terminal.md` never reached main, so there was no guide to
turn into a pointer. Both plans are archived here; ggtui keeps its own copies under
`notes/plans/`. ggrust keeps no terminal helper (decisions 2 and 3).

## Decisions for the user

1. **Name.** Decided 2026-11-30 by the user: `ggtui` for package, repo and command (free
   on PyPI and GitHub that day). It is mainly for ggrust but may grow into a
   general-purpose, RStudio-like terminal workspace.
2. **The classic pane** (`ggrust --classic`, the Ghostty AppleScript split): move it to
   ggtui, or drop it now that the app replaces it?
3. **Inline `show()` in a Kitty terminal** (`_terminal.py`): does ggrust itself want a
   way to print a plot inline in Ghostty/Kitty from a plain REPL? If yes it stays in
   ggrust as its own small public step (and is not part of this split); if no it goes to
   ggtui.
4. **Name of the public function** in stage 2 (proposed `to_png_with_tooltips`).
5. **Timing.** Split now, or after the hand check of W1 to W3 in Ghostty (proposed:
   after, so bugs found there are fixed in one place).

## Risks

- **Tooltips format drift.** The workspace's Python hover mirrors `js/ggrust.js`. Marking
  the JSON provisional and pinning the JS copy (stage 3) makes drift loud, not silent.
- **Two-repo changes.** A feature needing both a ggrust change and an app change
  becomes two releases. Stage 2 keeps the boundary to one function, so this should be
  rare.
- **Version skew.** ggtui pins `ggrust>=X,<X+1` (next minor) until the tooltips format is
  declared stable.
