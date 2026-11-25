<!-- Note 1: This changelog follows the "Keep a Changelog" convention
     (keepachangelog.com) — a widely-adopted standard that organizes entries
     into categories: Added, Changed, Deprecated, Removed, Fixed, Security.
     Combined with Semantic Versioning (semver.org), it communicates to users
     and downstream maintainers exactly what changed and whether an upgrade
     might break their code.  -->

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased - Teams figure design system P0 (2026-11-24)

### Added

- CompanyX figure theme (`prism_extractor/plotting/theme.py`) with Teams (1024 x 704 px) and publication (3000 x 2100 px) profiles, and `export_figure_set` for preview, full PNG, SVG, PDF, plotted-data CSV and provenance JSON.
- One Adaptive Card per figure with Save PNG, Save SVG, overflow downloads and Customize, Reset and Refresh downloads (`figure_cards.py`, `figure_actions.py`, `figure_store.py`; flag `ENABLE_FIGURE_CARD_ACTIONS`).
- Bearer token on Teams file downloads with `tempauth` fallback (`file_auth.py`).
- Docs: `docs/PLOT_DESIGN.md`, `docs/MICROSOFT_TEAMS_CAPABILITIES.md`, `docs/ARTIFACT_DOWNLOADS.md`, plot design gallery and `devTools/plot_design/render_gallery.py`; local skills and figure rules in AGENTS.md.

### Changed

- CLI `plot` writes one publication-profile PNG by default.
- A figure tool call shows at most 12 panels (was 36) and warns when it cuts; more than 12 categories split into titled panels.
- Download routes send `nosniff` and `Content-Security-Policy: sandbox`; a bad or expired signature returns a 403 expired-link page.

### Follow-ups

- From 2027-01-15 add manifest RSC `File.ReadSelected.User`; before 2027-03-01 give the bot a certificate, FIC or managed identity for the file token.

## Unreleased — 0.2 reliability (2026-11-23)

Contract details: [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md).

### Added

- `prism_extractor/errors.py`: `PrismError` and subclasses `InvalidArchiveError`, `MalformedDocumentError`, `UnsupportedOperationError`, `ExportError`, each with a machine `code` and CLI `exit_code`.
- CLI prints the intake report (errors and warnings) to stderr and accepts `--strict` on every parsing command (exit 3 when input was skipped).
- New report codes `dataset_missing` and `result_sheet_unreadable` (result-sheet problems are warnings and never fail strict mode); duplicate records keep the most severe level; `PrismDoc.concat` tags record sources with labels.
- Intake report: `PrismDoc.report` lists `IntakeRecord` entries for skipped or guessed input; `PrismParser(strict=True)` raises `MalformedDocumentError` when any error-level record exists.
- `export.py`: safe portable filenames, `default_labels`, `flatten_columns`, `write_csv` without silent overwrite.
- CLI `main(argv) -> int` with exit codes 0/2/3/4/5 (1 for unexpected errors), `--overwrite` on `export-tables` and `merge`, default merge labels from file stems.
- `PrismPlotter` keyword arguments `max_figures`, `max_query_points`, `result_preview_rows`, `result_preview_columns`, `result_cell_chars`.
- Package exports for the public API; `numpy` declared as a dependency; clean-install CI job.

### Changed (breaking)

- Long format: for combined row-title + X tables, `x` is now the measured X and `row_title` holds the row title. `layout_inferred` is added to every long frame, so bot exports gain this column (and `row_title` instead of `XData` for combined tables). `skills/prism_data_table/data_table.py` `x` is now numeric X for combined tables. Grouped tables keep `group` as an alias of `row_title`.
- `PrismDoc.concat` raises `ValueError` on duplicate table keys, duplicate analysis keys, and raw datasets with the same key but different content.
- Wide CSV export keeps the index (`RowTitles`/`XData`/`X`); MultiIndex columns are joined with `|`.
- Legacy fitted-plot path removed: `plot_fitted` uses only validated saved equations. The default fitted figure shows concentration on a linear axis (log with `xscale="log"`) instead of log10(x); unsupported equations draw nothing.
- Unsafe or colliding export filenames are rewritten (`safe_filename`).

## [Unreleased] - 2026-11-20

### Added

- Data-table skill (`skills/prism_data_table/`): `build_data_table` and `edit_data_table` build one long
  table across files with ten `derived_*` fields and their sources, apply project rules from `rules.json`,
  and persist user corrections in the owner's upload folder.
- Plotting skill (`skills/prism_plotting/`): `plot_data_table` colors by molecule in the CompanyX palette,
  overlays saved fits linked by file, sheet and dataset ID, and reports `Figure status: ok/partial/failed`.
- PNG charts up to 700 KB are sent as Teams inline images (base64 data URI); larger ones keep the card.

### Fixed

- Replicate (`y_replicates`) tables lost every raw point under saved fits. Columns are now assigned from
  each dataset's `replicates[]` count, so raw points survive (0 → 2,183 on the local OPJ file).
- The bot refused "define groups for plotting" pending confirmation and never produced a figure.
  Grouping, coloring and paneling for plots no longer go through review; confirmation is kept for fit
  exclusions and aggregation.
- A reply that claims a figure when no tool produced a PNG gets one corrective round.

## [Unreleased] - 2026-11-19

### Removed

- Plotly support: the `plotly` backend, `prism_extractor/plotting/_plotly.py`, the Kaleido PNG renderer
  (`_plotly_png.py`), and the `plotly`/`kaleido` dependencies. Charts are Seaborn/Matplotlib PNGs only;
  `backend` accepts `seaborn` or `matplotlib`, and the CLI `--backend plotly` option is gone.

### Changed

- Fit results are never written to the server. Saved-curve lookups, fitted predictions, ECx guides, fit
  audits, parameter and molecule tables, aggregate summaries and member audits, fit-exclusion proposals,
  saved Prism result sheets, `export_analyses` and `/merge --analyses` are shown in chat only. Raw
  observations and tables are still offered as signed CSV downloads.
- The opening help's "Charts and downloads" section starts with "Inline charts are PNG images."

### Fixed (live Playground replay with real Prism files)

- Not-found replies name the closest real file (rarity-weighted word prefixes), including in
  `review_prism_fits`; agent rules retry a single close match and call tools with given names directly.
- Fit-filter thresholds are documented as percents (50, not 0.5).
- Parameter "chart" requests no longer fail on explicit default settings.
- The agent receives every fit identifier with table titles; a fit and its raw dataset share group
  mappings; definition rows that match nothing are named for correction.
- Curve lookup accepts case/space-insensitive labels ("CTLA4 ") and lists fitted datasets.
- A reply that claims a generated file without a tool call gets one corrective round.

## [4.0.1] - 2026-05-04

### **MAJOR: Azure Production Deployment Completed + Critical Bug Fixes**

### Added

- **Post-deployment hardening**: Always On enabled, health probe configured, selective JWT middleware
- **Deployment documentation**: Updated `deploy-to-azure.md` v1.3 with troubleshooting + SCM API monitoring guide
- **Deep dive guide**: New `docs/DEPLOY_README.md` with gpt-5.4 migration notes and SDK auth patterns

### Changed

- **Model upgrade**: gpt-4o → **gpt-x.xx** (GlobalStandard, 100K TPM)
  - Deployment: `ms365sdk-resource` (East US 2)
  - **BREAKING**: gpt-5.4 does NOT support `max_tokens` → use `max_completion_tokens` instead
- **API version upgrade**: 2024-12-01-preview → **2025-04-01-preview**
- **Deployment process**: Now uses `devTools/build_zip.py` with auto-CRLF conversion for `.sh` files
- **Health probe**: `/health` endpoint now bypasses JWT auth via `selective_jwt_middleware`

### Fixed

- **CRLF in startup.sh**: Windows line endings (`\r\n`) broke Linux bash parsing
  - Fix: `build_zip.py` auto-converts `.sh` files to LF via `content.replace(b'\r\n', b'\n')`
  - **Impact**: Deployment no longer fails with "bash: startup.sh: No such file or directory"
  
- **Health endpoint 401 errors**: Azure health probes were blocked by JWT middleware
  - Fix: `selective_jwt_middleware` in `start_server.py` skips auth for `/health` and `/plots/`
  - **Impact**: App Service health checks now pass, Always On feature working
  
- **CLI timeout false alarm**: `az webapp deployment source config-zip` times out at ~600s but build succeeds
  - Fix: Monitor SCM API (`https://{app}.scm.azurewebsites.net/api/deployments/latest`, status 4 = success)
  - **Impact**: Proper understanding of deployment pipeline timing (~18 min total)

### Testing

- ✅ gpt-5.4 basic chat verified (46 tokens, 2.5s latency)
- ✅ gpt-5.4 function calling verified (list_files tool, 188 tokens)
- ✅ Azure deployment verified (HTTP 200, JWT chain, Teams integration)
- ✅ Post-deployment hardening verified (Always On ✅, health probe ✅, JWT bypass ✅)

---

## [4.0.0] - 2026-03-06

<!-- Note 2: The jump from 0.1.0 to 4.0.0 follows the project's internal
     versioning where v1-v3 were intermediate development iterations.  Under
     semver, a major version bump (X.0.0) signals breaking changes — in this
     case, the class rename PrismExtractor → PrismParser and the architecture
     shift from slash-commands to AI agent tool-calling.  Users upgrading from
     0.1.0 must update their import statements and may need to adjust their
     integration code.  -->

### Added

- **AI Agent**: Azure OpenAI gpt-4o function-calling agent with 20 tool functions (`ai_agent.py`)
- **Microsoft Teams Bot**: Full bot implementation via Microsoft 365 Agents SDK v0.8.0 (`app.py`)
- **Plotting subsystem**: `PrismPlotter` with seaborn/matplotlib and plotly backends
  - `plot_raw` — raw data scatter/line plots
  - `plot_fitted` — fitted curve overlays
  - `plot_summary` — mean ± SEM bar/line plots
- **Fitted curve reconstruction**: `plotting/curves.py` for reconstructing curves from Prism parameters
- **File consent cards**: Teams file upload with user consent flow
- **Multi-file merge**: `merge_files` tool and `prism merge` CLI command
- **Long format export**: Reshape wide tables to tidy long format
- **Analysis summary**: `show_analysis_summary` tool for quick stats overview
- **Raw dataset browsing**: `list_raw_datasets` and `show_raw_dataset` tools
- **Source code viewer**: `show_source_code` tool for inspecting modules
- **OpenTelemetry tracing**: Instrumented Azure OpenAI calls via `opentelemetry-instrumentation-openai-v2`
- **Agent Framework support**: `agent_server.py` for AI Toolkit Agent Inspector debugging
- **CLI commands**: `info`, `list-tables`, `list-analyses`, `export-tables`, `export-analyses`, `export-long`, `plot`, `merge`
- **Build tooling**: `devTools/build_zip.py` with production requirements filtering
- **Teams dev tools**: `devTools/Start-TeamsDev.ps1`, `Stop-TeamsDev.ps1`, `Update-BotEndpoint.ps1`

### Changed

<!-- Note 3: The entries below are the "breaking changes" that justify the
     major version bump.  "slash-command routing → AI agent tool-calling"
     means the bot previously used hardcoded /commands (like /list-tables)
     and now uses OpenAI function-calling where the AI decides which tool to
     invoke based on natural language.  This is a fundamental architecture
     change — the bot went from a command parser to an AI agent.  -->

- Renamed `PrismExtractor` → `PrismParser` (breaking change)
- Architecture: slash-command routing → AI agent tool-calling via `tool_choice="auto"`
- Auth: `AgentAuthConfiguration` → `MsalConnectionManager` + `CloudAdapter` for Azure deployment
- Version: `0.1.0` → `4.0.0`
- `requirements.txt`: Clearly separated production vs development dependencies
- `build_zip.py`: Strips dev-only packages from deployed `requirements.txt`

### Fixed

<!-- Note 4: These fixes illustrate common issues when deploying Python bots to
     Azure: (1) auth configuration that works locally but fails in production
     because the Bot Framework always sends auth headers, (2) implicit
     dependencies like cryptography that PyJWT needs for RS256 JWT validation
     but doesn't declare as a hard requirement.  The body weight and MultiIndex
     fixes relate to the X-axis detection strategy documented in docs/.  -->

- Body weight table uses actual time points instead of generic indices
- Proper MultiIndex handling for survival data
- Azure deployment auth (CloudAdapter requires connection_manager for outbound replies)
- `cryptography` added as explicit dependency (implicit PyJWT RS256 requirement)

## [0.1.0] - 2025-01-01

<!-- Note 5: Version 0.x.y in semver signals "initial development" — the API
     is not yet stable and any release may include breaking changes.  This
     version established the core parsing library (prism_extractor/) before
     the bot/agent layer was added in v4.0.0.  -->

### Added

- Core `PrismParser` for extracting data from `.prism` files
- Smart table name detection (meaningful names vs generic Sheet_X)
- Three-tier X-axis detection: metadata → pattern recognition → fallback
- MultiIndex DataFrame support for complex table structures
- Pydantic models: `PrismDoc`, `TableModel`, `AnalysisModel`
- Modular architecture: `models/`, `extractors/` packages
- `pyproject.toml` packaging with `[project.optional-dependencies]`
- MultiIndex support for complex data structures
- Priority system for CSV data over generated values
- Fix for Body weight table time point handling

### Phase 6: Repository Preparation

- GitHub repository structure setup
- CI/CD workflows with GitHub Actions
- Package configuration for PyPI distribution
- License and contributing guidelines
- Comprehensive documentation
