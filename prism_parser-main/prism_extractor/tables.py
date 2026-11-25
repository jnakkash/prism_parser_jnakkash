"""Reusable summary tables for parsed Prism documents."""

from collections.abc import Mapping, Sequence

import pandas as pd

from .models.containers import PrismDoc
from .plotting.tables import format_parameter


def summarize_files(documents: Mapping[str, PrismDoc]) -> pd.DataFrame:
    """Count input sheets, analyses, unique Y datasets and parsed saved fits per file."""
    records = []
    for name, document in documents.items():
        dataset_ids = set()
        unlabeled_ids = set()
        for table in document.tables.values():
            ids = table.dataset_ids
            if ids:
                dataset_ids.update(ids)
            else:
                labels = table.data.columns.get_level_values(0).unique()
                unlabeled_ids.update((table.sheet_id, label) for label in labels)
        records.append({
            "source_file": name,
            "tables": len(document.tables),
            "analyses": len(document.analyses),
            "datasets": len(dataset_ids) + len(unlabeled_ids),
            "saved_fits": sum(
                len(analysis.results.fits)
                for analysis in document.analyses.values()
                if analysis.results is not None
            ),
        })
    return pd.DataFrame(records, columns=["source_file", "tables", "analyses", "datasets", "saved_fits"])


def summary_by_molecule(
    summary: pd.DataFrame,
    parameters: Sequence[str] | None = None,
    *,
    uncertainty="auto",
    precision: int = 3,
    molecule_axis: str = "columns",
    molecule_column: str = "dataset",
    group_by: Sequence[str] | None = None,
    labels: Mapping[str, str] | None = None,
) -> pd.DataFrame:
    """Pivot a numeric parameter summary, checking that every cell has one source.

    Use uncertainty="none" for a numeric matrix or the long summary to export
    estimates, SE and CI in distinct numeric columns.
    """
    if molecule_axis not in ("columns", "rows"):
        raise ValueError("Molecule axis must be 'columns' or 'rows'.")
    groups = (
        list(group_by)
        if group_by is not None
        else [
            name
            for name in ("source_file", "origin", "table_id", "analysis_id")
            if name in summary
        ]
    )
    keys = [*groups, molecule_column]
    if len(set(keys)) != len(keys) or "feature" in keys or "value" in keys:
        raise ValueError("Molecule grouping columns must be distinct.")
    if summary.empty and not set(keys) <= set(summary):
        return pd.DataFrame()
    missing = set(keys) - set(summary)
    if missing:
        raise ValueError(f"Summary is missing grouping columns: {sorted(missing)}.")
    if summary[molecule_column].isna().any():
        raise ValueError("Select a molecule label for each row.")
    if summary.duplicated(keys).any():
        raise ValueError(
            "Duplicate molecule rows within a group. Include additional source or fit identifiers."
        )

    available = [
        column.removeprefix("estimate.")
        for column in summary
        if column.startswith("estimate.")
    ]
    selected = list(parameters) if parameters is not None else available
    display_names = [(labels or {}).get(name, name) for name in selected]
    if len(set(selected)) != len(selected) or len(set(display_names)) != len(
        display_names
    ):
        raise ValueError("Parameter names and display labels must be unique.")
    if set(selected) - set(available):
        raise ValueError(
            f"Saved parameters not found: {sorted(set(selected) - set(available))}."
        )
    records = []
    for parameter, display in zip(selected, display_names):
        mode = (
            uncertainty.get(parameter, "auto")
            if isinstance(uncertainty, Mapping)
            else uncertainty
        )
        values = (
            summary[f"estimate.{parameter}"]
            if mode == "none"
            else format_parameter(
                summary, parameter, uncertainty=mode, precision=precision
            )
        )
        records.append(summary[keys].assign(feature=display, value=values))
    if not records:
        return pd.DataFrame()
    long = pd.concat(records, ignore_index=True)
    if molecule_axis == "rows":
        return long.pivot(index=keys, columns="feature", values="value")
    return long.pivot(
        index=[*groups, "feature"], columns=molecule_column, values="value"
    )


def features_by_molecule(
    summary: pd.DataFrame, features: Sequence[str] | None = None, **options
) -> pd.DataFrame:
    """Pivot all available saved parameters or a selected subset."""
    return summary_by_molecule(summary, parameters=features, **options)


def style_summary_table(table: pd.DataFrame, highlight: pd.DataFrame | None = None):
    """Style a notebook table with HTML-escaped labels and cells."""
    try:
        styled = table.style
    except (AttributeError, ImportError) as exc:
        if "jinja2" not in str(exc).lower():
            raise
        raise ImportError("Notebook styling requires Jinja2. Install the [plot] extra.") from exc
    styled = styled.format(na_rep="–", escape="html")
    styled = styled.format_index(escape="html").format_index(
        axis="columns", escape="html"
    )
    if highlight is not None:
        styled = styled.apply(
            lambda _: highlight.reindex_like(table).fillna(""), axis=None
        )
    return styled.set_table_styles(
        [
            {
                "selector": "th",
                "props": [("background-color", "#16446b"), ("color", "#ffffff")],
            },
            {
                "selector": "tbody tr:nth-child(odd) td",
                "props": [("background-color", "#eaf3fa")],
            },
        ]
    )
