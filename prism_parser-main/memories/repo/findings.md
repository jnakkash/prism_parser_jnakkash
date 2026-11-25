# Prism Parser bugs, limitations and proposed fixes

This is the original static backlog from 2026-11-16. The 2026-11-17 fixes and verification are tracked in [Hardening, errors and verification](hardening.md). The earlier [Playground fix log](playground-fixes.md) records the three command regressions.

## Open issues and priorities

The table preserves the original causes and proposed remedies. See [current support and production boundaries](hardening.md#support-and-production-boundaries) before treating an entry as current.

| Priority and domain | Finding and evidence | Proposed fix and verification |
|---|---|---|
| High · security | [start_server.py](../../start_server.py) exempts `/exports/` and `/plots/` from JWT. Filename and extension checks do not enforce ownership. [app.py](../../app.py) writes predictable names, including `merged_analyses_summary.csv`. Anyone who can reach the route and knows an existing filename can request it. | Use per-user or per-turn storage with authorization or short-lived signed URLs. Test valid, cross-user and expired requests. |
| High · reliability and isolation | `_PENDING_EXPORTS` and `_PENDING_PLOT_IMAGES` are global lists cleared by `on_message`. Concurrent turns can interleave across awaits or threaded AI work. Uploads and exports also share directories and names. | Use per-turn artifact state and isolated paths. Test two overlapping chats with identical filenames and separate outputs. |
| High · security | [build_zip.py](../../devTools/build_zip.py) copies local `testing/*.prism` files into the App Service artifact, including Git-ignored fixtures. What's available to the bot can depend on the builder's working tree. | Package only explicitly approved sample data and audit ZIP membership. Use a clean staging directory with no scientific fixtures until an allowlist exists. |
| High · security | [ai_agent.py](../../ai_agent.py) forces `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true` before instrumentation and configures an OTLP exporter. Captured model messages can include tool output if a collector receives the spans. | Make content capture opt-in, verify collector access and redaction, and test a synthetic request's emitted fields. |
| High · security | Bot tools join caller-supplied filenames onto `PRISM_FILES_DIR`. Upload-time sanitization does not constrain later slash or AI tool arguments. | Centralize path resolution, containment and extension checks. Test absolute paths, traversal, symlinks and valid uploaded files. |
| High · availability | `_download_teams_attachment` buffers a response before its final size check. [PrismExtractor.extract](../../prism_extractor/extractors/base.py) uses ZIP `extractall` without an expanded-size budget. | Stream bytes to a hard cap and bound ZIP uncompressed size and member count. Verify oversized inputs are rejected before resource exhaustion. |
| Medium · performance | `_parse_file` calls `PrismParser.parse()` and then `get_summary()`, which calls `parse()` again. I/O and parsing repeat for each tool using this helper. Slash tool calls are synchronous in the request handler. | Derive counts from the parsed document and measure fixture timings. Move expensive slash calls off the event loop only after deciding how to isolate per-turn state. |
| Medium · quality | The full pytest suite expects local scientific fixtures and some modules parse them during import. The committed GitHub workflows are nested under `prism_parser-main/`, outside the checkout's root workflow directory. | Use small synthetic fixtures for ordinary CI and separate authorized compatibility checks. If this repo should run Actions, put workflows at the Git root and set app working directories. |
| Medium · compatibility | Typed analysis results center on nonlinear regression, fitted curves require Hill parameters, and the upload allowlist includes `.pzf` while the parser requires a ZIP with `document.json`. | Clarify supported input formats and add representative fixtures before expanding format or model coverage. |

The [memory index](README.md) routes to the current tool catalog and runbook. Some older READMEs and saved reports still mention 13 tools, gpt-4o, Python x.xx or consent cards as the default delivery mechanism. Check current code and the dated verification notes before applying that guidance.

Other dated observations include missing creator/date metadata or unknown analysis type in an old fixture, loss of bot state on restart and the need to limit Teams response length. See [historical project notes](prism_parser_project.md#known-issues) and the [saved validation report](../../testing/validation_test/TEST_REPORT.md) for original evidence.

## Baseline test run

`python -m pytest testing/` from the app directory stopped during collection. Two scripts tried to parse the absent Prism fixture during import. Temporary directory cleanup also raised Windows access errors in the sandbox, obscuring the original missing-file error. No live Teams or Azure verification was performed.

## Local fixture restoration

On 2026-11-16, a missing-only copy from the sibling `prism_parser_JN` workspace restored 202 files, including nine `.prism` files and one `.pzf` under `testing/`. Each copy matched the source SHA-256. The existing test scripts look for the primary fixture relative to the current directory, so run them from `testing/` with the application directory on `PYTHONPATH` or with the SDK installed. The scientific fixtures are local files and a fresh Git clone still lacks them.

`python -m pytest test_prism_extractor.py test_meaningful_names.py test_table_names.py` from `testing/` completed with one passing test and no collection errors. The naming modules execute checks during import and define no separate pytest tests.

## Microsoft 365 Agents Playground baseline validation

The failure messages below show the original behavior. See the [Playground fixes and verification log](playground-fixes.md) for the current implementation and regression checks.

On 2026-11-16, ran the bot locally in Microsoft 365 Agents Playground 0.2.24 and exercised the registered functions through chat. The catalog, parse/info, metadata, table listings and previews, long-format preview, analyses list, typed analysis summary, raw dataset listing and lookup, full analysis, and wide, analysis and long exports returned the expected results. Raw, fitted and summary plots were generated. The browser loaded the all-tables PNG and downloaded it from its Adaptive Card. Generated CSV/JSON downloads and PNG routes returned HTTP 200 with matching byte lengths. Missing-file, unknown-command and AI-unavailable responses also worked.

Live Azure OpenAI correctly selected a tool and returned the three expected pairs from a synthetic table. Separate controlled model responses exercised source lookup and merge export flags through the real bot dispatcher. Source lookup returned the requested class, and explicitly enabled merge export returned three CSVs and an Adaptive Card. This verifies those handlers, with only the synthetic table request testing live model selection.

- **Merge delivery reproduced:** `/merge` reported the merged table and analysis counts without queuing any downloads. The slash route calls `tool_merge_files` with all export flags at their false defaults. Give the slash route explicit export defaults and test the resulting card.
- **Result-sheet extraction reproduced:** `/results` returned no result tables for a regression with typed summary data. The parser returned zero linked result tables for all nine restored Prism files, although eight archives contain 130 result-sheet JSON files in total. Those sheet IDs did not match any original data sheet ID or title in their respective archives. [AnalysisExtractor](../../prism_extractor/extractors/analysis.py) checks each result JSON filename stem against the title-keyed input table dictionary without reading the result JSON's `dataSheet` field. Inspect that field and the archive's result data layout before implementing extraction. Keep typed `results.json` handling separate.
- **Upload plus slash command reproduced:** a synthetic Teams attachment Activity posted to the bot returned HTTP 202, saved a byte-identical file, and delivered its reply through the Playground connector. When the same Activity included `/info`, the bot reported the file missing because the filename argument included the appended upload note. A separate `/info` in the Playground worked. Preserve the original command text and add upload context only to the AI prompt. The Playground's custom editor did not accept this message activity, so the attachment was submitted to the bot endpoint directly. Live Teams upload, production authentication and legacy OneDrive consent were outside this test.

The synthetic result-sheet control rendered three rows in the Playground when its title matched its ID. Giving the same sheet a different title made `/results` report no tables.
