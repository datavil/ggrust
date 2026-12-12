# When lets-plot's behaviour looks wrong, ggplot2 decides

The user's rule (2026-10-27): do whatever makes more sense; when stuck between lets-plot
parity and a saner behaviour, check how ggplot2 behaves and do that.

**Why:** parity is the default (cellestial's port should be an import swap), but
lets-plot quirks that make plots depend on accidents (e.g. axis order changing when
`fill` is added) are not worth copying.

**How to apply:** match lets-plot by default. When a lets-plot behaviour is a quirk,
look up ggplot2's (source or docs), follow it, record the deviation in deviations.md (AGENTS.md: record every deviation) and
in the topic memory, and keep a test that pins ggrust's choice. First use:
discrete axis order with a stat ([[letsplot_bars_and_positions]]).

**Check for intent before calling it a lets-plot bug** (2026-12-12, issues 2 to 5). Output
alone does not show it. Read the Kotlin unit tests and comments (`gh api
repos/JetBrains/lets-plot/contents/...`), the docstrings, and the same spec in an older
release (`uv run --no-project --with lets-plot==4.4.1`):

- number formats below the last digit: 4.4.1 rounds, 4.5.2 and 4.11 do not (a regression);
- density between uneven breaks: pinned by `BinStatUtilTest`, so deliberate;
- bins leaving the data behind: the code widens the range to prevent it, no test covers it.

A deliberate difference can still be a deviation, but `deviations.md` must not call it a bug.
