# Test Bot Log Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close every problem in the colleague's Teams log that is still open on `main` (53a5f5f), log each one, and correct the skills so the bot does what the log asked for.

**Architecture:** Most of the log was already fixed by the data-table and plotting skills (3c1754f, 9732e3c, a6d488c). Four gaps remain:
- Fits on a Transform X result never link to raw data.
- A plain "CONFIRM" does nothing.
- The user's show-data format isn't recorded in the skill.
- The live bot still runs the 2026-05-22 code.

Each code gap is a small change in the module that already owns it, plus one test.

**Tech Stack:** Python 3.13, pandas, matplotlib, botbuilder, pytest, Playwright with the M365 Agents Playground 0.2.24.

**Spec:** `user_testing_logs/Test Bot.txt` (the colleague's comments on lines 1–5 and the transcript on lines 10–2005). Prior design: `C:\Users\Jacques Nakkash\.claude\plans\make-a-new-branch-tender-dusk.md`.

## Analysis: each log problem against the current code

| # | Log lines | Problem | Status on main | Task |
|---|---|---|---|---|
| P1 | 183–602 | The "show data" view lacked the filename and kept the native and derived fields apart. The user had to correct the format 4 times. | `summary(show="preview")` puts filename, table_title, native and derived fields in one table. The skill doesn't record that the bot should ask whether to infer more fields afterwards. | 3 |
| P2 | 705–1054 | User rules (donor tokens, operators, Jurkat-CHO, hTC CD3/CD28) were held only in model memory. | Fixed: `rules.json` plus `edit_data_table`, persisted per user. | — |
| P3 | 1058–1092 | `merged_long.csv` had no derived columns. | Fixed: `build_data_table`. | — |
| P4 | 1105–1222 | "Color by molecule" went to the review, where molecule = Unknown. | Fixed: `plot_data_table` with `color_by`, no review (ai_agent.py:242–246). | — |
| P5 | 1287–1700 | The preview was cut off at 5 rows, so only 5 datasets could be assigned, and the bot asked the user for UUIDs. | Fixed: `set_rule` covers the whole table, and the review path uses the full "Saved fit identifiers" list. | — |
| P6 | 1343–1464 | "No pandas tool": the bot couldn't plot from the CSV. | Fixed: the saved table is plotted directly (replay turn 3, 2026-11-20). | — |
| P7 | 1756–1959 | "CONFIRM" and "I just CONFIRMED IT" did nothing, and the bot never told the user what to type. | **Open.** Only `/confirm-analysis REV` is routed (app.py:3032). | 2 |
| P8 | 1774–1781 | No CompanyX palette. | Fixed: `plotting.DUALITAS`. | — |
| P9 | 1124, 1895 | All 36 fits in `File_B` say "No unique linked input table and dataset", so no curves are drawn. | **Open.** The fits are on a Transform X result. The skill wrongly says Prism stores no mapping. | 1 |
| P10 | 1963–2001 | "Here's the figure" was sent with CSVs only. | Fixed: the claim guard plus the inline/card fallback (a6d488c). | — |
| P11 | 1885–1909 | Ungrouped default colors and a linear axis. | Fixed: log axis by default, colored by molecule. | — |
| P12 | whole log | The colleague tests the live Teams bot, which runs 2026-05-22 code on gpt-5.4, so none of the fixes reach them. | **Open.** | 6 |

Evidence for P9, from the real file `testing/File_B.prism`:
- Analysis `0564F4A1…` (`TRANSFORM_X_CONCENTRATION`, "Transform X of CPI CD4 %Ki-67+") lists `inputDataSets` with `uid`, `title` and `idx`, for example `FAAD76D5…` / "MID01" / `A`. There are 12 entries.
- Its output data sheet `1BB60500…` has 12 `dataSets` in column order.
- The fit analysis `01E223A2…` lists those output uids as its `inputDataSets`, with the same `idx` and title. For example, `3EA82624…` / "MID01" / `A` is the fit in log line 1124.
- So Prism records the column mapping. The link is safe when the counts are equal and the title matches at every `idx`.

## Global Constraints

- Push only to the `v3` remote (`https://github.com/dualitastx/Prism_Parser_JN_v3.git`). Never push to `origin`.
- Don't commit `user_testing_logs/`, `.claude/` or `.serena/`.
- Never pair fits to datasets by label or position alone. Never refit, and never invent error bands.
- Confirmation must come from the user's own message. Model output never confirms.
- Run tests with: `cd prism_parser-main; $env:MPLBACKEND='Agg'; python -m pytest -o addopts='' -p no:cacheprovider -q` (baseline: 150 passed).
- After code or memory changes, run `graphify update .` from the Git root.

## Review Focus

1. **A Transform X with a changed column set.** A dataset was added or removed after the transform, so the counts differ or a title at some `idx` differs. Expected: the fit stays unlinked, with the existing reason, and nothing is linked partially (Task 1 test `test_transform_x_mismatch_stays_unlinked`).
2. **A linked Transform X fit drawn in the wrong X space.** The raw X is linear (10 … x.xx) and the fit X is log10. Expected: the curve is drawn over the raw points on the log axis, not at log values plotted as concentrations. (In Task 1's real-file test, the curve's x range must sit inside [x.xx, 10].)
3. **"confirm" with nothing pending, or with two decisions pending.** Expected: "Nothing is waiting for confirmation." or the exact `/confirm-analysis REV groups|exclusions` lines, never a silent confirmation (Task 2 tests).
4. **"confirm" typed before the proposal was delivered.** Expected: the existing "Confirmation is available after delivery…" error (Task 2 `test_plain_confirm_requires_delivered_proposal`).
5. **Sentences that contain "confirm"**, such as "can you confirm the EC50?". Expected: they go to the AI, not to the confirm router (Task 2 `test_confirm_inside_a_question_is_not_a_confirmation`).

---

### Task 1: Link saved fits on a Transform X result to their raw datasets

**Files:**
- Modify: `prism_parser-main/prism_extractor/curves.py:217-244` (`_input_table`)
- Modify: `prism_parser-main/skills/prism_plotting/SKILL.md` (the "Fits of a Transform X result" bullet)
- Test: `prism_parser-main/testing/test_prism_skills.py`

**Interfaces:**
- Produces `_transform_x_source(document: PrismDoc, col_uid: str) -> str | None` in `curves.py`. It returns the raw input dataset uid for an output dataset of a `TRANSFORM_X_CONCENTRATION` analysis. It returns `None` unless the input and output counts are equal and the titles match at every `idx`.
- `_input_table` calls it when the direct match is empty, and returns the raw table that holds the source uid. The `DatasetFit.col_uid` the plot links on (`plotting._fits`, by `dataset_id`) becomes the raw uid.

- [ ] **Step 1: Write the failing tests**

```python
def test_transform_x_fits_link_to_raw_datasets():
    docs = [PrismParser(TESTING / "File_B.prism").parse()]
    table = data_table.build(docs, [])
    result = plotting.plot(table, docs, tmp_path, filters={"table_title": "CPI CD4 %Ki-67+"})
    assert result.curves == 12
    assert not any("no unique linked input" in w for w in result.warnings)

def test_transform_x_mismatch_stays_unlinked():
    # copy the real file, drop one inputDataSets entry from the transform's sheet.json
    ...
    assert result.curves == 0 and any("no unique linked input" in w for w in result.warnings)
```

Also assert, inside the first test, that every curve's x values lie within the raw X range [x.xx, 10] (Review Focus 2). Read the x values from the figure axes, or call `_fits` directly.

- [ ] **Step 2: Run the tests and verify they fail**

Run: `python -m pytest -o addopts='' -p no:cacheprovider -q testing/test_prism_skills.py -k transform_x`
Expected: FAIL. `curves == 0`.

- [ ] **Step 3: Implement `_transform_x_source` and call it from `_input_table`**

Read the transform's `inputDataSets` from the parsed analysis metadata, if the extractor keeps them. If it doesn't, add the minimal field to `AnalysisModel` in `extractors/analysis.py`. Map output `idx` to input uid only on a full count and title match.

- [ ] **Step 4: Run the tests and verify they pass, then run the full suite**

Expected: the 2 new tests pass, and the full suite has 152 passed.

- [ ] **Step 5: Update SKILL.md**

Replace the "Fits of a Transform X result" bullet with this text:

> Fits of a Transform X result are linked to the raw dataset through Prism's stored column index (`idx`), only when the input and output columns match one-to-one by count and title. Any other analysis output, or a mismatched transform, stays unlinked and is drawn as raw points with that reason.

- [ ] **Step 6: Commit**: `fix: link saved fits on Transform X results to raw datasets`

### Task 2: Plain-language confirmation of the pending review

**Files:**
- Modify: `prism_parser-main/bot_analysis_workflow.py` (`WorkflowStore`)
- Modify: `prism_parser-main/app.py:3032-3039` (slash router) and `_confirm_analysis_message` (app.py:987)
- Modify: `prism_parser-main/ai_agent.py:280-284`. When a grouped render is refused for confirmation, the bot names the exact command the review card shows and says that typing "confirm" also works.
- Test: `prism_parser-main/testing/test_group_review.py`

**Interfaces:**
- Produces `WorkflowStore.pending_revision(owner: str) -> str | None`: the owner's unexpired draft revision, if it has pending decisions.
- The router accepts a whole message matching `^(i\s+)?(confirm(ed)?|approve(d)?)(\s+(it|groups|exclusions))?[.!]*$` (case-insensitive) from a `user` sender. It rewrites the message to `/confirm-analysis {rev} [groups|exclusions]` and runs the existing `_confirm_analysis_message`.
- With no pending revision, it replies "Nothing is waiting for confirmation." When the decision is ambiguous, the existing `WorkflowError` text applies, followed by the `draft.confirmation_commands()` lines.

- [ ] **Step 1: Write the failing tests**:
  - `test_plain_confirm_confirms_the_single_pending_decision`: the reply starts with "Confirmed".
  - `test_plain_confirm_with_nothing_pending`
  - `test_plain_confirm_requires_delivered_proposal`
  - `test_confirm_inside_a_question_is_not_a_confirmation`: "can you confirm the EC50?" reaches the AI stub.
  - `test_plain_confirm_from_non_user_sender_is_refused`
- [ ] **Step 2: Run them and verify they fail** (`-k plain_confirm or confirm_inside`)
- [ ] **Step 3: Implement the accessor and router branch.** Keep the sender-role check and the turn lock unchanged.
- [ ] **Step 4: Run the tests and verify they pass, then run the full suite**
- [ ] **Step 5: Add one line to `/help`**: `confirm` confirms the pending review shown last.
- [ ] **Step 6: Commit**: `fix: accept a plain "confirm" for the pending review`

### Task 3: Record the user's show-data format in the data-table skill

**Files:**
- Modify: `prism_parser-main/skills/prism_data_table/SKILL.md`
- Test: `prism_parser-main/testing/test_prism_skills.py`

- [ ] **Step 1: Write the failing test.** `test_preview_is_one_table_native_then_derived`: in `summary(table)`, the markdown header row starts with `filename | sheet_id | table_title | dataset_id | Dataset | Replicate | x | y | status`, followed by the `derived_*` columns, all in one table. If the current column order already satisfies the assertion, keep the test as a regression guard and note that.
- [ ] **Step 2: Run it.**
- [ ] **Step 3: Add this skill line:**

  > "Show the data" means the `build_data_table` preview: one table, filename first, native columns then `derived_*` columns, a few rows per file. Then ask once whether to infer more fields (from filename, table title or dataset label). Never split native and derived fields into separate tables.
- [ ] **Step 4: Run the full suite, then commit**: `docs: record the show-data format in the data-table skill`

### Task 4: Log the analysis and refresh memory

**Files:**
- Modify: `prism_parser-main/memories/repo/playground-fixes.md`. Add a new section, "Colleague Test Bot log audit (2026-11-20)", containing the P1–P12 table from this plan with each final status, commit and retest.
- Modify: `prism_parser-main/memories/repo/bot-tools.md` (the confirm alias and Transform X linking)

- [ ] **Step 1: Write the sections**, including the Task 5 replay results once they are known.
- [ ] **Step 2: Run `graphify update .` from the Git root**, then `graphify query "Transform X fit linking" --budget 800`. Expected: the new memory section is reachable.
- [ ] **Step 3: Commit**: `docs: log the Test Bot audit and fixes`

### Task 5: Replay the log in the Playground (verification)

**Files:** the scratchpad harness `…/scratchpad/pg/` (`bot.py`, `drive.py`), plus a new `turns_log.json`.

- [ ] **Step 1: Write the replay turns**, taken from the log and using the 3 CPI files plus the Jurkat-CHO and hTC files:
  1. "show me the data for these files as one table"
  2. "numeric tokens DNR04, DNR08, DNR10 are donor groups; initials are operators"
  3. "make CPI scatter plots of readout vs titration, colored by molecule, raw and fitted overlaid, dualitas colors"
  4. "just show me the figure"
  5. a review with "group by molecule" followed by "CONFIRM"
- [ ] **Step 2: Restart the bot**, since background task `buhmmxq95` runs the old code. Then run `drive.py turns_log.json`.

  Expected:
  - Turn 1 is one table that includes the filename, then the question about more fields.
  - Turn 2 reports matched/updated counts.
  - Turns 3–4 show loaded images. The `YYYYMMDD` panels have curves, and nothing asks for confirmation.
  - Turn 5 replies "Confirmed groups for review …".
- [ ] **Step 3: Record the pass/fail results for each turn in Task 4's memory section.** Any failure becomes a new task, not a silent pass.

### Task 6: Ship to the live bot (gated on the user's go-ahead)

The colleague only sees the fixes after this task. It is outward-facing and touches production, so ask before each action.

- [ ] **Step 1: Push the commits to `v3` only**, after the user approves.
- [ ] **Step 2: Deploy the current code to App Service `azweb53i66j2neilcy`** (resource group `rg-prism-parser-bot`) by the method in `memories/repo/operations.md`. Change `AZURE_OPENAI_DEPLOYMENT_NAME` to `gpt-5.6-sol` in the same release.
- [ ] **Step 3: Smoke-test in Teams.** Upload one CPI file, ask for the colored plot, and check that an image arrives. Roll back by the method in operations.md on failure.
- [ ] **Step 4: Update the "Live model setting" note in `operations.md`, then commit and push to `v3`.**

## Out of scope

- A general pandas tool. The saved data table already covers the log's need.
- More palette options.
- The separate "predicted values at 100 nM" clarification issue. It isn't in this log and needs its own fix.
- The 10 s acknowledgment latency gate.
