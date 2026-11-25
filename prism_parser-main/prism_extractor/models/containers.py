"""
Dataclass containers for Prism data
"""

from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional

import pandas as pd

from .parsers import DocumentMeta
from .report import IntakeRecord
from .results import AnalysisResults


@dataclass
class TableModel:
    """DataFrame container with Prism context"""

    sheet_id: str
    data: pd.DataFrame
    metadata: Dict[str, Any] = field(default_factory=dict)
    column_map: Dict[str, Any] = field(default_factory=dict)
    prism_source: Optional[str] = None
    column_assignment_inferred: bool = field(default=False, kw_only=True)
    # One dataset UID per data column, in column order, when Prism records replicate counts.
    column_uids: Optional[List[str]] = field(default=None, kw_only=True)

    def __getitem__(self, key):
        """Return dataframe for easy access"""
        return self.data

    @property
    def dataset_ids(self) -> set[str]:
        """Return Y-dataset IDs, including IDs that share a display name."""
        ids = self.metadata.get("table", {}).get("dataSets", [])
        return {uid for uid in (*ids, *self.column_map.values()) if isinstance(uid, str) and uid}

    def to_long_format(self, *, keep_missing: bool = False) -> pd.DataFrame:
        """Convert to long format with x/y columns, optionally retaining missing cells.
        MultiIndex columns are split into one column per level."""
        df = self.data
        is_multi_col = isinstance(df.columns, pd.MultiIndex)
        is_multi_idx = isinstance(df.index, pd.MultiIndex)
        col_names = df.columns.names if is_multi_col else ["dataset"]

        if is_multi_col:
            df = df.copy()
            df.columns = [c for c in df.columns]  # keep as tuples for now

        reset = df.reset_index()

        # Determine which columns came from the index (id_vars for melt)
        if is_multi_idx:
            id_vars = [n for n in df.index.names if n is not None]
            if not id_vars:
                id_vars = [c for c in reset.columns if c not in df.columns]
        else:
            x_col = df.index.name or "index"
            # After reset_index on MultiIndex-column DF, the index col becomes a tuple
            if is_multi_col:
                new_cols = []
                for c in reset.columns:
                    if isinstance(c, tuple) and c[0] == x_col:
                        new_cols.append(x_col)
                    else:
                        new_cols.append(c)
                reset.columns = new_cols
            id_vars = [x_col]

        melted = reset.melt(id_vars=id_vars, value_name="y")

        # Measured X is the XData level; other layouts keep the first id var as x.
        if "XData" in id_vars:
            melted = melted.rename(columns={"XData": "x", "RowTitles": "row_title"})
        else:
            melted = melted.rename(columns={id_vars[0]: "x"})

        if is_multi_col:
            melted[col_names] = pd.DataFrame(melted["variable"].tolist(), index=melted.index)
            melted = melted.drop(columns="variable")
        else:
            melted = melted.rename(columns={"variable": "dataset"})

        if self.column_uids and len(self.column_uids) == len(df.columns):
            # melt emits one block of rows per column, in column order.
            melted["col_uid"] = [uid for uid in self.column_uids for _ in range(len(reset))]
        if not keep_missing:
            melted = melted.dropna(subset=["x", "y"]).reset_index(drop=True)
        melted.insert(0, "sheet_id", self.sheet_id)
        self._apply_col_uid(melted)
        melted["layout_inferred"] = self.column_assignment_inferred
        return melted

    def _apply_col_uid(self, df: pd.DataFrame) -> None:
        """Insert col_uid column by mapping dataset name via column_map."""
        if not self.column_map or "col_uid" in df.columns:
            return
        dataset_col = next((c for c in ("dataset", "Dataset") if c in df.columns), None)
        if dataset_col:
            loc = int(df.columns.get_loc(dataset_col))  # type: ignore[arg-type]
            df.insert(loc + 1, "col_uid", df[dataset_col].map(self.column_map))


@dataclass
class XYTableModel(TableModel):
    """XY table: numeric X axis, Y replicates per dataset."""


@dataclass
class GroupedTableModel(TableModel):
    """Grouped table: categorical row titles, datasets as column groups."""

    def to_long_format(self, *, keep_missing: bool = False) -> pd.DataFrame:
        df = self.data
        is_multi = isinstance(df.columns, pd.MultiIndex)
        col_names = df.columns.names if is_multi else ["dataset"]

        if is_multi:
            df = df.copy()
            df.columns = list(df.columns)

        melted = df.reset_index().melt(id_vars="RowTitles", value_name="y").rename(columns={"RowTitles": "group"})
        melted["row_title"] = melted["group"]  # `group` stays one release for old callers

        if is_multi:
            melted[col_names] = pd.DataFrame(melted["variable"].tolist(), index=melted.index)
            melted = melted.drop(columns="variable")
        else:
            melted = melted.rename(columns={"variable": "dataset"})

        if not keep_missing:
            melted = melted.dropna(subset=["group", "y"]).reset_index(drop=True)
        melted.insert(0, "sheet_id", self.sheet_id)
        self._apply_col_uid(melted)
        melted["layout_inferred"] = self.column_assignment_inferred
        return melted


@dataclass
class OneWayTableModel(TableModel):
    """One-way (column) table: no X axis, one column per group with optional replicates."""

    def to_long_format(self, *, keep_missing: bool = False) -> pd.DataFrame:
        df = self.data
        is_multi = isinstance(df.columns, pd.MultiIndex)
        col_names = df.columns.names if is_multi else ["dataset"]

        if is_multi:
            df = df.copy()
            df.columns = list(df.columns)

        melted = df.reset_index(drop=True).melt(value_name="y")

        if is_multi:
            melted[col_names] = pd.DataFrame(melted["variable"].tolist(), index=melted.index)
            melted = melted.drop(columns="variable")
        else:
            melted = melted.rename(columns={"variable": "dataset"})

        if not keep_missing:
            melted = melted.dropna(subset=["y"]).reset_index(drop=True)
        melted.insert(0, "sheet_id", self.sheet_id)
        self._apply_col_uid(melted)
        melted["layout_inferred"] = self.column_assignment_inferred
        return melted


@dataclass
class AnalysisModel:
    """Analysis container with results"""

    analysis_id: str
    analysis_type: str = ""
    prism_source: Optional[str] = None
    input_tables: List[str] = field(default_factory=list)
    result_tables: Dict[str, TableModel] = field(default_factory=dict)
    metadata: Dict[str, str] = field(default_factory=dict)
    results: Optional[AnalysisResults] = None
    raw_results: Optional[Dict[str, Any]] = None
    parse_error: Optional[str] = None
    input_dataset_ids: Optional[List[str]] = None

    def get_raw_results(self) -> Optional[dict]:
        return self.raw_results

    def get_summary(self) -> Dict[str, Any]:
        return {
            "type": self.analysis_type,
            "inputs": len(self.input_tables),
            "results": len(self.result_tables),
            "parsed": self.results is not None,
            "parse_error": self.parse_error,
        }

    def summary_df(self) -> "pd.DataFrame":
        """Return a tidy DataFrame with MultiIndex columns (group, name).

        Level 0 groups: 'info', 'estimate', 'se', 'ci', 'gof'.
        Returns empty DataFrame if results could not be parsed.
        """
        import pandas as pd

        if self.results is None or not hasattr(self.results, "fits"):
            return pd.DataFrame()

        input_tables_str = ", ".join(self.input_tables) if self.input_tables else ""
        records = []
        for dataset, fit in self.results.fits.items():
            row: Dict[tuple, Any] = {
                ("info", "sheet_id"): self.analysis_id,
                ("info", "col_uid"): fit.col_uid,
                ("info", "input_tables"): input_tables_str,
                ("info", "dataset"): dataset,
                ("info", "fit_status"): fit.status,
            }
            for param, result in fit.parameters.items():
                row[("estimate", param)] = result.estimates[0] if result.estimates else None
                row[("se", param)] = result.se[0] if result.se else None
                row[("ci", f"{param}_lower")] = result.ci_lower[0] if result.ci_lower else None
                row[("ci", f"{param}_upper")] = result.ci_upper[0] if result.ci_upper else None
            if fit.goodness_of_fit:
                gof = fit.goodness_of_fit
                for k, v in {
                    "r2": gof.r2,
                    "adj_r2": gof.adj_r2,
                    "rmse": gof.rmse,
                    "aicc": gof.aicc,
                    "df": gof.df,
                }.items():
                    row[("gof", k)] = v
            records.append(row)

        if not records:
            return pd.DataFrame()

        df = pd.DataFrame(records)
        df.columns = pd.MultiIndex.from_tuples(df.columns)
        group_order = getattr(type(self.results), "SUMMARY_GROUP_ORDER", None)
        if group_order:
            existing_groups = list(dict.fromkeys(df.columns.get_level_values(0)))
            ordered = [g for g in group_order if g in existing_groups]
            ordered += [g for g in existing_groups if g not in group_order]
            ordered_cols = [c for g in ordered for c in df.columns if c[0] == g]
            df = df.reindex(columns=pd.MultiIndex.from_tuples(ordered_cols))
        return df


@dataclass
class PrismDoc:
    """Root document container"""

    metadata: DocumentMeta
    prism_source: Optional[str] = None
    tables: Dict[str, TableModel] = field(default_factory=dict)
    analyses: Dict[str, AnalysisModel] = field(default_factory=dict)
    raw_datasets: Dict[str, Any] = field(default_factory=dict)
    report: List[IntakeRecord] = field(default_factory=list)
    _table_origins: Optional[Dict[str, tuple[int, ...]]] = field(
        default=None, kw_only=True, repr=False, compare=False
    )
    _analysis_origins: Optional[Dict[str, tuple[int, ...]]] = field(
        default=None, kw_only=True, repr=False, compare=False
    )

    def get_table(self, sheet_id: str) -> Optional[TableModel]:
        return self.tables.get(sheet_id)

    def list_tables(self) -> List[str]:
        return list(self.tables.keys())

    def list_analyses(self) -> List[str]:
        return list(self.analyses.keys())

    def summarize_tables(self) -> pd.DataFrame:
        """List each table's dataset names and replicate labels in source order."""
        records = []
        for name, table in self.tables.items():
            columns = table.data.columns
            records.append({
                "table": name,
                "datasets": columns.get_level_values(0).unique().tolist(),
                "replicates": columns.get_level_values(1).unique().tolist() if columns.nlevels > 1 else [],
            })
        return pd.DataFrame(records, columns=["table", "datasets", "replicates"])

    @classmethod
    def concat(cls, docs: List["PrismDoc"], labels: Optional[List[str]] = None) -> "PrismDoc":
        """Merge multiple PrismDoc objects into one.

        Args:
            docs: PrismDoc instances to merge.
            labels: Optional prefix per doc to avoid key collisions (e.g. filenames).
                    Colliding keys raise ValueError.
        """
        if not docs:
            raise ValueError("No documents to concatenate")
        if labels and len(labels) != len(docs):
            raise ValueError("labels length must match docs length")

        table_origins: Dict[str, tuple[int, ...]] = {}
        analysis_origins: Dict[str, tuple[int, ...]] = {}
        merged = cls(
            metadata=docs[0].metadata,
            _table_origins=table_origins,
            _analysis_origins=analysis_origins,
        )
        for i, doc in enumerate(docs):
            prefix = f"{labels[i]}/" if labels else ""
            # Keep origin independent of display names, which can contain slashes or collide.
            for name, table in doc.tables.items():
                key = f"{prefix}{name}"
                if key in merged.tables:
                    raise ValueError(f"Duplicate table key {key!r}. Pass distinct labels.")
                merged.tables[key] = table
                origin = () if doc._table_origins is None else doc._table_origins.get(name)
                if origin is None:
                    table_origins.pop(key, None)
                else:
                    table_origins[key] = (i, *origin)
            for name, analysis in doc.analyses.items():
                key = f"{prefix}{name}"
                if key in merged.analyses:
                    raise ValueError(f"Duplicate analysis key {key!r}. Pass distinct labels.")
                merged.analyses[key] = analysis
                origin = () if doc._analysis_origins is None else doc._analysis_origins.get(name)
                if origin is None:
                    analysis_origins.pop(key, None)
                else:
                    analysis_origins[key] = (i, *origin)
            for name, dataset in doc.raw_datasets.items():
                key = f"{prefix}{name}"
                if key in merged.raw_datasets and merged.raw_datasets[key] != dataset:
                    raise ValueError(f"Duplicate dataset key {key!r}. Pass distinct labels.")
                merged.raw_datasets[key] = dataset
            merged.report.extend(
                replace(r, source_file=f"{labels[i]}:{r.source_file}")
                if labels and r.source_file else r
                for r in doc.report
            )
        return merged

    def summarize_all_analyses(self) -> pd.DataFrame:
        """Concatenate summary_df() for all analyses with prism_source and analysis_source columns."""
        frames = []
        for name, analysis in self.analyses.items():
            df = analysis.summary_df()
            if df.empty:
                continue
            df.insert(0, ("info", "analysis_source"), name)
            df.insert(0, ("info", "prism_source"), analysis.prism_source or self.prism_source)
            frames.append(df)
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    def to_long_format(self) -> pd.DataFrame:
        """Concatenate all tables in long format with prism_source and table_source columns"""
        frames = []
        for name, table in self.tables.items():
            df = table.to_long_format()
            df.insert(0, "table_source", name)
            df.insert(0, "prism_source", table.prism_source or self.prism_source)
            frames.append(df)
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
