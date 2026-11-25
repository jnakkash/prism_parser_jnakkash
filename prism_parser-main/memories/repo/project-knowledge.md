# Prism Parser JN — Project Knowledge

## Architecture
- **prism_extractor/** — Core parsing library v4.0.0 (forked from dualitastx/prism_parser)
- **app.py** (~1950 lines) — Microsoft Teams bot (M365 Agents SDK v0.8.0, 20 tool functions in TOOL_REGISTRY)
- **ai_agent.py** (~930 lines) — Azure OpenAI gpt-4o function-calling agent (20 TOOLS schemas + two-mode SYSTEM_PROMPT)
- **config.py** (~120 lines) — DefaultConfig class with env vars (Bot Framework creds + Azure OpenAI)
- **start_server.py** (~265 lines) — aiohttp server with JWT middleware on POST /api/messages, GET /plots/{filename}
- **agent_server.py** (~235 lines) — Agent Framework adapter for AI Toolkit Inspector debugging
- **analyze_prism.py** (~105 lines) — Standalone CLI analysis script (logic inlined into app.py)

## prism_extractor Library Structure
- **parser.py** — PrismParser(file).parse() → PrismDoc (orchestrates extractors)
- **extractors/base.py** — ZIP unpack, document.json → DocumentMeta
- **extractors/data.py** — DataExtractor: sheets/tables/sets JSON → DataFrame (XY, Grouped, OneWay)
- **extractors/analysis.py** — AnalysisExtractor: parameters.json + results.json → AnalysisModel
- **models/containers.py** — PrismDoc, TableModel (to_long_format), AnalysisModel (summary_df)
- **models/parsers.py** — DocumentMeta, AnalysisParameters (Pydantic BaseModel)
- **models/constants.py** — SheetTypes, DataFormats, AnalysisTypes enums
- **models/results.py** — NonlinearRegressionResults, DatasetFit, registry pattern
- **plotting/plotter.py** — PrismPlotter: plot_raw(), plot_fitted(), plot_analysis_summary()
- **plotting/curves.py** — 4PL Hill dose-response curve: y = Bottom + (Top-Bottom)/(1+10^((logIC50-x)*HillSlope))
- **plotting/_sns.py** — Seaborn/matplotlib backend
- **plotting/_plotly.py** — Plotly backend

## 20 AI Tool Functions
list_files, parse_file, get_metadata, list_tables, show_table, show_long_format,
list_analyses, show_results, show_analysis_summary, export_data, analyze_file,
list_raw_datasets, show_raw_dataset, show_source_code, plot_raw, plot_fitted,
plot_summary, export_analyses, export_long, merge_files

## Key Patterns
- Tool functions are pure `tool_*()` → str, shared by AI agent + legacy slash commands
- `TOOL_REGISTRY` dict (20 entries) maps tool names to callables in O(1)
- `_CHAT_HISTORIES` dict keyed by conversation ID for multi-turn context (MAX_HISTORY=20)
- `_CODE_MAP` dict (12 entries) maps logical module names to file paths for source introspection
- CloudAdapter + MsalConnectionManager for Bot Framework auth
- Lazy import of ai_agent in on_message handler (graceful degradation to slash commands)
- asyncio.to_thread() bridges sync OpenAI SDK to async aiohttp event loop
- Duck typing for plot save: .savefig() (matplotlib) vs .write_image() (plotly)
- Registry pattern in results.py maps analysis types → model classes
- Two-mode SYSTEM_PROMPT: Tool mode (mandatory for data ops) + AI mode (conversational)

## .prism File Format
- ZIP archive containing JSON metadata + CSV data
- document.json → sheets → tables → sets → data.csv
- analyses/ → parameters.json + results.json + result_sheets/
- Table types: XYTableModel, GroupedTableModel, OneWayTableModel

## Upstream Repo (read-only)
- dualitastx/prism_parser (main branch, current branch: v4) — the base library
- Key difference: upstream has typed results (results.py), table subclasses, PrismPlotter, prism_source tracking
- Local JN fork adds the Teams bot layer (app.py, ai_agent.py, config.py, etc.)

## File Naming
- .prism files stored in testing/ directory
- CSV exports go to analysis_output/
- Plot images served from analysis_output/plots/
- App manifest in appManifest/
- Deploy tools in devTools/

## Teams Integration
- File upload: attachment contentType "application/vnd.microsoft.teams.file.download.info"
- Pre-authenticated downloadUrl from OneDrive, validated .prism/.pzf extension, 50MB max
- File consent cards for CSV export delivery (PUT to OneDrive uploadUrl)
- Inline plot images served via GET /plots/{filename} with path traversal prevention
- _PENDING_EXPORTS and _PENDING_PLOT_IMAGES track files per-turn

## Deploy
- Azure App Service `azweb53i66j2neilcy` (East US, Linux, Python 3.11, Always On)
- Bot Service `PrismParserBot`, Bot ID `c357e3c1-0430-4d7a-83ee-e96f917ec2bf` (SingleTenant)
- startup.sh exports PYTHONPATH and runs python app.py (port 8000)
- SCM_DO_BUILD_DURING_DEPLOYMENT=true, Oryx build with uv pip install
- Deploy: `python devTools/build_zip.py` then `az webapp deployment source config-zip`
- NEVER use PowerShell Compress-Archive (backslash separators break Linux)
