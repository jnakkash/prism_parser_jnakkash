# Bot batch ECx, wider fit curves, generic table plots and table images: design

Date: 2026-11-23. Status: draft for approval. Source of the requests: `user_testing_logs` (chat `prism_chat_20261122-1539_CC.html`, `Test Bot2.txt`) and the user's answers in this session.

## Intent

A tester asked the bot for IC10, IC20, IC30 and IC90 across all saved fits, a jitter plot of them, fit curves that run past the measured X range, a "fancy" table figure at 2 or 3 significant figures, and "a pandas dataframe, then a seaborn jitter". The bot answered that it could not. The library can already do most of it. `curves.predict_from_ecx` solves one saved fit at a given ECx, `prepare_fitted` already accepts `x_padding_pct` and `xlim`, and `data_table.fit_table` holds one row per saved fit. The bot just never loops, passes the padding, or exposes a general column plot.

The tester must be able to get these outputs in one or two turns, without the bot saying "the repository needs a change".

## Goals

1. **Batch ECx/ICx table.** One tool call returns, for every saved fit that supports it, the concentration (and predicted Y) at the requested levels, as a long CSV with provenance and an extrapolation flag.
2. **Plot any column of the saved tables.** One chart tool (jitter, strip, box, bar, scatter) over the data table, the fit table or the ECx table, with the column, color, panel and SE-filter choices of the existing `plot_fit_parameters`. This covers "IC10 jitter" and replaces the request for a pandas tool.
3. **Wider fit curves.** `plot_data_table` accepts an X padding so curves extend past the measured minimum and maximum. The extension is visibly marked.
4. **Table as image on request only.** CSV stays the default for every table. A new tool draws a table figure (3 significant figures by default, 2 or 3 allowed) only when the user's message explicitly asks for a table figure or image; the CSV is still attached.

## Non-goals and anti-goals

- No refitting, no invented error bands, no fit-to-dataset pairing by label or position (global constraints of the earlier plan still apply).
- No execution of model-written code and no generic pandas tool. It would run untrusted code on the server and it is not needed once goals 1 and 2 exist.
- No ICx for equations the library does not support. Those fits appear in the table with a reason, never silently dropped.
- Failure condition even if the tests pass: a table image sent when the user did not ask for one, or an ECx value presented without its extrapolation flag.
- Out of scope: Teams or Azure deployment, the `prism_extractor` public API contract (additions only), the library's `--strict` and intake work, and the order-dependent test failure in `test_hardening.py` (noted, not fixed here).

## Constraints from the code

- Tool-round cap is 12 per turn (`ai_agent._MAX_TOOL_ROUNDS`). Each new tool must finish its job in one call.
- Every tool records `ToolEvidence`; delivery goes through `_queue_output` (files) and `_queue_figures` (images). Charts are card images only, never `image/png` attachments (Playground shows "not supported yet").
- Intent routing is in `intent.py` and the system prompt tables in `ai_agent.py` (around lines 216 to 330); the skills `skills/prism_data_table` and `skills/prism_plotting` have `SKILL.md` files checked by `testing/test_skill_alignment.py`.
- Colors come from the CompanyX palette through `plotting.color_map` and the stored style map, so a category keeps its color across figures.
- Previously ruled output rule (2026-11-21): tables are CSV, never images. This design amends it as above (user decision 2026-11-23).

## Approaches

| # | Approach | Trade-off | Result |
|---|---|---|---|
| 1 | Extra IC columns on `fit_table`; reuse `plot_fit_parameters` | Fewest tools, but hides extrapolation flags and the SE proxy inside a wide table | Not chosen |
| 2 | Separate long ECx table tool plus one generic column-plot tool | Three new tools; explicit rows, flags and reasons; plot tool is reusable for all tables | **Chosen by the user** |
| 3 | Run model-written pandas code | Server-side code execution | Rejected |

The generic plot tool is shared with goal 2 and with the user's pandas request, so approach 2 adds no separate ECx plot tool.

## Design

### A. `ecx_table` (goal 1)

New function in `skills/prism_data_table/data_table.py`: `ecx_table(fits, documents, levels, kind="IC")`, one row per fit and level.

Columns: `filename`, `table_title`, `analysis`, `Dataset`, all `derived_*` fields, `fit_uid`, `level` (label such as `IC10`), `ecx_pct` (the percentage of the Bottom-to-Top range actually solved), `x` (concentration), `y` (predicted response), `extrapolated` (True, False, or empty when the observed range is unverified), `reason` (why a row has no value), `midpoint_rel_se_pct` (relative SE of the saved IC50 or EC50, used as a quality proxy and labelled as such).

Convention (my call): `kind="IC"` means percent inhibition, so IC10 solves ECx 90, IC20 ECx 80, IC30 ECx 70, IC90 ECx 10. This is the convention the bot already stated in the 11-22 chat. `kind="EC"` solves ECx as given. A fit whose HillSlope is positive is not an inhibition curve: under `kind="IC"` its row has an empty value and the reason "increasing curve; use kind=EC". Levels must be strictly between 0 and 100 and are capped at 20 per call (existing `query_values` limit).

Evaluation uses `predict_from_ecx` on the fit object, and the observed-range check that `curve_lookup` uses (`_input_table` plus `_observed_bounds`). Make that check callable on a fit directly (a small public helper in `curves.py`, refactored out of `curve_lookup` so the two cannot disagree). Fits of a Transform X result already map to raw datasets through `transform_x_sources`; use the same mapping as `fit_table`.

Tool `build_ecx_table(levels=[10,20,30,90], kind="IC", filters=None, max_relative_se=None)` in `app.py`: writes the CSV (full precision), posts a 3-significant-figure preview, reports counts (rows with a value, extrapolated rows, rows with a reason, grouped by reason), and records evidence. The `max_relative_se` filter applies to `midpoint_rel_se_pct`; the message says it is the midpoint's SE, not an SE of the ICx value.

### B. `plot_table` (goal 2, and the pandas request)

Tool `plot_table(source, kind, x, y, color_by=None, panel_by=None, filters=None, max_relative_se=None, yscale="log", xscale="linear", ecx_levels=None, ecx_kind="IC")`.

- `source` is `"fits"`, `"ecx"` or `"data"`. The table is rebuilt on demand from the saved state, the same way `_fit_table` does; nothing new is persisted.
- `kind` is `jitter`, `strip`, `box`, `bar` or `scatter`. `x`, `y`, `color_by`, `panel_by` are column names, accepted with or without the `derived_` prefix as `data_table.column` already does. An unknown column returns the list of valid ones.
- Drawing reuses and generalises `plotting.plot_parameters` (its jitter and bar code, the CompanyX style map, panel paging, the dropped-points warnings). `plot_parameters` becomes a thin wrapper so `plot_fit_parameters` behaves as before.
- Hidden points are always reported by reason, as today.

### C. Wider fit curves (goal 3)

`plot_data_table(..., x_padding_pct=10)` passes the value through `plotting.plot` and `_fits` to `prepare_fitted(x_padding_pct=...)`. Padding is a percentage of the measured log10 span on each side, as the library defines it. The bot passes 100 when the user asks to extend the fits; unrequested plots keep today's 10. Bot-side cap: 300. The part of each curve outside the measured X range of that dataset is drawn dotted and the result adds the warning "Curves extended N% beyond the measured X range; the dotted parts are extrapolation." (My call: if the dotted split costs more than a small helper, fall back to the warning alone.) Existing rules stay: no refit, fits that cannot be drawn stay listed with reasons.

### D. Table image on request (goal 4)

Tool `render_table_image(source, parameter=None, layout="long", filters=None, max_relative_se=None, digits=3, max_rows=40, ecx_levels=None)`.

- Builds the same frame as the CSV tools, formats numbers with `data_table.sig` at 2 or 3 significant figures, draws a CompanyX-styled matplotlib table, sends it through `_queue_figures` (card image, PNG on the card), and also queues the full-precision CSV. Beyond `max_rows` it says how many rows the image omits.
- Gate: the tool refuses unless the turn's classified intent is a new `table_image` intent (added in `intent.py` and mapped to this tool). The refusal text says tables come as CSV and tells the user how to ask for an image. The system prompt rule at `ai_agent.py` lines 307 to 312, the message at `app.py` line 2821 and both `SKILL.md` files are rewritten to the new rule, and `[[prism-output-rules]]` in memory is updated.

### E. Guidance, routing and docs

Add rows to the `ai_agent.py` tool table for `build_ecx_table`, `plot_table` and `render_table_image`; tool schemas through `_workflow_tool`; add them to the tool map near `app.py` line 2952; map intents in `intent.py`. Update `skills/*/SKILL.md`, `memories/repo/bot-tools.md`, `playground-fixes.md` (log each tester complaint and its fix), and `docs/TEAMS_TEST_PROMPTS.md` (add the 11-22 prompts as replay prompts). Refresh the Understand-Anything graph after the work.

## Acceptance

Replay in the Playground (local bot, `devTools/playground_replay`): "give me IC10, IC20, IC30, IC90 on all the samples" yields a CSV plus preview in one tool call; "jitter of ic10" yields a figure in one or two calls; "extend the fit curves past the data" yields a figure with dotted extensions; "show that as a fancy table figure with 3 sig figs" yields a table image plus CSV, while "show me the parameter table" yields CSV only. Unit and fixture tests as listed in the plan. The existing 140 bot-side tests and the 291 library tests still pass.

## Left to the builder

File and function placement inside the named modules; exact figure sizing and fonts; the dotted-extension split; the shape of the public helper in `curves.py`; test fixtures (the synthetic Hill fits from `testing/test_saved_curves.py` and the real file `testing/File_B.prism` are available).

## Calls I made (change any)

IC means percent inhibition (ECx = 100 − level); positive-slope fits are reported, not converted. The SE filter on ECx rows uses the midpoint's SE and says so. Table sources are rebuilt per call, not stored. Padding default stays 10 and the bot passes 100 on request. The table image is gated by a classified intent, not by a model-set flag. No subagent builder check was run; I read this as the builder instead.
