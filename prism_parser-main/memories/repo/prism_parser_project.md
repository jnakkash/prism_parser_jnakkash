# Prism Parser Project — Complete Knowledge Base

## Overview
- **Repo**: jnakkashdtx/prism_parser_JN (GitHub, default branch: main, working branch: test-AI)
- **Upstream**: dualitastx/prism_parser, branch v4
- **Workspace**: `C:\Users\Jacques Nakkash\Documents\python\prism_parser_JN\prism_parser-main`
- **Python**: 3.13.5, venv at `prism_parser-main/venv/`
- **Package version**: `prism-parser` v4.0.0
- **Purpose**: Python package (`prism_extractor`) for parsing GraphPad Prism `.prism` files + Microsoft Teams bot wrapping it with an AI agent

## Key Files & Line Counts

| File | Lines | Purpose |
|---|---|---|
| `app.py` | ~1950 | Main M365 agent — 20 tool functions, TOOL_REGISTRY, slash commands, file consent, on_message AI handler |
| `ai_agent.py` | ~930 | Azure OpenAI orchestration — SYSTEM_PROMPT, 20 TOOLS schemas, process_message() loop |
| `config.py` | ~120 | DefaultConfig class — env vars (PORT, APP_ID/PASSWORD/TENANT_ID, AZURE_OPENAI_*) |
| `start_server.py` | ~265 | aiohttp server bootstrap — JWT middleware, /api/messages, /health, /plots/{filename} |
| `agent_server.py` | ~235 | Agent Framework dev server — PrismParserAgent adapter for AI Toolkit Inspector |
| `analyze_prism.py` | ~105 | Standalone CLI analysis script (logic inlined into app.py) |
| `prism_extractor/__init__.py` | ~19 | Package exports: PrismParser, PrismDoc, TableModel, AnalysisModel, PrismPlotter |
| `prism_extractor/parser.py` | ~76 | PrismParser class — orchestrates DataExtractor → AnalysisExtractor |
| `prism_extractor/extractors/base.py` | ~53 | PrismExtractor base — ZIP unpack, document.json parsing |
| `prism_extractor/extractors/data.py` | ~228 | DataExtractor — table/DataFrame extraction with X-axis detection |
| `prism_extractor/extractors/analysis.py` | ~83 | AnalysisExtractor — analysis metadata + results extraction |
| `prism_extractor/models/containers.py` | ~240 | PrismDoc, TableModel, AnalysisModel, XYTableModel, GroupedTableModel, OneWayTableModel |
| `prism_extractor/models/parsers.py` | ~25 | DocumentMeta, AnalysisParameters (Pydantic) |
| `prism_extractor/models/constants.py` | ~32 | SheetTypes, DataFormats, AnalysisTypes enums |
| `prism_extractor/models/results.py` | ~137 | NonlinearRegressionResults, DatasetFit, ParameterResult, GoodnessOfFit |
| `prism_extractor/plotting/plotter.py` | ~188 | PrismPlotter — backend-agnostic plotting orchestrator |
| `prism_extractor/plotting/curves.py` | ~46 | `generate_predicted()` (removed in release 0.2, 2026-11-23; file now only holds `hue_col`) |
| `prism_extractor/plotting/_sns.py` | ~119 | Seaborn/matplotlib backend |
| `prism_extractor/plotting/_plotly.py` | ~146 | Plotly backend |
| `startup.sh` | 7 | Azure startup: export PYTHONPATH + python app.py |
| `devTools/build_zip.py` | ~90 | Builds deploy.zip for Azure (excludes dev files, forward slashes) |
| `appManifest/manifest.json` | ~162 | Teams app manifest v1.17, supportsFiles: true |
| `pyproject.toml` | ~97 | Package config, optional deps [plot], [bot], [dev], [test] |
| **Total** | **~5,300+** | |

## .prism File Format
- ZIP archives containing JSON + CSV data
- Structure:
  ```
  file.prism (ZIP)
  ├── document.json         ← metadata, sheet IDs, sheetAttributesMap
  ├── data/
  │   ├── sheets/{id}/sheet.json  ← table UID, xDataSet, dataSets[], rowTitlesDataSet
  │   ├── tables/{uid}/data.csv   ← raw numeric data
  │   └── sets/{uid}.json         ← column titles/metadata
  └── analyses/{id}/
      ├── parameters.json   ← analysisClass, parameters
      ├── sheet.json        ← title, inputDataSets[]
      ├── results.json      ← UUID-keyed fit results
      └── result_sheets/    ← linked result data
  ```

## Core Architecture

### Data Flow
```
.prism file → PrismParser.parse()
  → PrismExtractor.extract()       [unzip → document.json → PrismDoc]
  → DataExtractor._extract_tables() [sheets → CSV → DataFrame with proper index]
  → AnalysisExtractor._extract_analyses() [parameters + results → typed models]
  → UID resolution (col_uid → table title)
  → PrismDoc {tables, analyses, raw_datasets, metadata}
```

### Architecture Tenet (MANDATORY)
- **app.py = GATEWAY ONLY** — routes slash commands and AI tool calls to prism_extractor, formats markdown, handles Teams I/O
- **ai_agent.py = NL MAPPER ONLY** — defines tool schemas, runs OpenAI function-calling loop, maps NL → tool names
- **All computation/parsing/extraction = `prism_extractor/`**

### Table Types
- `XYTableModel` — numeric X axis + Y replicates
- `GroupedTableModel` — categorical row titles, custom to_long_format() with group column
- `OneWayTableModel` — no X axis, column-per-group
- Selection based on metadata (xDataSet, rowTitlesDataSet)

### Analysis Results
- Registry pattern in `models/results.py`: `_REGISTRY = {"NONLINEAR_REGRESSION": NonlinearRegressionResults}`
- `parse_results(analysis_class, raw_data) → (model, error)`
- `NonlinearRegressionResults` has `@model_validator` transforming UUID-keyed JSON → `fits: Dict[str, DatasetFit]`
- `DatasetFit`: status, equation, parameters dict, GoodnessOfFit (R², RMSE, AICc, etc.)

### Plotting Pipeline
```
PrismPlotter(backend="seaborn"|"matplotlib")  # plotly backend removed 2026-11-19
  → plot_raw()    → _raw_groups() → to_long_format() → draw_raw() [scatter]
  → plot_fitted() → _fitted_groups() → (generate_predicted(4PL Hill) removed in release x.xx; reviewed saved-equation path only) → draw_fitted()
  → plot_analysis_summary() → summary_df() → draw_summary_params() [bar charts]
```
- Curve reconstruction: 4-parameter Hill/dose-response: `y = Bottom + (Top - Bottom) / (1 + 10^((logIC50 - x) * HillSlope))`
- Backend dispatch via lazy import of `_sns` or `_plotly` module
- Figures saved as PNG to `analysis_output/plots/`
- Duck typing for save: `.savefig()` (matplotlib) vs `.write_image()` (plotly)

## 20 AI Tool Functions

| # | Tool Name | app.py Function | Backend |
|---|-----------|----------------|---------|
| 1 | list_files | tool_list_files | Scans PRISM_FILES_DIR |
| 2 | parse_file | tool_parse_file | parser.py |
| 3 | get_metadata | tool_get_metadata | models/parsers.py |
| 4 | list_tables | tool_list_tables | models/containers.py |
| 5 | show_table | tool_show_table | containers.py (head 10) |
| 6 | show_long_format | tool_show_long_format | containers.py → to_long_format() |
| 7 | list_analyses | tool_list_analyses | containers.py → get_summary() |
| 8 | show_results | tool_show_results | containers.py → result_tables |
| 9 | show_analysis_summary | tool_show_analysis_summary | containers.py → summary_df() |
| 10 | export_data | tool_export_data | pandas to_csv (wide/long) |
| 11 | analyze_file | tool_analyze_file | Full pipeline |
| 12 | list_raw_datasets | tool_list_raw_datasets | containers.py → raw_datasets |
| 13 | show_raw_dataset | tool_show_raw_dataset | containers.py → raw_datasets[id] |
| 14 | show_source_code | tool_show_source_code | Reads source via _CODE_MAP |
| 15 | plot_raw | tool_plot_raw | plotting/plotter.py |
| 16 | plot_fitted | tool_plot_fitted | plotting/plotter.py + curves.py |
| 17 | plot_summary | tool_plot_summary | plotting/plotter.py |
| 18 | export_analyses | tool_export_analyses | PrismDoc.summarize_all_analyses() |
| 19 | export_long | tool_export_long | PrismDoc.to_long_format() |
| 20 | merge_files | tool_merge_files | PrismDoc.concat() |

## AI Agent Configuration
- Model: Azure OpenAI gpt-4o deployment on `https://ms365sdk-resource.openai.azure.com/`
- API version: `2024-12-01-preview`
- tool_choice: `"auto"` (model decides when to call tools vs respond)
- temperature: 0.3 (deterministic for data analysis)
- _MAX_TOOL_ROUNDS: 6 (prevents infinite tool-calling loops)
- MAX_HISTORY: 20 messages (sliding window FIFO trim)
- Two-mode SYSTEM_PROMPT: Tool mode (mandatory for data ops) + AI mode (conversational)
- Routing reference table maps user intents → tool names

## Slash Commands (app.py on_message router)
Slash commands bypass AI agent — deterministic direct dispatch to tool_* functions:
- `/help`, `/list`, `/info`, `/analyze`, `/parse`, `/metadata`
- `/export`, `/exportanalyses`, `/exportlong`
- `/list-tables`, `/tables`, `/table <file> | <table>`, `/long <file> | <table>`
- `/list-analyses`, `/analyses`, `/results <file> | <analysis>`, `/summary <file> | <analysis>`
- `/merge <file1>, <file2>`, `/raw <file>`, `/raw <file> | <id>`
- `/plot <file>`, `/plot <file> | <table>`, `/plotfit <file> | <analysis>`, `/plotsummary <file> | <analysis>`

## SDK & Infrastructure
- Microsoft 365 Agents SDK (Python) v0.8.0 + MSAL auth v0.8.0
- Auth chain: `load_configuration_from_env()` → `MsalConnectionManager(**config)` → `CloudAdapter(connection_manager=mgr)` → `AgentApplication[TurnState](..., **config)` → `mgr.get_default_connection_configuration()` for JWT
- aiohttp server with JWT middleware on port 3978 (local) / 8000 (Azure)
- OpenTelemetry tracing: OTLP endpoint, BatchSpanProcessor, OpenAIInstrumentor (auto-instruments all Azure OpenAI calls)
- Agent Framework adapter (agent_server.py) for AI Toolkit Inspector debugging

## Teams Integration
- File upload: Attachments with contentType `application/vnd.microsoft.teams.file.download.info`, pre-authenticated downloadUrl
- File download: `_download_teams_attachment()` → validates extension (.prism/.pzf) + size (50MB max) → saves to PRISM_FILES_DIR
- File consent cards: Bot sends consent card → user accepts → bot PUTs file to OneDrive uploadUrl → sends file-info card
- Inline plot images: Served via GET /plots/{filename} with path traversal prevention (rejects / and \, .png only)
- _PENDING_EXPORTS and _PENDING_PLOT_IMAGES lists track files per-turn for delivery

## on_message Handler Flow (app.py)
1. Clear pending exports/plots
2. Handle Teams file attachments (download, validate, save)
3. Append `[Uploaded file: X]` to text for AI context
4. If slash command (starts with `/`): dispatch directly via if/elif router → send result → send plots → send file consent cards → return
5. If regular text: retrieve chat history → call `ai_agent.process_message()` via `asyncio.to_thread()` → send response → send plots → send file consent cards
6. Fallback: If AI unavailable, echo message and suggest /help

## Azure Deployment (FULLY WORKING)

### Resources
- **Resource Group**: `rg-prism-parser-bot`
- **App Service**: `azweb53i66j2neilcy` (East US, Python 3.11, Linux, Always On)
- **Bot Service**: `PrismParserBot`
- **Bot ID**: `c357e3c1-0430-4d7a-83ee-e96f917ec2bf` (SingleTenant)
- **Tenant ID**: `c30c9ce1-2564-4ea1-b811-b879d0c85ca4`
- **Endpoint**: `https://azweb53i66j2neilcy.azurewebsites.net/api/messages`

### Deployment Process
1. `python devTools/build_zip.py` → `devTools/build/deploy.zip` (~305KB)
2. `az webapp deployment source config-zip --resource-group rg-prism-parser-bot --name azweb53i66j2neilcy --src devTools/build/deploy.zip`
3. Wait ~2-3 min Oryx build + ~1-2 min startup
4. Build uses `SCM_DO_BUILD_DURING_DEPLOYMENT=true`, venv `antenv`, `uv pip install`
5. **NEVER** use PowerShell `Compress-Archive` — backslash separators break Linux

### Azure App Settings (Required)
```
SCM_DO_BUILD_DURING_DEPLOYMENT=true
PORT=8000
PYTHONPATH=/home/site/wwwroot
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID=c357e3c1-...
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET=(secret)
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID=c30c9ce1-...
AZURE_OPENAI_ENDPOINT=https://ms365sdk-resource.openai.azure.com/
AZURE_OPENAI_API_KEY=(key)
AZURE_OPENAI_DEPLOYMENT_NAME=gpt-4o
AZURE_OPENAI_API_VERSION=2024-12-01-preview
```

### Deployment Bugs Fixed (March 22, 2026)
1. MissingCryptographyError — PyJWT RS256 needs `cryptography`
2. Missing startup.sh
3. Missing Azure OpenAI env vars
4. Invalid audience JWT — replaced anonymous_allowed with connection_manager auth
5. NoneType connection_manager — CloudAdapter needs MsalConnectionManager

## Test Data
- File: `testing/File_K.prism`
- 4 tables: Body weight (26x108), GVHD Score (11x108), Survival (69x8), 10% body weight loss (68x8)
- 2 analyses (type=unknown), 100 raw datasets
- 9 treatment groups × 12 replicates, MultiIndex columns

## Test Results Summary
- March 5, 2026: 15/15 PASS (all slash commands via Playground)
- March 10, 2026: 5/5 PASS (NL queries via Azure OpenAI)
- March 21, 2026: 8/8 PASS (balanced two-mode prompt — 6 tool + 2 AI-only)
- March 22, 2026: 3/3 PASS (Teams file upload/download)
- March 22, 2026: Azure deployment verified (welcome, hello, NL table query)

## Dependencies (requirements.txt)
**Production**: pandas, pydantic, microsoft-agents-hosting-aiohttp>=0.8.0, microsoft-agents-authentication-msal>=0.8.0, aiohttp, openai>=1.30.0, cryptography>=42.0.0, python-dotenv, tabulate, matplotlib, seaborn, plotly, kaleido, opentelemetry-instrumentation-openai-v2==2.1b0, opentelemetry-sdk==1.34.1, opentelemetry-exporter-otlp-proto-http==1.34.1
**Dev-only**: agent-framework==1.0.0rc3, azure-ai-agentserver-core/agentframework, agent-dev-cli, debugpy

## FIRST STEP (Always)
```powershell
cd "C:\Users\Jacques Nakkash\Documents\python\prism_parser_JN\prism_parser-main"
.\venv\Scripts\Activate.ps1
```

## How to Run
```powershell
.\venv\Scripts\Activate.ps1
python app.py                    # Start on port 3978
# Separate terminal:
npx -y @microsoft/m365agentsplayground start --app-endpoint http://localhost:3978/api/messages
```

## Known Issues
- **Venv fragile**: Originally created under different dir. If imports fail, recreate: `Remove-Item -Recurse venv; python -m venv venv; .\venv\Scripts\Activate.ps1; python -m pip install -r requirements.txt`
- **pip.exe broken**: Use `python -m pip` instead
- Analysis types show "unknown" for test file
- DocumentMeta creator/created/format_version are None for test file
- MemoryStorage = in-memory only (state lost on restart)
- Teams message limit ~28KB (large tables truncated via _cols_preview)

## Key Design Patterns
- **Gateway pattern**: app.py dispatches, prism_extractor computes
- **Dispatch table**: TOOL_REGISTRY dict maps tool names → callables in O(1)
- **Singleton**: AzureOpenAI client created once, shared across threads
- **Lazy import**: ai_agent imported inside try block for graceful degradation
- **Graceful degradation**: AI unavailable → legacy slash commands still work
- **asyncio.to_thread()**: Bridges sync OpenAI SDK into async aiohttp event loop
- **Duck typing**: _save_plot checks .savefig vs .write_image instead of isinstance
- **Sliding window**: FIFO trim of chat history (oldest first)
- **Registry pattern**: results.py _REGISTRY maps analysis types → model classes
- **Adapter pattern**: agent_server.py bridges agent-framework protocol to process_message()
