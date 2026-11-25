"""Resolve explicit dataset identities to experimental grouping metadata."""

from collections.abc import Sequence

import pandas as pd


class GroupResolver:
    """Join at most one grouping definition to each dataset identity."""

    def __init__(self, definitions: pd.DataFrame, keys: Sequence[str]):
        self.keys = tuple(keys)
        if not self.keys or len(set(self.keys)) != len(self.keys):
            raise ValueError("Grouping keys must be nonempty and unique.")
        self._validate_keys(definitions, "Grouping definitions")
        if definitions.duplicated(list(self.keys)).any():
            raise ValueError("Grouping definitions must have unique keys.")
        self._definitions = definitions.copy()

    def _validate_keys(self, frame: pd.DataFrame, name: str) -> None:
        if not frame.columns.is_unique:
            raise ValueError(f"{name} must have unique columns.")
        missing = set(self.keys) - set(frame.columns)
        if missing:
            raise ValueError(f"{name} are missing keys: {sorted(missing)}.")
        # The raw table identity has no analysis component.
        for key in self.keys:
            if key != "analysis_id" and frame[key].isna().any():
                raise ValueError(f"{name} contain missing {key} values.")
            if frame[key].eq("").any():
                raise ValueError(f"{name} contain empty {key} values.")

    def resolve(self, rows: pd.DataFrame, *, allow_unknown: bool = False) -> pd.DataFrame:
        """Preserve row order and index. Preview may keep unmatched groups unknown."""
        self._validate_keys(rows, "Rows")
        keys = list(self.keys)
        columns = self._definitions.columns.difference(keys, sort=False)
        overlap = set(columns) & set(rows.columns)
        if overlap:
            raise ValueError(f"Grouping columns already exist in rows: {sorted(overlap)}.")

        # Object keys let a nullable analysis column join uniformly across pandas
        # versions even when all its values are missing on one side.
        group_keys = self._definitions.astype(dict.fromkeys(keys, object))
        matched = rows[keys].astype(object).merge(
            group_keys, on=keys, how="left", sort=False, validate="many_to_one", indicator=True,
        )
        if not allow_unknown and matched["_merge"].ne("both").any():
            raise ValueError("No grouping definition for one or more dataset identities.")
        return rows.assign(**{column: matched[column].array for column in columns})
