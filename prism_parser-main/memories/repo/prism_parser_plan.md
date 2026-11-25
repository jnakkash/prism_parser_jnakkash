# Prism Parser — Implementation Plan & History

## Status: Phases 1-6b COMPLETE, Phase 7 NOT STARTED

Full plan file: `prism_parser-main/plan.md` (~400+ lines)

## Phase Summary
- **Phase 1** ✅ — Integrated analyze_prism.py as `/analyze` command
- **Phase 2** ✅ — Added `/metadata`, `/export`, `/results`, `/long` commands
- **Phase 3** ✅ — Enriched `/analyses`, `/parse`, `/help` with detail
- **Phase 4** ✅ — Added `/raw` list and `/raw detail` for raw_datasets
- **Phase 5** ✅ — Updated manifest.json, full E2E testing (15/15 pass)
- **Phase 6** ✅ — AI-powered interactive agent (Azure OpenAI function calling, 20 tools, 5/5 NL pass)
- **Phase 6b** ✅ — System prompt redesign (balanced two-mode, 8/8 pass)
- **Phase 6c** ✅ — Teams file upload/download support (3/3 pass)
- **Phase 6d** ✅ — Plotting tools (plot_raw, plot_fitted, plot_summary) + inline image serving
- **Phase 6e** ✅ — Export tools (export_analyses, export_long) + file consent card delivery
- **Phase 6f** ✅ — Merge files tool + code awareness (show_source_code)
- **Phase 7** 🔲 — Teams org-wide deployment (Admin Center, Graph API SharePoint, Blob Storage)

## Key Implementation Decisions
- Inlined analyze_prism.py logic via helpers instead of importing module
- Command routing via if/elif chain on lowered text in on_message handler
- Case-insensitive matching for tables, analyses, raw datasets
- `tool_choice="auto"` (tested "required" — too aggressive for greetings)
- _CODE_MAP has 12 module entries for show_source_code tool
- Slash commands bypass AI entirely — direct dispatch for determinism
- Plotting uses dual backends (seaborn for static, plotly for interactive)
- File consent card protocol for Teams CSV export delivery
- asyncio.to_thread() bridges sync OpenAI SDK to async aiohttp

## Phase 7 Design (Not Started)
- Target: Org-wide deployment via Teams Admin Center app store
- Azure: App Service (B1+), Bot Service, Entra ID, Blob Storage (24h temp), Key Vault, CosmosDB (future)
- Primary UX: User attaches .prism file → auto-parse → follow-up commands
- Secondary UX: `/files` browses SharePoint via Graph API (Files.Read.All, Sites.Read.All)
- Tertiary UX: Paste SharePoint URL → bot detects and downloads
- New files: infra/*.bicep, graph_client.py
