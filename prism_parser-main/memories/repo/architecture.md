# Prism Parser architecture and function map

## Application boundaries

Prism Parser 4.0.0 exposes a Python SDK, an argparse CLI and an M365 agent for Teams. The application root is `prism_parser-main/`. The package exports `PrismParser`, `PrismDoc`, table and analysis models and `PrismPlotter`. Python 3.10+ is required by [pyproject.toml](../../pyproject.toml). Keep parsing and scientific computation in the SDK, model routing in `ai_agent.py`, and Teams I/O and formatting in `app.py`.

## Prism parsing, tables, analyses and plotting

1. [PrismParser.parse](../../prism_extractor/parser.py) calls `DataExtractor.extract`, passes the same extracted directory to `AnalysisExtractor`, resolves input dataset IDs to source table titles, and cleans up the temp directory in `finally`. `get_summary` performs a full parse.
2. [PrismExtractor](../../prism_extractor/extractors/base.py) unpacks the archive and reads `document.json`. The formats consumed by this parser are JSON metadata and CSV tables in a ZIP. [DataExtractor](../../prism_extractor/extractors/data.py) reads `data/sheets/*/sheet.json`, `data/tables/*/data.csv`, and `data/sets/*.json`. Sheet attributes supply meaningful table titles. Column metadata and replicate counts drive labels and hierarchical columns. X-axis heuristics and row titles determine index/model selection. See [X-axis design](../../docs/FINAL_X_AXIS_STRATEGY.md) and [name resolution](../../docs/MEANINGFUL_NAMES_SUMMARY.md).
3. [AnalysisExtractor](../../prism_extractor/extractors/analysis.py) assembles analysis metadata, arguments and result sheets. A result definition under `analyses/<id>/result_sheets/` points to its own `dataSheet` ID. The shared sheet reader follows the ID to `data/sheets/<id>/sheet.json` and its table CSV, then stores the result under the analysis without adding it to the input table catalog. [Result models](../../prism_extractor/models/results.py) retain typed fits for nonlinear regression and report typed parsing errors where applicable. [Containers](../../prism_extractor/models/containers.py) hold pandas tables, raw dataset metadata and analyses, reshape replicate data for long exports, concatenate documents, and create analysis summaries.
4. [PrismPlotter](../../prism_extractor/plotting/plotter.py) prepares raw scatter, fitted curves and parameter summaries and renders them with Seaborn/Matplotlib only; the Plotly backend and its Kaleido PNG renderer were removed on 2026-11-19 at the user's request. Fit-derived outputs (`_FIT_OUTPUTS` and saved result sheets in [app.py](../../app.py)) are rendered in chat by `_fit_chat_text` and never written to disk; complete fit-exclusion proposals are sent as an acknowledged chat message before confirmation is enabled. Fitted curves come only from validated saved equations in [curves.py](../../prism_extractor/curves.py) ([plotting/curves.py](../../prism_extractor/plotting/curves.py) is only a `hue_col` helper); the legacy `generate_predicted` 4PL log10(x) path was removed on 2026-11-23, so the default fitted figure shows concentration (linear unless `xscale="log"`) and unsupported equations draw nothing. It does not fit a new model.

## SDK and CLI entry points

[cli.py](../../prism_extractor/cli.py) implements `prism info`, `list-tables`, `list-analyses`, `export-tables`, `export-analyses`, `export-long`, `plot`, and `merge`. See [CLI reference](../../docs/CLI.md) for flags. [analyze_prism.py](../../analyze_prism.py) is a separate standalone analysis and export script.

## Teams activity and Azure OpenAI tool execution

Azure Bot Service posts an Activity to `POST /api/messages` in [start_server.py](../../start_server.py). The M365 adapter creates the turn context and dispatches to [app.py](../../app.py). `on_message` downloads recognized Teams uploads, appends uploaded filenames to the prompt context, and routes slash commands directly. Natural-language requests call [process_message](../../ai_agent.py) through `asyncio.to_thread`. The agent sends tool schemas to Azure OpenAI, dispatches through `TOOL_REGISTRY`, and returns the tool results to the model for a final answer. It allows six tool rounds and trims history around a 20-message limit. `agent_server.py` exposes an alternate development entry for the AI Toolkit.

The [bot tool catalog](bot-tools.md) maps every registered tool to its inputs, slash aliases, outputs and SDK dependencies.

```mermaid
flowchart LR
    Teams["Teams via Azure Bot Service<br/>or local Playground"] --> HTTP["POST /api/messages<br/>start_server.py"]
    HTTP --> Adapter["CloudAdapter / AgentApplication"]
    Adapter --> Turn["app.py on_message"]
    Turn --> Slash["Slash router"]
    Turn --> AI["ai_agent.py process_message"]
    AI <--> Azure["Azure OpenAI"]
    AI --> Registry["TOOL_REGISTRY"]
    Slash --> Tools["tool_* handlers"]
    Registry --> Tools
    Tools --> SDK["prism_extractor<br/>parser, models, plots"]
    Tools --> Reply["Markdown reply"]
    Tools --> Disk["Private per-turn CSV, JSON and PNG"]
    Disk --> Links["Signed GET /exports and /plots"]
```

## HTTP routes and state

| Boundary | Contract |
|---|---|
| Bot requests | `POST /api/messages` passes through JWT middleware in production. `GET /api/messages` is a separate registered route and also goes through that middleware. `--local` supplies anonymous auth for Playground testing. |
| Health and assets | `GET /health` is public. `GET /plots/{turn}/{filename}` and `GET /exports/{turn}/{filename}` validate an expiring URL signature instead of a bot JWT. Plots are PNGs. Exports allow CSV, JSON and PNG and set an attachment disposition. |
| Message and invoke handlers | The members-added handler and `/help` send help. `on_message` handles uploads and chat. Old Teams consent invokes ask the user to rerun the export. |
| State lifetime | SDK `MemoryStorage` and chat history remain process-local. A channel, tenant, conversation and sender key scopes uploads and history. Each turn owns its pending lists and artifact directory. [Hardening notes](hardening.md) describe signature and file lifetimes. |

When changing tools, check the implementation, `TOOL_REGISTRY`, JSON schema, system prompt and slash-command routing together. Use Graphify to locate individual methods and call sites. The [SDK technical reference](../../SDK_README.md) provides background, with current code taking precedence if it differs.

`on_message` routes slash commands using the original text after saving attachments. It adds uploaded filenames only to the AI prompt. The `/merge` route queues one combined long-format CSV by default. `--per-table` or `--analyses` adds companion CSVs. `/merge-tables` combines explicitly selected sheets into one long-format CSV.

## File delivery and state

`_download_teams_attachment` streams into a temporary file, validates archive type and limits, and then publishes it in the owner's upload directory. The local sample catalog is separate. The bot stores generated files in its turn directory. `_send_file_consent_cards` keeps its historical name but now sends an Adaptive Card with signed `Action.OpenUrl` downloads. Inline plots use a separately signed URL.

## Figure pipeline and cards (2026-11-24)

`theme.py` (CompanyX theme, Teams 8x5.5 in at 128 dpi, publication 10x7 in at 300 dpi, scoped `theme_context`, `validate_layout`) and `export.py` (`export_figure_set`) serve every figure. A tool builds a `build(profile)` callable; `app._export_full_set` writes preview, full PNG, SVG, PDF, data CSV and provenance. `figure_store.py` keeps the record (tool, args, sources, up to 5 revisions, 30-day retention sweep), `figure_cards.py` renders the card, `figure_actions.py` handles the invoke (owner from `bot_storage.turn_owner`, 3 s reply, background replay through `continue_conversation_with_claims`). Links are HMAC-signed with a 900 s TTL (`bot_storage.asset_url`); `start_server.serve_asset` answers type 404, bad signature 403 page, missing file 404 and adds `nosniff` and `Content-Security-Policy: sandbox`. `file_auth.py` sends a bearer token on Teams file downloads (msteams channel only), with the `tempauth` fallback until 2027-03-01.
