import math
import sys

import pandas as pd
import pytest
from matplotlib import pyplot as plt
from test_saved_curves import LINEAR_IC50, LOG_IC50, _fit

from prism_extractor.models.containers import (
    AnalysisModel,
    OneWayTableModel,
    PrismDoc,
    TableModel,
)
from prism_extractor.models.parsers import DocumentMeta
from prism_extractor.models.results import NonlinearRegressionResults, ParameterResult
from prism_extractor.plotting.grouping import GroupResolver
from prism_extractor.plotting.plotter import PrismPlotter

KEYS = ("source_file", "table_id", "analysis_id", "dataset_id")


def _document(top, *, log=False):
    table = TableModel(
        "table",
        pd.DataFrame(
            {"Drug A": [top, top / 2, top / 10]},
            index=pd.Index([0, 1, 2] if log else [0, 10, 100], name="XData"),
        ),
        column_map={"Drug A": "data"},
    )
    fit = _fit(LOG_IC50 if log else LINEAR_IC50, "logIC50" if log else "IC50")
    fit.parameters["Top"] = ParameterResult(
        estimates=[top],
        se=[top * 2],
        ci_lower=[1],
        ci_upper=[top + 4],
    )
    fit = fit.model_copy(
        update={"col_uid": "data", "fit_uid": "fit", "dataset_name": "Drug A"}
    )
    model = AnalysisModel(
        "analysis",
        input_tables=["Dose"],
        input_dataset_ids=["data"],
        metadata={"title": "Curve"},
        results=NonlinearRegressionResults.model_construct(fits={"Drug A": fit}),
        result_tables={"saved": TableModel("result", pd.DataFrame({"value": [top]}))},
    )
    return PrismDoc(
        DocumentMeta.model_construct(),
        tables={"Dose": table},
        analyses={"Curve": model},
    )


@pytest.mark.parametrize("backend", ["seaborn"])
def test_grouped_plots_preserve_time_axis_and_figure_count(backend):
    documents = {"a.prism": _document(40), "b.prism": _document(80)}
    definitions = pd.DataFrame(
        [
            (name, "table", None, "data", f"Batch {i}", "treated")
            for i, name in enumerate(documents, 1)
        ],
        columns=[*KEYS, "batch", "condition"],
    )
    plotter = PrismPlotter(
        backend=backend,
        resolver=GroupResolver(definitions, KEYS),
        figure_by="batch",
        color_by="condition",
        shape_by="batch",
        x_label="Time (h)",
        y_label="Reading",
    )
    figs = plotter.plot_raw(documents)
    assert len(figs) == 2
    assert figs[0].axes[0].get_xlabel() == "Time (h)"
    assert figs[0].axes[0].get_xscale() == "linear"
    assert 0 in figs[0].axes[0].collections[0].get_offsets()[:, 0]
    plt.close("all")


@pytest.mark.parametrize("backend", ["seaborn"])
def test_fitted_plots_use_exact_origins_and_saved_concentration_coordinates(backend):
    first = _document(40)
    second = _document(80, log=True)
    combined = PrismDoc.concat([first, second], ["a", "b"])
    plotter = PrismPlotter(backend=backend, xscale="log")
    data = plotter.prepare_fitted(combined, xlim=(1, 100), ecx=[50])
    assert data.audit["fit_reason"].isna().all()
    groups = data.curves.groupby("analysis_source")["y"]
    assert groups.max().to_dict() == pytest.approx(
        {"a/Curve": 400 / 11, "b/Curve": 800 / 11}
    )
    assert data.raw.loc[data.raw.analysis_source.eq("b/Curve"), "x"].tolist() == [
        1,
        10,
        100,
    ]
    fig = plotter.plot_fitted(
        combined, saved=True, show_raw=False, xlim=(1, 100), ylim=(0, 100), ecx=[50]
    )
    assert fig.axes[0].get_xlim() == pytest.approx((1, 100))
    assert fig.axes[1].get_ylim() == pytest.approx((0, 100))
    assert len(fig.axes[0].lines) >= 2
    plt.close("all")


@pytest.mark.parametrize("backend", ["seaborn"])
def test_parameter_jitter_median_and_high_se(backend):
    documents = {"a.prism": _document(40), "b.prism": _document(80)}
    plotter = PrismPlotter(backend=backend, yscale="log")
    fig = plotter.plot_analysis_summary(
        documents, params=["Top"], kind="jitter", category_by="dataset"
    )
    assert fig.axes[0].get_yscale() == "log"
    assert any(list(line.get_ydata()) == [60, 60] for line in fig.axes[0].lines)
    assert [label.get_text() for label in fig.axes[0].texts] == ["*", "*"]
    plt.close("all")
    summary = plotter.analysis_summary_df(documents)
    assert summary["estimate.Top"].tolist() == [40, 80]
    assert summary["ci.Top_upper"].tolist() == [44, 84]
    assert plotter.analysis_result_sheets(documents)[1].data.iloc[0, 0] == 80


def test_molecule_pivot_requires_unique_groups_and_preserves_numeric_values():
    from prism_extractor.tables import (
        features_by_molecule,
        style_summary_table,
        summary_by_molecule,
    )

    summary = PrismPlotter().analysis_summary_df(
        {"a.prism": _document(40), "b.prism": _document(80)}
    )
    with pytest.raises(ValueError, match="Duplicate molecule"):
        summary_by_molecule(summary, ["Top"], group_by=[])
    numeric = features_by_molecule(
        summary, ["Top"], group_by=["source_file"], uncertainty="none"
    )
    assert numeric["Drug A"].tolist() == [40, 80]
    html = style_summary_table(pd.DataFrame({"<test>": ["<script>"]})).to_html()
    assert "<script>" not in html and "<test>" not in html


def test_approved_fit_exclusion_keeps_raw_values_and_numeric_table():
    from prism_extractor.plotting.quality import FitFilter

    documents = {"a.prism": _document(40), "b.prism": _document(80)}
    selector = ("a.prism", "table", "analysis", "data", "fit")
    plotter = PrismPlotter()
    data = plotter.prepare_fitted(
        documents, excluded_fits={selector: "Approved exclusion"}
    )
    assert set(data.curves.source_file) == {"b.prism"}
    assert set(data.raw.source_file) == set(documents)
    assert (
        data.audit.set_index("source_file").loc["a.prism", "fit_reason"]
        == "Approved exclusion"
    )
    table = plotter.plot_analysis_summary(
        documents,
        params=["Top"],
        kind="table",
        fit_filter=FitFilter("Top", max_relative_se=100),
    )
    assert table["fit_reason"].notna().all()
    assert table["estimate.Top"].tolist() == [40, 80]


def test_duplicate_origin_requires_origin_scoped_approval():
    doc = _document(40)
    merged = PrismDoc.concat([doc, doc], ["a", "b"])
    selector = ("unknown", "table", "analysis", "data", "fit")
    plotter = PrismPlotter()
    with pytest.raises(ValueError, match="origin"):
        plotter.prepare_fitted(merged, excluded_fits={selector: "Approved exclusion"})
    data = plotter.prepare_fitted(
        merged, excluded_fits={((0,), *selector): "Approved exclusion"}
    )
    assert data.curves.origin.unique().tolist() == [(1,)]


def test_linear_fitted_xlim_can_show_zero_concentration_observation():
    fig = PrismPlotter().plot_fitted(_document(40), saved=True, xlim=(0, 100))
    assert fig.axes[0].get_xlim() == (0, 100)
    scatter = fig.axes[0].collections[0]
    assert scatter.get_offsets()[0, 0] == 0
    assert min(fig.axes[0].lines[0].get_xdata()) > 0
    plt.close(fig)


def test_preview_dimensions_do_not_truncate_numeric_export():
    from prism_extractor.plotting.tables import table_preview

    data = pd.DataFrame({f"column_{i}": range(15) for i in range(10)})
    preview = table_preview(data)
    assert preview.truncated
    assert preview.data.shape == (5, 8)
    assert (preview.total_rows, preview.total_columns) == data.shape == (15, 10)


def test_unsupported_equation_preserves_linked_raw_without_inventing_x_semantics():
    from prism_extractor.plotting.aggregation import summarize_aggregated_fits

    doc = _document(40)
    fit = doc.analyses["Curve"].results.fits["Drug A"]
    fit.equation = "User-defined equation with unknown input scale"
    plotter = PrismPlotter()
    prepared = plotter.prepare_fitted(doc, require_observed_range=True)
    assert prepared.raw.x.tolist() == [0, 10, 100]
    assert set(prepared.raw.x_transform) == {"unknown"}
    assert prepared.curves.empty
    assert "Unsupported" in prepared.audit.fit_reason.iloc[0]
    assert plotter.plot_prepared_fitted(prepared) is None
    with_units = plotter.prepare_fitted(
        doc, raw_x_transform="linear", require_observed_range=True
    )
    assert with_units.raw.x.tolist() == [0, 10, 100]
    assert set(with_units.raw.x_transform) == {"linear"}
    assert not with_units.curves.size
    members = pd.DataFrame(
        [("A", "G", "nM", "mV")],
        columns=["member_id", "aggregation_group", "x_unit", "y_unit"],
    )
    curves = prepared.curves.assign(member_id="A")
    unknown = summarize_aggregated_fits(
        prepared.raw.assign(member_id="A"), curves, members, query_x=[10]
    )
    known = summarize_aggregated_fits(
        with_units.raw.assign(member_id="A"), curves, members, query_x=[10]
    )
    assert unknown.raw.x.tolist() == [0, 10, 100]
    assert unknown.summary.raw_n.tolist() == [0]
    assert unknown.members.raw_reason.tolist() == ["Raw X scale is unverified"]
    assert known.summary.raw_n.tolist() == [1]
    fit.col_uid = "missing"
    assert plotter.prepare_fitted(doc, raw_x_transform="linear").raw.empty


@pytest.mark.parametrize("titles", [["baseline", "end"], [700, 800], [None, "end"]])
def test_review_xy_uses_xdata_even_when_index_starts_with_row_titles(titles):
    doc = _document(40)
    table = doc.tables["Dose"]
    table.data = table.data.iloc[:2].copy()
    table.data.index = pd.MultiIndex.from_arrays(
        [titles, [0, 10]], names=["RowTitles", "XData"]
    )
    plotter = PrismPlotter()
    raw = plotter.raw_data(doc)
    assert raw.x.tolist() == [0, 10]
    expected_titles = [title if title is not None else "<missing>" for title in titles]
    assert raw.row_title.fillna("<missing>").tolist() == expected_titles
    fitted = plotter.prepare_fitted(doc, require_observed_range=True)
    assert fitted.raw.x.tolist() == [0, 10]
    assert fitted.raw.row_title.fillna("<missing>").tolist() == expected_titles
    assert fitted.curves.x.unique().tolist() == [10]


def test_review_raw_avoids_discarding_xy_when_column_tables_are_present():
    doc = _document(40)
    doc.tables["Columns"] = OneWayTableModel(
        "column", pd.DataFrame({"other": [12, 14]})
    )
    plotter = PrismPlotter(x_label="Concentration")
    raw = plotter.raw_data(doc)
    assert raw.x.tolist() == [0, 10, 100]
    assert raw.attrs["unavailable_table_count"] == 1
    assert raw.attrs["unavailable_tables"] == (("unknown", "Columns"),)
    fig = plotter.plot_raw(doc)
    assert len(fig.axes) == 1
    plt.close(fig)






def test_notebook_styling_reports_the_plot_extra_if_jinja_is_unavailable(monkeypatch):
    from prism_extractor.tables import style_summary_table

    monkeypatch.setitem(sys.modules, "jinja2", None)
    with pytest.raises(ImportError, match=r"\[plot\]"):
        style_summary_table(pd.DataFrame({"sample": [1]}))


def test_fit_counts_use_exact_unlogged_range_before_log_interpolation():
    from prism_extractor.plotting.aggregation import summarize_aggregated_fits

    raw = pd.DataFrame(columns=["member_id", "x", "y"])
    curves = pd.DataFrame(
        {"member_id": ["A", "A"], "x": [100.0, 200.0], "y": [20.0, 40.0]}
    )
    members = pd.DataFrame(
        {
            "member_id": ["A"],
            "aggregation_group": ["G"],
            "x_unit": ["nM"],
            "y_unit": ["mV"],
        }
    )
    report = summarize_aggregated_fits(
        raw,
        curves,
        members,
        query_x=[
            math.nextafter(100.0, -math.inf),
            100.0,
            200.0,
            math.nextafter(200.0, math.inf),
        ],
    )
    assert report.summary.fit_n.tolist() == [0, 1, 1, 0]
    assert report.members.fit_reason.tolist() == [
        "Outside member fit range",
        None,
        None,
        "Outside member fit range",
    ]


def _aggregation_inputs():
    members = pd.DataFrame(
        [("A", "G", "nM", "%"), ("B", "G", "nM", "%")],
        columns=["member_id", "aggregation_group", "x_unit", "y_unit"],
    )
    raw = pd.DataFrame(
        [("A", 1, 1), ("A", 1, 3), ("B", 1, 8), ("B", 2, 6)],
        columns=["member_id", "x", "y"],
    )
    curves = pd.DataFrame(
        [("A", 1, 2), ("A", 1.5, 3), ("B", 1, 8), ("B", 2, 7)],
        columns=["member_id", "x", "y"],
    )
    return raw, curves, members


def test_aggregate_members_equal_weight_and_missing_counts():
    from prism_extractor.plotting.aggregation import summarize_aggregated_fits

    raw, curves, members = _aggregation_inputs()
    report = summarize_aggregated_fits(raw, curves, members)
    at_one = report.summary.set_index("x").loc[1]
    assert at_one[
        ["raw_mean", "raw_median", "raw_sd", "raw_n"]
    ].tolist() == pytest.approx([5, 5, math.sqrt(18), 2])
    assert report.members.query("x == 1")["raw_y"].tolist() == [2, 8]
    at_two = report.summary.set_index("x").loc[2]
    assert at_two["raw_n"] == at_two["fit_n"] == 1
    assert math.isnan(at_two["raw_sd"])
    assert (
        report.members.query("member_id == 'A' and x == 2").iloc[0]["fit_reason"]
        == "Outside member fit range"
    )
    with pytest.raises(ValueError, match="compatible"):
        summarize_aggregated_fits(raw, curves, members.assign(x_unit=["nM", "uM"]))
    with pytest.raises(ValueError, match="unique"):
        summarize_aggregated_fits(raw, curves, pd.concat([members, members.iloc[[0]]]))
    with pytest.raises(ValueError, match="25"):
        summarize_aggregated_fits(raw, curves, members, query_x=list(range(1, 27)))


@pytest.mark.parametrize("backend", ["seaborn"])
def test_aggregate_range_is_separate_from_mean(backend):
    from prism_extractor.plotting.aggregation import summarize_aggregated_fits

    report = summarize_aggregated_fits(*_aggregation_inputs())
    plotter = PrismPlotter(backend=backend)
    mean = plotter.plot_aggregated(report, fit_display="mean")
    band = plotter.plot_aggregated(report, fit_display="range")
    assert len(band.axes[0].collections) > len(mean.axes[0].collections)
    plt.close("all")


def test_preparation_bounds_figures_queries_and_keeps_legacy_raw_chart():
    raw = pd.DataFrame({"x": [0, 1], "y": [2, 3], "dataset": ["D", "D"]})
    fig = PrismPlotter().plot_raw(raw)
    assert fig.axes[0].get_xlabel() == "x"
    assert 0 in fig.axes[0].collections[0].get_offsets()[:, 0]
    plt.close("all")
    plotter = PrismPlotter(figure_by="batch")
    with pytest.raises(ValueError, match="6"):
        plotter.plot_raw(pd.concat([raw.assign(batch=str(i)) for i in range(7)]))
    with pytest.raises(ValueError, match="25"):
        plotter.prepare_fitted(_document(100), ecx=list(range(1, 27)))



def test_aggregate_budget_counts_rows_across_groups():
    import pandas as pd

    from prism_extractor.plotting.aggregation import summarize_aggregated_fits

    raw = pd.DataFrame({
        "member_id": ["a", "a", "b", "b", "c", "c"],
        "x": [1, 2, 3, 4, 1, 2],
        "y": [5, 6, 7, 8, 9, 10],
    })
    members = pd.DataFrame({
        "member_id": ["a", "b", "c"],
        "aggregation_group": ["first", "first", "second"],
        "x_unit": ["nM"] * 3,
        "y_unit": ["response"] * 3,
    })

    with pytest.raises(ValueError, match="choose explicit concentrations or fewer members"):
        summarize_aggregated_fits(raw, raw.iloc[:0], members, max_audit_rows=9)

    report = summarize_aggregated_fits(
        raw, raw.iloc[:0], members, query_x=[1, 2], max_audit_rows=9,
    )
    assert len(report.members) == 6



def test_matplotlib_name_selects_static_renderer():
    from prism_extractor.plotting import PrismPlotter

    assert PrismPlotter(backend="matplotlib").backend == "seaborn"
    with pytest.raises(ValueError, match="Unknown plotting backend"):
        PrismPlotter(backend="unknown")





@pytest.mark.parametrize("backend", ["matplotlib"])
@pytest.mark.parametrize("value", [42, 1.2e-6])
def test_plot_analysis_tables_renders_saved_values(backend, value):
    figure = PrismPlotter(backend=backend).plot_analysis_tables(_document(value), "Curve")

    from matplotlib import pyplot as plt

    try:
        cells = figure.axes[0].tables[0].get_celld()
        assert cells[(0, 1)].get_text().get_text() == "value"
        assert cells[(1, 1)].get_text().get_text() == str(value)
    finally:
        plt.close(figure)




def _jitter_categories(fig):
    """Distinct (category position, value) points in the scatters (one per category) of each jitter panel."""
    from matplotlib.collections import PathCollection

    figures = fig if isinstance(fig, list) else [fig]
    points = {(round(x), y) for f in figures for ax in f.axes
              for c in ax.collections if isinstance(c, PathCollection)
              for x, y in c.get_offsets()}
    plt.close("all")
    return points


def test_default_jitter_keeps_repeated_dataset_names_in_distinct_categories():
    documents = {"a.prism": _document(40), "b.prism": _document(80)}
    fig = PrismPlotter().plot_analysis_summary(documents, params=["Top"], kind="jitter")
    assert _jitter_categories(fig) == {(0, 40.0), (1, 80.0)}


def test_default_jitter_does_not_merge_a_literal_dataset_with_a_scoped_label():
    literal = 'Drug A [[],"a.prism","table","analysis","data","Drug A"]'
    third = _document(95)
    third.analyses["Curve"].results.fits["Drug A"].dataset_name = literal
    docs = {"a.prism": _document(40), "b.prism": _document(80), "c.prism": third}
    fig = PrismPlotter().plot_analysis_summary(docs, params=["Top"], kind="jitter")
    assert _jitter_categories(fig) == {(0, 40.0), (1, 80.0), (2, 95.0)}


def test_plotly_backend_is_not_available():
    with pytest.raises(ValueError, match="Unknown plotting backend"):
        PrismPlotter(backend="plotly")


def test_member_curve_mean_and_range_and_the_range_legend_wording():  # AT-07, FR-029
    from prism_extractor.plotting.aggregation import summarize_aggregated_fits

    report = summarize_aggregated_fits(*_aggregation_inputs())
    at_one = report.summary.set_index("x").loc[1]
    assert at_one[["fit_mean", "fit_min", "fit_max", "fit_n"]].tolist() == pytest.approx([5, 2, 8, 2])
    fig = PrismPlotter().plot_aggregated(report, fit_display="range")
    labels = [t.get_text() for legend in fig.legends for t in legend.get_texts()]
    plt.close("all")
    assert "G member fit range" in labels
    assert not any("confidence" in label.lower() for label in labels)


def test_figure_by_puts_each_group_in_its_own_figure_with_its_own_points():  # FR-028
    documents = {"a.prism": _document(40), "b.prism": _document(80)}
    definitions = pd.DataFrame(
        [(name, "table", None, "data", f"Batch {i}", "treated") for i, name in enumerate(documents, 1)],
        columns=[*KEYS, "batch", "condition"],
    )
    figs = PrismPlotter(resolver=GroupResolver(definitions, KEYS), figure_by="batch", color_by="condition").plot_raw(documents)
    drawn = {fig.axes[0].get_title(): sorted(y for c in fig.axes[0].collections for y in c.get_offsets()[:, 1])
             for fig in figs}
    plt.close("all")
    assert drawn == {"Batch 1": [4, 20, 40], "Batch 2": [8, 40, 80]}
