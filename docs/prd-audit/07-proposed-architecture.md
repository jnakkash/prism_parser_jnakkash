# 07 — Proposed architecture

Principle: extend existing modules. No new subsystem is needed. Four small modules are added (`models/report.py`, `errors.py`, `manifest.py`, `export.py`). Everything else is an edit.

## Reusable components (keep as is)

`validate_prism_archive`, `safe_component`, exact-replicate logic (`data.py:150-175`), `_equation`/`_hill`/`predict_*`/`sample_saved_curve`/`curve_lookup`, `FitFilter`, `GroupResolver`, `summarize_aggregated_fits`, `prepare_fitted`, `_views.xy_figures`, `parameter_panels`, `draw_review_*`.

## Decisions for approval

### D1. Intake report (FR-004, FR-001)
- **Option A (recommended):** `PrismDoc.report: list[IntakeRecord]` (`level`, `code`, `source_file`, `sheet_id`, `uid`, `message`) plus `logging`. `PrismParser(path, strict=False).parse()`. With `strict=True` any error-level record raises `PrismError`.
- Option B: exceptions only. Rejected: one bad sheet would hide a good file.
- Option C: logging only. Rejected: not machine-readable, lost in bot.
- Compat: additive attribute. Default behavior stays "partial success" but now visible.

### D2. Long-format contract (FR-007, FR-010)
Columns: `prism_source, table_source, sheet_id, dataset, col_uid, replicate, x, row_title, y, layout_inferred`. `x` = measured X (`XData`) when the table has one, else absent for grouped/one-way. `row_title` replaces the mis-named `x`/`group`. Grouped tables keep `group` as alias for one release.
- Break: only combined-axes XY tables change `x` meaning (today wrong). Bot consumers to re-check: `app.py`, `bot_workflow_outputs.py`, `_review._table_rows` (workaround deleted).
- Round trip: add `to_wide(long)` helper only if needed for AT-02 (test-only otherwise).

### D3. Fitted plot path (FR-014, FR-026)
- **Option A (recommended):** one pipeline, `prepare_fitted` → `plot_prepared_fitted`. `plot_fitted()` with no options calls it with defaults. Delete `generate_predicted`, `draw_fitted`, `_fitted_groups`, `_predicted`, `_match_raw`.
- Option B: keep legacy path behind `legacy=True`. Rejected: keeps a path that can fabricate curves.
- Visible change: default fitted figures plot concentration (linear unless `xscale="log"`), not `log10(x)`, and skip fits with unsupported equations (with audit reasons).

### D4. Errors and CLI exit codes (FR-001, FR-032)
`errors.py`: `PrismError(code, path)` with `InvalidArchiveError`, `MalformedDocumentError`, `UnsupportedOperationError`, `ExportError`. `cli.main()` maps to PRD codes 2/3/4/5 (argparse already uses 2). Messages go to stderr with file context. Library keeps raising `ValueError` subclasses so existing `pytest.raises(ValueError)` tests pass (`test_unsafe_zip_member_is_rejected` matches on `unsafe`).

### D5. Merge and filename policy (FR-005, FR-034)
- `PrismDoc.concat`: raise `ValueError` naming collisions when labels absent. CLI `merge` default labels = file stems (deduped with `-2`).
- `export.safe_filename(key, taken)`: reuse the component rule of `safe_component`, replace separators with `_`, append `-2…` on collision, refuse existing file unless `--overwrite`.

### D6. Result-table truncation (FR-031) — your call
PRD says no truncation of essential labels; code truncates to 48 chars and 12×8 by design (bot readability). Options: keep and document; add `max_cell_chars`/`max_rows` parameters with the current values as defaults (recommended); remove the limit.

### D7. Dependencies (FR-037)
Declare `numpy` in core. Keep `matplotlib`, `seaborn`, `jinja2` in `[plot]` (bot already installs it). CLI `plot` prints an actionable "install prism-parser[plot]" message on `ImportError` (already partly there, cli.py:109-111). Alternative: move plotting into core (PRD allows). Recommend optional.

### D8. Figure and query caps (FR-028)
Make `MAX_FIGURES` and `MAX_QUERY_POINTS` constructor arguments of `PrismPlotter` (defaults 6 and 25, bot unchanged).

### D9. Manifest (FR-035, 0.3)
JSON: `tool_version`, `created_utc`, `inputs[{path, bytes, sha256}]`, `options`, `counts`, `report[]`, `outputs[{path, bytes, sha256}]`. Timestamps excluded from the determinism comparison.

## Alternatives not recommended

- Rewrite extractors on top of a new schema layer: high regression risk, no PRD need.
- Pixel-snapshot tests for plots: brittle across matplotlib versions. Prefer `ax`/`fig` property assertions.
- Auto-refit for unsupported equations: forbidden by PRD principle.

## Backward-compatibility summary

| Change | Affects | Mitigation |
|---|---|---|
| Combined-axes `x` | long frames | Called out in CHANGELOG; alias columns |
| Wide CSV now has index | CLI users | Only adds columns |
| `concat` raises | unlabeled callers | Message tells how to pass labels |
| Legacy fitted plot removed | CLI/default `plot_fitted` | Document axis change; 6 plot tests to update |
| New `report` attribute | none | Additive |
