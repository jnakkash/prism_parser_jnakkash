# Playground fixes and error log

Recorded 2026-11-16 for the local worktree based on `8ba8b5d`. See the [original Playground run](findings.md#microsoft-365-agents-playground-baseline-validation) for the wider tool coverage. Excerpts omit data values, credentials and raw activity payloads.

## Result tables missing from /results

Baseline reply: `Analysis Nonlin fit of div 1+ has no result tables.` The parser linked result definition filenames against the input table titles and recovered zero result tables from the nine restored archives. Eight of those archives contained 130 result definitions.

[AnalysisExtractor](../../prism_extractor/extractors/analysis.py) now follows the result definition's `dataSheet` ID, then uses [DataExtractor.read_data_sheet](../../prism_extractor/extractors/data.py) to read the referenced sheet and CSV with the same index, dataset and replicate logic as input sheets. It keeps result tables attached to their analysis and preserves matching result filenames for older archives. Invalid references and unavailable or malformed tables log a warning and skip the affected result. [Regression test](../../testing/test_result_sheets.py) checks the actual values and the missing-table warning `No table data found for result sheet missing-view`.

## Merge completes without downloads

Baseline reply: `Merged 2 files into a combined dataset` followed by `Use export_tables, export_analyses, or export_long to save output.` The slash route passed no export options.

[on_message and tool_merge_files](../../app.py) now enable per-table long-format CSV export for the slash command and send the existing download card. The AI tool keeps its explicit export options. The help text describes the new default.

## Upload and slash command in the same Activity

Baseline reply: `File not found: upload-demo.prism [Uploaded file: upload-demo.prism]`. Download and save had succeeded, but the upload annotation became part of the slash argument.

[on_message](../../app.py) now saves attachments first, passes the original text to the slash router, and adds upload context only on the AI path. An attachment-only Activity still reaches the AI path. The Playground can render replies to a simulated Teams attachment sent directly to the bot using the Playground connector.

## Replicate tables lost every raw point under saved fits (2026-11-20)

Symptom: fitted plots and fit audits showed curves with no raw observations, "No verified observed concentration range", and near-empty plotting tables. Cause: `extractors/data.py` set `column_assignment_inferred` whenever CSV columns differed from datasets, which is true for every `y_replicates` table, and `_review.py` then dropped the rows. Fix: read each dataset's `replicates[]` count from `data/sets/<uid>.json`, assign columns exactly and store `TableModel.column_uids` so `col_uid` stays correct when labels repeat. Retest: the local OPJ file went from 0 to 2,183 linked raw points; `test_prism_skills.py` 7 passed; full suite 146 passed on branch `fix/prism-skills-table-plot`. The real CPI files (YYYYMMDD, YYYYMMDD, YYYYMMDD) were not available offline, so CPI validation is fixture-only. On the real hTC file, 27 "Find ECanything" fits remain unsupported and are reported as overlay unavailable.

## "Needs someone to confirm" before plotting; no figure from the long table (2026-11-20)

User feedback: after the bot built a long table and grouped 5 files, "define groups for plotting" was refused pending confirmation, it could not reuse the CSV/dataframe to plot, and no figure arrived. Cause: the system prompt still sent any new grouping or multi-file output to `review_prism_fits`, whose proposals need a human confirmation. Fix: `ai_agent.py` routes grouping, coloring, paneling, combined tables and cross-file plots to `build_data_table`/`edit_data_table`/`plot_data_table` with no confirmation; review stays for fit exclusions and aggregation. Plots color unannotated datasets by their dataset label and say so. Retest: live Azure OpenAI replay of the 3 feedback turns on 5 synthetic CPI/Jurkat/hTC files (script `replay_feedback.py`, kept outside Git): turn 1 built 264 observations with inferred groups, turns 2 and 3 each delivered an inline PNG (`Figure status: ok`, 264 points and 20 curves; 168 points and 12 curves), and no reply mentioned confirmation. Full suite 147 passed.

## Real CPI files: replicate ranges, LogIC50 casing, runaway curves (2026-11-20)

Validated `File_B`, `File_H` and `File_I` (local, git-ignored, in `testing/`) through `build_data_table` → `plot_data_table`.

- **Older replicate format.** YYYYMMDD datasets store `"replicate ranges"` (`"0~1"`, `"2"`) instead of `replicates[]`, so all 3 tables fell back to inferred columns. `extractors/data.py` now counts replicates from the ranges; all 15 tables assign exactly.
- **`LogIC50` vs `logIC50`.** Real fits name the midpoint `LogIC50`; `curves._estimate` looked it up case-sensitively, so every curve failed "requires finite … logIC50". New `curves._parameter` does a casefold fallback (also used by the multiple-estimate guard). Curves: 0 → 47 (YYYYMMDD) and 0 → 51 (YYYYMMDD).
- **Keywords.** `data_table._words` accepts an optional space or hyphen between letters and digits and returns the rule's wording, so "Ki-67" → `Ki67`, "B-cell" → `B cell` (added to `rules.json`).
- **Runaway fits.** Two poorly constrained fits reached ~12,000 and ~1.7e6 and flattened their panels. Each panel's Y axis now follows the measured data; the reply names how many panels cut a curve off.
- **Unlinked-fit count** was global across all loaded files; now limited to the selected files.
- **Open, by design:** YYYYMMDD fits are on a `TRANSFORM_X_CONCENTRATION` result, whose output dataset IDs are not stored, so they cannot be linked by ID. The file plots raw points only (status `partial`) with that reason. One YYYYMMDD table (`% Ki67 of CD4 (CD3)`) has no verified X transform and is drawn on stored X. YYYYMMDD molecules are not rule-annotated (rules only cover CPI files) and are colored by dataset label.
- **Tests:** `test_older_replicate_ranges_and_capitalized_logic50_still_overlay_fits` (synthetic) and `test_real_cpi_files_link_tables_and_overlay_saved_fits` (skipped without the files). Full suite 149 passed.

## Verification log

- Parser suite from `testing/` with the app directory on `PYTHONPATH`: `2 passed`, including the result-sheet regression test. A separate sweep accounted for all 130 result definitions across nine restored archives and checked for nonempty tables and the correct source file.
- Playground `/results`: the regression fixture displayed three result tables. The older synthetic archive with a sheet title different from its ID returned the three expected rows.
- Playground `/merge`: the two-file demo produced a card with two CSVs. The browser downloaded the first CSV and the second endpoint returned HTTP 200 with expected data.
- Teams-style attachment and `/info` in one Activity: the local bot returned HTTP 202, parsed the file on the same turn and sent the reply through the Playground connector. The saved upload matched the original by SHA-256. To retest, read the local conversation identifiers from the Playground custom-activity editor and send the message to the bot's local `/api/messages`. The editor's rendered lines can omit the final brace, so use the required fields to build a fresh payload.

## User feedback replay: figures never arrived (2026-11-20)

User feedback: the bot combined 5 Prism files into a long table but then demanded confirmation to define plot groups, could not plot from that table, and never delivered a figure.

Replay: Playwright (Python, headless Edge) drove Microsoft 365 Agents Playground 0.2.24 against the local bot and live `gpt-x.xx`, using the 3 real CPI files plus `File_F` and `YYYYMMDD ... VENDOR-W_QC_analysis 1`. Turns: combine and infer groups; "define groups for plotting, color by molecule, panel per file and table"; "use that csv / dataframe and plot it ... I just want the figure"; "plot only the two PROG-1 CPI files with fitted curves".

- **Before:** the table (9,668 rows, 228 datasets) and grouping worked, and no turn asked for confirmation (`build_data_table` → `plot_data_table`). Every plot turn still ended with "Could not complete the request or deliver its results". The PNGs were rendered (127–245 KB), but `_send_plot_inline_images` sent each one as a base64 data URI. The Playground connector rejected it (`ContentTypeError`), and the exception aborted the turn.
- **Fix:** [app.py](../../app.py) `_send_plot_inline_images` now falls back to the signed `/plots/` Adaptive Card image when the inline send raises. Microsoft Learn: Teams accepts base64 inline images up to 1 MB / 1024 px, but recommends a hosted URL for anything that is not small. Test: `test_rejected_inline_figure_falls_back_to_the_hosted_image_card`.
- **After:** all 4 turns passed. Plot turns delivered 4, 4 and 2 loaded images plus download cards, with no confirmation request, refusal or failure message. Full pytest: 150 passed.
- **Open:** turns take 70–140 s with real files, which is above the 10 s acknowledgment gate. Real Teams delivery of inline data URIs is still unverified.

## Model switch to gpt-5.6-sol (2026-11-20)

The user asked for Claude Opus. The subscription is a CSP (reseller) subscription, so Azure Marketplace refused the `azure-claude-offer` with `NotEligibleForCSP`. No Claude deployment was created. Anthropic deployments on Foundry also require the organization name, industry and country, and the CLI needs an MFA sign-in for write calls.

The user then asked for the most capable model available. `ms365sdk-resource` (East US 2) offers nothing newer than the GPT-x.xx family; GPT-6.x is not offered there. `gpt-x.xx-sol` (2026-07-09), the flagship, is deployed at GlobalStandard with 100K TPM. The quota is 250K.

- **API change:** GPT-5.6 rejects function tools on Chat Completions unless `reasoning_effort` is `none`. [ai_agent.py](../../ai_agent.py) `process_message` now uses the Responses API: `instructions=SYSTEM_PROMPT`, `RESPONSES_TOOLS` (flat function schemas built from `TOOLS`), `reasoning.effort=medium`. Output items go back unchanged, followed by one `function_call_output` per `call_id`. `temperature` is dropped because reasoning models reject it.
- **Config:** `AZURE_OPENAI_DEPLOYMENT_NAME` now defaults to `gpt-5.6-sol`. The App Service setting must be changed before deploying.
- **Tests:** the fake model clients now use the Responses format. Full pytest: 150 passed.
- **Live replay:** turns 1–3 matched gpt-5.4 (table, 4 + 4 figures, no confirmation request). Turn 4 was not recorded because the user was chatting in the same Playground conversation at the time.
- **Open:** the user's own question "predicted values at 100 nM ... from 50 to 100" got three clarifying questions instead of predictions.

## Colleague Test Bot log audit (2026-11-20)

Source: the colleague's Teams transcript in `user_testing_logs/Test Bot.txt` (not committed). Branch `fix/test-bot-log`, plan `docs/superpowers/plans/2026-11-20-test-bot-log-fixes.md`.

| # | Log problem | Status | Fix / evidence |
|---|---|---|---|
| P1 | "Show data" lacked filename; native and derived split; 4 corrections | Fixed | Preview already one table; data-table SKILL.md now states the format and the "infer more fields?" follow-up. Test `test_preview_is_one_table_native_then_derived`. Replay T1 pass. |
| P2 | Donor/operator/Jurkat/hTC rules only in model memory | Fixed earlier | `rules.json` + `edit_data_table`. Replay T2 pass. |
| P3 | Merged CSV had no derived columns | Fixed earlier | `build_data_table`. |
| P4–P6 | Color by molecule blocked by review; 5-row preview; "no pandas tool" | Fixed earlier | `plot_data_table` without review. Replay T3 pass (2 figures, 81 curves, no confirmation). |
| P7 | "CONFIRM" / "I just CONFIRMED IT" did nothing | Fixed | `app._is_plain_confirmation` routes a whole-message confirm to the owner's pending draft. Tests in `test_group_review.py`. Replay: "CONFIRM then" → "Confirmed groups". |
| P8 | No CompanyX palette | Fixed earlier | `plotting.DUALITAS`. |
| P9 | YYYYMMDD fits "No unique linked input table" (Transform X) | Fixed | Fits read the plain log10 Transform X output table; plotting maps output→raw columns by stored order when counts and titles match. CD4 table: 11 of 12 fits drawn (NIST saved with Top ≤ Bottom). Tests `test_transform_x_*`. |
| P10 | "Here's the figure" with CSVs only | Fixed earlier | a6d488c. Replay T4: 2 images. |
| P12 | Live bot runs 2026-05-22 code | Open | Needs deploy plus the `gpt-5.6-sol` setting in one release. |

New finding in the replay: the Responses API defaults function tools to `strict`. With strict tools, gpt-5.6-sol filled every optional argument, for example an empty `fit_filter` and an invented `aggregation`. "Review the fits … group by molecule" then hit the 6-round limit. The regression came in with 095763e. Fixed in 13fbf17 (`"strict": False`, asserted in `test_library_bot_integration`), and the live retest passed: review, then "CONFIRM then", then a grouped fitted render with an image.

Open: the fitted review render defaults to linear X, and dilution data reads better on log X. Turns take 30–180 s.

## 2026-11-21 Test Bot 2 log: fit-parameter charts and tables without a review

Source: `user_testing_logs/Test Bot2.txt` (2 hours, no usable figure or table). Working tree on `7138a30`; not committed.

**Root cause.** The only tools that exposed saved fit parameters across files were `review_prism_fits` + `render_prism_review`. Every "jitter of IC50 by molecule", "parameter table" or "molecule matrix" request went into the review workflow, which needs human confirmation, posts a UUID-heavy preview each call, and could not confirm in the Playground ("transport did not acknowledge", "proposal too long", "No such decision is pending"). The data table already held molecule and donor per dataset, but the review kept its own empty grouping (molecule = Unknown).

| Symptom in the log | Cause | Fix |
|---|---|---|
| Jitter never drawn, or X was a number line with a 1e53 Y range | Review renderer: no panel/color options, filter only applied after confirmation | `plot_fit_parameters` ([plotting.py](../../skills/prism_plotting/plotting.py) `plot_parameters`): categories on X, panel per file, any column as color, log Y, hidden fits counted by reason |
| "IC50 within 100% SE" proposed every fit for exclusion | Prism saves SE for LogIC50, none for IC50 | `fit_table` ([data_table.py](../../skills/prism_data_table/data_table.py)) uses SE(LogIC50) x ln 10 as the relative SE |
| No parameter table, no "fancy table figure", unrounded numbers | No tool; model re-typed previews | `build_fit_table` (long or per-file molecule matrix, 3 significant figures, optional PNG). The bot posts the table itself (`TurnFiles.tables`) because the live model summarised it away |
| "Unknown field 'arm'"; arm/affinity columns "not yet in the table" | Fixed `FIELDS` list | Any new field name creates a `derived_<name>` column; `derived_anchor_arm`, `derived_affinity_band`, `derived_paired_arm` are built in |
| Donor reformat took 3 rule calls and 7 minutes; hTC donors DNR01/DNR03/DNR02 missing | Only three listed donor tokens | Any lone 4-digit title token (not a year) is the donor, stored as `D0xxxx` |
| "I needed to call several tools but hit the limit" | `_MAX_TOOL_ROUNDS = 6` and a canned reply | 12 rounds; on exhaustion the model reports what was made (`tool_choice="none"`) |
| 2-7 minute turns, replies behind the questions | Each tool call re-parsed every file (about 5 s per real file); CSV re-sent for every groups question | `_table_document` cache keyed by path, mtime and size; `show="groups"/"missing"` no longer queue the CSV |
| Second chart in a turn overwrote the first | Fixed PNG stem | `_figure_stem` |
| Skill text named tools the bot did not have | SKILL.md is appended to the prompt but nothing checked it | `test_every_tool_the_skills_name_is_registered` |
| Skill plotting crashed pytest on Windows without Tk | `skills/prism_plotting/plotting.py` did not set a backend | `matplotlib.use("Agg")` |

Fit results are still not saved as CSV files (existing rule); tables go to chat and to a PNG.

**Verification.** Tests: [test_fit_parameters.py](../../testing/test_fit_parameters.py); full suite passes on Windows. Natural-language replay (the user asked for all testing to be done this way): 23 prompts taken from the log were sent through `on_message` with the live Azure OpenAI model and the real files in `testing/` (three of the user's eight files plus `File_F.prism`). Every chart or table request returned its output in one turn, 5-17 s after the first build (22-37 s), with no review opened. Not covered: the browser Playground and Teams transports, and the user's five other files.

Open: `/` and `x` spellings of the same bispecific stay separate molecules. The review workflow is unchanged and still cannot confirm in the Playground.

## 2026-11-21 (later) Tables as CSV, charts as card images, chat export, full Playground replay

User rules, replacing the older "fit results are chat-only" policy: every table is a CSV download and never an image; every chart is shown in chat and is also a PNG download. Working tree on `7138a30`; not committed.

| Symptom | Cause | Fix |
|---|---|---|
| "image/png is not supported yet" in the Playground | `_send_plot_inline_images` sent PNGs up to 700 KB as an `image/png` data-URI attachment. The Playground accepts a small one (23 KB reproduced) and shows that text, with no error to trigger the card fallback. A 106 KB one was rejected and fell back to the card, which displays | Every chart is an Adaptive Card image with the signed `/plots/` URL; the PNG stays on the download card. `MAX_PIXELS` 1600 and two stacked panels per figure for wide parameter charts |
| Fit tables had no file; table images existed | `_FIT_OUTPUTS` / `_fit_chat_text` kept fit outputs in chat; `build_fit_table(as_image)` and `ResultSettings.preview_png` drew tables | Removed all three. `render_prism_review`, `query_saved_curve`, `tool_export_analyses`, `/merge --analyses` and `build_fit_table` write CSVs. Groups and missing summaries get their own CSV (`data_table.summary_frame`) |
| "The exclusion proposal is too long to show" | Exclusions were chat text with a size limit | They are a CSV in `_complete_review_proposal` |
| "12 files, listed above" with nothing shown; "tables above" | The model read the hidden per-turn file note and tool results as if the user saw them | The bot posts the file list, data-table preview, groups and missing tables itself (`TurnFiles.tables`, `_posted`); prompt rule; note says the user cannot see it |
| Donor "251" tagged 88 datasets | `where` substring matched the date in `YYYYMMDD`; no undo | Numeric `where` values match whole numbers (`data_table._contains`); `value="clear"` removes a user's rules |
| "The previous response did not actually execute the plot" (it had) | History kept text only | `_remember` stores a "Tools run for the next reply" note; `MAX_HISTORY` 30 |
| "confirm exlcusions" opened a new 115 s review | Typo missed `_PLAIN_CONFIRMATION` and reached the model | `_confirmation_choice` accepts close spellings; with nothing pending it says charts and tables need no confirmation |
| Source lookup could not find the chart code | `_CODE_MAP` lacked the skills | `skill_plotting`, `skill_data_table` |
| Table build capped at 10 of 12 files | `build_data_table` reused the review file limit | Its own limit of 40 |

**Chat export.** `export_chat` tool and `/export-chat` ([app.py](../../app.py) `tool_export_chat`, [chat_export.py](../../chat_export.py)). `on_message` records each prompt and every activity sent (`_TRANSCRIPTS`, in memory, last 400 entries, chart bytes captured at send time). The HTML is self-contained: escaped text, markdown tables as HTML tables, charts embedded, download lists, and the tools run per reply. Served only as an attachment from `/exports/`.

**Verification.** Rig: [devTools/playground_replay](../../devTools/playground_replay/README.md). All 72 prompts from `user_testing_logs/Test Bot.txt` (32) and `Test Bot2.txt` (40) were typed into the Agents Playground (headless Edge) against the local bot and live model, each log in a fresh bot process: 72 of 72 answered, 0 exceptions, 0 timeouts, 0 "not supported" attachments, 0 broken images, 84 chart images displayed. A 6-prompt Playground check after the last fixes (file list, typo'd confirmation, chat export) passed. The full pytest suite last passed before the confirmation, file-list and export changes; after them only the 5 directly affected tests were run (user asked not to rerun the suite). Files: the 12 in `testing/` (3 of the tester's 8; the other 5 are not on this machine).

Open: the review preview still lists scoped UUIDs when a user asks for a formal review; real Teams was not tested; transcripts are lost on restart.

## 2026-11-21 (evening) "The exported file gives an error when I download it": not reproduced, no code change

Report: the user got an error downloading the chat export. They did not give the error text or say where they clicked.

**Evidence.**
- A bot running the working-tree code serves the export correctly. In a second Playground (port 56250, bot on 3990) `/export-chat` produced the card button `⬇ prism_chat_20261121-1604.html`; clicking it (headless Edge) returned 200, `text/html; charset=utf-8`, `Content-Disposition: attachment`, and the file was saved.
- The user's Playground (port 56150) points at `http://127.0.0.1:13983`, a bot started at 12:17 from `graphify-out/cache/playground-live-browser/bot_real.py` (an earlier session's harness, started with `nohup`). The export code was written at about 15:50, so that process has neither the export nor that afternoon's CSV and chart fixes. Its artifact folder has no file newer than 12:36, so the failed download did not come from it.
- Signed `/exports/` and `/plots/` links expire after 15 minutes (`DefaultConfig.ASSET_TTL_SECONDS`), and `ASSET_SIGNING_KEY` is random per process unless `PRISM_ASSET_SIGNING_KEY` is set, so every link dies on a bot restart. An expired or stale link returns 404.

**Likely causes, unconfirmed.** (1) The sample HTML sent through the Claude app's file card failed to download there; the bot was not involved. (2) An old download card was clicked after 15 minutes or after a restart. (3) The request was typed into the stale bot.

**How to check next time.** Before debugging a Playground report, confirm which bot the Playground targets and when that process started: `Get-CimInstance Win32_Process | Where-Object CommandLine -match 'agentsplayground|app\.py|bot_real|run_bot'`. A Python bot loads the code once at start; edits need a restart.

Resolved in part: the user approved a restart; ot_real.py was restarted on 13983 at about 16:10 with the working-tree code, and xport chat to html typed into the user's Playground (56150) then downloaded with 200 and an attachment header. The previous tool trace is kept as 	ool-trace-real.before-restart.jsonl. Still open: the user's original error text. A long-lived export link (a fixed signing key or a longer TTL for `.html`) was not added because no failure was traced to it. The Playwright click left `prism_chat_20261121-1604.html` (3 KB) in the user's Downloads folder; a cleanup attempt was blocked.

## 2026-11-23 Test Bot 2 open items from the 11-22 chat: batch ICx, curve extension, table image, custom plots

Complaints and fixes (design `docs/superpowers/specs/2026-11-23-bot-batch-ecx-plot-table-design.md`, plan `docs/superpowers/plans/2026-11-23-bot-batch-ecx-plot-table.md`).
- "IC10, IC20, IC30, IC90 for all fits" (the bot said the ECx tool handles one fit): `build_ecx_table`, one call, CSV plus preview, extrapolation flag per row.
- "jitter of ic10" and "run pandas or seaborn on the CSV": `plot_table`, any column of the fit, ECx or data table. No code execution.
- "extend the fit curves past the min and max X": `plot_data_table(x_padding_pct)`, dotted extension.
- "fancy table figure at 2 or 3 sig figs": the user ruled table images only on an explicit request, CSV by default: `render_table_image`, gated by the `table_image` intent.
- Not changed: refits, deployment, and the order-dependent `test_chat_export.py` failure when run after `test_fit_parameters.py` in one process (present before this work; each passes alone).

