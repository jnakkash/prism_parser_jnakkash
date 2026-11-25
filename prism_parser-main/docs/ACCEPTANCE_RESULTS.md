# Acceptance results: action enforcement release (2026-11-21, branch JN_Final)

## What was validated, and what was not

| Layer | Status |
|---|---|
| Unit and fixture tests (synthetic Prism files, scripted fake model) | Full suite passes; new files `test_runtime_actions.py`, `test_skill_alignment.py`, edits to `test_group_review.py`, `test_prism_skills.py`, `test_hardening.py` |
| Real Prism files + live Azure model (`gpt-5.6-sol`) in the Microsoft 365 Agents Playground | Done below: 39 stored prompts, local bot on port 3990, Playground on 56250, headless Edge via `devTools/playground_replay` |
| Live Teams, deployed Azure App Service | **Not validated.** This release is not deployed. |

## Playground replay of `docs/TEAMS_TEST_PROMPTS.md`

39 prompts (the `/help` smoke prompt is excluded: its slash handler is outside the replay's turn log, so the driver could not tell when it ended). Fresh runtime folder.

- 39/39 turns ended, none timed out, none raised an exception.
- 11 chart turns showed their images in chat (0 broken, 0 "not supported yet"); each had a PNG on the download card. Tables arrived only as CSV download buttons.
- Prompts testers struggled with: the "confirm exclusions / confirm groups / I just CONFIRMED IT" turns answered at once that nothing needs confirmation; "just do it, infer the groups" built the table, inventories and rules in one turn (8 tool calls, no questions); the "hit the limit" prompt no longer reproduced a limit message.
- Flagged turns (8) were reviewed by reading them: 3 were honest limitation statements ("cannot appear on a log axis", "can't run arbitrary pandas"), 1 quoted the user's own "hit the limit" text, and 4 were the reporter matching "Labels not found: none" in `edit_data_table` results (false positive).
- Noted behaviour: donor rules for tokens DNR04/251/DNR10 matched no dataset in the two PROG-1 files selected at that point, and the bot said so (0 datasets updated, rules saved).

Example figures from this run: `docs/acceptance_figures/playground_plot.png` (raw points with saved fits, one molecule colour/marker/line across all panels) and `docs/acceptance_figures/playground_jitter.png` (IC50 jitter by molecule).

## Not covered by the replay

The 11 ordinary-language acceptance prompts of the release request were checked through the stored-prompt equivalents above (list files, combine, labels as molecule, groups and missing, plot colored by molecule, overlay, filter, IC50 by molecule, fit table); "Go back to the original selection" is covered by the revision tests, not by a live turn. The intent classifier adds one model call per turn; its latency was inside the per-turn times in the replay (5 to 49 s).

## Playground replay, 2026-11-23: batch ECx, any-column chart, wider curves, table image

Local bot (port 3990, fresh runtime folder), Playground on 56250, live Azure model, headless Edge via `devTools/playground_replay`. Seven prompts, one per turn, in one session: the files list, the PROG-1 combine, then the four new behaviours and the CSV default.

| Prompt | Result |
|---|---|
| `give me IC10, IC20, IC30 and IC90 on all the samples` | One `build_ecx_table` reply: 424 rows (106 fits x 4 levels), 320 with a value, 26 extrapolated, CSV button plus a preview table. |
| `jitter of ic10, x is molecule, colored by donor` | One figure shown in chat (IC10 concentration on a log axis, panels per file). |
| `extend the fit curves past the min and max x` | 2 figures shown; the reply says curves were extended 100% and the extensions are dotted. |
| `show that as a fancy table figure with 3 sig figs` | 1 table image shown (40 of 106 rows) plus a second CSV button; the reply says the remaining rows are in the CSV. |
| `show me the parameter table for ic50` | CSV button and preview only, no image (104 of 106 fits; 2 had no finite estimate). |

7 of 7 turns ended, none timed out, none flagged by `pg_report.py`; no broken images and no "not supported yet" attachments. The tool-call names per turn were read from the bot log, not inferred from the reply text.

Not checked: the 2 and 3 significant-figure difference was not compared by eye in the image (unit tests cover it); a Teams deployment was not exercised; the 11-22 files (the testers' own) were not used, so the 49 fits with invalid parameters that the tester reported were not reproduced.

## Playground replay, 2026-11-24: user feedback prompts

Branch `feat/teams-figure-design-system-p0`. Local bot (port 3990, fresh runtime folder, `PRISM_FILES_DIR` set to the
main checkout's `prism_parser-main/testing/`, 14 Prism files), Playground on 56250, live Azure model, headless Edge via
`devTools/playground_replay`. The 37 prompts and their pass rules are in `docs/USER_FEEDBACK_PROMPTS.md`; they were
typed in one session, in order, then `/export-chat`. Chat export:
`user_testing_logs/prism_chat_20261124-0846_user-feedback.html` (card clicks: `prism_chat_20261124-0854_user-feedback-cards.html`).

38 of 38 turns ended, none timed out, no broken images, no tool exceptions except turn 33.
**Score: 25 PASS, 11 PARTIAL, 1 FAIL.** Scores were set by reading each turn's tool calls and reply in the bot log.

| # | Score | Evidence |
|---|---|---|
| 1 | PASS | `list_files`: 14 files by name. |
| 2 | PARTIAL | 3 readout tables and 36 saved fits named; says "36 molecule datasets", not 12 molecule IDs; does not say the Transform X analyses are not read. |
| 3 | PARTIAL | One CSV with native columns first, but Replicate comes before x and y (the reply says the export always does this), not in the order asked. |
| 4 | PASS | `edit_data_table` molecule = label: 36 matched, 0 unresolved, no question. |
| 5 | PASS | 6 PROG-2 files, 3 rows each, file name in every row. |
| 6 | PARTIAL | Groups and unassigned list shown without a question, but only for the 6 PROG-2 files left from turn 5, not all 14. |
| 7 | PARTIAL | Donors DNR01/DNR02/DNR03/DNR04 already right; OP1 and OP2 matched 0 datasets because the PROG-1 files were not in the current table. |
| 8 | PASS | D prefix and 5 digits; DNR05 stays D-05; DNR11 and DNR12 stay two donors. |
| 9 | PASS | Lists species (Human, Cyno), stimulation, stress conditions (T0, T25_4W, FT_3X), storage state; applies nothing. |
| 10 | PARTIAL | Species on the OPJ file (39 + 39). Stimulation "CD3/CD28 stimulation" set on 5 hTC files from a "project convention", not from the files; none on OPJ; CHO APC not in the table. |
| 11 | PASS | One CTLA4 (20 datasets) and one No TA (11). |
| 12 | PASS | One mid and one low molecule across both PROG-1 files (12 datasets each). |
| 13 | PASS | Mapping table shown; mid and low get anchor CD45, paired ARM-B; others n/a. |
| 14 | PASS | Applied, no review step. |
| 15 | PASS | One CSV, both PROG-1 files, 3,266 rows, molecule, tier, anchor, paired, operator and stimulation columns. |
| 16 | PASS | 6-row preview in chat. |
| 17 | PARTIAL | Raw + fitted curves, IC50 jitter, IC50 bar, parameter table (CSV), molecule matrix (CSV only); aggregate view not drawn (needs confirmed members, said so). |
| 18 | PASS | 3 figures, 1,119 points, 47 saved curves, CompanyX palette; 4 fits not drawable, stated. |
| 19 | PASS | Curves extended 100% each side, extensions dotted, reply says so. |
| 20 | PASS | Concentration on x, %Ki-67+ on y, colour per molecule ID, panel per readout. |
| 21 | PASS | IC50 jitter, molecule categories, 2 panels (one per file), colour by anchor arm. |
| 22 | PASS | SE ≤ 100% filter: 55 shown, 39 dropped above the limit, other drops counted. |
| 23 | PASS | Colour by donor (D-01, D-02, D-03), 2 panels, SE filter still applied. |
| 24 | PASS | 3 cell-type panels, CD3 and CD3/B7 on x, colour by molecule (split over 2 PNGs). |
| 25 | PARTIAL | No outlier rule: reuses the SE filter, lists the dropped fits in a CSV, and opens an exclusion review that asks for "confirm exclusions". |
| 26 | FAIL | Not the repo's `summary_by_molecule` table: a `build_fit_table` IC50 matrix, and only for the CHO APC file, not both PROG-1 files. 3 significant figures in chat. |
| 27 | PASS | `render_table_image`: table PNG plus the full-precision CSV. |
| 28 | PASS | `build_ecx_table`: 504 rows, 244 values, 15 extrapolated, reasons for the 260 missing. |
| 29 | PASS | IC10 jitter by molecule, colour by donor, from the ECx table. |
| 30 | PARTIAL | Saved and calculated IC90 side by side and labelled, but the comparison table is written by the model from several tool outputs (no CSV holds it), and it states both are "the same quantity" (ECF with F=10). Needs a scientific check. |
| 31 | PASS | Names `tool_build_ecx_table` and `show_analysis_summary` with their arguments; says the comparison table itself was assembled in the reply. |
| 32 | PASS | Plots are drawn locally with Matplotlib/Seaborn; data in prompts and tool results may pass through the AI service; outputs go through Teams. |
| 33 | PARTIAL | Names body weight, GVHD score, survival and 10% weight loss, 0 fits, survival analyses; the long-table build failed with `AssertionError('source observation identity is not unique')`. |
| 34 | PARTIAL | Body weight over time drawn (1,683 points, colour by group), but 4 figures for one request (3 duplicates from `plot_raw`, one failed try) and only one of the two files. |
| 35 | PASS | Resolves the YYYYMMDD file; IC50 comparison per donor; HER2 flagged as a poor fit. |
| 36 | PASS | Raw-data figure, CD25+ and CD69+ panels, no fit drawn. |
| 37 | PARTIAL | New title and legend below, but drawn as a new figure card, not an update of the existing card. |

### Card clicks (browser pane, Playground 56250)

| Action | Result |
|---|---|
| Save PNG | Opens the bot's download link; the file loads as a 2810 x 2094 px image. |
| Save SVG | Opens the bot's download link; the file loads (960 x 716). |
| Customize (title, legend right, X linear) | The card changed in place to "Updating figure…", then the redraw was refused: "The source file changed or was removed; ask the bot to plot again." Cause: `figure_store.source_records` and `sources_unchanged` look only under the upload and artifact roots, so a figure drawn from a file in `PRISM_FILES_DIR` (the default `testing/` too) can never be customized. The Playground kept showing "Updating figure…" after the refusal. |
| Reset | Not offered: no revision 1 exists after the refusal. |
| Refresh downloads | Same card updated in place; link expiry moved from 14:06 to 14:08 UTC. |

The "not supported yet" counts in `report.md` are the Playground's warning that full-width cards are not supported;
the "not found: none" flags are `pg_report.py` reading the phrase "Labels not found: none" as a failure.

### Needs Teams validation

- File uploads in a chat (the 2026-11-22 session: the tester uploaded files the bot did not see). Not testable in the Playground.
- Customize and Reset on a figure from an uploaded file (the upload root is the one case the source check accepts).
- Mobile layout, full-width cards and group-chat visibility.

## Playground replay, 2026-11-24: user feedback fixes

Branch `feat/teams-figure-design-system-p0` at `1cd8b0f`, after the 11 tasks of
`docs/superpowers/plans/2026-11-24-user-feedback-fixes.md`. Same setup and the same 37 prompts as the replay above.
Chat export: `user_testing_logs/prism_chat_20261124-2044_user-feedback-fixes.html`
(card clicks: `prism_chat_20261124-2051_user-feedback-fixes-cards.html`).
Full suite before the run, with the 14 real files: 740 passed, 7 skipped.

38 of 38 turns ended, none timed out, no broken images, no exception.
**Score: 27 PASS, 9 PARTIAL, 1 FAIL** (before: 25 PASS, 11 PARTIAL, 1 FAIL). **The plan's goal of 37 PASS is not met.**
Scores were set by an independent reviewer from each turn's tool calls, reply, output CSV and PNG.

| # | Before | Now | What changed, or what is still wrong |
|---|---|---|---|
| 2 | PARTIAL | PARTIAL | `inventory_files` now returns "36 saved fits, 12 distinct dataset labels, Not read: TRANSFORM_X_CONCENTRATION (3)", but the reply does not repeat it. |
| 3 | PARTIAL | PASS | x and y come before Replicate. `observation_id` is still the first column. |
| 6 | PARTIAL | PASS | `filenames: ["all"]`, 538 datasets from 14 files, no question. |
| 7 | PARTIAL | PASS | Operators OP1 and OP2 and the donors are set. |
| 9 | PASS | PARTIAL | Regression: stress conditions (T0, T25_4W, FT_3X) and CD45 KO / Parental are no longer proposed as conditions. |
| 10 | PARTIAL | PARTIAL | Stimulation "CD3/CD28" is set on 183 hTC datasets from the file name, not from the data; OPJ has no stimulation; half of CHO APC is blank. |
| 17 | PARTIAL | PARTIAL | Still no aggregate fit view; raw plus fitted is three figures, not one example. |
| 25 | PARTIAL | FAIL | The outlier rule did not run ("applies to IC50 and EC50 only"), yet two figures titled "outliers excluded" were sent with all 1,584 observations; no fit is named. |
| 26 | FAIL | PARTIAL | Built with `prism_extractor.summary_by_molecule` and the CSV is right; the chat preview is a 353-cell header row with no values. |
| 27 | PASS | PARTIAL | The table image is an IC50 matrix, not the turn 26 summary, and its two right-hand columns are cut off. |
| 30 | PARTIAL | PARTIAL | The CSV has saved beside calculated (DNR03 CTLA4: x.xx saved, x.xx calculated) and the "same quantity" claim is gone; the chat preview shows only the saved-fit rows, so no pair is visible. An unrequested fit review was posted. |
| 32 | PASS | PARTIAL | Regression: "I can't verify the deployment's network architecture"; does not say plots are drawn by the repo's code or what goes to the model. |
| 33 | PARTIAL | PARTIAL | The exception is gone; the reply names only body weight, not GVHD score or survival, and does not say survival analyses are not read. |
| 34 | PARTIAL | PASS | One call, one card, 9 groups; the identical second file is left out and the reply says so. |
| 37 | PARTIAL | PASS | `restyle_figure`: "Updated the figure in place (revision 2)."; same card, new title, legend below, data CSV unchanged. |

All other turns are PASS in both runs (20 and 22 on a lenient reading: turn 20's X axis reads
"X (as stored; transform unverified)", turn 22 changes nothing because turn 21 had already applied the SE filter).

Other faults seen in the run:

- Turn 36 and 37: the figure has 7 series, not 8. The dataset label `CD45 KO no CHO ` has a trailing space, the exact-match
  filter dropped it and the reply does not say so.
- Turn 35: two figure cards; the first comes from a failed filter on labels that do not exist.
- Turn 34: the subtitle says "One trajectory per treatment group"; the figure is unconnected points.
- Turn 24: every point of a category sits on one vertical line.
- Turn 6: groups and missing tables are posted twice.
- A restyle or plot prompt can make the model call `plot_data_table` before `restyle_figure`, or `build_data_table`
  before a plot (a table preview nobody asked for); the result is right, the turn is slower.

Figures checked by eye (turns 18, 21, 23, 24, 34, 36): no two series share colour and marker in any of them.
The Y axis names the readout in 18, 21, 23, 34 and the CD25 panel of 36; it reads "Readout" in 24 and "Response" in the
CD69 panel of 36. Series counts match the data CSV; the plot CSV carries no series labels, so names were not compared.

### Card clicks (browser pane, Playground 56250)

One figure from `for File_B, plot the readout against concentration for each molecule,
coloured by molecule` (2 cards).

| Action | Result |
|---|---|
| Customize (title, legend below), Apply | Same card, "Revision 2", Reset button appears. No "source file changed" message (the earlier failure). |
| Reset | Same card, "Revision 3" (the original presentation as a new revision, not a return to the number 1). |
| Refresh downloads | Same card, links renewed. |
| Chat: `change the title of that figure to "Card test title"` | "Updated 2 figures in place."; both cards updated (revisions 4 and 2), no new card. |
| Save PNG, Save SVG | Present as links on every card; not clicked. |

### Still needs Teams validation

Unchanged from the list above: uploads in a chat, Customize on a figure from an uploaded file, mobile layout,
full-width cards, group-chat visibility. The in-place card update was seen in the Playground only.
