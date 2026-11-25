# 05 — Testing and acceptance

## Test run (executed)

Command, from `prism_parser-main/`: `python -m pytest -p no:cacheprovider -q -x`. Result: **218 passed, 0 failed, 0 skipped, 0 errors** (output was 3 full rows of 72 dots plus 2). Python x.xx on Windows 11 (pyc names show `cpython-313`, pytest 9.0.2). The PRD's collection errors (missing fixture) do not occur. `testing/conftest.py` builds synthetic archives, and the local compatibility file (`testing/File_K.prism`) is present on this machine. `.gitignore:171` excludes `*.prism`, so the 14 real files never reach CI. The coverage command (`pytest --cov`) was not run. **No branch-coverage figure exists.** The PRD target of 90 % is unmeasured.

Test files (collected): about 20 modules in `testing/`. Most test the bot layer (`test_library_bot_integration` 682 lines, `test_runtime_actions`, `test_merge`, `test_hardening`). Library-only: `test_saved_curves`, `test_library_plots`, `test_library_tables`, `test_group_review` (part), `test_result_sheets`, `test_prism_extractor`.

## Acceptance scenarios

| AT | FR | Status | Tests and fixtures | Missing | Change needed |
|---|---|---|---|---|---|
| AT-01 Inventory | 003, 006, 012 | PARTIAL | `test_inventory_partial_success_and_unique_datasets`, `test_table_and_file_summaries_preserve_names_and_unique_ids` (bot + library) | Stable UID listing per table/dataset through the library API; analysis inventory with unsupported class at library level | Report object (FR-004) |
| AT-02 Preserve measurements | 007, 008, 010, 033 | **FAILS for CLI wide** | `test_wide_export_preserves_real_x_values_with_replicate_headers` covers the bot path only | CLI wide CSV (probe: X lost); blanks; round trip to wide | Fix cli.py:65; round-trip test |
| AT-03 MultiIndex | 007, 010 | **FAILS for plain long** | `test_review_xy_uses_xdata_even_when_index_starts_with_row_titles` (plot path), `test_merge_does_not_export_axes_as_y` (bot) | `TableModel.to_long_format` test | Fix containers.py:52-75 |
| AT-04 No overwrite | 005, 009, 034 | **FAILS** (default concat); PASSES with labels | `test_file_merge_keeps_colliding_normalized_labels`, `test_lookup_keeps_same_named_merged_documents_independent`, `test_duplicate_origin_requires_origin_scoped_approval` | Unlabeled concat and CLI merge default | Enforce labels; filename collisions |
| AT-05 Saved-fit lookup | 013, 014, 015 | PARTIAL | `test_saved_hill_midpoint_and_round_trip`, `test_saved_hill_rejects_invalid_targets`, `test_scientific_predictions_require_supported_equation…` pass. Reference values are self-consistent (round trip), not independently computed | Independent analytic reference; legacy-path rejection of unsupported equation | Add analytic EC90 table test; remove legacy path |
| AT-06 Fit QC | 017, 018 | PASSES (FR-017 part) | `test_fit_review_retains_exclusions_and_reports_reasons`, threshold equality, decimal CI | Report columns per PRD x.xx (flags) | FR-018 |
| AT-07 Grouped aggregation | 023, 029 | PASSES | `test_aggregate_members_equal_weight_and_missing_counts`, `test_aggregate_range_is_separate_from_mean` | Hand-computed numeric golden for SD/median | Optional |
| AT-08 Static figures | 025-031 | PARTIAL | `test_grouped_plots_*`, `test_parameter_jitter_median_and_high_se`, `test_plot_analysis_tables_renders_saved_values` | Assertions on rendered legend text, axis labels, scale; SVG/PDF save; CLI `plot` | Figure-property tests; CLI plot tests |
| AT-09 Unsupported content | 012 | PARTIAL | `test_inventory_partial_success…` asserts "No result model registered" | Library-level coexistence | One test |
| AT-10 Invalid file security | 001, 002 | PARTIAL | traversal, size budget, legacy pzf tests | Truncated ZIP, malformed JSON, symlink, encrypted, member cap; temp-dir cleanup assertion; non-zero CLI status | Parametrized tests + CLI exit map |
| AT-11 Clean install | 037 | NOT RUN | CI installs `.[bot,test,plot]` on x.xx-x.xx (ci-cd.yml) | A clean-venv `pip install .` (no extras) import check; core install excludes numpy declaration; README snippets executed | Add CI job; declare numpy |
| AT-12 Reproducibility | 035 | NOT TESTED | none | Same input twice → identical CSV; manifest | After FR-035 |

## Fixture gaps

1. A committed generator for synthetic archives covering XY/grouped/one-way, replicates (even, uneven, absent), combined axes, duplicate titles, blanks, text cells, saved NLR `results.json`, unsupported analysis, malformed JSON, truncated ZIP.
2. A numeric oracle for 4PL (closed-form EC10/50/90 for chosen parameters).
3. CLI fixtures (tmp files + `main(argv)` or subprocess).

## Nonfunctional status

| Item | Status | Evidence |
|---|---|---|
| Python ≥ x.xx matrix | CI defined for x.xx-x.xx; only x.xx run here | ci-cd.yml; `requires-python` |
| mypy config targets Python 3.8 | Inconsistent with ≥ 3.10 | pyproject.toml `[tool.mypy] python_version = "3.8"` |
| Deps | `numpy` undeclared (transitive via pandas) | pyproject.toml:42-46 |
| Coverage gate | None in CI (`--cov` prints only) | ci-cd.yml |
| Performance benchmark | None | — |
| Temp-file cleanup | `parse` `finally` (parser.py:63-66); `extract()` cleans on error (base.py:82-89). No test asserts it | READ |
| Determinism | `Path.iterdir()` order in `_extract_analyses` (analysis.py:40) and `glob` in `_load_raw_datasets` are filesystem-ordered, not sorted | READ. Risk for AT-12; `result_sheets` use `sorted` (analysis.py:132) |
| Logging | `logging` in analysis.py only; four `print` in data.py | READ |
| Docs | docs/CLI.md `list-tables` text says sheet IDs; prints keys | docs/CLI.md:77 |
