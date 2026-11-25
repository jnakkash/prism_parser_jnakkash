"""Public imports, caller-controlled caps and previews, declared dependencies."""

import re
from pathlib import Path

import pandas as pd
import pytest
from fixtures import make_prism
from matplotlib import pyplot as plt

from prism_extractor import PrismParser
from prism_extractor.plotting import PrismPlotter
from prism_extractor.plotting.plotter import SavedResultSheet


def test_documented_imports():
    from prism_extractor import (  # noqa: F401
        AggregationReport,
        ExportError,
        FitFilter,
        GroupResolver,
        IntakeRecord,
        InvalidArchiveError,
        MalformedDocumentError,
        PrismError,
        UnsupportedOperationError,
        summarize_aggregated_fits,
    )
    from prism_extractor.plotting import FitFilter as F  # noqa: F401
    from prism_extractor.plotting import GroupResolver as G  # noqa: F401

    import prism_extractor
    import prism_extractor.plotting as plotting

    for name in ("GroupResolver", "FitFilter", "AggregationReport"):
        assert name in prism_extractor.__all__
        assert name in plotting.__all__


def test_prd_example_runs(tmp_path):
    from prism_extractor import GroupResolver

    path = make_prism(
        tmp_path / "t.prism",
        sheets={"s": {"uid": "t", "xDataSet": "x", "dataSets": ["A"]}},
        sets={"x": {"title": "X"}, "A": {"title": "A"}},
        tables={"t": "1,3\n2,5\n"},
    )
    doc = PrismParser(str(path)).parse()
    assert doc.list_tables() == ["s"]
    long = doc.to_long_format()
    labels = pd.DataFrame({"dataset": ["A"], "molecule": ["M1"]})
    plotter = PrismPlotter(
        resolver=GroupResolver(labels, ["dataset"]), color_by="molecule"
    )
    fig = plotter.plot_raw(doc)
    assert len(long) == 2
    assert fig is not None
    plt.close("all")


def test_max_figures_is_a_parameter():
    raw = pd.DataFrame(
        {"x": [0, 1, 2], "y": [1, 2, 3], "dataset": "D", "batch": ["a", "b", "c"]}
    )
    with pytest.raises(ValueError, match="3 figures requested"):
        PrismPlotter(figure_by="batch", max_figures=2).plot_raw(raw)
    figs = PrismPlotter(figure_by="batch", max_figures=3).plot_raw(raw)
    assert len(figs) == 3
    plt.close("all")


def _sheet(value):
    return SavedResultSheet(
        source_file="",
        analysis_id="a",
        analysis="A",
        sheet_id="s",
        name="N",
        data=pd.DataFrame({"c": [value]}),
        analysis_source="",
        origin=(),
        result_view_id=None,
    )


def test_result_cell_chars_controls_truncation():
    sheet = _sheet("x" * 60)

    def cell_lengths(plotter):
        fig = plotter.render_result_tables([sheet])
        cells = fig.axes[0].tables[0].get_celld()
        return len(cells[(1, 1)].get_text().get_text())

    assert cell_lengths(PrismPlotter()) == 48
    assert cell_lengths(PrismPlotter(result_cell_chars=100)) == 60
    plt.close("all")


def test_result_preview_rows_and_columns_are_parameters():
    sheet = SavedResultSheet(
        **{
            **_sheet(0).__dict__,
            "data": pd.DataFrame({f"c{i}": range(5) for i in range(4)}),
        }
    )
    fig = PrismPlotter(
        result_preview_rows=2, result_preview_columns=3
    ).render_result_tables([sheet])
    cells = fig.axes[0].tables[0].get_celld()
    assert max(r for r, _ in cells) == 2
    assert max(c for _, c in cells) == 3  # index column plus 3
    plt.close("all")


def test_max_query_points_is_a_parameter():
    from prism_extractor.plotting._style import query_values

    assert query_values(list(range(30)), limit=30) == list(range(30))
    with pytest.raises(ValueError, match="25"):
        query_values(list(range(30)))


def test_numpy_is_declared():
    text = Path(__file__).resolve().parents[1].joinpath("pyproject.toml").read_text(
        encoding="utf-8"
    )
    block = re.search(r"^dependencies\s*=\s*\[(.*?)\]", text, re.S | re.M).group(1)
    assert re.search(r'"numpy[^"]*"', block)
