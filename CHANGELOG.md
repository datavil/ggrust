# Changelog

All notable changes to ggrust. Each version is also a [GitHub Release](https://github.com/datavil/ggrust/releases).

## [Unreleased]

### Added (experimental)

- Terminal workspace 0.4.0: hover over a plot shows its tooltips, the same text and rules as the HTML output (`layer_tooltips()`, marker colors, axis values, `tooltips="none"`), pixel-precise in terminals that report the mouse in pixels, in a few milliseconds even on 100,000 points. F7 compares two plots side by side (one pinned on the left, the history on the right, both drawn at half width). `edit("analysis.py")` opens a script editor above the console: Ctrl-Enter (F9) runs the selection or the statement under the cursor, Ctrl-S saves, with guards for unsaved changes. Terminals without Kitty graphics get a half-block color preview of the plot, and `browse()` (or `browser` under the plot) opens the plot on screen in the web browser. A kept plot of the last session is drawn again as soon as the kernel is ready. A quieter look, as the classic pane: the terminal's own colors and background, thin dim frames with titles (`plot 3/5 · <title>`, `console`, `data`), the console's output in one area without rules or prompt glyphs and the input in its own frame below it, the plot's actions as clickable words in its frame, plain tab names and a dim footer.
- Terminal workspace 0.3.0: a Variables tab lists the console's names (frames with their shape, plots, functions, values) after every block; Enter opens a frame in the Data tab, a plot in the Plots tab, or the help of a function. In the Data tab, `h`, `d`, `b` and `s` (twice, on x then y) on a column write the ggrust code for a histogram, density, bar chart or scatter into the console and run it. `ggrust run script.py --watch` runs a script in the workspace and again on every save, its new plots replacing the last run's. The input history and the plot list survive a restart, kept in a per-user data folder (bounded: 1,000 entries, 50 plots), and kept plots are drawn again at the tab's size. Completion offers the names made in the console and their methods. The echo of a long line wraps under the code and background color replies in `rgba:` form are read.
- Terminal workspace 0.2.0: `ggrust` opens ggrust's own workspace app in the current terminal (no second window, no AppleScript): a console with a code editor (Python highlighting, auto-indent, bracket matching, history with Ctrl-R search, Tab completion of keyword arguments, aesthetics and names with their documentation line, F1 help) on the left, and Plots, Data and Help tabs on the right. Code runs in a separate kernel process: Ctrl-C interrupts, F5 restarts, a crashed kernel restarts on its own, and the status line shows busy/idle, memory and the last run time. Plots render at the tab's pixel size and again on resize; the Plots tab has history, zoom (F4), save (Ctrl-S) and the dark/light/none look (F6). `show(frame)` fills the Data tab with column types and null counts. Needs the new `workspace` extra (`pip install "ggrust[workspace]"`: Textual and tree-sitter) and a terminal with Kitty graphics; without the extra, `ggrust` says how to install it and opens the classic workspace, which stays available as `ggrust --classic` for now.
- Terminal workspace 0.1.0: the `ggrust` command opens a Ghostty window with a Python REPL on the left and a plot pane on the right (macOS); `ggrust pane` runs only the pane, on macOS or Linux in any terminal with Kitty graphics. Plots typed at the prompt draw in the pane at its size, and the pane keeps a history of plots, data tables and help pages. The REPL has `show`, `help`, `last`, `save`, `style`, `size` and `clear`. Experimental and versioned on its own (`ggrust --version`), outside the stability promise: commands, keys and the socket protocol may change in any release. On Windows `ggrust` exits with a message. See the [terminal workspace guide](docs/guide/terminal.md).

## [1.1.0] - 2026-11-24

### Added

- `plot.svg`, `plot.png` and `plot.html` properties on plots and `gggrid` figures. Ending a notebook cell with one shows that plot as a static SVG, a PNG, or interactive HTML, without changing the session's `display()` mode. Each is also the rendered `str` (SVG text, HTML page) or `bytes` (PNG), so it can be written to a file as is.
- `theme_ggplot2()`, a complete theme with ggplot2's default look: the grey theme with ggplot2's text sizes and colors and its ticks (11 pt titles, 8.8 pt grey30 axis labels, grey20 ticks), and ggplot2's hue palette (`scales::hue_pal()`) on discrete color and fill scales that do not pick a palette themselves, instead of lets-plot's Set1. Continuous, manual and named palettes and geom defaults are unchanged; a `flavor_*()` afterwards mixes the greys from its own ink and paper. ggrust-only.
- Grid slices: `grid[:] += feature` adds a layer, scale, labels or theme to every plot of a `gggrid`, and `grid[0, :]`, `grid[:, 1]`, `grid[1:3]` or `grid[::2]` to a row, a column or a range of cells. The slice returns a `GridCells` view (read-only, with `len()` and iteration); nested grids get the feature on every plot inside them, empty cells stay empty, and a `design=` area spanning several selected cells gets it once. Figure-level features go to each plot: `grid[:] += theme(...)` themes every plot, while `grid + theme(...)` still themes the figure. Changes the grid in place, like `grid[i] += feature`. ggrust-only.
- `flavor_transparent()` makes the theme's white backgrounds transparent (plot, panel, legend, legend key, strips) for plots on slides, web pages or dark notebooks. Backgrounds the theme colors on purpose, such as `theme_grey()`'s grey panel, stay, and so do borders, text and data. It stays through a later `theme_*()` and combines with the color flavors (`flavor_darcula() + flavor_transparent()`). ggrust-only.
- `ggsave(bg=)` sets the background color of a saved file: `bg="transparent"` gives the same picture as `flavor_transparent()`, and a color such as `"white"` replaces the same backgrounds. Unlike ggplot2's `bg`, which paints under the theme's plot background, it shows with every theme. Not for `.ggrs`.

### Fixed

- The themes guide named `theme_grey` as the default theme; it is `theme_minimal2`, as in lets-plot.
- `gggrid()` rejects an entry that is not a plot, a grid or None with `UnsupportedValueError` (a `TypeError`) when the grid is built. A nested list was accepted and failed only when drawn, with `AttributeError: 'list' object has no attribute 'as_dict'`; the error now says to wrap it in `gggrid([...])` to nest a grid, or to flatten it and set `ncol=` for rows.

## [1.0.0] - 2026-11-17

### Breaking

Signature clean-up before 1.0. Every affected argument still works by name; only passing it by position changes.

- `oob` and `rescaler` on `scale_color_*` / `scale_fill_*` (`gradient`, `gradient2`, `gradientn`, `viridis`, `continuous`, `brewer`, `grey`, `distiller`) are keyword-only and come after lets_plot's parameters. They sat before `na_value`, `guide` and `trans`, so a lets_plot call passing those by position bound the wrong parameter; positional parameters now match lets_plot on every shared function.
- ggrust-only parameters on lets_plot functions are keyword-only: `coord_cartesian(expand=)`, `coord_fixed(expand=)`, `element_line(arrow=, extent=)`, `ggtb(layers=)`, `position_dodge(preserve=)`, `position_stack(reverse=)`, `position_fill(reverse=)`.
- ggrust-only functions take only their main arguments by position: `animate(plot)`, `annotate(geom, x, y)`, `annotation_logticks(base, sides)`, `as_labeller(x, default)`, `coord_trans(x, y)`, `inset_element(plot, left, bottom, right, top)`, `position_dodge2(width)`, `shadow_wake(wake_length)`, `shadow_mark(past, future)`, `stat_pvalue_manual(data)`, `transition_manual(frames)`, `transition_states(states)`, `transition_time(time)`, `transition_reveal(along)`. Everything after is keyword-only.

### Added

- `ggload` warns when a `.ggrs` file was saved by another ggrust version (the plot is drawn by the current one, so it may look slightly different).

- Package metadata: `Development Status :: 5 - Production/Stable` and `Typing :: Typed` classifiers.
- A stability policy ([docs](https://ggrust.datavil.org/guide/stability/)): what 1.0 freezes (names, signatures, error classes, public import paths, plot files), what may still change in a minor release (pixels, ggrust-only spec keys, other module paths, the Rust crates), and that animation is provisional.

### Changed

- A plot-level mapping that a layer does not read no longer warns (`ggplot(aes(x, y, label=...)) + geom_point() + geom_text()`); only a layer's own `aes()` warns, as in ggplot2.

### Fixed

- Wheels and the sdist ship the license texts of the bundled Liberation fonts (OFL 1.1) and of every statically linked Rust crate (`licenses/rust-dependencies.txt`, generated by `make licenses`). The documentation datasets are credited in `THIRD_PARTY_NOTICES.md`. The non-commercial (CC BY-NC-SA) Bitcoin and pulsar data are gone: the price trend gallery example plots the public-domain WTI oil price, and the pulsar ridges are simulated.
- Stat layers (`geom_boxplot`, `geom_violin`, `geom_bar`, `stat_summary`, ...) dodge and stack their groups in level order for a polars Enum, an ordered pandas categorical or `as_discrete(order=)`, as lets-plot does. They used first appearance, so `position_jitterdodge` points could land on the wrong box. Plain string columns keep first appearance.
- `coord_3d` keeps its axis titles and tick labels inside the plot: the box shrinks on the sides where they would stick out. Titles longer than about six characters were cut off at the left edge.
- `geom_bracket` and `geom_bracket_dodge` honour `label_format` and `na_text`, as lets-plot does (`label_format="p = {.3f}"`, `na_text="n.s."`). Both were in the signature and documented, but warned "not supported" and were ignored.
- `stat_pvalue_manual` no longer names the y axis `y`: its `y.position` only places the brackets, so the plotted data names the axes, as in ggpubr. A plot whose only layer is `stat_pvalue_manual` takes its axis titles from the plot's mapping (`species`, `body_mass_g`) instead of `x` and `y`.
- `geom_violin`, `geom_sina`, `stat_ydensity` and `stat_sina` type and document `scale` as `"area"`, `"count"` or `"width"` (it was typed as a number, which the engine rejects). A number now fails with an error that names `layers[i].scale` and the accepted `"area"`, `"count"` and `"width"`. `geom_area_ridges(scale=)` is documented as the height factor it is.
- `animate()` and `Animation.fps` document how a transition with fewer frames than `nframes` lowers `fps` (three states at `fps=1` play at about 0.03 fps) and how to keep it (`nframes` equal to the number of states).

## [0.9.0] - 2026-11-15

### Added

- `geom_band`, as lets-plot: a band across the whole panel between `xmin` and `xmax` (vertical) or `ymin` and `ymax` (horizontal), mapped or constant (`geom_band(xmin=1, xmax=2)`), with edge lines and `alpha` on the fill only.
- `geom_bracket_dodge`, as lets-plot: brackets between the dodged groups `istart` and `iend` of category `x` (`ngroup`, `dodge_width`), same bars, tips and labels as `geom_bracket`.
- `residual_plot` (bistro), as lets_plot: `from ggrust.bistro import residual_plot` plots the residuals of a polynomial (`method="lm"`, `deg=`) or local (`"loess"`, needs statsmodels and scipy) fit of y on x, with a dashed line at zero and marginal densities; `as_dict()` matches lets_plot's.
- `image_matrix` (bistro), as lets_plot: a grid of `geom_imshow` images from a 2D object array (`cmap`, `norm`, `vmin`, `vmax`, `scale`, `spacer`); the cells are `inset_element` figures, so it returns a `PlotSpec`. Empty (None) cells stay blank.
- `nudge_unit="size"`/`"px"` on `geom_text`, `geom_label`, `geom_text_repel`, `geom_label_repel` and `geom_bracket`: the nudge is added in point diameters (2.2 px) or pixels after the coord, as lets-plot. `alpha_stroke=True` on `geom_label` and `geom_label_repel` fades the text and border by `alpha` too.
- `scale_identity(aesthetic, ...)`, the generic identity scale of lets-plot: a name or a list (`scale_identity(['color', 'fill'])`). The module of the per-aesthetic identity scales is now `ggrust.plot.scale_identity_` (lets-plot's name), so `ggrust.plot.scale_identity` is the function.
- `joint_plot` and `qq_plot` (bistro), as lets_plot: `from ggrust.bistro.joint import joint_plot` draws points, 2D bins or a 2D density with a dashed regression line and marginal histograms, densities or boxplots; `from ggrust.bistro.qq import qq_plot` draws a sample against a theoretical distribution (or two samples against each other) with the fitted line and marginal densities of the quantiles. `joint_plot`'s `as_dict()` matches lets_plot's.
- Animation, after gganimate: `p + transition_manual("year", cumulative=False)` draws one frame per value; `animate(plot, nframes=, fps=, duration=, detail=, start_pause=, end_pause=, rewind=, width=, height=, dpi=)` plans the frames as gganimate and returns an `Animation` (`.frame(i)`, `.save()`, `.to_gif()`, `.to_apng()`, `.to_html()`). `{current_frame}`, `{frame}`, `{nframes}` and `{progress}` in the title, subtitle and caption are filled per frame. Notebooks show an HTML player (play, pause, slider); `anim_save("x.gif")` and `ggsave(plot, "x.gif" | "x.png" | "x.html")` write a GIF, animated PNG or player page. Scales are trained once, so axes stay fixed; stats and positions run per frame.
- Animation states, after gganimate: `p + transition_states("year", transition_length=1, state_length=1, wrap=True)` holds each state and moves the marks smoothly into the next (rows matched by group; numbers and sizes eased, colours through CIE Lab, categories switch halfway), and `ease_aes("cubic-in-out", y="bounce-out")` picks tweenr's easing per aesthetic. Labels gain `{closest_state}`, `{previous_state}`, `{next_state}` and `{transitioning}`.
- Animation over time, after gganimate: `p + transition_time("year", range=None)` spaces the frames evenly in time and moves the marks between the observed times (dates and date-times too), and `p + transition_reveal("date", range=None, keep_last=True)` grows lines, areas and polygons along a column with an interpolated end point while points travel along their group. Labels gain `{frame_time}` and `{frame_along}`.
- Animation enter/exit effects and shadows, after gganimate: `enter_fade(alpha=0)`, `exit_fade(alpha=0)`, `enter_grow(size=0)` and `exit_shrink(size=0)` let marks without a partner in the next state fade, grow or shrink in and out over the transition (bars from the axis, lines and polygons from their centre; effects added with `+` apply in order); `shadow_wake(wake_length, size=True, alpha=True, colour=None, fill=None, falloff="cubic-in", wrap=True, exclude_layer=None, exclude_phase=("enter", "exit"))` trails moving marks with their last frames, and `shadow_mark(past=True, future=False, exclude_layer=None, **styles)` keeps earlier (or later) states in the background. Work with `transition_states` and `transition_time`.

### Fixed

- Animated GIFs are 2.5x to 22x smaller and about 3x faster to write: frames that come out pixel-identical are merged into one longer frame, and each later frame holds only the rectangle that changed, with unchanged pixels transparent (as gifski does). Frames of at most 255 colours keep their exact colours.
- Animated lines and polygons whose point count changes between states now morph smoothly: points are inserted along the shape as gganimate (transformr) does, every shape gets at least 50 points, polygons are drawn clockwise and rotated for the least travel. The warning about points matched in order is gone.
- Animation labels pad years to 4 digits (`0001-01-01`, as R), and a date-time column uses one label format for the whole animation: the time shows in every frame when any value has one, so midnight no longer prints the date alone next to frames with times (gganimate formats each frame alone; decided by the user).
- Animations of a date or date-time column label states as dates (`{current_frame}`, `{closest_state}`, ...), not epoch numbers, and `transition_time`/`transition_reveal` reject a `range` of the wrong kind for the column (numbers for a date column, dates for a numeric one) with a `SpecError`.
- `ggsave(anim.frame(i), "x.png")` writes that one frame as a still PNG (it wrote the whole animation as APNG); SVG, PDF and the notebook display of a frame are still too, and `.gif` of a frame is an `ExportError`.
- A continuous legend over a single value shows one key at that value, as ggplot2, not about five near-identical ones (lets-plot #1267).
- Legend keys with the same label but different values no longer merge (lets-plot #1129): `scale_color_manual(labels=['A', 'A', 'C'])` shows three keys, as ggplot2.

## [0.8.2] - 2026-11-14

### Added

- Infinite positions, as ggplot2: `-inf` / `inf` in x, y (and xmin, xmax, ymin, ymax, xend, yend) are drawn at the panel's edges instead of being dropped, for every geom, and do not train scales. `annotate("text", x=float("inf"), y=float("-inf"), label="N = 82", hjust=1, vjust=0)` puts text in the bottom-right corner.
- `geom_shape(radius=, expand=)`, as ggforce: polygons with rounded corners, grown or shrunk by `expand` (lengths in mm); a large radius turns a rectangle into a stadium.
- `gggrid(tag_level="unit")`: a grid nested in a tagged grid takes one tag, drawn once at its corner and styled by `theme(plot_tag=, plot_tag_position=, ...)`, and leaves its plots untagged (patchwork's `wrap_elements(full=)` around a nested patchwork). One letter per column of stacked plots: `gggrid([gggrid(column_a, ncol=1, tag_level="unit"), gggrid(column_b, ncol=1, tag_level="unit")], ncol=2, tag_levels="A")`.
- `stat_poly_eq(label=["R", "slope"])`: the signed Pearson r and the slope of a line per group, with `r_digits`, `slope_digits`, `slope_name` and `small_r` (`"r = 0.58, m = 0.5"`). Text computed variables for `after_stat`: `stat_cor(aes(label=after_stat("r.label")))` drops the p-value (also `rr.label`, `p.label`; `eq.label`, `rr.label`, `adj.rr.label`, `p.value.label`, `n.label` on `stat_poly_eq`), as ggpubr and ggpmisc.
- `theme(legend_title_position="top" | "right" | "bottom" | "left")`, as ggplot2 3.5, also per guide (`guide_colorbar(theme=theme(legend_title_position="bottom"))`); `legend_title` hjust and vjust justify the title and keys.
- `guide_colorbar(cap_size=)`, `theme(legend_frame=element_rect(...))` (an outline around the colorbar and its caps, ggplot2 3.5) and ggplot2 3.5's `legend_ticks_length` as two lengths with negative values for ticks outside the bar: with the caps and minor ticks, a matplotlib-style colorbar.
- `guide_colorbar(shape="triangle", show=)`: pointed caps past the colorbar's ends, as matplotlib's `colorbar(extend=)` (names after legendry's `guide_colbar`), and `guide_colorbar(minor_ticks=True)`: minor ticks between the breaks, 2 to 9 per decade on log10 scales.
- Saved files record which ggrust made them, as plain text `ggrust vX.Y.Z` in each format's usual metadata field (PNG and TIFF `Software`, JPEG comment, PDF `Producer`, an SVG comment, the HTML `generator` meta tag). Never drawn, and nothing about the user. `ggsave(..., metadata=False)` leaves it out.
- `guide_legend(position=)`, `guide_colorbar(position=)` and `guide_bins(position=)`, as ggplot2 3.5: legends on several sides of one plot (`"top"`, `"right"`, `"bottom"`, `"left"`, `"inside"`), plus `theme(legend_position_inside=[x, y])` and `legend_position="inside"`.
- Generic scales with `aesthetic=` as lets-plot: `scale_manual`, `scale_continuous`, `scale_discrete`, `scale_gradient`, `scale_gradient2`, `scale_gradientn`, `scale_hue`, `scale_grey`, `scale_brewer`, `scale_viridis`. A list (`scale_manual(['color', 'fill'], values=...)`) sets the same scale on every aesthetic named.
- Accessors tier 2: `p.panels()` (each panel's pixel box and data-to-pixel mapping), `layer.defaults` (a geom's default stat, position and style aesthetics), `theme_defaults(name, flavor)` (what a named theme sets, in `theme()` vocabulary) and a one-line `repr` for plots, layers and grids. `build()` panels also give `box`, `flipped` and each axis's `reversed`.
- ggpubr helpers: `compare_means()` (a table of group comparisons with R's p-values), `geom_pwc()` (pairwise comparison brackets, also between colored groups within x, Holm-adjusted) and `stat_pvalue_manual()` (brackets from a comparison table).
- `geom_contour_filled` fills each band with an ordered discrete level `"(low, high]"` (a legend of bands, viridis by default), as ggplot2, at R's `pretty()` breaks; it was an alias of `geom_contourf`, which is unchanged.
- `scale_size_binned`, `scale_alpha_binned` and `guide_bins()`, as ggplot2: values take the size or alpha of their bin, and the legend shows touching keys labelled on their edges (`guide_bins(show_limits=)`, also usable on `scale_*_steps`).
- `guide_axis(title=, cap=)`: axis capping, as ggplot2 (the axis line stops at the outermost breaks).
- `theme_dark()` and `theme_linedraw()`, as ggplot2.
- `rescaler=` on continuous color scales, as ggplot2: a function `rescaler(x, to, from_)` (`x` a polars Series) that maps the data to 0..1 before the palette, colorbar included.
- `ggrust.data`: example datasets `penguins`, `mpg`, `economics` and `iris` as polars DataFrames (`from ggrust.data import penguins`), with `DatasetNotFoundError` for unknown names.
- Standalone `stat_bin`, `stat_bin2d`, `stat_boxplot`, `stat_count`, `stat_density`, `stat_density2d`, `stat_identity`, `stat_sina`, `stat_smooth` and `stat_ydensity`, as ggplot2: the stat's geom, or any `geom=`.
- ggplot2 and plotnine spellings as aliases: `scale_colour_*` for every color scale, `scale_*_gray`, `guide_colourbar`, `geom_bin_2d`, `geom_density_2d`, `geom_density_2d_filled`, `geom_contour_filled`, `stat_function`, `stat_bin_2d`, `stat_density_2d`, `coord_equal`, `scale_*_date`, and `scale_*_continuous` / `scale_*_discrete` for alpha, size, linewidth, stroke, shape and linetype. Plus `position_identity`, `scale_linetype`, `scale_x_sqrt` and `scale_y_sqrt`.
- `scale_color_distiller`, `scale_fill_distiller`, `scale_color_ordinal`, `scale_fill_ordinal`, `scale_alpha_ordinal`, `scale_size_ordinal` and `scale_size_radius`.
- `stat_unique`, `stat_hull` (plotnine) and `stat_summary_2d`.
- `coord_cartesian(expand=)` and `coord_fixed(expand=)`, as ggplot2.
- `position_stack(reverse=)` and `position_fill(reverse=)`.
- `geom_smooth(fullrange=, formula=, method_args=)`, as ggplot2 (`formula` is `y ~ x` or `y ~ poly(x, k)`).
- `geom_density(bounds=)` (boundary reflection, as ggplot2).
- `geom_raster(hjust=, vjust=, interpolate=)`, as ggplot2.
- `annotate()`: a one-off layer from constants, as ggplot2.
- `stat_summary` and `stat_summary_bin`: `fun_data` shortcuts `mean_cl_normal`, `mean_cl_boot` and `median_hilow`, with `fun_args` `conf_int`, `B` and `seed`.
- More `trans` names: `log`, `log1p`, `exp`, `logit`, `probit`, `reciprocal`, `pseudo_log`, `symlog` and `boxcox_trans(p, offset)`, plus `scale_x_symlog` and `scale_y_symlog`.
- `geom_spoke`, as lets-plot, with `arrow` and `pivot`.
- `geom_lollipop`, as lets-plot, with `dir`, `fatten`, `slope` and `intercept`.
- `geom_dotplot`, `geom_ydotplot` and `stat_bindot`, as lets-plot, with `stackdir`, `stackratio`,
  `dotsize`, `stackgroups` and the `dotdensity` and `histodot` methods.
- `scale_color_cmapmpl` and `scale_fill_cmapmpl`: any matplotlib color map, by name or object (needs matplotlib).
- Polar axes: theta labels and ticks around the ring, the radius axis on the panel edge.
- `coord_polar` for pie, donut, rose and radar charts, with lets-plot's `theta`, `start`, `direction` and `transform_bkgr`. HTML output is static for now.
- `geom_qq`, `geom_qq_line`, `geom_qq2`, `geom_qq2_line`, as lets-plot, with `distribution` (`norm`, `uniform`, `t`, `gamma`, `exp`, `chi2`), `dparams` and `quantiles`; `stat_qq` and `stat_qq_line`, as ggplot2's names.
- `PlotSpec.scale_info("x")`: a position scale after the build, one entry per panel, with limits, levels, domain, breaks and labels.
- `PlotSpec.columns`, every data column the plot reads, and `PlotSpec.validate()`, which builds without drawing and returns the warnings.
- `PlotSpec.guide_data(aesthetic)`: a polars frame with the keys of a legend or colorbar (mapped value and label), as ggplot2's `get_guide_data()`. `build()` also returns them under `guides`.
- Horizontal `geom_errorbar`, `geom_linerange`, `geom_pointrange` and `geom_crossbar`: map `y`, `xmin` and `xmax`, or pass `orientation="y"`, as in lets-plot. `height` on `geom_errorbar` is a deprecated alias of `width`.
- `ggrust.bistro.funky_heatmap` and `position_arguments`, a port of the R package funkyheatmap: a table of bars, circles, rounded squares, rectangles, pies, text and PNG images, with column groups, row groups and legends, from funkyheatmap's `data` / `column_info` / `row_info` / `column_groups` / `row_groups` / `palettes` / `legends` arguments. The result is an ordinary plot, so `+` adds layers in table coordinates. ggrust additions: `col_annot_position="bottom"` (column names under the table), `col_group_radius` (pill-shaped group headers), `legend_position="right"|"none"`, and a canvas that grows to fit long labels. A new gallery example rebuilds the scIB benchmark summary figure (panel a of Luecken et al. 2022).
- `ggsave()` writes JPEG (`.jpg`, `.jpeg`, with `quality`, 75 by default as R) and TIFF (`.tif`, `.tiff`, LZW compressed, RGBA when translucent), sized like PNG, with `dpi` recorded in the file.
- Validation suite against ggplot2: `tests/test_ggplot2_build.py` compares stat results (bins, counts, densities, smooths, boxplots, summaries, ecdf, qq, quantiles, 2D bins) and axis ranges, breaks and levels of 35 fixed plots with R's `ggplot_build()`, from a checked-in fixture (`Rscript tests/fixtures/generate_ggplot2_build_reference.R` regenerates it). Every known difference is listed with its `deviations.md` row.

### Changed

- Log, sqrt, symlog and other transformed position axes pad by 5% of the transformed range, as ggplot2, so the outermost points are no longer cut in half on the panel edge. lets-plot pads in data units.
- Interactive zoom asks for the same number of axis breaks as a static plot of the zoomed range.
- `lablim` on a continuous color, fill, size or alpha scale now warns. It still has no effect, as in lets-plot; use `format=` to shorten numeric labels.

### Fixed

- `gggrid(guides="collect")` merges equal legends and colorbars that carry a guide theme (`guide_colorbar(theme=theme(...))`); each plot used to draw its own copy.
- Colorbar breaks outside the scale limits (given `breaks=` past the data range) no longer draw a tick and label past the bar's end.
- Bars below zero (`geom_bar`, `geom_col`, `geom_histogram`) have `ymin` as their lower end in `layer_data()` and `build()` (`ymin` = y, `ymax` = 0), as ggplot2; they had `ymin` = 0 and `ymax` = y. Drawing is unchanged. Found by the ggplot2 validation suite.

## [0.8.1] - 2026-11-09

### Added

- Working `sampling=` on layers: `sampling_random(n, seed=None)` and `sampling_systematic(n)` (lets_plot specs, ggrust's own row picks), `sampling_fraction(fraction, seed=None)` (ggrust extension: `0.2` keeps 20% of the rows), `sampling_none()` (returns `"none"`), chains joined with `+`, and `sampling=5000` as a shortcut for `sampling_random(5000)`. Sampling runs on each facet panel's stat output, as lets-plot. ggrust still never samples by default.
- `sampling_random_stratified`, `sampling_pick`, `sampling_group_random`, `sampling_group_systematic`, `sampling_vertex_vw` and `sampling_vertex_dp` are exported so lets_plot code imports; rendering warns and skips them.
- `geom_text` and `geom_label` take `label_format` (a number format such as `".3~f"` or a template such as `"{.1f} kg"` or `"{} items"`, also for text labels and constant `label=`), `na_text` (what a missing label shows, default `n/a`) and `check_overlap=True` (a label that touches one drawn before it in the same layer is skipped), as lets_plot. The periodic table example formats its atomic masses with `label_format` instead of rounding the data.
- `stat_centroid(fun="mean"|"median")` and `stat_summary_xy(fun_x=, fun_y=)`, as the R package ggpp (`stat="centroid"` / `"summary_xy"` in any geom): one row per group and facet panel at the centre of its x and y. `geom_text(aes(label="cluster"), stat="centroid")` names each cluster at its centre instead of in a legend.
- `geom_density2d(contour_var="density"|"ndensity"|"count")` and `geom_density2df(...)`, as ggplot2: contour the density, the density divided by its maximum (comparable across samples of different sizes) or the density times the number of points. lets_plot has no `contour_var`.
- `breaks=[...]` on `geom_density2d`, `geom_density2df`, `geom_contour` and `geom_contourf`: explicit contour levels (in `contour_var` units), winning over `bins` and `binwidth`; bands are drawn only between two breaks, as ggplot2.
- `geom_segment` and `geom_curve` take `size_start`/`size_end` and `stroke_start`/`stroke_end`: the line stops at the outline of a point of that size and stroke at each end (as lets-plot, same pixels), so arrows between points no longer hide under them. Mapping a column to them warns and is not supported yet (see deviations.md).
- `geom_segment(spacer=)`: pixels cut off both ends, as `geom_curve(spacer=)` and lets_plot.
- `scale_linewidth()`, `scale_linewidth_identity()`, `scale_stroke()` and `scale_stroke_identity()`, as lets_plot: `range` (default 1..7), breaks, labels, limits and legends. Mapping `stroke` now uses a 1..7 scale (it was not scaled). Limits that exclude the data draw `na_value` instead of failing (lets_plot issue 769).
- `scale_x_continuous(break_width=5)` (and y): a break at every multiple of the width, in transformed units (`break_width=1` on a log10 axis is every power of ten). A width that is 0, negative or not a number raises `SpecError`.
- `na_value=` on continuous position scales, as ggplot2: missing positions, and positions outside `limits`, are drawn at that value instead of being dropped. lets_plot documents the option but drops the rows.
- `lablim=` on discrete position scales cuts long tick labels to that many characters plus `...`, as lets_plot. Continuous axes ignore it, as lets_plot does.

### Changed

- `sampling=` is applied instead of being ignored with a warning. `sampling={"name": "random", ...}` and `sampling_systematic(...)` now drop rows; invalid samplings raise `SpecError` (a float `sampling=0.2` raises `UnsupportedValueError` and suggests `sampling_fraction(0.2)`).
- The default `linewidth` scale follows lets_plot 4.11: range 1..7 (was ggplot2's 1..6) and missing values drawn 1 unit wide (were not drawn). Plots that map `linewidth` draw slightly thicker lines.
- Point shapes 19 and 20 grow with `stroke` like shape 21, as in ggplot2 (lets_plot ignores it, issue 1158). Shape 16, the default, is unchanged.
- `GGBunch()` raises with a recipe for free layouts (`inset_element(..., align_to="full")` on an empty `ggplot()`); lets_plot's `ggbunch()` will not be ported (see deviations.md).
- Continuous axis `labels=[...]` without `breaks=` are used, as in ggplot2: they name the axis's generated breaks (about 5, the same at any plot size, kept on their values under HTML zoom). A different number of labels raises `SpecError`, which lists the generated breaks. lets-plot ignores such labels, and ggrust used to warn and ignore them (see deviations.md).
- The `GGBunch` stub's error no longer refers to lets_plot: "GGBunch is not supported by ggrust yet; use gggrid() to lay out plots in a grid".
- `ggsave(plot, filename)` without `path` writes to `filename` as given (relative to the working directory, or absolute), as ggplot2. It no longer writes into a `lets-plot-images/` folder (lets_plot's default; see deviations.md).

## [0.8.0] - 2026-11-08

### Added

- `geom_streamline()` / `stat_streamline()`, as R metR: `ggplot(data) + geom_streamline(aes(x=, y=, u=, v=))` draws streamlines with one arrowhead half way along each line, per group and facet panel. Rows that form a complete regular grid are used as the field; scattered rows are first averaged onto a grid with `velocity_grid()` (`gridded=` forces either). Lines are integrated with `streamplot()` (`density`, `minlength`, `maxlength`, `integration_direction`, `broken_streamlines`). New stat-only aesthetics `u` and `v`. Not in lets-plot (see deviations.md).
- `velocity_grid(points, vectors, ...)`: average vectors at scattered points onto a regular grid (Gaussian-weighted nearest neighbours), as scVelo's `compute_velocity_on_grid`, without scVelo. Returns a `VelocityGrid(x, y, u, v)` that feeds `streamplot()` directly. Same values as scVelo 0.3.4 on the reference cases; about 7x faster.
- `density_outline(points, level=...)`: outline a 2D point cloud where its Gaussian kernel density falls to `level` times its peak, as scipy's `gaussian_kde` plus scikit-image's `find_contours`, without either. Returns an `(x, y, path)` frame for `geom_path()`. Same contours as scipy 1.17 / scikit-image 0.26 on the reference cases; about 10x faster.
- `kernel_density(values, at, bandwidth=...)`: the Gaussian kernel density of a 1D sample at given points, as scipy's 1D `gaussian_kde` (Scott, Silverman or a factor), returned as an `(x, density)` frame. Within 1e-13 of scipy's values on the reference cases.

## [0.7.1] - 2026-11-08

### Added

- `streamplot(x, y, u, v, density=...)`: matplotlib's streamlines computed in Rust, no matplotlib needed. Returns a `StreamplotSet` with `lines` (x, y, group) and `arrows` (x, y, xend, yend, group) polars frames, ready for `geom_path()` + `geom_segment(arrow=)`. Lines and arrows match matplotlib 3.10 exactly on the reference cases. Masked arrays and NaN/inf are treated as missing; a density that would need more than 1e8 mask cells raises an error instead of aborting.

## [0.7.0] - 2026-11-07

### Changed

- HTML output draws point layers with more than 5,000 markers on a canvas (was 50,000), so mid-sized scatters make much smaller pages. SVG and PNG output are unchanged.
- Smaller interactive HTML: the interactive legend indexes keys per marker instead of wrapping runs of points, and point tooltips on canvas layers reuse the canvas coordinates. Rendering is unchanged.
- `PlotSpec`, `FeatureSpec` and `SupPlotsSpec` `+` returns `NotImplemented` for operands it does not handle, so another object's `__radd__(plot)` runs: a plain class can extend `+` without subclassing `PlotSpec`. Unhandled operands still raise `TypeError` (Python's standard message). lets_plot raises in `__add__` itself.

### Added

- `grid[i] = figure` on `gggrid` results replaces a cell in place (int or `(row, column)`, negative from the end, `None` empties it), so `grid[i] += layer` adds a layer to one plot of a grid, nested grids included.
- `scale_x_dendro(leaf_levels=)` / `scale_y_dendro(leaf_levels=)`: dendrogram leaves that span a run of axis levels, `{leaf: [levels]}` (for example a tree over clusters beside a heatmap of their cells). The runs are placed end to end in the tree's order, each in its given order, and each leaf is drawn at the centre of its run, on either side, reversed, under `coord_flip()` and in `gggrid(align=True)`. Every leaf needs a run, and a level belongs to one run; mistakes raise `SpecError` naming the leaf.
- `gggrid(axes=, axis_titles=)`, as patchwork's `plot_layout(axes=, axis_titles=)`: `"collect"` (or `"collect_x"` / `"collect_y"`) draws an axis that repeats in neighbouring plots once, on the outer plot of the run, and frees the room of the others; repeated axis titles become one, centred on the run's panels. Axes count as equal when their scales and axis theme match (use `sharex` / `sharey`) and, for x, they span the same columns (y: rows). Empty cells, nested grids and faceted plots break runs. A collecting grid keeps its panels equal (relative to `widths` / `heights`), as patchwork: the dropped room is shared by all panels. Default `"keep"`.
- `guide_axis_nested()` and `key_range_manual()`, as R legendry: brackets (or boxes) naming groups of an axis's breaks, past the axis labels or across the panel (`side="opposite"`). Groups as a mapping `{group: [levels]}` or `key_range_manual(start, end, name)`; `bracket="line" | "square" | "chevron"`, `type="box"`, `pad_discrete`, `angle`; multi-line names with `\n`. Theme elements `legendry_bracket`, `legendry_bracket_size`, `legendry_box`, `legendry_guide_spacing`. Works on every side, `coord_flip()`, facets, `gggrid(align=True)`, side band axes and the HTML zoom.
- Side band panel theme elements, as R ggside's `ggside.panel.*`: `theme(ggside_panel_border=, ggside_panel_background=)` and their `ggside_xside_panel_*` / `ggside_yside_panel_*` forms, falling back to the main `panel_border` / `panel_background`. `ggside_panel_border=element_blank()` drops the side bands' frames and keeps the main panel's.

## [0.6.2] - 2026-11-06

### Fixed

- Interactive legend: clicking a key on a dense (canvas) point layer no longer blocks the page. The key dims at once and the canvas is redrawn once on the next frame; a double-click redraws one to two times instead of three.

## [0.6.1] - 2026-11-06

### Added

- Side band axis theme elements, as R ggside's `ggside.axis.*`: `theme(ggside_axis_text, ggside_axis_ticks, ggside_axis_ticks_length, ggside_axis_minor_ticks, ggside_axis_minor_ticks_length, ggside_axis_line)`, each with `_x`, `_x_top`, `_x_bottom`, `_y`, `_y_left`, `_y_right` variants. Anything unset falls back to the main `axis_*` theme.
- `guide_axis_mark()`: label a subset of an axis's breaks with leader lines (ComplexHeatmap's `anno_mark` as an axis guide). `spread="nearest"` or `"even"`, `link_width`, `padding`. Works on discrete and continuous axes, every side, side bands, facets and `gggrid(align=True)`.
- Several side bands per axis: `side_pos=` on a ggside layer overrides `ggside()` for that layer, `side_band=` names a band (bands on one side stack outward in plot order), and `side_size=` sets a band's share of the panel. `scale_xsidey_*` / `scale_ysidex_*` take `side_pos=` and `side_band=` to set one band's axis.
- Docs: the ggrust logo, and a showcase of plots on the README and docs home page.

### Fixed

- A y side band's own x axis now reserves room for its ticks and labels (it could overflow the canvas).
- Blank side band axis labels no longer take up room.

## [0.6.0] - 2026-11-06

### Highlights

- Side panels and marginal plots: ggside-style side layers and lets-plot's `ggmarginal()`.
- Plot files: `ggsave(plot, "x.ggrs")` writes a self-contained plot file, `ggload("x.ggrs")` opens it.
- Notebook output mode is now chosen with `ggrust.display(mode)`.

### Added

- Side panels (ggside): `geom_xside*` / `geom_yside*` layers for tile, bar, col, histogram, density, point, boxplot, violin, line and text; `scale_xsidey_*` / `scale_ysidex_*`; `ggside(x_pos=, y_pos=)`; `theme(ggside_panel_scale*, ggside_panel_spacing*)`. Bands follow `coord_flip`, axis `position=` and HTML zoom.
- `ggmarginal(sides, size, layer)`, with the same spec as lets_plot.
- `.ggrs` plot files: `ggsave(plot, "x.ggrs")` stores the spec, data (Arrow IPC) and registered fonts in one zip; `ggload("x.ggrs")` restores it (polars, pandas, pyarrow or dict data). Loading runs no code and verifies sizes and hashes.
- `ggrust.display("html" | "svg" | "png")` picks what notebooks show: interactive HTML (default), static SVG without JavaScript, or PNG.
- Boxplot tooltips show each statistic as a lets-plot style side tooltip.
- Docs: a guide page and gallery section for the built-in ggplot2 extensions, with credits to the R packages.

### Changed

- `ggtb()` shows the layers menu by default; pass `layers=False` to remove it.

### Breaking

- The `LetsPlot` shim is removed. Delete `LetsPlot.setup_html()` calls; use `ggrust.display(mode)` to switch output. `display` is not in `__all__`, so `from ggrust import *` does not shadow IPython's `display()`.

### Fixed

- Side band axes: discrete labels are no longer blanked and get room to fit; thin continuous bands keep at least one label.

## [0.5.0] - 2026-11-05

### Highlights

- Built-in ggplot2 extensions: ggsci palettes, ggbeeswarm, ggnewscale, ggpointdensity, ggrastr, gghalves/ggdist, ggpubr/ggpmisc statistics, ggforce marks, dendrograms, gghighlight and patchwork extras.
- Secondary axes, axes on top/right, custom fonts, and an interactive legend in HTML output.
- Read-only spec accessors: `layer_data()`, `build()` and plot properties.

### Added

- ggsci journal palettes: `scale_color_*` / `scale_fill_*` for npg, aaas, nejm, lancet, jama, jco, d3 and igv.
- ggbeeswarm: `geom_beeswarm`, `geom_quasirandom`.
- ggnewscale: `new_scale_color()`, `new_scale_fill()`, `new_scale()`.
- ggpointdensity: `geom_pointdensity`, `stat_pointdensity`.
- ggrastr: `rasterize(layer, dpi=300)` draws a layer as an image in SVG and PDF.
- gghalves and ggdist: half geoms, slabs and intervals for raincloud plots.
- ggpubr / ggpmisc: `stat_compare_means`, `stat_cor`, `stat_poly_eq`.
- ggforce: `geom_mark_hull`, `geom_mark_ellipse`, `geom_mark_rect`.
- Dendrograms: hierarchical clustering, `geom_dendrogram`, `scale_*_dendro` and `guide_axis_dendro` (follow HTML zoom and pan).
- gghighlight: grey out non-matching rows, with direct repel labels.
- patchwork extras: tags, design layouts, insets and nested alignment.
- `geom_col`, `geom_rug` and `stat_ellipse` (ggplot2 semantics).
- Secondary axes: `sec_axis`, `dup_axis`, `derive`.
- `position=` on x and y scales draws the axis on the top/right side, or both.
- Custom fonts: `register_font`, `register_font_dir`, `registered_fonts`.
- Spec accessors: `PlotSpec.data`, `.mapping`, `.layers`, `.scales`, `.theme` and more; `with_data()`; `layer_data(i)` and `build()` return the engine's computed data as polars frames. `SupPlotsSpec` gets `figures`, `grid[i]`, `with_figure()`, `with_layout()` and more. New `PlotIndexError`.
- Theme geom colors as lets-plot: defaults follow the theme flavor, the color names `"pen"`, `"brush"`, `"paper"` work everywhere, and `theme(geom=element_geom(...))` is drawn.
- Manual legends: `manual_key=` on every geom and `layer_key(...)`.
- `gggrid` captions via `labs(caption=)`.
- `geom_boxplot(outlier_jitter=, outlier_seed=)`.
- A style scale with an explicit `na_value` gets an "NA" legend key or colorbar swatch.
- Interactive legend in HTML output: click legend keys to hide and show groups.

### Fixed

- Notebook HTML works in Google Colab (tooltips, toolbar and canvas layers were static there).
- `ipykernel` is no longer a runtime dependency.

## [0.4.0] - 2026-11-03

### Highlights

- Arrow axis lines, `oob=` on color scales, and colorbar end labels.
- HTML plots shrink to fit their container.

### Added

- `element_line(arrow=, extent=)` on axis lines: arrow heads and partial axis lines (for UMAP-style corner axes).
- `oob="censor" | "squish"` on continuous color and fill scales.
- `guide_colorbar(label_position="ends")`: min and max labels beside the ends of the bar.
- `lineheight` on `geom_text` and `geom_label`.

### Changed

- A later style scale that sets a mapper (`scale_color_manual` after a default brewer scale, for example) now replaces the earlier one, as in ggplot2. Names, breaks, labels, limits, guide and trans still merge.
- HTML plots wider than their notebook cell or docs column shrink to fit, keeping their aspect ratio. Tooltips and zoom keep working.

### Fixed

- `gggrid(guides="collect")`: each collected legend keeps its own figure's theme.
- Horizontal colorbars reserve room for end labels so they no longer run into the title.

## [0.3.0] - 2026-11-03

### Highlights

- `facet_grid`, vector PDF output, and `geom_curve`.
- `corr_plot` with a Rust correlation matrix.

### Added

- `facet_grid`: panels by columns and rows, row strips, free scales per grid column or row.
- Facet label options: `x_order`/`y_order`, `x_format`/`y_format`, `x_labwidth`/`y_labwidth` on `facet_grid`, `labwidth` on `facet_wrap`, multi-line strips.
- `geom_curve` (curvature, angle, ncp, spacer, arrow).
- Vector PDF output from `ggsave`: paths, embedded subset fonts and images.
- `corr_plot` (bistro).
- Minor ticks and `exponent_format`.
- `halo_width` / `halo_color` on `geom_text` and `geom_text_repel`.
- Mapped `hjust` / `vjust` on `geom_text` and `geom_label`.

### Changed

- Faster zoom in `ggtb` plots: points are drawn on a canvas from 2,000 points, using a sprite atlas.

### Fixed

- Box zoom keeps the aspect ratio of `coord_fixed` panels.
- `exponent_format` applies to HTML zoom labels.

## [0.2.1] - 2026-11-02

### Added

- `ggtb(layers=...)`: a toolbar menu that hides and shows layers.

### Fixed

- Zoom keeps mirrored images (for example `geom_imshow` with a flipped axis) correct.

## [0.2.0] - 2026-11-02

### Highlights

- Many new geoms and stats: density, smooth, step, contours, hexbins, summaries and more.
- Datetime scales.
- Documentation site at https://ggrust.datavil.org with live plots, guides and a gallery.

### Added

- `geom_abline`, `geom_density`, `geom_smooth` (with standard errors per model), `geom_step`, `geom_freqpoly`, `geom_count` / `stat_sum`.
- `geom_bin2d`, `geom_hex`, `geom_contour`, `geom_contourf`, `geom_density2d`, `geom_density2df`.
- `stat_summary`, `stat_summary_bin`, `stat_ecdf`.
- Datetime scales.
- Grey and discrete color scales; `scale_linetype_manual`, `scale_linetype_identity`; `expand_limits`.
- `orientation="y"` on every layer (automatic on a discrete y).
- `gggrid(sharex=, sharey=)`.
- Theme options: caption, title positions, text margins, line types.

### Changed

- Faster PNG for large point layers, lower memory for large SVG/HTML outputs, faster repel labels.
- `ggtb` toolbar restyled.

### Fixed

- Identity bars stack rows of one group; free facet scales compute stats per panel.
- Axis title `hjust`/`vjust` follow the title angle.
- Collected legends fit the grid; end x labels fit the canvas.
- Stat positions that the geom does not draw no longer train the axes.
- `gggrid` cells can shrink below 50 px.

## [0.1.0] - 2026-11-01

First public release of ggrust: a grammar-of-graphics plotting library written in Rust and used from Python, with a lets_plot-compatible API (`aes`, `ggplot`, `geom_*`, `scale_*`, `theme`, `gggrid`, `ggtb`, `+` composition). Porting lets_plot code is mostly an import swap.

### Highlights

- Rust does the stats, scales, layout and rendering; data crosses from Python once, as Arrow.
- Outputs: SVG, PNG, PDF and interactive HTML for notebooks (tooltips, zoom and pan, canvas for dense scatters).
- Faster than lets-plot on equal work in the included benchmarks.

### Added

- Geoms: point, jitter, path, line, segment (with arrows), polygon, vline, hline, text, label, text_repel, label_repel, blank, bar, histogram, boxplot, violin, sina, area_ridges, bracket, function, tile, rect, raster, imshow, errorbar, linerange, pointrange, crossbar, area, ribbon.
- Stats: count, bin, boxplot, ydensity, densityridges, sina.
- Positions: stack, dodge, fill, nudge, jitter, jitterdodge.
- Scales: continuous and discrete position scales with transforms, breaks, labels and formats; hue, manual, gradient, viridis and ColorBrewer color scales; size, alpha, shape and identity scales; `scale_size_area`.
- Coords: `coord_cartesian`, `coord_fixed`, `coord_flip`.
- Facets: `facet_wrap`. Layout: `gggrid`.
- Themes: built-in themes, `theme()` and `element_*`; legend placement, horizontal legends, `guide_legend(override_aes)`, colorbars.
- `as_discrete` with `order`, `order_by` and `label`.
- Interactive HTML: hover tooltips (general and axis), `ggtb()` zoom and pan, canvas point layers.
- `ggsave` to SVG, PNG and PDF with units and dpi; `PlotSpec.show()`.
- Typed errors in `ggrust.errors` with the spec path and close-match suggestions.
- Prebuilt abi3 wheels for Linux, macOS and Windows (including ARM64).

### Fixed (relative to lets-plot)

- Legends, axis labels and titles are fitted to the canvas instead of overflowing it.
- lets-plot issues 1504, 1452 and 1506 do not occur in ggrust.

[0.6.0]: https://github.com/datavil/ggrust/releases/tag/v0.6.0
[0.5.0]: https://github.com/datavil/ggrust/releases/tag/v0.5.0
[0.4.0]: https://github.com/datavil/ggrust/releases/tag/v0.4.0
[0.3.0]: https://github.com/datavil/ggrust/releases/tag/v0.3.0
[0.2.1]: https://github.com/datavil/ggrust/releases/tag/v0.2.1
[0.2.0]: https://github.com/datavil/ggrust/releases/tag/v0.2.0
[0.1.0]: https://github.com/datavil/ggrust/releases/tag/v0.1.0
