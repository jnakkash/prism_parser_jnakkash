<!-- Note 1: This document describes the final iteration of the X-axis detection
     algorithm — the result of two rounds of refinement (see X_AXIS_IMPROVEMENT_SUMMARY.md
     for the first iteration).  The "three-tier" approach is a common pattern in
     data parsing called "progressive fallback" or "strategy chain" — you try
     the most reliable source first and cascade to less reliable methods only
     when the preferred source is unavailable.  -->

# ✅ FINAL SMART X-AXIS STRATEGY

## Three-Tier Approach

### 1. **Metadata First** (Most Reliable)

<!-- Note 2: xDataSet is a field inside each sheet's metadata in the .prism file.
     When present, it contains an ID referencing a separate dataset within the
     file that holds X-axis values.  This is the most trustworthy source because
     it reflects the original author's intent in GraphPad Prism — they explicitly
     designated which dataset is the independent variable.  -->

```python
x_dataset_id = table_data.get("xDataSet")
x_values = self._get_x_axis_values(x_dataset_id)
if x_values and len(x_values) == len(df):
    df = df.set_index(pd.Index(x_values))
```

### 2. **Smart Detection** (Safe Fallback)

<!-- Note 3: The three heuristics (numeric + monotonic + unique) approximate what
     a human would check when looking at a table: "does the first column look
     like an independent variable?"  Monotonic increasing means values go up
     (like time points 1, 2, 3, 5, 7...).  Uniqueness rules out repeated
     measurements.  If any check fails, we skip to the safe default rather
     than risk misinterpreting Y-data (dependent variable) as X-data.  -->

```python
elif self._is_first_column_x_axis(df):
    # Only use first column if it looks like X-axis:
    # - Numeric data
    # - Monotonic increasing
    # - Unique values
    x_values = df.iloc[:, 0]
    df = df.iloc[:, 1:]
    df = df.set_index(pd.Index(x_values))
```

### 3. **Default Index** (Data Protection)

<!-- Note 4: Using a RangeIndex (0, 1, 2, ...) is the "do no harm" option.
     In data science, it's almost always better to preserve all columns as
     data and let the user specify the X-axis later, rather than guess wrong
     and silently discard a data column by turning it into an index.  This
     principle — "when in doubt, don't transform" — protects data integrity
     at the cost of a less pretty default display.  -->

```python
else:
    # Don't corrupt data - use sequential index
    df.index = pd.RangeIndex(start=0, stop=len(df), name="Row")
```

## Results

- **GVHD Score**: Smart detection worked → X-axis: [6, 8, 10, 13, 15...]
- **Other tables**: Default index used → X-axis: [0, 1, 2, 3, 4...]

## Benefits

✅ **Never corrupts data** - Won't treat Y-data as X-axis  
✅ **Follows metadata when available** - Uses intended Prism structure  
✅ **Smart about CSV structure** - Detects obvious X-axis patterns  
✅ **Always produces valid DataFrames** - Default index ensures success

Perfect balance of intelligence and safety!
