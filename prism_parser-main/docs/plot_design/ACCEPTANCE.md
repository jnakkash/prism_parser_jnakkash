# Plot design acceptance

Branch `feat/teams-figure-design-system-p0`. Design: [PLOT_DESIGN.md](../PLOT_DESIGN.md). The gallery is rendered by `python devTools/plot_design/render_gallery.py docs/plot_design/gallery/after` from `prism_parser-main`; "before" images come from `main` (commit `0e90e13`) through a temporary worktree.

## Acceptance criteria

1. Every figure path renders with the CompanyX theme in both profiles: Teams (8 x 5.5 in, 128 dpi, at most 1024 x 1024 px, under 1 MB) and publication (10 x 7 in, 300 dpi; multi-panel canvases fitted inside 3000 x 2100).
2. `theme.validate_layout` returns no issue for every image: no clipped text, no overlapping annotations, legend inside the page and clear of the data, no text under 10 pt.
3. Titles, subtitles and captions are inside the image, literal and readable; no internal key, UUID or file hash appears in a legend, tick or title.
4. Series keep one colour, marker and line per category across panels and filters; similar colours also differ by marker or line.
5. Long labels wrap or are shortened without overlapping neighbours; at least 7 categories stay readable (split into panels of at most 12).
6. Missing values are not drawn and not replaced; ECx guides are labelled as model-derived.
7. Plotted values are unchanged from `main` (`testing/test_plot_data_regression.py` against the JSON baselines).
8. Tables are never images unless the user asks (`render_table_image_*` cases are that explicit request).

## Gallery

Files are under `docs/plot_design/gallery/`. `after/` holds one PNG per case and profile; `before/` one PNG per case rendered by `main` at 128 dpi (no layout check exists there, so "n/a"). Publication PNGs are committed downsized to 1500 px wide; the pixel size in the line is the size actually rendered and checked before downsizing. A case with several panels has `_1`, `_2` in the name.

Result of `validate_layout` is `ok` (empty) or the issue list.

### After (CompanyX theme)

- `after/plot_raw_teams.png` (teams, rendered 1024x486, committed 1024x486, 56 KB): validate_layout ok
- `after/plot_raw_publication.png` (publication, rendered 3000x1140, committed 1500x570, 124 KB): validate_layout ok
- `after/plot_fitted_teams.png` (teams, rendered 1024x703, committed 1024x703, 101 KB): validate_layout ok
- `after/plot_fitted_publication.png` (publication, rendered 3000x1519, committed 1500x760, 200 KB): validate_layout ok
- `after/plot_summary_1_teams.png` (teams, rendered 1024x921, committed 1024x921, 100 KB): validate_layout ok
- `after/plot_summary_2_teams.png` (teams, rendered 1024x921, committed 1024x921, 100 KB): validate_layout ok
- `after/plot_summary_1_publication.png` (publication, rendered 2910x2095, committed 1500x1080, 227 KB): validate_layout ok
- `after/plot_summary_2_publication.png` (publication, rendered 2910x2095, committed 1500x1080, 227 KB): validate_layout ok
- `after/plot_data_table_1_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 136 KB): validate_layout ok
- `after/plot_data_table_2_teams.png` (teams, rendered 1024x668, committed 1024x668, 89 KB): validate_layout ok
- `after/plot_data_table_1_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 314 KB): validate_layout ok
- `after/plot_data_table_2_publication.png` (publication, rendered 3000x1995, committed 1500x998, 195 KB): validate_layout ok
- `after/plot_data_table_padding50_1_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 131 KB): validate_layout ok
- `after/plot_data_table_padding50_2_teams.png` (teams, rendered 1024x668, committed 1024x668, 87 KB): validate_layout ok
- `after/plot_data_table_padding50_1_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 300 KB): validate_layout ok
- `after/plot_data_table_padding50_2_publication.png` (publication, rendered 3000x1995, committed 1500x998, 189 KB): validate_layout ok
- `after/plot_data_table_no_overlay_1_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 94 KB): validate_layout ok
- `after/plot_data_table_no_overlay_2_teams.png` (teams, rendered 1024x668, committed 1024x668, 62 KB): validate_layout ok
- `after/plot_data_table_no_overlay_1_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 206 KB): validate_layout ok
- `after/plot_data_table_no_overlay_2_publication.png` (publication, rendered 3000x1995, committed 1500x998, 127 KB): validate_layout ok
- `after/plot_data_table_linear_x_1_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 112 KB): validate_layout ok
- `after/plot_data_table_linear_x_2_teams.png` (teams, rendered 1024x668, committed 1024x668, 77 KB): validate_layout ok
- `after/plot_data_table_linear_x_1_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 268 KB): validate_layout ok
- `after/plot_data_table_linear_x_2_publication.png` (publication, rendered 3000x1995, committed 1500x998, 171 KB): validate_layout ok
- `after/plot_fit_parameters_jitter_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 79 KB): validate_layout ok
- `after/plot_fit_parameters_jitter_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 168 KB): validate_layout ok
- `after/plot_fit_parameters_bar_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 86 KB): validate_layout ok
- `after/plot_fit_parameters_bar_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 183 KB): validate_layout ok
- `after/plot_table_fits_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 77 KB): validate_layout ok
- `after/plot_table_fits_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 157 KB): validate_layout ok
- `after/plot_table_ecx_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 83 KB): validate_layout ok
- `after/plot_table_ecx_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 172 KB): validate_layout ok
- `after/plot_table_data_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 59 KB): validate_layout ok
- `after/plot_table_data_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 122 KB): validate_layout ok
- `after/render_table_image_fits_teams.png` (teams, rendered 1023x541, committed 1023x541, 90 KB): validate_layout ok
- `after/render_table_image_fits_publication.png` (publication, rendered 2992x1583, committed 1500x794, 310 KB): validate_layout ok
- `after/render_table_image_ecx_teams.png` (teams, rendered 803x1020, committed 803x1020, 185 KB): validate_layout ok
- `after/render_table_image_ecx_publication.png` (publication, rendered 1650x2097, committed 1500x1906, 796 KB): validate_layout ok
- `after/review_raw_teams.png` (teams, rendered 1024x790, committed 1024x790, 119 KB): validate_layout ok
- `after/review_raw_publication.png` (publication, rendered 3000x1657, committed 1500x828, 193 KB): validate_layout ok
- `after/review_fitted_teams.png` (teams, rendered 1024x819, committed 1024x819, 164 KB): validate_layout ok
- `after/review_fitted_publication.png` (publication, rendered 3000x1726, committed 1500x863, 305 KB): validate_layout ok
- `after/review_parameters_bar_1_teams.png` (teams, rendered 1024x921, committed 1024x921, 125 KB): validate_layout ok
- `after/review_parameters_bar_2_teams.png` (teams, rendered 1024x921, committed 1024x921, 124 KB): validate_layout ok
- `after/review_parameters_bar_3_teams.png` (teams, rendered 1024x921, committed 1024x921, 125 KB): validate_layout ok
- `after/review_parameters_bar_4_teams.png` (teams, rendered 1024x921, committed 1024x921, 137 KB): validate_layout ok
- `after/review_parameters_bar_1_publication.png` (publication, rendered 2910x2095, committed 1500x1080, 246 KB): validate_layout ok
- `after/review_parameters_bar_2_publication.png` (publication, rendered 2910x2095, committed 1500x1080, 247 KB): validate_layout ok
- `after/review_parameters_bar_3_publication.png` (publication, rendered 2910x2095, committed 1500x1080, 249 KB): validate_layout ok
- `after/review_parameters_bar_4_publication.png` (publication, rendered 2910x2095, committed 1500x1080, 269 KB): validate_layout ok
- `after/review_parameters_jitter_teams.png` (teams, rendered 1024x921, committed 1024x921, 113 KB): validate_layout ok
- `after/review_parameters_jitter_publication.png` (publication, rendered 2910x2095, committed 1500x1080, 232 KB): validate_layout ok
- `after/review_aggregate_mean_teams.png` (teams, rendered 1024x704, committed 1024x704, 52 KB): validate_layout ok
- `after/review_aggregate_mean_publication.png` (publication, rendered 3000x2100, committed 1500x1050, 112 KB): validate_layout ok
- `after/review_aggregate_range_teams.png` (teams, rendered 1024x704, committed 1024x704, 54 KB): validate_layout ok
- `after/review_aggregate_range_publication.png` (publication, rendered 3000x2100, committed 1500x1050, 114 KB): validate_layout ok
- `after/cli_plot_raw_teams.png` (teams, rendered 1024x486, committed 1024x486, 56 KB): validate_layout ok
- `after/cli_plot_raw_publication.png` (publication, rendered 3000x1140, committed 1500x570, 124 KB): validate_layout ok
- `after/cli_plot_fitted_teams.png` (teams, rendered 1024x703, committed 1024x703, 101 KB): validate_layout ok
- `after/cli_plot_fitted_publication.png` (publication, rendered 3000x1519, committed 1500x760, 200 KB): validate_layout ok
- `after/cli_plot_summary_1_teams.png` (teams, rendered 1024x921, committed 1024x921, 100 KB): validate_layout ok
- `after/cli_plot_summary_2_teams.png` (teams, rendered 1024x921, committed 1024x921, 100 KB): validate_layout ok
- `after/cli_plot_summary_1_publication.png` (publication, rendered 2910x2095, committed 1500x1080, 227 KB): validate_layout ok
- `after/cli_plot_summary_2_publication.png` (publication, rendered 2910x2095, committed 1500x1080, 227 KB): validate_layout ok
- `after/stress_long_labels_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 87 KB): validate_layout ok
- `after/stress_long_labels_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 184 KB): validate_layout ok
- `after/stress_many_categories_teams.png` (teams, rendered 1024x668, committed 1024x668, 55 KB): validate_layout ok
- `after/stress_many_categories_publication.png` (publication, rendered 3000x1995, committed 1500x998, 110 KB): validate_layout ok
- `after/stress_many_series_teams.png` (teams, rendered 1024x668, committed 1024x668, 102 KB): validate_layout ok
- `after/stress_many_series_publication.png` (publication, rendered 3000x1995, committed 1500x998, 217 KB): validate_layout ok
- `after/stress_missing_values_1_teams.png` (teams, rendered 1024x1024, committed 1024x1024, 94 KB): validate_layout ok
- `after/stress_missing_values_2_teams.png` (teams, rendered 1024x668, committed 1024x668, 62 KB): validate_layout ok
- `after/stress_missing_values_1_publication.png` (publication, rendered 2100x2100, committed 1500x1500, 205 KB): validate_layout ok
- `after/stress_missing_values_2_publication.png` (publication, rendered 3000x1995, committed 1500x998, 127 KB): validate_layout ok
- `after/stress_ecx_guides_teams.png` (teams, rendered 1024x849, committed 1024x849, 174 KB): validate_layout ok
- `after/stress_ecx_guides_publication.png` (publication, rendered 3000x1795, committed 1500x898, 353 KB): validate_layout ok

### Before (`main`)

- `before/plot_raw.png` (1280x512, 43 KB): validate_layout n/a
- `before/plot_fitted.png` (1280x512, 119 KB): validate_layout n/a
- `before/plot_summary_1.png` (1500x800, 81 KB): validate_layout n/a
- `before/plot_summary_2.png` (1500x800, 81 KB): validate_layout n/a
- `before/plot_data_table.png` (1500x915, 208 KB): validate_layout n/a
- `before/plot_data_table_padding50.png` (1500x915, 194 KB): validate_layout n/a
- `before/plot_data_table_no_overlay.png` (1500x915, 121 KB): validate_layout n/a
- `before/plot_data_table_linear_x.png` (1500x915, 164 KB): validate_layout n/a
- `before/plot_fit_parameters_jitter.png` (1500x533, 71 KB): validate_layout n/a
- `before/plot_fit_parameters_bar.png` (1500x533, 73 KB): validate_layout n/a
- `before/plot_table_fits.png` (1500x533, 71 KB): validate_layout n/a
- `before/plot_table_ecx.png` (1500x533, 81 KB): validate_layout n/a
- `before/plot_table_data.png` (1500x533, 60 KB): validate_layout n/a
- `before/render_table_image_fits.png` (1408x680, 122 KB): validate_layout n/a
- `before/render_table_image_ecx.png` (1408x1725, 316 KB): validate_layout n/a
- `before/review_raw.png` (1500x400, 130 KB): validate_layout n/a
- `before/review_fitted.png` (1500x400, 305 KB): validate_layout n/a
- `before/review_parameters_bar.png` (1500x800, 47 KB): validate_layout n/a
- `before/review_parameters_jitter.png` (1500x800, 55 KB): validate_layout n/a
- `before/review_aggregate_mean.png` (1024x768, 33 KB): validate_layout n/a
- `before/review_aggregate_range.png` (1024x768, 33 KB): validate_layout n/a
- `before/cli_plot_raw.png` (1280x512, 43 KB): validate_layout n/a
- `before/cli_plot_fitted.png` (1280x512, 119 KB): validate_layout n/a
- `before/cli_plot_summary_1.png` (1500x800, 81 KB): validate_layout n/a
- `before/cli_plot_summary_2.png` (1500x800, 81 KB): validate_layout n/a
- `before/stress_long_labels.png` (1500x533, 61 KB): validate_layout n/a
- `before/stress_many_categories.png` (940x537, 28 KB): validate_layout n/a
- `before/stress_many_series.png` (870x460, 57 KB): validate_layout n/a
- `before/stress_missing_values.png` (1500x915, 121 KB): validate_layout n/a
- `before/stress_ecx_guides.png` (1500x400, 315 KB): validate_layout n/a

Summary: 76 after images, 30 before images, 0 after images with layout issues.

## Lead inspection

Inspected by the lead (Opus) on 2026-11-24 by looking at the images, not only at the `validate_layout` result.

First pass, at `fb0dd4a`: `validate_layout` reported 0 issues, yet three review figures failed criteria 2 and 5:
- `review_fitted` and `review_raw`: the legend ran past the right edge on flat rows of panels.
- `review_parameters_bar`: 12 diagonal 22-character category labels piled on top of each other; the `*` (SE larger than the estimate) marks overlapped bars.
- `review_parameters_jitter`: neighbouring category labels overlapped; panels were small with large empty space.

The check missed these because it did not look at tick labels. Fixed in two rounds:
- `e184c81`: review grids have at most 2 rows (more panels go to a further figure); the legend sits in a band below the panels; `X (fit)` merges into `X`; the `*` placement is fixed.
- `6d20684`: `validate_layout` now reports overlapping tick labels. Category labels are vertical and wrap at spaces and punctuation (at most 3 lines of 16 characters). A panel holds only as many categories as its labels need, titled "(categories a-b of n)". Legend labels wrap at word boundaries (`wrap_words`). Panel grids are balanced.

Second pass, at `6d20684`: `review_parameters_bar_1..4`, `review_parameters_jitter`, `review_fitted`, `stress_many_categories` and `stress_long_labels` (Teams profile) have no overlapping labels, no mid-word wraps and no legend outside the page. All 76 images pass the extended check.

Third pass, at `6d20684`, found two more problems, both fixed in `979a594`:
- `review_fitted` broke criterion 4: different series in one panel had the same colour and marker. In the third panel, "ARM-A(high)xCD3 · OP2 DNR10" and "MOL-C · OP2 DNR10" were both navy diamonds; the second panel had the same problem with yellow squares. Colours and markers both cycled through 6 entries, so series i and i+6 matched. The marker now moves one step after each full colour cycle. Series that share a colour now differ by marker; a test checks this for `review_fitted` and `review_raw`.
- The library "publication" images were rendered at the Teams width (8 in). They now use the real 10 in publication profile.

A further change in `979a594`: each fit whose standard error is larger than its estimate keeps its own `*` at its own position, instead of one `*n` per category.

Accepted trade-offs and open minor points:
- `review_parameters_bar` is 4 figures of 2 panels (6 + 6 categories each), not 1 figure. That is within `MAX_FIGURES = 6`; the bot truncates past it with a warning.
- Category labels longer than 48 characters are cut with an ellipsis on the figure; the full name stays in the exported data.
- On a log y axis, non-positive values are not drawn and nothing says so; this was already true on `main`. The review gallery's Bottom and HillSlope panels are empty for that reason; see the validation report.
- The yellow (`#F9B104`) and orange (`#FFA60D`) series are close in colour; marker shape tells them apart.
- `review_raw`: a row of 3 panels is flat (about 150 px high in the Teams preview).
- In the `plot_data_table` fixture two series have identical data, so one hides the other. This is the fixture, not a defect.
