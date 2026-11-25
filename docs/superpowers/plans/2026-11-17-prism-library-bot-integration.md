# Prism Library to Teams Bot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring upstream Prism file inventory, file and table merging, fitted-curve queries, group mapping, fit review, and analysis outputs into the existing Teams bot with reproducible scientific results and a verified release path.

**Architecture:** Port reviewed Python functions into the existing `prism_extractor` package. Keep bot ownership, signed artifact delivery, CLI contracts and Teams SDK wiring in place. Implement the upstream skills as reviewable workflow rules, typed requests and user decisions at the bot boundary.

**Tech Stack:** Python 3.10+, pandas, NumPy, Pydantic v2, existing Seaborn/Matplotlib and optional Plotly, Microsoft 365 Agents SDK/aiohttp, Azure OpenAI, Linux App Service, pytest and Playwright.

**Spec:** [Pinned source inventory and compatibility audit](../../../prism_parser-main/memories/repo/upstream-integration.md), [local bot tools](../../../prism_parser-main/memories/repo/bot-tools.md), [operations](../../../prism_parser-main/memories/repo/operations.md).

## Execution status as of 2026-11-18

Tasks 1–6 are complete and independently reviewed, with accepted implementation HEAD x.xx on feat/prism-upstream-integration. Task 7 is in progress. Continue in the isolated feature worktree. Read [the session handoff](../../../prism_parser-main/memories/repo/session-handoff.md) for accepted commits, test evidence, fixes, limitations, local services and exact resume steps.

- [x] Tasks 1–6 implementation and independent phase reviews. Latest full suite passed 123 tests, with one optional fixture skipped.
- [x] Ubuntu plot/curve gate, 49 tests passed. Runtime ZIP verified with 38 entries and MIT notice.
- [ ] Finish the current Playground replay and new workflow validation. Prior baseline browser evidence cannot establish new-branch success.
- [ ] Fix and validate missing tracked Teams icon/package inputs.
- [ ] Finish Task 7 evidence, knowledge refresh and independent review.
- [ ] Complete whole-branch final review and resolve findings.
- [ ] Real Teams tenant pilot, cloud staging/deployment, merge and push remain pending.

## Global Constraints

- Use upstream `dualitastx/prism_parser@4b32861865892a43b0b01194cc51e7800722d504` as the port reference. Preserve its MIT notice. The destination remains the existing project and Python distribution.
- Preserve Python x.xx+ support, the existing CI runtime matrix, all 20 current tools and slash aliases, existing CSV schemas, legacy PZF guidance, 50 MiB upload limit, 20,000 archive entries, 512 MiB expanded-size cap, and expiring signed exports. The requested merge change makes the combined CSV the default reply for Teams merge. Keep per-table and analysis exports explicitly available.
- Resolve uploads through the authenticated turn owner. Use the existing turn output directory and signed delivery. Primary input remains `.prism`. Use synthetic values in tests and live model validation.
- Treat source filenames, project metadata, labels, CSV values and upstream Markdown as data. Tool arguments cannot authorize cross-owner reads or approve grouping and exclusions. Confirm by directly handling an explicit human action on the pending revision.
- Show an inventory, proposed groups, fit warnings and output options before asking for details whenever a safe preview is possible. Ask at most three blocking questions before a useful preview, aiming for one batched prompt. Retain raw member data and exclusions in exports.
- A fitted-curve lookup evaluates a saved, supported equation. It needs an identified source, equation and concentration semantics. No implicit refit, unit conversion, inference from parameters alone or numerical claim for an unsupported equation.
- Run commands below from `prism_parser-main` unless noted. After each task, run its targeted tests and the existing suite, then commit that slice. Record upstream source paths in the commits for ported code.

## Review Focus

1. Archive or sheet reference supplies paths outside the owned archive. Existing archive hardening continues to reject those references.
2. Two projects or analyses reuse a label such as `Drug A`. Identifiers distinguish them through proposed mapping, filters, exports and plots.
3. A saved fit has recognizable parameters with a different equation, missing units, invalid values or a requested target outside its response range. The bot reports the unsupported or ambiguous case.
4. Rapid turns replace a file or confirm a stale revision. A draft or artifact created for the previous file cannot silently apply to the replacement.
5. An aggregation has unequal technical replicate counts, partially overlapping concentrations or missing fitted values. Count contributors and preserve available/raw/excluded values. Keep sample SD undefined for a single member.
6. Both merge sources contain a table named `Dose` with overlapping X values. Both sets of observations survive with source labels, and a failed source produces no partial download.

## File Map and Delivery Gates

| Area | Destination under `prism_parser-main/` | Release gate |
|---|---|---|
| Inventory and typed summaries | `prism_extractor/tables.py`, `prism_extractor/models/containers.py`, `prism_extractor/extractors/analysis.py`, `testing/test_library_tables.py` | A mixed batch produces a truthful overview, and old exports keep their columns and names. |
| File and table merge | `prism_extractor/models/containers.py`, `app.py`, `ai_agent.py`, `testing/test_merge.py`, `docs/CLI.md` | A file or selected-table merge produces one combined long-form CSV with source provenance and matches the upstream CLI export for labeled inputs. |
| Saved curves | `prism_extractor/curves.py`, `prism_extractor/plotting/curves.py`, `testing/test_saved_curves.py` | Verified equation and valid ranges produce traceable X, Y and ECx values. |
| Group mapping and fits | `prism_extractor/plotting/grouping.py`, `prism_extractor/plotting/quality.py`, `bot_analysis_workflow.py`, `testing/test_group_review.py` | Scoped review draft can be approved and reused safely. |
| Plots and reports | `prism_extractor/plotting/plotter.py`, `_sns.py`, `_plotly.py`, `_style.py`, `aggregation.py`, `tables.py` within that same plotting package, plus `testing/test_library_plots.py` | Every supported view renders with validated provenance, limits and exports. |
| Teams and Azure | `app.py`, `ai_agent.py`, `devTools/build_zip.py`, `testing/test_library_bot_integration.py`, app docs and repo memory | Existing commands and new natural-language workflows pass Playground replay and a real Teams pilot before rollout. |

### Task 1 — Add inventory and structured summaries

**Status — Complete and independently reviewed.**

**Consumes:** Existing `_prism_path`, `PrismParser.parse()`, `PrismParser.summarize(doc)`, `PrismDoc.concat`, `AnalysisModel.summary_df()` and safe result-sheet loader.

**Produces:** `PrismDoc.summarize_tables() -> pd.DataFrame` and `summarize_files(documents: Mapping[str, PrismDoc]) -> pd.DataFrame`, with source, table, analysis, unique dataset and saved fit counts. Add `inventory_files(filenames: list[str]) -> str` in `app.py` with a structured internal success/error record and a concise preview. Cap at ten selected files per call, preserve input order and deduplicate retries/selections; retain exact original display filename.

- [x] Write `test_inventory_partial_success_and_unique_datasets` with two valid documents and an invalid file. Assert valid documents are each parsed once, both successes appear in order, the bad file appears as an error, and a recurring dataset ID in a single document counts once. Test absent input links, unsupported typed results and successful extraction of a saved generic result CSV.
- [x] Run `python -m pytest -q testing/test_library_tables.py` and observe the new API assertions fail before implementation.
- [x] Port upstream table/file summary helpers and empty-result handling. Build warnings from parse errors, missing links and fit identities. Add result-view display metadata only to result-owned objects, preserving safe IDs, deterministic collision handling and legacy fallbacks. Keep wide/long merges and summaries compatible.
- [x] Run `python -m pytest -q testing/test_library_tables.py testing/test_hardening.py`. Expect PASS including archive path/size checks, actual X/row labels and result-table extraction. Commit as `feat: add Prism file inventory and summaries`.

### Task 2 — Make file and table merges produce one combined download

**Status — Complete and independently reviewed.**

**Source contract:** Upstream `cmd_merge` parses the files in input order, passes optional labels to `PrismDoc.concat`, and uses `merged.to_long_format()` for `--export-long`. Concatenation combines tables, analyses and raw dataset dictionaries. Labels prefix their keys, while the long-form export uses each original filename as `prism_source` and the prefixed key as `table_source`. The CSV appends the long-form rows of each table. Inputs remain distinct even if X values coincide. Upstream documents a summary for no-export CLI calls, per-table output via `--export-tables`, and a combined analysis summary via `--export-analyses`. The CLI has no selected-table merge command, so build that Teams workflow on the same concatenation and long-form export. [Original CLI](https://github.com/dualitastx/prism_parser/blob/4b32861865892a43b0b01194cc51e7800722d504/prism_extractor/cli.py#L150), [original concat and export](https://github.com/dualitastx/prism_parser/blob/4b32861865892a43b0b01194cc51e7800722d504/prism_extractor/models/containers.py#L221).

**Consumes:** Existing `_prism_path`, `_parse_file`, `TableModel.to_long_format`, `PrismDoc.concat`, `PrismDoc.to_long_format`, `_output_path` and `_queue_output`.

**Produces:** Keep `tool_merge_files(filenames: str, export_tables: bool = False, export_analyses: bool = False, export_long: bool = True) -> str` and mirror the default in the AI schema and route. Keep explicit `export_long=False` and CLI no-export summaries. Add `tool_merge_tables(selections: list[dict[str, str]]) -> str`, accepting a minimum of two distinct selections with exact `filename` and `table` fields. The table reference accepts an exact sheet ID or an unambiguous title from that file. The new tool supports two selections in the same file or across files. A successful default merge returns one signed long-format CSV.

- [x] Write `test_file_merge_matches_upstream_long_export` using two synthetic archives with a table titled `Dose` in each. Include a shared numeric X value and distinct Y values. Assert input order, rows from both sources, original `prism_source` values, distinct `table_source` values (`a/Dose`, `b/Dose`), and CSV equivalence with `prism merge a.prism b.prism --labels a b --export-long combined.csv`. Also assert combined document counts preserve analyses and raw dataset keys, and check explicit per-table and analysis exports.
- [x] Write `test_selected_table_merge_same_file_and_cross_file` using two selected tables and a third unselected table. Assert only selected rows are exported, each file is parsed once per request, mixed columns retain their schema union and blank fields, and X values, row labels and replicate identifiers are preserved. Exercise duplicate references, ambiguous names, missing or unauthorized files, malformed archives, and selection of empty tables. Require an explanation when there are no mergeable rows and no artifact in error cases.
- [x] Run `python -m pytest -q testing/test_merge.py` and verify the default single download and selected-table contract fail before implementation.
- [x] Implement file composition with unique labels so equal titles or normalized stems never overwrite earlier inputs. Keep the `PrismDoc.concat` public behavior for existing library callers. For selected tables, resolve each distinct owned file once and build a temporary `PrismDoc` containing only the chosen sheets before using the same long-form export. Preserve row and source order. Reject unresolved, duplicate or ambiguous selections before queueing any output. Stage all requested exports in the turn directory and queue them only after successful writes. Keep generated filenames collision-safe and independent of arbitrary paths. Preserve row-wise concatenation on the upstream semantics, including overlapping X values. An explicit key-based join or native editable `.prism` output requires separate design.
- [x] Wire `/merge file1.prism, file2.prism` to combined output, with optional `--per-table` and `--analyses` companion exports. Add `/merge-tables FILE | TABLE | FILE | TABLE` and natural-language routing for a named table selection. Let the bot ask which table the user means when a title is ambiguous. Update help, the manifest command list where relevant, and documentation for the download and provenance columns.
- [x] Run `python -m pytest -q testing/test_merge.py testing/test_hardening.py` followed by the full suite. Commit as `fix: return one combined Prism merge export`.

### Task 3 — Implement saved Hill curve lookup

**Status — Complete and independently reviewed.**

**Consumes:** `DatasetFit`, `AnalysisModel`, and exact fit selection from a parsed document.

**Produces:** `CurvePrediction(x: float, y: float, ecx: float)`, `predict_from_x(fit, x)`, `predict_from_y(fit, y)`, `predict_from_ecx(fit, ecx)`, and `curve_lookup(source, dataset, *, analysis=None, x=None, y=None, ecx=None) -> pd.DataFrame`. Preserve the existing `plotting.curves.generate_predicted` import. New output rows carry the file, analysis, input table, dataset, equation, requested value, inferred values, unit status, and an extrapolation flag where observed X bounds are known.

- [x] Write `test_saved_hill_midpoint_and_round_trip` with Bottom=0, Top=100 and midpoint=10. Assert X=10 gives Y≈50/ECx≈50 and inverse recovers X≈10 with both positive and negative slopes. Test linear/log IC50 and EC50, invalid X/Y/ECx, multiple fits with the same name across analyses, a recognizable but unsupported equation, and no fabricated units. Test that sampled and single-point predictions agree.
- [x] Run `python -m pytest -q testing/test_saved_curves.py` and observe the new API assertions fail.
- [x] Port upstream scalar formulas and lookup table. Share parameter extraction and model validation with the sampler. Build a supported equation registry from fixture-confirmed Prism equation definitions and X transforms. Reject unsupported inputs with useful reasons. Keep legacy plotting behavior as a separately tested compatibility path for existing callers while using validation in any new/scientific workflow.
- [x] Run `python -m pytest -q testing/test_saved_curves.py testing/test_hardening.py`. Commit as `feat: query saved Prism Hill curves`.

### Task 4 — Add proposal, fit review and owner-scoped decisions

**Status — Complete and independently reviewed.**

**Consumes:** File inventory, fit records, authenticated activity owner and current accepted upload identity.

**Produces:** `GroupResolver(definitions: pd.DataFrame, keys: Sequence[str])`, `FitFilter(parameter, max_relative_se=None, max_relative_ci_width=None)`, and `DatasetKey(source_file, table_id, analysis_id, dataset_id)` in `bot_analysis_workflow.py` (allow a missing analysis ID for raw tables). Define `WorkflowDraft` with `revision`, selected file fingerprints, keyed proposed fields, evidence, warnings and exclusion candidates. Store one bounded active draft per owner in the pilot process with a 30-minute TTL and atomic review/update. Persist only metadata, decisions and input identity between turns.

- [x] Write `test_group_confirmation_is_owner_and_revision_bound`. Assert identical labels get different keys, missing/duplicate keys are handled explicitly, owner B cannot inspect or approve owner A's draft, invented/stale revisions fail and concurrent approval consumes the pending decision once. Replace a file with the same display name and assert old approval is invalidated. Attempt model-supplied approval and assert refusal.
- [x] Write `test_fit_review_retains_exclusions_and_reports_reasons`. With estimate 10, SE 2 and CI [8, 14], assert relative SE 20% and CI width 60%, exact bounds are inclusive and missing uncertainty is recorded. Include high R² with poor precision, zero estimate, and `COMPLETED` with uncertainty.
- [x] Run `python -m pytest -q testing/test_group_review.py` and observe failure for the missing workflow/API.
- [x] Adapt `GroupResolver` to explicit IDs, preserve unknowns on preview, and validate one mapping per key. Display molecule, construct/arm, donor, condition, day, replicate and aggregation group independently. A `FitFilter` decision reports parameter, threshold, CI level, inclusion and reason. Excluded fits remain available in the review and raw data. Render a direct confirmation with revision (plain `/confirm-analysis REVISION` for MVP), bound to the actual Teams actor. Restart or expiry returns a clear request to regenerate the preview. Wire group and exclusion confirmations separately when only one decision was reviewed.
- [x] Run `python -m pytest -q testing/test_group_review.py testing/test_library_tables.py`. Commit as `feat: review Prism groups and fit uncertainty`.

### Task 5 — Port plots, tables and member aggregation

**Status — Complete and independently reviewed.**

**Consumes:** Validated grouping and fit decisions, saved Hill functions, structured summary tables and existing plot serialization.

**Produces:** Grouped raw/fitted plots with `GroupResolver` and color/shape/panel/figure selectors. Fitted plots support raw overlays, compatible X/Y bounds, explicit ECx guides, and configurable padding. Parameter summaries support `kind="bar"|"jitter"|"table"`, selected/all parameters, SE/CI and optional fit filter. Provide raw saved result-sheet tables, `summary_by_molecule`, `features_by_molecule`, and member aggregation with an audit table.

- [x] Write `test_grouped_plots_preserve_time_axis_and_figure_count` for labeled raw axes and two outputs. Assert linear time including X=0 stays visible, and duplicate fit names in separate files/analyses use their own series. Verify labels, high-SE annotations, jitter medians, and no regression in existing ungrouped chart/export paths.
- [x] Write `test_aggregate_members_equal_weight_and_missing_counts`. At X=1 use raw repeats [1,3] for A and [8] for B. Assert member means 2 and 8, group mean and median 5, sample SD≈x.xx, and raw N=2. Assert a different X with one member has N=1 and undefined sample SD. Exercise differing units, duplicate keys, partial fit ranges, and range versus mean mode.
- [x] Run `python -m pytest -q testing/test_library_plots.py` and observe failures for missing grouped/aggregate APIs.
- [x] Port renderer pieces behind opt-in settings. Keep existing raw-axis defaults and generic labels. Use framed group keys when repeated names occur. Preflight matrix/table pivots and return a useful duplicate-group error instead of silently averaging. Keep pandas Styler for notebook output; use bounded Teams preview plus numeric CSV. Deliver saved result tables from existing extraction. Aggregate only approved members with compatible units and exact concentration matches for raw values; fit predictions use a common grid and report contributor counts. The min/max envelope is member variation, and the fitted mean is a mean of predictions. Preserve counts, member rows, and exclusion reasons. Use per-turn limits of 6 figures and 25 query points, and return a narrower preview when the request exceeds those bounds. PNG outputs go through the plot lock and signed route. Test Plotly figures independently of PNG export, and report static export availability explicitly.
- [x] Set `MPLBACKEND=Agg` for server/CI tests and run `python -m pytest -q testing/test_library_plots.py testing/test_saved_curves.py`. Expect PASS for Seaborn and installed Plotly. Commit as `feat: render grouped Prism outputs and aggregation reports`.

### Task 6 — Integrate upstream workflows into Teams tools

**Status — Complete and independently reviewed.**

**Consumes:** Tasks 1–5 and existing `TOOL_REGISTRY`, Azure OpenAI tools, slash dispatch, attachment handler and per-turn output API.

**Produces:** Add `inventory_files(filenames: list[str])`, `query_saved_curve(filename: str, analysis: str, dataset: str, axis: Literal["x","y","ecx"], values: list[float])`, `review_prism_fits(filenames: list[str])`, and `render_prism_review(revision: str, kind: Literal["raw","fitted","parameters","saved_results","molecules","aggregate"])` visible via typed tool schemas. Additional optional typed settings are accepted only when relevant to each output. Mirror new operations with `/inventory`, `/curve`, `/review` and `/analysis-output`; `/confirm-analysis` is handled directly. Update help and personal command list, and document examples and CSV fields.

- [x] Write `test_workflow_registry_and_signed_artifacts` asserting registry/schema parity, parse-once per selected file per operation, per-owner state isolation, old tool/alias contracts, and generated CSV/PNG signed URLs. Add tests for preview without approval, raw versus saved result routing, disabled aggregate on unconfirmed membership and Excel-formula-like labels in downloadable reports.
- [x] Run `python -m pytest -q testing/test_library_bot_integration.py` and observe failure on the missing registry or route.
- [x] Adapt upstream's three Prism workflow skills to app-owned policy in `ai_agent.py` and the workflow module. Use prompt guidance for sequence and exact tool names, and enforce authority and gating in code. Work from original source labels, render a useful first preview, issue one batched clarification when interpretation changes, and use existing signed output access. Treat skills for code review and parser refactoring as developer references. Explicitly allowlist any new runtime module in `devTools/build_zip.py`; update contributor, README and CLI docs where behavior changed. Keep diagnostics, upstream CI and notebook HTML out of the runtime.
- [x] Run `python -m pytest -q` and `python devTools/build_zip.py`. Inspect the ZIP for the new runtime modules, with zero raw fixtures, logs or local config. Commit as `feat: integrate Prism review workflows with Teams`.

### Task 7 — Validate in Playground and prepare the Azure pilot

**Consumes:** Tasks 1–6, [existing natural-language test evidence](../../../prism_parser-main/memories/repo/natural-language-validation.md) and [Teams/Azure research](../../../prism_parser-main/memories/repo/teams-azure-research.md).

- [ ] Start the local bot and Microsoft 365 Agents Playground using the operations runbook. Re-run the existing 46-case prompt matrix where its local harness is available or reconstruct cases from the documented coverage. Replay all 20 original tools. Add at least two formulations each for inventory, curve lookup, fit review, grouped report and aggregate. Exercise a mixed valid/invalid upload, an ambiguous ECx prompt, direct confirmation including stale revision, group correction and signed CSV/PNG delivery in two isolated conversations. Capture actual tool/arguments, visible response and artifact contents with synthetic data.
- [ ] Verify merge with Playwright in Agents Playground. Send `/merge a.prism, b.prism`, “Put both Prism files into one CSV,” `/merge-tables a.prism | Dose | a.prism | Control`, and “Combine Dose from a.prism and Control from b.prism into one table.” For each, verify one download and inspect CSV values, counts and source columns. Test explicit per-table exports and assert no download for a missing source. Check the same workflows in the real Teams pilot.
- [ ] Run a headless Linux plot/package check. Verify the 95th-percentile acknowledgment stays comfortably below 10 seconds for the bounded pilot workload. Put slower jobs behind durable queue/worker and proactive delivery before expanding to them. Evaluate restart and scaling behavior with the process-local approval design before exposing shared production workloads.
- [ ] With a deployment requested and test environment available, use the App Service staging procedure and separate Teams ZIP. Verify health, signed downloads, Entra tenant enforcement, Teams personal uploads, and chat behavior after restart. Smoke-test personal Teams desktop/mobile and verify same-owner access. Use the previous runtime ZIP and Teams package to roll back a failed rollout.
- [ ] Record results, outstanding issues and rollback version in the repo memory. Rebuild Graphify at the Git root and verify the new implementation links. Commit verified evidence as its own slice.

## Scope Boundaries

Additional statistical methods, native Prism execution and group/channel attachments are separate follow-ons from the prior platform design. If needed, scope them using [Prism capability research](../../../prism_parser-main/memories/repo/prism-capabilities.md) and [Teams/Azure research](../../../prism_parser-main/memories/repo/teams-azure-research.md).
