<!-- Note 1: This docs/ folder follows the "Architecture Decision Records" (ADR)
     pattern — each file captures a specific design decision with context,
     rationale, and implementation details.  This is a lightweight form of
     ADR that focuses on the technical summaries rather than the full ADR
     template (status, consequences, alternatives considered).  -->

# Documentation

This folder contains development documentation and implementation summaries.

## Files

### `MEANINGFUL_NAMES_SUMMARY.md`

<!-- Note 2: The UUID-to-name mapping problem is common in XML-based file formats.
     GraphPad Prism internally uses UUIDs as unique identifiers for each data
     sheet, but the user-facing names are stored in a separate metadata map
     (sheetAttributesMap).  Without this mapping, exported data would show
     identifiers like "a1b2c3d4-..." instead of "Body Weight" or "CD25+".  -->

Summary of implementing meaningful table names as dictionary keys instead of cryptic UUIDs. Documents the complete process of extracting table names from `document.json` `sheetAttributesMap`.

### `X_AXIS_IMPROVEMENT_SUMMARY.md`

Details the improvement from always using the first column as X-axis to a metadata-driven approach that checks `xDataSet` information in sheet metadata.

### `FINAL_X_AXIS_STRATEGY.md`

<!-- Note 3: The three-tier strategy below is a classic "progressive fallback"
     pattern — try the most precise source first, then fall back to heuristics,
     then to a safe default.  This pattern is common in parsers that must handle
     files from different software versions where metadata may or may not be
     present.  The "protect data integrity" fallback means: if in doubt, keep
     all columns as data rather than risk misidentifying one as the X-axis.  -->

Documents the final three-tier X-axis detection strategy:

1. **Metadata First** - Use `xDataSet` when available
2. **Smart Detection** - Analyze first column characteristics
3. **Default Index** - Safe fallback to protect data integrity

<!-- Note 4: These three strategy documents together tell the story of iterative
     refinement — a common software engineering pattern where you start with the
     simplest solution (first column = X), discover edge cases (some files have
     no X column), add metadata-driven detection, and finally generalize into a
     robust multi-tier strategy.  Documenting this evolution helps future
     maintainers understand why the code has fallback logic.  -->

These documents capture the key architectural decisions and improvements made to the Prism extractor during development.
