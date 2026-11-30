# Textual traps in the workspace app

**Broke (W1, 2026-11-30):** the app stored its own resize debounce in `self._resize_timer`.
Textual's `App` uses that private name for its own resize handling, so after the first
terminal resize the layout never followed again (pilot: screen 180x50, `#main` still
120x38). Nothing raised. **Rule:** no `_`-prefixed attributes on `App`/`Widget` subclasses
unless grepped against `textual/` first (`grep -rn "self\._name\b" .venv/.../textual`);
prefer a descriptive public name (`_plot_resize_timer` now).

**Broke:** F6 did nothing while the editor had focus: `TextArea` binds `f6` (select line).
App-level keys that must work everywhere need `priority=True`.

**Also:** `TextArea.history` is its undo history (`checkpoint()`): never name an attribute
`history` on a `TextArea` subclass. Textual dispatches `on_mount` (and other handlers) up
the MRO, so a subclass's `on_mount` does not replace the base one. Use pilot +
`app.save_screenshot()` and render the SVG with Chrome (Playwright `channel="chrome"`, drop
`@font-face`) to look at layouts headlessly.

**Also (W2):** `DOMNode.watch` is a Textual method (reactive watchers, `watch_<name>`
too): name a flag `script_watched`, not `watch`. Before adding any attribute to an
`App`/`Widget` subclass, grep `textual/` for `def <name>` as well as `self.<name>`.

**Also (W3):** Textual already enables SGR-Pixels mouse (1016) when the terminal
answers the in-band resize query (2048): `MouseMove.pointer_x/y` are then sub-cell
floats; do not parse mouse escapes yourself. Any "asked for, waiting" set (renders,
tooltips) must drop an entry when its answer comes, or a later identical request is
skipped forever (hover went dead after F6 cycled back to the first look). Textual's
`export_screenshot` sizes runs by code points, so Kitty placeholder cells (3 code
points, 1 cell) look stretched in the SVG: an export artifact, not a layout bug.
