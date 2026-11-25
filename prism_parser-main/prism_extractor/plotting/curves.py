"""Shared helpers for long-format plotting frames."""

from typing import Optional

import pandas as pd


def hue_col(df: pd.DataFrame) -> Optional[str]:
    """Return the dataset-grouping column name in a long-format DataFrame."""
    for c in ("Dataset", "dataset"):
        if c in df.columns:
            return c
    return None
