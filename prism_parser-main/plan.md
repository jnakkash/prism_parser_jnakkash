<!-- Note 1: This project plan follows a phased delivery model — each phase
     builds on the previous one and is independently testable.  Phase 1
     establishes the core integration, Phases 2-4 add features incrementally,
     and Phase 5 validates everything end-to-end.  This approach is common in
     agile development: deliver a working vertical slice first, then expand
     horizontally.  The "✅" markers indicate all phases are complete.  -->

# Prism Parser Agent — Project Plan

## Overview

<!-- Note 2: "Custom engine agent" is Microsoft's term for a Teams bot that
     uses its own AI model (here, Azure OpenAI gpt-4o) rather than the
     built-in Microsoft 365 Copilot.  The agent "wraps" the prism_extractor
     library — it doesn't modify or extend it, just exposes its API through
     a conversational interface.  This wrapper pattern keeps the library
     independent and testable outside of Teams.  -->

Build a Microsoft 365 custom engine agent that wraps the `prism_extractor` Python package, exposing the full power of GraphPad Prism file parsing through conversational commands in Microsoft Teams / M365 Copilot.

**Repository:** jnakkashdtx/prism_parser_JN  
**Workspace:** `prism_parser-main/`  
**Stack:** Python 3.13, Microsoft 365 Agents SDK v0.8.0, aiohttp, pandas, pydantic

---

## Phase 1: Integrate analyze_prism.py as `/analyze` command ✅

**Goal:** Bring the full analysis pipeline from `analyze_prism.py` into the agent.

| # | Task | Status |
|---|------|--------|
| 1 | Inline `analyze_prism_file()` logic into `app.py` (metadata → tables → analyses → export) | ✅ Done |
| 2 | Add `/analyze <file>` handler with formatted markdown output | ✅ Done |
| 3 | Write CSVs + `summary.json` to `analysis_output/` | ✅ Done |

**What was done:** Created `_export_tables()` and `_metadata_block()` helpers. The `/analyze` command produces a full report: metadata table, summary counts, table inventory (name/rows/cols/columns/index), analysis inventory (type/inputs/result tables), and exports all CSVs + summary.json.

---

## Phase 2: Add missing data commands ✅

**Goal:** Expose model methods and data that were never surfaced in the original agent.

| # | Task | Status |
|---|------|--------|
| 4 | `/metadata <file>` — Full `DocumentMeta` fields (creator, created, format_version, extras, sheet_attributes_map) | ✅ Done |
| 5 | `/export <file>` — CSV export for all tables + summary.json, return file paths | ✅ Done |
| 6 | `/results <file> \| <analysis>` — Show result tables from a specific analysis with shape + preview | ✅ Done |
| 7 | `/long <file> \| <table>` — Call `TableModel.to_long_format()`, return melted DataFrame | ✅ Done |

**What was done:** Four new command handlers added. `/long` calls `to_long_format()` for wide-to-long melt. `/results` iterates `analysis.result_tables` with `.to_markdown()` previews. `/metadata` renders all Pydantic fields including `extra="allow"` captures. `/export` mirrors `analyze_prism.py` export logic.

---

## Phase 3: Enrich existing commands ✅

**Goal:** Upgrade previously shallow commands with richer data.

| # | Task | Status |
|---|------|--------|
| 8 | `/analyses` — Add `AnalysisModel.get_summary()`, parameters JSON, result table names | ✅ Done |
| 9 | `/parse` — Include metadata fields (creator, created, format_version) alongside counts | ✅ Done |
| 10 | `/help` — Document all commands with grouped categories | ✅ Done |

**What was done:** `/analyses` now shows type, inputs, result table count+names, and truncated parameters JSON. `/parse` includes metadata fields in the summary table. `/help` organizes commands into Core, Table, Analysis, and Data & Export groups.

---

## Phase 4: Expose raw/advanced data ✅

**Goal:** Surface `PrismDoc.raw_datasets` for power users.

| # | Task | Status |
|---|------|--------|
| 11 | `/raw <file>` — List all raw dataset IDs with titles | ✅ Done |
| 12 | `/raw <file> \| <id>` — Show full JSON of a specific raw dataset (truncated at 3KB) | ✅ Done |

**What was done:** Combined into a single handler with pipe-delimited syntax. List mode shows all dataset IDs with parsed titles. Detail mode does case-insensitive partial matching and renders JSON with ```` ```json ```` formatting. Content truncated at 3000 chars.

---

## Phase 5: Update manifest and infrastructure ✅

**Goal:** Keep Teams manifest and infrastructure in sync with all commands.

| # | Task | Status |
|---|------|--------|
| 13 | Update `appManifest/manifest.json` with all 12 command definitions | ✅ Done |
| 14 | Verify server boots, imports pass, all handlers respond | ✅ Done |
| 15 | Full end-to-end testing with Agents Playground | ✅ Done |

**What was done:** Manifest expanded from 6 to 12 commands. Server validated with health check (200 OK). All 13 commands tested — 15/15 pass.

---

## Gap Analysis (What Was Missing Before)

<!-- Note 3: A gap analysis compares "what exists" vs "what's needed" and
     identifies the delta.  This section shows that the prism_extractor
     library had rich capabilities (Pydantic models, wide-to-long transforms,
     raw dataset access) that were never exposed through the bot's command
     interface.  The gap analysis drove Phases 2-4: each gap became a task.  -->

### `analyze_prism.py` capabilities not in original agent:
1. Full metadata extraction (creator, created, format_version, extra fields)
2. CSV export to `analysis_output/*.csv`
3. JSON summary export (`summary.json`)
4. Analysis result tables with shape + data preview
5. Comprehensive single-command analysis pipeline

### Model methods never exposed:
- `TableModel.to_long_format()` — wide-to-long pandas melt
- `PrismDoc.get_table(sheet_id)` — lookup by sheet_id
- `PrismDoc.list_tables()` / `list_analyses()` — built-in list helpers
- `AnalysisModel.get_summary()` — returns type/inputs/results counts
- `AnalysisModel.parameters` — full parameters dict
- `AnalysisModel.result_tables` — result DataFrames from each analysis
- `PrismDoc.raw_datasets` — raw JSON dataset objects

### Constants/enums available (not yet surfaced in commands):
- `SheetTypes` — DATA_SHEET, FEN_GRAPH_SHEET, ANALYSIS_SHEET, RESULTS_SHEET, INFO_SHEET
- `DataFormats` — Y_REPLICATES, Y_SINGLE, Y_MEAN_SEM, XY_PAIRED, SURVIVAL
- `AnalysisTypes` — NONLINEAR_REGRESSION, T_TEST, ANOVA, SURVIVAL_ANALYSIS, CORRELATION

---

## Final Command Reference

| Command | Description |
|---------|-------------|
| `/help` | Show all commands with categories |
| `/files` | List available `.prism` files in `testing/` |
| `/analyze <file>` | Full analysis: metadata + tables + analyses + CSV/JSON export |
| `/parse <file>` | Parse file, show summary counts with metadata |
| `/metadata <file>` | Full DocumentMeta fields including Pydantic extras |
| `/export <file>` | Export all tables to CSV + summary.json |
| `/tables <file>` | List all data tables with shape and column preview |
| `/table <file> \| <name>` | Show specific table (first 10 rows, markdown) |
| `/long <file> \| <name>` | Show table in melted long format (first 15 rows) |
| `/analyses <file>` | List analyses with parameters and result table info |
| `/results <file> \| <name>` | Show result tables for a specific analysis |
| `/raw <file>` | List all raw dataset IDs with titles |
| `/raw <file> \| <id>` | Show specific raw dataset as JSON |

---

## Architecture

<!-- Note 4: The request flow below is a pipeline pattern:
     HTTP → JWT auth → SDK adapter → turn handler → parser → formatter.
     Each stage has a single responsibility.  The CloudAdapter handles the
     Bot Framework protocol (deserializing Activities, validating JWTs).
     AgentApplication provides the turn context (conversation state, user info).
     The command router in app.py maps the user's intent to prism_extractor
     calls.  This layered approach means you can swap any layer independently
     — e.g., replace aiohttp with FastAPI without touching the parser.  -->

```
User (Teams/Playground) 
  → POST /api/messages (aiohttp + JWT middleware)
    → CloudAdapter → AgentApplication[TurnState]
      → Command routing (on_message handler)
        → PrismParser(file).parse() → PrismDoc
          → doc.tables / doc.analyses / doc.metadata / doc.raw_datasets
        → Format as markdown → send_activity()
```

**Key files:**

| File | Role |
|------|------|
| `app.py` | Agent application — 20 AI tools, file consent cards, plot serving (~1700+ lines) |
| `start_server.py` | aiohttp server bootstrap, port 3978 |
| `analyze_prism.py` | Standalone script (logic integrated into app.py) |
| `prism_extractor/parser.py` | `PrismParser` — orchestrates extraction |
| `prism_extractor/extractors/data.py` | `DataExtractor` — table/DataFrame extraction |
| `prism_extractor/extractors/analysis.py` | `AnalysisExtractor` — analysis extraction |
| `prism_extractor/models/containers.py` | `PrismDoc`, `TableModel`, `AnalysisModel` dataclasses |
| `prism_extractor/models/parsers.py` | `DocumentMeta`, `AnalysisParameters` (Pydantic) |
| `prism_extractor/models/constants.py` | `SheetTypes`, `DataFormats`, `AnalysisTypes` enums |
| `appManifest/manifest.json` | Teams manifest (supportsFiles, bot identity) |
| `ai_agent.py` | Azure OpenAI gpt-4o agent — 20 tool functions (~1700 lines) |
| `prism_extractor/plotting/plotter.py` | PrismPlotter — raw/fitted/summary plot generation |

---

## Test Results (March 5, 2026)

**15/15 PASS** — All commands fully functional.

| # | Test | Result |
|---|------|--------|
| 1 | Welcome message (auto on connect) | ✅ |
| 2 | `/help` | ✅ |
| 3 | `/files` | ✅ |
| 4 | `/parse STUDY-Y` | ✅ |
| 5 | `/metadata STUDY-Y` | ✅ |
| 6 | `/tables STUDY-Y` | ✅ |
| 7 | `/table STUDY-Y \| Survival` | ✅ |
| 8 | `/long STUDY-Y \| Survival` | ✅ |
| 9 | `/analyses STUDY-Y` | ✅ |
| 10 | `/results STUDY-Y \| BEBEA5ED-...` | ✅ |
| 11 | `/raw STUDY-Y` (list all) | ✅ |
| 12 | `/raw STUDY-Y \| 12B78822-...` | ✅ |
| 13 | `/export STUDY-Y` | ✅ |
| 14 | `/analyze STUDY-Y` | ✅ |
| 15 | Fallback handler ("hello there") | ✅ |

---

## Decisions

<!-- Note 5: This "Decisions" section is an informal version of Architecture
     Decision Records (ADRs).  Each bullet captures a choice, its rationale,
     and sometimes the alternatives that were rejected.  "Inline vs import"
     is a classic tradeoff: importing is DRY but couples to the module's
     output format (print statements); inlining lets you control formatting
     for the Teams card context.  The 28KB Teams message limit is a real
     platform constraint that drives the truncation design.  -->

- **Inline vs. import `analyze_prism.py`**: Inlined the logic via helpers (`_export_tables`, `_metadata_block`) rather than importing — avoids coupling to print-based output
- **Export directory**: `analysis_output/` relative to `app.py`
- **Message length**: Teams ~28KB limit — large tables truncated (10-15 rows + `_cols_preview()`)
- **Auth**: `AgentAuthConfiguration(anonymous_allowed=True)` for local dev; production requires AAD app registration
- **Scope excluded**: Testing utility scripts (developer tools only)
- **File upload**: Implemented via Teams file consent cards in v4

---

## Known Issues

<!-- Note 6: Tracking known issues in the project plan (rather than only in
     a bug tracker) helps developers who read the plan understand current
     limitations.  "MemoryStorage is non-persistent" means conversation state
     is stored in a Python dict that resets when the server restarts — the
     Bot Framework recommends CosmosDB or Blob Storage for production.  The
     "unknown" analysis types indicate the parser's AnalysisTypes enum doesn't
     cover all Prism analysis formats yet.  -->

- Analysis types show as "unknown" — test prism file's analysis format not fully recognized by extractor
- `DocumentMeta` creator/created/format_version are `None` for the test file
- `MemoryStorage` is non-persistent — conversation state lost on restart
- For Azure deployment: replace `<<AAD_APP_CLIENT_ID>>` and `<<BOT_DOMAIN>>` placeholders in manifest.json

---

## Next Steps

- [ ] Azure deployment (App Service or Container Apps)
- [ ] AAD app registration for production auth
- [ ] File upload support (Azure Blob Storage integration)
- [ ] Persistent conversation memory (CosmosDB or Table Storage)
- [ ] Support for multiple `.prism` files / batch analysis
- [ ] Improve analysis type detection in `AnalysisExtractor`

---

## Phase 6: Teams Deployment & Prism File UX

**Goal:** Deploy the Prism Parser bot to Azure, enable users to attach `.prism` files directly in Teams chat, and optionally browse a shared SharePoint library. Publish to the org app store for organization-wide access.

### Target Users
- Entire organization (published to org app store)
- Azure subscription available
- SharePoint site with Prism files exists

### Azure Architecture

| Azure Service | Purpose |
|---|---|
| **App Service** (Python Linux, B1+) | Hosts the bot (aiohttp server) |
| **Azure Bot Service** | Teams channel registration + messaging endpoint |
| **Microsoft Entra ID** | App registration for bot identity + Graph API permissions |
| **Blob Storage** | Temporary storage for uploaded .prism files (24h auto-delete) |
| **Key Vault** | Stores APP_PASSWORD, Graph client secret, Blob connection string |
| **CosmosDB** *(Phase 10)* | Persistent conversation state + parsed file cache |

### User Experience (Fully Deployed)

**Flow A — Attach a File (Primary):**
1. User opens **Prism Parser** in Teams personal chat (or @mentions in group/channel)
2. User drags & drops a `.prism` file into the chat
3. Bot receives attachment metadata (Teams provides a `downloadUrl` to OneDrive for Business)
4. Bot downloads the file, runs `PrismParser(file).parse()` → `PrismDoc`
5. Bot responds with summary: file name, # of tables, # of analyses, metadata highlights
6. User issues follow-up commands: `/tables`, `/table Survival`, `/analyze`, `/export` — all operate on the already-parsed file, **no need to re-specify the filename**
7. Temp file cleaned up after 24h via Blob lifecycle policy

**Flow B — Browse SharePoint Library (Secondary):**
1. User types `/files`
2. Bot uses Microsoft Graph to list `.prism` files from a pre-configured SharePoint document library
3. Bot returns a numbered list of available files
4. User selects by name/number → bot downloads via Graph API → same parse + command flow

**Flow C — Paste SharePoint Link (Tertiary):**
1. User pastes a `*.sharepoint.com` link to a `.prism` file
2. Bot detects the URL, downloads via Graph sharing API → parse + command flow

### Phase 6a: Azure Infrastructure & Bot Registration

| # | Task | Status |
|---|------|--------|
| 16 | Create Entra ID app registration — add Bot Framework + Graph permissions (`Files.Read.All`, `Sites.Read.All`), generate client secret | ⬜ |
| 17 | Create Azure Bot Service — link to Entra app, set endpoint `https://<app>.azurewebsites.net/api/messages`, enable Teams channel | ⬜ |
| 18 | Create Azure App Service — Python 3.11+ Linux B1, startup: `python start_server.py`, env vars from Key Vault | ⬜ |
| 19 | Create Blob Storage — container `prism-uploads`, private access, 24h lifecycle delete | ⬜ |
| 20 | Create Key Vault — store all secrets, grant App Service managed identity `Key Vault Secrets User` role | ⬜ |
| 21 | Write Bicep IaC under `infra/` — `main.bicep`, `app-service.bicep`, `bot-service.bicep`, `storage.bicep`, `keyvault.bicep` | ⬜ |

### Phase 6b: File Attachment Handling in Bot Code

| # | Task | Status |
|---|------|--------|
| 22 | Update `manifest.json`: set `"supportsFiles": true`, replace `<<AAD_APP_CLIENT_ID>>` and `<<BOT_DOMAIN>>` | ✅ Done |
| 23 | Add file download logic to `app.py`: check `context.activity.attachments` for `.prism` files, download via `downloadUrl`, auto-parse, respond with summary | ✅ Done |
| 24 | Add conversation-scoped file state: store parsed `PrismDoc` per conversation, commands work without filename arg when file is active | ✅ Done |
| 25 | Add validation: reject non-`.prism` files, reject >50MB, handle corrupt files gracefully | ✅ Done |

### Phase 6c: SharePoint Integration

| # | Task | Status |
|---|------|--------|
| 26 | Add Graph client (`graph_client.py`): `azure-identity` + `msgraph-sdk`, app-only auth, `list_prism_files()` and `download_file()` | ⬜ |
| 27 | Update `/files` command: query SharePoint library via Graph, show combined list | ⬜ |
| 28 | Add SharePoint URL detection: detect `*.sharepoint.com` URLs in messages, download via Graph sharing API | ⬜ |

### Phase 6d: Teams App Package & Org Publishing

| # | Task | Status |
|---|------|--------|
| 29 | Finalize `manifest.json`: set valid IDs, `webApplicationInfo`, `validDomains`, proper icons | ⬜ |
| 30 | Create app package (.zip): manifest.json + color.png + outline.png; validate via Developer Portal | ⬜ |
| 31 | Publish to org app store: upload to Teams Admin Center → admin approves → org-wide availability | ⬜ |

### Phase 6e: Production Hardening

| # | Task | Status |
|---|------|--------|
| 32 | Remove `anonymous_allowed=True`: use proper JWT validation from Bot Framework | ⬜ |
| 33 | Add CosmosDB persistent state: replace `MemoryStorage()` — parsed files survive restarts | ⬜ |
| 34 | Add Application Insights: track command usage, parse times, errors, alerts | ⬜ |
| 35 | Secure secrets: remove `.env` from repo, all secrets via Key Vault managed identity references | ⬜ |

### Files to Create/Modify

| File | Action |
|------|--------|
| `app.py` | Add attachment detection in `on_message`, conversation file state, modify commands for active-file pattern |
| `start_server.py` | Port change for App Service (`$PORT` env var) |
| `appManifest/manifest.json` | `supportsFiles: true`, replace placeholders, add `webApplicationInfo` |
| `requirements.txt` | Add `azure-identity`, `msgraph-sdk`, `azure-storage-blob` |
| `.env` | Move to Key Vault; add to `.gitignore` |
| `infra/` *(new)* | Bicep IaC templates for all Azure resources |
| `graph_client.py` *(new)* | Microsoft Graph helper for SharePoint file listing/download |

### Deployment Decisions

- **Primary input**: Direct file attachment in Teams chat (Teams bot file API in personal scope; Graph API for channel/group scope)
- **SharePoint**: Secondary flow with app-only Graph permissions against a pre-configured library — no user SSO needed initially
- **Temp storage**: Blob Storage with 24h auto-delete lifecycle; small files (<10MB) can use in-memory `/tmp` processing
- **Deployment target**: Azure App Service (not Container Apps) — simpler, no Docker overhead
- **Publishing**: Org app store — requires Teams admin approval, not full Microsoft Store review
- **Scope excluded**: AI/LLM integration, natural language queries, multi-file batch processing

### Verification Checklist

- [ ] Attach `.prism` in Teams → bot auto-parses, returns summary
- [ ] Attach file → `/tables` (no filename) → lists tables from active file
- [ ] `/files` → lists SharePoint library → select file → parses successfully
- [ ] After `azd up`, send `/help` in Teams → verify response
- [ ] Attach `.txt` → rejected with friendly message
- [ ] Attach >50MB → rejected with size limit message
- [ ] Another org user installs from store → can attach and parse files
- [ ] JWT validation works without `anonymous_allowed=True`
- [ ] No plaintext secrets in App Service configuration — all via Key Vault
