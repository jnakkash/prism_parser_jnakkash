---
name: test-prism-file
description: 'Parse a .prism test file and validate extracted tables, analyses, and metadata against expected output.'
---

# Test Prism File

Parse a `.prism` file using the `prism_extractor` library and validate the extracted data. Use this for regression testing after modifying parsing logic.

## Workflow

### 1. Select a Test File

Test files live in `testing/`. Available files:

| File | Content |
|---|---|
| `File_E.prism` | T-cell activation analysis with multiple tables and curve fits |
| `File_G.prism` | Similar activation assay, different donor |
| `File_D.prism` | Stress test with edge cases |
| `File_C.prism` | QC analysis |
| `File_A.prism` | Repeat experiment |

If no file is specified, ask the user which one to test.

### 2. Parse and Validate

Run this validation script in the terminal from the `prism_parser-main/` directory:

```python
import sys
sys.path.insert(0, '.')
from prism_extractor.parser import PrismParser

filename = "testing/<filename>"
doc = PrismParser.parse(filename)

# --- Metadata ---
print(f"File: {filename}")
print(f"Creator: {doc.metadata.creator}")
print(f"Created: {doc.metadata.created}")
print(f"Format version: {doc.metadata.format_version}")

# --- Tables ---
print(f"\nTables ({len(doc.tables)}):")
for t in doc.tables:
    df = t.to_dataframe()
    print(f"  {t.name}: {df.shape[0]} rows × {df.shape[1]} cols")

# --- Analyses ---
print(f"\nAnalyses ({len(doc.analyses)}):")
for a in doc.analyses:
    print(f"  {a.name}: {a.analysis_type}")

# --- Raw datasets ---
print(f"\nRaw datasets: {len(doc.raw_datasets)}")
```

### 3. Check Results

Verify:
- [ ] Parse completes without exceptions
- [ ] `doc.metadata` has non-empty `creator` and `created` fields
- [ ] Table count matches expected (check against previous runs or `summary.json`)
- [ ] Each table's DataFrame has non-zero shape
- [ ] Analysis count and types match expected
- [ ] Column names are meaningful (not generic like `Column1`)

### 4. Run Existing Tests

```bash
cd prism_parser-main
pytest testing/test_prism_extractor.py -v
pytest testing/test_meaningful_names.py -v
pytest testing/test_table_names.py -v
```

All tests should pass. Report any failures with the full traceback.

### 5. Compare with Previous Output

If `analysis_output/summary.json` exists, compare current results:

```python
import json
with open("analysis_output/summary.json") as f:
    prev = json.load(f)
print(f"Previous tables: {prev.get('table_count')}")
print(f"Current tables: {len(doc.tables)}")
```

Flag any differences in table count, analysis count, or column names as potential regressions.

## Reference

- Parser entry point: [prism_extractor/parser.py](../../prism_extractor/parser.py)
- Test modules: [testing/test_prism_extractor.py](../../testing/test_prism_extractor.py), [testing/test_meaningful_names.py](../../testing/test_meaningful_names.py)
- Previous output: [analysis_output/](../../analysis_output/)
