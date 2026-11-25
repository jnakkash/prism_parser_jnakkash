# AGENTS.md — Prism Parser

Apply the [repository-wide memory rule](../AGENTS.md) first. Start with the [project memory index](memories/repo/README.md) and consult the Understand-Anything graph (`.ua/knowledge-graph.json`, via `/understand-chat`) and the docs from the Git root before investigating or changing this app.

## What This Is

Microsoft Teams bot that parses GraphPad Prism (`.prism`) files via an Azure OpenAI function-calling agent. Users upload files and query data tables, stats, and plots through natural language.

## Quick Start

```bash
# Setup
python -m venv venv && venv\Scripts\activate   # Windows
pip install -r requirements.txt

# Run locally (port 3978)
python app.py --local

# Run from prism_parser-main; tests generate their own fixtures
python -m pip install -e ".[bot,test]"
python -m pytest
```

## Architecture

```
app.py              → Bot entry point: SDK wiring, 20 tool_* functions, message handlers (~1950 lines)
figure_store.py     → Persisted figure records and revisions (Customize/Reset replay)
figure_cards.py     → One Adaptive Card per figure
figure_actions.py   → Card actions: Customize, Reset, Refresh downloads
file_auth.py        → Bearer token for Teams file downloads
ai_agent.py         → Azure OpenAI agent: system prompt, 20 JSON tool schemas, process_message() (~930 lines)
config.py           → DefaultConfig class — all settings from env vars
start_server.py     → aiohttp bootstrap with JWT middleware
prism_extractor/    → Core parsing library (no bot dependency)
  parser.py         → PrismParser: ZIP → PrismDoc
  cli.py            → argparse CLI entry point (`prism` command)
  extractors/
    base.py         → ZIP unpack + document.json loading
    data.py         → DataExtractor (tables → DataFrames)
    analysis.py     → AnalysisExtractor (stats results)
  models/
    containers.py   → PrismDoc, TableModel, AnalysisModel
    parsers.py      → Pydantic models (DocumentMeta)
    results.py      → NonlinearRegressionResults
    constants.py    → Enums
  plotting/
    plotter.py      → Unified PrismPlotter interface
    theme.py        → CompanyX theme, profiles, titles, series styling, validate_layout
    export.py       → export_figure_set: preview, full PNG, SVG, PDF, data frame
    curves.py       → 4PL Hill curve reconstruction
    _sns.py         → Seaborn backend
```

## Key Patterns

- **Tool registry**: `TOOL_REGISTRY` dict in `app.py` maps AI function names → `tool_*` callables
- **Single parse entry**: `_parse_file()` is the only gateway into `prism_extractor`
- **Tool functions return markdown strings** — no SDK dependency in tool logic
- **AI routing**: `tool_choice="auto"` with explicit routing rules in the system prompt
- **Dual port**: 3978 locally (Bot Framework convention), 8000 on Azure (`PORT` env var)
- **Auth**: `MsalConnectionManager` → `CloudAdapter` → `AgentApplication` (see [DEPLOY_README](docs/DEPLOY_README.md))
- **Figures**: every figure goes through `export_figure_set` and the central theme; one figure card per figure; see the figure rules in the [root AGENTS.md](../AGENTS.md#figure-and-teams-rules)
- **Config**: 12-Factor — all secrets/settings via `os.environ`, class-level attrs on `DefaultConfig`

## Conventions

- Python 3.10+ type hints (`X | None` syntax)
- `pathlib.Path` for all filesystem ops
- Conventional commits (`feat:`, `fix:`, `docs:`, etc.)
- Formatting: Black + isort; linting: flake8 + mypy
- New tool functions: add schema to `ai_agent.py` TOOLS list + `tool_*` function in `app.py` + register in `TOOL_REGISTRY`

## Pitfalls

- The parser expects ZIP archives with JSON metadata and CSV data.
- `cryptography` package is a hidden dependency of the M365 Agents SDK (PyJWT RS256)
- `startup.sh` must `export PYTHONPATH="/home/site/wwwroot"` for Azure Linux deploy
- Never use PowerShell `Compress-Archive` for Linux deploy ZIPs — use Python `zipfile`
- `AgentAuthConfiguration(anonymous_allowed=True)` doesn't work on Azure — Bot Framework always sends Auth header

## Documentation

- [Bot tool catalog](memories/repo/bot-tools.md) — All 20 implementations, input arguments, slash commands, and downstream paths
- [Operations and deployment](memories/repo/operations.md) — Local setup, deployment verification, and rollback
- [Playground fixes and error log](memories/repo/playground-fixes.md) — Reproduced failures, edits, and retest evidence

- [Plot design](docs/PLOT_DESIGN.md), [Teams capabilities](docs/MICROSOFT_TEAMS_CAPABILITIES.md), [artifact downloads](docs/ARTIFACT_DOWNLOADS.md) — figure theme, card and link design
- [README.md](README.md) — Project overview
- [docs/CLI.md](docs/CLI.md) — CLI reference (`prism info`, `prism export`, etc.)
- [docs/DEPLOY_README.md](docs/DEPLOY_README.md) — Azure deployment guide + post-mortem
- [CONTRIBUTING.md](CONTRIBUTING.md) — Dev setup, quality gates, PR process
- [CHANGELOG.md](CHANGELOG.md) — Version history (current: 4.0.0)
- [plan.md](plan.md) — Phased delivery plan (Phases 1–6 complete)
