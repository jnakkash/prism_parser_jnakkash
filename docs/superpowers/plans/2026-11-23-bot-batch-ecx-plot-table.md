# Bot batch ECx, generic table plot, wider curves and table image: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (the user chose native, inline execution) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Prism bot returns a batch IC/EC table, charts any column of its saved tables, draws fit curves past the measured X range on request, and draws a table image only when the user explicitly asks for one.

**Architecture:** Library gets one small public range helper shared with `curve_lookup`. `skills/prism_data_table` gets `ecx_table`; `skills/prism_plotting` generalises `plot_parameters` into `plot_columns` and gains a table-image renderer and an X padding option. `app.py` exposes four tool changes (`build_ecx_table`, `plot_table`, `render_table_image`, `plot_data_table` padding), `ai_agent.py` and `intent.py` route and gate them.

**Tech Stack:** Python, pandas, matplotlib (Agg), pytest, Microsoft 365 Agents SDK bot, Azure OpenAI Responses tool schema.

**Spec:** `docs/superpowers/specs/2026-11-23-bot-batch-ecx-plot-table-design.md` (approved by the user 2026-11-23; approach 2; table image on explicit request only, CSV default).

## Global Constraints

- IC convention: `kind="IC"` solves ECx = 100 − level (IC10 → ECx 90, IC20 → 80, IC30 → 70, IC90 → 10). `kind="EC"` solves ECx as given. Levels strictly between 0 and 100, at most 20 per call.
- A positive-HillSlope fit under `kind="IC"` gets an empty value and the reason `increasing curve; use kind=EC`. Never converted, never silently dropped.
- Every ECx row carries `extrapolated` (True, False, or empty when the observed range is unverified). A value presented without its flag is a failure.
- No refits, no model-written code execution, no new persisted table state (sources are rebuilt per call).
- Tables are CSV by default. A table image is produced only when the turn's classified intent is `table_image`; the full-precision CSV is always attached with it.
- `yscale="log"` hides non-positive values and says so; hidden points are always reported by reason.
- Charts and table images go out only through `_queue_figures` (card images), never `image/png` attachments.
- Colors come from `plotting.color_map` with the stored style map (CompanyX palette).
- Tool-round cap is `ai_agent._MAX_TOOL_ROUNDS = 12`; each new tool finishes its job in one call.
- Padding: default `x_padding_pct=10`; the bot passes 100 when the user asks to extend; bot-side cap 300.
- Existing tests keep passing: 291 library tests and the bot-side suite under `prism_parser-main/testing`. Known order-dependent failure `test_hardening.py::test_model_content_tracing_defaults_off` in a combined run is not fixed here (it passes alone).
- Reply style and persisted docs: follow `AGENTS.md`.

## Review Focus

1. A fit whose input table is unknown or whose axis is unverified: `extrapolated` is empty, not False. Pinned in Task 2.
2. A saved fit with a positive HillSlope, or an unsupported equation, under `kind="IC"`: row kept, value empty, reason set. Pinned in Task 2.
3. A level outside (0, 100), a duplicate level, or more than 20 levels: clear error, no partial table. Pinned in Task 2.
4. A user message that says "table" but not "image" or "figure": the table-image tool refuses. Pinned in Task 6.
5. `plot_table` with `source="ecx"` when `max_relative_se` hides rows or `yscale="log"` meets an empty or non-positive `x` column: reported by reason, not a crash or empty figure. Pinned in Task 4.

## File structure

- Modify `prism_parser-main/prism_extractor/curves.py`: add public `observed_range`, `is_extrapolated`; `curve_lookup` uses them.
- Modify `prism_parser-main/skills/prism_data_table/data_table.py`: add `ecx_table`, `ecx_preview`; add `ecx_frame` helper only if Task 3 needs it.
- Modify `prism_parser-main/skills/prism_plotting/plotting.py`: add `plot_columns`; `plot_parameters` becomes a wrapper; `plot(..., x_padding_pct=10)`; `_fits(..., x_padding_pct)`; add `table_image`.
- Modify `prism_parser-main/intent.py`: new intent `table_image`, `TURN_INTENT` ContextVar.
- Modify `prism_parser-main/app.py`: tools `tool_build_ecx_table`, `tool_plot_table`, `tool_render_table_image`; `tool_plot_data_table` gets `x_padding_pct`; tool map; rewritten message at line ~2821.
- Modify `prism_parser-main/ai_agent.py`: tool routing table (~216-232), rule at ~307-312, `_workflow_tool` schemas (~1031-1060), set `intent_module.TURN_INTENT`.
- Modify skills docs: `skills/prism_data_table/SKILL.md`, `skills/prism_plotting/SKILL.md`.
- Create tests: `testing/test_ecx_table.py`, `testing/test_plot_table.py`, `testing/test_table_image.py`; extend `testing/test_saved_curves.py`, `testing/test_fit_parameters.py` where noted.
- Modify docs/memory: `memories/repo/bot-tools.md`, `memories/repo/playground-fixes.md`, `docs/TEAMS_TEST_PROMPTS.md`, auto-memory `prism-output-rules.md`, `prism-release-0-2-state.md`.

Test fixtures: `files` fixture and `_prism`, `_docs` helpers in `testing/test_fit_parameters.py` / `test_prism_skills.py` (synthetic fits, `se=SE`); synthetic Hill fits `_fit` and `saved_curves_document` in `testing/test_saved_curves.py`; real file `testing/File_B.prism`. Run tests from `prism_parser-main`.

---

### Task 1: Public observed-range helper in the library

**Files:**
- Modify: `prism_parser-main/prism_extractor/curves.py` (near `_observed_bounds`, `curve_lookup` lines ~282-371)
- Test: `prism_parser-main/testing/test_saved_curves.py`

**Interfaces:**
- Produces: `observed_range(table: TableModel | None, fit: DatasetFit) -> tuple[float, float] | None` (min and max measured X in the table's own X units, `None` when unverified); `is_extrapolated(fit: DatasetFit, x: float, bounds: tuple[float, float] | None) -> bool | None` (`x` is the unlogged concentration; returns `None` when `bounds is None`).
- Consumes: `_observed_bounds`, `_equation`, `math` already in `curves.py`.

- [ ] **Step 1: Write the failing test** `test_public_range_helper_matches_curve_lookup` in `test_saved_curves.py`. Use `saved_curves_document`; take the fit and input table the same way `test_lookup_compares_log_fits_to_the_saved_input_axis` does. Assert: `observed_range(table, fit)` equals the bounds used there; `is_extrapolated(fit, x_inside, bounds) is False`; `is_extrapolated(fit, 10 * x_max, bounds) is True`; `is_extrapolated(fit, x.xx, None) is None`; and for every row of `curve_lookup(...)` the `extrapolated` value equals `is_extrapolated` on that row's `inferred_x`.
- [ ] **Step 2: Run** `pytest testing/test_saved_curves.py -k public_range -v`. Expected: FAIL, `observed_range` not defined.
- [ ] **Step 3: Implement** both functions in `curves.py` by moving the tolerance logic out of `curve_lookup` (`abs_tol` x.xx for log10 axes, `rel_tol=x.xx`, log10 of the concentration when `equation.x_transform == "log10"`). `curve_lookup` must call them; its output must not change.
- [ ] **Step 4: Run** `pytest testing/test_saved_curves.py -v`. Expected: all pass, including existing lookup tests.
- [ ] **Step 5: Commit** `feat: public observed_range and is_extrapolated shared with curve_lookup`.

**Regression risk:** `curve_lookup` boundary tolerance (log-scale zero boundary test `test_lookup_rounds_log_scale_inverse_at_zero_boundary`). Do not change the arithmetic, only its location.

---

### Task 2: `ecx_table` in the data-table skill

**Files:**
- Modify: `prism_parser-main/skills/prism_data_table/data_table.py` (after `fit_table`, line ~389)
- Create: `prism_parser-main/testing/test_ecx_table.py`

**Interfaces:**
- Consumes: Task 1 helpers; `predict_from_ecx(fit, ecx)` (raises `ValueError` for non-finite or invalid fits); `fitted_series({filename: document})` yielding `(identity, table, fit)`; `transform_x_sources`; `fit_table` registry pattern (same lookup by `(filename, dataset_id)`), `fields(table)`, `sig`.
- Produces: `ecx_table(table, documents, levels, kind="IC") -> pd.DataFrame` with columns `filename, table_title, analysis, Dataset, *derived fields, fit_uid, level, ecx_pct, x, y, extrapolated, reason, midpoint_rel_se_pct`; `ecx_preview(frame: pd.DataFrame, rows: int = 40) -> pd.DataFrame` (3 significant figures, text); module constant `MAX_LEVELS = 20`.

Row rules: one row per fit and level, in fit order then level order. `level` label is `f"{kind}{n:g}"` (`IC10`). `ecx_pct` is the value passed to `predict_from_ecx` (`100 - n` for IC, `n` for EC). `extrapolated` is `is_extrapolated(fit, x, observed_range(table, fit))`. `midpoint_rel_se_pct` is the fit's `IC50_rel_se_pct` or `EC50_rel_se_pct` (whichever is finite) computed exactly as `fit_table` does. Reasons: `increasing curve; use kind=EC` (positive HillSlope, IC only); the `ValueError` text from the library for unsupported or invalid fits; `fit not completed` when `fit.status != "COMPLETED"`. Rows with a reason have `x`, `y`, `extrapolated` empty.

- [ ] **Step 1: Write failing tests** in `test_ecx_table.py` using the `files` fixture:
  - `test_ic_levels_solve_the_complementary_ecx`: levels `[10, 20, 30, 90]` give `ecx_pct == [90, 80, 70, 10]` per fit; a fit with IC50 x.xx and HillSlope -1: `x` for IC10 equals `predict_from_ecx(fit, 90).x`; row count is `12 * 4`.
  - `test_ec_kind_uses_levels_as_given`: `kind="EC"`, `[10]` → `ecx_pct == 10`, label `EC10`.
  - `test_every_fit_is_kept_with_a_reason_when_it_has_no_value`: one fixture fit mutated to positive HillSlope under `kind="IC"` → empty `x`, reason `increasing curve; use kind=EC`; row count unchanged.
  - `test_extrapolated_is_empty_when_the_observed_range_is_unknown`: assert pandas `NA`/`None` (not False) for a fit whose `observed_range` is `None`.
  - `test_levels_are_validated`: `[0]`, `[100]`, `[10, 10]`, `list(range(1, 22))`, `[]` each raise `ValueError` naming the problem.
  - `test_midpoint_rel_se_matches_fit_table`: equals the `IC50_rel_se_pct` column of `fit_table` for the same fit.
  - `test_preview_uses_three_significant_figures`: `ecx_preview` cell for `x` equals `sig(x)`.
- [ ] **Step 2: Run** `pytest testing/test_ecx_table.py -v`. Expected: FAIL, `ecx_table` not defined.
- [ ] **Step 3: Implement** `ecx_table` and `ecx_preview`. Reuse the registry and `known` lookup from `fit_table` by extracting nothing new unless the duplicate exceeds a few lines; if it does, factor a private `_identity_rows(table, documents)` generator used by both (behaviour of `fit_table` unchanged).
- [ ] **Step 4: Run** `pytest testing/test_ecx_table.py testing/test_fit_parameters.py -v`. Expected: pass.
- [ ] **Step 5: Commit** `feat: batch ECx/ICx table with extrapolation flags and reasons`.

**Regression risk:** `fit_table` column order is relied on by `plot_parameters`, `test_fit_parameters`; do not touch it if refactoring is not clearly safe.

---

### Task 3: `build_ecx_table` bot tool

**Files:**
- Modify: `prism_parser-main/app.py` (after `tool_build_fit_table`, tool map near line ~2952)
- Modify: `prism_parser-main/ai_agent.py` (`_workflow_tool` schema after `build_fit_table`, routing table ~216-232)
- Modify: `prism_parser-main/intent.py` (`_TOOL`, `_ACTION`, `_PROMPT`: reuse intent `fit_table` for ECx requests; do not add a new intent)
- Test: `prism_parser-main/testing/test_ecx_table.py`

**Interfaces:**
- Consumes: `data_table.ecx_table`, `data_table.ecx_preview`, `_data_table(state)`, `_table_folder()`, `_output_path`, `_queue_output`, `turn_files`, `ToolEvidence`, `_MergeInputError`, `_table_columns`.
- Produces: `tool_build_ecx_table(levels: list[float] | None = None, kind: str = "IC", filters: dict | None = None, max_relative_se: float | None = None) -> str`, default levels `[10, 20, 30, 90]`; registered as `"build_ecx_table"`; CSV named `prism_ecx_table_*.csv` (full precision); evidence `ToolEvidence("build_ecx_table", ...)` with warnings per reason count.

Behaviour: `filters` apply to the ECx frame's columns through `data_table.column`; `max_relative_se` hides rows whose `midpoint_rel_se_pct` is above the value, or empty, and the message says "the SE of the fit's midpoint (IC50/EC50), not of the ICx value". Result message lists counts: rows with a value, extrapolated rows, rows with a reason grouped by reason, hidden rows by reason. Preview posted via `turn.tables` exactly like `tool_build_fit_table`. The message replaces the line "Tables are CSV downloads, never images." with "Tables are CSV downloads. Send a table image only when the user explicitly asks for one."

- [ ] **Step 1: Write failing tests** (mirror `test_bot_makes_the_chart_and_table_without_a_review`): `test_bot_builds_the_ecx_table_in_one_call`: after `build_data_table(names)`, one `tool_registry["build_ecx_table"]()` call returns text containing `IC10`, `IC90`, the count line, and the midpoint-SE note; exactly one new CSV in `turn_files.get().exports`; CSV has `12 * 4` rows and full precision; preview posted in `turn.tables`; `ToolEvidence` recorded `ok`. `test_ecx_table_without_data_table_fails_clearly`: no files → returns "No data table yet…" and evidence `failed`. `test_ecx_table_reports_se_hidden_rows`: `max_relative_se=100` hides the rows whose midpoint SE is above 100 or missing, counted by reason.
- [ ] **Step 2: Run** `pytest testing/test_ecx_table.py -k bot -v`. Expected: FAIL (`KeyError: 'build_ecx_table'`).
- [ ] **Step 3: Implement** the tool, map entry, schema (`levels`: array of number, `kind`: enum `IC`/`EC`, `filters: _FILTERS`, `max_relative_se`), routing-table row "IC10/IC20/EC-level table for all fits → `build_ecx_table`", and extend `intent.py` `_TOOL["fit_table"]` handling so `satisfied("fit_table", ...)` accepts either `build_fit_table` or `build_ecx_table` (change `_TOOL` value matching to a set for that intent only).
- [ ] **Step 4: Run** `pytest testing/test_ecx_table.py testing/test_fit_parameters.py::test_every_tool_the_skills_name_is_registered -v`. Expected: pass (the registry/schema equality test also confirms the schema and map agree).
- [ ] **Step 5: Commit** `feat: build_ecx_table bot tool for batch IC/EC levels`.

**Regression risk:** `test_every_tool_the_skills_name_is_registered` requires schema names equal registry names and every tool a SKILL.md names to exist; Task 7 updates the SKILL.md files, so add the tool names there in the same commit if that test fails.

---

### Task 4: Generic `plot_table` (generalise `plot_parameters`)

**Files:**
- Modify: `prism_parser-main/skills/prism_plotting/plotting.py` (`plot_parameters` lines ~269-351)
- Modify: `prism_parser-main/app.py` (new tool after `tool_plot_fit_parameters`; tool map)
- Modify: `prism_parser-main/ai_agent.py` (schema, routing row, `intent`)
- Modify: `prism_parser-main/intent.py` (`plot_params` also satisfied by `plot_table` when it produced figures)
- Create: `prism_parser-main/testing/test_plot_table.py`

**Interfaces:**
- Produces: `plotting.plot_columns(frame, out_dir, *, y, kind="jitter", x="derived_molecule", color_by=None, panel_by="filename", yscale="log", xscale="linear", colors=None, name="prism_table", style_state=None, label=None) -> RenderResult`. `frame` is an already-selected frame (hidden counts reported by the caller). `kind` ∈ `jitter`, `strip`, `box`, `bar`, `scatter`; `scatter` needs numeric `x`. `y` must be numeric; non-numeric or all-NaN `y` returns `status="failed"` with the column list in a warning. `plot_parameters` keeps its signature and result text ("N fits shown as P by X", "bar = median of the shown fits"), implemented as selection (`select_fits`) plus `plot_columns`.
- Produces: `tool_plot_table(source: str, kind: str, x: str, y: str, color_by: str | None = None, panel_by: str | None = "filename", filters: dict | None = None, max_relative_se: float | None = 100, yscale: str = "log", xscale: str = "linear", ecx_levels: list[float] | None = None, ecx_kind: str = "IC") -> str`, registered `"plot_table"`, decorated `@_serialize_plot`, returns `_queue_figures(result, "plot_table")`.
- Consumes: `data_table.fit_table`, `data_table.ecx_table`, the raw data table (`source="data"` uses `_data_table(state)` table with `status == "valid"` rows), `data_table.column`, `data_table.load_styles/save_styles`.

Source handling: `fits` → `fit_table`; `ecx` → `ecx_table(…, ecx_levels or [10, 20, 30, 90], ecx_kind)` with rows lacking `x`/`y` hidden as `no value (reason)`; `data` → valid raw rows. Unknown column → `ValueError` listing valid columns (accepted with or without the `derived_` prefix through `data_table.column`). `max_relative_se` applies on `ecx` to `midpoint_rel_se_pct` and on `fits` to the `IC50` family via `select_fits(…, "IC50", …)` only when `y` is a saved parameter; otherwise a column-agnostic filter on `<y>_rel_se_pct` if that column exists.

- [ ] **Step 1: Write failing tests** in `test_plot_table.py`:
  - `test_plot_parameters_is_unchanged`: the existing assertions of `test_parameter_chart_has_categories_on_x_one_panel_per_file_and_reports_hidden_fits` still pass (run that test unchanged as the guard) and `plot_parameters(...).message()` text is byte-identical for the same input before and after the refactor (capture the string in the test as the fixture's expected value).
  - `test_ecx_jitter_one_dot_per_value_row`: `plot_columns(ecx_frame, y="x", kind="jitter", x="derived_molecule", …)` draws `rows with value` points; `result.raw_points` equals that count.
  - `test_each_kind_renders`: parametrize `jitter, strip, box, bar, scatter`; each `status == "ok"`, PNG valid.
  - `test_unknown_column_lists_valid_ones`: ValueError text contains `derived_molecule`.
  - `test_log_axis_hides_non_positive_and_says_so`: a frame with a zero in `y` and `yscale="log"` → warning `1 hidden: not positive, so not on a log axis.`; an all-non-positive frame → `status == "failed"`, no PNG, warning present.
  - `test_ecx_rows_without_value_are_reported_not_plotted`.
  - `test_bot_plot_table_ecx_figure`: via `tool_registry["plot_table"](source="ecx", kind="jitter", x="molecule", y="x", color_by="donor")` → reply contains "Figure status: ok", one card image, `ToolEvidence.figures == 1`.
- [ ] **Step 2: Run** `pytest testing/test_plot_table.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Move the drawing body of `plot_parameters` into `plot_columns` (parameter name → `y`; jitter code, bar median, panel paging, `_save`, palette via `color_map` and `style_state`); add `strip` (jitter 0), `box` (`ax.boxplot` per category, points overlaid), `scatter` (numeric x, optional `xscale`). `plot_parameters` selects fits, applies the log filter, then calls `plot_columns` and keeps its `result.counts` wording.
- [ ] **Step 4: Implement the tool, map entry, schema and routing row.** Schema `kind` enum, `source` enum `fits|ecx|data`, `x`/`y` required strings.
- [ ] **Step 5: Run** `pytest testing/test_plot_table.py testing/test_fit_parameters.py testing/test_chat_export.py -v`. Expected: pass.
- [ ] **Step 6: Commit** `feat: plot_table charts any column of the fit, ECx or data table`.

**Regression risk:** `plot_fit_parameters` output and the 2-stacked-panel layout for many categories; keep the same `per_figure` and sizing rules inside `plot_columns`.

---

### Task 5: Wider fit curves with a marked extension

**Files:**
- Modify: `prism_parser-main/skills/prism_plotting/plotting.py` (`_fits` line ~81, `plot` line ~128, curve drawing ~212-220)
- Modify: `prism_parser-main/app.py` (`tool_plot_data_table`)
- Modify: `prism_parser-main/ai_agent.py` (schema)
- Test: `prism_parser-main/testing/test_plot_table.py` (padding tests)

**Interfaces:**
- Produces: `plotting.plot(..., x_padding_pct: float = 10)` and `plotting._fits(documents, rows, x_padding_pct=10)` passing the value to `prepare_fitted(x_padding_pct=...)`; `tool_plot_data_table(..., x_padding_pct: float = 10)` clamped to `[0, 300]`; schema property `x_padding_pct` number, description "percent of the measured log10 span added on each side; use 100 when the user asks to extend the curves".
- Consumes: `prepare_fitted(x_padding_pct=...)` (`_review.py:312`, already supports it), `_sample_bounds`.

Extension rule: the part of each curve outside that dataset's measured X range (min and max of its plotted raw `x`) is drawn dotted in the same color; the part inside stays as today. The result adds the warning `Curves extended {n:g}% beyond the measured X range; the dotted parts are extrapolation.` only when `x_padding_pct > 10`. If splitting costs more than a small helper, fall back to the warning alone and record the fallback in the commit message.

- [ ] **Step 1: Write failing tests:** `test_padding_widens_the_sampled_curve`: for the same fixture, the plotted curve x-range with `x_padding_pct=100` is wider than with 10 (read `ax.lines` from the closed figures, capture via `monkeypatch.setattr(pl.plt, "close", figures.append)` as `test_fit_parameters` does); `test_extension_is_dotted_and_warned`: lines outside the raw range have linestyle `:`, and the warning text appears only for padding above 10; `test_default_padding_is_unchanged`: padding 10 gives the same curve x-extent as the pre-change behaviour (assert against `prepare_fitted(documents, x_padding_pct=10)` output); `test_bot_clamps_padding`: `tool_plot_data_table(x_padding_pct=1000)` calls `plotting.plot` with 300 (monkeypatch spy).
- [ ] **Step 2: Run** `pytest testing/test_plot_table.py -k padding -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the pass-through, clamp, dotted split and warning.
- [ ] **Step 4: Run** `pytest testing/test_plot_table.py testing/test_prism_skills.py -v`. Expected: pass (existing plot tests unchanged at default padding).
- [ ] **Step 5: Commit** `feat: x_padding_pct on plot_data_table with dotted extrapolated curve parts`.

**Regression risk:** `result.curves` count and `result.status` rules in `plot` must not change at default padding.

---

### Task 6: Table image on explicit request

**Files:**
- Modify: `prism_parser-main/intent.py` (`INTENTS`, `_PROMPT`, `_TOOL`, `_ACTION`, `TURN_INTENT` ContextVar)
- Modify: `prism_parser-main/ai_agent.py` (set `intent_module.TURN_INTENT` after `_classify`, reset at turn end; schema; routing row; rewrite the table-never-image rule at ~307-312)
- Modify: `prism_parser-main/skills/prism_plotting/plotting.py` (`table_image`)
- Modify: `prism_parser-main/app.py` (`tool_render_table_image`; message at ~2821 already reworded in Task 3)
- Create: `prism_parser-main/testing/test_table_image.py`

**Interfaces:**
- Produces: `intent.INTENTS` gains `"table_image"` with `_PROMPT` line `table_image: explicitly asks for a table as an image or a figure (not merely a table, a summary or a CSV).`; `intent.TURN_INTENT: ContextVar[str]` default `"other"`; `intent._TOOL["table_image"] = "render_table_image"`, `_ACTION["table_image"] = "draw the table as an image"`, and `satisfied` requires `evidence.figures` for it.
- Produces: `plotting.table_image(frame: pd.DataFrame, out_dir, *, title: str, max_rows: int = 40, name: str = "prism_table") -> RenderResult` (CompanyX header colors, white background, text cells already formatted by the caller, `result.counts` says "N of M rows drawn"; rows beyond `max_rows` are listed as omitted in a warning).
- Produces: `tool_render_table_image(source: str = "fits", parameter: str | None = "IC50", layout: str = "long", filters: dict | None = None, max_relative_se: float | None = None, digits: int = 3, max_rows: int = 40, ecx_levels: list[float] | None = None, ecx_kind: str = "IC") -> str`, registered `"render_table_image"`.
- Consumes: `data_table.sig(value, digits)`, `data_table.fit_preview`, `data_table.ecx_preview`, `data_table.fit_matrix`, `_queue_figures`, `_queue_output`.

Behaviour: `digits` must be 2 or 3 else `ValueError` "digits must be 2 or 3". Sources `fits` or `ecx` only. The tool refuses unless `intent.TURN_INTENT.get() == "table_image"`: the refusal text is "Tables come as CSV. Ask for a table figure or image to get one." and evidence is `failed` with that error; no file is created. When allowed it draws the image through `_queue_figures(result, "render_table_image")` and also writes and queues the full-precision CSV (same builders as `build_fit_table` or `build_ecx_table`; reuse their frames, do not duplicate the logic).

- [ ] **Step 1: Write failing tests** in `test_table_image.py`:
  - `test_refuses_without_the_table_image_intent`: `TURN_INTENT` left at `"other"` → refusal text, no PNG queued, no CSV queued, evidence `failed`.
  - `test_draws_image_and_csv_when_asked`: set `intent.TURN_INTENT` to `"table_image"` → one card image and one CSV on the download card; reply says full-precision CSV attached.
  - `test_digits_two_and_three`: cell text for x.xx is `x.xx` or `x.xx` per `sig(…, 2)` and `x.xx` per `sig(…, 3)`; `digits=4` raises `ValueError`.
  - `test_rows_beyond_max_rows_are_reported`: 12 fits with `max_rows=5` → warning "7 rows omitted from the image; all rows are in the CSV".
  - `test_classifier_prompt_has_the_new_intent`: `"table_image" in intent.INTENTS` and the word appears in `intent._PROMPT`; `classify` with a stub client returning `{"intent": "table_image"}` returns it.
  - `test_system_prompt_states_the_new_table_rule`: `"table image" in ai_agent.SYSTEM_PROMPT.lower()` and the old sentence "A table is never rendered as an image" is gone.
  - Replay prompts in the final regression test: "show me the parameter table" leaves the intent as `fit_table` and no image is made (stub the classifier).
- [ ] **Step 2: Run** `pytest testing/test_table_image.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** intent changes, `TURN_INTENT` set in `process_message` right after `_classify` (and reset in a `finally` at return paths, using `token = TURN_INTENT.set(intent)` / `TURN_INTENT.reset(token)`), `plotting.table_image`, the tool, schema and routing row, and rewrite the system-prompt rule to: "Every table is delivered as a CSV on the download card with at most a short preview in chat. Draw a table as an image only when the user explicitly asks for a table figure or image; call `render_table_image`, which also attaches the CSV."
- [ ] **Step 4: Run** `pytest testing/test_table_image.py testing/test_fit_parameters.py testing/test_agent_output_claims.py -v`. Expected: pass.
- [ ] **Step 5: Commit** `feat: render_table_image on explicit request only, CSV stays default`.

**Regression risk:** Anything asserting the old rule text ("never rendered as an image", "Tables are CSV downloads, never images"): grep `testing/` and fix assertions that encode the old rule to the new rule; do not weaken the refusal. A model-set flag must not be able to bypass the gate (the gate reads `TURN_INTENT`, never an argument).

---

### Task 7: Guidance, routing consistency and docs

**Files:**
- Modify: `prism_parser-main/ai_agent.py` (routing table text, rule at ~251 listing the no-review tools: add `build_ecx_table`, `plot_table`, `render_table_image`; Vignette/log guidance lines unchanged)
- Modify: `prism_parser-main/skills/prism_data_table/SKILL.md`, `prism_parser-main/skills/prism_plotting/SKILL.md` (name `build_ecx_table`, `plot_table`, `render_table_image`; IC convention; midpoint-SE proxy; image only on explicit request; padding 100 on "extend")
- Modify: `prism_parser-main/memories/repo/bot-tools.md`, `memories/repo/playground-fixes.md` (log each 11-22 complaint and its fix), `docs/TEAMS_TEST_PROMPTS.md` (add the replay prompts: "give me IC10, IC20, IC30, IC90 on all the samples", "jitter of ic10 colored by donor", "extend the fit curves past the data", "show that as a fancy table figure with 3 sig figs", "show me the parameter table")
- Modify: `prism_parser-main/testing/test_skill_alignment.py` (add the three tool names to the tool list at line ~49) and `testing/test_library_bot_integration.py:133` expected tool set
- Test: `testing/test_skill_alignment.py`, `testing/test_library_bot_integration.py`

**Interfaces:** Consumes the tool names from Tasks 3, 4 and 6; produces no code.

- [ ] **Step 1: Update the two alignment tests first** (add `build_ecx_table`, `plot_table`, `render_table_image` to the expected names) and run `pytest testing/test_skill_alignment.py testing/test_library_bot_integration.py -v`. Expected: FAIL until the SKILL.md files name them.
- [ ] **Step 2: Edit** the SKILL.md files, system-prompt text and docs listed above.
- [ ] **Step 3: Run** the same tests. Expected: pass.
- [ ] **Step 4: Commit** `docs: skills, prompt and test prompts for batch ECx, plot_table and table images`.

---

### Task 8: Regression, replay and wrap-up

**Files:** none new except memory edits.

- [ ] **Step 1: Full library suite.** From `prism_parser-main`: `pytest testing -q -p no:cacheprovider` split as the repo documents (library tests then bot tests). Expected: library 291 passed (plus the Task 1 test), bot-side all passed. If `test_hardening.py::test_model_content_tracing_defaults_off` fails in the combined run, re-run it alone; record the known order dependence, do not fix.
- [ ] **Step 2: Playground replay** (local bot, `devTools/playground_replay`) of the five prompts in `docs/TEAMS_TEST_PROMPTS.md` from Task 7. Check: one `build_ecx_table` call yields CSV plus preview; "jitter of ic10" yields a figure within two calls; "extend the fit curves" yields dotted extensions; "fancy table figure with 3 sig figs" yields image plus CSV; "show me the parameter table" yields CSV only. Record results in `docs/ACCEPTANCE_RESULTS.md` under a new dated section; state anything not replayed.
- [ ] **Step 3: Update memories.** Auto-memory `prism-output-rules.md` (tables CSV by default; image only on explicit request; ECx convention) and `prism-release-0-2-state.md` (the `.ua` graph is current at the last refreshed commit, not `0a0ab5b`; update after Step 4). Fix the same stale-graph note in `memories/repo/README.md`.
- [ ] **Step 4: Refresh the Understand-Anything graph** with the supported incremental update (`/understand`, incremental). Do not claim it updated unless the command succeeded and `.ua/meta.json` `gitCommitHash` matches `git rev-parse HEAD`.
- [ ] **Step 5: Final review and handoff.** One fresh reviewer on the most capable model reads the whole branch diff against the spec; fix findings. Report to the user with what was and was not verified. Do not push, open a PR or deploy without the user's go-ahead.

## Self-review

- Spec coverage: A → Tasks 1-3; B → Task 4; C → Task 5; D → Task 6; E → Task 7; acceptance → Task 8. Calls made in the spec (IC convention, midpoint SE proxy, rebuilt sources, padding 10/100, intent gate) each appear in Global Constraints or a task.
- Type consistency: `ecx_table(table, documents, levels, kind)` (Task 2) is called the same way in Tasks 3, 4, 6; `observed_range`/`is_extrapolated` (Task 1) are used in Task 2; `plot_columns(frame, out_dir, *, y, ...)` (Task 4) is the only drawing entry point reused by `plot_parameters`; `TURN_INTENT` (Task 6) is read only by `tool_render_table_image`.
- Left to the implementer: exact figure sizing and fonts for the table image, the dotted-split helper shape, and the private helper factored out of `fit_table` if worthwhile.
- Not decided in the spec and decided here: `build_ecx_table` reuses the `fit_table` intent (no new intent), because "IC10 table" is the same user need and avoids a second classifier label.
