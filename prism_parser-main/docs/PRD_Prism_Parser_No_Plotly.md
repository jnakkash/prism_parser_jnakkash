# Product Requirements Document — Prism Parser

**Product:** Prism Parser (`prism-parser` distribution; `prism_extractor` Python package)  
**PRD version:** 1.0 — proposed product specification  
**Date:** November 22, 2026  
**Source reviewed:** User-provided `prism_parser-main.zip` repository snapshot  
**Product form:** Local Python library and command-line interface (CLI)  
**Visualization scope:** Matplotlib and Seaborn static scientific figures only  
**Status convention:** **Existing** = code present in the supplied repository; **Enhancement** = requested product behavior not yet demonstrated end-to-end; **Future** = optional later scope. A documented feature is not treated as fully verified merely because it appears in the README.

---

## 1. Executive summary

Prism Parser converts ZIP-based GraphPad Prism `.prism` files into reproducible, analysis-ready Python data structures, consolidated tables, fitted-curve summaries, scientific figures, and exports. Its principal value is recovering experimental data and the saved statistical analyses from Prism files without manually transcribing results or losing dataset identities, X-axis values, replicates, or the relationship between source data and analyses.

The supplied repository already implements a `PrismParser` class, typed document/table/analysis models, multiple table extraction strategies, nonlinear-regression result parsing, four-parameter Hill curve queries, optional experimental metadata grouping, fit-quality filtering, aggregation, Matplotlib/Seaborn plotting, CSV output, and a `prism` CLI. The production goal is to make these capabilities **correct, reliable, discoverable, traceable, secure, and comprehensively tested** rather than to invent a new statistics engine.

**Product principle:** Preserve and faithfully explain the original Prism data and **saved** fits. Never silently refit, relabel, infer experimental identities, replace observed X values, or present estimated quantities as measured values.

## 2. Problem statement

Biology researchers often receive multiple Prism files containing raw measurements, replicates, nonlinear-regression analyses, and result tables. Manual handling makes it difficult to (1) find the correct experiment and dataset; (2) combine results across donors, molecules, treatments, or runs; (3) retain the source and fit provenance; (4) compare uncertainty; and (5) reproduce a figure or a summary later. Files may contain duplicated dataset labels, irregular columns, partially supported analysis types, or invalid fit parameters. A useful parser must expose these limitations, not hide them.

### Target users and their jobs

| Persona | Primary job | Required experience |
|---|---|---|
| Bench scientist | Retrieve original measurements and saved curve fits | Accurate tables, readable names, quick export and plots |
| Screening scientist | Compare molecules across donors, targets, readouts, and treatments | Metadata mapping, grouping, parameter summaries, quality flags |
| Data scientist / bioinformatician | Build scripted analysis pipelines | Stable Python models, long-format data, deterministic behavior |
| Scientific reviewer | Audit a reported IC50/EC50 or figure | Source traceability, equations, fit status, SE/CI, explicit exclusions |
| Automation / CLI user | Process multiple files without opening Prism | Batch commands, clear errors, machine-readable outputs |

## 3. Goals, success criteria, and non-goals

### Goals

1. Extract all supported raw data tables and saved analysis results while preserving traceability to source file, table, analysis, and dataset.
2. Support robust conversion to canonical wide and tidy/long tables without losing X values, categories, or replicates.
3. Support multiple Prism files and explicit biological group metadata without accidental record overwrite.
4. Expose saved four-parameter Hill fit information, scientifically valid calculations, fit-quality diagnostics, and reproducible summaries.
5. Produce clear, publication-quality static figures and CSV exports using a simple Python API or CLI.
6. Provide actionable warnings, tests, documentation, and a safe local processing model.

### Proposed product success metrics (targets, not present-day measurements)

- **Data fidelity:** 100% equality of supported reference-fixture measurements, X values, dataset labels, and replicate counts after extraction and normalized round-trip checks.
- **Record safety:** Zero silent table, analysis, or dataset overwrites in acceptance fixtures.
- **Error transparency:** 100% of invalid or unsupported fixtures produce a structured warning or explicit failure with context; no unexplained partial success.
- **Regression confidence:** At least 90% branch coverage for core extraction, analysis, merge, and scientific math code; all release-blocking tests green.
- **Usability:** A first-time Python user can inspect a valid file, export tables, and save a static plot using documented commands.
- **Performance:** Establish fixture-based benchmarks; proposed initial target is successful processing of a 100 MB compliant file on a typical developer machine without excessive memory use. Time and memory ceilings should be set using measured baselines, not assumed.

### Non-goals for this PRD

- Recreating the full GraphPad Prism editor or modifying original `.prism` contents.
- Re-fitting raw experimental data or selecting statistical models automatically.
- Claiming support for all historical or future Prism file formats without test evidence.
- Guessing molecule identity, donor, concentration units, or experimental conditions from unlabeled data.
- A hosted web application, external database, or conversational assistant as a condition of the core release.
- Interactive browser-based charting; figures are produced with Matplotlib/Seaborn.

## 4. Current repository baseline and gaps

### Confirmed implementation surfaces

| Area | Present in source snapshot | Qualification / gap |
|---|---|---|
| Parsing | `PrismParser.parse()`, ZIP extraction, `document.json` parsing | Direct archive extraction and broad exception handling need hardening |
| Raw tables | `XYTableModel`, `GroupedTableModel`, `OneWayTableModel`; meaningful table names | Replicate assignment uses a column-count heuristic; collisions can overwrite |
| Table indexes | Metadata-guided X, row-title, or combined indexes | MultiIndex long-format conversion needs explicit round-trip tests |
| Saved analyses | `AnalysisExtractor` and typed `NONLINEAR_REGRESSION` result model | Other analysis classes preserve raw results but have no typed result parser |
| Curve queries | `predict_from_x`, `predict_from_y`, `predict_from_ecx`, `curve_lookup` | Assumes compatible four-parameter Hill form; equation not validated automatically |
| Summary tables | Fit estimates, SE, CI, goodness-of-fit; molecule pivots and styling | Missing uncertainty and derived estimates require clear labeling |
| Grouping | `GroupResolver` with dataset and optional composite keys | Requires explicit complete metadata definitions; not a metadata discovery tool |
| Quality | `FitFilter` based on relative SE and CI width | Does not by itself validate fit status or the fitting equation |
| Aggregation | Member-level raw means; group mean/SD/median; fit mean/min/max | Displayed fit range is not a CI |
| Plots | Matplotlib/Seaborn raw, fitted, bar/jitter/table summary, result tables | Packaging and static-output tests need improvement |
| CLI | `info`, `list-tables`, `list-analyses`, `export-tables`, `export-analyses`, `export-long`, `plot`, `merge` | Error statuses, duplicate filename handling, and help examples need consistency |
| Package | Python >=3.10; `pandas` and `pydantic` listed in `pyproject.toml` | NumPy and static plotting dependencies need explicit declaration |

### Code and documentation defects to fix before release

1. The README quick-start uses an obsolete top-level `PrismExtractor(...).extract_all_tables()` interface; the public top-level API actually exposes `PrismParser(...).parse()`.
2. `PrismDoc.concat()` can overwrite same-named keys when no labels are passed, and named-table dictionaries can overwrite duplicated table titles within a file.
3. Data extraction uses `print(...)` and continues after certain exceptions, allowing partial output without a structured manifest of missing data.
4. The code currently distributes unmatched CSV columns across datasets to infer replicate counts; this must be checked against file metadata and explicitly flagged when ambiguous.
5. The export path needs to preserve X/row indexes in wide CSVs instead of dropping them through `index=False`.
6. `TableModel.to_long_format()` assumes an uncomplicated index; combined `RowTitles`/`XData` indexes need tests and a formal long-format schema.
7. The CLI documentation says `list-tables` prints sheet IDs, but the document API uses meaningful table-name keys. Documentation and command behavior must be reconciled.
8. `pyproject.toml` names only two runtime dependencies despite numerical and static visualization imports.
9. Real-file tests reference a fixture named `File_K.prism`, absent from the supplied ZIP. Two fixture-dependent test modules fail during collection; a targeted test run also had two failures because the file was missing. These do **not** by themselves prove parser or math failures.
10. Project metadata contains placeholder author, URLs, and an undated changelog entry; release metadata and docs need completion.

## 5. End-to-end user workflow

1. **Intake:** User supplies one or more `.prism` files through Python or CLI.
2. **Inspect:** Parser verifies archive integrity and expected structure, lists source files, tables, analyses, datasets, and any warnings.
3. **Extract:** Parser builds typed tables and analysis objects with original data and stable IDs.
4. **Normalize:** User accesses wide data or exports a consistent long table with `x`, `y`, source, dataset, and replicate fields.
5. **Annotate:** Optional user-supplied mappings link datasets to molecule, donor, target, treatment, readout, run, and other context.
6. **Analyze saved results:** User queries parameter summaries, goodness-of-fit, fit uncertainty, X-to-Y / Y-to-X / ECx lookups, and derived values where the saved model supports them.
7. **Filter and aggregate:** Optional quality thresholds and explicit grouping produce auditable inclusion/exclusion and group summaries.
8. **Visualize:** User creates static raw, fitted, comparison, and result-summary figures.
9. **Export and audit:** System writes deterministic CSVs, figures, and a summary manifest recording sources, configuration, warnings, and derived outputs.

## 6. Functional requirements

**Priority levels:** **P0** = required for reliable core release; **P1** = required for full scientific analysis release; **P2** = later enhancement. **Status:** Existing / Enhancement / Future is based on the reviewed code, not a deployment claim.

### A. File intake, validation, and provenance

| ID | Priority / status | Requirement | Acceptance criterion |
|---|---|---|---|
| FR-001 | P0 / Existing + Enhancement | Accept local ZIP-based `.prism` file paths, validate existence, readability, ZIP structure, and presence/schema of `document.json`. | Invalid path, non-ZIP, missing metadata, and malformed JSON fail with distinguishable error codes and file context. |
| FR-002 | P0 / Enhancement | Safely process untrusted archives using path validation, limits on decompressed size/count, and secure temporary-file cleanup. | Traversal entries and oversized archive bombs are rejected; no files are written outside a controlled temporary directory. |
| FR-003 | P0 / Existing + Enhancement | Preserve file creator, creation metadata, format version, source filename, sheet IDs, titles, table UIDs, dataset UIDs, analysis IDs, and input relationships. | Every exported data row can be traced to source file, sheet, dataset, and, where applicable, analysis. |
| FR-004 | P0 / Enhancement | Produce a machine-readable intake report with status per table/analysis, warnings, exclusions, counts, and unsupported structures. | Users can distinguish complete success, partial success, and failure without examining console logs. |
| FR-005 | P1 / Enhancement | Process multiple files in one batch with deterministic collision-safe source IDs and useful labels. | Two files containing identically named tables or analyses retain both results with distinct provenance. |

### B. Raw experimental data extraction

| ID | Priority / status | Requirement | Acceptance criterion |
|---|---|---|---|
| FR-006 | P0 / Existing + Enhancement | Extract XY, grouped, and one-way data tables and expose consistent typed models. | Reference fixtures for each supported table shape reproduce all values and headers. |
| FR-007 | P0 / Existing + Enhancement | Respect explicit X-axis and row-title metadata, prioritizing the actual recorded data over generated indexes. | Time/dose values and combined row-title + X axes match source exactly; fallbacks are flagged. |
| FR-008 | P0 / Existing + Enhancement | Preserve dataset titles, dataset UIDs, replicate labels, ordering, missing values, and empty cells without shifting values between groups. | Uneven replicate widths and multiple datasets pass cell-by-cell comparisons; ambiguous mapping raises warnings/errors. |
| FR-009 | P0 / Enhancement | Make duplicate visible table/dataset titles collision-safe by retaining stable IDs and disambiguated display names. | No duplicates disappear or overwrite one another; original labels remain recoverable. |
| FR-010 | P0 / Existing + Enhancement | Expose reversible wide and long formats with explicit columns for source, table, dataset, replicate, X/group, and Y as appropriate. | Wide-to-long conversion and reconstruction preserve original observations and indexes for supported types. |
| FR-011 | P1 / Enhancement | Return schema and datatype information; distinguish numeric values, textual labels, missing measurements, and parsing failures. | A report lists conversions and records any nonnumeric measurement values instead of silently coercing or omitting them. |

### C. Saved analysis extraction and scientific calculations

| ID | Priority / status | Requirement | Acceptance criterion |
|---|---|---|---|
| FR-012 | P0 / Existing + Enhancement | Discover saved analyses and preserve titles, type, input tables, raw result JSON, and linked result-sheet references. | Each analysis is listed even if its result type is unsupported, with its raw data available. |
| FR-013 | P0 / Existing | Parse supported nonlinear-regression results into dataset fit status, equation, column UID, parameter estimates, SE, CI, and goodness-of-fit. | Known fixtures reproduce the saved values of `Bottom`, `Top`, `HillSlope`, `IC50`/`EC50` variants, R², RMSE, AICc, and available statistics. |
| FR-014 | P0 / Enhancement | Validate the saved fit equation and required parameters before four-parameter Hill predictions. | Unsupported equations, missing parameters, nonfinite numbers, invalid slope, or incompatible ranges return an explicit diagnostic; no fabricated curve is drawn. |
| FR-015 | P1 / Existing + Enhancement | Provide forward `x -> y`, inverse `y -> x`, and ECx lookups using the **saved fit**, clearly indicating the concentration units and operational definition of ECx. | Known analytic 4PL cases agree with independently calculated reference values within defined numeric tolerance. |
| FR-016 | P1 / Existing + Enhancement | Derive requested ICx/ECx values only when the supported equation, slope direction, and definition permit; mark derived versus saved estimates. | Every inferred result has a `derived` flag, method, prerequisites, and uncertainty-availability note; invalid derivations are omitted with reason. |
| FR-017 | P1 / Existing + Enhancement | Provide fit-quality filters by relative SE and/or relative CI width and expose per-fit inclusion decisions. | Threshold equality passes; missing/invalid uncertainty excludes with a reason; source data is not deleted. |
| FR-018 | P1 / Enhancement | Separate statistical quality flags (fit status, equation compatibility, completeness, unusual uncertainty) from user-defined inclusion filters. | Fit-quality report explains each flag and states which criteria were actually enforced. |
| FR-019 | P2 / Future | Add typed adapters for additional Prism analysis classes when validated fixtures become available. | A new analysis type must pass schema, value-fidelity, and regression tests before being advertised as supported. |

**Scientific definition requirement.** For the existing Hill helper, ECx means percentage of the fitted response span measured from `Bottom` toward `Top`. This is not automatically “percent inhibition” or “percent of untreated control.” For derived ICx, explicitly describe the descending-response convention and never imply uncertainty bounds have been propagated when they have not.

### D. Metadata grouping, summaries, and aggregation

| ID | Priority / status | Requirement | Acceptance criterion |
|---|---|---|---|
| FR-020 | P1 / Existing + Enhancement | Join user-supplied metadata to datasets using stable composite keys: e.g., dataset, file+dataset, sheet+dataset, or analysis+dataset. | Duplicate/missing keys and unmatched datasets produce actionable errors; original order is preserved. |
| FR-021 | P1 / Existing | Support group dimensions such as molecule, donor, readout, treatment, stimulation, target, run, and other user-provided columns. | Group-aware output respects specified keys and does not assume those fields exist in Prism. |
| FR-022 | P1 / Existing + Enhancement | Create summaries by file, table, analysis, and molecule with configurable parameter selection, row/column orientation, and estimate/SE/CI formatting. | Same input produces deterministic table rows, values, and labels; empty fields are explicit. |
| FR-023 | P1 / Existing + Enhancement | Aggregate per-member replicate means at each observed X, then calculate cross-member raw mean/SD/median and fitted mean/min/max. | Known fixtures validate the order of operations and member counts; no group statistic is mislabeled as replicate-level or confidence interval. |
| FR-024 | P1 / Enhancement | Preserve blinded dataset labels and optional user-provided aliases separately from immutable source IDs. | Renaming changes display text only, never join identity or original measurements. |

### E. Scientific plots and visual outputs

| ID | Priority / status | Requirement | Acceptance criterion |
|---|---|---|---|
| FR-025 | P1 / Existing | Render raw scatter plots by table or grouped dataset, with optional color/shape group encodings. | Saved static figure shows correct points, labels, legend, and units for a reference fixture. |
| FR-026 | P1 / Existing + Enhancement | Overlay saved compatible 4PL fitted curves on raw measurements, with optional ECx guides, X/Y limits, and sensible log-axis handling. | Rendered curve matches evaluated saved parameters; invalid/nonpositive log X values are handled explicitly. |
| FR-027 | P1 / Existing | Render fitted-parameter bar, jitter-with-median, and table summaries, including available SE/CI and fit-quality annotations. | Values and uncertainty in the figure agree exactly with exported summary data. |
| FR-028 | P1 / Existing + Enhancement | Support panel-by, figure-by, color-by, shape-by, and source-aware group layouts; configurable plot titles, axis labels, legends, scales, and limits. | Multi-group test fixtures produce the requested number of panels/figures with no category misassignment. |
| FR-029 | P1 / Existing + Enhancement | Show group raw mean and mean fitted curve, with an optional member-fit min/max envelope. | Plot legend explicitly calls envelope “member-fit range,” never confidence interval. |
| FR-030 | P1 / Enhancement | Export static plots to PNG and vector SVG/PDF through Matplotlib/Seaborn with configurable size, DPI, and safe output names. | Figure snapshots are stable under a pinned test environment; output files are valid and titles do not collide. |
| FR-031 | P1 / Existing + Enhancement | Generate analysis result-sheet visual tables without truncating essential labels or data. | Long headers and rows remain legible; users can inspect original numeric results. |

### F. Exports and CLI

| ID | Priority / status | Requirement | Acceptance criterion |
|---|---|---|---|
| FR-032 | P0 / Existing + Enhancement | Maintain CLI commands: `info`, `list-tables`, `list-analyses`, `export-tables`, `export-analyses`, `export-long`, `plot`, `merge`. | Every command has working `--help`, valid and invalid input tests, and consistent exit codes. |
| FR-033 | P0 / Enhancement | Export wide CSVs without losing index/X values; export long CSVs with defined column contracts and source fields. | Loading an exported file reproduces each supported observation and its provenance. |
| FR-034 | P0 / Enhancement | Avoid overwrites during multi-file and multi-table export via safe, deterministic names or explicit overwrite policies. | Duplicate titles yield unique paths; accidental overwrite is prevented. |
| FR-035 | P1 / Enhancement | Support manifest exports (JSON) summarizing inputs, counts, warnings, configuration, exported filenames, and results availability. | A run can be audited and reproduced from its manifest and supplied inputs. |
| FR-036 | P1 / Enhancement | Make `plot` use the static plotting path and accept useful figure/export settings. | `prism plot --type fitted --output fitted.png` succeeds for a compatible test fixture and returns a helpful error for an incompatible one. |

### G. Python API and maintainability

| ID | Priority / status | Requirement | Acceptance criterion |
|---|---|---|---|
| FR-037 | P0 / Existing + Enhancement | Keep a coherent, documented public API rooted in `PrismParser`, `PrismDoc`, `TableModel`, `AnalysisModel`, `PrismPlotter`, grouping, filtering, summaries, and curve helpers. | API examples execute as written; no undocumented old class is presented as the preferred entry point. |
| FR-038 | P0 / Enhancement | Stabilize result schemas and failure behavior; document breaking changes and semantic versioning. | Automated API contract tests catch accidental field removal/rename. |
| FR-039 | P1 / Enhancement | Provide a minimal reproducible example, synthetic fixture generator, and format compatibility matrix. | New contributors can run the core test suite without proprietary experimental data. |

## 7. Core data contracts

### 7.1 Document hierarchy

```text
PrismDoc
  metadata: DocumentMeta
  prism_source: str
  tables: dict[stable_table_key, TableModel]
    sheet_id, data, metadata, column_map, prism_source
  analyses: dict[stable_analysis_key, AnalysisModel]
    analysis_id, analysis_type, input_tables, result_tables,
    metadata, results, raw_results, parse_error, prism_source
  raw_datasets: dict[dataset_uid, metadata]
```

**Design refinement:** Keep visible names as presentation attributes and stable IDs as joins/keys. Existing model fields may remain for compatibility, but canonicalized exports and merge behavior must not depend on names being unique.

### 7.2 Normalized raw-measurement table

Required where available: `prism_source`, `table_source`, `sheet_id`, `dataset`, `col_uid`, `replicate`, `x`, `y`. For grouped tables, include `group`/`row_title` as appropriate. For one-way tables, omit or null `x` when no measured X exists. Additional user mapping fields (for example `molecule`, `donor`, `readout`, `treatment`) are annotations, not source assertions. Retain a row-order or observation ID for lossless round trips, and distinguish original missing values from rows omitted for plotting.

### 7.3 Normalized fit-summary table

Required where available: `prism_source`, `analysis_source`, `analysis_id`, `input_tables`, `dataset`, `col_uid`, `fit_status`, `equation`, parameter estimates, parameter SE, CI lower/upper and level, `r2`, `adj_r2`, `rmse`, `aicc`, degrees of freedom, validation messages, and derived/saved labels. Raw values must remain accessible, even if formatted text such as `IC50 ± SE` is also generated.

### 7.4 Curve lookup result

Return `source_file`, `analysis`, `input_tables`, `dataset`, `model`, request type, requested `x` or `y`, inferred `x`, `y`, and `ecx`, plus explicit concentration units when verified and a `saved_fit` provenance indicator. Invalid queries must fail transparently rather than generating NaNs presented as ordinary predictions.

### 7.5 Quality and aggregation outputs

- **Fit-filter report:** source, analysis, dataset, parameter, estimate, relative SE %, relative CI width %, thresholds, included/excluded, reason.
- **Aggregation report:** aggregation group, dataset, X, per-member raw Y/fit Y, raw mean/SD/median, fit mean/SD/median/min/max, valid member counts, and definitions of each statistic.
- **Run manifest:** parser version, source file references, selected options, detected table/analysis types, counts, warnings/errors, produced file paths, and any explicitly applied group mapping.

## 8. Python and CLI interface expectations

### Illustrative Python workflow (target supported interface)

```python
import pandas as pd
from prism_extractor import PrismParser, PrismPlotter, summary_by_molecule
from prism_extractor.plotting import GroupResolver, FitFilter

# Read original Prism structures and saved analysis results.
doc = PrismParser("experiment.prism").parse()
print(doc.list_tables(), doc.list_analyses())
raw_long = doc.to_long_format()
fits = doc.summarize_all_analyses()

# Attach user-controlled experimental identities.
labels = pd.DataFrame([
    {"dataset": "Sample A", "molecule": "M1", "donor": "D1"},
    {"dataset": "Sample B", "molecule": "M2", "donor": "D2"},
])
plotter = PrismPlotter(
    backend="seaborn", resolver=GroupResolver(labels),
    color_by="molecule", shape_by="donor",
)

# Use Prism's saved fits, applying explicit uncertainty rules.
filter_rule = FitFilter("IC50", max_relative_se=100)
fig = plotter.plot_fitted(doc, analysis="analysis name", fit_filter=filter_rule)
if isinstance(fig, list):
    for i, one_fig in enumerate(fig):
        one_fig.savefig(f"fitted_{i}.png", dpi=300, bbox_inches="tight")
else:
    fig.savefig("fitted.png", dpi=300, bbox_inches="tight")
```

The above is illustrative: filenames, datasets, analysis names, and fit parameters must match the source document. **Do not** assume `IC50` exists for every saved analysis. Include an equivalent example without a grouping resolver for first-time users.

### CLI minimum examples

```bash
prism info experiment.prism
prism list-tables experiment.prism
prism list-analyses experiment.prism
prism export-tables experiment.prism --format wide --output ./tables
prism export-tables experiment.prism --format long --output ./tidy
prism export-analyses experiment.prism --output ./results
prism export-long experiment.prism --output ./results/all_measurements.csv
prism plot experiment.prism --type fitted --output ./figures/fits.png
prism merge run_A.prism run_B.prism --labels RunA RunB --export-long merged.csv
```

### CLI error conventions (proposed)

- Exit `0`: completed without fatal errors (with warnings summarized separately).
- Exit `2`: invalid CLI arguments or missing input.
- Exit `3`: invalid/unreadable Prism structure.
- Exit `4`: unsupported requested analysis or model operation.
- Exit `5`: export destination or filesystem error.
- Emit concise messages to stderr, optional structured report to a file, and no misleading success output after failure.

## 9. Nonfunctional and engineering requirements

| Area | Requirement | Release verification |
|---|---|---|
| Runtime | Python >=x.xx; define tested support matrix explicitly (current CI targets x.xx–x.xx). | CI installation and tests in each supported version. |
| Core dependencies | `pandas>=1.5.0`, `pydantic>=2.0.0`, `numpy` with compatible bounds established by tests. | Install package in a clean environment; core imports and calculations succeed. |
| Static plotting dependencies | `matplotlib`, `seaborn`, explicitly declared in package metadata, with tested supported versions. | A clean plotting install renders PNG, SVG, and PDF without hidden dependencies. |
| Developer dependencies | `pytest`, `pytest-cov`, `pytest-mock`, `black`, `isort`, `flake8`, `mypy`; docs/build tooling as needed. | Local development instructions reproduce CI checks. |
| Scientific fidelity | Preserve original measurements, units when known, input identity, model equation, and distinction between observed/saved/derived values. | Golden fixture value comparisons and mathematical unit tests. |
| Security | No unsafe ZIP extraction, archive traversal, unrestricted decompression, or writing outside specified destinations. | Malicious archive and filesystem tests fail safely. |
| Robustness | Idempotent parsing, deterministic data and sorting, safe cleanup, explicit partial success. | Repeated runs yield matching outputs and no stale temporary files. |
| Performance | Stream/limit large inputs where practical; benchmark representative mixed table/analysis archives. | Performance suite reports time, peak memory, and input sizes. |
| Logging | Structured diagnostics with file/table/analysis/UID and severity; no raw confidential measurements in error logs by default. | Error/warning fixtures produce expected structured records. |
| Testability | Synthetic fixture generator plus approved fixture corpus; test normal, edge, invalid, and security cases. | Required test classes run without missing local-only fixture files. |
| Documentation | Correct installation, API reference, CLI reference, examples, supported format and equation matrix. | Documentation snippets tested or executed in CI. |
| Distribution | Correct metadata, license, build artifacts, wheel/sdist validation, and reproducible releases. | Build and package smoke test on clean environment. |

### Suggested package dependency groups

```toml
[project]
requires-python = ">=3.10"
dependencies = [
  "pandas>=1.5.0",
  "pydantic>=2.0.0",
  "numpy",
]

[project.optional-dependencies]
plot = ["matplotlib", "seaborn"]
test = ["pytest>=7", "pytest-cov>=4", "pytest-mock>=3.10"]
```

Specify upper bounds only when compatibility evidence warrants them. If figure generation is considered essential to the default installed product, place the two static plotting packages in core dependencies instead of an optional group. A separate `requirements.txt` can be provided, but `pyproject.toml` must remain the single authoritative package declaration.

## 10. Test and acceptance plan

### Required fixtures

1. Valid XY dose-response with irregular concentrations and multiple Y replicates.
2. Grouped categorical table and one-way table.
3. A combined row-title/X table with MultiIndex and meaningful table title.
4. Duplicate table titles, duplicated dataset names under distinct sheets, and overlapping names across two input files.
5. Uneven replicate counts, missing observations, nonnumeric annotations, empty table, and unusual column labels.
6. Supported nonlinear regression with valid decreasing and increasing 4PL examples and known numeric answers.
7. Saved analysis containing undefined SE/CI or incomplete/failed fits.
8. Unknown analysis class that retains raw results and warns clearly.
9. Malformed JSON, absent CSV, truncated ZIP, traversal path, and oversized decompression fixture.
10. Figure fixtures for raw, fitted, parameter bar/jitter/table, grouped aggregate, and result sheet.

### End-to-end acceptance scenarios

**AT-01 — Inventory:** A valid file returns the correct number and labels of tables, datasets, and analyses, and users can identify each by stable UID.

**AT-02 — Preserve measurements:** Exported XY wide CSV retains recorded concentrations, replicate columns, and source row order; long CSV retains the same individual observations.

**AT-03 — MultiIndex:** A table with both row titles and X axis converts to long format with separate fields and no dropped measurements.

**AT-04 — No overwrite:** Two input files each containing “Dose response” and “Sample A” retain distinct observations and fits after merge and export.

**AT-05 — Saved-fit lookup:** Querying a known 4PL fit for X, Y, and EC90 reproduces independently calculated values; unsupported equation is rejected.

**AT-06 — Fit QC:** A strict relative-SE threshold excludes a poor fit, retains source values, and outputs an inclusion/exclusion report explaining why.

**AT-07 — Grouped aggregation:** Two datasets mapped to one molecule group produce correct replicate-first raw means and member-curve mean/range; plot labels do not imply a confidence interval.

**AT-08 — Static figures:** User saves raw, fitted, and parameter-summary plots; legends, scales, markers, axes, and statistics match underlying tables.

**AT-09 — Recoverable unsupported content:** Unsupported analysis class appears in inventory with raw results and a warning; supported analyses in the same file remain accessible.

**AT-10 — Invalid file security:** Archive traversal and malformed input cause controlled failure, no out-of-root writes, no leftover temporary directories, and nonzero CLI status.

**AT-11 — Clean install:** From a new virtual environment, the documented setup and all documented quick-start examples run on tested Python versions.

**AT-12 — Reproducibility:** Reprocessing the same inputs with the same options produces the same normalized CSV data and a manifest with consistent identifiers.

## 11. Prioritized implementation plan

### Release 0.2 — Core correctness and safe intake (P0)

- Replace unsafe archive extraction with validated extraction/limits and reliable temp cleanup.
- Introduce structured parse errors/warnings and intake manifest.
- Fix duplicate-table/name and multi-file collision behavior; use stable source keys.
- Correct X/row/replicate interpretation and round-trip normalization, especially MultiIndex and uneven replicate counts.
- Ensure wide CSV exports retain X/index fields.
- Validate supported 4PL equation before derived predictions.
- Align public API, README, CLI help, package dependencies, and metadata.
- Replace missing proprietary test fixture dependencies with synthetic/approved fixtures.

**Exit gate:** AT-01 through AT-05, AT-09 through AT-12 pass; clean installation and CI green.

### Release 0.3 — Scientific analysis and static visualization (P1)

- Complete grouping/alias workflows, source-aware composite keys, and blinded-label protections.
- Standardize saved versus derived fit summaries, QC flags, filter reporting, and inferred ICx methodology.
- Verify aggregated raw and saved-fit summaries with clear statistical definitions.
- Improve Matplotlib/Seaborn figures, layouts, legends, plot metadata, static PNG/SVG/PDF exports.
- Add structured JSON manifest output and expanded CLI error handling.
- Document supported analyses, equations, table shapes, and figure/gallery examples.

**Exit gate:** AT-06 through AT-08 pass; plot/image and package regression suites green.

### Release 1.0 — Stable user-facing package

- Freeze documented data contract and public APIs under semantic versioning.
- Establish dataset/format compatibility matrix, performance baselines, and sustained coverage gates.
- Publish validated package, migration notes, reliable examples, security policy, and release process.
- Support reliable pipelines across multiple Prism files with end-to-end auditability.

### Future candidates (P2; not prerequisites)

- Additional typed Prism analysis classes, contingent on representative test fixtures.
- Optional structured programmatic query interface for external automated tools.
- Optional preconfigured mappings for recurring experimental naming conventions, always user-controlled.
- Batch report bundles containing figures, tables, and manifests in a consistent directory structure.

## 12. Dependencies, assumptions, and decisions to resolve

| Decision | Proposed default | Why it matters |
|---|---|---|
| Supported Prism formats/versions | Claim support only for formats validated with fixtures | Format variation may break extraction assumptions |
| Duplicate visible names | Preserve raw titles plus canonical stable keys; never overwrite | Data integrity and joining |
| Ambiguous replicate layout | Validate metadata; fail/flag instead of guessing | Avoids misattribution of measurements |
| Unit policy | Retain explicit source units; user override only when unrecorded | Scientific interpretation of ECx and ICx |
| Unsupported analysis type | Preserve raw JSON + warning; do not pretend typed support | Honest interpretation of results |
| Invalid supported table | Structured partial result only when configured; otherwise fail | Prevents unnoticed omitted sheets |
| Default plot mode | Static Seaborn/Matplotlib | Minimized visualization dependency surface |
| Statistical derivations | Saved results are authoritative; annotate all derived values | No confusion between source and computed results |
| Default metadata join | Unique dataset name only when verified; otherwise composite UID key | Protects cross-file and cross-analysis grouping |
| Distribution model | Local open-source Python package and CLI first | Matches existing repository architecture |

## 13. Deliverables and definition of done

The PRD is considered implemented when the repository contains: (1) reliable extractor and collision-safe models; (2) validated canonical long/wide outputs; (3) faithful saved nonlinear-regression summaries and guarded 4PL lookups; (4) reproducible grouping, QC, and aggregation reports; (5) high-quality static figure exports; (6) documented, deterministic CLI and Python APIs; (7) secure input handling; (8) adequate synthetic reference fixtures, green CI, and packaging tests; and (9) documentation synchronized with real behavior.

**Release-blocking rule:** Any silent data loss, column shifting, unit fabrication, unsupported-model prediction, ambiguous-source overwriting, unsafe archive extraction, or mislabeled uncertainty statistic blocks release, even if downstream plots render successfully.

---

## Appendix A — Source-code map

| Capability | Repository files |
|---|---|
| Orchestration | `prism_extractor/parser.py` |
| ZIP/document parsing | `prism_extractor/extractors/base.py` |
| Table extraction | `prism_extractor/extractors/data.py` |
| Analysis extraction | `prism_extractor/extractors/analysis.py` |
| Data structures | `prism_extractor/models/containers.py`, `models/parsers.py`, `models/results.py` |
| 4PL calculations | `prism_extractor/curves.py` |
| Summaries and pivots | `prism_extractor/tables.py`, `plotting/tables.py` |
| Grouping and QC | `prism_extractor/plotting/grouping.py`, `quality.py`, `aggregation.py` |
| Static visualization | `prism_extractor/plotting/plotter.py`, `_sns.py` |
| CLI | `prism_extractor/cli.py`, `docs/CLI.md` |
| Packaging and CI | `pyproject.toml`, `.github/workflows/ci-cd.yml` |
| Tests | `testing/test_*.py` |

## Appendix B — Inspection and test limitations

This PRD is grounded in the supplied source snapshot, not an inspection of an external live GitHub repository. I inspected the implementation, README, CLI documentation, package metadata, tests, and CI configuration. In a targeted five-module test run, **87 tests passed and 2 failed because the expected `.prism` fixture was missing**. A full test invocation also encountered **2 collection errors** from other test modules referencing the same absent fixture; thus a complete green-suite result cannot be claimed. The supplied ZIP does not contain a representative Prism experimental file, so the PRD's proposed input-format guarantees require subsequent fixture-based validation. All acceptance criteria, performance targets, and future features above are proposals, not claims of current implementation.
