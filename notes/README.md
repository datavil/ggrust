# Notes index

Every markdown file outside the root contract files, `memory/`, `docs/` and
`benchmarks/results/` is listed here with a status. `make check-docs` fails when a file
under `notes/` is missing from this index. Root files stay at the root:
[AGENTS.md](../AGENTS.md) (contract), [plan.md](../plan.md) (roadmap),
[deviations.md](../deviations.md), [CHANGELOG.md](../CHANGELOG.md).
Lessons learned: [memory/](../memory/README.md).

Status: **live** = still drives work, **done** = finished, kept for the record,
**archived** = superseded.

| File | What it is | Status |
|---|---|---|
| [backlog.md](backlog.md) | Unscheduled ideas and gaps, merged from the ggplot-rs comparison, the user-asks survey, "consider later" and accessor proposals | live |
| [priorities.md](priorities.md) | Every backlog item ranked from 1.1 (highest) down | live |
| [plans/plan-letsplot-gaps.md](plans/plan-letsplot-gaps.md) | Gap analysis of ggrust vs lets-plot 4.11.0 (2026-10-31); source of plan.md Phase 8 | live |
| [plans/plan-lp5.md](plans/plan-lp5.md) | Detail for the `lp5.N` steps (lets-plot gaps, score 3) | live |
| [plans/extensions.md](plans/extensions.md) | Plan for ggplot2 extension features (19 steps done, 5 open) | live |
| [plans/animation.md](plans/animation.md) | Plan for gganimate-style animation (`transition_*`, `animate`, GIF/APNG/HTML), agreed 2026-11-14; an0-an4 done (an4 trimmed by the user), an6 on request, the rest dropped to the backlog | live |
| [plans/grid-slices.md](plans/grid-slices.md) | Plan and possible costs for `grid[:] += feature` (plan.md step 14.1), agreed 2026-11-21; built | done |
| [plans/workspace-app.md](plans/workspace-app.md) | Draft plan for ggrust's own full-screen workspace app (Textual UI, worker kernel, plots/data/help/variables tabs), 2026-11-30; W0 and W1 done, W2 next | live |
| [plans/workspace-split.md](plans/workspace-split.md) | Draft plan to move the terminal workspace into its own repo (ggtui): package boundary, one public PNG-with-tooltips function, new repo, close-out, 2026-11-30 | live |
| [plans/accessors.md](plans/accessors.md) | Spec for read-only plot accessors; the agreed part is built | done |
| [plans/coord-polar-design.md](plans/coord-polar-design.md) | Design of `coord_polar`: bend the finished scene (option B, chosen) | done |
| [cellestial/cellestial_workarounds.md](cellestial/cellestial_workarounds.md) | Maps ggrust features to cellestial workarounds they replace; add a row whenever a step removes one | live |
| [audits/dep_port_audit.md](audits/dep_port_audit.md) | Read-only audit of cellestial's third-party dependencies and what ggrust must port (2026-11-08) | done |
| [archive/](archive/) | Superseded docs go here (empty) | |

Benchmarks: [benchmarks/README.md](../benchmarks/README.md) and the results index
[benchmarks/results/README.md](../benchmarks/results/README.md).
