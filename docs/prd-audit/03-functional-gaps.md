# 03 — Functional gaps

Source: [02 matrix](02-prd-requirements-traceability.md). Every claim below was read in source or reproduced by probe (04).

## A. Missing features (no satisfactory implementation)

| ID | Expected | Reuse | New code | Acceptance | Complexity |
|---|---|---|---|---|---|
| FR-004 | Machine-readable intake report: per table/analysis status, warnings, exclusions, counts, unsupported items | `AnalysisModel.parse_error`, `column_assignment_inferred`, `logger` in analysis.py | `models/report.py` with `IntakeRecord(level, code, file, sheet_id, uid, message)`; `PrismDoc.report: list[IntakeRecord]`; replace 4 `print` calls (data.py:58,76,220,306) and silent `return None` paths (data.py:81,86,95,100) | AT-01, AT-09; probe fixture p6 yields 2 records, not 0 | M |
| FR-011 | Dtype and conversion report | `to_long_format` output | `TableModel.schema_report()` counting numeric / blank / text cells per dataset | Fixture with text cell reports it; no silent coercion | M |
| FR-035 | JSON run manifest | `PrismParser.summarize`, `curve_lookup` metadata | `manifest.py`: inputs (path, size, sha256), version, options, counts, report, outputs; `--manifest` flag on export commands | AT-12 (same inputs → same manifest apart from timestamp) | M |
| FR-038 | API contract tests and deprecation policy | existing frames | `testing/test_contracts.py` with golden column lists for `to_long_format`, `summarize_all_analyses`, `curve_lookup` | Rename of a column fails a test | M |
| FR-019 | More typed analyses | `_REGISTRY` in results.py:151 | One class per validated analysis | Future | L |

## B. Existing features needing improvement

| ID | Deficiency | Remedy |
|---|---|---|
| FR-007 / FR-010 | Combined `RowTitles`+`XData` long export puts row titles in `x` | Rewrite id-var selection in `TableModel.to_long_format` (containers.py:52-75): `x`=`XData` when present, `RowTitles`→`row_title`. Delete the level-reorder workaround in `_review._table_rows` (L137-142) once fixed. Unify the `keep_missing` signature across the four classes |
| FR-014 / FR-026 | Legacy fitted-plot path (`generate_predicted`, `draw_fitted`, `_match_raw`) bypasses equation validation and guesses the raw table | Route `plot_fitted` default through `prepare_fitted`/`plot_prepared_fitted`. Remove `plotting/curves.py:generate_predicted` and the two heuristic fallbacks (plotter.py:587-599). Test: model "Totally different" renders no curve and reports a reason |
| FR-033 | CLI wide export `index=False` drops X (cli.py:65) | `index=True`; flatten MultiIndex columns to `dataset|replicate` |
| FR-034 | `f"{key}.csv"` unsanitized (cli.py:64,150) | `safe_filename()` (reuse `safe_component` rule from base.py:22), collision suffix `-2`, refuse overwrite without `--overwrite` |
| FR-005 | `PrismDoc.concat` overwrites on collision (containers.py:304,312) | Raise `ValueError` listing colliding keys unless labels given; CLI default labels = file stems |
| FR-008 | Inferred replicate layout is silent; blanks dropped by default | Add `column_assignment_inferred` column to long frames; report record; keep `dropna` default but document it |
| FR-001 / FR-032 | No error taxonomy; CLI shows tracebacks | `PrismError` hierarchy + `main()` mapping to exits 2–5 |
| FR-037 | Public API mismatch with PRD example | Export `GroupResolver`, `FitFilter`, `summarize_aggregated_fits`, `AggregationReport` from `prism_extractor`; add `plotting.__all__` |
| FR-016 / FR-018 | Derived values unlabeled; no flag taxonomy | `derived`, `method`, `uncertainty` columns in lookup; `flags` list in the fit audit |
| FR-030 / FR-036 | One fixed save path | `save_figure(fig, path, dpi, format)` helper; CLI `--dpi`; tests for png/svg/pdf |
| FR-031 | 12×8 preview, 48-char truncation | Policy decision (Decision D6 in 07) |
| FR-028 | `MAX_FIGURES=6` cap in a library | Parameterize (`max_figures`, default 6 for the bot) |
| FR-009 | `column_map` keyed by title | Add `dataset_uid` per long row from `column_uids`; make `column_map` UID-keyed internally |

## C. Implemented but insufficiently verified

| ID | Missing evidence | Fixture needed |
|---|---|---|
| FR-002 | Member-count cap, symlink, encrypted, device-name, duplicate-case tests | Zip writer helper (`prism_file` in test_hardening) with `external_attr` / flag bits |
| FR-006 | Cell-by-cell compare for XY with replicates, grouped, one-way | 3 synthetic archives |
| FR-012 | Library-level supported+unsupported coexistence | Archive with NONLINEAR_REGRESSION and SURVIVAL analyses |
| FR-013 | Parsed values vs saved `results.json` | Synthetic `results.json` with known Bottom/Top/HillSlope/IC50/SE/CI/R²/RMSE/AICc |
| FR-020…FR-029 | Plot assertions check figure counts and series data, not rendered legend/axis text | Pixel snapshots are not needed. Assert axis labels, scale, legend entries, line data from `ax` objects |
| FR-032 | No per-command CLI test | `subprocess` or `main(argv)` tests for all 8 commands |

## D. Redundant or overlapping functionality

| Overlap | Evidence | Safe consolidation |
|---|---|---|
| Two fitted-plot pipelines | `plotter.plot_fitted` L132-187 (opt-in) vs `_fitted_groups`, `_predicted`, `_match_raw`, `generate_predicted`, `draw_fitted` | Keep the reviewed pipeline, delete the legacy one. External behavior: the legacy path draws log10 X axes; document the axis change |
| Two summary pipelines | `AnalysisModel.summary_df` (MultiIndex, containers.py:188) vs `PrismPlotter.analysis_summary_df` (flat `estimate.X`) | Keep both (different shapes), but build the flat frame from a shared extractor so SE/CI are read once |
| Equation parameter lookup | `curves._parameter` (case-insensitive) vs `FitFilter.evaluate` (`parameters.get`, exact) vs `generate_predicted` (via `_estimate`) | Use `curves._parameter` everywhere |
| Table key disambiguation | Three loops: data.py:67-73, analysis.py:95-102, 157-163, results.py:129-136 | Extract `unique_key(base, ident, taken)` helper. Pure refactor, behavior-identical |
| `summarize_files` dataset counting vs `summarize_tables` | tables.py:11 and containers.py:266 | Leave: different questions |
