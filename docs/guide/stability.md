# Stability

From version 1.0 ggrust follows [semantic versioning](https://semver.org): code that
works on 1.x keeps working on every later 1.y. This page says what that promise covers
and what it does not.

## What is stable

A change that breaks any of these needs a new major version.

- **Names.** Every name in `ggrust.__all__` (what `from ggrust import *` gives), plus
  `ggrust.display`, the classes in `ggrust.errors`, the datasets in `ggrust.data` and
  the functions in `ggrust.bistro`.
- **Import paths.** `ggrust`, `ggrust.errors`, `ggrust.data`, `ggrust.bistro` (and its
  lets_plot submodules `corr`, `im`, `joint`, `qq`, `residual`), `ggrust.plot.core`
  (`PlotSpec`, `LayerSpec`, `FeatureSpec`, `FeatureSpecArray`, `aes`, `layer`) and
  `ggrust.plot.subplots` (`SupPlotsSpec`).
- **Calls.** A call that works keeps working: parameter names and the order of
  positional parameters stay. New parameters come at the end or as keyword-only, with a
  default that keeps the old behavior. A parameter may come to accept more values.
- **Objects.** The public methods and properties of `PlotSpec`, `LayerSpec`,
  `SupPlotsSpec` and the other exported classes, and `+` composition. Return values
  keep working the way they are documented (a dict stays usable as a dict, a polars
  frame as a polars frame), though they may gain fields.
- **Errors.** The exception classes, what they subclass (`ValueError`, `TypeError`, ...)
  and their attributes (`path`, `column`, ...). An input that raises keeps raising the
  same class (or a subclass of it), unless the input starts to work.
- **Plot files.** A `.ggrs` file written by any 1.x opens in every later 1.y as the
  same plot. It is drawn by the ggrust that opens it, so pixels may differ (see
  below); `ggload` warns when the file was saved by another version.

## What may change in a minor release

- **Pixels.** The drawn output is not frozen: layout, default sizes, break positions,
  label formats and colors can change when that fixes a bug or brings ggrust closer to
  lets-plot or ggplot2. Every such change is listed in the changelog under *Changed*
  or *Fixed*. The known differences still open are in
  [deviations.md](https://github.com/datavil/ggrust/blob/main/deviations.md).
- **The spec dictionary.** `as_dict()` is for inspection and debugging, not a stable
  format. It follows lets_plot's layout where that is convenient, but its keys and
  shape can change. To save and reopen plots, use `.ggrs` files.
- **Output bytes.** SVG, HTML, PNG and PDF files are not byte-stable, and the embedded
  JavaScript runtime is private.
- **Messages.** The wording of errors and warnings. Catch the class, not the text.
- **Options that warn as unsupported.** They may start to work.
- **Other module paths.** Any module not listed above (for example `ggrust.plot.geom` or
  `ggrust.kernel_density`) and any name starting with an underscore. Import from
  `ggrust` instead.
- **The Rust crates.** `ggrust-core` and `ggrust-python` are internal; only the Python
  package is covered.

## Provisional features

Provisional features are complete and tested, but new. Their names and parameters may
still change in a minor release, with a note in the changelog.

- **Animation:** `animate`, `Animation`, `anim_save`, `last_animation`, `transition_*`,
  `enter_*`, `exit_*`, `shadow_*` and `ease_aes`.
- **The tooltips of `to_png_with_tooltips`:** the function, `PngWithTooltips` and its
  `png` and `scale` fields are stable; the shape of the `tooltips` dict is provisional.
  It is the payload the HTML output's runtime reads, so it changes when the runtime
  does. Pin the ggrust minor version if you read it.

### The tooltips payload (provisional)

All positions are layout pixels: the PNG's pixels divided by `scale`, origin at the
top left, y growing down. Target coordinates are rounded to 0.01 px.

- `layers`: one entry per layer and panel that shows tooltips, in drawing order (a
  `gggrid` lists the entries of every plot, placed in the whole figure). Empty when
  the plot shows none.
  - `panel`: `[x, y, width, height]` of the panel. Axis tooltips sit on its edges,
    anchored tooltips in its corners.
  - `layer`: the layer's index in its plot, as the user added it.
  - `lookup`: how targets answer the cursor. `"nearest"`: the closest target within
    its reach (points, outlines). `"hover"`: every target containing the cursor
    (tiles, boxes, polygons). `"hover_x"`: every target whose x range contains the
    cursor's x (bars, lines).
  - `targets`: by `kind`. `"points"`: `x`, `y`, `radius`. `"rects"`: `x`, `y`,
    `width`, `height`. `"vertices"`: `x`, `y` and `line` (which line each vertex
    belongs to). `"polygons"`: `rings`, one flat `[x0, y0, x1, y1, ...]` list per
    polygon. Each kind also has `rows`: the layer row of each target, an index into
    the text columns below.
  - `lines`: the general tooltip's lines, in order. Each is a text column:
    `values` (the distinct texts), `codes` (per layer row, an index into `values`,
    or -1 for no text) and `label` (the bold label before the text, or null).
  - `title`, `axis_x`, `axis_y`, `marker` (a CSS color per row): text columns, present
    only when the layer has them.
  - `side_tooltips`: boxplot statistics shown beside the cursor, present only when
    the layer has them: each has `text` (a text column), `at` (per row, the
    statistic's pixel along the value axis, or null) and `horizontal: true` when
    that axis is horizontal (left out otherwise).
  - `anchor`, `min_width`, `keys` (interactive legend keys per row) and `side` (the
    axis a side panel layer shares): present only when set.

## Deprecation

Before a stable name or parameter is removed, it keeps working for at least one minor
release and emits a `DeprecationWarning` that names the replacement. The removal itself
waits for the next major version.
