"""Evaluate supported saved Prism dose-response models using unlogged concentration."""

import math
from collections.abc import Iterable, Sequence
from numbers import Real
from typing import NamedTuple

import numpy as np
import pandas as pd

from .models.containers import AnalysisModel, PrismDoc, TableModel
from .models.results import DatasetFit


class CurvePrediction(NamedTuple):
    """Concentration, response, and percent of the fitted range from Bottom to Top."""

    x: float
    y: float
    ecx: float


class _Equation(NamedTuple):
    midpoint: str
    x_transform: str
    definitions: tuple[str, ...]


_EQUATIONS = {
    "[inhibitor] vs. response -- variable slope": _Equation(
        "IC50", "linear", ("y=bottom+(top-bottom)/(1+(ic50/x)^hillslope)",)
    ),
    "log(inhibitor) vs. response -- variable slope": _Equation(
        "logIC50", "log10", ("y=bottom+(top-bottom)/(1+10^((logic50-x)*hillslope))",)
    ),
    "[agonist] vs. response -- variable slope": _Equation(
        "EC50",
        "linear",
        (
            "y=bottom+(x^hillslope)*(top-bottom)/(x^hillslope+ec50^hillslope)",
            "y=bottom+(top-bottom)/(1+(ec50/x)^hillslope)",
        ),
    ),
    "log(agonist) vs. response -- variable slope": _Equation(
        "logEC50", "log10", ("y=bottom+(top-bottom)/(1+10^((logec50-x)*hillslope))",)
    ),
}


def _equation(fit: DatasetFit) -> _Equation:
    if fit.model_comparison:
        raise ValueError("Saved model comparisons do not identify a single supported equation")
    name = (fit.model_name or fit.equation or "").strip().casefold()
    equation = _EQUATIONS.get(name.removesuffix(" (four parameters)"))
    if fit.model_name is not None or fit.model_definition is not None:
        definition = "".join((fit.model_definition or "").split()).casefold()
        if not fit.model_name or equation is None or definition not in equation.definitions:
            raise ValueError("Unsupported saved Prism equation name or symbolic definition")
    if equation is None:
        raise ValueError("Unsupported or missing saved Prism equation")
    return equation


def _parameter(fit: DatasetFit, name: str):
    # Prism writes "LogIC50" in some files and "logIC50" in others.
    found = fit.parameters.get(name)
    return found or next((p for key, p in fit.parameters.items() if key.casefold() == name.casefold()), None)


def _estimate(fit: DatasetFit, name: str) -> float | None:
    parameter = _parameter(fit, name)
    return parameter.estimates[0] if parameter and parameter.estimates else None


class _Hill(NamedTuple):
    bottom: float
    top: float
    slope: float
    log_midpoint: float

    @property
    def span(self) -> float:
        return self.top - self.bottom

    def from_x(self, x: float) -> CurvePrediction:
        exponent = (self.log_midpoint - math.log10(x)) * self.slope * math.log(10)
        odds = math.exp(-abs(exponent))
        fraction = (odds if exponent >= 0 else 1) / (1 + odds)
        return CurvePrediction(x, self.bottom + self.span * fraction, 100 * fraction)

    def inverse(self, distance_from_bottom: float, distance_from_top: float) -> float:
        log_odds = math.log10(distance_from_bottom) - math.log10(distance_from_top)
        return _concentration(self.log_midpoint + log_odds / self.slope)


def _hill(fit: DatasetFit, equation: _Equation) -> _Hill:
    if fit.status.casefold() not in {"unknown", "completed"}:
        raise ValueError("Saved fit status must indicate a completed fit")
    names = ("Bottom", "Top", "HillSlope", equation.midpoint)
    if any((p := _parameter(fit, name)) and len(p.estimates) > 1 for name in names):
        raise ValueError("Saved fit has multiple replicate estimates")
    bottom, top, slope, midpoint = (_estimate(fit, name) for name in names)
    if any(value is None or not math.isfinite(value) for value in (bottom, top, slope, midpoint)):
        raise ValueError(f"Fit requires finite Bottom, Top, HillSlope, and {equation.midpoint} estimates")
    if top <= bottom or not math.isfinite(top - bottom) or slope == 0:
        raise ValueError("Fit requires Top > Bottom, a finite response range, and nonzero HillSlope")
    if equation.x_transform == "linear":
        if midpoint <= 0:
            raise ValueError(f"Fit requires a positive {equation.midpoint}")
        midpoint = math.log10(midpoint)
    return _Hill(bottom, top, slope, midpoint)


def _concentration(log_x: float) -> float:
    try:
        x = 10.0**log_x
    except OverflowError:
        raise ValueError("Predicted concentration is outside the representable range") from None
    if not math.isfinite(x) or x <= 0:
        raise ValueError("Predicted concentration is outside the representable range")
    return x


def _finite_number(value: float, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def predict_from_x(fit: DatasetFit, x: float) -> CurvePrediction:
    """Predict response and ECx at a finite, positive, unlogged concentration."""
    x = _finite_number(x, "Concentration")
    if x <= 0:
        raise ValueError("Concentration must be positive")
    return _hill(fit, _equation(fit)).from_x(x)


def predict_from_y(fit: DatasetFit, y: float) -> CurvePrediction:
    """Predict concentration and ECx at a response strictly inside the fitted range."""
    y = _finite_number(y, "Response")
    hill = _hill(fit, _equation(fit))
    if not hill.bottom < y < hill.top:
        raise ValueError("Response must be strictly between Bottom and Top")
    x = hill.inverse(y - hill.bottom, hill.top - y)
    return CurvePrediction(x, y, 100 * ((y - hill.bottom) / hill.span))


def predict_from_ecx(fit: DatasetFit, ecx: float) -> CurvePrediction:
    """Predict concentration and response at a percentage strictly between 0 and 100."""
    ecx = _finite_number(ecx, "ECx")
    if not 0 < ecx < 100:
        raise ValueError("ECx must be strictly between 0 and 100")
    hill = _hill(fit, _equation(fit))
    x = hill.inverse(ecx, 100 - ecx)
    return CurvePrediction(x, hill.bottom + hill.span * (ecx / 100), ecx)


def sample_saved_curve(
    fit: DatasetFit, x_range: tuple[float, float] | None = None, n_points: int = 200
) -> pd.DataFrame:
    """Sample a validated curve on a log-spaced grid in unlogged concentration units."""
    hill = _hill(fit, _equation(fit))
    if x_range is None:
        lo = _concentration(hill.log_midpoint - 3)
        hi = _concentration(hill.log_midpoint + 3)
    else:
        lo, hi = (_finite_number(value, "Concentration bound") for value in x_range)
    if not 0 < lo <= hi:
        raise ValueError("Concentration bounds must be positive and in ascending order")
    if not isinstance(n_points, (int, np.integer)) or isinstance(n_points, bool) or n_points < 1:
        raise ValueError("Number of samples must be a positive integer")
    points = np.geomspace(lo, hi, n_points)
    return pd.DataFrame({"x": points, "y": [hill.from_x(x).y for x in points]})


def _select_fit(
    source: PrismDoc | AnalysisModel, dataset: str, analysis: str | None
) -> tuple[str, AnalysisModel, str, DatasetFit]:
    if isinstance(source, PrismDoc):
        models = source.analyses.items()
    else:
        models = [(source.metadata.get("title", source.analysis_id), source)]
    models = list(models)

    def same(names, wanted, loose):  # loose: Prism labels often carry stray spaces or case differences
        return any(isinstance(n, str) and (n == wanted or loose and n.strip().casefold() == wanted.strip().casefold())
                   for n in names)

    def pick(loose):
        return [(key, model) for key, model in models
                if analysis is None or same((key, model.analysis_id, model.metadata.get("title")), analysis, loose)]

    selected = pick(False) or pick(True)
    if not selected:
        names = ", ".join(repr(key) for key, _ in models[:15])
        raise KeyError(f"Analysis {analysis!r} was not found. Available analyses: {names or 'none'}")

    def fits(loose):
        return [(key, model, fit_key, fit) for key, model in selected if model.results is not None
                for fit_key, fit in model.results.fits.items()
                if same((fit_key, fit.dataset_name, fit.col_uid, fit.fit_uid), dataset, loose)]

    matches = fits(False) or fits(True)
    if not matches:
        names = sorted({fit_key for _, model in selected if model.results is not None for fit_key in model.results.fits})
        shown = ", ".join(repr(n) for n in names[:15])
        raise KeyError(f"Saved fit for dataset {dataset!r} was not found. Fitted datasets: {shown or 'none'}")
    if len(matches) != 1:
        choices = ", ".join(
            f"{key!r} ({model.analysis_id}), {fit_key!r} ({fit.fit_uid or fit.col_uid})"
            for key, model, fit_key, fit in matches
        )
        raise ValueError(f"Saved fit for dataset {dataset!r} is ambiguous. Matches: {choices}")
    return matches[0]


def _input_table(
    document: PrismDoc, analysis_key: str, model: AnalysisModel, fit: DatasetFit
) -> tuple[str | None, TableModel | None]:
    if not fit.col_uid or (
        model.input_dataset_ids is not None and fit.col_uid not in model.input_dataset_ids
    ):
        return None, None
    tables: Iterable[tuple[str, TableModel]] = document.tables.items()
    if document._analysis_origins is not None:
        origin = document._analysis_origins.get(analysis_key)
        if origin is None:
            return None, None
        table_origins = document._table_origins or {}
        tables = (
            (name, table) for name, table in document.tables.items() if table_origins.get(name) == origin
        )
    matches = [
        (name, table)
        for name, table in tables
        if fit.col_uid in table.dataset_ids
        and (table.prism_source or document.prism_source) == (model.prism_source or document.prism_source)
        and (
            model.input_dataset_ids is not None
            or name in model.input_tables
            or table.sheet_id in model.input_tables
        )
    ]
    if not matches:
        # A fit of a Transform X result reads that result table, which keeps its own X and dataset IDs.
        origins = document._analysis_origins
        matches = [
            (name, table)
            for key, other in document.analyses.items()
            if other.metadata.get("x_transform") == "log10"
            and (origins is None or origins.get(key) == origins.get(analysis_key))
            and (other.prism_source or document.prism_source) == (model.prism_source or document.prism_source)
            for name, table in other.result_tables.items()
            if fit.col_uid in table.dataset_ids
        ]
    return matches[0] if len(matches) == 1 else (None, None)


def transform_x_sources(document: PrismDoc) -> dict[str, str]:
    """Output dataset ID → raw input dataset ID for plain log10 Transform X analyses.

    Prism writes the output columns in the input order (idx A, B, ...). A table is linked only
    when the column counts and every title match, so a renamed or changed column links nothing.
    """
    titles = {uid: title for table in document.tables.values() for title, uid in table.column_map.items()}
    links = {}
    for model in document.analyses.values():
        if model.metadata.get("x_transform") != "log10" or not model.input_dataset_ids:
            continue
        for table in model.result_tables.values():
            outputs = list(dict.fromkeys(table.column_uids or []))
            output_titles = {uid: title for title, uid in table.column_map.items()}
            pairs = list(zip(model.input_dataset_ids, outputs))
            if len(outputs) == len(model.input_dataset_ids) and all(
                titles.get(source) is not None and titles.get(source) == output_titles.get(output)
                for source, output in pairs
            ):
                links.update((output, source) for source, output in pairs)
    return links


def _observed_bounds(
    table: TableModel | None, fit: DatasetFit, equation: _Equation
) -> tuple[float, float] | None:
    if table is None or table.column_assignment_inferred or "XData" not in table.data.index.names:
        return None

    # The name map can lose information if two datasets share a label on this sheet.
    labels = table.data.columns.get_level_values(0)
    if len(labels.unique()) != len(table.dataset_ids):
        return None
    columns = [name for name, uid in table.column_map.items() if uid == fit.col_uid]
    if not columns:
        return None
    responses = table.data.loc[:, labels.isin(columns)].apply(pd.to_numeric, errors="coerce")
    x_values = pd.to_numeric(table.data.index.get_level_values("XData"), errors="coerce")
    observed = x_values[np.isfinite(responses).any(axis=1).to_numpy() & np.isfinite(x_values)]
    if equation.x_transform == "linear":
        observed = observed[observed >= 0]
    return (float(observed.min()), float(observed.max())) if len(observed) else None


def observed_range(table: TableModel | None, fit: DatasetFit) -> tuple[float, float] | None:
    """Measured X range of the fit's input table in the table's own X units, or None when it cannot be verified."""
    return _observed_bounds(table, fit, _equation(fit))


def is_extrapolated(fit: DatasetFit, x: float, bounds: tuple[float, float] | None) -> bool | None:
    """Is the unlogged concentration ``x`` outside ``bounds``? None when the observed range is unverified."""
    if bounds is None:
        return None
    log_axis = _equation(fit).x_transform == "log10"
    table_x = math.log10(x) if log_axis else x
    abs_tol = 1e-12 if log_axis else 0.0
    lo, hi = bounds
    return (
        (table_x < lo and not math.isclose(table_x, lo, rel_tol=1e-12, abs_tol=abs_tol))
        or (table_x > hi and not math.isclose(table_x, hi, rel_tol=1e-12, abs_tol=abs_tol))
    )


def curve_lookup(
    source: PrismDoc | AnalysisModel,
    dataset: str,
    *,
    analysis: str | None = None,
    x: float | Sequence[float] | None = None,
    y: float | Sequence[float] | None = None,
    ecx: float | Sequence[float] | None = None,
) -> pd.DataFrame:
    """Evaluate the exact saved fit at the supplied X, Y and/or ECx query values."""
    queries = [
        (kind, value, predict)
        for kind, values, predict in (
            ("x", x, predict_from_x),
            ("y", y, predict_from_y),
            ("ecx", ecx, predict_from_ecx),
        )
        if values is not None
        for value in (values if isinstance(values, Sequence) and not isinstance(values, str) else [values])
    ]
    if not queries:
        raise ValueError("Provide at least one concentration X, response Y, or ECx value")
    analysis_key, model, fit_key, fit = _select_fit(source, dataset, analysis)
    equation = _equation(fit)
    document = source if isinstance(source, PrismDoc) else None
    input_name, table = (
        _input_table(document, analysis_key, model, fit) if document is not None else (None, None)
    )
    bounds = _observed_bounds(table, fit, equation)
    metadata = {
        "source_file": model.prism_source or (document.prism_source if document is not None else None),
        "analysis": model.metadata.get("title", analysis_key),
        "analysis_source": analysis_key,
        "analysis_id": model.analysis_id,
        "input_tables": ", ".join(model.input_tables),
        "input_table": input_name,
        "input_table_id": table.sheet_id if table is not None else None,
        "dataset": fit.dataset_name or fit_key,
        "col_uid": fit.col_uid,
        "fit_uid": fit.fit_uid,
        "fit_status": fit.status,
        "model": fit.model_name or fit.equation,
        "x_transform": equation.x_transform,
        "unit_status": "unknown",
    }
    records = []
    for kind, value, predict in queries:
        prediction = predict(fit, value)
        extrapolated = is_extrapolated(fit, prediction.x, bounds)
        records.append({
            **metadata,
            "lookup": f"given_{kind}",
            "requested_x": value if kind == "x" else None,
            "requested_y": value if kind == "y" else None,
            "requested_ecx": value if kind == "ecx" else None,
            "inferred_x": prediction.x,
            "inferred_y": prediction.y,
            "inferred_ecx": prediction.ecx,
            "extrapolated": extrapolated,
        })
    return pd.DataFrame(records)
