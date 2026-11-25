"""Library plot families: Dualitas theme, in-image titles, series tagging, stable colours, valid layouts."""

from zipfile import ZipFile

import matplotlib.pyplot as plt
import pytest
from matplotlib.colors import to_hex

from prism_extractor import cli
from prism_extractor.plotting import theme
from prism_extractor.plotting._style import stable_categories
from prism_extractor.plotting.aggregation import summarize_aggregated_fits
from prism_extractor.plotting.plotter import PrismPlotter
from test_library_plots import _aggregation_inputs, _document


def _text(fig, role):
    text = next((t.get_text() for t in fig.texts if t.get_gid() == f"figure-{role}"), None)
    return text.replace("\n", " ") if text else text  # wrapping adds line breaks; the words are what is compared


def _figs(result):
    return result if isinstance(result, list) else [result]


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close("all")


def _check(result, title, caption_has=()):
    for fig in _figs(result):
        assert _text(fig, "title") == title
        caption = _text(fig, "caption") or ""
        for part in caption_has:
            assert part in caption, (part, caption)
        assert theme.validate_layout(fig) == [], theme.validate_layout(fig)


def _tag_map(fig):
    out = {}
    for ax in fig.axes:
        for a in [*ax.lines, *ax.collections, *ax.patches]:
            gid = a.get_gid() or ""
            if gid.startswith("series:"):
                out.setdefault(gid, []).append(a)
    return out


def _three_documents():
    """Three datasets (same name, different files), listed out of sorted order."""
    return {name: _document(top, log=True) for name, top in (("c.prism", 40), ("a.prism", 60), ("b.prism", 80))}


def test_l1_raw_has_a_title_and_unchanged_points():
    fig = PrismPlotter().plot_raw(_document(40))
    _check(fig, "Dose across the concentration range", ["no curve is drawn"])
    assert sorted(fig.axes[0].collections[0].get_offsets()[:, 1]) == [4.0, 20.0, 40.0]  # the data are untouched


def test_l2_legacy_fitted_title_and_caption():
    fig = PrismPlotter().plot_fitted(_document(40, log=True), "Curve")
    _check(fig, "Curve: measurements and saved dose-response fits", ["not refitted"])


def test_l3_l4_l5_prepared_fits_raw_curves_and_ecx_guides():
    doc = _document(40, log=True)
    plotter = PrismPlotter()
    with_raw = plotter.plot_fitted(doc, "Curve", saved=True)
    _check(with_raw, "Curve: measurements and saved dose-response fits")
    curves = plotter.plot_fitted(doc, "Curve", saved=True, show_raw=False)
    _check(curves, "Saved dose-response curves for Curve", ["raw points are hidden"])
    guides = plotter.plot_fitted(doc, "Curve", saved=True, ecx=[20, 50])
    _check(guides, "Saved dose-response curves with ECx reference guides", ["EC20 and EC50", "model-derived"])


def test_l6_legacy_summary_titles_single_and_multi():
    doc = _document(40, log=True)
    single = PrismPlotter().plot_analysis_summary(doc, params=["Top"])
    _check(single, "Saved fit parameters by dataset", ["standard errors (SE)"])
    multi = PrismPlotter().plot_analysis_summary(doc, params=["Top", "logIC50"], error_bars=False)
    _check(multi, "Saved fit-parameter overview", ["no uncertainty is shown"])


@pytest.mark.parametrize("kind,title", [("bar", "Top by dataset"), ("jitter", "Individual Top estimates by dataset")])
@pytest.mark.parametrize("mode,text", [("se", "(SE)"), ("ci", "(CI"), ("none", "no uncertainty")])
def test_l7_review_parameters_label_the_interval(kind, title, mode, text):
    fig = PrismPlotter().plot_analysis_summary(_document(40, log=True), params=["Top"], kind=kind, uncertainty=mode)
    _check(fig, title, [text])


def test_numeric_summary_modes_stay_numeric():
    frame = PrismPlotter().plot_analysis_summary(_document(40, log=True), params=["Top"], kind="table")
    assert hasattr(frame, "columns") and not hasattr(frame, "savefig")


@pytest.mark.parametrize("display,title,caption", [
    ("mean", "Mean response across confirmed members", "mean prediction"),
    ("range", "Confirmed member responses and fitted-curve range", "not a confidence interval")])
def test_l8_aggregate_titles_and_range_wording(display, title, caption):
    report = summarize_aggregated_fits(*_aggregation_inputs())
    plotter = PrismPlotter()
    for show_raw in (True, False):  # raw-mean visibility
        fig = plotter.plot_aggregated(report, fit_display=display, show_raw=show_raw)
        _check(fig, title, [caption])
        labels = [t.get_text() for lg in fig.legends for t in lg.get_texts()]
        assert any("raw member mean" in label for label in labels) == show_raw


def test_presentation_none_is_the_default_themed_figure():
    plain = PrismPlotter().plot_raw(_document(40))
    explicit = PrismPlotter().plot_raw(_document(40), presentation=None)
    assert _text(plain, "title") == _text(explicit, "title") == "Dose across the concentration range"
    assert tuple(plain.get_size_inches()) == (8.0, 5.5)


def test_user_title_subtitle_caption_override_and_legend_below():
    presentation = theme.Presentation(title="CD4 inhibition across donors", subtitle="Ki67 - CD4",
                                      caption="Each point is one well.", legend="below", font_scale=1.2)
    fig = PrismPlotter().plot_raw(_document(40), presentation=presentation)
    assert _text(fig, "title") == "CD4 inhibition across donors" and _text(fig, "subtitle") == "Ki67 - CD4"
    assert _text(fig, "caption") == "Each point is one well." and theme.validate_layout(fig) == []
    assert fig.axes[0].xaxis.get_ticklabels()[0].get_fontsize() == pytest.approx(11 * 1.2)


def test_publication_profile_uses_the_larger_canvas_with_the_same_type_sizes():
    fig = PrismPlotter().plot_raw(_document(40), presentation=theme.Presentation(profile="publication"))
    assert tuple(fig.get_size_inches()) == (10.0, 7.0) and theme.validate_layout(fig) == []
    assert _text(fig, "title") == "Dose across the concentration range"


def test_global_style_is_untouched_after_a_plot():
    import matplotlib

    before = dict(matplotlib.rcParams)
    PrismPlotter().plot_raw(_document(40))
    assert matplotlib.rcParams["axes.facecolor"] == before["axes.facecolor"]
    assert matplotlib.rcParams["font.family"] == before["font.family"]


def test_long_names_and_math_like_text_are_literal():
    title = "IC$_{50}$ " + "very long molecule name " * 8 + "100%"
    fig = PrismPlotter().plot_raw(_document(40), presentation=theme.Presentation(title=title))
    assert theme.validate_layout(fig) == [] and "$" in _text(fig, "title")  # shown literally, escaped for matplotlib


@pytest.mark.parametrize("call", [
    lambda p, d, pres: p.plot_raw(d, presentation=pres),
    lambda p, d, pres: p.plot_raw({"a.prism": d}, presentation=pres),
    lambda p, d, pres: p.plot_fitted(d, "Curve", presentation=pres),
    lambda p, d, pres: p.plot_analysis_summary(d, params=["Top"], presentation=pres),
    lambda p, d, pres: p.plot_analysis_summary(d, params=["Top"], kind="jitter", presentation=pres),
])
def test_axis_title_overrides_apply_on_every_chart(call):
    pres = theme.Presentation(xlabel="Dose (nM)", ylabel="Signal (%)")
    for fig in _figs(call(PrismPlotter(), _document(40, log=True), pres)):
        axes = [a for a in fig.axes if a.get_visible()]
        assert {a.get_xlabel() for a in axes} == {"Dose (nM)"}
        assert {a.get_ylabel() for a in axes} == {"Signal (%)"}


def test_axis_limits_come_only_from_an_explicit_override():
    plain = PrismPlotter().plot_raw(_document(40))
    fig = PrismPlotter().plot_raw(_document(40), presentation=theme.Presentation(xlim=(0, 200), ylim=(-5, 50)))
    assert fig.axes[0].get_xlim() == pytest.approx((0, 200)) and fig.axes[0].get_ylim() == pytest.approx((-5, 50))
    assert plain.axes[0].get_xlim() != pytest.approx((0, 200))


# -- stable categories ---------------------------------------------------------------------------------------------

def test_stable_categories_index_the_sorted_universe():
    assert stable_categories(["B", "C"], ["C", "A", "B", "A"]) == {"B": 1, "C": 2}
    assert stable_categories([], ["A"]) == {}
    assert stable_categories(["Z", "A"], ["A", "B"]) == {"A": 0, "Z": 2}  # an unseen category follows the universe


def _curve_colours(fig):
    return {line.get_label(): to_hex(line.get_color()).upper() for ax in fig.axes for line in ax.lines
            if line.get_label() and not line.get_label().startswith("_") and line.get_linestyle() == "-"}


def test_filter_keeps_colour():
    docs = _three_documents()
    plotter = PrismPlotter()
    prepared = plotter.prepare_fitted(docs)
    removed = prepared.audit.loc[prepared.audit.source_file.eq("a.prism")].iloc[0]
    scope = tuple(removed[k] for k in ("source_file", "table_id", "analysis_id", "dataset_id", "fit_uid"))
    filtered = plotter.prepare_fitted(docs, excluded_fits={scope: "removed by the user"})
    assert filtered.audit.fit_reason.notna().sum() == 1
    for show_raw in (True, False):
        full = _curve_colours(plotter.plot_prepared_fitted(prepared, show_raw=show_raw))
        kept = _curve_colours(plotter.plot_prepared_fitted(filtered, show_raw=show_raw))
        assert len(full) == 3 and len(kept) == 2
        for label, colour in kept.items():
            assert full[label] == colour, (label, full, kept)


def test_default_colours_follow_the_sorted_dualitas_sequence():
    plotter = PrismPlotter()
    fig = plotter.plot_prepared_fitted(plotter.prepare_fitted(_three_documents()), show_raw=False)
    colours = _curve_colours(fig)
    assert [colours[label] for label in sorted(colours)] == [c.upper() for c in theme.CATEGORICAL[:3]]


# -- series tagging (D6) -------------------------------------------------------------------------------------------

def test_fitted_points_and_curve_of_one_dataset_share_a_series_gid():
    plotter = PrismPlotter(xscale="log")
    fig = plotter.plot_prepared_fitted(plotter.prepare_fitted(_three_documents(), ecx=[50]), show_raw=True)
    tags = _tag_map(fig)
    assert sorted(tags) == ["series:0", "series:1", "series:2"]
    for arts in tags.values():
        assert {type(a).__name__ for a in arts} == {"PathCollection", "Line2D"}
    guides = [line for ax in fig.axes for line in ax.lines if line.get_linestyle() == ":"]
    assert guides and all(not (g.get_gid() or "").startswith("series:") for g in guides)  # theme artists, no series


def test_series_index_is_the_sorted_legend_position_in_every_panel():
    fig = PrismPlotter().plot_raw(_three_documents())
    legend = [t.get_text() for t in fig.legends[0].get_texts()]
    assert legend == sorted(legend)
    seen = {}
    for ax in fig.axes:
        for coll in ax.collections:
            seen.setdefault(coll.get_label(), set()).add(coll.get_gid())
    assert seen
    for label, gids in seen.items():
        assert gids == {f"series:{legend.index(label)}"}, (label, gids, legend)


def test_aggregate_band_line_and_points_share_the_group_gid():
    report = summarize_aggregated_fits(*_aggregation_inputs())
    fig = PrismPlotter().plot_aggregated(report, fit_display="range", show_raw=True)
    tags = _tag_map(fig)
    assert len(tags) == report.summary.aggregation_group.nunique()
    from matplotlib.collections import PathCollection, PolyCollection
    from matplotlib.lines import Line2D

    for arts in tags.values():
        assert {kind for kind in (Line2D, PathCollection, PolyCollection) if any(isinstance(a, kind) for a in arts)}             == {Line2D, PathCollection, PolyCollection}


def test_review_bars_and_jitter_median_lines_are_tagged_per_category():
    docs = {"a.prism": _document(40), "b.prism": _document(80)}
    bars = PrismPlotter().plot_analysis_summary(docs, params=["Top"], kind="bar", category_by="source_file")
    tags = _tag_map(bars)
    assert sorted(tags) == ["series:0", "series:1"]
    assert all(any(isinstance(a, plt.Rectangle) for a in arts) for arts in tags.values())
    jitter = PrismPlotter().plot_analysis_summary(docs, params=["Top"], kind="jitter", category_by="source_file")
    assert sorted(_tag_map(jitter)) == ["series:0", "series:1"]


def test_legacy_summary_bars_are_tagged_per_dataset():
    fig = PrismPlotter().plot_analysis_summary(_document(40, log=True), params=["Top"])
    assert sorted(_tag_map(fig)) == ["series:0"]


def test_series_override_restyles_artists_and_legend_without_touching_data():
    plotter = PrismPlotter()
    prepared = plotter.prepare_fitted(_three_documents())
    base = plotter.plot_prepared_fitted(prepared, show_raw=True)
    override = {1: {"color": "#FF0000", "marker": "square", "filled": False}}
    styled = plotter.plot_prepared_fitted(prepared, show_raw=True,
                                          presentation=theme.Presentation.from_args({"series": override}))
    assert theme.validate_layout(styled) == []
    for ax_a, ax_b in zip(base.axes, styled.axes):
        assert [list(a.get_ydata()) for a in ax_a.lines] == [list(b.get_ydata()) for b in ax_b.lines]
        assert [a.get_offsets().tolist() for a in ax_a.collections] == [b.get_offsets().tolist()
                                                                         for b in ax_b.collections]
    records = {r["index"]: r for r in theme.extract_series(styled)}
    assert sorted(records) == [0, 1, 2]
    assert records[1]["color"] == "#FF0000" and records[1]["filled"] is False and records[0]["color"] != "#FF0000"


def test_bad_series_override_is_a_value_error():
    with pytest.raises(ValueError):
        theme.Presentation.from_args({"series": {"zero": {"color": "#FF0000", "marker": "circle"}}})


# -- CLI -----------------------------------------------------------------------------------------------------------

def _tiny_prism(tmp_path):
    path = tmp_path / "tiny.prism"
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", '{"sheets":{"data":["sheet"]},"sheetAttributesMap":{"sheet":{"title":"Demo"}}}')
        archive.writestr("data/sheets/sheet/sheet.json", '{"table":{"uid":"table","xDataSet":"x","dataSets":["y"]}}')
        archive.writestr("data/sets/y.json", '{"title":"Signal"}')
        archive.writestr("data/tables/table/data.csv", "1,3\n2,5\n")
    return path


def test_cli_plot_accepts_presentation_options_and_exports_every_format(tmp_path):
    out = tmp_path / "figs" / "raw.png"
    argv = ["plot", str(_tiny_prism(tmp_path)), "--type", "raw", "--output", str(out), "--title", "My raw data",
            "--subtitle", "Demo run", "--caption", "Two points.", "--profile", "teams", "--formats", "png,svg,pdf"]
    assert cli.main(argv) == 0
    names = sorted(p.name for p in out.parent.iterdir())
    assert {"raw.png", "raw_full.png", "raw.svg", "raw.pdf"} <= set(names), names


def test_cli_default_is_one_themed_publication_png(tmp_path):
    from PIL import Image

    out = tmp_path / "figs" / "raw.png"
    assert cli.main(["plot", str(_tiny_prism(tmp_path)), "--type", "raw", "--output", str(out)]) == 0
    assert sorted(p.name for p in out.parent.iterdir()) == ["raw.png"]
    with Image.open(out) as image:
        assert image.size == (3000, 2100)


def test_cli_svg_output_name_keeps_working(tmp_path):
    out = tmp_path / "figs" / "raw.svg"
    assert cli.main(["plot", str(_tiny_prism(tmp_path)), "--type", "raw", "--output", str(out)]) == 0
    assert out.is_file() and out.read_text(encoding="utf-8").rstrip().endswith("</svg>")


# -- one artist per series (raw scatter, jitter, error bars) ----------------------------------------------------------

def test_legacy_raw_draws_one_tagged_scatter_per_dataset_and_a_series_override_reaches_it():
    import pandas as pd

    frame = pd.DataFrame({"x": [1, 2, 3, 1, 2, 3, 1, 2], "y": [3, 2, 1, 6, 5, 4, 9, 8],
                          "Dataset": list("bbbaaaccc"[:8])})
    base = PrismPlotter().plot_raw(frame)
    assert [c.get_label() for c in base.axes[0].collections] == ["a", "b", "c"]  # sorted, one artist each
    assert [c.get_gid() for c in base.axes[0].collections] == ["series:0", "series:1", "series:2"]
    styled = PrismPlotter().plot_raw(frame, presentation=theme.Presentation.from_args(
        {"series": {0: {"color": "#FF0000", "marker": "square"}}}))
    first, *others = styled.axes[0].collections
    assert to_hex(first.get_edgecolor()[0]).upper() == "#FF0000"
    assert all(to_hex(c.get_facecolor()[0]).upper() != "#FF0000" for c in others)
    assert sorted(first.get_offsets().tolist()) == [[1.0, 6.0], [2.0, 5.0], [3.0, 4.0]]  # the data are untouched


def test_jitter_scatter_and_error_bars_are_one_artist_per_category():
    docs = {"a.prism": _document(40), "b.prism": _document(80)}
    fig = PrismPlotter().plot_analysis_summary(docs, params=["Top"], kind="jitter", category_by="source_file")
    ax = fig.axes[0]
    assert sorted({c.get_gid() for c in ax.collections}) == ["series:0", "series:1"]
    assert len(ax.collections) >= 4  # a scatter and an error-bar collection per category


def test_legacy_summary_error_bars_are_tagged_per_dataset():
    fig = PrismPlotter().plot_analysis_summary(_document(40, log=True), params=["Top"])
    bars = [c for c in fig.axes[0].collections if type(c).__name__ == "LineCollection"]
    assert bars and all(c.get_gid() == "series:0" for c in bars)


# -- readable duplicate labels, non-finite points -----------------------------------------------------------------------

@pytest.mark.parametrize("draw", [
    lambda p, docs: p.plot_raw(docs),
    lambda p, docs: p.plot_prepared_fitted(p.prepare_fitted(docs), show_raw=True),
])
def test_duplicate_dataset_names_get_readable_legend_labels(draw):
    fig = draw(PrismPlotter(), _three_documents())  # "Drug A" in the table "Dose" of three files
    labels = [t.get_text() for lg in fig.legends for t in lg.get_texts()]
    assert labels and len(set(labels)) == len(labels)
    assert all("[" not in label and '"' not in label for label in labels), labels
    assert any(label.startswith("Drug A \u00b7 Dose \u00b7 a") for label in labels), labels
    assert not [i for i in theme.validate_layout(fig) if "clipped" in i], theme.validate_layout(fig)


def test_series_index_and_colour_do_not_depend_on_the_readable_label():
    plotter = PrismPlotter()
    fig = plotter.plot_prepared_fitted(plotter.prepare_fitted(_three_documents()), show_raw=False)
    assert sorted(_tag_map(fig)) == ["series:0", "series:1", "series:2"]
    assert sorted(_curve_colours(fig).values()) == sorted(c.upper() for c in theme.CATEGORICAL[:3])


def test_raw_scatter_drops_non_finite_points_like_seaborn_did():
    import pandas as pd

    frame = pd.DataFrame({"x": [1, 2, 3, 4, 5, 6], "y": [1, float("nan"), 3, float("inf"), 5, float("nan")],
                          "Dataset": ["a"] * 6})
    fig = PrismPlotter().plot_raw(frame)
    assert fig.axes[0].collections[0].get_offsets().tolist() == [[1.0, 1.0], [3.0, 3.0], [5.0, 5.0]]


@pytest.mark.parametrize("draw", [
    lambda p, docs: p.plot_raw(docs),
    lambda p, docs: p.plot_prepared_fitted(p.prepare_fitted(docs), show_raw=True),
])
def test_duplicate_panel_titles_are_readable_and_distinct(draw):
    fig = draw(PrismPlotter(), _three_documents())
    titles = [a.get_title().replace("\n", " ") for a in fig.axes if a.get_visible()]
    assert len(titles) == 3 and len(set(titles)) == 3, titles
    assert all("[" not in t and '"' not in t for t in titles), titles


@pytest.mark.parametrize("kind", ["bar", "jitter"])
def test_duplicate_category_tick_labels_are_readable_and_distinct(kind):
    docs = {"a.prism": _document(40), "b.prism": _document(80)}  # one dataset name, two files
    fig = PrismPlotter().plot_analysis_summary(docs, params=["Top"], kind=kind)
    ticks = [t.get_text().replace("\n", " ") for t in fig.axes[0].get_xticklabels()]
    assert len(ticks) == 2 and len(set(ticks)) == 2, ticks
    assert all("[" not in t and '"' not in t for t in ticks), ticks


# --- review figures keep legends, labels and marks inside the page (fix round 1, ruling R36) ---

REVIEW_CASES = ["review_raw", "review_fitted", "review_parameters_bar", "review_parameters_jitter"]


def _case_figures(name, profile):
    import plot_snapshot as ps

    with theme.theme_context(profile):
        return [f for f in ps.CASES[name]() if hasattr(f, "get_size_inches")]


@pytest.mark.parametrize("profile", ["teams", "publication"])
@pytest.mark.parametrize("name", REVIEW_CASES + ["review_aggregate_mean"])
def test_review_figures_pass_the_layout_check_and_keep_the_card_box(name, profile):
    prof = theme.PROFILES[profile]
    figures = _case_figures(name, profile)
    assert figures
    for fig in figures:
        assert theme.validate_layout(fig) == []
        width, height = fig.get_size_inches()
        assert width <= prof.figsize[0] + 1e-6 and height <= width + 1e-6, (name, width, height)


@pytest.mark.parametrize("name", ["review_raw", "review_fitted"])
def test_review_xy_panels_stay_readable(name):
    fig = _case_figures(name, "teams")[0]
    heights = [ax.get_position().height * fig.get_figheight() for ax in fig.axes if ax.get_visible()]
    assert min(heights) >= 1.8, heights  # inches: not a flat strip


def test_review_parameter_marks_are_kept_and_ticks_do_not_overlap():
    figures = _case_figures("review_parameters_bar", "teams")
    for fig in figures:
        for ax in fig.axes:
            if ax.get_visible() and ax.get_xticks().size:
                slot = ax.get_position().width * fig.get_figwidth() / len(ax.get_xticks())
                assert slot >= 0.2, slot  # inches per category: one-line labels at 45 degrees stay apart


# --- fix round 3: ambient profile, distinct series styles, one mark per flagged fit ---

def test_library_figures_follow_the_ambient_profile():
    for name, wide in (("teams", 8.0), ("publication", 10.0)):
        with theme.theme_context(name):
            fig = PrismPlotter().plot_raw(_document(40))
        assert fig.get_size_inches()[0] == pytest.approx(wide, abs=0.05), name  # the profile canvas, not always teams
        assert fig.get_dpi() == theme.PROFILES[name].dpi
        plt.close(fig)
    fig = PrismPlotter().plot_raw(_document(40), presentation=theme.Presentation(profile="publication"))
    assert fig.get_size_inches()[0] == pytest.approx(10.0, abs=0.05)  # an explicit profile still wins
    plt.close(fig)


def _panel_styles(fig):
    """(colour, marker) of every series drawn in each panel: one entry per series label."""
    from matplotlib.collections import PathCollection

    out = []
    for ax in fig.axes:
        if not ax.get_visible():
            continue
        styles = {}
        for coll in ax.collections:
            if isinstance(coll, PathCollection) and coll.get_label() and not coll.get_label().startswith("_"):
                styles[coll.get_label()] = (to_hex(coll.get_edgecolor()[0] if len(coll.get_edgecolor()) else coll.get_facecolor()[0]),
                                            tuple(map(tuple, coll.get_paths()[0].vertices.round(3))))
        out.append(styles)
    return out


@pytest.mark.parametrize("name", ["review_fitted", "review_raw"])
def test_series_in_one_panel_never_share_colour_and_marker(name):
    figs = _case_figures(name, "teams")
    for fig in figs:
        for styles in _panel_styles(fig):
            assert len(set(styles.values())) == len(styles), styles


def test_each_flagged_fit_keeps_its_own_mark():
    import pandas as pd

    from prism_extractor.plotting import _sns

    n = 5
    points = pd.DataFrame({"category": ["a"] * n, "estimate": [1.0, 1.0, 2.0, 2.0, 3.0],
                           "x": [-0.24, -0.12, 0.0, 0.12, 0.24], "width": [0.09] * n, "color": ["#51AEE2"] * n,
                           "minus": [0.1] * n, "plus": [0.1] * n, "high_se": [True] * n})
    fig, ax = plt.subplots(figsize=(8, 5.5))
    _sns.draw_review_parameters(ax, (points, ["a"], "IC50", "bar"), {})
    marks = [t for t in ax.texts if t.get_text().startswith("*")]
    assert len(marks) == n and len({round(t.xy[0], 6) for t in marks}) == n  # N flagged fits: N marks at N distinct x
    assert theme.validate_layout(fig) == []
    plt.close(fig)


# --- restored in fix round 4: panel split and figure-cap layout checks ---

def test_review_parameter_panels_use_the_canvas_and_split_when_labels_do_not_fit():
    figs = _case_figures("review_parameters_jitter", "teams")
    visible = [ax for f in figs for ax in f.axes if ax.get_visible()]
    assert all(ax.get_visible() for f in figs for ax in f.axes)  # a balanced grid: no empty cell left over
    assert all(ax.get_position().width * ax.figure.get_figwidth() >= 2.5 for ax in visible)  # inches: not tiny panels


def test_many_categories_that_add_figures_still_hit_the_figure_cap(tmp_path):
    from prism_extractor import PrismParser
    from test_prism_skills import _prism

    labels = [f"molecule {i:02d} variant" for i in range(30)]
    path = _prism(tmp_path / "20260302 CPI Many.prism", [("t1", "JC 2518 CD4 Ki67", labels, 2)], se=[0.1] * 30)
    docs = {path.name: PrismParser(str(path)).parse()}
    with pytest.raises(ValueError, match="figures requested"):
        PrismPlotter(max_figures=1, yscale="log").plot_analysis_summary(docs, kind="bar")
    figs = PrismPlotter(yscale="log").plot_analysis_summary(docs, kind="bar")
    assert isinstance(figs, list) and len(figs) > 1
    for fig in figs:
        assert theme.validate_layout(fig) == []
    plt.close("all")
