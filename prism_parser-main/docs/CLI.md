<!-- Note 1: This CLI is built with the click library (click.palletsprojects.com),
     a popular Python framework for building command-line tools.  Click provides
     argument parsing, help text generation, subcommand grouping, and type
     validation with minimal boilerplate.  The "prism" command is registered as
     a console_scripts entry point in pyproject.toml, which means pip creates
     a system executable that calls cli.py's main() function.  -->

# prism CLI Reference

Command-line interface for extracting, exporting, and visualizing GraphPad Prism data.

## Installation

<!-- Note 2: "pip install -e ." performs an editable (development) install.
     The -e flag creates a symlink in site-packages pointing to your source
     directory.  This means you can edit the code and immediately see changes
     without reinstalling.  For production use, "pip install ." (without -e)
     copies files into site-packages.  The "." refers to the current directory
     which must contain a pyproject.toml or setup.py.  -->

```bash
pip install -e .
```

The `prism` command is then available on your `PATH`.

## Teams workflow equivalents

Teams exposes `/inventory`, `/curve`, `/review`, `/confirm-analysis` and
`/analysis-output` in chat. These commands use owned uploads and signed
downloads. For syntax, review settings and CSV fields, see the
[Teams workflow examples](../README.md#review-prism-projects-in-teams).

The standalone CLI uses local paths. Use `prism info experiment.prism` to
check a project, `prism export-tables` for its original data tables, and
`prism export-analyses` for extracted analysis results. For scripted
saved-model queries, use the Python library directly:

```python
from prism_extractor import PrismParser, curve_lookup

doc = PrismParser("experiment.prism").parse()
curve_lookup(doc, "dose-y", analysis="fit-analysis", ecx=[20, 50]).to_csv(
    "saved-curve-query.csv", index=False
)
```

The ECx input is a percentage of the saved Bottom-to-Top response range.
Inferred X values are unlogged concentrations. Preserve the `unit_status`
and `extrapolated` fields when using that output downstream.

---

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | Unexpected error (printed without a traceback) |
| 2 | Invalid arguments or file not found |
| 3 | Invalid archive or malformed document |
| 4 | Unsupported operation |
| 5 | Export error (for example an existing file without `--overwrite`) |

Errors print one line to stderr: `prism: error [<code>]: <message>`.

### Intake report and `--strict`

After parsing, every command prints skipped-input records to stderr as `prism: <level> [<code>]: <message> (<sheet or file>)` for errors and warnings. `layout_inferred` warnings are combined into one line. stdout is unchanged. Add `--strict` to `info`, `list-tables`, `list-analyses`, `export-tables`, `export-analyses`, `export-long`, `plot` or `merge` to exit with code 3 when any input was skipped.

### Run manifest: `--manifest PATH`

`export-tables`, `export-analyses`, `export-long`, `plot` and `merge` accept `--manifest PATH`. After a successful run (exit code 0) the command writes a JSON record of the run to `PATH`:

| Key | Content |
|---|---|
| `parser_version` | `prism_extractor.__version__` |
| `command` | The command name, for example `export-long` |
| `inputs` | One entry per input file: `name` (file name only), `sha256`, `size` in bytes |
| `options` | The command options, without file and folder paths |
| `counts` | Per input file: `name`, `tables`, `analyses`, `datasets`, `fits` |
| `warnings` | The intake report: `source_file`, `level`, `code`, `sheet_id`, `uid` (messages are left out because they can hold temporary folder paths) |
| `outputs` | Names of the files written, sorted |

The manifest holds no measurement values and no folder paths. Keys are sorted, so the same inputs and options give the same manifest in any output folder. A failed run (nonzero exit code) writes no manifest, so an earlier manifest file at `PATH` stays unchanged. A manifest path that is also one of the run's output files is refused with exit code 5 (`export_error`).

```bash
prism export-long data.prism --output out/long.csv --manifest out/run.json
```

---

## Commands

### `info`

Print a quick summary of a Prism file's contents.

```bash
prism info <file>
```

**Example**
```bash
prism info experiment.prism
# tables: 3
# analyses: 2
# datasets: 8
# creator: GraphPad Prism 10
```

---

### `list-tables`

List the table keys of all data tables in a Prism file (not sheet IDs; use these keys with other commands).

```bash
prism list-tables <file>
```

**Example**
```bash
prism list-tables experiment.prism
# Sheet1
# Sheet2
```

---

### `list-analyses`

List the analysis IDs in a Prism file.

```bash
prism list-analyses <file>
```

**Example**
```bash
prism list-analyses experiment.prism
# Analysis1
# Analysis2
```

---

### `export-tables`

<!-- Note 3: The wide vs long format distinction is fundamental in data science.
     "Wide" format has one column per variable (how Prism stores data natively).
     "Long" (tidy) format has columns for variable name, variable value, and
     observation ID — preferred by tools like ggplot2, seaborn, and pandas
     groupby operations.  Hadley Wickham's "Tidy Data" paper (2014) formalized
     this: each variable is a column, each observation is a row.  -->

Export each table in a Prism file to its own CSV, named `<sheet_id>.csv`.

```bash
prism export-tables <file> [--format wide|long] [--output DIR] [--overwrite]
```

| Flag | Default | Description |
|---|---|---|
| `--format` | `wide` | `wide` keeps original column layout; `long` pivots to x/y columns |
| `--output` | `.` (current dir) | Directory to write CSV files |
| `--overwrite` | off | Replace existing files; without it an existing file is an export error (exit code 5) |

Wide exports keep the index columns: `XData` and `RowTitles` where the table
has them, and for multi-level columns a header such as `Dataset|Replicate`.

**Examples**
```bash
# Wide format to current directory
prism export-tables experiment.prism

# Long format to ./out/
prism export-tables experiment.prism --format long --output ./out/
```

---

### `export-analyses`

<!-- Note 4: "Parameter estimates, SE, CI, goodness-of-fit" are standard
     statistical outputs.  SE = Standard Error (precision of the estimate),
     CI = Confidence Interval (range likely containing the true value),
     goodness-of-fit (R², chi-square) measures how well the model fits data.
     Exporting these to CSV enables downstream analysis in R, Python, or
     spreadsheets without re-running the statistical tests.  -->

Export a tidy summary of all analysis results (parameter estimates, SE, CI, goodness-of-fit) to a single CSV.

```bash
prism export-analyses <file> [--output DIR]
```

| Flag | Default | Description |
|---|---|---|
| `--output` | `.` (current dir) | Directory to write `analyses_summary.csv` |

**Example**
```bash
prism export-analyses experiment.prism --output ./results/
# wrote results/analyses_summary.csv
```

---

### `export-long`

<!-- Note 5: The prism_source and table_source columns are provenance metadata
     — they tell you which original .prism file and which table within that file
     each row came from.  This is essential when merging data from multiple
     experiments because it preserves traceability: you can always filter back
     to the source data.  This follows the FAIR data principles (Findable,
     Accessible, Interoperable, Reusable).  -->

Export all tables merged into a single long-format CSV with `prism_source` and `table_source` columns.

```bash
prism export-long <file> [--output PATH]
```

| Flag | Default | Description |
|---|---|---|
| `--output` | `long_format.csv` | Output file path |

**Example**
```bash
prism export-long experiment.prism --output ./out/experiment_long.csv
```

---

### `plot`

<!-- Note 6: The three plot types correspond to different stages of data analysis:
     "raw" shows the actual measured values (quality check, outlier detection);
     "fitted" overlays model curves to visualize how well the statistical model
     captures the data; "summary" shows aggregated statistics (mean ± SEM) for
     presentation in papers and reports.  SEM = Standard Error of the Mean,
     which quantifies how precisely the sample mean estimates the population mean.
     Charts are rendered with seaborn/matplotlib; Plotly is not supported.  -->

Visualize Prism data. Displays interactively by default; saves to `.png` when `--output` is given.

```bash
prism plot <file> [--type raw|fitted|summary] [--backend seaborn|matplotlib]
           [--output PATH] [--analysis ID]
           [--n-cols N] [--xscale linear|log] [--yscale linear|log]
```

| Flag | Default | Description |
|---|---|---|
| `--type` | `raw` | `raw` — scatter; `fitted` — scatter + fitted curves; `summary` — parameter bar chart |
| `--backend` | `seaborn` | `seaborn` or `matplotlib` (same renderer) |
| `--output` | *(interactive)* | Save figure as `.png` instead of showing interactively |
| `--analysis` | *(all)* | Filter to a specific analysis ID (for `fitted` and `summary` types) |
| `--n-cols` | `3` | Number of subplot columns in panel mode |
| `--xscale` | `linear` | X-axis scale: `linear` or `log` |
| `--yscale` | `linear` | Y-axis scale: `linear` or `log` |

**Examples**
```bash
# Interactive raw scatter
prism plot experiment.prism

# Fitted curves saved to file
prism plot experiment.prism --type fitted --output fitted.png

# Analysis parameter summary, log x-axis, save to file
prism plot experiment.prism --type summary --xscale log --output summary.png
```

---

### `merge`

<!-- Note 7: Multi-file merge is a common need in lab workflows where experiments
     are run on different days or by different operators, each producing a
     separate .prism file.  The --labels flag adds a provenance column so you
     can distinguish data from different sources after merging.  Without labels,
     you'd lose track of which rows came from which experiment — a critical
     issue for reproducibility.  -->

Merge two or more Prism files into a single combined document and optionally export.

```bash
prism merge <file ...> [--labels L1 L2 ...] [--export-tables DIR]
            [--export-analyses DIR] [--export-long PATH] [--overwrite]
```

| Flag | Default | Description |
|---|---|---|
| `--labels` | file stems | Short labels for each file, added as a `prism_source` prefix. Count must match file count. Default: each file's name without extension (`exp1.prism` -> `exp1`). |
| `--export-tables` | *(none)* | Write merged long-format tables as `<sheet_id>.csv` into DIR |
| `--export-analyses` | *(none)* | Write merged analysis summary CSV to DIR |
| `--export-long` | *(none)* | Write merged long-format CSV to PATH |
| `--overwrite` | off | Replace existing output files |

If no export flag is given, prints a summary of the merged document instead.

**Examples**
```bash
# Merge two files and export a single combined long-format CSV
prism merge exp1.prism exp2.prism --labels exp1 exp2 --export-long combined.csv

# Merge three files and export both tables and analysis summary
prism merge a.prism b.prism c.prism --labels A B C \
    --export-tables ./merged_tables/ \
    --export-analyses ./merged_tables/
```
