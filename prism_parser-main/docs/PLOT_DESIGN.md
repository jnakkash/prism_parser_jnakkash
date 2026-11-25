# Plot design: CompanyX theme, titles, Teams layout, exports and figure cards

One theme, one title system and one export pipeline serve every scientific figure. **Tables are never images**: a table is a text preview in chat plus a full CSV, and an image only when the user explicitly asks for one.

Design spec: [`docs/superpowers/specs/2026-11-23-teams-figure-design-system-p0-design.md`](../../docs/superpowers/specs/2026-11-23-teams-figure-design-system-p0-design.md). Gallery and acceptance: [`plot_design/ACCEPTANCE.md`](plot_design/ACCEPTANCE.md). Teams compatibility: [MICROSOFT_TEAMS_CAPABILITIES.md](MICROSOFT_TEAMS_CAPABILITIES.md). Downloads: [ARTIFACT_DOWNLOADS.md](ARTIFACT_DOWNLOADS.md).

## Where it lives

| Piece | File |
|---|---|
| Palette, profiles, scoped styling, titles, legend placement, series styling, layout validation, colormaps | `prism_extractor/plotting/theme.py` |
| Preview, full PNG, SVG, PDF export with per-file validation, plotted-data frame | `prism_extractor/plotting/export.py` (`export_figure_set`) |
| Library renderers | `prism_extractor/plotting/_sns.py`, `plotter.py`, `_review.py`, `_views.py` |
| Skill renderers | `skills/prism_plotting/plotting.py` |
| Figure records and revisions | `figure_store.py` |
| Figure card and card actions | `figure_cards.py`, `figure_actions.py` |
| Signed links and file routes | `bot_storage.py`, `start_server.py` |
| Bot wiring | `app.py` (`_export_full_set`, `_queue_figures`, `_figure_invoke`) |
| Gallery renderer | `devTools/plot_design/render_gallery.py` |

## Theme

- Brand colours `#51AEE2 #47A2D4 #F9B104 #FFA60D #00023D #FFFFFF #000000`. Categories use the order `#51AEE2, #F9B104, #00023D, #FFA60D, #47A2D4, #000000`; similar colours also differ by marker and line style, and a category keeps its colour across filters and panels. Grid `#E6E6E6`. Continuous values use `sequential_cmap()` or `diverging_cmap()`, not the categorical palette.
- White background, navy text, light grid, no top or right spines. Font DejaVu Sans (ships with matplotlib), `svg.fonttype=path`, `pdf.fonttype=42`, so exports look the same everywhere.
- Styling is scoped: `theme_context(profile, font_scale)` sets rc parameters for the block only. No code may change global `rcParams` outside it.

## Profiles

| Profile | Canvas per chart | Dpi | Pixels | Use |
|---|---|---|---|---|
| `teams` | 8 x 5.5 in | 128 | 1024 x 704 | card preview |
| `publication` | 10 x 7 in | 300 | 3000 x 2100 | full PNG, SVG, PDF |

- Teams limits inline card images to 1024 x 1024 px and under 1 MB, so the preview never exceeds 1024 px on either side (R17). A canvas grown for several panels is saved at a lower dpi to stay inside that box (`export._fit_dpi`, `CARD_MAX_PX`).
- The publication PNG of a single-panel or skill figure is exactly 3000 x 2100. A multi-panel library figure keeps its grown canvas and is fitted inside the 3000 x 2100 box with the aspect ratio kept (R18).
- Text is never below 10 pt. Crowded results are split into separately titled figures instead of shrinking the type.

## Panels per figure and per call

- At most 12 categories per panel (R16); a longer axis is split into panels titled "(categories a-b of n)".
- Two panels per figure (`PANELS_PER_FIGURE = 2`) and at most `MAX_FIGURES = 6` figures per tool call, so **at most 12 panels per call** (R14, was 36). A cut is never silent: the result carries a warning naming how many panels were left out. Filter the data or ask again to see the rest.

## Library panel layout, legends and marks

- Library panel figures (`_sns.figure`, `draw_summary_params`) share the profile width: at most as many columns as fit at 2.5 in per panel (wider when category labels need it), at most 2 rows per figure, height never above width. More panels continue on a further figure.
- Legend: to the right while its labels take under 45% of the width, otherwise in its own band below the panels (`theme._legend_plan`): labels wrap to the column width, the column count with the shortest measured band wins, and the canvas grows by that band up to its width. A series that shows points and a saved fit is one legend entry (marker on the curve), not two.
- Review parameter charts: more than 12 categories split into panels titled "(categories a-b of n)"; category tick labels are vertical, wrapped at spaces and punctuation to at most 3 lines of 16 characters (then cut with an ellipsis; the full name stays in the exported table), and a panel holds only as many categories as those labels need (`theme.categories_per_panel`, never above 12). `validate_layout` reports overlapping tick labels. Panel grids are balanced (4 panels in 2 x 2), and the same split applies to the skill renderers. A star marks a saved fit whose SE exceeds its estimate (drawn above that fit); three or more in one category share one "*n" mark. Fits a log axis cannot show get no mark.

## Titles and text

Every figure carries its title, optional subtitle and caption inside the image. A user title wins; generated defaults come from `theme.default_text(kind, **context)` and omit anything unknown. Text is made literal (`$` escaped, control characters and UUIDs removed) and wrapped. Captions say what was drawn (SE, CI or no interval; a member range is never called a confidence interval; measured versus model-derived).

## Presentation settings (all optional)

`title`, `subtitle`, `caption`, `legend` (right, below, none), `font_scale` (0.8 to 1.6), `xlabel`, `ylabel`, `xlim`, `ylim`, `series` (per-series colour, marker, filled, line). They change appearance only, never a selection or a calculation. Each figure tool accepts the subset in `theme.CUSTOMIZE_FIELDS`. `xscale` and `yscale` are **tool arguments**, not presentation (R24): on Customize they override the recorded arguments on replay.

Series overrides recolour the dots and line of a series; the grey median bars and boxes of jitter and bar charts are not series-tagged and keep their style.

## Exports and plotted data

Per figure: preview PNG (`<stem>.png`), `<stem>_full.png`, `.svg`, `.pdf`, `<stem>_data.csv` (the plotted numbers) and `<stem>_provenance.json`. Each file is validated; a failed format is reported and the rest kept. Layout issues that survive one automatic retry (a 1.2x canvas, never smaller text) are recorded, never hidden.

The data CSV has the columns of `plotted_data_frame`; **series and panel names are not in it yet** (R22): the legend and titles can change under Customize, and the CSV stays byte-identical. Map rows to series with the figure.

## Teams card (one per figure)

Adaptive Card 1.5, `msteams.width: "Full"`, the preview image (`allowExpand`, alt text), the subtitle, then actions: **Save PNG** and **Save SVG** (primary); PDF, plot data (CSV) and provenance (JSON) in the overflow menu; **Customize**, **Reset** (from revision 2) and **Refresh downloads** when `ENABLE_FIGURE_CARD_ACTIONS` is on. A footer states the revision and when the links expire (15 minutes). Details: `figure_cards.figure_card`.

- A figure that has a card never appears on the separate download card.
- Customize and Reset reply with a busy card at once and finish in the background; the card is updated in place with `update_activity` on the stored message id (R30, R31). A busy card keeps Save PNG, Save SVG and Refresh, so downloads never vanish.
- Another user, a forged `figure_id`, a stale revision and a duplicate click are refused or answered with a short card (`figure_actions`).

## Regenerating the gallery

```powershell
cd prism_parser-main
python devTools/plot_design/render_gallery.py docs/plot_design/gallery/after
```

It renders every `testing/plot_snapshot.CASES` figure path and five stress cases (long labels, 9 categories, 8 series, missing values, ECx guides) in both profiles, runs `theme.validate_layout` on each image, prints a summary and writes `index.json`. "Before" images come from a checkout of `main` (`--before --root <checkout>/prism_parser-main`; copy `testing/plot_snapshot.py` in first). Publication PNGs are downsized to 1500 px wide for the repository; the layout check runs on the full-size figure.

## Not implemented

Molecule ranking, heatmaps, normalisation, reproducibility plots and comparison charts are outside this design (they live on another branch).
