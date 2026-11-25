# Prism Parser PRD Release 0.2 Reliability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the P0 gaps found in the PRD audit (silent data loss, wrong long-format X, unsafe fitted-plot path, overwrite on merge/export, no error taxonomy) with test-first changes to the `prism_extractor` library and CLI.

**Architecture:** Extend existing modules. Add four small modules (`errors.py`, `models/report.py`, `export.py`, `testing/fixtures.py`). Fix `TableModel.to_long_format` once and delete the workaround and the legacy fitted-plot pipeline. The CLI gets a `main(argv) -> int` that maps `PrismError` to exit codes.

**Tech Stack:** Python 3.10+, pandas, pydantic v2, matplotlib/seaborn (Agg, static only), pytest. No Plotly.

**Spec:** `docs/prd-audit/07-proposed-architecture.md` (decisions D1–D8, approved by the user), `docs/prd-audit/06-implementation-roadmap.md` (Release 0.2, WS0–WS5), evidence in `docs/prd-audit/02-prd-requirements-traceability.md` and `04-scientific-integrity-audit.md`. D9 (manifest) is deferred to 0.3 and is not in this plan.

## Global Constraints

- Work from `prism_parser-main/`. Run tests with `python -m pytest -p no:cacheprovider -q`. Baseline: **218 passed, 0 failed**. Each task ends with the full suite green (a task may edit an existing test only where this plan names it).
- Python ≥ 3.10 syntax, `pathlib.Path`, Black line length 88, isort profile black.
- Never refit data. Never invent a curve for an unsupported saved equation. No Plotly or browser charts.
- Library code must not call `print`. Use `IntakeRecord` (Task 3) or `logging`.
- New exceptions subclass `ValueError` so existing `pytest.raises(ValueError, match=...)` tests keep passing. Messages keep their current wording (`unsafe`, `expanded`, `legacy ... pzf`, `document.json`).
- Exit codes (PRD §8): 0 ok, 2 bad arguments or missing input file, 3 invalid or unreadable Prism structure, 4 unsupported operation, 5 export or filesystem error.
- Commit per task, conventional commits (`fix:`, `feat:`, `test:`, `docs:`). Every commit message ends with the line `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Real `.prism` files are gitignored. All new tests use synthetic archives from `testing/fixtures.py`.
- After the last task, update repo memory and refresh the Understand-Anything graph (Task 9), per root `AGENTS.md`.

## Review Focus

1. A sheet declared in `document.json` whose `data/` folder is missing entirely: expect a report record, no crash, empty `tables`, and `strict=True` raises `PrismError` (Task 3).
2. Titles hostile to filenames (`CON`, `..`, trailing dot or space, 300 characters, `A/B: dose`) and two titles that sanitize to the same name: expect unique files, no crash, no overwrite (Tasks 5, 6).
3. `PrismDoc.concat` with duplicated labels, or the same document twice with no labels: expect `ValueError` naming the colliding key (Task 5).
4. Fitted plot with a zero or negative concentration on a log X axis: expect a figure or `None`, never an exception (Task 7).
5. A combined row-title + X table with a blank X cell or text X: expect no exception, row dropped by default, kept with `keep_missing=True` (Task 4).

---

## File structure

| File | Responsibility |
|---|---|
| `testing/fixtures.py` (create) | Synthetic `.prism` archive builder and saved-regression JSON builder |
| `prism_extractor/errors.py` (create) | `PrismError` hierarchy with `code`, `exit_code`, `path` |
| `prism_extractor/models/report.py` (create) | `IntakeRecord` dataclass |
| `prism_extractor/export.py` (create) | `safe_filename`, `default_labels`, `flatten_columns`, `write_csv` |
| `prism_extractor/extractors/base.py`, `data.py`, `analysis.py`, `parser.py` (modify) | Raise typed errors, record instead of print/silent skip |
| `prism_extractor/models/containers.py` (modify) | Long-format contract, `PrismDoc.report`, `concat` collision check |
| `prism_extractor/plotting/plotter.py`, `_review.py`, `_sns.py`, `curves.py`, `_views.py`, `_style.py` (modify) | Retire legacy fitted path; caps and preview parameters |
| `prism_extractor/cli.py` (modify) | `main(argv) -> int`, exit codes, safe exports |
| `prism_extractor/__init__.py`, `plotting/__init__.py`, `pyproject.toml`, `.github/workflows/ci-cd.yml` (modify) | API exports, numpy, mypy target, clean-install job |

---

### Task 1: Synthetic fixtures and fidelity tests (WS0; FR-002, 006, 012, 013, 039)

**Files:**
- Create: `testing/fixtures.py`, `testing/test_extraction_fidelity.py`, `testing/test_archive_safety.py`

**Interfaces:**
- Produces (used by every later task):
  - `make_prism(path: Path, *, sheets: dict[str, dict], sets: dict[str, dict], tables: dict[str, str], titles: dict[str, str] | None = None, analyses: dict[str, dict] | None = None, extra_members: list[tuple[str | ZipInfo, str]] | None = None) -> Path`. `sheets` maps sheet id to the `table` dict of `sheet.json` (`uid`, `xDataSet`, `rowTitlesDataSet`, `dataSets`). `sets` maps dataset uid to its JSON. `tables` maps table uid to CSV text. `titles` maps sheet id to title (default: the id). `analyses` maps analysis id to `{"parameters": dict, "sheet": dict, "results": dict | None}`.
  - `nlr_results(col_title: str, col_uid: str, *, bottom: float, top: float, slope: float, ic50: float, se: float | None = x.xx, r2: float = x.xx, rmse: float = x.xx, aicc: float = x.xx) -> dict` returning a `results.json` body with one model.
  - `nlr_parameters(name: str = "[Inhibitor] vs. response -- Variable slope", definition: str = "Y=Bottom + (Top-Bottom)/(1+(IC50/X)^HillSlope)") -> dict` returning `parameters.json` with `analysisClass` `NONLINEAR_REGRESSION`.

- [ ] **Step 1: Implement `testing/fixtures.py`** with the three functions above. Use `zipfile.ZipFile(path, "w")`. Layout: `document.json` (`creator`, `sheets.data`, `sheetAttributesMap`), `data/sheets/<id>/sheet.json`, `data/sets/<uid>.json`, `data/tables/<uid>/data.csv`, `analyses/<id>/{parameters,sheet,results}.json`. Match the shapes read in `extractors/analysis.py:44-102` and `models/results.py:64-147` (`content.models[model_id].id.col.{title,uid}`, `value.status`, `value.equation.<rep>.value`, `value.parameters.<name>.<rep>.value.{estimate,se,ci.{level,lower,upper}}`, `value.goodnessOfFit.{df,r2.<rep>.value,adjR2,rmse,aicc,ss.<rep>.value,syx}`, `content.status.error`).
- [ ] **Step 2: Write `testing/test_extraction_fidelity.py`** with these tests (all pass on current code):
  - `test_xy_replicates_cell_by_cell`: sets `A` (`{"title":"A","replicates":[{},{}]}`) and `B` (`{"title":"B","replicates":[{}]}`), CSV `"1,10,11,20\n2,12,13,21\n"`. Assert `doc.tables[title].data.columns.tolist() == [("A","Rep_1"),("A","Rep_2"),("B","Rep_1")]`, `data.to_numpy().tolist() == [[10,11,20],[12,13,21]]`, `data.index.tolist() == [1,2]`, `table.column_assignment_inferred is False`.
  - `test_grouped_table_keeps_row_titles_and_values`: no `xDataSet`, `rowTitlesDataSet` set, CSV `"g1,5,6\ng2,7,8\n"`. Assert `isinstance(table, GroupedTableModel)`, `data.index.name == "RowTitles"`, values `[[5,6],[7,8]]`.
  - `test_one_way_table_default_index`: CSV `"5,6\n7,8\n"`, no axes. Assert `isinstance(table, OneWayTableModel)`, `data.index.name == "Row"`.
  - `test_saved_regression_values_match_results_json`: build with `nlr_results("Drug","d1",bottom=1,top=101,slope=x.xx,ic50=x.xx,se=x.xx,r2=x.xx,rmse=x.xx,aicc=x.xx)`. Assert on `fits["Drug"]`: `status`, `parameters["IC50"].estimates == [x.xx]`, `.se == [x.xx]`, Bottom/Top/HillSlope estimates, `goodness_of_fit.r2 == x.xx`, `.rmse == x.xx`, `.aicc == x.xx`.
  - `test_unsupported_analysis_coexists_with_supported`: second analysis with `parameters={"analysisClass":"SURVIVAL"}` and `results={"content":{}}`. Assert supported analysis `results is not None`; survival `results is None`, `"No result model registered" in parse_error`, `raw_results == {"content":{}}`.
- [ ] **Step 3: Write `testing/test_archive_safety.py`**, parametrized over hostile archives built with `make_prism(..., extra_members=...)`: `("../outside","x")`, a `ZipInfo("link")` with `external_attr = 0o120777 << 16` (symlink), a `ZipInfo("enc.txt")` with `flag_bits = 0x1`, `("CON.txt","x")`, `("a.txt","1")` plus `("A.txt","2")`. Each: `pytest.raises(ValueError, match="(?i)unsafe")`. Add `test_member_count_cap` (monkeypatch `base.MAX_ARCHIVE_MEMBERS = 1`, match `(?i)too many`) and `test_temp_dir_removed_after_success_and_failure` (monkeypatch `tempfile.mkdtemp` in `prism_extractor.extractors.base` to record paths; assert none exist after a good parse and after a hostile one).
- [ ] **Step 4: Run** `python -m pytest testing/test_extraction_fidelity.py testing/test_archive_safety.py -v`. Expected: all PASS (these pin current good behavior). If one fails, the failure is a real defect: stop and report it, do not weaken the test.
- [ ] **Step 5: Run the full suite.** Expected: 218 + new, 0 failed.
- [ ] **Step 6: Commit** `test: add synthetic archive fixtures and fidelity and archive-safety tests`.

---

### Task 2: Typed errors (D4 library half; FR-001)

**Files:**
- Create: `prism_extractor/errors.py`, `testing/test_errors.py`
- Modify: `prism_extractor/extractors/base.py:33-89`

**Interfaces:**
- Produces: `class PrismError(ValueError)` with class attrs `code: str`, `exit_code: int` and instance attr `path: str | None`; constructor `PrismError(message: str, *, path: str | None = None)`. Subclasses: `InvalidArchiveError` (`code="invalid_archive"`, `exit_code=3`), `MalformedDocumentError` (`"malformed_document"`, 3), `UnsupportedOperationError` (`"unsupported_operation"`, 4), `ExportError` (`"export_error"`, 5).

- [ ] **Step 1: Write failing `testing/test_errors.py`:**
  - `test_non_zip_raises_invalid_archive`: text file `x.prism` → `InvalidArchiveError`, `exc.code == "invalid_archive"`, `exc.exit_code == 3`, `exc.path` ends with `x.prism`.
  - `test_missing_document_json`: ZIP with only `a.txt` → `InvalidArchiveError`, message contains `document.json`.
  - `test_malformed_document_json`: ZIP whose `document.json` is `{not json` → `MalformedDocumentError`, code `malformed_document`.
  - `test_errors_are_value_errors`: each class `issubclass(cls, ValueError)`.
- [ ] **Step 2: Run** them: expected FAIL (`ImportError: prism_extractor.errors`).
- [ ] **Step 3: Implement `errors.py`**, then in `base.py`: `validate_prism_archive` raises `InvalidArchiveError` (keep message text). `PrismExtractor.extract` converts `zipfile.BadZipFile` to `InvalidArchiveError` (keep the legacy-PZF wording), `json.JSONDecodeError` and pydantic `ValidationError` on `document.json` to `MalformedDocumentError`, and fills `exc.path = str(self.prism_file)` on any `PrismError` that has none, before the existing cleanup and re-raise.
- [ ] **Step 4: Run** `python -m pytest testing/test_errors.py testing/test_hardening.py -q`. Expected: PASS.
- [ ] **Step 5: Full suite green, then commit** `feat: typed Prism errors with codes and exit codes`.

---

### Task 3: Intake report (D1, WS2; FR-004, 008)

**Files:**
- Create: `prism_extractor/models/report.py`, `testing/test_intake_report.py`
- Modify: `prism_extractor/models/__init__.py`, `models/containers.py` (`PrismDoc`), `extractors/base.py`, `extractors/data.py:30-306`, `extractors/analysis.py`, `parser.py`

**Interfaces:**
- Consumes: `PrismError` (Task 2), `make_prism` (Task 1).
- Produces:
  - `@dataclass(frozen=True) class IntakeRecord: level: Literal["info","warning","error"]; code: str; message: str; source_file: str | None = None; sheet_id: str | None = None; uid: str | None = None`.
  - `PrismDoc.report: list[IntakeRecord]` (default empty list).
  - `PrismExtractor.records: list[IntakeRecord]` (set in `__init__`) and `PrismExtractor._note(level, code, message, *, sheet_id=None, uid=None) -> None`.
  - `PrismParser(prism_file: str, *, strict: bool = False)`. With `strict=True`, `parse()` raises `MalformedDocumentError` listing the codes if any record has `level == "error"`.
  - Record codes: `sheet_bad_id`, `sheet_missing_json`, `sheet_bad_uid`, `sheet_missing_csv`, `sheet_unreadable`, `document_sheets_unreadable`, `dataset_unreadable`, `layout_inferred` (warning), `analysis_unsupported` (info, set when `parse_error` is set).

- [ ] **Step 1: Write failing `testing/test_intake_report.py`:**
  - `test_skipped_sheets_are_reported_not_silent`: sheets `s1` with table uid `"../evil"` and `s2` with uid `"missing"` (no CSV). `doc = PrismParser(p).parse()`. Assert `doc.tables == {}`, codes `{"sheet_bad_uid","sheet_missing_csv"}` are in `[r.code for r in doc.report]`, each with the right `sheet_id`, and `capsys.readouterr().out == ""`.
  - `test_sheet_folder_missing_entirely`: `document.json` lists sheet `s1` but archive has no `data/` → record `sheet_missing_json`, no exception.
  - `test_strict_raises_on_error_records`: same archive, `PrismParser(p, strict=True).parse()` raises `PrismError`; message contains `sheet_bad_uid`.
  - `test_inferred_layout_is_warned`: fixture CSV `"1,3,4\n2,5,6\n"` with one dataset and no replicate metadata → one `layout_inferred` warning with `sheet_id` set.
  - `test_unsupported_analysis_is_info`: SURVIVAL analysis → `analysis_unsupported` record, level `info`.
  - `test_clean_file_has_no_error_records`: `sample_prism` fixture from `conftest.py` → no record with level `error`.
- [ ] **Step 2: Run:** expected FAIL.
- [ ] **Step 3: Implement.** Replace the four `print` calls (`data.py:58,76,220,306`) and each silent `return None` in `read_data_sheet` (`data.py:80-100`) with `_note(...)`. `_extract_tables` handles a missing `data/sheets/<id>` as `sheet_missing_json` (read_data_sheet already returns None there). Record `layout_inferred` when `column_assignment_inferred` is true. In `parser.parse`, share one list: `analysis_extractor.records = data_extractor.records`, and `sheets.records = self.records` in `AnalysisExtractor._extract_analyses`; copy into `document.report` with `source_file` set to the file name; record `analysis_unsupported` in `_process_analysis`. Strict check at the end of `parse`. `PrismDoc.concat` extends `merged.report` with each doc's records.
- [ ] **Step 4: Run** the new tests and the full suite. Expected: PASS, no output on stdout from library code (`grep -rn "print(" prism_extractor --include=*.py` shows only `cli.py`).
- [ ] **Step 5: Commit** `feat: intake report with strict mode replaces silent skips and print`.

---

### Task 4: Long-format contract (D2, WS1; FR-007, 008, 010)

**Files:**
- Create: `testing/test_long_format.py`
- Modify: `prism_extractor/models/containers.py:37-158`, `prism_extractor/plotting/_review.py:135-162`

**Interfaces:**
- Produces: all four classes expose `to_long_format(self, *, keep_missing: bool = False) -> pd.DataFrame`. Columns: `sheet_id`, `x` (measured X, `XData` when the table has one), `row_title` (only when the table has row titles), `dataset` (or the MultiIndex level names, e.g. `Dataset`, `Replicate`), `col_uid` (when known), `y`, `layout_inferred: bool`. `GroupedTableModel` additionally keeps `group` equal to `row_title` for one release and has no `x`.

- [ ] **Step 1: Write failing `testing/test_long_format.py`** (use `make_prism`):
  - `test_combined_axes_x_is_measured_x`: CSV `"a,1,5\nb,2,6\n"`, `xDataSet` + `rowTitlesDataSet`. Assert `long["x"].tolist() == [1,2]`, `long["row_title"].tolist() == ["a","b"]`, `"XData" not in long.columns`.
  - `test_plain_xy_columns`: single dataset, CSV `"1,3\n2,5\n"`. Assert `set(long.columns) == {"sheet_id","x","dataset","col_uid","y","layout_inferred"}`.
  - `test_blank_cells_follow_keep_missing`: CSV `"1,\n2,5\n"`. Default → 1 row. `keep_missing=True` → 2 rows, first `y` is NaN.
  - `test_layout_inferred_flag`: `sample_prism` (inferred) → `long.layout_inferred.all()`. Exact-replicate fixture from Task 1 → `not long.layout_inferred.any()`.
  - `test_all_table_classes_accept_keep_missing`: grouped and one-way fixtures call `to_long_format(keep_missing=True)` without error; grouped has `group == row_title`.
  - `test_blank_or_text_x_does_not_raise` (Review Focus 5): combined-axes CSV `"a,,5\nb,text,6\n"` → no exception; default drops rows with missing `x` or `y`.
- [ ] **Step 2: Run:** expected FAIL.
- [ ] **Step 3: Implement.** In `TableModel.to_long_format` choose id vars as follows: MultiIndex containing `XData` → rename `XData`→`x`, `RowTitles`→`row_title`; other MultiIndex or single index → current behavior. Add `layout_inferred = self.column_assignment_inferred`. Add the `keep_missing` parameter to `GroupedTableModel` and `OneWayTableModel` (their missing-value rule: drop on `y` only when `keep_missing` is false). Delete the level-reorder block in `_review._table_rows` (`_review.py:137-142`) since `x` is now correct.
- [ ] **Step 4: Run** new tests, then the full suite. If an existing test asserts the old combined-axes `x`/`XData` meaning (`test_merge.py::test_merge_does_not_export_axes_as_y`, `test_library_plots.py::test_review_xy_uses_xdata_even_when_index_starts_with_row_titles`), change only the assertion that encodes the old meaning and keep its intent.
- [ ] **Step 5: Commit** `fix: long format uses measured X for combined row-title axes`.

---

### Task 5: Export and merge safety (D5, WS3; FR-005, 009, 034)

**Files:**
- Create: `prism_extractor/export.py`, `testing/test_export.py`
- Modify: `prism_extractor/models/containers.py:279-319`

**Interfaces:**
- Produces in `export.py`:
  - `safe_filename(key: str, taken: set[str], suffix: str = ".csv") -> str` (adds the chosen name to `taken`).
  - `default_labels(files: Sequence[str]) -> list[str]` (file stems; duplicates become `stem`, `stem-2`, …).
  - `flatten_columns(df: pd.DataFrame) -> pd.DataFrame` (MultiIndex columns joined with `"|"`).
  - `write_csv(df: pd.DataFrame, out_dir: Path, key: str, taken: set[str], *, overwrite: bool = False, index: bool = False) -> Path` raising `ExportError` if the file exists and `overwrite` is false.

- [ ] **Step 1: Write failing `testing/test_export.py`:**
  - `test_safe_filename_cases`: `"A/B: dose"` → no `/` or `:`; `"CON"` → not a Windows device name; `".."` → non-empty and not `..`; `"name. "` has no trailing dot or space; a 300-character key is ≤ 120 characters before the suffix; keys `"x?"` and `"x*"` give two different names (`x_.csv`, `x_-2.csv`); every result ends in `.csv` and is a `safe_component`-valid single path component.
  - `test_default_labels_dedupe`: `["a/s.prism","b/s.prism","c/t.prism"]` → `["s","s-2","t"]`.
  - `test_flatten_columns`: columns `[("A","Rep_1"),("A","Rep_2")]` → `["A|Rep_1","A|Rep_2"]`.
  - `test_write_csv_refuses_overwrite`: second write of the same key → `ExportError` (code `export_error`); with `overwrite=True` succeeds.
  - `test_concat_collision_raises`: `PrismDoc.concat([d, d])` → `ValueError` whose message names the table key and mentions `labels`. `PrismDoc.concat([d, d], ["a","a"])` → `ValueError`. `PrismDoc.concat([d, d], ["a","b"])` keeps both tables and `_table_origins`.
- [ ] **Step 2: Run:** expected FAIL.
- [ ] **Step 3: Implement.** `safe_filename`: reuse `safe_component` from `extractors/base.py`; replace each character in `/\:*?"<>|` and control characters with `_`, strip trailing dots and spaces, prefix `_` for device names or empty/dot names, truncate to 120, then append `-2`, `-3`… until not in `taken`. `PrismDoc.concat`: before storing a table or analysis under `key`, raise `ValueError(f"Duplicate table key {key!r}. Pass distinct labels.")` (analyses the same) if `key` already exists. Keep the existing origin bookkeeping.
- [ ] **Step 4: Run** new tests and the full suite. If a bot test relied on silent overwrite, report it instead of editing it.
- [ ] **Step 5: Commit** `fix: concat and export refuse silent overwrite, safe filenames`.

---

### Task 6: CLI errors, exit codes, safe exports (D4 CLI half; FR-001, 032, 033, 034, 036)

**Files:**
- Create: `testing/test_cli.py`
- Modify: `prism_extractor/cli.py` (the console script entry point `prism_extractor.cli:main` already exits with the returned int)

**Interfaces:**
- Consumes: `PrismError`, `export` helpers, `PrismParser` report.
- Produces: `main(argv: list[str] | None = None) -> int`; `if __name__ == "__main__": sys.exit(main())`. New flag `--overwrite` on `export-tables` and `merge --export-tables`. `merge` uses `default_labels(files)` when `--labels` is absent. Errors print `prism: error [<code>]: <message>` plus ` (<path>)` when known, to stderr, with no traceback.

- [ ] **Step 1: Write failing `testing/test_cli.py`** calling `main([...])` with `capsys` and `tmp_path` (use `sample_prism` and `make_prism` fixtures):
  - `test_info_and_lists_exit_zero`: `info`, `list-tables`, `list-analyses` return 0; `info` stdout contains `tables: 1`.
  - `test_wide_export_keeps_x_and_replicate_headers`: `export-tables f --output out` → single CSV, first line `XData,Signal|Rep_1,Signal|Rep_2`, second line `1,3,4`. (Replaces the lost-X defect.)
  - `test_long_export_has_provenance_columns`: `export-tables --format long` header contains `sheet_id,x,Dataset,Replicate,col_uid,y,layout_inferred` in some order; assert as a set.
  - `test_hostile_title_exports_one_safe_file`: title `A/B: dose` → return 0, exactly one `.csv` in `out`.
  - `test_colliding_titles_get_unique_files`: two sheets whose titles sanitize to the same name → `x.csv` and `x-2.csv`.
  - `test_existing_file_requires_overwrite`: second run returns 5, stderr contains `export_error`; with `--overwrite` returns 0.
  - `test_bad_input_exit_codes`: non-ZIP file → returns 3, stderr contains `invalid_archive`, no `Traceback`; missing file → returns 2.
  - `test_plot_without_fits_returns_unsupported`: `plot f --type fitted` on `sample_prism` → returns 4, stderr contains `unsupported_operation`.
  - `test_merge_default_labels_keep_both_files`: merge the same file twice with `--export-long merged.csv` → returns 0; CSV has 2× the rows of a single `export-long`; `table_source` values start with `sample/` and `sample-2/`.
  - `test_export_analyses_and_long_smoke`: both return 0 and create files.
- [ ] **Step 2: Run:** expected FAIL.
- [ ] **Step 3: Implement.** `main` parses with `build_parser().parse_args(argv)` (argparse errors already exit 2), runs `args.func(args)` inside `try`; map `PrismError` → `exc.exit_code`, `FileNotFoundError` → 2, other `OSError` → 5, after printing the message. Wide export: `write_csv(flatten_columns(table.data), out, key, taken, index=True, overwrite=args.overwrite)`; long export: `write_csv(table.to_long_format(), …, index=False)`. `plot`: if the plotter returns `None`, raise `UnsupportedOperationError("No fitted curves or data to plot")`. Keep `ImportError` for missing plot dependency printing its message and returning 1. Update `docs`-visible help text: `--output` "as .png, .svg or .pdf".
- [ ] **Step 4: Run** `python -m pytest testing/test_cli.py -v` then the full suite.
- [ ] **Step 5: Commit** `fix: CLI exit codes, safe exports with X index, default merge labels`.

---

### Task 7: Retire the unguarded fitted-plot path (D3, WS4; FR-014, 026, 036)

**Files:**
- Create: `testing/test_fitted_path.py`
- Modify: `prism_extractor/plotting/plotter.py:132-187,494-600`, `plotting/curves.py` (remove `generate_predicted`, keep `hue_col`), `plotting/_sns.py` (remove `draw_fitted`), `testing/test_saved_curves.py:102-104`, `testing/test_library_tables.py:246-298`

**Interfaces:**
- Consumes: `PrismPlotter.prepare_fitted(source, analysis=None, *, xlim=None, ecx=None, ...) -> FittedPlotData`, `plot_prepared_fitted(data, *, show_raw=True, xlim=None, ylim=None)`.
- Produces: `PrismPlotter.plot_fitted(source, analysis=None, *, ...)` always uses the reviewed pipeline. Same signature. Returns `None` when there is nothing to draw.

- [ ] **Step 1: Write `testing/test_fitted_path.py`:**
  - `test_unsupported_equation_draws_no_curve`: build a document like `_document` in `test_library_plots.py` but with `fit.model_name = "Totally different model"`. `PrismPlotter().plot_fitted(doc)` is `None`; `PrismPlotter().prepare_fitted(doc).audit.fit_reason.iloc[0]` contains `Unsupported`.
  - `test_supported_default_call_draws_one_curve_and_points`: `_document(40)` → figure; `len(fig.axes[0].lines) == 1`; `fig.axes[0].collections` non-empty.
  - `test_unlinked_fit_draws_nothing_and_says_why`: analysis with `input_tables=[]`, no `input_dataset_ids` → `plot_fitted` is `None`; audit reason is `No unique linked input table and dataset`.
  - `test_log_axis_with_zero_concentration_does_not_raise` (Review Focus 4): raw X includes `0`; `PrismPlotter(xscale="log").plot_fitted(doc)` returns a figure or `None`.
  - `test_cli_plot_fitted_unsupported_model_returns_4`: archive with a saved fit whose model name is unsupported (use `nlr_parameters(name="Totally different model")`); `main(["plot", f, "--type", "fitted", "--output", out])` returns 4 and writes no file.
- [ ] **Step 2: Run:** `test_unsupported_equation_draws_no_curve` FAILS (curve is drawn today).
- [ ] **Step 3: Implement.** In `plot_fitted`: drop the opt-in condition; always `data = self.prepare_fitted(...)`, keep the `TableModel` + `AnalysisModel` wrapping branch, then `return self.plot_prepared_fitted(data, show_raw=show_raw, xlim=xlim, ylim=ylim)`. Delete `_fitted_groups`, `_predicted`, `_match_raw`, `generate_predicted`, `_sns.draw_fitted` and unused imports. Leave `hue_col` and `plot_raw`/summary code untouched.
- [ ] **Step 4: Update the two legacy tests.** `test_saved_curves.py:102-104`: delete the three `legacy` lines (the guarded rejections above them stay). `test_library_tables.py::test_fitted_plot_matches_same_title_fits_by_raw_dataset_id`: remove the `legacy` parameter case `(False, None, False, True)` and the `legacy` variable. Every remaining parametrized case must still pass as written.
- [ ] **Step 5: Run** the new tests, the two edited modules, then the full suite (bot `tool_plot_fitted` goes through this path; `test_library_bot_integration.py` must stay green).
- [ ] **Step 6: Commit** `fix: fitted plots use only validated saved equations`.

---

### Task 8: Public API, caps, preview parameters, packaging, CI (D6–D8, WS5; FR-028, 031, 037, 038 start)

**Files:**
- Create: `testing/test_public_api.py`
- Modify: `prism_extractor/__init__.py`, `plotting/__init__.py`, `plotting/plotter.py`, `plotting/_style.py`, `plotting/_views.py`, `plotting/_review.py`, `pyproject.toml`, `.github/workflows/ci-cd.yml`, `docs/CLI.md`

**Interfaces:**
- Produces:
  - `prism_extractor` exports `GroupResolver`, `FitFilter`, `AggregationReport`, `summarize_aggregated_fits`, `PrismError` and its four subclasses, `IntakeRecord`. `prism_extractor.plotting.__all__` also lists `GroupResolver`, `FitFilter`, `AggregationReport`, `summarize_aggregated_fits`.
  - `PrismPlotter.__init__(..., max_figures: int = 6, max_query_points: int = 25, result_preview_rows: int = 12, result_preview_columns: int = 8, result_cell_chars: int = 48)` (keyword-only, appended).
  - `require_figure_limit(count: int, limit: int = MAX_FIGURES) -> None`; `query_values(values, limit: int = MAX_QUERY_POINTS) -> list`; `_review.prepare_fitted(..., max_query_points: int = MAX_QUERY_POINTS)`.

- [ ] **Step 1: Write failing `testing/test_public_api.py`:**
  - `test_documented_imports`: `from prism_extractor import GroupResolver, FitFilter, summarize_aggregated_fits, AggregationReport, PrismError, IntakeRecord` and `from prism_extractor.plotting import GroupResolver, FitFilter`.
  - `test_prd_example_runs`: build the PRD quick-start on a `make_prism` archive: `PrismParser(p).parse()`, `doc.list_tables()`, `doc.to_long_format()`, `GroupResolver(labels, ["dataset"])` (note: `keys` is required), `PrismPlotter(resolver=..., color_by="molecule").plot_raw(doc)` returns a figure.
  - `test_max_figures_is_a_parameter`: raw DataFrame with 3 values of `batch`, `figure_by="batch"`: `max_figures=2` raises `ValueError` matching `3 figures requested`; `max_figures=3` returns a list of 3 figures.
  - `test_result_cell_chars_controls_truncation`: one result sheet with a 60-character cell; default figure's table cell text length is 48, `result_cell_chars=100` gives 60 (read via `fig.axes[0].tables[0].get_celld()`).
  - `test_numpy_is_declared`: read `pyproject.toml` with `tomllib` and assert a dependency starting with `numpy`.
- [ ] **Step 2: Run:** expected FAIL.
- [ ] **Step 3: Implement** the interfaces above. Replace the module constants `RESULT_PREVIEW_ROWS/COLUMNS` and the two `[:48]` slices in `render_result_tables` with the instance attributes. `_views.xy_figures` and `render_result_tables` call `require_figure_limit(count, plotter.max_figures)`. `PrismPlotter.prepare_fitted` forwards `max_query_points`. `pyproject.toml`: add `"numpy>=1.23"` to `dependencies`; set `[tool.mypy] python_version = "3.10"`. `docs/CLI.md`: `list-tables` prints table keys (not sheet IDs); document exit codes, `--overwrite`, and wide-export columns (`XData`, `RowTitles`, `Dataset|Replicate`).
- [ ] **Step 4: CI clean-install job.** In `ci-cd.yml` add job `clean-install` (ubuntu, Python x.xx and x.xx): `python -m pip install .` (no extras), then `python -c "import prism_extractor; from prism_extractor import PrismParser"` and `prism --help`. Run the same three commands locally in a fresh venv under the scratchpad directory and record the output.
- [ ] **Step 5: Run** new tests and the full suite.
- [ ] **Step 6: Commit** `feat: export public API, make caps and previews parameters, declare numpy, add clean-install CI`.

---

### Task 9: Docs, memory, graph, audit matrix (closeout)

**Files:**
- Create: `docs/DATA_CONTRACT.md` (inside `prism_parser-main/docs/`)
- Modify: `prism_parser-main/CHANGELOG.md`, `prism_parser-main/docs/FILE_GUIDE.md`, `prism_parser-main/memories/repo/README.md` (add a pointer plus the new `architecture.md` facts), `docs/prd-audit/02-prd-requirements-traceability.md`, `docs/prd-audit/08-audit-summary.md`, `.ua/*`

- [ ] **Step 1:** Write `docs/DATA_CONTRACT.md`: the long-format columns from Task 4, `IntakeRecord` fields and codes from Task 3, exit codes, and the wide-export header rules.
- [ ] **Step 2:** Add a `CHANGELOG.md` entry for the breaking items: combined-axes `x`; `concat` raises; wide CSV has an index; default fitted figure shows concentration instead of `log10(x)`; legacy fitted path removed.
- [ ] **Step 3:** Add every new file to `FILE_GUIDE.md`. Update repo memory with the new modules, the decisions D1–D8 and the verification run.
- [ ] **Step 4:** Re-run the full suite and the 8 CLI commands against `testing/File_K.prism` (local real file) and record in the audit matrix which FR rows moved status and the test names that prove it. Only mark `COMPLETE — VERIFIED` where a named test asserts the acceptance criterion and passed.
- [ ] **Step 5:** Run `/understand` from the Git root (incremental), commit `.ua/knowledge-graph.json`, `.ua/meta.json`, `.ua/fingerprints.json`, `.ua/code-lessons.json`.
- [ ] **Step 6: Commit** `docs: data contract, changelog, memory and audit matrix for release 0.2`.

---

## Self-review

- **Spec coverage:** D1 → Task 3. D2 → Task 4. D3 → Task 7. D4 → Tasks 2 and 6. D5 → Tasks 5 and 6. D6, D7, D8 → Task 8. D9 deferred (stated). WS0 → Task 1. WS5 doc-example and clean install → Task 8. FR-011, 016, 018, 024, 025, 030, 035 are 0.3 and not here.
- **Type consistency:** `IntakeRecord`, `PrismError.exit_code`, `safe_filename(key, taken, suffix)`, `write_csv(..., overwrite, index)`, `to_long_format(*, keep_missing)`, `PrismPlotter(max_figures, ...)` are used with the same names in every task.
- **Risks to watch while executing:** (a) bot code (`app.py:1680,1819,2358,2431`, `bot_workflow_outputs.py`) consumes long frames, so Task 4's full-suite run is the gate. (b) Task 7 changes the default fitted figure (linear concentration axis). The bot passes `xscale`, so no bot default changes. (c) `analysis.py` and `parser.py` share one `records` list by assignment, so keep the assignment in `parse` before extraction starts.
- **Not in this plan:** manifest (D9), schema report (FR-011), derived-value labels, sorted `iterdir()` determinism, coverage gate, performance baseline.
