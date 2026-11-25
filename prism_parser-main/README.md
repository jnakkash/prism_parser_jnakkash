# Prism Parser v3 application

This directory contains the Python SDK, the `prism` command, and the Microsoft 365 agent for Teams. The v3 repository revision adds multi-file inventory, selected-table merge, saved-curve lookup, and review workflows for grouped plots and aggregation. The Python package is independently versioned as `prism-parser` `4.0.0`.

Use the [repository README and bot workflow diagram](../README.md) for the end-to-end view. The [file guide](docs/FILE_GUIDE.md) maps every tracked file to its role.

## Install

Use Python x.xx or newer. From the repository root, create and activate a virtual environment in the app directory.

```powershell
cd prism_parser-main
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

On macOS or Linux, activate it with `source .venv/bin/activate`.

| Use | Command |
| --- | --- |
| Python SDK and CLI | `python -m pip install -e .` |
| SDK, CLI and plotting | `python -m pip install -e ".[plot]"` |
| Bot and developer tooling | `python -m pip install -r requirements.txt` |
| Develop and run the full test suite | `python -m pip install -e ".[bot,plot,test]"` |

## Python SDK

Replace `experiment.prism` with the path to your own ZIP-based Prism project containing at least one data table. This example selects the first key in `doc.tables`. To select a different table, set `table_name` to one of the keys printed by the example.

```python
from prism_extractor import PrismParser, PrismPlotter

doc = PrismParser("experiment.prism").parse()
print(list(doc.tables))
print(list(doc.analyses))
table_name = next(iter(doc.tables))
table = doc.tables[table_name]
print(table.data.head())
print(table.to_long_format().head())

plotter = PrismPlotter()
fig = plotter.plot_raw(table)
fig.savefig("observations.png")
```

The parser reads ZIP-based Prism archives containing JSON metadata and CSV data. It preserves table names, X values and replicate structure where available, and stores extracted result sheets under their analyses. The SDK also exposes inventory helpers, scoped dataset groupings, fit-quality filters, saved-fit evaluations, and aggregation reports. Legacy `.pzf` files can be reopened in GraphPad Prism and saved as `.prism`.

## CLI

```powershell
prism info experiment.prism
prism list-tables experiment.prism
prism list-analyses experiment.prism
prism export-tables experiment.prism --output output
prism export-long experiment.prism --output observations.csv
prism plot experiment.prism --output observations.png
prism merge control.prism treated.prism --labels control treated --export-long merged.csv
```

See the [CLI reference](docs/CLI.md) for subcommands and options.

## Local Teams bot

Copy `.env.sample` to `.env`. The bot initializes the SDK connection manager at startup, so keep the local SDK settings in the template. Set your Azure OpenAI endpoint, key and deployment name for natural-language requests. Start the loopback server in anonymous mode.

```powershell
Copy-Item .env.sample .env
python app.py --local
```

From a second terminal with Node.js, start Microsoft 365 Agents Playground.

```powershell
npx -y @microsoft/m365agentsplayground start --app-endpoint http://localhost:3978/api/messages
```

Put synthetic ZIP-based `.prism` files in the app's `testing/` directory and open the Playground. Try `/list`, `/help`, or “Inventory these files and tell me which ones have warnings.” Use a [simulated activity](memories/repo/playground-fixes.md#verification-log) to exercise the local upload handler. In real Teams, attach your files in the bot chat. A slash command goes directly to the bot. Natural-language requests can call any of the 28 registered tools through Azure OpenAI. The owner key includes channel, tenant, conversation and sender. Charts can appear inline and can also be downloaded. Adaptive Cards link to signed CSV, JSON and PNG files that expire after 15 minutes.

## Teams workflows

In Teams, use `/merge file1.prism, file2.prism` for one signed, long-format
CSV download. Add `--per-table` or `--analyses` for companion CSVs.
Use `/merge-tables file1.prism | Dose | file2.prism | Survival` for selected
tables. Repeat the filename to select several tables from one file. If a
title is shared by multiple sheets, choose the sheet ID shown in the reply.
You can also ask in plain English to combine specific tables.

The combined CSV carries the original filename in `prism_source`, a
source-prefixed table key in `table_source`, and the original sheet ID in
`sheet_id`. The export appends rows in input order, including measurements
with the same X value, and leaves cells blank where a table lacks a column.

### Combine and plot across files

Ask in plain English, for example “Combine the CPI files and plot readout vs
titration by molecule”, or “Molecule is the dataset label for the CPI files”.
The bot builds one long data table (`build_data_table`), applies your
correction to every matching dataset (`edit_data_table`), and plots it
(`plot_data_table`). Corrections and the file selection persist for your chat.
The table has one row per measurement: `observation_id`, `filename`,
`sheet_id`, `table_title`, `dataset_id`, `Dataset`, `col_uid`, `Replicate`,
`x`, `y`, `status`, then ten `derived_*` fields, each with a `_source`
column (`source`, `rule`, `user` or `missing`). Project rules live in
[skills/prism_data_table/rules.json](skills/prism_data_table/rules.json).

Plots color by molecule and use one panel per file and table, a log X axis,
the CompanyX palette, and saved fits linked by file, sheet and dataset ID.
Fits are never refitted. A dataset without a molecule annotation is colored
by its own label. Tables without a verified X transform are drawn on stored X
without curves. The figure is shown in the chat as a card image (PNG up to
1024 px, served from the signed `/plots/` route), followed by the download
card that also carries the PNG. Every table is a CSV download, never an
image. The reply starts with
`Figure status: ok | partial | failed` and lists any warnings. Grouping or
coloring for a plot does not need `/confirm-analysis`; that is only for fit
exclusions and aggregation. The rules the agent follows are in the two
`SKILL.md` files under [skills](skills).

### Review Prism projects in Teams

| Command | Result |
|---|---|
| `/inventory Control.prism, Treated.prism` | Preview counts and availability warnings for up to ten files. |
| `/curve Control.prism \| fit-analysis \| dose-y \| ecx \| 20,50` | Evaluate a supported saved fit; results are shown in chat. Choose `x`, `y` or `ecx`. |
| `/review Control.prism, Treated.prism` | Show original dataset labels, scoped identifiers, fit warnings and available outputs. |
| `/confirm-analysis REVISION groups` | Approve the displayed grouping and, if present, explicit aggregation membership. Use `exclusions` for a fit exclusion proposal. Copy the command supplied by the bot. |
| `/analysis-output REVISION \| raw` | Render a selected view. Choose `raw`, `fitted`, `parameters`, `saved_results`, `molecules` or `aggregate`. |

In chat you can ask, “Review these files and show the raw XY observations,”
or “For the saved dose-response fit, what concentration gives 50% of its
fitted response range?” The bot shows an initial review with a revision valid
for 30 minutes. An updated review or a replacement upload invalidates the
previous revision. A long group proposal arrives as a signed CSV with its
confirmation command; a long fit-exclusion proposal arrives as a chat message. Groups and fit exclusions are independent decisions. Review the complete proposal before sending that
command yourself. If the chat transport cannot acknowledge the review,
open the bot in Teams and rerun `/review` to enable confirmation.

For a specific fitted view, append JSON settings:

```text
/analysis-output REVISION | fitted | {"analysis":"fit-analysis","ecx":[20,50],"xscale":"log"}
/analysis-output REVISION | parameters | {"params":["Top"],"chart":"jitter","uncertainty":"ci"}
/analysis-output REVISION | saved_results | {"analysis":"anova","result_sheet":"p-values"}
```

For grouped views, provide dataset definitions using `source_file`, `table_id`,
`analysis_id` and `dataset_id` from the preview. Set `analysis_id` to `null` for
raw rows. The optional fields are `molecule`, `construct`, `arm`, `donor`,
`condition`, `day`, `replicate` and `aggregation_group`. To prepare a proposal
directly, append `| {"definitions":[...]}` to `/review`. A fit exclusion
proposal accepts `fit_filter` with a parameter and one or both of
`max_relative_se` and `max_relative_ci_width` in percent. Aggregation accepts
`aggregation.members` with each selected fitted dataset's scoped IDs,
`fit_uid`, `x_unit`, `y_unit`, and `x_transform` (`linear` or `log10`).
Members need a proposed `aggregation_group`, identical X and Y units, and
one fit per physical dataset. For an approved revision, `aggregate` accepts
`query_x` and `fit_display` (`mean` or `range`).

**Fit results stay off the server.** Saved-curve lookups, fitted predictions, ECx guides, fit audits, parameter and molecule tables, aggregate summaries and member audits, fit-exclusion proposals and Prism's saved result sheets are shown in chat (up to 10 rows and 16 columns per table) and are never written as files. Only raw data is offered as a download:

| Download | CSV fields |
|---|---|
| Raw or fitted | Observation X/Y and provenance (`raw-observations` or `linked-observations`). |
| Aggregate | The observations CSV carries each linked row's saved `source_x` and `source_y`, normalized `x` and `y`, and the `raw_usable` and `raw_reason` fields for raw statistics. |

Workflow CSVs include original upload display names alongside file handles.
Potential spreadsheet formulas in text receive a leading apostrophe. Charts
are inline Seaborn/Matplotlib PNG images; Plotly is not supported.
Each turn can produce up to six charts and evaluate up to 25 explicitly
requested points across curve lookups, ECx guides and aggregation queries.
Aggregate audit expansion is capped at 50,000 rows.

## AI agent tools

| Tool | Description |
| --- | --- |
| `list_files` | List available `.prism` files |
| `parse_file` | Parse a Prism file and report its metadata and counts |
| `get_metadata` | Show file metadata (version, tables, analyses) |
| `list_tables` | List the input tables in a file |
| `show_table` | Display a table as markdown |
| `show_long_format` | Display a table in long (tidy) format |
| `list_analyses` | List all statistical analyses |
| `show_results` | Show analysis results |
| `export_data` | Export tables to CSV files |
| `analyze_file` | Run full analysis and export |
| `list_raw_datasets` | List raw datasets in a table |
| `show_raw_dataset` | Show raw data for a specific dataset |
| `show_analysis_summary` | Show analysis summary statistics |
| `show_source_code` | List or show allowlisted SDK source |
| `plot_raw` | Generate raw data plots |
| `plot_fitted` | Generate fitted curve plots |
| `plot_summary` | Generate a fitted parameter summary plot |
| `export_analyses` | Export typed analysis (fit) summaries as one CSV download |
| `export_long` | Export tables in long format to CSV |
| `merge_files` | Download one combined CSV across multiple `.prism` files, with optional per-table CSVs; `--analyses` shows fit summaries in chat |
| `merge_tables` | Download one combined CSV from selected tables within or across `.prism` files |
| `inventory_files` | Count tables, analyses, datasets and fits across a selection |
| `query_saved_curve` | Evaluate supported saved fits by X, Y or ECx |
| `review_prism_fits` | Stage a revision with grouping, fit warnings and output choices |
| `render_prism_review` | Produce a selected view from the current revision |
| `build_data_table` | Build one long data table across files, with derived fields and their sources; sends the CSV |
| `edit_data_table` | Set a derived field for matching datasets; the rule persists per user |
| `plot_data_table` | Plot the data table with linked saved fits, inline in chat, with an exact figure status |

## Configuration

| Setting | Purpose |
| --- | --- |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT_NAME`, `AZURE_OPENAI_API_VERSION` | Azure OpenAI connection and function-calling deployment. |
| `PORT`, `BOT_ENDPOINT` | Bot listener and the base URL used for generated links. The defaults are port 3978 locally and an HTTPS origin derived from `WEBSITE_HOSTNAME` on Azure. |
| `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID`, `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET`, `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID` | Microsoft 365 Agents SDK credentials for authenticated traffic. |
| `PRISM_RUNTIME_ROOT`, `PRISM_ASSET_SIGNING_KEY` | Upload and artifact storage root and the signing key for expiring links. |

See the [environment template](.env.sample), [operations notes](memories/repo/operations.md), and [deployment runbook](docs/DEPLOY_README.md) for environment setup. Bot chat history and review revisions are process-local and reset on restart.

## Architecture

| Area | Files and responsibilities |
| --- | --- |
| Bot transport | [app.py](app.py) wires Microsoft 365 handlers, validates uploads, dispatches tool calls, and sends chat and card replies. [start_server.py](start_server.py) serves the bot endpoint, health check and signed assets. [bot_storage.py](bot_storage.py) owns upload and output paths and link validation. |
| Model routing | [ai_agent.py](ai_agent.py) defines the Azure OpenAI prompt and tool schemas, and runs the function-calling loop. |
| Review workflows | [bot_analysis_workflow.py](bot_analysis_workflow.py) binds proposals and approvals to an owner and revision. [bot_workflow_outputs.py](bot_workflow_outputs.py) prepares CSV and chart data from approved settings. |
| Scientific SDK | [prism_extractor](prism_extractor) contains the parser, archive and table extractors, typed results, curve evaluation, data summaries and plotting backends. |
| Deployment | [config.py](config.py) loads environment settings. [startup.sh](startup.sh) launches the app on Azure. The [packaging tools](devTools) build separate Azure and Teams ZIPs. |

## Testing and deployment

Run `python -m pytest` from this directory after installing the test extras. See [the fixture setup](testing/conftest.py) for generated archives and the optional local compatibility file. The [testing README](testing/README.md) catalogs earlier extractor tests and diagnostic scripts.

On 2026-11-19, a Playwright replay of the Agents Playground with the real sample files and live Azure OpenAI exercised every tool with several phrasings; see [validation evidence](memories/repo/natural-language-validation.md). On 2026-11-18, the local Playground replay passed 46 original-tool prompt checks and exercised the new workflows with signed downloads. The Azure and Teams ZIPs were built and inspected locally. The 10-second p95 HTTP acknowledgment gate remains open, and authenticated Teams uploads, tenant auth, desktop and mobile rendering, and Azure runtime validation are pending. [Validation evidence](memories/repo/natural-language-validation.md#2026-11-18-integration-branch-replay)

Build the Azure runtime package with `python devTools/build_zip.py` and the Teams sideload package with `python devTools/build_teams_zip.py`. Follow the [deployment runbook](docs/DEPLOY_README.md) and the [Teams sideload steps](<../sideloadbot in Microsoft Teams.md>) for the respective environments.

## Reference

- [Bot tool catalog and slash aliases](memories/repo/bot-tools.md)
- [Microsoft 365 Agents SDK notes](SDK_README.md) and [Teams developer environment](devTools/TEAMS_DEV_ENVIRONMENT.md)
- [Azure App Service runbook](docs/DEPLOY_README.md) and [operations notes](memories/repo/operations.md)
- [Project memory](memories/repo/README.md), [contribution guidance](CONTRIBUTING.md), [package changelog](CHANGELOG.md), and [MIT license](LICENSE)
