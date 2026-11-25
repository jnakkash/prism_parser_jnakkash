---
name: scientific-visualization
description: Use when adding or changing any Prism Parser figure (plot renderer, theme, export, titles, legends, series styling, gallery) so it follows the CompanyX theme, the two export profiles and the scientific-values rule.
---

# Scientific visualization in Prism Parser

Paths are relative to the Git root; commands run from `prism_parser-main`.

## When to use

Any change that draws, styles, exports or titles a figure: library plotters, `skills/prism_plotting/plotting.py`, the theme, the export pipeline, the card preview. Read [`docs/PLOT_DESIGN.md`](../../../prism_parser-main/docs/PLOT_DESIGN.md) first.

## Real files

| Role | Path |
|---|---|
| Theme: palette, profiles, `theme_context`, `apply_text`, series styling, `validate_layout` | `prism_parser-main/prism_extractor/plotting/theme.py` |
| Export: `export_figure_set`, PNG/SVG/PDF validation, `plotted_data_frame` | `prism_parser-main/prism_extractor/plotting/export.py` |
| Library renderers | `prism_parser-main/prism_extractor/plotting/_sns.py`, `plotter.py`, `_review.py`, `_views.py` |
| Skill renderers (panels, categories, builds) | `prism_parser-main/skills/prism_plotting/plotting.py` |
| Figure records and revisions | `prism_parser-main/figure_store.py` |
| Figure card and actions | `prism_parser-main/figure_cards.py`, `prism_parser-main/figure_actions.py` |
| Gallery | `prism_parser-main/devTools/plot_design/render_gallery.py` |
| Plot-data snapshot cases and baselines | `prism_parser-main/testing/plot_snapshot.py`, `prism_parser-main/testing/baselines/plot_data/` |

## Standards

- Colours, order and grid come from `theme.py` (`CATEGORICAL`, `GRID`, `SERIES_COLORS`); never hard-code a hex in a renderer. Font DejaVu Sans, minimum 10 pt, `svg.fonttype=path`, `pdf.fonttype=42`.
- Styling only inside `theme.theme_context(profile, scale)`. Never touch global `rcParams` outside it.
- Profiles: Teams 8 x x.xx in at 128 dpi = 1024 x 704 px (card images must stay within 1024 x 1024 px and under 1 MB); publication 10 x 7 in at 300 dpi = 3000 x 2100 px. A grown multi-panel canvas is saved at lower dpi to stay inside the box (`export._fit_dpi`).
- Every figure goes through `export_figure_set(build, stem, folder, ...)` with a `build(profile)` callable that returns a fresh figure; the preview and the publication files are two builds of one specification. No direct `savefig` for a delivered figure.
- Tag artists of a series with `gid="series:<i>"` (points, curves, bands, bars, error bars) so one override restyles all of them and the legend. Series overrides on `plot_columns` recolour the dots only; the grey median bars and boxes are not series-tagged and keep their style.
- At most 12 categories per panel, two panels per figure (skill renderers), `MAX_FIGURES = 6` per call: at most 12 panels per call, with a warning naming what was cut. Split instead of shrinking text.
- A legend that does not fit to the right moves to its own band below the panels (`theme._legend_plan`); library panel grids share the profile width (`_sns._panel_grid`). Check long legends and many categories with the gallery, not by eye on one fixture.
- Tables are text plus CSV, never an image unless the user explicitly asks.
- Presentation (title, subtitle, caption, legend, font scale, axis titles and limits, series styles) never changes a selection or a calculation. `xscale` and `yscale` are tool arguments, not presentation.

## Scientific values never change

Raw points, fitted parameters, ECx/ICx, `extrapolated` flags, groupings and existing CSV outputs stay identical. A presentation-only structural change (for example one artist per series) needs proof that every drawn value per axes is unchanged, then a regenerated baseline for the affected cases only.

## Validation commands

```powershell
python -m pytest -o addopts= -q testing/test_theme.py testing/test_export.py testing/test_figure_exports.py testing/test_plot_theme_library.py testing/test_plot_theme_skills.py testing/test_plot_data_regression.py
python devTools/plot_design/render_gallery.py docs/plot_design/gallery/after
python -m pytest
```

Known order dependence: `testing/test_chat_export.py::test_bot_exports_the_whole_chat_with_charts_and_tables` can fail after `test_fit_parameters` in one process and passes alone.

## Failure modes

- Legend or text clipped at the figure edge: `validate_layout` reports it; the exporter retries once with a 1.2x canvas and records what remains in `ExportReport.layout_issues`. Never hide it.
- Many ECx labels stack: shorten the legend text, do not shrink below 10 pt.
- Preview over 1024 px: a canvas grew; check `_fit_dpi` was applied.
- Plotted values moved: the snapshot test fails; revert the presentation change or follow the proof path above.
- Internal keys or UUIDs in a legend: use `theme.safe_text` and `readable_source`.

## Acceptance

- `validate_layout` empty on every gallery image in both profiles, or each remaining issue named in `docs/plot_design/ACCEPTANCE.md`.
- Plot-data baselines pass; full suite passes from `prism_parser-main`.
- The figure reaches the user through one figure card (see `.claude/skills/teams-adaptive-cards/SKILL.md`) with Save PNG and Save SVG, and no second download card repeats its files.
- Bot changes are also replayed in the Agents Playground (`prism_parser-main/devTools/playground_replay/README.md`).
