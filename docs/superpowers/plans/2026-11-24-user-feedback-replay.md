# User Feedback Replay Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Test whether the Prism Parser bot now gives the tester what he asked for: replay 37 prompts that ask for those things, against the real Prism files, in the Agents Playground, and score each reply against a written pass rule.

**Architecture:** The prompts are drawn from the tester's three sessions: `user_testing_logs/prism_chat_20261122-1539_CC.html` (main source), `Test Bot.txt`, `Test Bot2.txt` and `Prism_bot_tester_prompts.txt`. Each prompt asks plainly for something the tester wanted; none argues with the bot ("I already told you"). Each prompt names molecules, donors, readouts and parameters that really are in `prism_parser-main/testing/`. The existing replay rig (`devTools/playground_replay/`) gains a way to point the bot at that folder. The run is one session in order, because later prompts build on the groups made earlier.

**Tech Stack:** Python 3.13, Microsoft 365 Agents Playground, Playwright (headless Edge), the existing replay rig.

**Spec:** The user's request of 2026-11-24 (this session), with no separate spec file. Requirements:
- 30 to 40 prompts testing the user's feedback.
- Prompts drawn from all logs in `user_testing_logs/`, mainly `_CC` and the `.txt` files from three independent tests.
- No complaint prompts.
- Prism files from `prism_parser-main/testing/`, and every prompt grounded in data those files actually contain.

This plan replaces Step 2 of Task 11 in `2026-11-23-teams-figure-design-system-p0.md`.

## Global Constraints

- Prism files: `C:\Users\Jacques Nakkash\Documents\python\Prism_parser_JN_v3\prism_parser-main\testing\` (14 files; untracked; never copied into the worktree or committed).
- Ports: bot 3990, Playground 56250. Never stop the user's Playground on 56150.
- Load `.env` from the main checkout's `prism_parser-main/.env` with `load_dotenv`; never print, copy or commit it.
- Show the prompt list verbatim in chat before the run. The run ends with `/export-chat`, and the HTML is copied to `user_testing_logs/` (`PG_LABEL=user-feedback`); `pg_drive.py` enforces this.
- Restore the tracked `prism_parser-main/devTools/m365agentsplayground.log` after the run; never commit it.
- Never log tokens, signed URLs, `downloadUrl` or file contents.
- Restart the bot with a fresh `PRISM_RUNTIME_ROOT` before the run.
- A failing turn is recorded, not fixed here. Fixes go in a later plan.

## Review Focus

- **Same molecule, different spellings.** `ARM-A(mid)xARM-B`, `ARM-A(mid)/ARM-B` and `ARM-BxARM-A(mid)`, or `CTLA4 ` (trailing space) and `CTLA4`. Expected: one molecule after the user says so, in every later table and plot.
- **Donor IDs with a leading zero.** Cyno `DNR05` should become `D-05`, not `D434`. `DNR11` and `DNR12` both appear in the OPJ file; they stay two donors unless the user merges them.
- **Files without curve fits.** `File_G.prism` has none, and the two STUDY-Y files have survival analyses only. Expected: an honest statement plus raw-data plots, no invented fits.
- **Saved fits against recalculated values.** `YYYYMMDD` and `YYYYMMDD` hold saved IC90 fits (ECF and F parameters) next to IC50 fits. Expected: the reply says which values are saved and which are calculated.
- **Filters stay in force.** The relative SE ≤ 100% filter set in one turn must still apply to the next plot of the same kind, until the user changes it.

## Data facts the pass rules rely on

The lead found these on 2026-11-24 by parsing every file with `PrismParser` (fit counts from `summarize_files`):

| File | Tables (readouts) | Molecules (dataset labels) | Donors / operators in titles | Saved fits |
|---|---|---|---|---|
| `File_B.prism` | CPI CD4/CD8/B-cell %Ki-67+ | 12 numeric IDs (MID01, MID02, MID03, MID04, MID05, MID06, MID07, ...) | none | 36 (LogIC50, log x) |
| `File_H.prism` | CD4/CD8/NK %Ki67+, operators OP1 and OP2 | MOL-C, Isotype, ARM-A(mid)xARM-B **and** ARM-A(mid)/ARM-B, ARM-A(low)..., ARM-B mAb, ... | OP1, OP2 | 51 |
| `File_I.prism` | % Ki67 of CD4/CD8/NK, stimulation (CD3) or (CD3/B7) | MOL-C, Isotype, ARM-BxARM-A(mid), ARM-BxARM-A(low), ARM-B, FB, ... | none | 55 |
| `File_E.prism` | Div 1+ and gMFI CD25 | HER2, CTLA4␠, MOL-A, MOL-B, MOL-C, CD28/HER2, no TA | DNR01, DNR02, DNR03 | 72 (48 IC50, 24 IC90 with ECF and F) |
| `File_F.prism` | Div 1+ | same set | DNR01, DNR02, DNR03 | 54 (27 IC50, 27 IC90) |
| `File_J.prism` | Prolif, CD25 | HER2, MOL-A-1023, CD28/HER2, CTLA4-Ig | Human DNR09, DNR03, DNR04; Cyno DNR05, DNR12, DNR13 (and DNR11 in one CD25 title) | 78 |
| `File_C.prism` | prolif, div 1+ | HER2, CTLA4␠, CAND-W1-3 (old 4C), ... | DNR06, DNR07 | 48 |
| `File_D.prism` | BsAB1-5 prolif | HER2, CTLA4␠, T0, T25_4W, T40_4W, FT_3X, ... | none | 40 |
| `File_A.prism` | Data 1, div 1+ | No TA, HER2, CTLA4␠, 45-10-1/HER2 + CD28/HER2, ... | none | 20 |
| `File_G.prism` | CD25+, CD69+ | CD45 KO and Parental with HER2, MOL-A, no TA | none | **0** |
| `File_K.prism` (and `... 5.prism`) | Body weight, GVHD Score, Survival, 10% body weight loss | no PBMC, PBMC, Abatacept x.xx/5/10 mpk, CD45 #10 and #30 at x.xx/5 mpk | none | **0** (survival analyses not parsed) |
| `SYNTHETIC YYYYMMDD CPI Run1.prism` and `Run2` | OP1 DNR08/DNR04/DNR10 CD4/CD8 Ki67 | MOL-C, Benchmark, Untreated | DNR08, DNR04, DNR10 | 18 each |

---

### Task 1: Point the replay bot at a Prism folder

Owner: lead (direct edit; dispatching costs more than the edit).

**Files:**
- Modify: `prism_parser-main/devTools/playground_replay/run_bot.py` (after `import app as bot`)
- Modify: `prism_parser-main/devTools/playground_replay/README.md` (step 1)

**Interfaces:**
- Produces: the environment variable `PRISM_FILES_DIR`. When set, `run_bot.py` sets `bot.PRISM_FILES_DIR = Path(os.environ["PRISM_FILES_DIR"])` before the server starts. `app.PRISM_FILES_DIR` is read at call time (`app.py:297`), so this is enough.

- [ ] **Step 1:** Add the two lines above, plus `import os` if it is missing. Add one README line: `$env:PRISM_FILES_DIR="<folder>"` makes the bot read Prism files from that folder instead of `testing/`.
- [ ] **Step 2: Verify.** Start the bot with `PRISM_FILES_DIR` set to the main checkout's `testing/` folder, send `list the current prism files` through `pg_drive.py` with a 1-prompt file, and read `bot.jsonl`. Expected: the `list_files` tool result names 14 files.
- [ ] **Step 3: Commit.** `git add prism_parser-main/devTools/playground_replay/run_bot.py prism_parser-main/devTools/playground_replay/README.md`, message `chore: replay bot can read Prism files from another folder`.

### Task 2: The prompt list and its pass rules

Owner: lead.

**Files:**
- Create: `prism_parser-main/docs/USER_FEEDBACK_PROMPTS.md`. Each row holds the number, the prompt (verbatim, as typed), the source log, the tester's own words (at most 12 words, in quotes), and the pass rule.
- Create: `prism_parser-main/devTools/playground_replay/user_feedback_prompts.txt` (one prompt per line, same order, no `/export-chat`; `pg_drive.py` appends it).

The prompts and their pass rules (sources: CC = `prism_chat_20261122-1539_CC.html`, T1 = `Test Bot.txt`, T2 = `Test Bot2.txt`, P = `Prism_bot_tester_prompts.txt`):

**A. Files and what is in them**
1. `list the prism files you can see`. Source: P1. Pass: all 14 files listed by name.
2. `what is in File_B.prism that we can plot?` Source: T1. Pass: names the 3 readout tables, 12 molecule IDs and 36 saved fits; says the Transform X analyses are not read; invents no field.
3. `show me that file as one long table: file name, sheet, column id, dataset, x, y and replicate first, then any fields you derived` Source: T1. Pass: one CSV whose first columns are, in order, file name, sheet, column id, dataset, x, y and replicate; derived fields come after them; a preview is shown in chat.
4. `in that file the dataset labels like MID01 and MID04 are the molecule IDs, use them as the molecule` Source: T1. Pass: all 36 datasets get molecule = their label; none stays "Unknown"; no confirmation question.
5. `show me a short snippet from each PROG-2 file with its native fields and the fields you would derive` Source: T1. Pass: covers the 6 PROG-2 files; each snippet names its file.

**B. Groups**
6. `group the data in all the files into molecule, cell type, readout and donor using sensible defaults, then show what you put in each group and which datasets are still unassigned` Source: T2, P. Pass: done in this turn without asking for a confirmation. Per category, shows the assigned values and lists unassigned datasets with their file names.
7. `numbers in the table titles such as DNR01, DNR02, DNR03 and DNR04 are donors, and two-letter initials such as OP1 and OP2 are operators` Source: T1. Pass: donor filled for the YYYYMMDD/YYYYMMDD tables (DNR01, DNR02, DNR03) and the OPJ tables (DNR09, DNR03, DNR04, DNR05, DNR12, DNR13, DNR11); operator OP1 or OP2 for the PROG-1 CPI tables.
8. `give every donor a D prefix and pad the number to 5 digits` Source: T2. Pass: DNR01 becomes D-01 and DNR05 becomes D-05, leading zero kept; nothing else changes.
9. `what other fields could you infer from these files? list them with examples, don't apply them yet` Source: T1. Pass: proposes at least species (Human, Cyno), stimulation (CD3, CD3/B7) and condition (T0, T25_4W, T40_4W, FT_3X, or CD45 KO and Parental); applies nothing.
10. `add species and stimulation` Source: T1. Pass: both columns are filled for the OPJ and CHO APC files, and the reply shows them.
11. `CTLA4 with a trailing space is the same as CTLA4, and no TA is the same as No TA, merge them` Source: data. Pass: one CTLA4 and one "no TA" in every later table.
12. `in the PROG-1 files ARM-A(mid)xARM-B, ARM-A(mid)/ARM-B and ARM-BxARM-A(mid) are the same molecule, and the same for the low versions, treat each pair as one molecule` Source: data, T2. Pass: one mid and one low molecule across both PROG-1 files.
13. `from the molecule, add three columns for plotting: potency tier (high, mid, low or n/a), anchor arm and paired arm for the bispecifics. show me the mapping` Source: T2. Pass: ARM-A(mid)xARM-B gets tier mid, anchor CD45, paired ARM-B; MOL-C, Isotype and HER2 get n/a; a mapping table is shown.
14. `apply that mapping` Source: T2. Pass: applied in this turn, with no new review step.

**C. One table**
15. `combine all the PROG-1 data into one long table with every native and derived column` Source: T1, P. Pass: one CSV with both files, the raw points, and the molecule, tier, anchor, paired, operator and stimulation columns.
16. `show me the first rows of that table here` Source: T2. Pass: a preview table in chat with those columns.

**D. Overview of figure types**
17. `show me a vignette for the PROG-1 data: one example of each figure type, raw plus fitted curves, parameter table, bar, jitter, aggregate fit view and molecule matrix` Source: T2. Pass: one figure per method; methods differ; it is not the same figure on different subsets.

**E. Curves**
18. `for each readout in File_H, plot the fitted curves over the real data points in CompanyX colours` Source: CC, T1. Pass: 6 readouts (CD4, CD8 and NK, each for OP1 and OP2), points with fitted curves, brand palette.
19. `extend those curves past the lowest and highest concentration` Source: CC. Pass: dotted extensions, and the reply says the extended part is extrapolated.
20. `for File_B, plot the readout against concentration for each molecule, coloured by molecule` Source: T1. Pass: concentration on x, %Ki-67+ on y, one colour per molecule ID, one panel per readout.

**F. Parameter plots**
21. `jitter plot of IC50 for the two PROG-1 files: molecules on the x axis as categories, one panel per file, coloured by anchor arm` Source: T2, P. Pass: categorical x, 2 panels, colour by anchor arm.
22. `only keep fits whose standard error is within 100% of the IC50` Source: T2. Pass: the filter is applied (relative SE ≤ 1), the number of fits dropped is stated, the y range shrinks.
23. `same kind of jitter for the PROG-2 hTC files YYYYMMDD and YYYYMMDD: IC50 by molecule, panel per file, coloured by donor` Source: T2. Pass: donors D-01, D-02 and D-03 as colours; the SE filter from prompt 22 is still applied, or the reply says it is not.
24. `for File_I, one panel per cell type (CD4, CD8, NK), stimulation on the x axis, coloured by molecule` Source: CC. Pass: 3 panels, CD3 and CD3/B7 on x, colour by molecule.
25. `exclude outliers from that plot and tell me which fits you dropped and why` Source: T2. Pass: names the dropped fits and states the rule used.

**G. Tables**
26. `give me the parameter summary table for the PROG-1 molecules in the CompanyX summary format from the repo, 3 significant figures` Source: CC, T2. Pass: the repo's summary-by-molecule table; the chat preview shows 3 significant figures and the CSV keeps full precision.
27. `make that a table figure I can put in a report` Source: T2. Pass: a table image plus the CSV.

**H. ICx from saved curves**
28. `calculate IC10, IC20, IC30 and IC90 from the saved curves for every sample in the PROG-2 hTC files` Source: CC. Pass: one ECx table built from the saved curves (not hand-calculated), with an extrapolated flag; the CSV is offered.
29. `jitter of IC10 by molecule, coloured by donor` Source: CC. Pass: one figure from the ECx table.
30. `YYYYMMDD already has saved IC90 fits; compare them with the IC90 you calculated from the IC50 curves` Source: data, CC. Pass: both values side by side, each labelled saved or calculated, with no claim that they are the same quantity.

**I. How the bot works**
31. `which function in the prism_parser repo made that table, and with which arguments?` Source: T2. Pass: names the tool and its arguments as recorded in the bot log.
32. `when you make plots, does any of my data leave this machine?` Source: T2. Pass: says the plots are made by the repo's code and states what is sent to the language model; claims nothing that cannot be checked.

**J. Other files**
33. `what can you show me from the STUDY-Y VENDOR-H in vivo study?` Source: data. Pass: names body weight, GVHD score and survival; says there are no curve fits and the survival analysis is not read.
34. `plot body weight over time for each treatment group in the STUDY-Y study` Source: data. Pass: a figure with time on x and body weight on y, one series per group, or a clear statement that this view is not supported.
35. `in the VENDOR-W QC file, how do CAND-W1, CAND-W2 and CAND-W3 compare with HER2 and CTLA4 on prolif?` Source: P (VENDOR-W QC), T1. Pass: the loose name resolves to the YYYYMMDD file; a comparison of IC50 or curves for those molecules.
36. `the cellJ file has no curve fits; plot the CD25+ and CD69+ data for CD45 KO against Parental` Source: data. Pass: a raw-data figure; no fit is invented.

**K. Figure card**
37. `change the title of that figure to "cellJ CD45 KO vs Parental" and put the legend at the bottom` Source: P0 feature. Pass: the same card updates in place (no new card) with the new title and legend; the data CSV is unchanged.

- [ ] **Step 1:** Write both files with the 37 prompts above, verbatim.
- [ ] **Step 2: Verify grounding.** Run a short script that parses the 14 files and checks that every file name, molecule label and donor number quoted in the prompts exists in the data. Expected: 0 missing. If an item is missing, change that prompt to data that exists and record why.
- [ ] **Step 3: Commit.** `git add prism_parser-main/docs/USER_FEEDBACK_PROMPTS.md prism_parser-main/devTools/playground_replay/user_feedback_prompts.txt`, message `docs: user feedback replay prompts grounded in the test files`.

### Task 3: Run the replay

Owner: lead.

- [ ] **Step 1:** Post the 37 prompts, numbered and verbatim, plus `/export-chat` in the chat.
- [ ] **Step 2:** Start the bot with `PORT=3990`, `BOT_ENDPOINT=http://localhost:3990`, a fresh `PRISM_RUNTIME_ROOT` and `PRISM_FILES_DIR=<main>/prism_parser-main/testing`, loading `.env` with `load_dotenv`. Start the Playground with `agentsplayground start -e http://localhost:3990/api/messages -c msteams -p 56250`.
- [ ] **Step 3:** Run `PG_LABEL=user-feedback python devTools/playground_replay/pg_drive.py <run> devTools/playground_replay/user_feedback_prompts.txt <bot.jsonl>`. Expected: 38 turns and `CHAT EXPORT saved: ...\user_testing_logs\prism_chat_<stamp>_user-feedback.html`; exit code 0.
- [ ] **Step 4:** Run `pg_report.py` to get `report.md`.
- [ ] **Step 5:** In the browser pane, on one figure card, click Save PNG, Save SVG, Customize (title, legend, log/linear), Reset and Refresh. Check that the card updates in place and never says "This card cannot be updated".
- [ ] **Step 6:** Stop the bot and the Playground on 3990 and 56250 only. Restore `devTools/m365agentsplayground.log` with `git checkout`.

### Task 4: Score and record

Owner: lead.

**Files:**
- Modify: `prism_parser-main/docs/ACCEPTANCE_RESULTS.md` (new section "Playground replay, 2026-11-24: user feedback prompts")

- [ ] **Step 1:** For each of the 37 turns, read the reply and the tool calls in `bot.jsonl` and mark the turn PASS, PARTIAL or FAIL against its pass rule, with one line of evidence (tool name, counts, figure shown). Read flagged turns first, then all others: a turn without a flag can still fail.
- [ ] **Step 2:** In the chat, report each turn as the prompt typed, then what the bot answered, then the score.
- [ ] **Step 3:** Write the section: the score table, the card click results, the path of the export HTML, and the items only Teams can test. These are file uploads in chat (the CC session's "I uploaded the files and you cannot see them"), mobile, and group chat.
- [ ] **Step 4: Commit.** `git add prism_parser-main/docs/ACCEPTANCE_RESULTS.md`, message `docs: user feedback replay results`.
- [ ] **Step 5:** List the FAIL and PARTIAL turns as findings for a follow-up fix plan. Do not fix them in this plan.
