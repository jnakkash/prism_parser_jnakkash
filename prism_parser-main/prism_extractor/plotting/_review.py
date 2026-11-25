"""Prepare opt-in plots from scoped data and supported saved equations."""

import math
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..curves import _equation, _input_table, predict_from_ecx, sample_saved_curve
from ..models.containers import AnalysisModel, PrismDoc, TableModel
from ..models.parsers import DocumentMeta
from ._style import MAX_FIGURES, MAX_QUERY_POINTS, query_values
from .curves import hue_col

DATASET_KEYS = ("source_file", "table_id", "analysis_id", "dataset_id")
SERIES_KEYS = ("origin", *DATASET_KEYS, "fit_key")
IDENTITY_COLUMNS = (
    "source_file",
    "origin",
    "table_source",
    "table_id",
    "analysis_source",
    "analysis",
    "analysis_id",
    "dataset_id",
    "dataset",
    "fit_key",
    "fit_uid",
)


@dataclass(frozen=True)
class FittedPlotData:
    """Numeric raw observations, sampled predictions, guide coordinates and fit decisions."""

    raw: pd.DataFrame
    curves: pd.DataFrame
    guides: pd.DataFrame
    audit: pd.DataFrame
    source_raw: pd.DataFrame | None = None


def _documents(source):
    if isinstance(source, Mapping):
        yield from source.items()
    elif isinstance(source, PrismDoc):
        yield source.prism_source, source
    else:
        raise TypeError(
            "Expected a Prism document or a mapping of source filenames to documents."
        )


def _source_name(filename, model, document):
    # Explicit mapping keys own a document. A concatenated doc retains child filenames.
    if document._analysis_origins is not None or document._table_origins is not None:
        return model.prism_source or filename or document.prism_source or "unknown"
    return filename or model.prism_source or document.prism_source or "unknown"


def analyses(source, selected=None):
    if isinstance(source, AnalysisModel):
        title = source.metadata.get("title", source.analysis_id)
        source = PrismDoc(
            DocumentMeta.model_construct(),
            analyses={title: source},
            prism_source=source.prism_source,
        )
    for filename, document in _documents(source):
        for key, model in document.analyses.items():
            title = model.metadata.get("title", key)
            if selected is not None and selected not in (key, model.analysis_id, title):
                continue
            yield document, key, model, _source_name(filename, model, document)


def _identity(
    document, name, model, filename, table_name=None, table=None, fit_key=None, fit=None
):
    origin = (document._analysis_origins or {}).get(name, ())
    return {
        "source_file": filename,
        "origin": origin,
        "table_source": table_name,
        "table_id": table.sheet_id if table is not None else None,
        "analysis_source": name,
        "analysis": model.metadata.get("title", name),
        "analysis_id": model.analysis_id,
        "dataset_id": fit.col_uid if fit is not None else None,
        "dataset": (fit.dataset_name or fit_key) if fit is not None else None,
        "fit_key": fit_key,
        "fit_uid": fit.fit_uid if fit is not None else None,
    }


def fitted_series(source, selected=None):
    for document, name, model, filename in analyses(source, selected):
        if model.results is None:
            continue
        for fit_key, fit in model.results.fits.items():
            table_name, table = _input_table(document, name, model, fit)
            yield _identity(
                document, name, model, filename, table_name, table, fit_key, fit
            ), table, fit


def reviewed_series(source, selected, excluded_fits, fit_filter):
    series = fitted_series(source, selected)
    if excluded_fits:
        series = list(series)
        scopes = Counter(_fit_scope(identity) for identity, _, _ in series)
        if any(scopes.get(key, 0) > 1 for key in excluded_fits):
            raise ValueError(
                "A fit exclusion matches multiple saved series. Include the document origin in the key."
            )
    for identity, table, fit in series:
        decision = fit_filter.evaluate(fit) if fit_filter is not None else {}
        reason = None
        if excluded_fits:
            scope = _fit_scope(identity)
            reason = excluded_fits.get(
                (identity["origin"], *scope), excluded_fits.get(scope)
            )
        if decision.get("included") is False:
            reason = reason or decision["reason"]
        yield identity, table, fit, decision, reason


def _fit_scope(identity):
    return tuple(identity[key] for key in (*DATASET_KEYS, "fit_uid"))


def _table_rows(table, *, keep_missing=False):
    frame = table.to_long_format(keep_missing=keep_missing)
    if "x" not in frame.columns or "y" not in frame.columns:
        return None
    label = hue_col(frame)
    if label and label != "dataset":
        frame = frame.rename(columns={label: "dataset"})
    frame = frame.rename(columns={"col_uid": "dataset_id"})
    if "dataset_id" not in frame:
        frame["dataset_id"] = None
    labels = table.data.columns.get_level_values(0)
    if table.column_uids:
        pass  # exact per-column UIDs, even when labels repeat
    elif table.column_assignment_inferred or len(labels.unique()) != len(
        table.dataset_ids
    ):
        frame["dataset_id"] = None
    else:
        names_per_id = Counter(table.column_map.values())
        frame.loc[frame["dataset_id"].map(names_per_id).ne(1), "dataset_id"] = None
    return frame


def raw_rows(source):
    if isinstance(source, pd.DataFrame):
        frame = source.copy()
        if "Dataset" in frame and "dataset" not in frame:
            frame = frame.rename(columns={"Dataset": "dataset"})
        return frame
    if isinstance(source, TableModel):
        source = PrismDoc(
            DocumentMeta.model_construct(),
            tables={source.sheet_id: source},
            prism_source=source.prism_source,
        )
    frames, unavailable = [], []
    unavailable_count = 0
    for filename, document in _documents(source):
        for name, table in document.tables.items():
            frame = _table_rows(table)
            metadata = {
                "source_file": _source_name(filename, table, document),
                "origin": (document._table_origins or {}).get(name, ()),
                "table_source": name,
                "table_id": table.sheet_id,
                "analysis_id": None,
            }
            if frame is None:
                unavailable_count += 1
                if len(unavailable) < MAX_FIGURES:
                    unavailable.append((metadata["source_file"], name))
                continue
            frames.append(_stamp(frame, metadata))
    raw = _concat(frames)
    if unavailable_count:
        raw.attrs.update(
            unavailable_tables=tuple(unavailable),
            unavailable_table_count=unavailable_count,
        )
    return raw


def _stamp(frame, metadata):
    return frame.assign(
        **{key: [value] * len(frame) for key, value in metadata.items()}
    )


def _concat(frames):
    return (
        pd.concat(frames, ignore_index=True, sort=False) if frames else pd.DataFrame()
    )


def resolve_rows(frame, resolver):
    if resolver is None or frame.empty:
        return frame
    # Unresolved/inferred response columns may be displayed without grouping.
    keys = list(resolver.keys)
    if "origin" in frame and "origin" not in keys:
        scoped = frame[[*keys, "origin"]].drop_duplicates()
        if scoped.duplicated(keys).any():
            raise ValueError(
                "Grouping keys match multiple document origins. Include the origin in the grouping keys."
            )
    resolved = (
        frame[keys].drop(columns="analysis_id", errors="ignore").notna().all(axis=1)
    )
    if resolved.all():
        return resolver.resolve(frame, allow_unknown=True)
    eligible = resolver.resolve(frame.loc[resolved], allow_unknown=True)
    if eligible.empty:
        return frame.assign(
            **{column: None for column in eligible.columns.difference(frame.columns)}
        )
    return pd.concat([eligible, frame.loc[~resolved]]).sort_index(kind="stable")


def validate_bounds(bounds, name, scale):
    if bounds is None:
        return
    if len(bounds) != 2:
        raise ValueError(f"{name} bounds require two values.")
    low, high = bounds
    if (
        not all(math.isfinite(value) for value in bounds)
        or low >= high
        or (scale == "log" and low <= 0)
    ):
        raise ValueError(
            f"{name} bounds must be finite, increasing and positive for logarithmic axes."
        )


def _observations(table, fit, transform, *, preserve_source=False):
    if (
        table is None
        or table.column_assignment_inferred
        or "XData" not in table.data.index.names
    ):
        return pd.DataFrame(), None
    raw = _table_rows(table, keep_missing=preserve_source)
    if raw is None:
        return pd.DataFrame(), None
    raw = raw.loc[raw.dataset_id.eq(fit.col_uid)].copy()
    source = raw[["x", "y"]].rename(columns={"x": "source_x", "y": "source_y"}) if preserve_source else None
    raw[["x", "y"]] = raw[["x", "y"]].apply(pd.to_numeric, errors="coerce")
    x_finite = np.isfinite(raw.x)
    y_finite = np.isfinite(raw.y)
    x_valid = x_finite
    if transform == "log10":
        with np.errstate(over="ignore", under="ignore"):
            raw["x"] = np.power(10.0, raw.x)
        x_valid = x_finite & np.isfinite(raw.x) & raw.x.gt(0)
    raw["x_transform"] = transform
    retained = raw.loc[x_valid & y_finite].copy()
    if source is None:
        return retained, None

    raw_usable = x_valid & y_finite & raw.x.ge(0) & (transform != "unknown")
    reason = pd.Series(None, index=raw.index, dtype=object)
    reason.loc[~y_finite] = "Missing or nonfinite response"
    reason.loc[raw.x.lt(0)] = "Negative concentration"
    if transform == "unknown":
        reason[:] = "Unverified X transform"
    if transform == "log10":
        reason.loc[~x_valid] = "Saved log X is outside the representable concentration range"
    reason.loc[~x_finite] = "Missing or nonfinite saved X"
    return retained, raw.assign(
        source_x=source.source_x, source_y=source.source_y,
        x=raw.x.where(x_valid & (transform != "unknown")),
        raw_usable=raw_usable, raw_reason=reason,
    )


def _sample_bounds(raw, xlim, padding):
    positive = raw.loc[raw["x"].gt(0), "x"] if not raw.empty else pd.Series(dtype=float)
    if xlim is not None:
        low, high = xlim
        if low > 0:
            return xlim
        # Zero can bound a linear display. The saved equation samples only positive concentrations.
        inside = positive.loc[positive.lt(high)]
        first = (
            float(inside.min())
            if len(inside)
            else max(high / 1_000, float(np.nextafter(0.0, 1.0)))
        )
        return first, high
    if positive.empty:
        return None
    low, high = positive.min(), positive.max()
    low_log, high_log = math.log10(low), math.log10(high)
    margin = (high_log - low_log) * padding / 100
    return low * 10**-margin, high * 10**margin


def prepare_fitted(
    source,
    selected=None,
    *,
    resolver=None,
    xlim=None,
    ecx=None,
    x_padding_pct=10,
    fit_filter=None,
    excluded_fits=None,
    require_observed_range=False,
    raw_x_transform=None,
    preserve_source_observations=False,
    max_query_points=MAX_QUERY_POINTS,
):
    validate_bounds(xlim, "Concentration X", "linear")
    if xlim is not None and xlim[0] < 0:
        raise ValueError("Concentration bounds must be nonnegative.")
    if not math.isfinite(x_padding_pct) or x_padding_pct < 0:
        raise ValueError("X padding must be a finite nonnegative percentage.")
    if raw_x_transform not in (None, "linear", "log10"):
        raise ValueError("Confirm the raw X scale as linear or log10.")
    guides = query_values(ecx, max_query_points)
    if any(not math.isfinite(value) or not 0 < value < 100 for value in guides):
        raise ValueError("ECx guides must be strictly between 0 and 100.")
    raw_rows, predictions, guide_rows, audit, source_rows = [], [], [], [], []
    for identity, table, fit, decision, reason in reviewed_series(
        source, selected, excluded_fits, fit_filter
    ):
        guide_errors = []
        try:
            equation = _equation(fit)
        except ValueError as exc:
            reason = reason or str(exc)
            transform = raw_x_transform or "unknown"
        else:
            transform = equation.x_transform
        raw, source_raw = _observations(table, fit, transform, preserve_source=preserve_source_observations)
        if source_raw is not None and not source_raw.empty:
            source_rows.append(_stamp(source_raw, identity))
        try:
            if table is None:
                reason = reason or "No unique linked input table and dataset"
            bounds = _sample_bounds(raw, xlim, x_padding_pct)
            if require_observed_range:
                bounds = _sample_bounds(raw, None, 0)
                if bounds is None:
                    reason = reason or "No verified observed concentration range"
            if not reason:
                curve = sample_saved_curve(fit, x_range=bounds)
                predictions.append(_stamp(curve.drop_duplicates("x"), identity))
                for value in guides:
                    try:
                        guide = predict_from_ecx(fit, value)
                    except ValueError as exc:
                        guide_errors.append(f"EC{value:g}: {exc}")
                    else:
                        guide_rows.append({**identity, **guide._asdict()})
        except (ValueError, OverflowError) as exc:
            reason = reason or str(exc)
        if not raw.empty:
            raw_rows.append(_stamp(raw, identity))
        audit.append(
            {
                **identity,
                "fit_status": fit.status,
                "equation": fit.model_name or fit.equation,
                **decision,
                "fit_reason": reason,
                "guide_warnings": "; ".join(guide_errors) or None,
            }
        )
    audit_frame = pd.DataFrame(audit).assign(
        fit_reason=pd.Series([row["fit_reason"] for row in audit], dtype=object),
        guide_warnings=pd.Series([row["guide_warnings"] for row in audit], dtype=object),
    )
    pieces = (
        (_concat(raw_rows), ["x", "y", "x_transform"]),
        (_concat(predictions), ["x", "y"]),
        (pd.DataFrame(guide_rows), ["x", "y", "ecx"]),
        (
            audit_frame,
            ["fit_status", "equation", "fit_reason", "guide_warnings"],
        ),
    )
    frames = [
        (
            frame
            if not frame.empty
            else pd.DataFrame(columns=[*IDENTITY_COLUMNS, *columns])
        )
        for frame, columns in pieces
    ]
    source_observations = None
    if preserve_source_observations:
        source_observations = _concat(source_rows)
        if source_observations.empty:
            source_observations = pd.DataFrame(columns=[
                *IDENTITY_COLUMNS, "source_x", "source_y", "x", "y", "x_transform", "raw_usable", "raw_reason",
            ])
        source_observations = resolve_rows(source_observations, resolver)
    return FittedPlotData(
        *(resolve_rows(frame, resolver) for frame in frames), source_raw=source_observations,
    )
