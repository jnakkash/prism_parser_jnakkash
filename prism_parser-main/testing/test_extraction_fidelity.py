"""Pin cell-by-cell and value-by-value extraction fidelity on synthetic archives."""

import csv
import io
import json
import math
from zipfile import ZipFile

import pandas as pd
import pytest

from prism_extractor import PrismParser
from prism_extractor.models import GroupedTableModel, OneWayTableModel

from fixtures import make_prism, nlr_parameters, nlr_results


def _parse(path):
    return PrismParser(str(path)).parse()


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def numeric_values(values):
    """The finite numbers among ``values``, sorted; text and blanks are not counted."""
    return sorted(n for n in map(_number, values) if n is not None)


def numeric_cells(values):
    """(count, sum) of the finite numbers among ``values``."""
    numbers = numeric_values(values)
    return len(numbers), math.fsum(numbers)


def archive_cells(path):
    """Per data sheet id, the sorted numeric cells of its raw ``data/tables/<uid>/*.csv``."""
    cells = {}
    with ZipFile(path) as archive:
        names = archive.namelist()
        for sheet_id in json.loads(archive.read("document.json"))["sheets"]["data"]:
            uid = json.loads(archive.read(f"data/sheets/{sheet_id}/sheet.json"))["table"]["uid"]
            prefix = f"data/tables/{uid}/"
            values = [value for name in names if name.startswith(prefix) and name.endswith(".csv")
                      for row in csv.reader(io.StringIO(archive.read(name).decode("utf-8-sig"))) for value in row]
            cells[sheet_id] = numeric_values(values)
    return cells


def parsed_cells(table):
    """The sorted numeric cells of a parsed table: its data plus the X and row-title index."""
    index = table.data.index
    levels = [index.get_level_values(name) for name in ("XData", "RowTitles") if name in index.names]
    return numeric_values([*table.data.to_numpy().ravel(), *(v for level in levels for v in level)])


def assert_tables_hold_every_numeric_cell(path, doc):
    # Value by value, not one sheet total: a total of Y in the millions hides a wrong X of 5e-05.
    parsed = {table.sheet_id: parsed_cells(table) for table in doc.tables.values()}
    for sheet_id, raw in archive_cells(path).items():
        assert sheet_id in parsed, f"data sheet {sheet_id} was not parsed"
        assert len(parsed[sheet_id]) == len(raw), f"sheet {sheet_id}: numeric cell count"
        assert parsed[sheet_id] == pytest.approx(raw, rel=1e-12), f"sheet {sheet_id}: numeric cell values"


def test_xy_replicates_cell_by_cell(tmp_path):
    path = make_prism(
        tmp_path / "xy.prism",
        sheets={"s": {"uid": "t", "xDataSet": "x", "dataSets": ["A", "B"]}},
        sets={
            "x": {"title": "X"},
            "A": {"title": "A", "replicates": [{}, {}]},
            "B": {"title": "B", "replicates": [{}]},
        },
        tables={"t": "1,10,11,20\n2,12,13,21\n"},
    )
    table = _parse(path).tables["s"]
    data = table.data
    assert data.columns.tolist() == [("A", "Rep_1"), ("A", "Rep_2"), ("B", "Rep_1")]
    assert data.to_numpy().tolist() == [[10, 11, 20], [12, 13, 21]]
    assert data.index.tolist() == [1, 2]
    assert table.column_assignment_inferred is False


def test_grouped_table_keeps_row_titles_and_values(tmp_path):
    path = make_prism(
        tmp_path / "g.prism",
        sheets={"s": {"uid": "t", "rowTitlesDataSet": "r", "dataSets": ["A", "B"]}},
        sets={"r": {"title": "Rows"}, "A": {"title": "A"}, "B": {"title": "B"}},
        tables={"t": "g1,5,6\ng2,7,8\n"},
    )
    table = _parse(path).tables["s"]
    assert isinstance(table, GroupedTableModel)
    assert table.data.index.name == "RowTitles"
    assert table.data.index.tolist() == ["g1", "g2"] and table.data.columns.tolist() == ["A", "B"]
    assert table.data.to_numpy().tolist() == [[5, 6], [7, 8]]


def test_one_way_table_default_index(tmp_path):
    path = make_prism(
        tmp_path / "o.prism",
        sheets={"s": {"uid": "t", "dataSets": ["A", "B"]}},
        sets={"A": {"title": "A"}, "B": {"title": "B"}},
        tables={"t": "5,6\n7,8\n"},
    )
    table = _parse(path).tables["s"]
    assert isinstance(table, OneWayTableModel)
    assert table.data.index.name == "Row"
    assert table.data.columns.tolist() == ["A", "B"]
    assert table.data.to_numpy().tolist() == [[5, 6], [7, 8]]


def _analysis_archive(tmp_path, extra=None):
    analyses = {
        "a1": {
            "parameters": nlr_parameters(),
            "sheet": {"title": "Fit", "inputDataSets": [{"uid": "d1"}]},
            "results": nlr_results(
                "Drug",
                "d1",
                bottom=1,
                top=101,
                slope=1.2,
                ic50=12.5,
                se=0.4,
                r2=0.97,
                rmse=2.2,
                aicc=-3.5,
            ),
        },
        **(extra or {}),
    }
    return make_prism(
        tmp_path / "an.prism",
        sheets={"s": {"uid": "t", "xDataSet": "x", "dataSets": ["d1"]}},
        sets={"x": {"title": "X"}, "d1": {"title": "Drug"}},
        tables={"t": "1,2\n2,3\n"},
        analyses=analyses,
    )


def test_saved_regression_values_match_results_json(tmp_path):
    analysis = _parse(_analysis_archive(tmp_path)).analyses["Fit"]
    fit = analysis.results.fits["Drug"]
    assert fit.status == "OK"
    assert fit.parameters["IC50"].estimates == [12.5]
    assert fit.parameters["IC50"].se == [0.4]
    assert fit.parameters["Bottom"].estimates == [1]
    assert fit.parameters["Top"].estimates == [101]
    assert fit.parameters["HillSlope"].estimates == [1.2]
    assert fit.goodness_of_fit.r2 == 0.97
    assert fit.goodness_of_fit.rmse == 2.2
    assert fit.goodness_of_fit.aicc == -3.5
    assert fit.goodness_of_fit.df == 5 and fit.goodness_of_fit.adj_r2 == pytest.approx(0.96)
    for name in ("Bottom", "Top", "HillSlope", "IC50"):  # SE and 95% CI of every saved parameter
        result = fit.parameters[name]
        assert (result.se, result.ci_lower, result.ci_upper) == ([0.4], [0.0], [1.0])


def test_unsupported_analysis_coexists_with_supported(tmp_path):
    extra = {
        "a2": {
            "parameters": {"analysisClass": "SURVIVAL"},
            "sheet": {"title": "Surv"},
            "results": {"content": {}},
        }
    }
    doc = _parse(_analysis_archive(tmp_path, extra))
    assert doc.analyses["Fit"].results is not None
    surv = doc.analyses["Surv"]
    assert surv.results is None
    assert "No result model registered" in surv.parse_error
    assert surv.raw_results == {"content": {}}


def test_survival_table_keeps_the_row_title_column_in_the_index(tmp_path):
    path = make_prism(
        tmp_path / "surv.prism",
        sheets={"s": {"uid": "t", "rowTitlesDataSet": "r", "xDataSet": "x", "dataSets": ["A", "B"]}},
        sets={"r": {"title": "Mouse"}, "x": {"title": "Days"}, "A": {"title": "A"}, "B": {"title": "B"}},
        tables={"t": "101,0,1,\n102,14,,1\n103,28,0,\nmouse 4,35,,0\n"},
    )
    doc = _parse(path)
    data = doc.tables["s"].data
    assert data.index.names == ["RowTitles", "XData"]
    assert pd.to_numeric(data.index.get_level_values("RowTitles"), errors="coerce").tolist()[:3] == [101, 102, 103]
    assert_tables_hold_every_numeric_cell(path, doc)
