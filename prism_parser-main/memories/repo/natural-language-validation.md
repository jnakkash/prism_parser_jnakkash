# Live natural-language bot validation

2026-11-17. Validation used synthetic Prism archives, the real local [Bot Framework HTTP route](../../start_server.py), the [bot dispatcher and tool registry](../../app.py), and the configured Azure OpenAI deployment through [the standard function-calling loop](../../ai_agent.py). A local connector simulated Teams delivery. No model response or tool selection was stubbed. Each tool prompt started a fresh conversation and checks compared the selected tool, returned data, user reply, card contents and assets as applicable. An attachment-only turn and an upload/delivery guidance question exercised the surrounding conversation.

## Reproduced issues and fixes

| Issue | Baseline evidence and cause | Fix and guard |
|---|---|---|
| Custom metadata omitted | The live model selected `get_metadata` correctly but said the synthetic lab note was missing. Pydantic v2 preserves extra fields outside the model's normal instance dictionary. | [app.py](../../app.py) renders `model_extra` and escapes Markdown table separators. [Regression tests](../../testing/test_hardening.py) check the field and its value. |
| Wide CSV loses the X-axis | The card links returned HTTP 200, but the CSV contained only Y values from a one-series input. The same helper was used by both the export and full-analysis tools. | The wide writer retains X values and row labels when the table has named Prism axes. The regression test round-trips X and Y with replicate headers. The live check compares the entire small CSV with independent expected values. |
| Full analysis truncates names | The long synthetic analysis name appeared with its last character removed. The report always sliced titles to 12 characters. | The report uses the full title with Markdown table escaping. Both the regression test and the live reply check the title. |
| Bot promises the old delivery flow | The guidance reply advertised binary PZF uploads and OneDrive consent cards. The system prompt contained both obsolete instructions even though the runtime used signed URLs. | [ai_agent.py](../../ai_agent.py) now describes ZIP-based Prism uploads, conversion of legacy PZF and expiring Adaptive Card downloads. |

The first live run also logged `ConnectionRefusedError [WinError 10061]` from the optional localhost OTLP collector. Azure tool calls continued. The retest suppressed that exporter logger in the test harness. It did not change runtime telemetry settings.

## Retest coverage

All **22** live cases passed against `gpt-5.4`, with zero Azure API errors. This covers every registered tool, plus upload-only and guidance turns. The local pytest suite reported **18 passed**, including the three regressions. The test client fetched **14 signed URLs** with HTTP 200 and validated their content, including three inline PNGs and their separate downloads.

| Prompt intent | Live tool selection and verified result |
|---|---|
| Available files, file counts, complete metadata | `list_files`, `parse_file`, `get_metadata`: both synthetic files, counts and the custom lab-note marker. |
| Input table names, raw rows, tidy rows | `list_tables`, `show_table`, `show_long_format`: expected table, numeric value and dataset label. |
| Saved analyses, stored result rows, fit statistics | `list_analyses`, `show_results`, `show_analysis_summary`: the analysis type, the expected predicted value and fitted parameters. |
| Wide CSV, summary CSV, one combined long CSV, merge, and full analysis | `export_data`, `export_analyses`, `export_long`, `merge_files`, `analyze_file`: expected signed CSV/JSON cards, full title and exact X/Y pairs for the shared wide writer. |
| Raw dataset IDs and exact stored metadata | `list_raw_datasets`, `show_raw_dataset`: expected ID, label and raw JSON marker. |
| Source module catalog | `show_source_code`: requested list mode returned the parser module. Full source bodies were unnecessary for this live check. |
| Raw scatter, fitted overlay, parameter bar chart | `plot_raw`, `plot_fitted`, `plot_summary`: real PNGs were available via both inline links and downloads. |
| Attachment only and file-format/delivery guidance | The synthetic attachment triggered `parse_file`. The guidance question answered without tools and described ZIP-based Prism and 15-minute links. |

These are local Bot Framework delivery checks with live Azure model calls. Real Teams rendering, production authentication and the optional Plotly backend were outside this run.

## Playwright retest in Microsoft 365 Agents Playground

On 2026-11-17, Playwright drove the actual Microsoft 365 Agents Playground chat in Edge, connected to the local bot and live Azure OpenAI deployment. The browser submitted each of the 20 natural-language tool prompts and a separate format/delivery question. The retest matched each visible reply to the model-selected tool and its result in the bot trace. All **21 browser scenarios passed**.

Playwright clicked every file-download action, observed **11 successful browser downloads**, and verified that all **three inline PNG charts** loaded in the chat. The wide CSVs generated by export and full analysis contained the expected X/Y pairs. This complements the attachment-only check from the HTTP run above. The browser pass used synthetic data and the default plotting backend; production Teams and live OneDrive uploads were outside its scope.

### Natural-language variations and follow-ups

On 2026-11-17, Playwright ran **46 scenarios across four separate Playground chats** using live Azure OpenAI and synthetic files. The run used two new phrasings for each of the 20 registered tools, a missing-filename clarification, and five turns covering table and fit context. All **46 passed** after comparing the visible answers with the actual tool calls, input arguments and fixture data. Playwright completed **23 browser downloads** and confirmed **seven inline charts** loaded.

- The fresh chat asked which file to use when the prompt did not specify one.
- After listing tables in `orbit-b.prism`, “Show me the actual values for that table” and a subsequent tidy-format request both reused the correct filename and table, with the expected values from B.
- After reviewing fit statistics in `orbit-b.prism`, “Graph that fitted curve against the original measurements” reused the correct file and analysis and produced an inline chart and download.
- Two initial text-only checks were too strict. “Raw/source datasets” reported the correct counts, and a requested two-column tidy preview correctly omitted the redundant series label while showing all four expected dose/value pairs. The verification accepted those semantic equivalents and retained exact numeric and tool-call checks.


## 2026-11-18 integration branch replay

The local Microsoft 365 Agents Playground ran against the integration branch and live gpt-5.4. The replay used synthetic files, Playwright Edge, separate Playground servers for isolated conversations, and default connector delivery with receipt IDs. It captured visible replies, exact tool arguments, signed browser downloads and bot HTTP acknowledgment durations. Runs with shared Playground broadcasts were discarded where responses could not be attributed to the prompt.

- All 46 original-tool prompt checks passed across matched replay rounds. They exercised all 20 original tools and context/clarification flows. Early concurrent attempts hit model throttling. The remaining prompts were run serially. Explicit per-table merge prompts yielded exactly two CSVs with the fixture's X/Y pairs. Whole-file and selected-table merges yielded one combined CSV each with the expected rows, order and provenance for the named input tables.
- Mixed upload accepted the valid private archive, reported the rejected archive and produced the valid archive's per-file counts. An isolated conversation could access neither the private upload nor the other conversation's review. The bot passed rejected-upload context to the model so the visible reply agreed with the initial upload notice.
- Saved curve requests selected X=10, Y=25, and EC50 with distinct input axes. The downloaded results included response 50 at X=10 and concentration 30 at Y=25. An ambiguous response-versus-percentage request clarified before calling the tool.
- Group correction made the old revision unavailable. A direct connector-confirmed turn approved the corrected groups. Aggregation before membership confirmation returned an explanation. A confirmed aggregate returned member, observation and summary CSVs and its PNG. At X=10 the raw mean was 51 with raw N=2 and fitted mean 50 with fitted N=2. The molecule matrix retained tuple provenance and gave CompoundTwo Top=100 and IC50=10.
- A fresh chat displayed the expanded opening help. The last plotting run delivered eight actual browser PNG downloads. Plotly rendered raw scatter, legacy fitted overlay, parameter bars, a saved result table, reviewed fit with an EC50 guide, jitter and confirmed aggregation. Matplotlib rendered the second saved result table. Seaborn/Matplotlib raw plotting also passed in a separate live run. The latest chart links returned HTTP 200 with signatures and 404 without signatures. Both saved result-sheet CSVs matched the fixture's XData 1, 2 and Signal 3, 5.
- The Windows run used Plotly 7.1.0, Kaleido 1.5.1, Choreographer 1.4.0 and a dedicated headless Chromium executable. One-browser-per-image export was intermittent on this host. The final bot run reused one Kaleido browser, with bounded startup, render and cleanup waits and reset on failure. The app can still deliver numeric review reports if static export fails.
- The broader serial run recorded p95 HTTP acknowledgment of x.xx s across 26 turns. The final rendering run recorded p95 of x.xx s across 12 turns by nearest rank, including a cold render. The 10 s pilot gate remains open. Runtime browser verification in Azure, tenant auth, actual Teams uploads and desktop/mobile rendering remain pending. One-shot native Plotly PNG export in the standalone WSL Chrome test failed at browser startup. The headless plot and curve suite is separate evidence.

Windows pytest finished with 135 passed and 1 optional fixture skip. Ubuntu headless plot and saved-curve pytest finished with 57 passed. Independent review identified an oversized aggregate audit risk and small numeric results rounded to zero in table images. Both are guarded by regressions that failed before the corrections. The bot caps aggregate audit expansion at 50,000 rows, and both table renderers display small saved numeric values without decimal rounding.

The Azure ZIP contains 39 entries, including the reusable renderer, the MIT license and the expected production requirements. Python sources compiled, archives had safe paths, and the Azure ZIP excluded fixtures, logs and local config. The Teams package contains the manifest and its 192 px color and transparent 32 px white outline icons. Both were rebuilt locally.

| Package | Bytes | SHA-256 |
|---|---:|---|
| deploy.zip | 135917 | `fe7a3d2e4f7fc399a3fba0cc4b1593bb24b0e7538a46dca99e705d92d074be3b` |
| PrismParser.zip | 3377 | `11509f24552b164b2337d135265bdb62e73ffb085c1ed602d468eff2027b3108` |

Replay evidence is in the integration worktree's ignored graphify-out/cache/playground-variations directories. The strict original-tool result map is task7-legacy-verified.json. Final plotting evidence is render-replay/browser-results.json with corresponding tool and HTTP traces. The branches and packages remain local.

The [expanded parity plan](../../../docs/superpowers/plans/2026-11-18-prism-playground-parity.md) records the implementation gates.

## 2026-11-19 real-file natural-language replay (main `ebea507` + fixes)

This section describes the state at commit `532205c`. Later sections supersede it: Plotly was removed, and fit results stopped being written as files.

Playwright (Python, headless Edge) drove the local Microsoft 365 Agents Playground 0.2.x against the bot and live `gpt-5.4`.
- **Files:** the 7 real `testing/*.prism` files (PROG-2 activation series, cellJ, OPJ cyno, both STUDY-Y survival files) plus the synthetic orbit-a/b and saved-Hill a/b fixtures.
- **Coverage:** 145 live turns over six rounds. Every one of the 25 tools ran with at least four distinct phrasings, including typos, loose file references ("the VENDOR-W QC file"), follow-ups ("now plot it"), a Plotly request, and the review → `/confirm-analysis` → render chains for molecules, fitted, parameters and aggregate.
- **Downloads (at that point):** all 80 card downloads and 18 inline charts returned 200 signed and 404 unsigned. The card button is a `role=link` whose `title` holds the signed URL; clicking it opens a blank popup that headless Edge never turns into a download, so the harness fetches the title URL.
- **Direct sweep:** 399 tool calls across all 13 files, with 0 exceptions.
- **Numeric checks:** results matched independent calculations, including EC50/EC90/X→Y lookups, aggregate means and SD at X=1 (92, x.xx), merged row counts, and wide CSV values.

| Issue found live | Cause | Fix and regression |
|---|---|---|
| Loose file references failed ("VENDOR-W QC.prism") | Tools need exact names; the model guessed them | `_file_not_found` in [app.py](../../app.py) names the closest real files, ranking words by rarity across the catalog and matching word prefixes ("5" no longer matches "CD45"). It reports one match as retryable and several as ambiguous. The prompt says to call `list_files` or retry with the listed name. Tests: `test_missing_file_*`. |
| "Survival analysis" not resolved | The model asked instead of retrying | Prompt rule: retry when exactly one close match is named. |
| IC50 SE filter "above 50%" flagged every fit | The model sent x.xx; `FitCriteria` thresholds are percents with no schema description | Percent descriptions on `FitCriteria` ([bot_analysis_workflow.py](../../bot_analysis_workflow.py)) plus a prompt rule. Retest flagged only fits with SE above 50% or missing SE. |
| "Parameter chart" was refused | `chart` defaults to `table` (CSV only); an explicit default `uncertainty="se"` tripped the chart-only guard | The guard counts only non-default values. The `chart` field is described. Test: `test_parameter_table_accepts_explicit_default_settings`. |
| Aggregation asked the user for fit UIDs | The prompt said to obtain member details from the user | The agent takes identifiers from the review and asks only for units and X transform. The confirmed aggregate passed. |
| Grouping limited to 5 preview rows; combination labels shortened | The tool result showed the model only the bounded Teams preview | `_review_identities` appends every scoped dataset and fit identifier (up to 150) to the agent-only tool result. The prompt says to copy labels unchanged. A 40-row molecule proposal passed confirm → matrix → coloured fitted plot. Test: `test_review_tool_result_lists_every_identifier_for_the_agent`. |
| Curve lookup missed "CTLA4" and gave no hint | Real labels carry trailing spaces; the KeyError escaped the tool | `_select_fit` in [curves.py](../../prism_extractor/curves.py) accepts a unique case- and whitespace-insensitive match and lists the fitted datasets. `query_saved_curve` returns that message. Test: `test_curve_lookup_tolerates_label_spacing_and_lists_names`. |
| "Counts and problems" routed to review | Ambiguous routing | Prompt: counts, warnings and "what's in" go to `inventory_files`. |

Accepted as designed: curve lookups refuse fits with Top below Bottom (flat "No TA" controls) and responses outside the fitted range; ECx is percent of the Bottom→Top range. Windows pytest at that point: 143 passed. Harness scripts were in the session scratchpad (not kept): `nl_bot.py` wraps the real bot with a tool-call trace, and `drive.py` is the Playwright driver.

## 2026-11-19 final replays, Plotly removal and chat-only fit results

Later the same day, the full 130-prompt matrix (every tool, rounds 1, 3 and 4 phrasings, plus VENDOR-W and OPJ grouping chains and Plotly cases) was replayed twice against the code after each fix. The pass scores, graded automatically and reviewed by hand, were 125/130 and then 127/130. The remaining failures were fixed with regressions:

- `review_prism_fits` named no close file match.
- A model fabricated a chart without calling a tool. Now a reply that claims a png/csv/json file when no tool ran gets one corrective round (`_CLAIMED_OUTPUT` in [ai_agent.py](../../ai_agent.py)).
- A large file got only half its definitions. Now a fit and its raw dataset inherit each other's proposed fields (`_group_proposals`).
- An invented `dataset_id` gave a generic error. Now unmatched definition rows are named.
- `mf2` asked to confirm two exactly matching files.
- Donor-from-table-title had no titles, and a truncated identifier list made the model hesitate. The agent list now shows each fit once with its table title, plus raw datasets without fits, up to 300 rows.

The repeat stability runs, each in a fresh Playground conversation:

| Run | Result |
|---|---|
| 18 previously failing or fragile cases, three runs | 18/18, 17/18, 18/18 |
| Grouping chains | Failures were fixed, then re-run |

The user then asked for two changes.
- **No Plotly.** The backend, the Kaleido renderer and the dependencies are removed. `backend` accepts `seaborn` or `matplotlib`. The opening help's charts section starts with "Inline charts are PNG images."
- **No fit files on the server.** `_FIT_OUTPUTS` and saved result sheets are rendered in chat by `_fit_chat_text` (10 rows × 16 columns). `export_analyses` and `/merge --analyses` are shown in chat. The complete fit-exclusion proposal is an acknowledged chat message before `/confirm-analysis` is enabled. Raw observations, tables and chart PNGs keep signed downloads.

Live policy replays (57 graded turns: 28, then 14, then 3 × 5) found no fit file offered or written under `artifacts/`, no Plotly in any reply or tool call, and Plotly requests answered with the PNG chart. `pytest` passed 136/136 with `plotly`, `kaleido` and `choreographer` imports blocked and the globally installed `dash` pytest plugin disabled (`-p no:dash`).

Driver note: after many runs, the Playwright driver hit a `MemoryError` from leftover Playground Node servers. Stop old Playground ports between replays.


The OPJ donor/molecule chain, the two-STUDY-Y merge and fit summaries in chat then passed 5/5 in each of three fresh Playground conversations, with 0 policy problems.

### Final full replay on `9911ad5` and the last fixes

The full 130-prompt matrix was replayed once more on the committed code (`9911ad5`) in a fresh Playground conversation.
- **Coverage:** 127 prompts were recorded. The last 3 (`x_fitj`, `x_plf`, `x_pls`) were cut off when the machine ran out of commit memory and process forks failed; other apps held most of the 45 GB commit limit.
- **Score:** 125 of 127 recorded prompts passed, with 0 policy problems. `t_plotly` counts as a pass: the bot correctly said Plotly is unavailable and delivered the PNG, and the grader was adjusted to accept that.

| Failure | Cause | Fix and regression |
|---|---|---|
| `v_el`, `v_inv`: "the cellJ file" became `File_E_...` | The model invented a filename by mixing in another file's date. The closest-match helper then favoured the borrowed date. | `TURN_CONTEXT` ([ai_agent.py](../../ai_agent.py)) gives the agent the exact available filenames each turn (`_files_context` in [app.py](../../app.py)). The helper now offers the runners-up and says to ask when there is no clear winner (best score below x.xx × second). Tests: `test_agent_receives_exact_available_filenames_each_turn`, `test_closest_file_offers_runners_up_when_no_clear_winner`. |
| `x_pls`: a plain Plotly bar-chart request after the OPJ review | The agent took the review route and reused an old revision. | The prompt routes a one-analysis chart to `plot_*`. `_get_analysis_review` names the current revision when the agent passes a stale one. Test: `test_stale_revision_error_names_the_current_review`. |

The two fixed cases plus the 3 unrecorded ones (with the OPJ chain they depend on) then passed 7/7 in each of three fresh conversations on the final code, with 0 policy problems. `pytest` passed with Plotly imports blocked; run it with `OPENBLAS_NUM_THREADS=1` when the machine is short of memory.

Running totals at that point were 689 live agent turns across 17 bot runs, plus 399 direct tool calls (final totals below).

Not covered: real Teams (tenant auth, uploads, desktop and mobile rendering) and Azure runtime. The Playground uses the same local bot process and Bot Framework route, not a Teams deployment. The model is non-deterministic, so these results show high but not guaranteed reliability.

### Complete 130/130 replay on `8e45e48`

The whole matrix was replayed again on `8e45e48` in one Playground conversation. It ran in four driver chunks split at context-independent prompts, which keeps the browser's memory bounded. Bot and driver ran with `OPENBLAS_NUM_THREADS=1`, and all **130 prompts were recorded**.

- **Score:** 128 passed; policy problems: 0.
- **`lf2` is a semantic pass.** Asked to "show me everything I've got uploaded", the agent returned a correct, complete inventory of all 13 files instead of a bare list.
- **The one real failure was the `rv3` → `cf3` → `rr6` aggregation chain.** The user gave no units, so the agent guessed `x_transform: log10` against a linear saved equation. The tool rightly rejected it, but its message did not say the correct value, so the agent did not resubmit.
- **Fix:** `_validate_members` ([bot_analysis_workflow.py](../../bot_analysis_workflow.py)) now names the saved transform, and the prompt says to resubmit with it. The test `test_aggregate_proposal_requires_explicit_consistent_x_transform` checks the message.
- **Retest:** the chain plus `lf2` then passed in each of three fresh conversations. The confirm, aggregate PNG and raw-observation CSV were delivered each time. Two `rr6` grader flags were artefacts of per-run revision IDs in the prompt text.

Totals at that point: 823 live agent turns across 19 bot runs, plus 399 direct tool calls. `pytest` passes 139 with Plotly blocked.

**Not covered:** real Teams (tenant auth, uploads, desktop and mobile rendering) and Azure runtime. The model is non-deterministic.

### Clean replay on `45f7a87`

The 130-prompt matrix was replayed once more on `45f7a87`, in four driver chunks against one Playground conversation, and all 130 prompts were recorded.

- **Score:** 129 passed; policy problems: 0. The aggregation chain fixed in the previous step passed.
- **One failure, `lf2`:** "show me everything I've got uploaded" made 13 `parse_file` calls. Now that the agent sees the filename list, it read "everything" as file contents.
- **Fix:** a prompt rule sends requests to see or list available or uploaded files to a single `list_files` call. The grader accepts `list_files` or `inventory_files` for listing prompts, since both answer them correctly.
- **Retest:** `lf1`, `lf2`, `t_lf` and `v_lf` then passed 4/4 in each of three fresh conversations, and `lf2` called only `list_files` each time.

Totals at that point: 960 live agent turns across 21 bot runs, plus 399 direct tool calls. `pytest` passes 139 with Plotly blocked.

**Not covered:** real Teams and Azure. The model is non-deterministic.

### Partial replay on the final commit `4d487e9` (stopped by the user)

A last full replay on `4d487e9` recorded **74 of 130 prompts. All 74 passed, with 0 policy problems**, covering every tool except the late variant chains.

The replay then stopped because the machine's Windows commit limit was exhausted (x.xx–x.xx of x.xx GB, held by unrelated applications). The headless browser could no longer load or click the Playground, and the Playwright driver raised `MemoryError` and timeouts; the bot itself used about 250 MB and was not leaking. The user chose to stop rather than free memory.

So the strongest complete evidence is the `45f7a87` replay: 130 recorded, 129 passed, and the single failure fixed in `4d487e9` and retested 4/4 three times.

**Lessons for future replays:**
- Reloading a long Playground conversation replays every message and image, so start a fresh Playground per batch.
- Check `commit` headroom before long runs.

## Playground testing rule (user rule, 2026-11-23)

- Before a run, post the numbered prompt list verbatim in chat.
- After it, report prompt then reply for each turn.
- Every run ends with the bot's `/export-chat`; the HTML is copied to the main checkout's `user_testing_logs/` as `prism_chat_<yyyymmdd-HHMM>_<label>.html` and never committed.
- Enforced in code by `devTools/playground_replay/pg_drive.py`; usage in the [playground replay README](../../devTools/playground_replay/README.md) (not duplicated here).
