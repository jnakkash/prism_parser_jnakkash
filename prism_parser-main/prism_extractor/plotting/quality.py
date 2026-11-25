"""Review saved fitted estimates against explicit uncertainty thresholds."""

import math
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext

from ..models.results import DatasetFit


@dataclass(frozen=True)
class FitFilter:
    """Evaluate a named parameter using thresholds expressed as percentages."""

    parameter: str
    max_relative_se: float | None = None
    max_relative_ci_width: float | None = None

    def __post_init__(self):
        if not self.parameter.strip():
            raise ValueError("A parameter name is required.")
        limits = (self.max_relative_se, self.max_relative_ci_width)
        if all(limit is None for limit in limits):
            raise ValueError("At least one uncertainty threshold is required.")
        if any(limit is not None and (not math.isfinite(limit) or limit < 0) for limit in limits):
            raise ValueError("Uncertainty thresholds must be finite and nonnegative.")

    def evaluate(self, fit: DatasetFit) -> dict[str, bool | str | float | None]:
        """Report inclusion and uncertainty without modifying the saved fit."""
        parameter = fit.parameters.get(self.parameter)
        result = {
            "parameter": self.parameter,
            "max_relative_se": self.max_relative_se,
            "max_relative_ci_width": self.max_relative_ci_width,
            "included": False,
            "reason": "missing estimate",
            "estimate": None,
            "relative_se_pct": None,
            "relative_ci_width_pct": None,
            "ci_level": parameter.ci_level if parameter else None,
        }
        if parameter is None or not parameter.estimates:
            return result
        if len(parameter.estimates) != 1:
            result["reason"] = "multiple estimates for the selected parameter"
            return result
        estimate = parameter.estimates[0]
        if estimate is None:
            return result
        if not math.isfinite(estimate) or estimate == 0:
            result["reason"] = "nonfinite or zero estimate"
            result["estimate"] = estimate if math.isfinite(estimate) else None
            return result

        result["estimate"] = estimate
        se = parameter.se[0] if parameter.se else None
        lower = parameter.ci_lower[0] if parameter.ci_lower else None
        upper = parameter.ci_upper[0] if parameter.ci_upper else None
        reasons = []
        # This precision covers subtraction across the full exponent range of
        # saved floats. The exact decimal operands also avoid CI cancellation.
        with localcontext(Context(prec=700)):
            magnitude = abs(Decimal(str(estimate)))
            uncertainty = Decimal(str(se)) if se is not None and math.isfinite(se) and se >= 0 else None
            width = None
            if (lower is not None and upper is not None and lower <= upper
                    and math.isfinite(lower) and math.isfinite(upper)):
                width = Decimal(str(upper)) - Decimal(str(lower))
            for field, value, limit, label in (
                ("relative_se_pct", uncertainty, self.max_relative_se, "standard error"),
                ("relative_ci_width_pct", width, self.max_relative_ci_width, "confidence interval width"),
            ):
                scaled = 100 * value if value is not None else None
                percent = float(scaled / magnitude) if scaled is not None else None
                if percent is not None and math.isfinite(percent):
                    result[field] = percent
                    if limit is not None:
                        threshold = Decimal(limit) if isinstance(limit, int) else Decimal(str(limit))
                        if scaled > magnitude * threshold:
                            reasons.append(f"relative {label} exceeds threshold")
                elif limit is not None:
                    reasons.append(f"missing or invalid {label}")
        result["included"] = not reasons
        result["reason"] = ", ".join(reasons) if reasons else "within the requested thresholds"
        return result
