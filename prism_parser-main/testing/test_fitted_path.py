"""plot_fitted only draws curves from validated saved equations (D3)."""

import pytest
from matplotlib import pyplot as plt
from test_library_plots import _document

from fixtures import make_prism, nlr_parameters, nlr_results
from prism_extractor.cli import main
from prism_extractor.models.results import ParameterResult
from prism_extractor.plotting.plotter import PrismPlotter


def _unsupported_document():
    doc = _document(40)
    doc.analyses["Curve"].results.fits["Drug A"].model_name = "Totally different model"
    return doc


def test_unsupported_equation_draws_no_curve():
    doc = _unsupported_document()
    assert PrismPlotter().plot_fitted(doc) is None
    reason = PrismPlotter().prepare_fitted(doc).audit.fit_reason.iloc[0]
    assert "Unsupported" in reason


def test_supported_default_call_draws_one_curve_and_points():
    fig = PrismPlotter().plot_fitted(_document(40))
    try:
        assert fig is not None
        assert len(fig.axes[0].lines) == 1
        assert fig.axes[0].collections
    finally:
        plt.close(fig)


def test_unlinked_fit_draws_nothing_and_says_why():
    doc = _document(40)
    model = doc.analyses["Curve"]
    model.input_tables = []
    model.input_dataset_ids = []
    assert PrismPlotter().plot_fitted(doc) is None
    audit = PrismPlotter().prepare_fitted(doc).audit
    assert audit.fit_reason.iloc[0] == "No unique linked input table and dataset"


def test_log_axis_with_zero_concentration_does_not_raise():
    doc = _document(40)
    assert 0 in doc.tables["Dose"].data.index
    fig = PrismPlotter(xscale="log").plot_fitted(doc)
    assert fig is not None
    ax = fig.axes[0]
    assert ax.get_xscale() == "log"
    assert ax.get_xlim()[0] > 0
    # The zero-concentration point is a scatter offset (not drawn on a log axis); the curve is positive.
    assert all(min(line.get_xdata()) > 0 for line in ax.lines)
    plt.close(fig)


def test_cli_plot_fitted_unsupported_model_returns_4(tmp_path):
    path = make_prism(
        tmp_path / "an.prism",
        sheets={"s": {"uid": "t", "xDataSet": "x", "dataSets": ["d1"]}},
        sets={"x": {"title": "X"}, "d1": {"title": "Drug"}},
        tables={"t": "1,2\n2,3\n10,50\n"},
        analyses={
            "a1": {
                "parameters": nlr_parameters(name="Totally different model"),
                "sheet": {"title": "Fit", "inputDataSets": [{"uid": "d1"}]},
                "results": nlr_results(
                    "Drug", "d1", bottom=1, top=101, slope=1.2, ic50=12.5
                ),
            }
        },
    )
    out = tmp_path / "fitted.png"
    assert main(["plot", str(path), "--type", "fitted", "--output", str(out)]) == 4
    assert not out.exists()


@pytest.mark.parametrize("name, value", [("Bottom", float("nan")), ("Top", -5.0), ("IC50", float("inf"))])
def test_nonfinite_or_out_of_range_fit_draws_no_curve_and_says_why(name, value):  # FR-014
    doc = _document(40)
    doc.analyses["Curve"].results.fits["Drug A"].parameters[name] = ParameterResult(estimates=[value])
    fig = PrismPlotter().plot_fitted(doc)  # raw points stay; no curve line is drawn
    try:
        assert fig is not None and fig.axes[0].collections and not fig.axes[0].lines
    finally:
        plt.close(fig)
    reason = PrismPlotter().prepare_fitted(doc).audit.fit_reason.iloc[0]
    assert reason and ("finite" in reason or "Top > Bottom" in reason)
