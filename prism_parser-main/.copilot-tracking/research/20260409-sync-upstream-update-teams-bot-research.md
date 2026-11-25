<!-- markdownlint-disable-file -->

# Research: Sync Upstream prism_extractor + Update Teams Bot

## Date: 20260409

## Source Repos

- **Upstream (read-only):** dualitastx/prism_parser (main branch)
- **Local workspace:** dualitastx/prism_parser_JN (version-three branch)
- **Upstream has Teams bot?** No — upstream is the pure library
- **Local has Teams bot?** Yes — pp.py, i_agent.py, config.py, start_server.py

---

## Upstream Changes vs Local prism_extractor

### 1. NEW FILE: prism_extractor/models/results.py

Typed result models for analysis outputs:

- `ParameterResult(BaseModel)` — fitted estimates, SE, CI per parameter
- `GoodnessOfFit(BaseModel)` — R², adj R², RMSE, AICc, df
- `DatasetFit(BaseModel)` — per-dataset curve-fit: status, equation, parameters, GoF
- `NonlinearRegressionResults(BaseModel)` — overall status + Dict[str, DatasetFit] fits
  - Has `SUMMARY_GROUP_ORDER` ClassVar for column ordering
  - `_transform` model_validator converts UUID-keyed raw JSON to clean structure
- `parse_results(analysis_class, raw_data)` — dispatcher: returns `(model, None)` or `(None, error)`
- `_REGISTRY: Dict[str, type]` — maps `"NONLINEAR_REGRESSION"` → `NonlinearRegressionResults`

### 2. UPDATED: prism_extractor/models/containers.py

#### TableModel changes:
- **New field:** `prism_source: Optional[str] = None`
- **`to_long_format()` rewritten:** returns columns `x, y, dataset` (was `variable, value`); handles MultiIndex columns by splitting into separate level columns; drops NaN rows; resets index

#### NEW subclasses:
- `XYTableModel(TableModel)` — XY table with numeric X axis (inherits `to_long_format`)
- `GroupedTableModel(TableModel)` — categorical row titles; overrides `to_long_format()` (renames RowTitles→group)
- `OneWayTableModel(TableModel)` — no X axis; overrides `to_long_format()` (`reset_index(drop=True)`)

#### AnalysisModel changes:
- **New fields:** `prism_source: Optional[str] = None`, `metadata: Dict[str, Any]`, `results: Optional[Any] = None`, `raw_results: Optional[dict] = None`, `parse_error: Optional[str] = None`
- **New methods:** `get_raw_results()` → raw dict; `summary_df()` → MultiIndex DataFrame with groups (info, estimate, se, ci, gof)
- **`get_summary()` changed:** now returns `parsed` (bool) and `parse_error` keys in addition to old keys

#### PrismDoc changes:
- **New field:** `prism_source: Optional[str] = None`
- **New methods:**
  - `concat(docs, labels)` — merge multiple PrismDocs
  - `summarize_all_analyses()` → concatenated summary_df for all analyses
  - `to_long_format()` → concatenated long-format of all tables with prism_source/table_source columns

### 3. UPDATED: prism_extractor/models/__init__.py

Now exports: `GroupedTableModel`, `OneWayTableModel`, `XYTableModel`, `GoodnessOfFit`, `NonlinearRegressionResults`, `parse_results`

### 4. UPDATED: prism_extractor/models/parsers.py

`AnalysisParameters`: field renamed from `analysis_type` to `analysisClass`

### 5. UPDATED: prism_extractor/parser.py

Now sets `prism_source` on document, all tables, and all analyses after parsing:
`python
document.prism_source = self.prism_file.name
for table in document.tables.values():
    table.prism_source = self.prism_file.name
for analysis in document.analyses.values():
    analysis.prism_source = self.prism_file.name
`

### 6. UPDATED: prism_extractor/extractors/data.py

- New imports: `GroupedTableModel`, `OneWayTableModel`, `XYTableModel`
- New method: `_make_table(sheet_id, data, metadata, x_dataset_id, row_titles_dataset_id)` — returns appropriate TableModel subclass
- `_process_data_sheet()`: uses `_make_table()` instead of directly creating `TableModel`

### 7. UPDATED: prism_extractor/extractors/analysis.py

Major rewrite of `_process_analysis()`:
- Now reads `sheet.json` for title and `inputDataSets`
- Now reads `results.json` and calls `parse_results()` for typed results
- Stores `metadata={"title": title}`, `results`, `raw_results`, `parse_error` on AnalysisModel
- Uses `params.analysisClass` instead of `params.analysis_type`
- Uses `title` as key in `document.analyses` instead of `analysis_dir.name`

### 8. NEW PACKAGE: prism_extractor/plotting/

- `PrismPlotter` class with seaborn/plotly backends
- Methods: `plot_raw()`, `plot_fitted()`, `plot_analysis_summary()`
- Helper: `curves.py` for `generate_predicted()`, `hue_col()`

### 9. UPDATED: prism_extractor/__init__.py

Now imports and exports `PrismPlotter`

---

## Impact Analysis on app.py

### Compatibility Issues (MUST FIX):
1. `tool_show_long_format()` uses `tobj.to_long_format()` — return columns changed from `variable,value` to `x,y,dataset`
2. `tool_list_analyses()` references `analysis.parameters` — upstream AnalysisModel stores params differently (analysis_type via metadata, parameters separate)
3. `analysis.get_summary()` returns `parsed` and `parse_error` keys that local code doesn't display
4. Local `AnalysisParameters.analysis_type` renamed to `analysisClass` in upstream

### New Capabilities to Expose via Tools:
1. **Show analysis summary** — `analysis.summary_df()` → curve-fit parameters, R², SE, CI as markdown table
2. **Show raw analysis results** — `analysis.get_raw_results()` → JSON of curve-fit output
3. **Aggregate long format** — `doc.to_long_format()` → all tables in tidy format
4. **All analyses summary** — `doc.summarize_all_analyses()` → combined summary across all analyses
5. **Source code map** — add `models_results` and `plotting` modules to `_CODE_MAP`

---

## Impact Analysis on ai_agent.py

### Tool Schema Updates:
- Add `show_analysis_summary` tool definition
- Update `show_long_format` description to mention x/y column names
- Update `list_analyses` to surface parsed/unparsed status

### System Prompt Updates:
- Add routing for `show_analysis_summary`
- Mention typed analysis results capability
- Update export file delivery section if needed

---

## Files to Modify (Local Workspace)

### Phase 1: Sync prism_extractor from upstream
1. `prism_extractor/models/results.py` — CREATE (new file)
2. `prism_extractor/models/containers.py` — UPDATE (add subclasses, new fields, new methods)
3. `prism_extractor/models/__init__.py` — UPDATE (new exports)
4. `prism_extractor/models/parsers.py` — UPDATE (analysis_type → analysisClass)
5. `prism_extractor/parser.py` — UPDATE (set prism_source)
6. `prism_extractor/extractors/data.py` — UPDATE (new imports, _make_table)
7. `prism_extractor/extractors/analysis.py` — UPDATE (typed results, sheet.json, title key)
8. `prism_extractor/__init__.py` — UPDATE (export PrismPlotter if plotting added)

### Phase 2: Update app.py
1. Fix `tool_show_long_format()` for new column format
2. Update `tool_list_analyses()` to show parsed/unparsed status and metadata title
3. Add `tool_show_analysis_summary()` function
4. Add entry to `TOOL_REGISTRY`
5. Update `_CODE_MAP` with new modules
6. Add slash command for `/summary`

### Phase 3: Update ai_agent.py
1. Add `show_analysis_summary` tool definition to `TOOLS[]`
2. Update system prompt routing table
3. Update system prompt capabilities description

---

## External References

- Upstream repo: https://github.com/dualitastx/prism_parser (main branch, read-only)
- Microsoft 365 Agents SDK v0.8.0 for Python
- Azure OpenAI function-calling API (2024-12-01-preview)
