"""Real Prism files against their raw archive: parsing, the merge and the fit table lose and duplicate nothing.

The files are not in the repository. Point ``PRISM_FILES_DIR`` at a folder of ``.prism`` files (default: this folder);
the module is skipped when there are none, as in CI.
"""

import math
import os
from functools import lru_cache
from pathlib import Path

import pandas as pd
import pytest

from prism_extractor import PrismParser
from prism_extractor.models.results import NonlinearRegressionResults
from skills.prism_data_table import data_table

from test_extraction_fidelity import _number, assert_tables_hold_every_numeric_cell, numeric_cells

FILES = sorted(Path(os.environ.get("PRISM_FILES_DIR") or Path(__file__).parent).glob("*.prism"))

if not FILES:
    pytest.skip("no real .prism files (set PRISM_FILES_DIR)", allow_module_level=True)


@lru_cache(maxsize=None)
def _doc(path):
    return PrismParser(str(path)).parse()


def parsed_numeric_cells(doc):
    """Numeric data cells of every parsed data table (the X and row-title index are not measurements)."""
    return sum(numeric_cells(table.data.to_numpy().ravel())[0] for table in doc.tables.values())


def parsed_x(doc):
    """The X of every numeric data cell, as the merge gives it: XData, else the row title or row number."""
    xs = []
    for table in doc.tables.values():
        index = table.data.index
        level = index.get_level_values("XData" if "XData" in index.names else 0)
        xs += [x for row, x in zip(table.data.to_numpy(), level) for cell in row if _number(cell) is not None]
    return xs


def split(values):
    """Numbers sorted, and the rest as sorted text, so mixed X (doses, group names) compares as multisets."""
    numbers = [_number(v) for v in values]
    return sorted(n for n in numbers if n is not None), sorted(str(v) for v, n in zip(values, numbers) if n is None)


def nonlinear(doc):
    return [a for a in doc.analyses.values() if isinstance(a.results, NonlinearRegressionResults)]


def _build(path):
    doc = _doc(path)
    return doc, data_table.build({path.name: doc}, fingerprints={path.name: data_table.fingerprint(path)})


files = pytest.mark.parametrize("path", FILES, ids=[p.name for p in FILES])


@files
def test_parsed_tables_hold_every_numeric_cell_of_the_archive(path):
    assert_tables_hold_every_numeric_cell(path, _doc(path))


@files
def test_merge_keeps_every_measurement_once(path):
    doc, table = _build(path)
    valid = table[table["status"] == "valid"]
    assert len(valid) == parsed_numeric_cells(doc)
    cells = [c for t in doc.tables.values() for c in t.data.to_numpy().ravel()]
    assert math.fsum(pd.to_numeric(valid["y"])) == pytest.approx(numeric_cells(cells)[1], rel=1e-12)
    assert valid["x"].notna().all()
    (merged, merged_text), (parsed, parsed_text) = split(valid["x"].tolist()), split(parsed_x(doc))
    assert merged == pytest.approx(parsed, rel=1e-12)
    assert merged_text == parsed_text
    assert table["observation_id"].is_unique


@files
def test_fit_table_has_one_row_per_saved_fit(path):
    doc, table = _build(path)
    assert len(data_table.fit_table(table, {path.name: doc})) == sum(len(a.results.fits) for a in nonlinear(doc))
