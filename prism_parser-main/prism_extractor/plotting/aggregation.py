"""Equal-weight summaries across explicitly selected Prism members."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ._style import query_values

_FIT_GRID_POINTS = 200


@dataclass(frozen=True)
class AggregationReport:
    """Group statistics, per-member audit rows and the selected original observations."""

    summary: pd.DataFrame
    members: pd.DataFrame
    raw: pd.DataFrame


def _require_columns(frame, columns, name):
    missing = set(columns) - set(frame.columns)
    if missing or not frame.columns.is_unique:
        raise ValueError(f"{name} require unique columns including {sorted(columns)}.")


def _numeric_rows(frame, name):
    _require_columns(frame, ("member_id", "x", "y"), name)
    numeric = frame[["x", "y"]].apply(pd.to_numeric, errors="coerce").astype(float)
    return frame.assign(x=numeric.x, y=numeric.y)


def summarize_aggregated_fits(
    raw, curves, members, *, query_x=None, max_audit_rows: int | None = None
) -> AggregationReport:
    """Summarize exact raw X matches and in-range fit interpolations on a common grid.

    Members contain one row per approved `member_id`, with `aggregation_group`,
    `x_unit`, `y_unit` and an optional `fit_reason`. Any provenance fields on members
    are copied to the audit. The caller supplies only exact, approved identities.
    Raw and sampled curves are long frames with `member_id`, `x` and `y`.
    The optional row budget applies cumulatively across aggregation groups.
    """
    required = ("member_id", "aggregation_group", "x_unit", "y_unit")
    _require_columns(members, required, "Selected members")
    reserved = {"x", "raw_y", "fit_y", "raw_replicates", "raw_reason"}
    if reserved & set(members.columns):
        raise ValueError("Selected members contain reserved audit columns.")
    if (
        members.empty
        or members["member_id"].isna().any()
        or members.duplicated("member_id").any()
    ):
        raise ValueError(
            "Select a nonempty set of members with unique, known member IDs."
        )
    physical_key = ["source_file", "table_id", "dataset_id"]
    if "origin" in members:
        physical_key.append("origin")
    if set(physical_key) <= set(members) and members.duplicated(physical_key).any():
        raise ValueError(
            "Select one fit per physical dataset. Aggregated datasets must be unique."
        )
    for column in required[1:]:
        if (
            not members[column]
            .map(lambda value: isinstance(value, str) and bool(value.strip()))
            .all()
        ):
            raise ValueError(
                "Each selected member needs an explicit group and compatible X and Y units."
            )
    if members[["x_unit", "y_unit"]].drop_duplicates().shape[0] != 1:
        raise ValueError(
            "Aggregation requires compatible X and Y units across selected members."
        )

    query = query_values(query_x)
    if query_x is not None and not query:
        raise ValueError("Supply at least one query concentration.")
    if query:
        query = pd.to_numeric(pd.Series(query), errors="coerce").to_numpy(dtype=float)
        if not np.isfinite(query).all() or (query < 0).any():
            raise ValueError("Query concentrations must be finite and nonnegative.")
        query = np.unique(query)

    ids = members["member_id"]
    for frame, name in ((raw, "Raw observations"), (curves, "Fit curves")):
        _require_columns(frame, ("member_id", "x", "y"), name)
    selected_raw = raw.loc[raw.member_id.isin(ids)].copy()
    raw = (
        _numeric_rows(selected_raw, "Raw observations")
        if not selected_raw.empty
        else pd.DataFrame(
            columns=["member_id", "x", "y"],
        )
    )
    curves = (
        _numeric_rows(curves.loc[curves.member_id.isin(ids)], "Fit curves")
        if not curves.empty
        else pd.DataFrame(
            columns=["member_id", "x", "y"],
        )
    )
    if curves.duplicated(["member_id", "x"]).any():
        raise ValueError(
            "Fit curves must contain unique member and concentration pairs."
        )
    if not curves.empty and (
        not np.isfinite(curves[["x", "y"]]).all().all() or curves.x.le(0).any()
    ):
        raise ValueError(
            "Fit curves require positive finite concentrations and finite predictions."
        )

    unverified = pd.Series(False, index=raw.index)
    if "x_transform" in raw:
        unverified = raw.x_transform.eq("unknown").fillna(False)
    unverified_members = set(raw.loc[unverified, "member_id"])
    raw = raw.loc[~unverified & np.isfinite(raw.x.astype(float)) & raw.x.ge(0)].copy()
    raw.loc[~np.isfinite(raw.y.astype(float)), "y"] = np.nan
    raw_groups = {key: group for key, group in raw.groupby("member_id", sort=False)}
    curve_groups = {
        key: group.sort_values("x")
        for key, group in curves.groupby("member_id", sort=False)
    }
    audit_frames = []
    audit_row_count = 0
    empty = pd.DataFrame(columns=["x", "y"])
    for _, constituents in members.groupby("aggregation_group", sort=False):
        if query_x is not None:
            points = query
        else:
            observations = [
                raw_groups.get(key, empty)["x"].to_numpy(dtype=float)
                for key in constituents.member_id
            ]
            ranges = [
                curve_groups[row.member_id]["x"].iloc[[0, -1]].to_numpy(dtype=float)
                for row in constituents.itertuples(index=False)
                if pd.isna(getattr(row, "fit_reason", None))
                and row.member_id in curve_groups
            ]
            edges = np.concatenate(ranges) if ranges else np.array([], dtype=float)
            grid = (
                np.geomspace(edges.min(), edges.max(), _FIT_GRID_POINTS)
                if edges.size
                else edges
            )
            points = np.unique(np.concatenate([*observations, edges, grid]))
        if not len(points):
            points = np.array([np.nan])
        audit_row_count += len(points) * len(constituents)
        if max_audit_rows is not None and audit_row_count > max_audit_rows:
            raise ValueError(
                "This aggregate would produce too many audit rows. Please choose "
                "explicit concentrations or fewer members."
            )
        for row in constituents.to_dict("records"):
            key = row["member_id"]
            normalized = (
                raw_groups.get(key, empty)
                .groupby("x")["y"]
                .agg(["mean", "count"])
                .reindex(points)
            )
            raw_values = normalized["mean"].to_numpy(dtype=float)
            curve = curve_groups.get(key)
            reason = row.get("fit_reason")
            fits = np.full(len(points), np.nan)
            if pd.isna(reason) and curve is not None:
                inside = (points >= curve.x.iloc[0]) & (points <= curve.x.iloc[-1])
                fits[inside] = np.interp(
                    np.log10(points[inside]),
                    np.log10(curve.x),
                    curve.y,
                    left=np.nan,
                    right=np.nan,
                )
            missing_reason = (
                reason
                if pd.notna(reason)
                else (
                    "No saved fit predictions"
                    if curve is None
                    else "Outside member fit range"
                )
            )
            audit_frames.append(
                pd.DataFrame(
                    {
                        **{
                            column: [value] * len(points)
                            for column, value in row.items()
                        },
                        "x": points,
                        "raw_y": raw_values,
                        "raw_replicates": normalized["count"]
                        .fillna(0)
                        .astype(int)
                        .to_numpy(),
                        "raw_reason": pd.Series(
                            np.where(
                                np.isfinite(raw_values),
                                None,
                                (
                                    "Raw X scale is unverified"
                                    if key in unverified_members
                                    else "No observation at this concentration"
                                ),
                            ),
                            dtype=object,
                        ),
                        "fit_y": fits,
                        "fit_reason": pd.Series(
                            np.where(np.isfinite(fits), None, missing_reason),
                            dtype=object,
                        ),
                    }
                )
            )
    audit = pd.concat(audit_frames, ignore_index=True)
    summary = (
        audit.dropna(subset=["x"])
        .groupby(
            ["aggregation_group", "x_unit", "y_unit", "x"],
            sort=False,
            as_index=False,
        )
        .agg(
            raw_mean=("raw_y", "mean"),
            raw_sd=("raw_y", "std"),
            raw_median=("raw_y", "median"),
            raw_n=("raw_y", "count"),
            fit_mean=("fit_y", "mean"),
            fit_sd=("fit_y", "std"),
            fit_median=("fit_y", "median"),
            fit_n=("fit_y", "count"),
            fit_min=("fit_y", "min"),
            fit_max=("fit_y", "max"),
        )
    )
    return AggregationReport(summary, audit, selected_raw)
