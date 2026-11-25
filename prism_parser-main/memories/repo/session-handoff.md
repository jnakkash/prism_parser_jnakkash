# Prism integration session handoff

Updated 2026-11-18. This is the current resume entry point. Read [the plan](../../../docs/superpowers/plans/2026-11-17-prism-library-bot-integration.md), [upstream audit](upstream-integration.md), [bot tools](bot-tools.md), and [operations](operations.md) alongside this page. Historical test notes describe earlier versions.

## Workspace and objective

Continue in `C:/Users/Jacques Nakkash/.codex/worktrees/prism-integration/Prism_parser_JN_v3` on branch `feat/prism-upstream-integration`. Accepted implementation HEAD is `6409e39`. The user requested subagent implementation with independent review after each phase. Original checkout is `C:/Users/Jacques Nakkash/Documents/python/Prism_parser_JN_v3`, whose main branch checkpoint is `86ad822` with message `before updates from constantine repo`. Feature work has local commits. Merge, push, deployment and real Teams pilot remain pending.

Source reference is `dualitastx/prism_parser@4b32861865892a43b0b01194cc51e7800722d504`. A pinned clone is in the original checkout's ignored `graphify-out/cache/upstream-prism-4b32861`. Use the existing Microsoft 365 Agents SDK/aiohttp bot and preserve existing tool contracts. The feature branch has 25 registered tools.

## Latest Playground and package checkpoint

The 2026-11-18 parity replay passed the 46 original-tool checks and delivered the new workflows with signed CSV/PNG results. The shared opening help, named chart renderers, saved result-sheet image previews, upload guidance, and aggregate row limit are implemented. The prepared manifest icons are tracked and both ZIP builds passed inspection. See [validation evidence](natural-language-validation.md#2026-11-18-integration-branch-replay) and the [expanded parity plan](../../../docs/superpowers/plans/2026-11-18-prism-playground-parity.md). The pilot remains gated on HTTP acknowledgment latency and authenticated Teams/Azure checks.

## Accepted phases and fixes

| Task | Final accepted commit | Full Windows suite at that phase |
|---|---|---|
| 1 Inventory and summaries | `9d1b907` | 36 passed, 1 skipped |
| 2 File and selected-table merge | `5dfd9c4` | 49 passed, 1 skipped |
| 3 Validated saved Hill lookup | `c190239` | 74 passed, 1 skipped |
| 4 Grouping and fit review | `b36f158` | 88 passed, 1 skipped |
| 5 Grouped plots and member aggregation | `4f57116` | 112 passed, 1 skipped |
| 6 Teams workflow integration | `6409e39` | 123 passed, 1 skipped |

All six passed independent spec and code quality review after corrections. The skipped test needs a local optional scientific fixture and skips in the clean worktree.

Inventory retains raw IDs, disambiguates duplicate fits and releases parsed documents between files. Merge returns one signed combined CSV by default, preserves sources, rejects incomplete whole-file inputs and resolves selected sheets by unambiguous title or ID. Axis-only tables contribute zero Y observations. Saved lookup validates model name and symbolic definition, keeps merged document origin, and leaves bounds unknown when response assignments are inferred. Group and exclusion proposals have independent owner/revision/file-fingerprint approval, decimal threshold arithmetic, bounded previews and complete details requirements. Strict plots use explicit XData, preserve raw observations for unsupported curves and distinguish scoped fit identities. Aggregation uses equal member weights, explicit units/transforms, exact native bounds and counts. The Teams transport requires a nonempty connector activity ID before enabling approval. Aggregate CSVs retain source X/Y, normalized values and usability reasons. ZIP packaging includes the exact MIT license.

## Task 7 work in progress

Playwright CLI 0.1.17 and Microsoft 365 Agents Playground 0.2.24 are cached. The current replay uses Edge, real local Playground, synthetic files and the configured live Azure OpenAI model. Completion of the updated 46-case replay and new workflow cases has not been verified at handoff. Prior 46/46 evidence in natural-language-validation.md applies to the older baseline. Do not present it as new-branch validation.

The validation worker was `implement7`; it was stopped for this handoff. Resume with a fresh worker or the saved scripts. Its latest report said bot port 13984 and Playground port 56150 were running. It found that multiple browsers sharing one Playground server receive the same conversation broadcast. It was changing to separate Playground instances/ports and explicit conversation IDs. Recheck active processes and ports before restarting. Default delivery mode produced nonempty connector IDs. Under load some replies exceeded ten seconds. Measure actual HTTP acknowledgment p95 and record any unmet release gate. Keep production rollout pending until the result is understood.

Ignored evidence and scripts are in worktree `graphify-out/cache/playground-variations`, `playground-live-browser`, and `live-nl`. `bot.py` reads only Azure OpenAI settings from the original checkout's ignored .env into process memory. Preserve credential confidentiality. Add new validated synthetic equation fixtures for saved lookup, group confirmation, output and aggregate cases. Original synthetic legacy maker lacks a symbolic model and serves the original tools.

Ubuntu Python 3.12 independently passed all 49 plot/curve tests on integrated code. Runtime ZIP built with 38 entries, exact LICENSE, all Python compiling, safe paths and no fixtures or configuration. Recorded SHA256 is `e392ad3502d180b72589e46f4cb1526c5456321c4381d1cfef77ce69e3fb6809`, 132523 bytes. Later builds may differ. Temporary Linux dependencies reside in ignored `graphify-out/cache/linux-verification/venv`. Windows Seaborn PNG and both figure backends pass. Optional Plotly PNG fails locally with Kaleido/Choreographer `Chromium.get_cli` rejecting `headers`; report clearly and keep Seaborn as default.

Teams ZIP build failed in clean checkout because both icons are ignored/untracked. Existing original color icon contains Teams branding/screenshot text; outline is uniformly opaque. Root prepared replacement prism glyph assets in ignored `graphify-out/cache/teams-package-icons`: 192x192 color and white transparent 32x32 outline. Worker was asked to copy them into appManifest, explicitly track only those assets, test packaging and commit the fix. Verify whether this happened. It was pending at last verified HEAD. This packaging change is required before claiming reproducible Teams package success.

## Resume procedure

1. Read AGENTS.md and this entry, query Graphify, inspect git status/log and the active process list. Preserve ongoing validation artifacts and unrelated `.serena/` files. A tracked `devTools/m365agentsplayground.log` was dirty from test runtime. Keep its generated contents out of release commits.
2. Resume Task 7 from its brief. Complete original-tool and new workflow variations, signed download content checks, two isolated conversations, file/table merge, stale revision, failed-input and approval paths. Verify actual tool arguments and visible results. Record exact counts and limitations.
3. Fix the missing tracked Teams icons/package inputs and validate the final Azure and Teams ZIPs. Final headless suite should run against final code. Keep raw private data outside Git and Graphify.
4. Update plan checkboxes, bot catalog, architecture, operations, validation notes and this handoff. Refresh Graphify from the feature worktree Git root. Verify seeded queries and references. Commit the Task 7 evidence and review it independently.
5. Run a fresh whole-branch review against `86ad822`, resolve important findings with regressions and record decisions. Finish on the feature branch with a clear report. Real tenant auth, upload/consent, desktop/mobile rendering, restart and cloud deployment checks are still pending until an environment and deployment are requested.

Local SDD evidence is under `.superpowers/sdd/2026-11-17-prism-library-bot-integration/`. It includes progress.md, task-N-brief.md, task-N-report.md and review commit-range diffs for phases 1–6. These are ignored and machine-local. This tracked handoff carries their essential outcomes for another window. The seven task headings use an em dash; SDD task-brief script handles them.

Use `PYTHONDONTWRITEBYTECODE=1`, `MPLBACKEND=Agg`, and `python -m pytest -o addopts='' -p no:cacheprovider -q` in prism_parser-main. Windows sandbox loopback or installed uv tooling can require escalated exec with login:false. Graphify shim may fail canonicalization; invoke its installed Python at `C:/Users/Jacques Nakkash/AppData/Roaming/uv/tools/graphifyy/Scripts/python.exe -m graphify` if needed. Disk previously filled, recovered to several GB; recheck space before long runs.
