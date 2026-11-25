# Skill and Runtime Action Enforcement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make ordinary requests reliably run the existing Prism tools, keep metadata and style stable across turns, and report only what execution evidence shows.

**Architecture:** Tools keep returning Markdown for users, and additionally record a structured `ToolEvidence` in a per-turn context. `process_message()` classifies the user's intent with one small model call, derives a completion requirement from it, and keeps looping (bounded) until the evidence satisfies it. Identity, style and review fixes live next to the code they fix (`data_table.py`, `plotting.py`, `bot_analysis_workflow.py`, `app.py`).

**Tech Stack:** Python 3.11 (Azure) / 3.13 (local), pandas, matplotlib, pytest, Azure OpenAI Responses API, Microsoft 365 Agents SDK 0.8.0. Work from `prism_parser-main/`: `python -m pytest`.

**Spec:** The user's request of 2026-11-21 (12 sections), recorded verbatim in this session. Section numbers below, "S1"…"S12", refer to it. Branch: `JN_Final`.

## Global Constraints

- Never commit or print secrets; scan staged diffs for the real values of `*SECRET*`, `*API_KEY*`, `*CONNECTION_STRING*` before every commit.
- Tables are CSV downloads, never images. Charts are shown in chat and downloadable as PNG.
- Retain explicit loading of the two runtime skills in `ai_agent.py`; `.github/skills/` is development-only.
- Reuse `RenderResult`, `valid_png`, `_queue_output`, `TurnFiles`, `WorkflowStore`, `file_fingerprint` and `playground_replay`; no new dependency.
- Deployed `requirements.txt` stays pinned; new root modules go in `devTools/build_zip.py` `RUNTIME_FILES` and in `test_deployment_zip_excludes_local_prism_data`.
- Do not add scientific equivalences (e.g. MOL-C is not PROG-1, CHO APC is not Jurkat-CHO). Unresolved interpretation is flagged `ambiguous`, never guessed.
- Ordinary charts and tables never require formal review.

## Review Focus

- A model that answers "Done, here is the plot" after a tool returned `Figure status: failed … prism_plot_1.png`: must not satisfy the requirement (Task 1, Task 6).
- A donor-like number inside a dose, date or clone label ("1000 nM IL2", "2026-03-02", "B7-1234"): must not become a donor (Task 3).
- Filtering to `[B]` after rendering `[A, B]`: B keeps its colour/marker/line, also after a restart (Task 2).
- User replaces an uploaded file with a different file of the same name, then asks to re-plot: stale state is rebuilt and the revision changes (Task 4).
- Figure limit truncation or one broken PNG leaves zero queued images: message says so, downloads of the remaining images still go out (Task 5).

## File Structure

| File | Responsibility |
|---|---|
| `tool_evidence.py` (new) | `ToolEvidence`, per-turn recorder, JSON serialisation, legacy adapter |
| `intent.py` (new) | `Intent`, `classify()`, completion requirements |
| `skills/prism_plotting/plotting.py` | persistent style registry in `color_map`/`plot`/`plot_parameters` |
| `skills/prism_data_table/data_table.py`, `rules.json` | donor/date/cell-context inference, identity, revisions |
| `skills/prism_data_table/references/metadata_rules.md` (new) | long scientific rules, loaded into the prompt by code |
| `skills/*/SKILL.md` | concise operational skills |
| `ai_agent.py` | routing prompt, readiness check, enforcement loop, structured tool output |
| `app.py` | handlers record evidence, figure accounting, delivery reconciliation |
| `bot_analysis_workflow.py` | revision reuse, idempotent confirmation |
| `bot_storage.py` | `TurnFiles.evidence`, `FigureCounts` |
| `devTools/build_zip.py` | ship new modules and resources |
| tests under `testing/` | per task, listed below |

---

### Task 1: Structured tool evidence (S5)

**Files:**
- Create: `tool_evidence.py`, `testing/test_tool_evidence.py`
- Modify: `bot_storage.py` (`TurnFiles.evidence: list`), `app.py` handlers for `build_data_table`, `edit_data_table`, `plot_data_table`, `plot_fit_parameters`, `build_fit_table`, `inventory_files`, `list_files`; `ai_agent.py` (`process_message`, delete `_FIGURE_MADE`); `devTools/build_zip.py`

**Interfaces:**
- Produces: `ToolEvidence(operation: str, status: Literal["ok","partial","failed"], revision: str|None, observations: int|None, curves: int|None, artifacts: list[str], warnings: list[str], errors: list[str], queued: int|None, delivered: int|None)`; `record(evidence)` appends to `turn_files.get().evidence` (no-op outside a turn); `drain() -> list[ToolEvidence]`; `to_json(evidence, text) -> str` returns `{"evidence": {...}, "text": "..."}` via `json.dumps`; `from_legacy(operation, text) -> ToolEvidence` adapts Markdown from tools that do not record evidence (status `failed` on `Error executing`/`Unknown tool`/`Figure status: failed`, else `ok`, artifacts empty).
- Consumes: `RenderResult.status/png_paths/raw_points/curves/warnings`.

- [ ] **Step 1: Write failing tests** in `test_tool_evidence.py`: `test_failed_result_mentioning_png_is_not_a_figure` (a failed `plot_data_table` text containing `prism_plot_1.png` yields `status=="failed"` and `figure_count(evidence)==0`); `test_to_json_round_trips_and_is_not_a_dict_repr` (`json.loads(to_json(...))["evidence"]["status"]`); `test_legacy_adapter_marks_errors_failed`; `test_exception_in_tool_records_failed`.
- [ ] **Step 2: Run** `python -m pytest testing/test_tool_evidence.py -q` → FAIL (module missing).
- [ ] **Step 3: Implement** `tool_evidence.py` as a dataclass plus a `ContextVar`-free recorder that uses `turn_files`. `figure_count(evidence)` counts artifacts ending `.png` that exist with `valid_png`.
- [ ] **Step 4: Handlers record evidence.** `tool_build_data_table` records `operation="build_data_table"`, `observations=len(table)`, `revision=table.attrs["revision"]` (Task 4), artifacts = CSV path. `tool_edit_data_table` records matched/updated/unresolved in `warnings`, `status="partial"` when `unresolved` non-empty, `failed` on `ValueError`/`_MergeInputError` and on "Build the data table first". `_queue_figures` (Task 5) records `plot_*` evidence with `curves`, `queued`. Failure branches that currently return `**Figure status: failed.**` also record `failed`.
- [ ] **Step 5: `process_message` serialises.** In the tool loop, after each call `evidence = drain() or [from_legacy(call.name, text)]`; `output = to_json(evidence[-1], text)`; append `(call.name, args, evidence)` to a local `executed` list. Remove `_FIGURE_MADE`; `figure_made` becomes `any(figure_count(e) for _, _, e in executed)`. `_remember()` writes evidence status, not the first 160 characters of text.
- [ ] **Step 6: Run** `python -m pytest testing/test_tool_evidence.py testing/test_agent_output_claims.py -q` → PASS (update existing claim tests whose fake tools return plain strings; they still pass through `from_legacy`).
- [ ] **Step 7: Add `tool_evidence.py` to `RUNTIME_FILES` and the zip test; commit** `feat: structured tool evidence replaces text-based figure detection`.

### Task 2: Persistent plot styles (S6)

**Files:**
- Modify: `skills/prism_plotting/plotting.py`, `app.py` (`tool_plot_data_table`, `tool_plot_fit_parameters`), `skills/prism_data_table/data_table.py` (`STYLE_FILE`, `load_styles/save_styles`)
- Test: `testing/test_prism_skills.py`

**Interfaces:**
- Produces: `color_map(values, colors=None, registry: dict | None = None) -> dict[value, (color, marker, line)]` where `registry` is `{"order": [value,...]}` for one `color_by` field; new values are appended in first-seen sorted order and never renumbered; style *i* uses the existing palette formula `(DUALITAS[i%6], MARKERS[(i+i//6)%6], LINES[(i//3+i//6)%4])`. `plot(..., styles: dict | None = None)` and `plot_parameters(..., styles=None)` keep `styles[color_by]` as that registry and mutate it. `data_table.load_styles(folder) -> dict[str, dict]`, `save_styles(folder, styles)` write `.prism-style-map.json` atomically beside `.prism-table-rules.json` (owner-scoped uploads folder).
- Consumes: `data_table.save_state` atomic write pattern.

- [ ] **Step 1: Tests:** `test_style_is_stable_across_filters` (render `[A,B]` then `[B]` with one `styles` dict: B's tuple identical); `test_new_category_keeps_existing_assignments` (add C: A and B unchanged); `test_styles_survive_restart` (save, reload via `load_styles`, same tuples); `test_color_by_fields_are_independent` (`derived_molecule` vs `derived_donor_group` registries separate); `test_raw_points_and_fit_share_style` (pixel colour check on the existing overlay fixture, or inspect `Line2D` colours); `test_more_than_six_categories_differ_in_marker_or_line` (7 values → 7 distinct tuples). Run → FAIL.
- [ ] **Step 2: Implement** the registry-backed `color_map`; when `registry` is None keep today's sorted behaviour so `plot_parameters` callers outside the bot are unchanged. Explicit `colors` overrides still win.
- [ ] **Step 3: Wire** the two handlers: `styles = data_table.load_styles(folder)` before render, `save_styles` after a non-failed render.
- [ ] **Step 4: Run** `python -m pytest testing/test_prism_skills.py testing/test_library_plots.py testing/test_fit_parameters.py -q` → PASS. Commit `fix: persistent per-field plot styles`.

### Task 3: Metadata inference (S7)

**Files:**
- Modify: `skills/prism_data_table/data_table.py` (`_infer`), `rules.json`
- Test: `testing/test_prism_skills.py`

**Interfaces:**
- `rules.json` gains `"dose_units": ["nM","uM","µM","pM","mM","ng","ug","µg","mg","ml","mL","%","x","fold"]`, `"assay_system_overrides"` (replaces the two cell-type entries), and `"measured_cell_types"` stays `cell_types`.
- New field `derived_assay_system` added to `FIELDS` (after `derived_project_or_assay`). Per-dataset JSON column `annotation_evidence` = `{field: matched source text}` (provenance), excluded from the `_source` loops.
- `_infer(...)` returns `derived_date` normalised `YYYY-MM-DD` and records the original token (`YYYYMMDD`, `2026-03-02`) in `annotation_evidence["derived_date"]`.

- [ ] **Step 1: Tests (fail first):** `test_concentration_is_not_a_donor` (title `"IL2 1000 nM CD4"` → no `derived_donor_group`; title `"Div 1+ DNR01"` → `D-01`; `"Human DNR08"` → `D-08`); `test_ratio_date_and_clone_tokens_are_not_donors` (`"1:1000"`, `"2026"`, `"B7-1234"`); `test_both_filename_date_formats` (`YYYYMMDD …`→`2026-03-02`, `2026-03-02 …`→same, `20261340 …`→missing, token preserved in evidence); `test_assay_system_and_cell_population_stay_separate` (file `File_I.prism`, title `"CD8 Div 1+ DNR01"` → `derived_cell_type == "CD8"`, `derived_assay_system == "CHO APC"` with source `rule`, never `"Jurkat-CHO cells"`; Jurkat file with title `"NK"` → cell_type `NK`, assay_system `Jurkat-CHO cells`); `test_missing_cell_population_is_flagged_not_guessed` (CHO APC file, title without a cell word → `derived_cell_type_source == "missing"`).
- [ ] **Step 2: Implement.** Donor candidates are discarded when the token is followed within 2 characters by a `dose_units` entry, preceded by a digit/`:`/`-`/`.`, or lies inside a date match; known `donor_tokens` and prefixed forms stay accepted. Date regex `(?<!\d)(20\d{2})[-_]?(\d{2})[-_]?(\d{2})(?!\d)` validated with `datetime.date`. File overrides now write `derived_assay_system`; `derived_cell_type` comes only from the title. Do **not** map CHO APC to Jurkat-CHO.
- [ ] **Step 3: Update existing assertions** in `test_table_has_every_column_reconciled_counts_and_separate_identities`, preview, and any test asserting `Jurkat-CHO cells` in `derived_cell_type` (grep `Jurkat-CHO` in `testing/`).
- [ ] **Step 4: Run** `python -m pytest testing/test_prism_skills.py testing/test_group_review.py testing/test_library_tables.py -q` → PASS. Commit `fix: donor, date and cell-context inference`.

### Task 4: Dataset and rule identity (S8)

**Files:**
- Modify: `skills/prism_data_table/data_table.py` (`build`, `load_state`, `save_state`), `app.py` (`_table_document`, `_data_table`, `tool_build_data_table`)
- Test: `testing/test_prism_skills.py`

**Interfaces:**
- `PARSER_VERSION = "1"` constant in `data_table.py`.
- `fingerprint(path) -> {"sha256": str, "size": int}` (content hash, cached by `(path, mtime_ns, size)`).
- `build(documents, user_rules=(), fingerprints=None) -> DataFrame` with `table.attrs`: `rules_version = sha256(canonical json of RULES + user_rules)[:12]`, `revision = sha256(sorted(name:sha256) + rules_version + PARSER_VERSION)[:16]`.
- `observation_id = "obs-" + sha1(f"{sha256[:16]}|{sheet_id}|{col_uid}|{Replicate}|{ordinal}")[:16]` where `ordinal` is the row position within `(filename, sheet_id, col_uid, Replicate)`. It does not depend on file order or on annotations. New column `source_key` = same material, readable. Annotation version lives only in `table.attrs`.
- State JSON: `{"files": [...], "rules": [...], "fingerprints": {name: {...}}, "revision": str}`; `load_state` tolerates old files without the new keys.

- [ ] **Step 1: Tests:** `test_observation_ids_ignore_file_order` (build with files `[a,b]` and `[b,a]`: same id set, same id per measurement); `test_observation_ids_survive_rule_changes` (add a user rule: ids equal, `rules_version` differs); `test_replaced_file_changes_revision_and_ids` (overwrite fixture with different content, same name: revision differs and `tool_plot_data_table` output reports a rebuild, never the previous revision); `test_metadata_join_never_multiplies_observations` (registry with a duplicate `KEY` raises, observation count unchanged); `test_rules_are_owner_scoped` (two owners' `uploads/<owner>` folders do not share rules/styles); `test_download_urls_not_in_state` (state JSON contains no `http`).
- [ ] **Step 2: Implement.** `_data_table` computes fingerprints from files, compares with `state["fingerprints"]`; on change it logs `files_changed` into the evidence `warnings` and re-saves state with the new revision.
- [ ] **Step 3: Run** `python -m pytest testing/test_prism_skills.py testing/test_merge.py -q` → PASS. Commit `feat: reproducible observation identity and dataset revisions`.

### Task 5: Accurate figure accounting and delivery (S10)

**Files:**
- Modify: `bot_storage.py` (`FigureCounts` dataclass on `TurnFiles`: `requested, rendered, queued, delivered, failed`), `app.py` (`_queue_figures`, `_send_plot_inline_images`, turn delivery in `_handle_message`)
- Test: `testing/test_prism_skills.py`, `testing/test_hardening.py`

**Interfaces:**
- `_queue_figures(result) -> str`: counts `requested = rendered = len(result.png_paths)`; drops any path failing `plotting.valid_png`; applies the turn limit; **recomputes status** (`queued == 0` → `failed`, `0 < queued < requested` → `partial`) and appends truncation/omitted-panel warnings; records `ToolEvidence(queued=…)`.
- `_send_plot_inline_images(context)` wraps each card send in `try/except`, always appends the PNG to `turn.exports` (download card keeps working), increments `delivered` or `failed`; connector acknowledgement uses `_connector_acknowledged` and is worded "submitted", never "viewed".
- `delivery_summary(turn) -> str` e.g. `"2 of 3 figures submitted to Teams; 1 could not be sent (download link still provided)."`, posted after the reply only when counts differ from `queued`.

- [ ] **Step 1: Tests:** `test_limit_truncation_to_zero_is_failed` (turn already holds `MAX_FIGURES` plots; new render of 2 PNGs → text says failed, `queued==0`, evidence failed); `test_partial_truncation_status_partial`; `test_corrupt_png_not_queued`; `test_one_card_send_failure_keeps_other_figures_and_all_downloads` (fake `context.send_activity` raising on the first card; second card sent, both PNGs in `turn.exports`, `FigureCounts(rendered=2, delivered=1, failed=1)`); `test_valid_render_then_delivery_failure_message` (final posted text contains the summary and not "here is the figure"). Run → FAIL.
- [ ] **Step 2: Implement** per interfaces; keep hosted image cards and signed `/plots/` URLs unchanged.
- [ ] **Step 3: Run** `python -m pytest testing/test_prism_skills.py testing/test_hardening.py -q` → PASS. Commit `fix: validate, count and reconcile figure delivery`.

### Task 6: Formal review revisions and confirmation (S9)

**Files:**
- Modify: `bot_analysis_workflow.py` (`WorkflowStore.open`, `confirm`), `app.py` (`_prepare_analysis_review`, `_confirm_analysis_message`)
- Test: `testing/test_group_review.py`

**Interfaces:**
- `WorkflowDraft.inputs: str` = sha256 of canonical `(fingerprints, settings, definitions)`. `WorkflowStore.open(...)` returns the owner's live draft **unchanged** (same `revision`, `offered`, `confirmed`) when `inputs` match; a material change creates a new revision and drops confirmations.
- `WorkflowStore.confirm(...)` returns the draft without error when the decision is already in `confirmed` for that exact revision (idempotent); a different/expired revision still raises `_EXPIRED`; the trusted-delivery check (`offered`) is unchanged.
- Documented guarantee: drafts are in process memory, one per owner, 30 min TTL, 64 owners; they do **not** survive a restart or a second instance. Azure stays at one instance; a restart asks the user to regenerate the review. No persistence is added.

- [ ] **Step 1: Tests:** `test_same_inputs_return_the_existing_revision`; `test_changed_settings_make_new_revision_and_clear_confirmations`; `test_repeat_confirmation_is_idempotent`; `test_stale_revision_rejected`; `test_confirmation_before_delivery_still_rejected`; `test_plain_confirm_with_nothing_pending_message`; `test_ordinary_plot_needs_no_review` (plot tool run with an empty store succeeds).
- [ ] **Step 2: Implement; run** `python -m pytest testing/test_group_review.py testing/test_hardening.py -q` → PASS. Commit `fix: reuse unchanged review proposals and make confirmation idempotent`.

### Task 7: Intent classification and action enforcement (S4)

**Files:**
- Create: `intent.py`, `testing/test_action_enforcement.py`
- Modify: `ai_agent.py` (`process_message`), `devTools/build_zip.py`
- Test: `testing/test_agent_output_claims.py`

**Interfaces:**
- `Intent = Literal["explain","inspect","edit_metadata","inventory","plot_raw","plot_params","fit_table","formal_review","other"]`.
- `classify(user_text, history, client, deployment) -> Intent`: one Responses API call (`reasoning effort low`, JSON schema output with the enum, last 4 history messages as context so "Make this plot" ≠ "What does this plot mean?"); any exception or unknown value returns `"other"` (no enforcement; fallback preserved).
- `REQUIREMENTS: dict[Intent, Callable[[list[Executed]], bool]]` over evidence: `inspect` → a successful `build_data_table`; `edit_metadata` → `edit_data_table` ok/partial with `updated+unchanged>0`; `inventory` → `build_data_table` with `show` in groups/missing, ok; `plot_raw` → `plot_data_table` with `figure_count>0`; `plot_params` → `plot_fit_parameters` with `figure_count>0`; `fit_table` → `build_fit_table` ok; `formal_review` → `review_prism_fits` ok; `explain`/`other` → none. `ToolEvidence.status=="failed"` never counts.
- In `process_message`: `intent = classify(...)` once (injectable as `ai_agent._classify`); when the model returns text without unmet-requirement satisfaction → append correction (`"The user asked you to <action>; call <tool> now using the current selection. Do not ask for details the tools can resolve."`), max `_MAX_CORRECTIONS = 2`. Failed calls: after a failure the correction names the error and the missing prerequisite (e.g. build the table first); per-tool failures capped at 2, then the loop ends with an honest report built from evidence (`_final_report(executed)`), never a claim of success. Wrong tool (e.g. `plot_raw` on a table request) leaves the requirement unmet and gets the same correction. `_MAX_TOOL_ROUNDS` stays 12.
- Unused `tool_choice="auto"` remains; no forced tool choice.

- [ ] **Step 1: Tests (fake client as in `test_agent_output_claims.py`, `_classify` monkeypatched):** `test_promise_without_action_is_continued` ("I'll make the plot" → one correction → tool call → final text; assert tool ran and correction text sent); `test_explain_intent_is_not_forced` (explain + plain answer, zero tool calls, one model call); `test_unsuitable_tool_does_not_satisfy_requirement` (plot_raw requirement, model calls `list_files` only → corrected); `test_recovery_after_failed_tool` (first `plot_data_table` returns failed evidence, model calls `build_data_table` then plot → success, rounds ≤ 12); `test_retry_loop_is_bounded` (tool always fails: ≤ 3 calls, final text states failure); `test_failed_png_mention_does_not_satisfy_plot` (failed text containing `x_1.png`); `test_classifier_failure_falls_back_to_no_enforcement`; `test_what_does_this_plot_mean_vs_make_this_plot` (history containing a plot; two fake classifier outputs wired through real `classify` prompt contents asserting the history snippet is sent).
- [ ] **Step 2: Implement; run** `python -m pytest testing/test_action_enforcement.py testing/test_agent_output_claims.py -q` → PASS. Commit `feat: intent-based completion requirements in the agent loop`.

### Task 8: Align skills, routing, schemas, handlers, readiness (S1–S3)

**Files:**
- Modify: `skills/prism_data_table/SKILL.md`, `skills/prism_plotting/SKILL.md`, `ai_agent.py` (`SYSTEM_PROMPT` routing, `_load_skills`, `skills_ready()`), `app.py` (startup log)
- Create: `skills/prism_data_table/references/metadata_rules.md`, `testing/test_skill_alignment.py`

**Interfaces:**
- `_load_skills() -> tuple[str, list[str]]` reads both `SKILL.md` bodies **and** every `references/*.md` file under each skill, appended in fixed order; returns `(text, missing)`. A missing resource logs a warning and the prompt is built without it (today a missing SKILL.md crashes import; fallback preserved by not raising). `skills_ready() -> list[str]` returns the missing paths; `app.py` logs them at startup.
- `SKILL.md` data-table content (concise): request→tool table; reuse of saved selection and rules; "no dataset yet → `build_data_table` with the user's current files (from the files note) in the same turn"; field list (native + `derived_*` incl. `derived_assay_system`); single combined preview; `show="groups"`/`"missing"` complete CSV inventories; readable corrections via `edit_data_table where={labels,filename,title_contains}`; report matched/updated/unchanged/unresolved and counts across *all* datasets, not preview rows; identity (`revision`, `rules_version`, file replacement rebuilds); scientific decisions that justify asking (unmapped readout/cell population, ambiguous donor lists, competing assay interpretations). Long rules (title spellings, bispecific parsing, donor/date/cell-context rules) move to `references/metadata_rules.md`.
- `SKILL.md` plotting content: execute in the current turn; prerequisite preparation; metadata corrections before render; routing table raw+fits→`plot_data_table`, fit-parameter chart→`plot_fit_parameters`, fit table→`build_fit_table`; no review for colour/panel; aggregation and exclusions → `review_prism_fits`; stable styles (now true, Task 2); partial overlay and unsupported-fit wording; figure limit and omitted-panel disclosure; figure claims require validated artifacts; rendered/queued/delivered are separate (Task 5 summary); final answer mirrors the returned evidence; individual observations ≠ saved fit parameters ≠ pooled statistics ≠ model predictions.

- [ ] **Step 1: Tests in `test_skill_alignment.py`:** `test_every_exposed_tool_has_a_handler` (names in `ai_agent.TOOLS` ⊆ `TOOL_REGISTRY`, and the reverse minus a short documented allow-list); `test_required_handler_args_are_in_schema` (via `inspect.signature`: every parameter without default is in `properties` and `required`; every schema `required` exists on the handler; handlers wrapped by `_serialize_plot`/lambdas are unwrapped with `inspect.unwrap`/explicit map); `test_skill_tool_references_exist` (backticked identifiers matching `[a-z_]+` in both SKILL.md that look like tool names — in a `KNOWN_TOOL_WORDS` pattern `(build|edit|plot|review|render|inventory|query|export|list)_\w+` — are in `TOOLS`); `test_system_prompt_routes_every_skill_tool`; `test_resources_are_loaded_into_prompt` (a sentinel heading from `metadata_rules.md` is in `SYSTEM_PROMPT`); `test_missing_resource_is_reported_not_fatal` (monkeypatched path → `skills_ready()` lists it, `_load_skills` does not raise); `test_deployment_zip_includes_skills_resources_and_new_modules` (build zip in tmp; assert `skills/**/SKILL.md`, `references/*.md`, `rules.json`, `tool_evidence.py`, `intent.py`).
- [ ] **Step 2: Run → FAIL; implement; run** `python -m pytest testing/test_skill_alignment.py testing/test_hardening.py -q` → PASS. Extend `build_zip.py` globs to include `.md` under `references/` (already `.md` suffix) and add the modules.
- [ ] **Step 3: Commit** `feat: runtime skills, routing and resources aligned with tools`.

### Task 9: Conversational acceptance and full regression (S11–S12)

**Files:**
- Create: `testing/test_conversation_acceptance.py` (deterministic, scripted fake model driving the real `process_message`, real handlers, synthetic fixtures from `test_prism_skills.py`), `devTools/playground_replay/acceptance_prompts.txt` (the 11 prompts verbatim), `docs/ACCEPTANCE_RESULTS.md`
- Modify: none in app code unless a failure exposes a root cause (then add a regression test first, per systematic-debugging).

- [ ] **Step 1: Deterministic acceptance** — one test per prompt in order, each asserting the **execution trace** (tool names and args in `tools_run`), **evidence** (`status`, `observations`, `figure_count`), **state** (saved rules file, style file, `revision`), and **artifacts** (CSV exists with all rows; PNG passes `valid_png`): files listing → combine → "use dataset labels as molecule names" (`edit_data_table value="label"`) → groups + missing CSVs with counts over all datasets → plot colored by molecule → overlay fits (curves>0 in evidence) → "CompanyX colours" (no-op defaults, no review) → "only CD4" (filter, molecule colours unchanged) → IC50 by molecule (`plot_fit_parameters`) → fit table CSV → "back to the original selection": state restored via `build_data_table` with the first selection, new revision equals the first revision.
- [ ] **Step 2: Live-model run** with `devTools/playground_replay` using the same prompts against the synthetic fixtures and the Azure deployment (`gpt-5.6-sol`); record per-turn trace and outputs in `docs/ACCEPTANCE_RESULTS.md`. Label sections **Fixture (deterministic)**, **Synthetic files + live Azure model**, **Not validated: real Prism files in Teams**; copy example PNGs into `docs/acceptance_figures/`. If the Azure model or `.env` is unavailable, record "blocked" rather than skipping silently.
- [ ] **Step 3: Full suite** `python -m pytest -q` from `prism_parser-main` using the documented environment (`python -m pip install -e ".[bot,test]"` if imports fail). Record pass/fail/skipped counts, with each skip's reason (e.g. missing local Prism fixtures). Fix regressions at root cause.
- [ ] **Step 4: Commit** `test: conversational acceptance and recorded results`.

### Task 10: Documentation, memory and graph (S12)

**Files:**
- Modify: `memories/repo/bot-tools.md` (intent→skill→tool mapping, evidence contract), `memories/repo/hardening.md` (review persistence guarantees, delivery counts), `memories/repo/playground-fixes.md` (root causes and fixes), `memories/repo/operations.md` (deployment requirements: new modules, single instance, in-memory reviews), `README.md`/`docs/FILE_GUIDE.md` (new files), private memory `prism-azure-redeploy.md` (reference new modules in the pre-release import check)
- [ ] **Step 1:** Write the final **intent → skill → tool mapping** table in `bot-tools.md` and link it from `memories/repo/README.md`; record each verified root cause with its test name.
- [ ] **Step 2:** `graphify update .` from the Git root; run `graphify query "intent completion requirement evidence"` and confirm the new nodes are reachable.
- [ ] **Step 3:** Secret scan of staged diff; commit `docs: record action enforcement, identity and delivery guarantees`; push `JN_Final` only if the user asks.

---

## Self-Review

- **Spec coverage:** S1/S2 → Task 8; S3 → Task 8 (+ Task 1 handler evidence); S4 → Task 7; S5 → Task 1; S6 → Task 2; S7 → Task 3; S8 → Task 4; S9 → Task 6; S10 → Task 5; S11 → tests inside Tasks 1–8 (listed items: unexecuted action, unsuitable tool, recovery, failed `.png`, delivery failure, limit-to-zero, colour stability, >preview assignment → add to Task 9 `test_inventory_counts_cover_datasets_beyond_preview` using 70 datasets, metadata persistence after restart → Task 4 `test_rules_survive_restart`, donors, dates, assay vs cell, identity, replacement, review confirmations, deployment inclusion); S12 → Task 9; Deliverables 1–7 → Tasks 8–10 and the final report.
- **Open decision (stated):** review drafts stay in memory (single App Service instance, B1, no slots). If the user needs restart survival, add a JSON-file store beside the uploads as a follow-up.
- **Known risks:** the intent classifier adds one model call per turn (latency and cost; `explain`/`other` pay nothing further) and depends on the Azure deployment; it falls back to unenforced behaviour on failure. Splitting `derived_assay_system` changes CSV columns for existing users. `observation_id` values change once on the first rebuild after deployment.
- **Type consistency:** `ToolEvidence`, `FigureCounts`, `styles[color_by]["order"]`, `table.attrs["revision"]`, `figure_count(evidence)` are defined in Tasks 1, 2, 4, 5 and consumed unchanged in Tasks 7 and 9.
