# 01 — Repository capability inventory

Audit date: 2026-11-23. Checkout: branch `22Nov2026-edits-JN`, HEAD `f7f2835`. Library under audit: `prism_parser-main/prism_extractor/` (v4.0.0, about 3.7k lines). Bot layer (`app.py`, `ai_agent.py`) is out of PRD scope except where it consumes the library.

## Method and graph state

- Understand-Anything graph `.ua/knowledge-graph.json`: 543 nodes, 1,288 edges, 7 layers. `.ua/meta.json` commit is `0a0ab5b`. `git diff 0a0ab5b HEAD -- '*.py'` is empty, so the graph is current for all code. Not rebuilt.
- Slash commands (`/understand-chat`, `/understand-explain`, `/understand-domain`) were not invoked as commands. Graph file read directly (layer names, node counts). Every capability below was verified by reading the source itself.
- The PRD describes an older snapshot. The current library already fixed many PRD defects (see section "PRD baseline defects already fixed").

## Module map (verified)

| Capability | File | Key symbols |
|---|---|---|
| Orchestration | `prism_extractor/parser.py` | `PrismParser.parse` (L39), `get_summary`, `summarize`, `_build_col_uid_map` (L14) |
| ZIP intake + safety | `extractors/base.py` | `validate_prism_archive` (L33), `safe_component` (L22), `PrismExtractor.extract` (L63), `MAX_ARCHIVE_MEMBERS=20_000`, `MAX_EXPANDED_BYTES=512 MiB` |
| Raw tables | `extractors/data.py` | `DataExtractor._extract_tables` (L30), `_process_data_sheet` (L60), `read_data_sheet` (L78), `_get_column_names` (L186), `_handle_replicates` (L236), `_load_raw_datasets` (L287) |
| Analyses | `extractors/analysis.py` | `AnalysisExtractor._process_analysis` (L44), `_attach_equation_metadata` (L105), `_extract_result_sheets` (L122) |
| Containers | `models/containers.py` | `TableModel.to_long_format` (L37), `XYTableModel`, `GroupedTableModel` (L108), `OneWayTableModel` (L135), `AnalysisModel.summary_df` (L188), `PrismDoc.concat` (L279), `summarize_all_analyses` (L321), `PrismDoc.to_long_format` (L333) |
| Typed results | `models/results.py` | `NonlinearRegressionResults._transform` (L64), `DatasetFit`, `ParameterResult`, `GoodnessOfFit`, `_REGISTRY` (L151, one class), `parse_results` (L159) |
| 4PL calculations | `curves.py` | `_EQUATIONS` (L29, four supported equations), `_equation` (L50), `_hill` (L96), `predict_from_x/y/ecx` (L130/138/148), `sample_saved_curve` (L158), `curve_lookup` (L303), `transform_x_sources` (L259) |
| Summaries | `tables.py` | `summarize_files`, `summary_by_molecule`, `features_by_molecule`, `style_summary_table` |
| Grouping | `plotting/grouping.py` | `GroupResolver` (explicit composite keys, `validate="many_to_one"`) |
| Fit QC | `plotting/quality.py` | `FitFilter.evaluate` (L27, Decimal arithmetic) |
| Aggregation | `plotting/aggregation.py` | `summarize_aggregated_fits` (L34) → `AggregationReport(summary, members, raw)` |
| Plot data prep | `plotting/_review.py` | `prepare_fitted` (L319), `_observations` (L256), `raw_rows` (L165), `reviewed_series` (L109) |
| Plot views | `plotting/_views.py`, `_style.py` | `xy_figures`, `parameter_panels`, `MAX_FIGURES=6` |
| Renderer | `plotting/_sns.py` | Agg backend, `draw_raw`, `draw_fitted` (legacy), `draw_review_xy`, `draw_review_parameters`, `draw_review_aggregate`, `draw_analysis_table` |
| Plot API | `plotting/plotter.py` | `PrismPlotter.plot_raw/plot_fitted/plot_analysis_summary/plot_aggregated/plot_analysis_tables/prepare_fitted/analysis_summary_df/raw_data` |
| Legacy curve | `plotting/curves.py` | `generate_predicted` (unvalidated 4PL), `hue_col` |
| CLI | `cli.py` | `cmd_info/list_tables/list_analyses/export_tables/export_analyses/export_long/plot/merge` |
| Public API | `__init__.py` | 14 names exported. `GroupResolver`, `FitFilter`, `summarize_aggregated_fits` are not exported at package or `plotting` level |
| Packaging | `pyproject.toml`, `.github/workflows/ci-cd.yml` | deps `pandas, pydantic, tabulate`; extras `plot, bot, test, dev, docs`; CI matrix x.xx–x.xx |

PRD Appendix A omits `plotting/_review.py`, `_views.py`, `_style.py` and the legacy `plotting/curves.py`. It needs a refresh.

## Entry points by workflow stage

1. Intake: `PrismParser(path).parse()` → `DataExtractor.extract` → `PrismExtractor.extract` (validate, `mkdtemp`, `extractall`) → `_extract_tables` → `_load_raw_datasets` → `AnalysisExtractor._extract_analyses`. Temp dir removed in `parse` `finally` (L63–66).
2. Normalize: `TableModel.to_long_format`, `PrismDoc.to_long_format`. Index forms: `XData`, `RowTitles`, `(RowTitles, XData)` MultiIndex, `Row`.
3. Saved results: `AnalysisModel.results.fits[name]` → `DatasetFit`.
4. Lookups: `curve_lookup`, `predict_from_*`, `sample_saved_curve`.
5. Annotate/QC/aggregate: `GroupResolver`, `FitFilter`, `summarize_aggregated_fits`.
6. Visualize: `PrismPlotter` (two paths: opt-in reviewed path via `_review`/`_views`; legacy path via `_fitted_groups`/`draw_fitted`).
7. Export: CLI commands; `DataFrame.to_csv` direct.

## Undocumented in PRD but present

- Result-sheet extraction (`result_tables`) and bounded preview rendering.
- Transform-X (`TRANSFORM_X_CONCENTRATION`, log10) detection and `transform_x_sources` linking.
- Exact replicate counts from dataset `replicates` / `replicate ranges` (data.py L186–209) with `column_assignment_inferred` flag.
- `column_uids` per data column; `origin` tuples for concatenated docs (`_table_origins`, `_analysis_origins`).
- Symbolic model identity check (name + definition) before any prediction (curves.py L50–61).
- `model_comparison` fits rejected as ambiguous equation.
- Hard cap of 6 figures and 25 query points (`_style.py`).
- `extrapolated` flag in `curve_lookup` (observed-range bounds).
- Legacy `.pzf` detection message.
- Bot layer: 20 tools, signed downloads, evidence records. Not in PRD.

## PRD baseline defects already fixed in this checkout

| PRD §4 defect | Current state |
|---|---|
| #1 README obsolete `PrismExtractor` API | README has no `extract_all_tables` / old class usage (grep clean) |
| #2 duplicate table title overwrite within a file | Fixed: `Dose`, `Dose (s2)` (probe, `data.py:60-76`) |
| #4 inferred replicate heuristic | Exact counts used when metadata matches (L150–175). Heuristic stays as fallback, flagged on the table object only |
| #8 numpy undeclared | Still true (`pyproject.toml` lists `tabulate`, not numpy). numpy arrives via pandas |
| #9 missing proprietary fixture | Tests now skip via `local_compat_prism` fixture (`testing/conftest.py`) |
| ZIP safety (FR-002) | Fixed: member-count, expanded-size, name, symlink, encryption, duplicate checks |

Still open from PRD §4: #2 across files (`concat` without labels), #3 `print` + continue, #5 wide export drops X, #6 MultiIndex long format, #7 CLI doc mismatch, #10 placeholder metadata (author is now "CompanyX Therapeutics"; URLs plausible).
