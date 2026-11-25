# Prism Playground Parity and Plotting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make the existing bot and the pinned upstream Prism workflows usable through ordinary language in Microsoft 365 Agents Playground, with clear opening help and verified Seaborn/Matplotlib and Plotly output.

**Architecture:** Keep the current Agents SDK, workflow registry, saved-data validation, and signed artifact delivery. Verify the three upstream end-user skills through bot conversations. Keep the two upstream development skills available to maintainers as source references.

**Tech stack:** Python, Microsoft 365 Agents SDK, Azure OpenAI, Seaborn/Matplotlib, Plotly/Kaleido, Playwright.

**Spec:** [Pinned upstream audit](../../../prism_parser-main/memories/repo/upstream-integration.md) and [integration plan](2026-11-17-prism-library-bot-integration.md). This follow-up adds actual Plotly delivery and expanded opening help to the pilot gate.

## Global constraints

- Use the pinned upstream source at 4b32861865892a43b0b01194cc51e7800722d504. Preserve the original tool and slash command contracts.
- Prefer natural-language replay. Use direct confirmation for proposals so the actual Teams-style actor grants approval.
- Compare visible replies, exact tool arguments, and signed artifacts against synthetic fixtures. Keep uploads and downloads scoped to their owner.
- Preserve Seaborn/Matplotlib as the default. Confirm that each explicitly named backend uses the corresponding renderer and that failures are described accurately.
- Keep production deployment pending until requested and the validation gates are met.

## Review focus

- A prompt gives a concentration and asks for response. Verify the tool receives input axis x.
- A signed chart is available only with a valid signature. Verify artifact bytes and the inline preview.
- Earlier files and reviews stay inaccessible across isolated chats.
- Sparse aggregation inputs can expand to millions of audit rows. Reject oversized expansions before allocation with an actionable message.
- Chrome and Python dependency versions can differ across Windows, Linux, and App Service. Verify the exact resolved runtime stack.

### Task 1 — Explain the current capabilities in opening help

**Files:** Modify prism_parser-main/app.py and test in prism_parser-main/testing/test_library_bot_integration.py.

- [x] Add a direct welcome-handler test checking natural-language examples, both renderer names, inventory, lookup, group review, confirmed aggregate, and signed downloads. Run it before the change and expect missing examples.
- [x] Update the shared members-added and /help handler. Lead with plain-English examples for intake, saved curves, fit uncertainty, grouped plots, grouped parameter tables, saved results, and confirmed aggregation. Retain the slash command reference and describe backend availability accurately.
- [x] Run the test and confirm the very first Playground welcome reply displays the new examples.

### Task 2 — Deliver Plotly and Seaborn/Matplotlib charts

**Files:** Modify prism_parser-main/requirements.txt, prism_parser-main/pyproject.toml, prism_parser-main/app.py, prism_parser-main/ai_agent.py, prism_parser-main/bot_workflow_outputs.py and prism_parser-main/prism_extractor/plotting/plotter.py as needed. Update installation and deployment notes.

- [x] Reproduce Plotly figure export with the installed registry stack and inspect library versions. Pin a tested compatible Plotly/Kaleido stack and document the compatible Chrome/Chromium runtime. Test a real PNG export before advertising availability.
- [x] Map named Matplotlib requests to the existing Seaborn/Matplotlib renderer. Model schemas identify the two upstream renderer families explicitly. Preserve default plots and reject unknown backends clearly.
- [x] Test raw, fitted, parameter and aggregate figures on both renderers. Exercise grouped colors/shapes, split panels/figures, axes, ECx guides, bar/jitter uncertainty, range/mean and member counts. Verify signed image and download behavior from bot entry points.

### Task 3 — Bound aggregation and complete the release replay

**Files:** Modify prism_parser-main/prism_extractor/plotting/aggregation.py, prism_parser-main/bot_workflow_outputs.py and prism_parser-main/testing/test_library_plots.py. Update session-handoff.md and natural-language-validation.md.

- [x] Reproduce rejection of an oversized default union grid by applying a small audit-row budget to synthetic members with distinct concentrations. Assert the same members succeed on an explicit short list. Enforce a cumulative projection before materializing audit rows.
- [x] Replay the 46 original-tool prompts and the new workflow cases with synthetics. Include per-file inventory, mixed attachments, whole-file and selected-table merge, X/Y/ECx lookup and ambiguous levels, fit review, corrected/stale and current confirmation, every output kind and separate chats. Run a signed CSV/PNG content check for each renderer.
- [x] Use serial replay after concurrent throttling. Record HTTP acknowledgment p95 and separate browser response timing. Rebuild and inspect the Azure ZIP and Teams manifest ZIP, and repeat the headless Linux renderer tests.
- [x] Update project memory with actionable gaps, versioned evidence, and Graphify query results. Keep the release gate open for failures or unverified tenant checks.

### Task 4 — Render saved result sheets as table images

**Files:** Modify prism_parser-main/prism_extractor/plotting/plotter.py, prism_parser-main/prism_extractor/plotting/_sns.py, prism_parser-main/prism_extractor/plotting/_plotly.py, prism_parser-main/bot_workflow_outputs.py, prism_parser-main/app.py, and prism_parser-main/ai_agent.py. Add coverage in testing/test_library_plots.py and testing/test_library_bot_integration.py.

- [x] Verify the pinned upstream plot_analysis_tables entry point and native Matplotlib table and Plotly Table traces. Record the missing visual path and keep the existing extract-and-export behavior.
- [x] Add tests for both figure families on the same saved synthetic values, plus a bot response with a signed PNG and complete signed CSV. Watch the tests fail.
- [x] Add plot_analysis_tables for extracted result sheets and preview_png to saved_results settings. Bound the image preview to 12 rows and 8 data columns. Preserve all original values and indexes in the CSV. Reuse the six-figure delivery limit.
- [x] Test both figure families headlessly and replay a plain-English saved-table image request in Playground.

### Task 5 — Stabilize Plotly PNG delivery across consecutive requests

**Files:** Create prism_parser-main/prism_extractor/plotting/_plotly_png.py. Modify prism_parser-main/app.py and the existing plotting and bot integration tests.

- [x] Reproduce the Windows per-image browser shutdown failure. Confirm consecutive PNGs work with a reusable browser.
- [x] Test browser reuse, recovery after a failed render, and teardown. Implement a bounded, lazy Kaleido session on a dedicated event loop. Serialize access with the existing bot plot lock.
- [x] Replay Plotly raw, fitted, parameter, aggregate and result-table requests in the same Playground session. Verify each signed inline image and actual PNG download.

### Pilot gates still open

- [ ] Bring HTTP acknowledgment p95 comfortably below 10 seconds and retest cold and warm requests. Put slower jobs behind durable processing before expanding the pilot.
- [ ] Verify native Plotly PNG exports in the target Linux runtime.
- [ ] Verify authenticated Teams/Azure staging, owner isolation, personal uploads, desktop/mobile rendering and restart behavior once a pilot environment is requested.
