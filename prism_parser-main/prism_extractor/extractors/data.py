"""
Data table extraction following prompt architecture
"""

import json
from pathlib import Path

import pandas as pd

from ..models import (
    GroupedTableModel,
    OneWayTableModel,
    PrismDoc,
    TableModel,
    XYTableModel,
)
from .base import PrismExtractor, safe_component


class DataExtractor(PrismExtractor):
    """Extract data tables from Prism file per prompt instructions"""

    def extract(self) -> PrismDoc:
        """Extract with data tables populated"""
        document = super().extract()
        self._extract_tables(document)
        self._load_raw_datasets(document)
        return document

    def _extract_tables(self, document: PrismDoc):
        """Extract tables following complete flow: document.json -> sheets -> CSV data"""
        if not self.temp_dir:
            return
        temp_path = Path(self.temp_dir)

        # Step 1: Get data sheet IDs from document.json
        document_json = temp_path / "document.json"
        if not document_json.exists():
            return

        try:
            with open(document_json) as f:
                doc_data = json.load(f)

            # Get data sheet IDs and sheet attributes map for names
            data_sheet_ids = doc_data.get("sheets", {}).get("data", [])
            sheet_attributes = doc_data.get("sheetAttributesMap", {})

            titles = {
                sheet_id: self._get_table_title(sheet_id, sheet_attributes)
                for sheet_id in data_sheet_ids if isinstance(sheet_id, str)
            }
            reserved_titles = set(titles.values())
            for sheet_id, title in titles.items():
                self._process_data_sheet(sheet_id, title, reserved_titles, document)

        except Exception as e:
            self._note("error", "document_sheets_unreadable", f"Could not read the sheet list: {e}")

    def _process_data_sheet(
        self, sheet_id: str, title: str, reserved_titles: set[str], document: PrismDoc
    ):
        """Retain a distinct key for each input sheet, including repeated titles."""
        try:
            table = self.read_data_sheet(sheet_id)
            if table is not None:
                key = title
                if key in document.tables:
                    key = f"{title} ({sheet_id})"
                    index = 2
                    while key in reserved_titles or key in document.tables:
                        key = f"{title} ({sheet_id})-{index}"
                        index += 1
                document.tables[key] = table
        except Exception as e:
            self._note("error", "sheet_unreadable", f"Could not read sheet: {e}", sheet_id=sheet_id)

    def read_data_sheet(self, sheet_id: str) -> TableModel | None:
        """Read a regular or analysis-owned sheet from the extracted archive."""
        if not self.temp_dir:
            return None
        if not safe_component(sheet_id):
            self._note("error", "sheet_bad_id", "Sheet id is not a safe name.", sheet_id=sheet_id)
            return None

        temp_path = Path(self.temp_dir)
        sheet_file = temp_path / "data" / "sheets" / sheet_id / "sheet.json"
        if not sheet_file.is_file():
            self._note("error", "sheet_missing_json", "Sheet has no sheet.json.", sheet_id=sheet_id)
            return None

        with open(sheet_file) as f:
            sheet_data = json.load(f)

        # Step 3: Get table UID for CSV lookup
        table_data = sheet_data.get("table", {})
        table_uid = table_data.get("uid")
        if not safe_component(table_uid):
            self._note(
                "error", "sheet_bad_uid", f"Table uid {table_uid!r} is not a safe name.",
                sheet_id=sheet_id, uid=table_uid if isinstance(table_uid, str) else None,
            )
            return None

        # Step 4: Load CSV data from data/tables/{table_uid}/data.csv
        csv_file = temp_path / "data" / "tables" / table_uid / "data.csv"
        if not csv_file.exists():
            self._note(
                "error", "sheet_missing_csv", "Table data.csv is missing.",
                sheet_id=sheet_id, uid=table_uid,
            )
            return None

        x_dataset_id = table_data.get("xDataSet")
        row_titles_dataset_id = table_data.get("rowTitlesDataSet")
        dataset_ids = table_data.get("dataSets", [])
        try:
            df = pd.read_csv(csv_file, header=None)
        except pd.errors.EmptyDataError:
            # Keep the sheet and its axes so a caller can select an empty table.
            axis_count = int(bool(x_dataset_id)) + int(bool(row_titles_dataset_id))
            df = pd.DataFrame(columns=range(axis_count + max(1, len(dataset_ids))))

        # Step 5: Set index based on metadata structure
        # Determine index structure based on metadata
        if row_titles_dataset_id and x_dataset_id:
            row_titles = df.iloc[:, 0]
            if len(df.columns) >= 2:
                # MultiIndex: rowTitles (column 0) + xData (column 1)
                x_values = df.iloc[:, 1]
                df = df.iloc[:, 2:]  # Remove first two columns from data

                # Create MultiIndex
                index_arrays = [row_titles, x_values]
                index_names = ["RowTitles", "XData"]
                df.index = pd.MultiIndex.from_arrays(index_arrays, names=index_names)
            else:
                # Only the row-title column is present.
                df = df.iloc[:, 1:]
                df.index = pd.Index(row_titles, name="RowTitles")

        elif x_dataset_id:
            # The first column is X even when there are no Y columns.
            x_values = df.iloc[:, 0]
            df = df.iloc[:, 1:]
            df.index = pd.Index(x_values, name="XData")
        elif row_titles_dataset_id:
            # Grouped table: column 0 is row titles (categories), no X dataset
            if len(df.columns) >= 1:
                row_titles = df.iloc[:, 0]
                df = df.iloc[:, 1:]
                df.index = pd.Index(row_titles, name="RowTitles")
            else:
                df.index = pd.RangeIndex(start=0, stop=len(df), name="Row")
        else:
            # No index datasets - use default index
            df.index = pd.RangeIndex(start=0, stop=len(df), name="Row")

        # Step 6: Get column names from datasets (for Y-data only)
        column_names = self._get_column_names(dataset_ids, sheet_id)
        column_map = {title: uid for uid, title in zip(dataset_ids, column_names)}
        counts = self._replicate_counts
        exact = bool(dataset_ids) and len(counts) == len(dataset_ids) and sum(counts) == len(df.columns)

        # Handle replicates - CSV might have more columns than datasets
        column_assignment_inferred = len(df.columns) != len(dataset_ids) and not exact
        if exact and len(df.columns) != len(dataset_ids):
            # Prism records each dataset's replicate count, so columns can be assigned exactly.
            df.columns = pd.MultiIndex.from_arrays(
                [
                    [name for name, n in zip(column_names, counts) for _ in range(n)],
                    [f"Rep_{i + 1}" for n in counts for i in range(n)],
                ],
                names=["Dataset", "Replicate"],
            )
            df_processed = df
        else:
            df_processed = self._handle_replicates(df, column_names, dataset_ids)

        table = self._make_table(
            sheet_id, df_processed, sheet_data, x_dataset_id, row_titles_dataset_id
        )
        table.column_map = column_map
        table.column_assignment_inferred = column_assignment_inferred
        if column_assignment_inferred:
            self._note(
                "warning", "layout_inferred",
                "CSV columns were assigned to datasets by inference.", sheet_id=sheet_id,
            )
        if exact:
            table.column_uids = [uid for uid, n in zip(dataset_ids, counts) for _ in range(n)]
        return table

    def _make_table(self, sheet_id: str, data, metadata: dict, x_dataset_id, row_titles_dataset_id) -> TableModel:
        """Return the appropriate TableModel subclass based on table format."""
        if x_dataset_id:
            return XYTableModel(sheet_id=sheet_id, data=data, metadata=metadata)
        elif row_titles_dataset_id:
            return GroupedTableModel(sheet_id=sheet_id, data=data, metadata=metadata)
        else:
            return OneWayTableModel(sheet_id=sheet_id, data=data, metadata=metadata)

    def _get_column_names(self, dataset_ids: list, sheet_id: str | None = None) -> list:
        """Get column names from dataset titles; also records per-dataset replicate counts."""
        self._replicate_counts: list[int] = []
        if not self.temp_dir or not dataset_ids:
            return []

        temp_path = Path(self.temp_dir)
        sets_dir = temp_path / "data" / "sets"
        column_names = []

        for dataset_id in dataset_ids:
            dataset_file = sets_dir / f"{dataset_id}.json"
            if safe_component(dataset_id) and dataset_file.is_file():
                try:
                    with open(dataset_file) as f:
                        dataset_data = json.load(f)
                    replicates = dataset_data.get("replicates")
                    if isinstance(replicates, list) and replicates:
                        self._replicate_counts.append(len(replicates))
                    elif isinstance(ranges := dataset_data.get("replicate ranges"), list) and ranges:
                        # Older files: ranges such as "0~1" and "2" cover replicate indexes 0..2.
                        ends = [int(p) for r in ranges for p in str(r.get("range", "")).split("~") if p.isdigit()]
                        if ends:
                            self._replicate_counts.append(max(ends) + 1)

                    # Extract title (could be string or complex object)
                    title = dataset_data.get("title", dataset_id)
                    if isinstance(title, dict) and "string" in title:
                        title = title["string"]
                    elif not isinstance(title, str):
                        title = str(title)

                    column_names.append(title)
                except Exception as e:
                    self._note("warning", "dataset_unreadable", f"Could not read dataset: {e}", uid=dataset_id)
                    column_names.append(f"Column_{len(column_names)}")
            else:
                column_names.append(f"Column_{len(column_names)}")
                self._note(
                    "warning", "dataset_missing",
                    f"Dataset JSON not found; column named {column_names[-1]}",
                    sheet_id=sheet_id, uid=dataset_id if isinstance(dataset_id, str) else None,
                )

        return column_names

    def _get_table_title(self, sheet_id: str, sheet_attributes: dict) -> str:
        """Get meaningful table title from sheet attributes"""
        # Look up title for this sheet ID directly from provided sheet_attributes
        attributes = sheet_attributes.get(sheet_id)
        if isinstance(attributes, dict):
            title = attributes.get("title")
            return title if isinstance(title, str) else sheet_id[:8]
        return f"Table_{sheet_id[:8]}"

    def _handle_replicates(self, df: pd.DataFrame, column_names: list, dataset_ids: list) -> pd.DataFrame:
        """Handle replicates using MultiIndex when CSV columns > dataset names"""
        if df.empty:
            return df

        num_csv_cols = len(df.columns)
        num_datasets = len(column_names)

        if num_csv_cols == num_datasets:
            # Perfect match - no replicates, use simple index
            df.columns = column_names
        elif num_csv_cols > num_datasets and num_datasets > 0:
            # More CSV columns than datasets - create MultiIndex for replicates
            replicates_per_dataset = num_csv_cols // num_datasets
            remainder = num_csv_cols % num_datasets

            dataset_level = []  # First level: dataset names
            replicate_level = []  # Second level: replicate numbers

            col_idx = 0
            for i, dataset_name in enumerate(column_names):
                # Some datasets might have one extra replicate
                reps_for_this_dataset = replicates_per_dataset
                if i < remainder:  # Distribute remainder columns
                    reps_for_this_dataset += 1

                for rep in range(reps_for_this_dataset):
                    dataset_level.append(dataset_name)
                    replicate_level.append(f"Rep_{rep+1}")
                    col_idx += 1

                    if col_idx >= num_csv_cols:
                        break
                if col_idx >= num_csv_cols:
                    break

            # Handle any remaining columns (shouldn't happen with correct calculation)
            while len(dataset_level) < num_csv_cols:
                dataset_level.append(f"Extra_Dataset_{len(dataset_level)}")
                replicate_level.append("Rep_1")

            # Create MultiIndex
            df.columns = pd.MultiIndex.from_arrays(
                [dataset_level[:num_csv_cols], replicate_level[:num_csv_cols]], names=["Dataset", "Replicate"]
            )
        else:
            # Fallback - generic column names
            df.columns = [f"Column_{i}" for i in range(num_csv_cols)]

        return df

    def _load_raw_datasets(self, document: PrismDoc):
        """Load all raw dataset files into document.raw_datasets"""
        if not self.temp_dir:
            return

        temp_path = Path(self.temp_dir)
        sets_dir = temp_path / "data" / "sets"

        if not sets_dir.exists():
            return

        # Load all dataset JSON files
        for dataset_file in sets_dir.glob("*.json"):
            dataset_id = dataset_file.stem  # filename without .json
            try:
                with open(dataset_file) as f:
                    dataset_data = json.load(f)
                document.raw_datasets[dataset_id] = dataset_data
            except Exception as e:
                self._note("error", "dataset_unreadable", f"Could not load dataset: {e}", uid=dataset_id)
