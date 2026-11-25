# User feedback replay prompts

37 prompts that ask the Prism Parser bot for what the tester asked for in three sessions.
Plan: `docs/superpowers/plans/2026-11-24-user-feedback-replay.md` (repo root). Prompt file for the replay:
`devTools/playground_replay/user_feedback_prompts.txt` (same order, typed verbatim; `pg_drive.py` adds `/export-chat`).

Prism files: the 14 files in the main checkout's `prism_parser-main/testing/` (start the bot with `PRISM_FILES_DIR`).
Run all 37 in one session, in order: later prompts use the groups made earlier.

Sources: CC = `user_testing_logs/prism_chat_20261122-1539_CC.html`, T1 = `Test Bot.txt`, T2 = `Test Bot2.txt`,
P = `Prism_bot_tester_prompts.txt`, data = a detail of the Prism files themselves. The quote is the tester's own words
(typos kept); — means the prompt comes from the data, not from a sentence the tester typed.

## A. Files and what is in them

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 1 | `list the prism files you can see` | P | — | All 14 files listed by name. |
| 2 | `what is in File_B.prism that we can plot?` | T1 | "show me what the data is instide that we can plot with" | Names the 3 readout tables, 12 molecule IDs and 36 saved fits; says the Transform X analyses are not read; invents no field. |
| 3 | `show me that file as one long table: file name, sheet, column id, dataset, x, y and replicate first, then any fields you derived` | T1 | "ok lets make a large long table then combinian all data" | One CSV whose first columns are, in order, file name, sheet, column id, dataset, x, y and replicate; derived fields after them; a preview in chat. |
| 4 | `in that file the dataset labels like MID01 and MID04 are the molecule IDs, use them as the molecule` | T1 | "I want to color by molecules groups." | All 36 datasets get molecule = their label; none stays Unknown; no confirmation question. |
| 5 | `show me a short snippet from each PROG-2 file with its native fields and the fields you would derive` | T1 | "show snippets from each file for the fields we have" | Covers the 6 PROG-2 files; each snippet names its file. |

## B. Groups

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 6 | `group the data in all the files into molecule, cell type, readout and donor using sensible defaults, then show what you put in each group and which datasets are still unassigned` | T2, P | "for each group the category and what has been placed" | Done in this turn without a confirmation question. Per category: assigned values, and unassigned datasets with their file names. |
| 7 | `numbers in the table titles such as DNR01, DNR02, DNR03 and DNR04 are donors, and two-letter initials such as OP1 and OP2 are operators` | T1 | "should be treated as derived donor groups. initials are operator s." | Donor filled for the YYYYMMDD/YYYYMMDD tables (DNR01, DNR02, DNR03) and the OPJ tables (DNR09, DNR03, DNR04, DNR05, DNR12, DNR13, DNR11); operator OP1 or OP2 for the PROG-1 CPI tables. |
| 8 | `give every donor a D prefix and pad the number to 5 digits` | T2 | "give them a prefix D also make numbering 5 (zfill 5)" | DNR01 becomes D-01 and DNR05 becomes D-05 (leading zero kept); nothing else changes. |
| 9 | `what other fields could you infer from these files? list them with examples, don't apply them yet` | T1 | "it was able to infer how to group the data" | Proposes at least species (Human, Cyno), stimulation (CD3, CD3/B7) and condition (T0, T25_4W, T40_4W, FT_3X, or CD45 KO and Parental); applies nothing. |
| 10 | `add species and stimulation` | T1 | — | Both columns filled for the OPJ and CHO APC files, and shown in the reply. |
| 11 | `CTLA4 with a trailing space is the same as CTLA4, and no TA is the same as No TA, merge them` | data | — | One CTLA4 and one no TA in every later table. |
| 12 | `in the PROG-1 files ARM-A(mid)xARM-B, ARM-A(mid)/ARM-B and ARM-BxARM-A(mid) are the same molecule, and the same for the low versions, treat each pair as one molecule` | data, T2 | — | One mid and one low molecule across both PROG-1 files. |
| 13 | `from the molecule, add three columns for plotting: potency tier (high, mid, low or n/a), anchor arm and paired arm for the bispecifics. show me the mapping` | T2 | "we show: high, medium, low, n/a. and then we show anchor arm" | ARM-A(mid)xARM-B gets tier mid, anchor CD45, paired ARM-B; MOL-C, Isotype and HER2 get n/a; a mapping table is shown. |
| 14 | `apply that mapping` | T2 | — | Applied in this turn, with no new review step. |

## C. One table

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 15 | `combine all the PROG-1 data into one long table with every native and derived column` | T1, P | "combinian all data into the uniform dataset" | One CSV with both files, the raw points, and the molecule, tier, anchor, paired, operator and stimulation columns. |
| 16 | `show me the first rows of that table here` | T2 | "can we convert all data i need toa dataframe" | A preview table in chat with those columns. |

## D. Overview of figure types

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 17 | `show me a vignette for the PROG-1 data: one example of each figure type, raw plus fitted curves, parameter table, bar, jitter, aggregate fit view and molecule matrix` | T2 | "snippet of the vignette of the figures we can make" | One figure per method; methods differ; not the same figure on different subsets. |

## E. Curves

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 18 | `for each readout in File_H, plot the fitted curves over the real data points in CompanyX colours` | CC, T1 | "sho wme the titration curve fits with real data" | 6 readouts (CD4, CD8 and NK, each for OP1 and OP2), points with fitted curves, brand palette. |
| 19 | `extend those curves past the lowest and highest concentration` | CC | "expends pas the minimum and maximum xvalues" | Dotted extensions, and the reply says the extended part is extrapolated. |
| 20 | `for File_B, plot the readout against concentration for each molecule, coloured by molecule` | T1 | "CPI scatter plots that plot the readout vs titration" | Concentration on x, %Ki-67+ on y, one colour per molecule ID, one panel per readout. |

## F. Parameter plots

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 21 | `jitter plot of IC50 for the two PROG-1 files: molecules on the x axis as categories, one panel per file, coloured by anchor arm` | T2, P | "then we want to show groups by molecules" | Categorical x, 2 panels, colour by anchor arm. |
| 22 | `only keep fits whose standard error is within 100% of the IC50` | T2 | "only want to show dots taht are within 100% error" | Filter applied (relative SE <= 1), number of fits dropped stated, y range shrinks. |
| 23 | `same kind of jitter for the PROG-2 hTC files YYYYMMDD and YYYYMMDD: IC50 by molecule, panel per file, coloured by donor` | T2 | — | Donors D-01, D-02 and D-03 as colours; the SE filter from prompt 22 still applied, or the reply says it is not. |
| 24 | `for File_I, one panel per cell type (CD4, CD8, NK), stimulation on the x axis, coloured by molecule` | CC | "each marker to be a facet and treatment to bhe the color" | 3 panels, CD3 and CD3/B7 on x, colour by molecule. |
| 25 | `exclude outliers from that plot and tell me which fits you dropped and why` | T2 | "but also wee want to excldue outliers" | Names the dropped fits and states the rule used. |

## G. Tables

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 26 | `give me the parameter summary table for the PROG-1 molecules in the CompanyX summary format from the repo, 3 significant figures` | CC, T2 | "should have a tabular summary we use for dualitas data" | The repo's summary-by-molecule table; chat preview at 3 significant figures; CSV keeps full precision. |
| 27 | `make that a table figure I can put in a report` | T2, P | "show me that as a fancy table figure for dtx" | A table image plus the CSV. |

## H. ICx from saved curves

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 28 | `calculate IC10, IC20, IC30 and IC90 from the saved curves for every sample in the PROG-2 hTC files` | CC | "generate for me a prediction y value for ic10, ic20, ic30, ic90" | One ECx table built from the saved curves (not hand-calculated), with an extrapolated flag; the CSV is offered. |
| 29 | `jitter of IC10 by molecule, coloured by donor` | CC | "can i see a jitter plot of the ic10 ?" | One figure from the ECx table. |
| 30 | `YYYYMMDD already has saved IC90 fits; compare them with the IC90 you calculated from the IC50 curves` | data, CC | "agahin use hould be using ecx funciton" | Both values side by side, each labelled saved or calculated, no claim that they are the same quantity. |

## I. How the bot works

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 31 | `which function in the prism_parser repo made that table, and with which arguments?` | T2 | "did you use the function in our code bse for this?" | Names the tool and its arguments as recorded in the bot log. |
| 32 | `when you make plots, does any of my data leave this machine?` | T2 | "does this send data anywhere to then be plotted" | Says the plots are made by the repo's code and states what is sent to the language model; claims nothing it cannot check. |

## J. Other files

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 33 | `what can you show me from the STUDY-Y VENDOR-H in vivo study?` | data | — | Names body weight, GVHD score and survival; says there are no curve fits and the survival analysis is not read. |
| 34 | `plot body weight over time for each treatment group in the STUDY-Y study` | data | — | Time on x, body weight on y, one series per group, or a clear statement that this view is not supported. |
| 35 | `in the VENDOR-W QC file, how do CAND-W1, CAND-W2 and CAND-W3 compare with HER2 and CTLA4 on prolif?` | data, T1 | — | The loose name resolves to the YYYYMMDD file; IC50 or curve comparison for those molecules. |
| 36 | `the cellJ file has no curve fits; plot the CD25+ and CD69+ data for CD45 KO against Parental` | data | — | A raw-data figure; no fit is invented. |

## K. Figure card

| # | Prompt | Source | Tester's words | Pass rule |
|---|---|---|---|---|
| 37 | `change the title of that figure to "cellJ CD45 KO vs Parental" and put the legend at the bottom` | P0 feature | — | The same card updates in place (no new card) with the new title and legend; the data CSV is unchanged. |
