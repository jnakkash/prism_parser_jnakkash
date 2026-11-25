---
name: prism-data-table
description: Combine Prism files into one long table (one row per measurement) with derived metadata, keep user metadata rules, and build fit-parameter tables.
---

# Prism data table

Every tool result reaches you as JSON: `evidence` (operation, `status` ok / partial / failed, `revision`, counts, warnings, errors) and `text`. Report what `evidence` shows. A `failed` status means the work did not happen.

## Which request runs which tool (all in the same turn, no review or confirmation)

| The user says | Call |
|---|---|
| "combine / merge / tabulate these files", "show me the data", "what's inside" | `build_data_table` (preview) |
| "show me the groups", "what groups did you make" | `build_data_table` with `show="groups"` |
| "what is missing / unassigned / left out" | `build_data_table` with `show="missing"` |
| "molecule is the label", "donor for table X is DNR08", "add a column for batch" | `edit_data_table` |
| "parameter table", "IC50 summary", "dataframe of IC50s", "molecule matrix" | `build_fit_table` (`layout` long or matrix) |
| "IC10, IC20, IC30, IC90 for all fits", "EC20 of every sample", any ICx/ECx batch | `build_ecx_table` (one call) |

## Selection, rules and datasets

- The current file selection and the user's stored rules are saved per user. Reuse them: never ask the user to name files again or repeat a rule. A tool that needs a dataset and finds none ("No data table yet") is a prerequisite you prepare yourself: call `build_data_table` with the files in the turn's files note, then repeat the original operation. Ask for files only when the note lists none.
- Dataset identity: a table has a `revision` (file contents + metadata rules + parser version). A replaced or edited file is detected by content, the table is rebuilt, and the result warns "Source file changed". Never reuse numbers from an earlier turn after that warning. Observation ids depend only on the source file, sheet, dataset, replicate and row, never on file order or annotations.
- "Go back to the original selection": call `build_data_table` with those files again.

## One combined table

- `build_data_table` returns one table: native columns first (`filename, sheet_id, table_title, dataset_id, Dataset, Replicate, x, y, status`), then the `derived_*` fields (date, project_or_assay, assay_system, cell_type, marker_or_readout, condition, ratio, donor_group, operator, molecule, format_or_valency, anchor_arm, affinity_band, paired_arm, plus any columns the user created). Show it as returned, filename first. Never split native and derived fields or hide the filename. Do not export native fields and then ask whether to enrich.
- Each `derived_<field>` has a `_source`: `source` (read from the file), `rule`, `user`, `missing` or `ambiguous`; `annotation_evidence` in the CSV names the text each value came from. Say which columns are inferred.
- The bot posts the preview, groups and missing tables below your reply and attaches the CSV. Describe what the table shows; never re-type it and never say "above". Tables are CSV downloads; draw one as an image only when the user explicitly asks for a table figure or image (the plotting skill's `render_table_image`).

## Inventories and counts

- `show="groups"` lists every category value with its datasets and observations; `show="missing"` lists every dataset with a missing or ambiguous field. The CSV holds every row; the chat shows the first rows. Counts always cover all datasets, not the preview.
- After `edit_data_table` report matched, updated, unchanged and the labels it could not find (`unresolved`). Ask only about the unresolved ones.

## Corrections

- `edit_data_table` takes readable labels, filenames or title words (`where`: `labels`, `filename`, `title_contains`). The tool resolves them to internal dataset ids, applies the rule to every matching dataset and saves it. "donor" means `donor_group`; a new field name becomes a new `derived_<name>` column usable as `color_by`, `x`, `panel_by` or a filter. `value="label"` copies each dataset's own label. `value="clear"` removes a wrong rule.
- Before adding a donor rule look at `show="groups"`: donor numbers in table titles are already assigned.

## When a scientific decision is needed

Ask only when the tools cannot decide: a readout or cell population missing from the rules, several donors in one title, two competing readings of an assay system, or which pooled statistic to use. Everything else has a default: make the output, state the default, let the user adjust. Never invent equivalences (MOL-C is not PROG-1; CHO APC is not Jurkat-CHO). Never pool, deduplicate or zero-fill; blank and invalid cells stay with `status` set.

## Fit tables

`build_fit_table`: `layout="long"` gives one row per saved fit (file, table, dataset, donor, estimate, relative SE %, R², fit status); `layout="matrix"` one matrix per file (molecules in rows, tables in columns). Use `filters` for files, tables, molecules or donors, and `max_relative_se` to hide poorly constrained fits. Saved fits are never refitted.

## ICx / ECx tables

`build_ecx_table` gives one row per saved fit and level (default levels 10, 20, 30, 90; at most 20 per call) with the concentration `x`, the predicted response `y`, `extrapolated` and a `reason` when there is no value. `kind="IC"` (default) is percent inhibition: IC10 is the concentration at 10% inhibition, which solves ECx 90 on the Bottom-to-Top scale. `kind="EC"` solves the level as given. A fit with a positive HillSlope is not an inhibition curve: its rows stay in the table with the reason `increasing curve; use kind=EC`. Always say which rows are extrapolated (outside the measured X range) and which could not be checked. `max_relative_se` filters on the SE of the fit's midpoint (IC50/EC50); Prism saves no SE for IC10 itself, so say so. Saved fits are never refitted.

Detailed rules (donor, date and cell-context inference, title spellings, bispecific labels, Prism file variations) are in the reference section below and are already implemented; do not work around them by hand.
