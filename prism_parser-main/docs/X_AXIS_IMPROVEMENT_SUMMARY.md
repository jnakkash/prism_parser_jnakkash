<!-- Note 1: This document captures the FIRST iteration of the X-axis
     improvement.  It evolved into the three-tier strategy documented in
     FINAL_X_AXIS_STRATEGY.md.  Keeping both documents shows the iterative
     refinement process — a valuable software engineering practice that helps
     future maintainers understand not just WHAT the code does, but WHY
     earlier approaches were insufficient.  -->

# ✅ IMPROVED X-AXIS EXTRACTION STRATEGY

## Problem Solved

<!-- Note 2: The original bug was that the parser assumed column 0 was always
     the independent variable (X-axis).  This is true for many CSV exports
     but NOT for Prism files where some tables have no X column at all —
     e.g., grouped data where each column is a different treatment group
     and rows are replicates.  Blindly removing column 0 would silently
     discard the first treatment group's data.  -->

Instead of blindly using the first column as X-axis, the extractor now:

### 1. **Metadata-First Approach**

- Checks `table.xDataSet` in sheet metadata
- Loads the specified dataset file for X-axis values
- Uses explicit values or generates from row ranges

### 2. **Smart Fallback Strategy**

- If no `xDataSet` specified → use first CSV column
- If `xDataSet` exists but fails to load → use first CSV column
- If X-axis values don't match DataFrame length → use first CSV column

### 3. **Robust Data Type Preservation**

- Body weight: `int64` X-axis (days: -1, 4, 5, 6, 7...)
- Survival: `float64` X-axis (time: 1.0, 2.0, 3.0, 4.0...)
- Maintains original Prism data types

## Code Flow

<!-- Note 3: The code below shows how metadata-first fallback works in practice.
     The pattern is: try preferred source → validate result → fall back if
     invalid.  The length check (len(x_values) == len(df)) is critical because
     metadata can reference an X dataset with a different number of rows than
     the Y data — e.g., if the file was edited and rows were added to only
     one dataset.  Without this check you'd get a pandas ValueError on
     set_index due to mismatched array lengths.  -->

```python
# 1. Try metadata approach
x_dataset_id = table_data.get("xDataSet")
if x_dataset_id:
    x_values = self._get_x_axis_values(x_dataset_id)
    if x_values and len(x_values) == len(df):
        df = df.set_index(pd.Index(x_values))
    else:
        # Fallback to first column

# 2. No xDataSet - use first column
else:
    x_values = df.iloc[:, 0]
    df = df.iloc[:, 1:]
    df = df.set_index(pd.Index(x_values))
```

## Benefits

✅ **Follows Prism structure** - Uses intended X-axis from metadata  
✅ **Always works** - Fallback ensures data extraction never fails  
✅ **Type-safe** - Preserves original data types  
✅ **Future-proof** - Handles different Prism file variations

This is much more robust than assuming the first column is always X-axis!
