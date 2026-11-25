<!-- markdownlint-disable-file -->

# Task Details: Sync Upstream prism_extractor + Update Teams Bot

## Research Reference

**Source Research**: #file:../research/20260409-sync-upstream-update-teams-bot-research.md

## Phase 1: Sync prism_extractor Models

### Task 1.1: Create `prism_extractor/models/results.py`

Create the new typed result models file matching upstream exactly.

- **Files**:
  - `prism_extractor/models/results.py` — CREATE new file
- **Content**: Port from upstream `dualitastx/prism_parser` main branch:
  - `ParameterResult(BaseModel)` — estimates, se, ci_lower, ci_upper (all List[float])
  - `GoodnessOfFit(BaseModel)` — r2, adj_r2, rmse, aicc, df (all Optional[float])
  - `DatasetFit(BaseModel)` — status, equation, parameters Dict[str, ParameterResult], goodness_of_fit
  - `NonlinearRegressionResults(BaseModel)` — overall_status, fits Dict[str, DatasetFit], SUMMARY_GROUP_ORDER ClassVar, _transform model_validator
  - `parse_results(analysis_class, raw_data)` → Tuple[Optional[BaseModel], Optional[str]]
  - `_REGISTRY` dict mapping "NONLINEAR_REGRESSION" → NonlinearRegressionResults
- **Success**:
  - `from prism_extractor.models.results import parse_results, NonlinearRegressionResults` works
- **Research References**:
  - #file:../research/20260409-sync-upstream-update-teams-bot-research.md (Lines 18-27) — results.py details

### Task 1.2: Update `prism_extractor/models/containers.py`

Update the dataclass containers to match upstream API.

- **Files**:
  - `prism_extractor/models/containers.py` — MODIFY
- **Changes**:
  1. **TableModel**: Add `prism_source: Optional[str] = None` field; rewrite `to_long_format()` to return x/y/dataset columns with NaN dropping and MultiIndex column handling
  2. **Add XYTableModel(TableModel)**: Empty subclass for XY tables
  3. **Add GroupedTableModel(TableModel)**: Override `to_long_format()` — renames RowTitles→group
  4. **Add OneWayTableModel(TableModel)**: Override `to_long_format()` — `reset_index(drop=True)`, no x column
  5. **AnalysisModel**: Add fields: `prism_source`, `metadata`, `results`, `raw_results`, `parse_error`; Add methods: `get_raw_results()`, `summary_df()`; Update `get_summary()` to include `parsed` and `parse_error`
  6. **PrismDoc**: Add `prism_source` field; Add methods: `concat()`, `summarize_all_analyses()`, `to_long_format()`
- **Success**:
  - `from prism_extractor.models.containers import XYTableModel, GroupedTableModel, OneWayTableModel` works
  - `AnalysisModel` has `summary_df()` method
  - `PrismDoc` has `to_long_format()` method
- **Research References**:
  - #file:../research/20260409-sync-upstream-update-teams-bot-research.md (Lines 29-66) — containers.py changes
- **Dependencies**:
  - Task 1.1 (results.py must exist for summary_df to reference typed results)

### Task 1.3: Update `prism_extractor/models/__init__.py`

Expand exports to include new types.

- **Files**:
  - `prism_extractor/models/__init__.py` — MODIFY
- **Changes**:
  - Add imports: `GroupedTableModel`, `OneWayTableModel`, `XYTableModel` from containers
  - Add imports: `GoodnessOfFit`, `NonlinearRegressionResults`, `parse_results` from results
  - Update `__all__` list
- **Success**:
  - `from prism_extractor.models import XYTableModel, parse_results` works
- **Research References**:
  - #file:../research/20260409-sync-upstream-update-teams-bot-research.md (Lines 68-69)

### Task 1.4: Update `prism_extractor/models/parsers.py`

Rename analysis_type field to analysisClass for upstream compatibility.

- **Files**:
  - `prism_extractor/models/parsers.py` — MODIFY
- **Changes**:
  - In `AnalysisParameters`: rename `analysis_type` → `analysisClass`
- **Success**:
  - `AnalysisParameters` has `analysisClass` field
- **Research References**:
  - #file:../research/20260409-sync-upstream-update-teams-bot-research.md (Lines 71-72)

## Phase 2: Sync prism_extractor Extractors + Parser

### Task 2.1: Update `prism_extractor/extractors/data.py`

Add table subclass factory method matching upstream.

- **Files**:
  - `prism_extractor/extractors/data.py` — MODIFY
- **Changes**:
  1. Update imports: add `GroupedTableModel`, `OneWayTableModel`, `XYTableModel`
  2. Add `_make_table(self, sheet_id, data, metadata, x_dataset_id, row_titles_dataset_id)` method
  3. In `_process_data_sheet()`: replace `TableModel(sheet_id=..., data=..., metadata=...)` with `self._make_table(...)`
- **Success**:
  - Tables are created as appropriate subclass (XYTableModel, GroupedTableModel, OneWayTableModel)
- **Research References**:
  - #file:../research/20260409-sync-upstream-update-teams-bot-research.md (Lines 74-79)
- **Dependencies**:
  - Task 1.2 (subclasses must exist), Task 1.3 (exports must include them)

### Task 2.2: Update `prism_extractor/extractors/analysis.py`

Major rewrite to support typed results, sheet metadata, and proper analysis titles.

- **Files**:
  - `prism_extractor/extractors/analysis.py` — MODIFY
- **Changes**:
  1. Add import: `from ..models.results import parse_results`
  2. Rewrite `_process_analysis()` to:
     a. Read `sheet.json` for title and inputDataSets
     b. Read `results.json` and call `parse_results()`
     c. Use `params.analysisClass` instead of `params.analysis_type`
     d. Set `metadata={"title": title}`
     e. Store `results`, `raw_results`, `parse_error` on AnalysisModel
     f. Use title as key in `document.analyses[title]` instead of `document.analyses[analysis_dir.name]`
- **Success**:
  - Analyses keyed by human-readable title instead of UUID
  - `analysis.results` is a typed model for NONLINEAR_REGRESSION analyses
  - `analysis.raw_results` stores the raw JSON
- **Research References**:
  - #file:../research/20260409-sync-upstream-update-teams-bot-research.md (Lines 81-93)
- **Dependencies**:
  - Task 1.1 (results.py), Task 1.2 (AnalysisModel new fields), Task 1.4 (analysisClass field)

### Task 2.3: Update `prism_extractor/parser.py`

Add prism_source tracking after parse.

- **Files**:
  - `prism_extractor/parser.py` — MODIFY
- **Changes**:
  - After `analysis_extractor._extract_analyses(document)`, add:
    `python
    document.prism_source = self.prism_file.name
    for table in document.tables.values():
        table.prism_source = self.prism_file.name
    for analysis in document.analyses.values():
        analysis.prism_source = self.prism_file.name
    `
- **Success**:
  - `doc.prism_source` returns the filename after parsing
- **Research References**:
  - #file:../research/20260409-sync-upstream-update-teams-bot-research.md (Lines 73-74)

### Task 2.4: Update `prism_extractor/__init__.py`

Add PrismPlotter export (conditional import to avoid hard dependency on matplotlib/seaborn).

- **Files**:
  - `prism_extractor/__init__.py` — MODIFY
- **Changes**:
  - Note: PrismPlotter requires matplotlib/seaborn which may not be in requirements.txt. Skip PrismPlotter export for now to avoid import errors on Azure. Only add it if plotting deps are available.
- **Success**:
  - Package imports cleanly without matplotlib installed

## Phase 3: Update app.py for Compatibility + New Tools

### Task 3.1: Fix `tool_show_long_format()` for new column format

The upstream `to_long_format()` now returns columns named `x`, `y`, `dataset` instead of `variable`, `value`. The tool function just calls `.head(15).to_markdown()` which will display whatever columns exist, so this may work as-is. But the descriptive text should be updated.

- **Files**:
  - `app.py` — MODIFY `tool_show_long_format()`
- **Changes**:
  - The function already calls `long_df.head(15).to_markdown()` which is column-agnostic
  - Update the preview description text if desired
- **Success**:
  - `tool_show_long_format()` displays x/y format data correctly

### Task 3.2: Update `tool_list_analyses()` for new AnalysisModel API

Upstream AnalysisModel now has `metadata`, `results`, `parse_error`. The `get_summary()` returns `parsed` and `parse_error`. Update display.

- **Files**:
  - `app.py` — MODIFY `tool_list_analyses()`
- **Changes**:
  - Show analysis title from `analysis.metadata.get("title", aname)`
  - Show parsed status from `s.get("parsed", False)`
  - Show parse error from `s.get("parse_error")` if present
  - Handle case where `analysis.parameters` may be empty dict (not removed, but changed)
- **Success**:
  - Analysis listing shows parsed/unparsed status
  - No errors when accessing new fields

### Task 3.3: Add `tool_show_analysis_summary()` function

New tool that calls `analysis.summary_df()` and renders it as markdown.

- **Files**:
  - `app.py` — ADD new function
- **Implementation**:
  `python
  def tool_show_analysis_summary(filename: str, analysis_name: str) -> str:
      path = PRISM_FILES_DIR / filename
      if not path.is_file():
          return f"File not found: **{filename}**"
      _, doc, _ = _parse_file(path)
      if not doc.analyses:
          return "No analyses found in this file."
      matched = _find_analysis(doc, analysis_name)
      if not matched:
          return f"Analysis **{analysis_name}** not found. Available: {', '.join(doc.list_analyses())}"
      aname, aobj = matched
      summary = aobj.summary_df()
      if summary.empty:
          return f"Analysis **{aname}** has no typed results (only supported for nonlinear regression currently)."
      # Flatten MultiIndex columns for display
      summary.columns = [f"{g}/{n}" for g, n in summary.columns]
      preview = summary.to_markdown()
      return f"**Analysis Summary: {aname}**\n\n{preview}"
  `
- **Success**:
  - `tool_show_analysis_summary("file.prism", "analysis_name")` returns markdown table of fit parameters
  - Returns graceful message if analysis has no typed results

### Task 3.4: Update `TOOL_REGISTRY` and `_CODE_MAP`

Register new tool and add new source modules.

- **Files**:
  - `app.py` — MODIFY `TOOL_REGISTRY` dict and `_CODE_MAP` dict
- **Changes**:
  - Add to `TOOL_REGISTRY`: `"show_analysis_summary": tool_show_analysis_summary`
  - Add to `_CODE_MAP`: `"models_results": "prism_extractor/models/results.py"`
- **Success**:
  - `TOOL_REGISTRY["show_analysis_summary"]` is callable
  - `tool_show_source_code("models_results")` returns results.py source

### Task 3.5: Add `/summary` slash command to legacy fallback router

Add slash command handling for the new analysis summary tool.

- **Files**:
  - `app.py` — MODIFY `on_message()` legacy fallback section
- **Changes**:
  - Add elif for `/summary <file> | <analysis_name>` that calls `tool_show_analysis_summary`
- **Success**:
  - `/summary file.prism | analysis_name` returns analysis summary table

## Phase 4: Update ai_agent.py

### Task 4.1: Add `show_analysis_summary` tool schema

Add the JSON schema for the new tool to the TOOLS list.

- **Files**:
  - `ai_agent.py` — MODIFY `TOOLS` list
- **Changes**:
  - Add new tool definition:
    `python
    {
        "type": "function",
        "function": {
            "name": "show_analysis_summary",
            "description": "Show a summary of curve-fit results for a specific analysis, including parameter estimates, standard errors, confidence intervals, and goodness-of-fit statistics (R², RMSE, AICc). Currently supports nonlinear regression analyses.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string", "description": "Name of the .prism file."},
                    "analysis_name": {"type": "string", "description": "Name of the analysis (case-insensitive)."},
                },
                "required": ["filename", "analysis_name"],
            },
        },
    }
    `
- **Success**:
  - TOOLS list has 14 entries (was 13)

### Task 4.2: Update system prompt with new capabilities and routing

Update the system prompt to mention analysis summary capability and add routing entry.

- **Files**:
  - `ai_agent.py` — MODIFY `SYSTEM_PROMPT`
- **Changes**:
  1. Add row to routing table: `| Show curve-fit / regression summary | show_analysis_summary |`
  2. Mention in tool-mode section that curve-fit summaries are available
- **Success**:
  - System prompt includes analysis summary in routing table
  - AI agent routes "show me the curve fit results" to `show_analysis_summary`

## Phase 5: Verify

### Task 5.1: Run import check and basic parsing test

Verify all imports work and the parsing pipeline still functions.

- **Files**: No file changes — terminal commands only
- **Commands**:
  - `python -c "from prism_extractor.models.results import parse_results; print('results OK')"`
  - `python -c "from prism_extractor.models.containers import XYTableModel, GroupedTableModel, OneWayTableModel; print('subclasses OK')"`
  - `python -c "from prism_extractor import PrismParser; print('package OK')"`
  - `python -c "from app import TOOL_REGISTRY; print(f'Tools: {len(TOOL_REGISTRY)}')"`
- **Success**:
  - All imports succeed
  - TOOL_REGISTRY shows 14 tools

## Dependencies

- Python 3.10+ with pandas >=1.5.0, pydantic >=2.0.0

## Success Criteria

- All prism_extractor imports succeed
- 14 tool functions registered (was 13)
- Existing tool functions produce same output
- New analysis summary tool returns curve-fit data
- AI agent system prompt includes new routing
