---
applyTo: ".copilot-tracking/changes/20260409-sync-upstream-update-teams-bot-changes.md"
---

<!-- markdownlint-disable-file -->

# Task Checklist: Sync Upstream prism_extractor + Update Teams Bot

## Overview

Sync the local `prism_extractor` package with upstream `dualitastx/prism_parser` changes (new typed results, table subclasses, plotting, prism_source tracking), then update `app.py` and `ai_agent.py` to expose new capabilities in the Teams bot.

## Objectives

- Sync all prism_extractor core changes from upstream without breaking existing functionality
- Update app.py tool functions for API compatibility and new features
- Update ai_agent.py tool schemas and system prompt for new capabilities
- Ensure the Teams bot deployment works with all changes

## Research Summary

### Project Files

- prism_extractor/models/containers.py — Core data model (needs new subclasses, fields, methods)
- prism_extractor/models/results.py — NEW: typed analysis result models
- prism_extractor/extractors/analysis.py — Needs typed results support
- app.py — Teams bot with 13 tool functions (needs compatibility fixes + new tools)
- ai_agent.py — Azure OpenAI function-calling (needs new tool schemas + prompt update)

### External References

- #file:../research/20260409-sync-upstream-update-teams-bot-research.md — Full diff analysis
- GitHub: dualitastx/prism_parser (main branch) — upstream source of truth

## Implementation Checklist

### [ ] Phase 1: Sync prism_extractor Models

- [ ] Task 1.1: Create `prism_extractor/models/results.py`
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 7-28)

- [ ] Task 1.2: Update `prism_extractor/models/containers.py`
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 30-78)

- [ ] Task 1.3: Update `prism_extractor/models/__init__.py`
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 80-95)

- [ ] Task 1.4: Update `prism_extractor/models/parsers.py`
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 97-106)

### [ ] Phase 2: Sync prism_extractor Extractors + Parser

- [ ] Task 2.1: Update `prism_extractor/extractors/data.py`
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 108-125)

- [ ] Task 2.2: Update `prism_extractor/extractors/analysis.py`
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 127-165)

- [ ] Task 2.3: Update `prism_extractor/parser.py`
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 167-183)

- [ ] Task 2.4: Update `prism_extractor/__init__.py`
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 185-193)

### [ ] Phase 3: Update app.py for Compatibility + New Tools

- [ ] Task 3.1: Fix `tool_show_long_format()` for new column format
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 195-210)

- [ ] Task 3.2: Update `tool_list_analyses()` for new AnalysisModel API
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 212-232)

- [ ] Task 3.3: Add `tool_show_analysis_summary()` function
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 234-262)

- [ ] Task 3.4: Update `TOOL_REGISTRY` and `_CODE_MAP`
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 264-283)

- [ ] Task 3.5: Add `/summary` slash command to legacy fallback router
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 285-298)

### [ ] Phase 4: Update ai_agent.py

- [ ] Task 4.1: Add `show_analysis_summary` tool schema
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 300-327)

- [ ] Task 4.2: Update system prompt with new capabilities and routing
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 329-350)

### [ ] Phase 5: Verify

- [ ] Task 5.1: Run import check and basic parsing test
  - Details: .copilot-tracking/details/20260409-sync-upstream-update-teams-bot-details.md (Lines 352-362)

## Dependencies

- Python 3.10+ with pandas, pydantic v2
- Microsoft 365 Agents SDK v0.8.0 (already installed)
- Azure OpenAI SDK (already installed)
- Upstream dualitastx/prism_parser repo (read-only reference)

## Success Criteria

- All prism_extractor imports succeed without errors
- Existing 13 tool functions continue to work
- New `show_analysis_summary` tool exposed in both AI agent and slash commands
- System prompt routes new analysis summary queries correctly
- `_CODE_MAP` includes new modules for source code introspection
- Bot can be deployed to Azure App Service / Teams without changes
