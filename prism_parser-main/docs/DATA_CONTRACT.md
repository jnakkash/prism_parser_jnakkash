# Data contract (release 0.2)

Facts below come from `prism_extractor/` as of 2026-11-23. Tests in `testing/test_long_format.py`, `test_intake_report.py`, `test_errors.py`, `test_cli.py`, `test_export.py` assert them.

## Long-format frames

`TableModel.to_long_format(*, keep_missing=False)` returns one row per cell. Columns present are listed below; their order is not guaranteed (only the column set is tested).

| Table class | Columns |
|---|---|
| XY / combined | `sheet_id`, `x`, [`row_title`], `dataset` (single-level columns) or one column per MultiIndex level (for example `Dataset`, `Replicate`), `y`, `col_uid` (when known), `layout_inferred` |
| Grouped | `sheet_id`, `group`, `y`, `dataset`/levels, `col_uid`, `row_title`, `layout_inferred`. No `x`. `group` is an alias of `row_title`, kept one release for old callers |
| One-way | `sheet_id`, `y`, `dataset`/levels, `col_uid`, `layout_inferred`. No `x` |

- `x`: the measured X value. For combined row-title + X tables (index levels `RowTitles`, `XData`), `x` is `XData` and `row_title` holds the row title. For other XY layouts `x` is the first index level.
- `col_uid` is added when `column_uids` match the column count, or mapped from `column_map` by dataset name.
- `layout_inferred` is `True` when CSV columns were assigned to datasets by inference (`column_assignment_inferred`); it is on every long frame.
- Blank-cell rule: `keep_missing=False` (default) drops rows whose `x` (or `group`) or `y` is NaN; one-way drops rows with NaN `y`. `keep_missing=True` keeps them.
- `PrismDoc.to_long_format()` concatenates all tables and prepends `prism_source` and `table_source`. It does not take `keep_missing`.

## Intake report

`PrismDoc.report` is a list of `IntakeRecord` (frozen dataclass, `prism_extractor/models/report.py`):

| Field | Type |
|---|---|
| `level` | `"info"`, `"warning"` or `"error"` |
| `code` | machine code |
| `message` | text |
| `source_file` | `.prism` file name, set by `PrismParser.parse` |
| `sheet_id` | sheet id or `None` |
| `uid` | table or dataset uid or `None` |

Records are deduplicated on `(code, sheet_id, uid)`; when a duplicate arrives at a higher severity (error > warning > info) it replaces the stored record, otherwise the first one is kept. Codes in use (`_note(` calls):

| Code | Level | Where |
|---|---|---|
| `document_sheets_unreadable` | error | `extractors/data.py`, sheet list unreadable |
| `sheet_unreadable` | error | sheet file cannot be read |
| `sheet_bad_id` | error | sheet id not a safe name |
| `sheet_missing_json` | error | no `sheet.json` |
| `sheet_bad_uid` | error | table uid not a safe name |
| `sheet_missing_csv` | error | table `data.csv` missing |
| `layout_inferred` | warning | CSV columns assigned to datasets by inference |
| `dataset_unreadable` | warning (column-name path) or error (raw-dataset load) | dataset JSON unreadable |
| `dataset_missing` | warning | table references a dataset JSON that is absent; the column is named `Column_N` |
| `result_sheet_unreadable` | warning | `extractors/analysis.py`, a result sheet's data sheet cannot be read (original code kept in the message), its `dataSheet` reference is invalid, or no table data was found; never fails strict mode |
| `analysis_unsupported` | info | `extractors/analysis.py`, analysis type not parsed |

## Strict mode

`PrismParser(path, strict=True)` raises `MalformedDocumentError` (exit code 3) after extraction if any record has `level == "error"`. Message: `Strict mode: input was skipped (<codes>).` Default is `strict=False`: records are kept in `doc.report` and parsing continues.

`PrismDoc.concat(docs, labels=[...])` tags each record's `source_file` as `<label>:<file name>`; without labels records are unchanged.

The CLI prints error and warning records to stderr as `prism: <level> [<code>]: <message> (<sheet id or file>)`; all `layout_inferred` warnings collapse into one line (`... inferred for N sheet(s)`). Info records are not printed. stdout is unchanged. `--strict` on any parsing subcommand turns error records into exit code 3 (`malformed_document`).

Long format: for combined row-title + X tables, rows with a blank or non-numeric X are dropped by default and kept with `keep_missing=True`.

## Errors and CLI exit codes

`prism_extractor/errors.py`; all subclass `PrismError(ValueError)` with `code`, `exit_code`, optional `path`.

| Class | `code` | `exit_code` |
|---|---|---|
| `PrismError` (base) | `prism_error` | 1 |
| `InvalidArchiveError` | `invalid_archive` | 3 |
| `MalformedDocumentError` | `malformed_document` | 3 |
| `UnsupportedOperationError` | `unsupported_operation` | 4 |
| `ExportError` | `export_error` | 5 |

`cli.main(argv=None) -> int` exit codes:

| Exit | Cause |
|---|---|
| 0 | success |
| 1 | base `PrismError`, plot type/backend `ImportError`, unexpected exception (`internal_error`) |
| 2 | argparse error, `FileNotFoundError` (`file_not_found`), `ValueError` (`invalid_argument`, for example `--labels` count mismatch) |
| 3 | invalid archive, malformed document |
| 4 | unsupported operation (for example no fitted curves to plot) |
| 5 | `ExportError`, or `OSError` while exporting (refusing to overwrite without `--overwrite`) |

Errors print to stderr as `prism: error [<code>]: <message> (<path>)`; no traceback.

## Export rules

- Filenames: `export.safe_filename(key, taken, suffix=".csv")` replaces `/ \ : * ? " < > |` and control characters with `_`, strips trailing dots/spaces, caps the stem at 120 characters, and appends `-2`, `-3`, ... on case-insensitive collisions.
- `write_csv(df, out_dir, key, taken, *, overwrite=False, index=False)` raises `ExportError` if the file exists and `overwrite` is false.
- Wide export keeps the index (`index=True`): `RowTitles`/`XData`/`X` index columns come first. MultiIndex columns are flattened by joining levels with `|` (for example `Signal|Rep_1`). A one-way table's wide CSV has a synthetic 0-based `Row` index column.
- `merge` without `--labels` uses `default_labels`: file stems, duplicates become `stem`, `stem-2`, ...
- `PrismDoc.concat` raises `ValueError` on duplicate table or analysis keys after label prefixing, and on raw datasets with the same key but different content (identical content merges once).
