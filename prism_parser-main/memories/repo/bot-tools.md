# Bot tool catalog

For GraphPad Prism's wider product and analysis inventory, see [Prism capability and integration research](prism-capabilities.md).

Source audit on 2026-11-17. [TOOL_REGISTRY](../../app.py) and [TOOLS](../../ai_agent.py) contain the same 25 names, including the original 20 operations, selected-table merge and four review workflow tools. The slash column reflects the message handler. The [Teams manifest](../../appManifest/manifest.json) advertises a subset, and `/help` is a separate handler.

## File discovery, metadata and tables

| Tool and required arguments | Slash command | Behavior and downstream code |
|---|---|---|
| `list_files()` | `/list` | Lists the current owner's valid `.prism` uploads and the trusted local sample catalog. |
| `parse_file(filename)` | `/parse`, `/info` | Calls `_parse_file` and displays table, analysis and dataset counts plus selected metadata. |
| `get_metadata(filename)` | `/metadata` | Renders declared and extra `DocumentMeta` fields with `_metadata_block`. |
| `list_tables(filename)` | `/tables`, `/list-tables` | Lists input table names, dimensions and a column preview from `PrismDoc.tables`. |
| `show_table(filename, table_name)` | `/table FILE \| TABLE` | Resolves the table with `_find_table` and renders its first ten rows. |
| `show_long_format(filename, table_name)` | `/long FILE \| TABLE` | Previews the first 15 rows after `TableModel.to_long_format()`. |
| `list_raw_datasets(filename)` | `/raw FILE` | Lists dataset IDs and titles from `PrismDoc.raw_datasets`. |
| `show_raw_dataset(filename, dataset_id)` | `/raw FILE \| DATASET` | Displays one dataset's JSON, capped at 3,000 characters. |

## Analyses and plots

| Tool and required arguments | Slash command | Behavior and downstream code |
|---|---|---|
| `list_analyses(filename)` | `/analyses`, `/list-analyses` | Lists analysis types, linked inputs, result tables and available typed results. |
| `show_results(filename, analysis_name)` | `/results FILE \| ANALYSIS` | Previews result-sheet DataFrames from `AnalysisModel.result_tables`. See the [result-sheet fix](playground-fixes.md#result-tables-missing-from-results). |
| `show_analysis_summary(filename, analysis_name)` | `/summary FILE \| ANALYSIS` | Formats `AnalysisModel.summary_df()` from typed fit results. |
| `plot_raw(filename)` | `/plot FILE` or `/plot FILE \| TABLE` | Plots raw observations from one table or the document. AI options include `table_name`, `backend`, `xscale`, `yscale`. |
| `plot_fitted(filename, analysis_name)` | `/plotfit FILE \| ANALYSIS` | Draws curves from validated saved Prism equations with `PrismPlotter` (reviewed path only; the legacy `generate_predicted` log10(x) path was removed 2026-11-23). Fits without a supported saved equation draw nothing. AI options include `backend`, `xscale`, `yscale`. |
| `plot_summary(filename, analysis_name)` | `/plotsummary FILE \| ANALYSIS` | Plots fitted parameter estimates with `PrismPlotter`. AI options include `backend` and `yscale`. |

Charts are Seaborn/Matplotlib PNGs only (Plotly removed 2026-11-19). Fit results are shown in chat and never written to the server (see [architecture](architecture.md)). The bot saves chart PNGs in its private turn directory, embeds a signed link to the inline plot route and queues a separate signed download.

## Exports, merge and source lookup

| Tool and required arguments | Slash command | Behavior and downstream code |
|---|---|---|
| `export_data(filename)` | `/export FILE` | Default wide export writes per-table CSVs and `summary.json`, preserving X values and named row labels. AI can request `format="long"` for per-table long-format CSVs. |
| `export_analyses(filename)` | `/exportanalyses FILE` | Exports the combined typed analysis summary from `PrismDoc.summarize_all_analyses()`. |
| `export_long(filename)` | `/exportlong FILE` | Exports all input tables in one long-format CSV with source provenance. |
| `merge_files(filenames)` | `/merge FILE1, FILE2` | Combines documents with `PrismDoc.concat()` and delivers one long CSV by default. Add `--per-table` or `--analyses` for companion CSVs. |
| `merge_tables(selections)` | `/merge-tables FILE1 \| TABLE1 \| FILE2 \| TABLE2` | Appends selected sheets from one or more files to one long-format CSV. |
| `analyze_file(filename)` | `/analyze FILE` | Reports metadata, counts and analyses, then queues tables and the JSON summary for download. |
| `show_source_code(module)` | AI tool only | Reads allowed modules from `_CODE_MAP`. Accepts an optional `symbol`; `module="list"` shows supported modules. |

## Owned review workflows

| Tool and required arguments | Slash command | Behavior and downstream code |
|---|---|---|
| `inventory_files(filenames)` | `/inventory FILE1, FILE2` | Parses each selected file once and shows counts and warnings. |
| `query_saved_curve(filename, analysis, dataset, axis, values)` | `/curve FILE \| ANALYSIS \| DATASET \| AXIS \| VALUES` | Evaluates one supported saved fit by unlogged X, Y or ECx. The signed CSV retains scoped IDs, requested and inferred values, unknown units and extrapolation flags. |
| `review_prism_fits(filenames)` | `/review FILE1, FILE2` | Stages an owner-scoped revision and provides an initial inventory and fit preview. Optional definitions, uncertainty criteria and member settings are proposals. |
| `render_prism_review(revision, kind)` | `/analysis-output REVISION \| KIND` | Revalidates the revision and prepares raw, fitted, parameters, saved results, molecules or aggregate output. Optional settings apply to the selected kind. |

## Data-table and plotting skills (2026-11-20)

Each skill is a `SKILL.md` appended to the agent system prompt plus one module the tools call. Project rules are in `skills/prism_data_table/rules.json`; a user's selected files and corrections persist in `UPLOAD_ROOT/<owner>/.prism-table-rules.json`, and the table is rebuilt from them on every call.

| Tool and required arguments | Slash command | Behavior and downstream code |
|---|---|---|
| `build_data_table(filenames, show)` | AI tool only | `skills/prism_data_table/data_table.build`: one row per measurement (`observation_id, filename, sheet_id, table_title, dataset_id, Dataset, col_uid, Replicate, x, y, status`) plus ten `derived_*` fields, each with a `_source` (source/rule/user/missing/ambiguous). Sends the CSV; `show` = preview, groups or missing. |
| `edit_data_table(field, value, where)` | AI tool only | `data_table.set_rule` over the whole table by filename, title words or labels (`value="label"` copies labels). Returns matched/updated/unchanged/unresolved counts and saves the rule. |
| `plot_data_table(color_by, panel_by, filters, xscale, overlay_fits)` | AI tool only | `skills/prism_plotting/plotting.plot`: raw points from the table, saved curves from `_review.prepare_fitted` joined by (file, sheet, dataset UID), CompanyX colors stable by sorted value, PNG validated with Pillow. Returns `Figure status: ok/partial/failed` with counts. |

Fits of a plain X=log10(X) Transform X result (2026-11-20): `curves._input_table` links the fit to the transform's own output table (exact dataset UID, log X). `curves.transform_x_sources` maps each output column to its raw input column using Prism's stored column order. The mapping is used only when the counts and every title match, and it is only applied in `plotting._fits`. The extractor marks qualifying transforms with `metadata["x_transform"] = "log10"`; unit changes and zero handling don't qualify.

Figures go to Teams as one Adaptive Card per figure (`figure_cards.figure_card`): the preview image (Teams profile, at most 1024 x 704 px) from a signed `/plots/` link, Save PNG and Save SVG, overflow PDF, data CSV and provenance JSON from signed `/exports/` links, and Customize, Reset and Refresh downloads while `ENABLE_FIGURE_CARD_ACTIONS` is on. A figure with a card is never repeated on the download card. Each figure tool call shows at most 12 panels (2 per figure, `MAX_FIGURES = 6`) and warns when it cuts. The agent nudges once when its reply hands over a figure no tool produced.

Only a human turn can handle `/confirm-analysis REVISION [groups|exclusions]`.
A whole user message such as "confirm", "CONFIRM then", "I just confirmed it" or "confirm groups" is handled the same way. It confirms the owner's single pending draft (`WorkflowStore.pending_revision`); see `app._is_plain_confirmation`.
The message handler records eligibility after the corresponding trusted preview
or complete signed proposal card is acknowledged. Grouped output and aggregation
use confirmed definitions. Exclusion is a separate decision. See the
[Teams examples](../../README.md#review-prism-projects-in-teams) for settings
and CSV fields.

## Trace or change a tool

Use `graphify explain "tool_show_results"` for a direct code lookup. Follow [architecture](architecture.md#teams-activity-and-azure-openai-tool-execution) for routing, SDK calls and the HTTP response path. For a new tool or a signature change, compare the implementation and registry to the AI schema and routing prompt. Check the slash route, help and manifest where the feature is intended to appear. Use the [operations guide](operations.md#verification-matrix) to select the checks for those entry points.

See [live natural-language validation](natural-language-validation.md) for evidence from the configured Azure deployment and the fixes exposed by it.

## Fit-parameter tools (2026-11-21)

- `plot_fit_parameters(parameter, chart, x, color_by, panel_by, filters, max_relative_se, yscale)` -> `tool_plot_fit_parameters` in [app.py](../../app.py) -> `plotting.plot_parameters`. Jitter or bar chart of one saved fit parameter from the current data table. No review.
- `build_fit_table(parameter, layout, filters, max_relative_se, as_image)` -> `tool_build_fit_table` -> `data_table.fit_table`, `select_fits`, `fit_preview`, `fit_matrix`, `plotting.table_figure`. Chat table (posted by the bot) and optional PNG. No review, no CSV.
- `edit_data_table` accepts any new field name. `data_table.column` resolves "donor", "file", "molecule" and similar words to columns. Details: [Test Bot 2 fixes](playground-fixes.md).
- 2026-11-21 (later): `export_chat` / `/export-chat` -> `tool_export_chat` + [chat_export.py](../../chat_export.py). `build_fit_table` now sends a CSV (no `as_image`). Every table tool writes a CSV; charts are card images. See [the later Test Bot fixes](playground-fixes.md).

## ICx/ECx, any-column charts, wider curves, table images (2026-11-23)

- `build_ecx_table(levels, kind, filters, max_relative_se)` -> `tool_build_ecx_table` -> `data_table.ecx_table`, `select_ecx`, `ecx_preview`. One row per saved fit and level (`level`, `ecx_pct`, `x`, `y`, `extrapolated`, `reason`, `midpoint_rel_se_pct`). `kind="IC"` is percent inhibition (IC10 solves ECx 90); positive-slope fits keep their rows with a reason. `extrapolated` uses `curves.observed_range` and `curves.is_extrapolated`, the same check as `curve_lookup`. The SE filter is the midpoint's SE.
- `plot_table(source, kind, x, y, color_by, panel_by, filters, max_relative_se, yscale, xscale, ecx_levels, ecx_kind)` -> `tool_plot_table` -> `plotting.plot_columns`. `source` is fits, ecx or data; `kind` jitter, strip, box, bar or scatter. `plotting.plot_parameters` is a thin wrapper over `plot_columns`. This replaces the "run pandas or seaborn" request: no code runs.
- `plot_data_table(..., x_padding_pct=10)` passes the padding to `prepare_fitted`; above 10 the curve parts outside the measured X range are drawn dotted (alpha 0.55) and a warning says so. Bot-side clamp 0 to 300.
- `render_table_image(source, parameter, layout, filters, max_relative_se, digits, max_rows, ecx_levels, ecx_kind)` -> `tool_render_table_image` -> `plotting.table_image`. Refuses unless `intent.TURN_INTENT` is `table_image` (set by `process_message` from the classifier, never by a model argument). Also queues the full-precision CSV. Tables stay CSV by default.

## Action enforcement, evidence and the intent-to-tool map (2026-11-21, branch JN_Final)

- **Evidence.** `tool_evidence.py`: every table/plot handler calls `record(ToolEvidence(...))`; `process_message()` drains it after each call and sends the model one JSON document `{"evidence": {...}, "text": "..."}` (operation, status ok/partial/failed, revision, observations, curves, `figures`, artifacts, warnings, errors, queued). Tools that record nothing go through `from_legacy()`, which reads only explicit `Figure status:` lines and `Error executing` text, never file names. `_FIGURE_MADE` was removed: a failed result that mentioned a `.png` used to count as a figure.
- **Intent and completion.** `intent.py` classifies each turn with one small model call (last 6 messages as context, so "what does this plot mean?" is `explain` and "make this plot" is `plot_raw`). `satisfied(intent, executed)` requires a non-failed call of the right tool (figures > 0 for plots, `show` groups/missing for inventories). `process_message()` gives at most 2 corrective rounds (`_MAX_CORRECTIONS`), stops after 3 failures of one tool (`_MAX_FAILURES`), and appends a "Not completed" note instead of claiming success. Classifier error or `PRISM_INTENT=off` (tests) means no enforcement.

| User intent | Skill | Required tool (must succeed) |
|---|---|---|
| combine files, show the data | prism-data-table | `build_data_table` |
| store labels/molecules/donors | prism-data-table | `edit_data_table` |
| groups, what is missing | prism-data-table | `build_data_table` with `show` groups or missing |
| plot raw data, overlay saved fits, filter, colors | prism-plotting | `plot_data_table` (figures > 0) |
| IC50/EC50 chart by molecule | prism-plotting | `plot_fit_parameters` (figures > 0) |
| fitted-parameter table | prism-data-table | `build_fit_table` |
| pooled means, group/exclusion review | (system prompt) | `review_prism_fits` |
| explain, list files, other | none | no enforcement |

- **Skill loading.** `ai_agent._load_skills()` appends both `SKILL.md` bodies and every `skills/*/references/*.md` (currently `metadata_rules.md`). `skills_ready()` lists missing resources; a missing file is logged and the prompt still builds.
- **Alignment tests.** `testing/test_skill_alignment.py`: tools vs registry, handler arguments vs schema, skill-named tools exist, references in prompt, missing resource not fatal, deployment zip includes skills, references and the new modules.

## Figure cards and card actions (2026-11-24, branch feat/teams-figure-design-system-p0)

- Design: [plot design](../../docs/PLOT_DESIGN.md), [Teams capabilities](../../docs/MICROSOFT_TEAMS_CAPABILITIES.md), [downloads](../../docs/ARTIFACT_DOWNLOADS.md).
- `figure_store.records_call` wraps each figure tool so its arguments, source files and revision are recorded; `figure_actions` handles `figure.customize`, `figure.reset` and `figure.refresh_downloads` (`adaptiveCard/action`, owner-checked, replay refuses when a source file changed). Customize and Reset finish in the background; the card is updated in place on the stored message id.
- `xscale` and `yscale` are recorded tool arguments; Customize overrides them on replay. Series overrides restyle points and curves; grey median bars are not series-tagged.
- The data CSV has no series or panel names yet.
