# 08 — Audit summary

Scope: `prism_parser-main/prism_extractor/` against PRD v1.0. Eight documents in this folder. Audit date 2026-11-23 (HEAD a0b14ab, no code changed). Updated 2026-11-23 after the release 0.2 reliability work (HEAD 2d3ad69 plus the Task 9 docs commit). Per-requirement test evidence is in the last section of 02.

## Status after release 0.2 work (39 requirements)

| Status | Before | After | IDs now |
|---|---|---|---|
| COMPLETE — VERIFIED | 9 | 21 | 002, 004, 005, 006, 007, 008, 012, 013, 014, 015, 017, 020, 021, 022, 023, 026, 027, 029, 033, 034, 037 |
| IMPLEMENTED — UNVERIFIED | 3 | 0 | — |
| PARTIAL | 17 | 14 | 001, 003, 009, 010, 016, 018, 024, 025, 028, 030, 031, 032, 036, 039 |
| DEFECTIVE | 5 | 0 | — |
| MISSING | 5 | 4 | 011, 019, 035, 038 |
| BLOCKED / NOT APPLICABLE | 0 | 0 | — |

Coverage: 21/39 = x.xx % verified (21/38 = x.xx % without future FR-019; P0 only 11/17 = x.xx %). 35/39 = x.xx % implemented in some form. Before: 9/39 = x.xx %, 9/38 = x.xx %, P0 1/17 = x.xx %, 29/39 = x.xx %. Test suite: 291 passed, 0 failed. Verified rose 9 to 21: 12 new verifications, and FR-002 moved from VERIFIED* to VERIFIED (13 rows changed status; 9 + 12 = 21). A requirement is `COMPLETE — VERIFIED` only where a named test passes and asserts its acceptance criterion; code existing is not enough.

## Original critical findings and current state

1. CLI wide export dropped X (FR-033): fixed, `test_wide_export_keeps_x_and_replicate_headers`.
2. Combined row-title + X table `x` held row titles (FR-007): fixed, `test_combined_axes_x_is_measured_x`.
3. Sheets silently skipped (FR-004): intake report, `test_skipped_sheets_are_reported_not_silent`.
4. Unsupported-model curve drawn by the legacy plot path (FR-014): path removed, `test_unsupported_equation_draws_no_curve`, `test_cli_plot_fitted_unsupported_model_returns_4`.
5. `PrismDoc.concat` overwrote (FR-005): raises, `test_concat_collision_raises`.
6. Export filename crash and collision (FR-034): `test_hostile_title_exports_one_safe_file`, `test_colliding_titles_get_unique_files`.
7. No error taxonomy (FR-001, FR-032): `errors.py` and `main(argv)` exit codes. FR-001 and FR-032 stay PARTIAL (see 02).

## Still open

- 0.3: FR-011 (schema report), FR-016, FR-018, FR-024, FR-025, FR-030, FR-031, FR-035 (manifest), FR-036 options, FR-028 display cap.
- 1.0: FR-038 (API contract tests), coverage gate, performance baseline.
- PARTIAL for 0.2 follow-up: FR-001 (non-UTF8 `document.json` untyped), FR-003, FR-009 (`column_map` keyed by title), FR-010 (no round-trip or golden column test), FR-032 (no CLI test for `plot --type raw|summary`), FR-039 (no compatibility-matrix doc).
- Future: FR-019 (more typed analyses).

## Residual observations

1. Duplicate-label column fit case: hand-built ambiguous tables draw raw points for the linked fit; suggest a `labels.duplicated()` guard in `_table_rows`.
2. Bot wording "no parsed regression results" is inaccurate when fits were skipped.
3. Aggregation `query_values` default cap.
4. `_review.py:184` `MAX_FIGURES` display cap.
5. `export-long`, `export-analyses` and `merge --export-analyses` bypass `write_csv` overwrite gating.
6. One-way wide CSV has a synthetic `Row` column.
7. `ValueError` mapped to `invalid_argument` masks bare parse `ValueError`s.
8. `UnicodeDecodeError` on a non-UTF8 `document.json` is untyped.

## Already good (do not rework)

ZIP hardening, collision-safe table/analysis/fit keys inside one file, exact replicate mapping from Prism metadata, guarded 4PL math, Decimal-based fit filter, strict grouping resolver, equal-weight aggregation with explicit labels, no Plotly.

## Decisions (approved and implemented)

| # | Decision | State |
|---|---|---|
| D1 | Intake report as `PrismDoc.report`, `strict` flag | Done |
| D2 | Long-format columns; `x` is measured X for combined axes | Done |
| D3 | Delete legacy fitted-plot path; default figures show concentration | Done |
| D4 | Error classes and exit codes 2-5 | Done |
| D5 | `concat` raises on collisions; CLI auto-labels by file stem | Done |
| D6 | Result-table truncation parameterized | Done |
| D7 | numpy declared; plotting stays `[plot]` | Done |
| D8 | Figure and query caps parameterized | Done |
| D9 | Manifest format | Deferred to 0.3 |

Controller rulings: (a) the raw_datasets collision guard raises only when colliding datasets differ in content; (b) the plan's "pass as written" requirement for `test_fitted_plot_matches_same_title_fits_by_raw_dataset_id` was a plan defect and the test was rewritten to reviewed-path semantics; (c) `test_numpy_is_declared` uses a regex because CI runs Python x.xx; (d) default fitted figure shows concentration, linear unless `xscale="log"`.

Not verified: Prism-displayed values for real files, performance at 100 MB, branch coverage, Python x.xx-x.xx runs locally.

Memory: `memories/repo/README.md` records the release 0.2 work. The `.ua` graph was not refreshed; it stays at 0a0ab5b.
