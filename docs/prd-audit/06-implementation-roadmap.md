# 06 — Implementation roadmap

Proposal only. Nothing here is approved or started. Sequence follows dependencies, then risk. Effort: S ≤ 0.5 d, M ≈ 1–3 d, L > 3 d. Every item is test-first and keeps existing bot tests green (218 baseline).

## Dependency order (why)

1. **WS0 fixtures** first. Every fix needs a synthetic archive that reproduces its bug. Without it nothing in x.xx is verifiable in CI (real `.prism` files are gitignored).
2. **WS1 long-format contract** before exports (WS3), manifest (0.3) and the plot-path cleanup, because they all consume `to_long_format`.
3. **WS2 intake report** before manifest (FR-035) and schema report (FR-011).
4. **WS4 legacy-plot removal** is independent of WS1-WS3 but touches `plotter.py`, so schedule it after WS1 to avoid rework of `_review._table_rows`.

## Release 0.2 — core reliability (P0)

| WS | FRs | Work | Risk | Effort | Acceptance | Deliverables |
|---|---|---|---|---|---|---|
| WS0 Fixtures | 039, 006, 012, 013, 002 | `testing/fixtures.py` archive builder: XY/grouped/one-way, replicate cases, combined axes, duplicate titles, blanks, text cell, NLR `results.json`, SURVIVAL analysis, malformed/truncated/hostile ZIPs. Cell-by-cell and golden-value tests. Parametrized ZIP safety tests | Low | M | AT-01, AT-09, AT-10 (library part) green; FR-006/012/013 → VERIFIED | `testing/fixtures.py`, 4 test modules |
| WS1 Long-format contract | 007, 010, 008, 003 | Fix combined-axes `x`; add `row_title`, `layout_inferred`, `dataset_uid`; unify `keep_missing`; schema doc | Medium: bot code reads long frames (`app.py`, `bot_workflow_outputs.py`) | M | AT-02, AT-03 | containers.py change, docs/DATA_CONTRACT.md |
| WS2 Intake report and errors | 001, 004, 032 | `IntakeRecord`, `PrismDoc.report`, `PrismError` taxonomy; replace `print`; CLI exit codes 2–5 | Medium: parse failure behavior changes | M | AT-01, AT-09, AT-10 | `models/report.py`, cli `main()` |
| WS3 Export and merge safety | 033, 034, 005, 009 | `index=True` + flat headers; `safe_filename` + collision suffix; `concat` raises on collision; CLI default labels | Low-Medium | S–M | AT-02, AT-04 | cli.py, containers.py |
| WS4 Retire unguarded fit path | 014, 026, 036 | `plot_fitted()` default → reviewed path; delete `generate_predicted`, `draw_fitted`, `_match_raw` fallbacks; CLI `plot` follows | Medium: default fitted figure changes (linear concentration axis, no log10 X). Needs Decision D3 | M | AT-05, AT-08; model "Totally different" draws nothing and says why | plotter.py, _sns.py, cli.py |
| WS5 API and packaging | 037, 038 (start) | Export `GroupResolver`, `FitFilter`, aggregation symbols; declare `numpy`; fix mypy target; docs/CLI.md wording; doc-example test | Low | S | AT-11 | `__init__.py`, pyproject.toml, docs |

**Exit gate (x.xx):** AT-01…AT-05, AT-09…AT-11 pass in CI from a clean venv; R1–R3, F2 closed; no `print` in library code.

## Release 0.3 — scientific analysis (P1)

| WS | FRs | Work | Effort | Acceptance |
|---|---|---|---|---|
| WS6 Manifest | 035, 011 | `manifest.py` with input sha256, options, counts, report, outputs; `--manifest`; `schema_report` | M | AT-12 |
| WS7 Derived values and QC flags | 016, 018, 017 | `derived/method/uncertainty` columns; flag taxonomy; case-insensitive FitFilter parameter | M | AT-05, AT-06 |
| WS8 Plot polish | 025, 028, 030, 031 | Unit labels; `max_figures`; `save_figure` (png/svg/pdf, dpi); table-truncation policy (D6); property-based figure tests | M | AT-08 |
| WS9 Grouping and docs | 024, 023 | Alias column convention; document interpolation and SD choices; example gallery | S | AT-07 |

**Exit gate (0.3):** AT-06…AT-08, AT-12 pass; plot property tests green.

## Release 1.0 — production readiness

| Item | FRs | Work | Effort |
|---|---|---|---|
| Contract freeze | 038 | Golden column tests for every public frame; deprecation note in CHANGELOG | M |
| Coverage gate | — | `--cov-fail-under` once measured (PRD 90 % branch); report baseline first | S |
| Performance baseline | — | Time and peak memory on a generated 100 MB-class archive; record, then set ceilings | M |
| Compatibility matrix | 039 | Supported Prism versions table, evidenced by fixtures only | S |
| Determinism | AT-12 | Sort `iterdir()`/`glob()` results; assert repeated parse equality | S |
| Release hygiene | — | Wheel/sdist smoke test; metadata check | S |
| Future | 019 | Additional typed analyses, each gated on validated fixtures | L each |

Lower priority by design: FR-019 and anything in PRD "Future candidates".
