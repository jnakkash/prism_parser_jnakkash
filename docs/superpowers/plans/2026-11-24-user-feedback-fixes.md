# User Feedback Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the 12 turns that did not pass the 2026-11-24 user feedback replay, the card Customize failure and the figure labelling faults found in the audit, and close the two open PRD items, so that all 37 prompts pass.

**Architecture:** The parser and the merge are correct (audit below) and stay unchanged. The faults are in the bot layer: the figure source check, the table's file selection, missing tools for things the tester asks for (the repo's summary table, an outlier rule, a saved-against-calculated comparison), series styling in the skill plots, and the agent's tool routing. Each fix is a small change in the module that owns the fault, with a test that fails first.

**Tech Stack:** Python 3.13, pandas, Matplotlib/Seaborn (no Plotly), pytest, Microsoft 365 Agents SDK, the replay rig in `prism_parser-main/devTools/playground_replay/`.

**Spec:**
- `prism_parser-main/docs/USER_FEEDBACK_PROMPTS.md` (the 37 prompts and pass rules).
- `prism_parser-main/docs/ACCEPTANCE_RESULTS.md`, section "Playground replay, 2026-11-24: user feedback prompts" (scores and evidence).
- `prism_parser-main/docs/PRD_Prism_Parser_No_Plotly.md` (Task 11 copies the user's PRD of 2026-11-22 there).
- Upstream library: `https://github.com/dualitastx/prism_parser` at `4b32861` (2026-11-11).

## Audit results this plan relies on (lead, 2026-11-24)

| Check | Method | Result |
|---|---|---|
| Parsing against upstream | Parsed the 14 files in the main checkout's `prism_parser-main/testing/` with upstream `4b32861` and with this branch; compared table keys, shapes, cell counts, value sums, X sums, column labels, fit counts and every numeric column of `summarize_all_analyses()` | Identical for all 14 files |
| Parsing against the raw archive | Read each sheet's `data/tables/<uid>/*.csv` from the ZIP and compared numeric cell count and sum with the parsed table plus its X index | Exact for all dose-response tables. The two STUDY-Y survival tables differ only by the row-title column, which the parser correctly moves to the index |
| Merge | `data_table.build` per file: valid rows against parsed numeric cells | Equal for all 14 files (for example 2,183 = 2,183 for OPJ); no valid row has a null X |
| Upstream functions in the bot | grep of `app.py`, `bot_*.py`, `skills/` | `summarize_files`, `curve_lookup`, `PrismPlotter.plot_raw/plot_fitted/plot_aggregated` are used. `summary_by_molecule` is reachable only inside the confirmed review workflow. `features_by_molecule` and `style_summary_table` are not reachable from any tool |
| Plotly | grep | Removed. Only "Plotly is not supported" notes remain |
| PRD | grep of code, CLI and tests | Safe extraction, typed errors with exit codes 3/4/5, intake report, long format, wide CSV index, static PNG/SVG/PDF export are present. Missing: the run manifest (FR-035) and a requirement-to-test map |

Root causes found (each confirmed in code or by reproduction):

| # | Symptom (replay turn) | Root cause |
|---|---|---|
| R1 | Customize refused: "The source file changed or was removed" | `figure_store._roots()` returns only `UPLOAD_ROOT` and `ARTIFACT_ROOT`. A source in `app.PRISM_FILES_DIR` is stored by bare name and never found again by `sources_unchanged` |
| R2 | `AssertionError('source observation identity is not unique')` (33) | The two STUDY-Y files are byte-identical (same sha256). `data_table.build` builds `observation_id` from the file's sha256, not its name, so both files give the same ids |
| R3 | "all the files" covers only the last selection; OP1/OP2 matched 0 datasets (6, 7, 10, 26) | `tool_build_data_table` keeps `state["files"]` from the last call when `filenames` is empty, and `tool_edit_data_table` matches rules only against that selection |
| R4 | CompanyX summary is a generic matrix (26) | No tool calls `summary_by_molecule` / `style_summary_table` outside the review workflow |
| R5 | Replicate before x and y (3) | `data_table.NATIVE` fixes the order `..., "Replicate", "x", "y", "status"` |
| R6 | "Exclude outliers" becomes a confirmation step (25) | No outlier rule exists; the agent falls back to `review_prism_fits` |
| R7 | Saved against calculated IC90 typed by the model (30) | `ecx_table` has no column for a saved ECF fit of the same dataset |
| R8 | Two molecules share colour and marker in one panel (24: ANB and Tofacitinib) | `plotting.color_map` styles a category by its index in the session-wide registry: colour `i % 6`, marker `(i + i // 6) % 6`. Indexes 6 or more apart repeat a colour, and the two blues collide with the same marker from index 11 |
| R9 | Y axis says "Response" for a %Ki67+ table (18) | `plotting.py:298` hard-codes `ax.set_ylabel("Response")` |
| R10 | Stimulation invented from "project convention"; 4 figures for one request; chat restyle makes a new card (10, 34, 37) | Agent instructions in `ai_agent.py` do not forbid values absent from the files, do not prefer `plot_data_table` over legacy `plot_raw`, and no tool restyles the last figure in place |

## Global Constraints

- Work in the worktree, branch `feat/teams-figure-design-system-p0`. Never push, open a PR, merge or deploy without an explicit go-ahead. Explicit `git add <files>` only. Never bare `git stash`.
- Never refit, relabel or infer experimental identity silently (PRD product principle). Saved fits are authoritative; every derived value is labelled derived.
- Figures: Matplotlib/Seaborn only. No Plotly.
- Tables are text plus CSV; an image only when the user asks. Figure downloads only on the figure card.
- Prism files for tests that need real data: main checkout `prism_parser-main/testing/` (untracked; never copied or committed). Tests that need them use `pytest.mark.skipif` when the folder has no `.prism` file, and every such check also has a synthetic-fixture test (`testing/fixtures.py`) that always runs.
- Never commit or print secrets; `.env` is loaded with `load_dotenv` from the main checkout. Never log tokens, signed URLs or file contents.
- Full suite from `prism_parser-main`: `python -m pytest`. Baseline before this plan: 490 passed, 7 skipped.
- Any task that changes a reported number (Tasks 6 and 7) gets `scientific-validator` after implementation.
- Replay ports: bot 3990, Playground 56250; never 56150. Every replay ends with `/export-chat`, saved to `user_testing_logs/`.

## Review Focus

- **A byte-identical file under two names.** Expected: both names stay visible in the table and the reply says they are identical copies; nothing crashes and no measurement is counted twice in a plot without a note.
- **A source file that really changed after a figure was drawn.** Expected: Customize is still refused for that figure (the R1 fix must not weaken the check).
- **More than 36 categories in one panel.** Expected: the figure says colours repeat, or splits; it never shows two series that look the same without saying so.
- **Outlier rule on fewer than 4 fits in a category.** Expected: nothing is dropped and the reply says the rule needs at least 4 fits.
- **A dataset with a saved IC50 fit but no saved ECF fit.** Expected: the saved column is blank with a reason, never copied from the calculated value.

---

### Task 1: Customize works for figures drawn from server-side Prism files

Agent: `sonnet-engineer`. Review: `sonnet-reviewer`.

**Files:**
- Modify: `prism_parser-main/figure_store.py` (`_roots`, lines 107-108)
- Test: `prism_parser-main/testing/test_figure_store.py`

**Interfaces:**
- Produces: `figure_store._roots() -> tuple[Path, ...]` returning `(DefaultConfig.UPLOAD_ROOT, DefaultConfig.ARTIFACT_ROOT, <prism files dir>)`. The Prism files directory is read at call time from the `app` module when it is loaded (`sys.modules.get("app")`, attribute `PRISM_FILES_DIR`), so the replay rig's override is honoured and `figure_store` does not import `app`.

- [ ] **Step 1: Write the failing tests**

```python
def test_source_in_the_prism_files_dir_is_found_again(tmp_path, monkeypatch):
    folder = tmp_path / "testing"; folder.mkdir()
    source = folder / "a.prism"; source.write_bytes(b"one")
    monkeypatch.setattr(figure_store, "_roots", lambda: (tmp_path / "up", tmp_path / "art", folder))
    record = _record(sources=figure_store.source_records([source]))   # helper already in this test file
    assert record.sources[0]["path"] == "a.prism"
    assert figure_store.sources_unchanged(record) is True

def test_changed_source_in_the_prism_files_dir_is_still_refused(tmp_path, monkeypatch):
    folder = tmp_path / "testing"; folder.mkdir()
    source = folder / "a.prism"; source.write_bytes(b"one")
    monkeypatch.setattr(figure_store, "_roots", lambda: (tmp_path / "up", tmp_path / "art", folder))
    record = _record(sources=figure_store.source_records([source]))
    source.write_bytes(b"two")
    assert figure_store.sources_unchanged(record) is False

def test_roots_include_the_apps_prism_files_dir(monkeypatch, tmp_path):
    import app
    monkeypatch.setattr(app, "PRISM_FILES_DIR", tmp_path)
    assert tmp_path in figure_store._roots()
```

- [ ] **Step 2:** Run `python -m pytest -o addopts= -q testing/test_figure_store.py -k "prism_files_dir"`. Expected: the third test FAILS (`tmp_path` not in roots).
- [ ] **Step 3:** Implement `_roots()` as described in Interfaces.
- [ ] **Step 4:** Run `python -m pytest -o addopts= -q testing/test_figure_store.py testing/test_figure_actions.py`. Expected: all pass.
- [ ] **Step 5: Commit** `fix: figures from server-side Prism files can be customized`.

### Task 2: Identical copies of a file do not crash the table

Agent: `sonnet-engineer`. Review: `sonnet-reviewer`.

**Files:**
- Modify: `prism_parser-main/skills/prism_data_table/data_table.py` (`build`, lines 243-275; `summary`)
- Test: `prism_parser-main/testing/test_prism_skills.py`

**Interfaces:**
- Produces: `build(documents, user_rules=(), fingerprints=None)` unchanged in signature. `observation_id` hashes `sha256|filename|sheet|col_uid|replicate|ordinal` (filename added). `table.attrs["identical_files"]: list[list[str]]` lists groups of filenames with the same sha256 (empty when none). `summary()` adds one line when the list is not empty: `` `<a>` and `<b>` are identical copies (same content). ``

- [ ] **Step 1: Write the failing test**

```python
def test_identical_copies_build_one_table_and_are_named(two_identical_docs):   # same PrismDoc under names "a.prism", "a 5.prism", same fingerprint
    documents, prints = two_identical_docs
    table = data_table.build(documents, fingerprints=prints)
    assert table["observation_id"].is_unique
    assert set(table["filename"]) == {"a.prism", "a 5.prism"}
    assert table.attrs["identical_files"] == [["a 5.prism", "a.prism"]]
    assert "identical copies" in data_table.summary(table)
```

Build the fixture from `testing/fixtures.py` (one synthetic XY document, used twice with `{"sha256": "x", "size": 1}` for both names).

- [ ] **Step 2:** Run `python -m pytest -o addopts= -q testing/test_prism_skills.py -k identical_copies`. Expected: FAIL with `AssertionError: source observation identity is not unique`.
- [ ] **Step 3:** Implement. Bump `PARSER_VERSION` to `"2"` (observation ids change).
- [ ] **Step 4:** Run `python -m pytest -o addopts= -q testing/test_prism_skills.py testing/test_merge.py testing/test_long_format.py`. Expected: all pass. Update any test that pins an `obs-` id.
- [ ] **Step 5: Commit** `fix: identical copies of a Prism file build one table and are reported`.

### Task 3: "All files" means all files, and rules apply to every available file

Agent: `sonnet-engineer`. Review: `sonnet-reviewer`.

**Files:**
- Modify: `prism_parser-main/app.py` (`tool_build_data_table` near line 2920, `tool_edit_data_table` near line 2955)
- Modify: `prism_parser-main/ai_agent.py` (schemas and instructions for both tools)
- Test: `prism_parser-main/testing/test_library_bot_integration.py`

**Interfaces:**
- Produces: `tool_build_data_table(filenames=None, show="preview")` accepts `filenames="all"` (or `["all"]`): the selection becomes every available `.prism` file (uploads first, then `PRISM_FILES_DIR`). The reply's first line always states the selection: `Table covers N of M available files: <names>` and, when `N < M`, `Say "all files" to include the other K.`
- Produces: `tool_edit_data_table(...)` evaluates the rule against every available file, not only the selection. Its report becomes `Matched A datasets in the current table and B in other available files (not in the table: <names>).` The saved rule is unchanged in form.
- Agent instruction (exact text added to the data-table section of the system prompt): `When the user says "all files", "everything" or names no file for a grouping request, call build_data_table with filenames="all". Never answer a request about all files from a table that covers fewer files.`

- [ ] **Step 1: Write the failing tests**

```python
def test_all_selects_every_available_file(bot_with_three_files):
    reply = app.tool_build_data_table(filenames="all")
    assert "Table covers 3 of 3 available files" in reply

def test_reply_states_a_partial_selection(bot_with_three_files):
    reply = app.tool_build_data_table(filenames=["a.prism"])
    assert "Table covers 1 of 3 available files" in reply and 'Say "all files"' in reply

def test_rule_reports_matches_outside_the_table(bot_with_three_files):
    app.tool_build_data_table(filenames=["a.prism"])            # titles in b.prism contain "OP1"
    reply = app.tool_edit_data_table(field="operator", value="OP1", where={"title_contains": "OP1"})
    assert "Matched 0 datasets in the current table and" in reply and "b.prism" in reply
```

Use the existing bot fixture pattern of this test file with three synthetic files from `testing/fixtures.py`.

- [ ] **Step 2:** Run with `-k "all_selects or partial_selection or outside_the_table"`. Expected: 3 FAIL.
- [ ] **Step 3:** Implement the two tools; add `"all"` to the `filenames` schema description and the instruction text above in `ai_agent.py`.
- [ ] **Step 4:** Run `python -m pytest -o addopts= -q testing/test_library_bot_integration.py testing/test_prism_skills.py testing/test_skill_alignment.py`. Expected: all pass.
- [ ] **Step 5: Commit** `fix: the data table can cover all files and says which files it covers`.

### Task 4: The repo's CompanyX summary table is a bot tool

Agent: `sonnet-engineer`. Review: `sonnet-reviewer`.

**Files:**
- Modify: `prism_parser-main/skills/prism_data_table/data_table.py` (new `molecule_summary`)
- Modify: `prism_parser-main/app.py` (`tool_build_fit_table`: new layout), `prism_parser-main/ai_agent.py` (schema, instruction)
- Test: `prism_parser-main/testing/test_fit_parameters.py`

**Interfaces:**
- Consumes: `prism_extractor.tables.summary_by_molecule(summary, parameters, molecule_column=..., ...)` and `features_by_molecule` (upstream functions, unchanged). Read their signatures in `prism_extractor/tables.py:38-125` before writing the adapter.
- Produces: `data_table.molecule_summary(fits: pd.DataFrame, parameters: list[str] = ["IC50", "HillSlope", "Top", "Bottom"], digits: int = 3) -> pd.DataFrame`: one row per `derived_molecule`, columns from `summary_by_molecule` (estimate and SE per parameter, per readout/table). Values in the frame keep full precision; `digits` applies only to the chat preview.
- Produces: `tool_build_fit_table(..., layout="summary")` (existing layouts `long`, `matrix` unchanged). CSV name `prism_molecule_summary.csv`. The reply names the function: `Built with prism_extractor.summary_by_molecule.`
- Agent instruction (exact text): `For "summary table", "CompanyX summary", "tabular summary" or "table for a report", call build_fit_table with layout="summary". It must cover every file the user named.`

- [ ] **Step 1: Write the failing tests**

```python
def test_molecule_summary_matches_the_library_function(fit_rows):      # existing fixture of this file
    frame = data_table.molecule_summary(fit_rows, parameters=["IC50"])
    assert list(frame.index) == sorted(set(fit_rows["derived_molecule"]))
    row = fit_rows[fit_rows["derived_molecule"] == frame.index[0]].iloc[0]
    assert row["IC50"] in frame.loc[frame.index[0]].to_numpy()          # full precision, untouched

def test_summary_layout_writes_the_summary_csv_for_all_named_files(bot_with_two_fit_files):
    reply = app.tool_build_fit_table(parameter="IC50", layout="summary",
                                     filters={"filename": ["a.prism", "b.prism"]})
    assert "prism_molecule_summary.csv" in reply and "summary_by_molecule" in reply
    assert "a.prism" in reply and "b.prism" in reply
```

- [ ] **Step 2:** Run with `-k "molecule_summary or summary_layout"`. Expected: FAIL (`molecule_summary` not defined; unknown layout).
- [ ] **Step 3:** Implement. Reuse `data_table.sig` for the preview rounding.
- [ ] **Step 4:** Run `python -m pytest -o addopts= -q testing/test_fit_parameters.py testing/test_library_tables.py testing/test_skill_alignment.py`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: CompanyX molecule summary table from the library's summary_by_molecule`.

### Task 5: Native columns in the order the tester asked for

Agent: `haiku-implementer`. Review: `sonnet-reviewer`.

**Files:**
- Modify: `prism_parser-main/skills/prism_data_table/data_table.py:18-19`
- Test: `prism_parser-main/testing/test_prism_skills.py`

- [ ] **Step 1: Write the failing test**

```python
def test_native_columns_put_x_and_y_before_replicate():
    assert data_table.NATIVE == ["observation_id", "filename", "sheet_id", "table_title", "dataset_id", "Dataset",
                                 "col_uid", "x", "y", "Replicate", "status"]
```

- [ ] **Step 2:** Run with `-k native_columns`. Expected: FAIL.
- [ ] **Step 3:** Change `NATIVE` to that list.
- [ ] **Step 4:** Run `python -m pytest -o addopts= -q testing/test_prism_skills.py testing/test_chat_export.py testing/test_library_bot_integration.py`. Expected: all pass; fix tests that pin the old order.
- [ ] **Step 5: Commit** `fix: long table lists x and y before replicate`.

### Task 6: An outlier rule the user can ask for

Agent: `sonnet-engineer`. Review: `sonnet-reviewer`, then `scientific-validator`.

**Files:**
- Modify: `prism_parser-main/skills/prism_data_table/data_table.py` (`select_fits`, near line 499)
- Modify: `prism_parser-main/app.py` (`tool_plot_fit_parameters`, `tool_build_fit_table`, `tool_render_table_image`), `prism_parser-main/ai_agent.py`
- Test: `prism_parser-main/testing/test_fit_parameters.py`

**Interfaces:**
- Produces: `select_fits(fits, parameter="IC50", filters=None, max_relative_se=None, outliers=None, group="derived_molecule")`. `outliers` is `None` or `"iqr"`. Rule (stated verbatim in every reply that uses it): `A fit is an outlier when its log10 estimate lies more than x.xx x IQR outside the quartiles of its group (same molecule, same panel). Groups with fewer than 4 fits are not tested.` Applied after the SE filter, on positive finite estimates only. The returned frame's `attrs["hidden"]` gains `{"reason": "outlier (x.xx x IQR on log10)", "rows": [...]}` with file, table, dataset, estimate and the group's bounds.
- Produces: the three tools take `outliers: str | None = None` and pass it on. When rows were dropped, the reply lists each dropped fit (file, table, dataset, estimate) up to 20, then `the rest are in the CSV`. No confirmation step.
- Agent instruction (exact text): `"Exclude outliers" means outliers="iqr" on the same plot or table. Do not start a review and do not ask for confirmation; state the rule and list the dropped fits.`

- [ ] **Step 1: Write the failing tests**

```python
def test_iqr_rule_drops_only_the_far_point_and_names_it():
    fits = _fits(molecule="M1", estimates=[1.0, 1.1, 0.9, 1.05, 1000.0])       # helper builds one fit row per estimate
    kept = data_table.select_fits(fits, parameter="IC50", outliers="iqr")
    assert sorted(kept["IC50"]) == [x.xx, x.xx, x.xx, x.xx]
    hidden = [h for h in kept.attrs["hidden"] if h["reason"].startswith("outlier")][0]
    assert [r["estimate"] for r in hidden["rows"]] == [1000.0]

def test_iqr_rule_leaves_small_groups_alone():
    fits = _fits(molecule="M1", estimates=[1.0, 1.1, 1000.0])
    assert len(data_table.select_fits(fits, parameter="IC50", outliers="iqr")) == 3

def test_iqr_rule_works_per_molecule():
    fits = pd.concat([_fits("M1", [1, 1.1, 0.9, 1.05]), _fits("M2", [100, 110, 90, 105])])
    assert len(data_table.select_fits(fits, parameter="IC50", outliers="iqr")) == 8
```

- [ ] **Step 2:** Run with `-k iqr_rule`. Expected: 3 FAIL (`unexpected keyword argument 'outliers'`).
- [ ] **Step 3:** Implement with `numpy.percentile(log10(values), [25, 75])`.
- [ ] **Step 4:** Run `python -m pytest -o addopts= -q testing/test_fit_parameters.py testing/test_plot_table.py testing/test_table_image.py testing/test_skill_alignment.py`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: optional 1.5 x IQR outlier rule for fit plots and tables, with the dropped fits listed`.

### Task 7: Saved ECF fits beside calculated ICx

Agent: `sonnet-engineer`. Review: `sonnet-reviewer`, then `scientific-validator`.

**Files:**
- Modify: `prism_parser-main/skills/prism_data_table/data_table.py` (`ecx_table`, near line 422; `ecx_preview`)
- Modify: `prism_parser-main/ai_agent.py` (instruction)
- Test: `prism_parser-main/testing/test_ecx_table.py`

**Interfaces:**
- Produces: `ecx_table(table, documents, levels, kind="IC")` adds three columns: `saved_x` (the saved `ECF` estimate of another fit of the same file, input table and dataset whose saved `F` equals the level for `kind="EC"`, or `100 - level` for `kind="IC"`; blank when there is none), `saved_fit` (that analysis' title), `saved_note` (`no saved ECF fit for this level` or blank). `x` stays the calculated value and gets no new meaning. A new column `x_source` holds `calculated from the saved IC50 fit`.
- The first implementation step is to read one real file (main checkout `testing/File_E.prism`, analyses titled `... - IC90`) and record in the task report which parameter names and `F` values the saved fits carry. If `F` there is the fraction for IC (90, not 10), use the convention the file shows and write it in the docstring. `scientific-validator` checks this convention.
- Agent instruction (exact text): `To compare saved and calculated ICx, call build_ecx_table and read saved_x beside x. Never type a comparison table yourself and never say the two values are the same quantity; say which is saved and which is calculated.`

- [ ] **Step 1: Write the failing tests** (synthetic document from `testing/fixtures.py` with one dataset fitted twice: a 4PL IC50 fit, and an ECF fit with `F` for the 90% level and `ECF = x.xx`)

```python
def test_saved_ecf_sits_beside_the_calculated_value(doc_with_ic50_and_ecf_fit):
    frame = data_table.ecx_table(*doc_with_ic50_and_ecf_fit, levels=[90], kind="IC")
    row = frame[frame["x"].notna()].iloc[0]
    assert row["saved_x"] == x.xx and row["x_source"] == "calculated from the saved IC50 fit"
    assert row["saved_fit"].endswith("IC90")

def test_no_saved_fit_leaves_the_saved_column_blank_with_a_reason(doc_with_ic50_and_ecf_fit):
    frame = data_table.ecx_table(*doc_with_ic50_and_ecf_fit, levels=[10], kind="IC")
    row = frame[frame["x"].notna()].iloc[0]
    assert pd.isna(row["saved_x"]) and row["saved_note"] == "no saved ECF fit for this level"
```

- [ ] **Step 2:** Run with `-k "saved_ecf or no_saved_fit"`. Expected: FAIL (`KeyError: 'saved_x'`).
- [ ] **Step 3:** Implement; show `saved_x` in `ecx_preview` when any row has one.
- [ ] **Step 4:** Run `python -m pytest -o addopts= -q testing/test_ecx_table.py testing/test_saved_curves.py`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: ECx table shows saved ECF fits beside calculated values`.

### Task 8: Series look different, and the Y axis names the readout

Agent: `sonnet-engineer`. Review: `sonnet-reviewer`.

**Files:**
- Modify: `prism_parser-main/skills/prism_plotting/plotting.py` (`color_map` lines 55-73; `plot` line 298; `plot_columns`)
- Test: `prism_parser-main/testing/test_plot_theme_skills.py`

**Interfaces:**
- Produces: `color_map(values, colors=None, registry=None)` keeps its signature and return type. New rule: the categories visible in this call are ranked by their registry index (so order is stable across figures), and the style is taken from the rank, not the raw index: colour `rank % 6`, marker `(rank + rank // 6) % 6`. This gives 36 distinct (colour, marker) pairs per figure. The two near-blue colours and yellow/orange must also not share a marker for ranks below 36: add the test first, then adjust the marker offset until it passes.
- Produces: a figure with more than 36 categories gets the caption sentence `Colours and markers repeat after 36 series.`
- Produces: `plot(...)` Y label: when every table in a panel has the same `derived_marker_or_readout`, the label is the table title with dataset-independent tokens kept (for example `CD4 %Ki67+`) when the figure has one panel, or the readout value (for example `Ki67`) when panels differ only by other fields; otherwise `Response`. A user `ylabel` always wins.

- [ ] **Step 1: Write the failing tests**

```python
def test_visible_series_never_share_colour_and_marker_whatever_the_registry():
    registry = {f"old{i}": i for i in range(40)}                 # a long session
    values = ["old0", "old11", "old36", "ANB", "Tofacitinib"]
    styles = plotting.color_map(values, registry=registry)
    pairs = [(c, m) for c, m, _ in styles.values()]
    assert len(set(pairs)) == len(pairs)

def test_near_colours_differ_by_marker_for_36_series():
    styles = plotting.color_map([f"s{i}" for i in range(36)])
    near = [{plotting.DUALITAS[a], plotting.DUALITAS[b]} for a, b in plotting.NEAR_COLOURS]   # new constant: index pairs
    for (c1, m1, _), (c2, m2, _) in itertools.combinations(styles.values(), 2):
        assert not ({c1, c2} in near and m1 == m2)

def test_y_axis_names_the_readout(one_table_ki67):               # fixture: one table "CD4 %Ki67+ OP1", readout Ki67
    figure = _draw(one_table_ki67)                                # helper of this test file
    assert figure.axes[0].get_ylabel() != "Response"
    assert "Ki67" in figure.axes[0].get_ylabel()
```

- [ ] **Step 2:** Run with `-k "never_share or near_colours or names_the_readout"`. Expected: 3 FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `python -m pytest -o addopts= -q testing/test_plot_theme_skills.py testing/test_plot_data_regression.py testing/test_figure_exports.py`. Expected: all pass. Plot-data baselines must not change (styles are presentation); if a snapshot of colours changes, regenerate only that snapshot and say so in the report.
- [ ] **Step 5:** Regenerate the acceptance gallery (`docs/plot_design/`), look at each PNG, commit `fix: series in one figure never share colour and marker; Y axis names the readout`.

### Task 9: Agent routing: nothing invented, one figure per request, restyle in place

Agent: `sonnet-engineer`. Review: `opus-architect-reviewer` (shared contract: card update path).

**Files:**
- Modify: `prism_parser-main/ai_agent.py` (system prompt; one new tool schema)
- Modify: `prism_parser-main/app.py` (new `tool_restyle_figure`; `tool_inventory_files` output)
- Modify: `prism_parser-main/figure_actions.py` (expose the redraw used by Customize)
- Test: `prism_parser-main/testing/test_figure_actions.py`, `prism_parser-main/testing/test_agent_output_claims.py`, `prism_parser-main/testing/test_library_bot_integration.py`

**Interfaces:**
- Produces: `figure_actions.restyle(figure_id: str, presentation: dict) -> FigureRecord` (synchronous core of `_redraw`: validates with `app._presentation`, checks `figure_store.sources_unchanged`, renders the new revision, saves the record). `_redraw` calls it.
- Produces: `tool_restyle_figure(title=None, subtitle=None, caption=None, xlabel=None, ylabel=None, legend=None, xscale=None, yscale=None, font_scale=None) -> str`: restyles the turn owner's most recent figure through `figure_actions.restyle`, then updates that figure's existing card message with `updateActivity` (the same call Customize uses). The reply is `Updated the figure in place (revision N).` When the update call is not available (no stored message id), it sends a new card and says `Sent as a new card because the earlier card could not be updated.`
- Produces: `tool_inventory_files` adds per file `N distinct dataset labels` and one line per analysis type that is not parsed: `Not read: <type> (<count>)`.
- Agent instructions (exact text):
  - `Fill a field only from text that is in the files (file name, table title, dataset label) or that the user typed. If neither holds the value, leave it blank and say so. Never use a project convention or general knowledge as a value.`
  - `One request, one figure set: call one plotting tool once. Use plot_data_table for raw data and curves. Use plot_raw, plot_fitted and plot_summary only when the user names them.`
  - `To change the title, labels, legend, scale or font of the figure just shown, call restyle_figure. Do not redraw it with the plotting tool.`
  - `A vignette is one figure per method: plot_data_table with curves, plot_fit_parameters as jitter and as bar, build_fit_table as text, render_table_image for the molecule matrix. Say that the aggregate view needs confirmed group members; do not skip it silently.`

- [ ] **Step 1: Write the failing tests**

```python
def test_restyle_keeps_the_data_and_adds_a_revision(stored_figure):          # fixture pattern of test_figure_actions.py
    before = (stored_figure.folder / stored_figure.files["data"]).read_bytes()
    record = figure_actions.restyle(stored_figure.figure_id, {"title": "cellJ CD45 KO vs Parental", "legend": "below"})
    assert record.revision == 1
    assert (record.folder / record.revisions[1].files["data"]).read_bytes() == before

def test_restyle_tool_updates_the_same_card(bot_turn_with_figure):
    reply = app.tool_restyle_figure(title="New title")
    assert reply.startswith("Updated the figure in place")
    assert bot_turn_with_figure.updated_message_ids == [bot_turn_with_figure.card_message_id]
    assert bot_turn_with_figure.new_cards == 0

def test_inventory_counts_distinct_labels_and_unread_analyses(bot_with_cpi_like_file):   # 3 tables x 12 labels, 3 transform analyses
    reply = app.tool_inventory_files(filenames=["cpi.prism"])
    assert "12 distinct dataset labels" in reply and "Not read:" in reply

def test_prompt_carries_the_four_routing_rules():
    prompt = ai_agent.SYSTEM_PROMPT                                           # use the module's actual prompt constant
    for phrase in ("Never use a project convention", "One request, one figure set", "call restyle_figure", "A vignette is one figure per method"):
        assert phrase in prompt
```

- [ ] **Step 2:** Run the four tests. Expected: all FAIL.
- [ ] **Step 3:** Implement. Register `restyle_figure` in `TOOL_REGISTRY` and the schema list; add it to `theme.CUSTOMIZE_FIELDS` consumers only through `figure_actions.restyle`.
- [ ] **Step 4:** Run `python -m pytest -o addopts= -q testing/test_figure_actions.py testing/test_teams_cards.py testing/test_agent_output_claims.py testing/test_library_bot_integration.py testing/test_skill_alignment.py`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: restyle the last figure in place from chat; routing rules against invented values and duplicate figures`.

### Task 10: The audit becomes tests

Agent: `sonnet-engineer`. Review: `sonnet-reviewer`.

**Files:**
- Create: `prism_parser-main/testing/test_real_file_audit.py`
- Modify: `prism_parser-main/testing/test_extraction_fidelity.py` (one synthetic case)

**Interfaces:**
- Produces: a module-level `FILES = sorted(<main or local testing folder>.glob("*.prism"))`, found through env `PRISM_FILES_DIR` or `Path(__file__).parent`; the module is skipped when `FILES` is empty.

- [ ] **Step 1: Write the tests** (parametrised over `FILES`)

```python
def test_parsed_tables_hold_every_numeric_cell_of_the_archive(path):
    # per data sheet: numeric cell count and sum of data/tables/<uid>/*.csv
    # == parsed table cells + XData index + RowTitles index (count and sum, rel 1e-9)

def test_merge_keeps_every_measurement_once(path):
    table = data_table.build({path.name: doc}, fingerprints={path.name: data_table.fingerprint(path)})
    assert (table["status"] == "valid").sum() == parsed_numeric_cells(doc)
    assert table.loc[table["status"] == "valid", "x"].notna().all()
    assert table["observation_id"].is_unique

def test_fit_table_has_one_row_per_saved_fit(path):
    assert len(data_table.fit_table(table, {path.name: doc})) == sum(len(a.results.fits) for a in nonlinear(doc))
```

And in `test_extraction_fidelity.py`, a synthetic survival-format table (row titles plus X) whose row-title column must land in the index, with the same count-and-sum check.

- [ ] **Step 2:** Run `$env:PRISM_FILES_DIR="<main>\prism_parser-main\testing"; python -m pytest -o addopts= -q testing/test_real_file_audit.py testing/test_extraction_fidelity.py`. Expected: all pass (the audit already showed equality; a failure here is a finding to report, not to patch).
- [ ] **Step 3: Commit** `test: parsed tables and the merge are checked against the raw archive`.

### Task 11: PRD traceability and the run manifest

Agent: `sonnet-engineer`. Review: `sonnet-reviewer`.

**Files:**
- Create: `prism_parser-main/docs/PRD_Prism_Parser_No_Plotly.md` (copy of the user's PRD, unchanged)
- Create: `prism_parser-main/docs/PRD_TRACEABILITY.md`
- Modify: `prism_parser-main/prism_extractor/export.py`, `prism_parser-main/prism_extractor/cli.py`, `prism_parser-main/docs/CLI.md`
- Test: `prism_parser-main/testing/test_cli.py`, `prism_parser-main/testing/test_export.py`

**Interfaces:**
- Produces: `export.write_manifest(path: Path, *, command: str, inputs: list[Path], options: dict, report: list, outputs: list[Path]) -> Path`. JSON keys: `parser_version`, `command`, `inputs` (`name`, `sha256`, `size`), `options`, `counts` (`tables`, `analyses`, `datasets`, `fits` per input), `warnings` (from `doc.report`), `outputs` (file names). No measurement values.
- Produces: CLI option `--manifest PATH` on `export-tables`, `export-analyses`, `export-long`, `plot` and `merge`.
- Produces: `PRD_TRACEABILITY.md`: one row per FR-001 to FR-039 and AT-01 to AT-12 with status (Met / Partly / Not met / Out of scope for the bot), the code location and the test name that proves it. A row may say "Met" only with a test name beside it.

- [ ] **Step 1: Write the failing tests**

```python
def test_manifest_lists_inputs_counts_warnings_and_outputs(tmp_path, synthetic_prism):
    code = main(["export-long", str(synthetic_prism), "--output", str(tmp_path / "long.csv"), "--manifest", str(tmp_path / "run.json")])
    manifest = json.loads((tmp_path / "run.json").read_text())
    assert code == 0 and manifest["command"] == "export-long"
    assert manifest["inputs"][0]["name"] == synthetic_prism.name and len(manifest["inputs"][0]["sha256"]) == 64
    assert manifest["outputs"] == ["long.csv"] and "counts" in manifest and "warnings" in manifest

def test_same_inputs_give_the_same_manifest(tmp_path, synthetic_prism):          # AT-12
    # run twice into two folders; the two manifests are equal
```

- [ ] **Step 2:** Run with `-k manifest`. Expected: FAIL (`unrecognized arguments: --manifest`).
- [ ] **Step 3:** Implement, document in `docs/CLI.md`.
- [ ] **Step 4:** Write `PRD_TRACEABILITY.md` by reading each requirement against the code and the test suite. For every row that is not "Met", add the missing test if the behaviour exists, or list the row under "Open" at the top of the file with one line on what is missing. Do not implement new behaviour for open rows in this plan.
- [ ] **Step 5:** Run `python -m pytest -o addopts= -q testing/test_cli.py testing/test_export.py`. Expected: all pass.
- [ ] **Step 6: Commit** `feat: run manifest for CLI exports; docs: PRD traceability`.

### Task 12: Replay, validation and records

Owner: lead.

- [ ] **Step 1:** `cd prism_parser-main && python -m pytest`. Expected: all pass (490 baseline plus the new tests).
- [ ] **Step 2:** Post the 37 prompts verbatim in chat. Start the bot (3990, fresh `PRISM_RUNTIME_ROOT`, `PRISM_FILES_DIR` = main `testing/`, `.env` through `load_dotenv`) and the Playground (56250). Run `PG_LABEL=user-feedback-fixes python devTools/playground_replay/pg_drive.py <run> devTools/playground_replay/user_feedback_prompts.txt <bot.jsonl>`. Expected: 38 turns, exit 0, export saved.
- [ ] **Step 3:** Score each turn against `docs/USER_FEEDBACK_PROMPTS.md`. Expected: 37 PASS. Turns that were not PASS before (2, 3, 6, 7, 10, 17, 25, 26, 30, 33, 34, 37) are read in full, tool calls included.
- [ ] **Step 4:** In the browser pane: Save PNG, Save SVG, Customize (title, legend, X scale), Reset, Refresh downloads on one figure. Expected: Customize produces revision 2 on the same card; Reset returns to revision 1; no "source file changed" message.
- [ ] **Step 5:** Open 6 figures from the run (curves, both jitters, CHO panels, body weight, cellJ) and check by eye: no two series look the same, Y axis names the readout, legends and titles match the data CSV.
- [ ] **Step 6:** `scientific-validator` on Tasks 6 and 7 (outlier rule arithmetic; saved against calculated IC90 on `YYYYMMDD` for donors DNR03, DNR01 and DNR02: saved x.xx against calculated x.xx for DNR03 CTLA4, and the F convention).
- [ ] **Step 7:** Add a section "Playground replay, 2026-11-2x: user feedback fixes" to `docs/ACCEPTANCE_RESULTS.md` (scores before and after, card results, export path, what still needs Teams). Stop the servers on 3990 and 56250 only; restore `devTools/m365agentsplayground.log`. Commit `docs: user feedback fixes replay results`.
- [ ] **Step 8:** Final whole-branch review by `opus-architect-reviewer` (this plan, the P0 plan, both ledgers). Then `/understand` (incremental), confirm `.ua/meta.json` matches HEAD, update project memory. No push, PR or merge without the user's go-ahead.

## Not in this plan

- File uploads in a Teams chat, mobile layout and group-chat visibility: need a Teams deployment.
- Typed parsing of SURVIVAL and Transform analyses (PRD FR-019, P2): the bot says they are not read (Task 9).
- New behaviour for PRD rows that Task 11 lists as open: a later plan.
