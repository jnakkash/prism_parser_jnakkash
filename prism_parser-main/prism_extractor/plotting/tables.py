"""Fit-parameter display and bounded table previews."""

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class TablePreview:
    data: pd.DataFrame
    total_rows: int
    total_columns: int

    @property
    def truncated(self) -> bool:
        return self.data.shape != (self.total_rows, self.total_columns)


def table_preview(
    table: pd.DataFrame, *, rows: int = 5, columns: int = 8
) -> TablePreview:
    """Return a bounded preview while preserving the original table for export."""
    if rows < 1 or columns < 1:
        raise ValueError("Preview dimensions must be positive.")
    return TablePreview(table.iloc[:rows, :columns].copy(), *table.shape)


def format_parameter(summary, parameter, *, uncertainty="auto", precision=3):
    """Format an estimate and saved uncertainty for presentation."""
    if uncertainty not in ("auto", "se", "ci", "none"):
        raise ValueError("Uncertainty must be auto, SE, CI or none.")
    estimate = summary[f"estimate.{parameter}"]
    se = summary.get(f"se.{parameter}", pd.Series(index=summary.index, dtype=float))
    lower = summary.get(
        f"ci.{parameter}_lower", pd.Series(index=summary.index, dtype=float)
    )
    upper = summary.get(
        f"ci.{parameter}_upper", pd.Series(index=summary.index, dtype=float)
    )

    def format_number(number):
        return f"{number:.{precision}g}"

    displayed = []
    for value, error, low, high in zip(estimate, se, lower, upper):
        if pd.isna(value):
            displayed.append("–")
            continue
        text = format_number(value)
        if uncertainty in ("auto", "se") and pd.notna(error):
            text += f" ± {format_number(error)}"
        elif uncertainty in ("auto", "ci") and pd.notna(low) and pd.notna(high):
            text += f" [{format_number(low)}, {format_number(high)}]"
        displayed.append(text)
    return pd.Series(displayed, index=summary.index, dtype="object")
