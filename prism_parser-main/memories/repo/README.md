# Prism Parser memory index

Baseline source commit: `8ba8b5df8e609af8d3a886a4c1a24966995439be` on `main`, origin `dualitastx/prism_parser_JN`. This index reflects the local worktree reviewed on 2026-11-16, including the three Playground fixes. Production state is recorded only where verified.

| Task | Memory and source |
|---|---|
| Find the role of any tracked file or trace the v3 request workflow | [File guide](../../docs/FILE_GUIDE.md), [repository README](../../../README.md#bot-workflow) |
| Find a bot function, input, slash alias or SDK dependency | [Bot tool and workflow catalog](bot-tools.md) |
| Build a cross-file data table, set derived fields or plot by molecule | [Data-table and plotting skills](bot-tools.md#data-table-and-plotting-skills-2026-11-20), [replicate-table and confirmation fixes](playground-fixes.md) |
| Trace a message, parse, plot, upload, download or CLI command | [Architecture and connections](architecture.md) |
| Start the bot, deploy it, verify a release or roll back | [Operations and deployment](operations.md), [redeploy runbook and 2026-11-21 bug table](operations.md#redeploy-runbook-for-azweb53i66j2neilcy-proven-2026-11-21) |
| Recover the original security, reliability, performance or quality backlog | [Backlog and root causes](findings.md#open-issues-and-priorities) |
| Trace private uploads, signed assets, package boundaries or regression tests | [Hardening, errors and verification](hardening.md) |
| Check a fixed bug, before/after behavior, error log or Playground evidence | [Playground fixes and error log](playground-fixes.md) |
| Check live natural-language routing and signed deliveries across all bot tools | [Natural-language validation](natural-language-validation.md) |
| Choose which GraphPad Prism analyses, file formats and automation to support | [Prism capability and integration research](prism-capabilities.md) |
| Design a Python Teams app, Azure workers and a tenant rollout | [Teams and Azure architecture research](teams-azure-research.md) |
| Port the added Prism library functions, skills and docs into the bot | [Pinned upstream audit](upstream-integration.md), [implementation plan](../../../docs/superpowers/plans/2026-11-17-prism-library-bot-integration.md) |
| Recover implementation rationale and older behavior | [Project history](prism_parser_project.md), [plan history](prism_parser_plan.md), [earlier project summary](project-knowledge.md), [changelog](../../CHANGELOG.md) |

## Current implementation session

Start with [the 2026-11-18 session handoff](session-handoff.md) to resume upstream integration. Tasks 1–6 are independently reviewed. Task 7's functional Playground and package verification and the expanded parity work are recorded in [integration branch replay](natural-language-validation.md#2026-11-18-integration-branch-replay). Authenticated Teams rollout and the acknowledgment performance gate remain open.

The v3 documentation update refreshes the [repository README](../../../README.md) and [application README](../../README.md), adds the tracked [file guide](../../docs/FILE_GUIDE.md), and aligns the architecture notes with combined CSV delivery. The guide covers every tracked path, including archived diagnostics. The 10-second acknowledgment gate, tenant authentication and Teams/Azure runtime checks remain open.

## Knowledge graph usage

Graphify is retired (archived in [docs/archive/graphify](../../../docs/archive/graphify/README.md)). Consult the Understand-Anything graph at `.ua/knowledge-graph.json` from the Git root before any change or new feature:

```text
/understand-chat "how does tool_merge_files route and deliver results"
/understand-explain prism_parser-main/app.py
/understand-onboard
/understand-dashboard
/understand
```

`/understand` rebuilds incrementally from `.ua/fingerprints.json`; run it after code, configuration or memory changes and commit the updated `.ua/` graph files. `.ua/intermediate/` and `.ua/.trash-*` are not tracked. Exclusions live in [.ua/.understandignore](../../../.ua/.understandignore). Check graph file paths and line numbers against the checkout. Dynamic calls, runtime state and unsupported formats may be absent. Use source and runbooks for exact behavior.

For a behavior change, update the current catalog or architecture and the relevant verification procedure. For a bug, record the symptom, affected entry point, source evidence, status and retest in the matching issue or fix log. Keep historical evidence dated and omit credentials and customer data. Refresh the graph from the Git root after updates and run an `/understand-chat` query to confirm the edited material is reachable.

## Release 0.2 reliability work (2026-11-23)

Audit and plan: [PRD audit summary](../../../docs/prd-audit/08-audit-summary.md) and [traceability matrix](../../../docs/prd-audit/02-prd-requirements-traceability.md) (post-implementation status and test evidence at the end). Contracts: [data contract](../../docs/DATA_CONTRACT.md), [changelog](../../CHANGELOG.md). Plan: `docs/superpowers/plans/2026-11-23-prism-prd-0-2-reliability.md` (the untracked `.superpowers/sdd/` workspace was deleted after the final review).

New modules: `prism_extractor/errors.py`, `models/report.py`, `export.py`; `testing/fixtures.py` plus `test_archive_safety`, `test_cli`, `test_errors`, `test_export`, `test_extraction_fidelity`, `test_fitted_path`, `test_intake_report`, `test_long_format`, `test_public_api`.

Decisions: D1 intake report `PrismDoc.report` plus `PrismParser(strict=)`. D2 long-format `x` is measured X for combined tables, `row_title` added, `layout_inferred` on every frame. D3 legacy fitted-plot path deleted. D4 error classes and exit codes 2-5. D5 `concat` raises on collisions, CLI auto-labels by file stem. D6 result-table truncation parameterized. D7 numpy declared (plotting stays `[plot]`). D8 figure and query caps parameterized. D9 manifest deferred to 0.3.

Controller rulings: (a) the raw_datasets collision guard raises only when colliding datasets differ in content. (b) The plan's "remaining parametrized cases must pass as written" for `test_fitted_plot_matches_same_title_fits_by_raw_dataset_id` was a plan defect; the test was rewritten to reviewed-path semantics. (c) `test_numpy_is_declared` uses a regex because CI runs Python x.xx. (d) The default fitted figure now shows concentration (linear unless `xscale="log"`); the bot default `xscale` is `"linear"`.

Verification facts: full suite 291 passed, 0 failed at HEAD `fda671e` (285 at the end of Task 9; the final fix wave added 6 tests). Clean-install check passed in a fresh venv (`import prism_extractor`, `prism --help` exit 0); Python x.xx not run locally. Audit matrix after the work: 21 of 39 requirements `COMPLETE — VERIFIED` (P0 11 of 17), 14 PARTIAL, 4 MISSING; open for x.xx/x.xx: FR-011, 016, 018, 024, 025, 030, 031, 035, 038. Not verified: Prism-displayed values for real files, performance at 100 MB, branch coverage. Residual observations are listed in the matrix file.

Final fix wave (`fda671e`): `_note` replaces a same-key record when the new one is more severe (corrupt dataset becomes error `dataset_unreadable`, strict raises). Result-sheet read failures are warning `result_sheet_unreadable`. Missing dataset names are warning `dataset_missing`. CLI `_parse` prints error and warning records to stderr as `prism: <level> [<code>]: <message> (<sheet or file>)`, with `layout_inferred` collapsed to one line. `--strict` is on all 8 parsing subcommands (exit 3). `concat` tags `source_file` as `label:file`. CI import check runs `python -I` from the runner temp dir (job never run yet).

Branch `22Nov2026-edits-JN` pushed to origin at `fda671e` (17 commits). No PR, no merge to `main`.

Open residuals: duplicate-label `_table_rows` guard not added (would flag legitimate replicates); `--strict` prints only the error line; export-long and export-analyses bypass `write_csv` overwrite gating; `UnicodeDecodeError` on `document.json` untyped.

Knowledge graph: `.ua/` was refreshed incrementally on 2026-11-23 and indexes `a637978` (`meta.json` `gitCommitHash`); later commits are not in it. Refresh with `/understand` (incremental); `prepare-incremental.mjs` needs a clean tree for relevant files, so stash `CLAUDE.md`, `.serena` and `Prism Parser implementation plan.txt` first. The saved graph has no `code-lessons.json` and no container labels (layers show default cluster names). Do not claim the graph is current until `/understand` succeeds for the revision you mean.

## Teams figure design system P0 (2026-11-24)

Spec `docs/superpowers/specs/2026-11-23-teams-figure-design-system-p0-design.md`, plan `docs/superpowers/plans/2026-11-23-teams-figure-design-system-p0.md`. Docs: [plot design](../../docs/PLOT_DESIGN.md) and [acceptance gallery](../../docs/plot_design/ACCEPTANCE.md), [Teams capabilities and dated follow-ups](../../docs/MICROSOFT_TEAMS_CAPABILITIES.md), [artifact downloads](../../docs/ARTIFACT_DOWNLOADS.md). Local skills: `.claude/skills/scientific-visualization`, `.claude/skills/teams-adaptive-cards`. Rules: root AGENTS.md, section "Figure and Teams rules". Dated: manifest RSC `File.ReadSelected.User` from 2027-01-15; certificate, FIC or managed identity for the file token before 2027-03-01. Decisions: at most 12 panels per tool call, 12-category split, Teams preview <= 1024 px, publication 3000x2100 (multi-panel fitted inside), data CSV without series names, `xscale`/`yscale` are tool args, busy card keeps downloads, file token only on msteams.
