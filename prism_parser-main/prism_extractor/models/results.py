"""
Typed result models per analysis class.

Each model has a `from_raw` validator that transforms the UUID-keyed
results.json structure into clean, usable data.

Use `parse_results(analysis_class, raw_data)` as the entry point.
Returns (model, None) on success or (None, error_str) on failure.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, ClassVar, Dict, List, Optional, Tuple

from pydantic import BaseModel, model_validator


class ParameterResult(BaseModel):
    """Fitted estimates for one parameter across replicates."""

    estimates: List[Optional[float]] = []
    se: List[Optional[float]] = []
    ci_lower: List[Optional[float]] = []
    ci_upper: List[Optional[float]] = []
    ci_level: float = 95.0


class GoodnessOfFit(BaseModel):
    """Goodness-of-fit statistics for one model fit."""

    df: Optional[float] = None
    r2: Optional[float] = None
    adj_r2: Optional[float] = None
    ss: Optional[float] = None
    syx: Optional[float] = None
    rmse: Optional[float] = None
    aicc: Optional[float] = None


class DatasetFit(BaseModel):
    """Curve-fit result for a single dataset column."""

    status: str = "unknown"
    col_uid: Optional[str] = None
    dataset_name: Optional[str] = None
    equation: Optional[str] = None
    fit_uid: Optional[str] = None
    model_name: Optional[str] = None
    model_definition: Optional[str] = None
    model_comparison: bool = False
    parameters: Dict[str, ParameterResult] = {}
    goodness_of_fit: Optional[GoodnessOfFit] = None


class NonlinearRegressionResults(BaseModel):
    """Typed results for NONLINEAR_REGRESSION analyses."""

    SUMMARY_GROUP_ORDER: ClassVar[List[str]] = ["info", "estimate", "ci", "se", "gof"]

    overall_status: str = "unknown"
    fits: Dict[str, DatasetFit] = {}

    @model_validator(mode="before")
    @classmethod
    def _transform(cls, data: Any) -> Any:
        content = data.get("content", {})
        status = content.get("status", {}).get("error", "unknown")
        models = content.get("models", {})

        columns = {key: model.get("id", {}).get("col", {}) for key, model in models.items()}
        titles = Counter(col.get("title", "unknown") for col in columns.values())
        fits = {}
        for model_id, model in models.items():
            col = columns[model_id]
            col_title = col.get("title", "unknown")
            col_uid = col.get("uid")
            value = model.get("value", {})
            fit_status = value.get("status", "unknown")

            # Equation: take first replicate's string
            eq_map = value.get("equation", {})
            equation = next(
                (v.get("value") for v in eq_map.values() if isinstance(v, dict)),
                None,
            )

            # Parameters: estimates, SE, CI per param across replicates
            raw_params = value.get("parameters", {})
            parameters = {}
            for param_name, replicates in raw_params.items():
                estimates, se_vals, ci_lowers, ci_uppers = [], [], [], []
                ci_level = 95.0
                for rep in replicates.values():
                    v = rep.get("value", {})
                    estimates.append(v.get("estimate"))
                    raw_se = v.get("se")
                    se_vals.append(None if raw_se == "undefined" else raw_se)
                    ci = v.get("ci", {})
                    ci_level = ci.get("level", 95.0)
                    lower = ci.get("lower")
                    upper = ci.get("upper")
                    ci_lowers.append(None if lower == "undefined" else lower)
                    ci_uppers.append(None if upper == "undefined" else upper)
                parameters[param_name] = ParameterResult(
                    estimates=estimates,
                    se=se_vals,
                    ci_lower=ci_lowers,
                    ci_upper=ci_uppers,
                    ci_level=ci_level,
                )

            # Goodness of fit
            gof_raw = value.get("goodnessOfFit", {})
            gof = None
            if gof_raw:
                r2 = next((v.get("value") for v in gof_raw.get("r2", {}).values()), None)
                ss = next((v.get("value") for v in gof_raw.get("ss", {}).values()), None)
                gof = GoodnessOfFit(
                    df=gof_raw.get("df"),
                    r2=r2,
                    adj_r2=gof_raw.get("adjR2"),
                    ss=ss,
                    syx=gof_raw.get("syx"),
                    rmse=gof_raw.get("rmse"),
                    aicc=gof_raw.get("aicc"),
                )

            fit_key = col_title
            if titles[col_title] > 1:
                candidate = f"{col_title} ({col_uid or model_id})"
                fit_key = candidate
                suffix = 2
                while fit_key in titles or fit_key in fits:
                    fit_key = f"{candidate} [{suffix}]"
                    suffix += 1
            fits[fit_key] = DatasetFit(
                status=fit_status,
                col_uid=col_uid,
                dataset_name=col_title,
                equation=equation,
                fit_uid=model_id,
                parameters=parameters,
                goodness_of_fit=gof,
            )

        return {"overall_status": status, "fits": fits}


# Registry: analysisClass string → result model class
_REGISTRY: Dict[str, type] = {
    "NONLINEAR_REGRESSION": NonlinearRegressionResults,
}

# Union of all supported result types — extend as new analysis classes are registered
AnalysisResults = NonlinearRegressionResults


def parse_results(analysis_class: str, raw_data: dict) -> Tuple[Optional[BaseModel], Optional[str]]:
    """Parse results.json into a typed model.

    Returns:
        (model, None) on success
        (None, error_message) if unsupported or parsing fails
    """
    model_cls = _REGISTRY.get(analysis_class)
    if model_cls is None:
        return None, f"No result model registered for analysis class '{analysis_class}'"
    try:
        return model_cls.model_validate(raw_data), None
    except Exception as e:
        return None, str(e)
