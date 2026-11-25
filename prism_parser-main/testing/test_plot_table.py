"""plot_table: any column of the fit, ECx or data table, drawn with the same Dualitas styling as the parameter chart."""

import pytest

from skills.prism_data_table import data_table as dt
from skills.prism_plotting import plotting as pl
from test_fit_parameters import files  # noqa: F401
from test_hardening import bot  # noqa: F401
from test_library_bot_integration import _upload
from test_prism_skills import _docs

JITTER_TEXT = (
    "**Figure status: ok.** 1 PNG, 6 fits shown as IC50 by molecule, 2 panels.\n"
    "- 3 hidden: SE above 100% of the estimate.\n- 3 hidden: no saved SE.\n"
    "- 2 fits have no molecule annotation; they are named by their dataset label.\n"
    "The figure is shown in the chat and is also on the download card as a PNG.")
BAR_TEXT = (
    "**Figure status: ok.** 1 PNG, 12 fits shown as IC50 by molecule (bar = median of the shown fits), 1 panel.\n"
    "- 4 fits have no molecule annotation; they are named by their dataset label.\n"
    "The figure is shown in the chat and is also on the download card as a PNG.")
EMPTY_TEXT = (
    "**Figure status: failed.** 0 PNG, 0 raw points, 0 saved fit curves.\n- No IC50 fits match the selection.\n"
    "No figure was produced. Do not tell the user a figure is attached.")


@pytest.fixture
def ecx(files):  # noqa: F811
    docs = _docs(files)
    frame = dt.ecx_table(dt.build(docs), docs, [10, 20, 30, 90])
    return frame[frame["x"].notna()]


def test_plot_parameters_text_is_unchanged_by_the_generalisation(files, tmp_path):  # noqa: F811
    docs = _docs(files)
    fits = dt.fit_table(dt.build(docs), docs)
    assert pl.plot_parameters(fits, tmp_path, color_by="derived_donor_group").message() == JITTER_TEXT
    bars = pl.plot_parameters(fits, tmp_path, chart="bar", max_relative_se=None, panel_by=None)
    assert bars.message() == BAR_TEXT
    assert pl.plot_parameters(fits, tmp_path, filters={"Dataset": "nope"}).message() == EMPTY_TEXT


def test_ecx_jitter_draws_one_dot_per_value_row(ecx, tmp_path):
    result = pl.plot_columns(ecx, tmp_path, y="x", kind="jitter", x="derived_molecule",
                             color_by="derived_donor_group", noun="rows")
    assert result.status == "ok" and result.raw_points == len(ecx) == 48
    assert pl.valid_png(result.png_paths[0]) and "48 rows shown as x by molecule" in result.message()


@pytest.mark.parametrize("kind", ["jitter", "strip", "box", "bar"])
def test_every_categorical_kind_renders(ecx, tmp_path, kind):
    result = pl.plot_columns(ecx, tmp_path, y="x", kind=kind, x="derived_molecule", noun="rows")
    assert result.status == "ok" and result.png_paths and pl.valid_png(result.png_paths[0])


def test_scatter_needs_a_numeric_x_and_renders(ecx, tmp_path):
    result = pl.plot_columns(ecx, tmp_path, y="x", kind="scatter", x="ecx_pct", color_by="derived_donor_group",
                             xscale="linear", noun="rows")
    assert result.status == "ok" and result.raw_points == 48
    bad = pl.plot_columns(ecx, tmp_path, y="x", kind="scatter", x="derived_molecule", noun="rows")
    assert bad.status == "failed" and "numeric" in bad.message()


def test_unknown_column_lists_valid_ones(ecx, tmp_path):
    with pytest.raises(ValueError, match="molecule"):
        pl.plot_columns(ecx, tmp_path, y="nonsense", kind="jitter", x="derived_molecule")
    with pytest.raises(ValueError, match="kind"):
        pl.plot_columns(ecx, tmp_path, y="x", kind="pie", x="derived_molecule")


def test_log_axis_hides_non_positive_values_and_says_so(ecx, tmp_path):
    zeroed = ecx.assign(x=ecx["x"].where(ecx.index != ecx.index[0], 0.0))
    result = pl.plot_columns(zeroed, tmp_path, y="x", kind="jitter", x="derived_molecule", noun="rows")
    assert "1 hidden: not positive, so not on a log axis." in result.warnings and result.raw_points == 47
    nothing = pl.plot_columns(ecx.assign(x=-1.0), tmp_path, y="x", kind="jitter", x="derived_molecule", noun="rows")
    assert nothing.status == "failed" and not nothing.png_paths and "No x rows match the selection." in nothing.warnings


def test_rows_without_a_numeric_value_are_reported(ecx, tmp_path):
    holed = ecx.assign(x=ecx["x"].where(ecx.index != ecx.index[0]))
    result = pl.plot_columns(holed, tmp_path, y="x", kind="jitter", x="derived_molecule", noun="rows")
    assert "1 hidden: no numeric x." in result.warnings and result.raw_points == 47


def _turn(bot, files):  # noqa: F811
    for path in files:
        turn = _upload(bot, path)
    token = bot.turn_files.set(turn)
    bot.tool_build_data_table([p.name for p in files])
    return turn, token


def test_bot_plot_table_draws_an_ecx_figure_in_one_call(bot, files):  # noqa: F811
    turn, token = _turn(bot, files)
    try:
        text = bot.tool_plot_table(source="ecx", kind="jitter", x="molecule", y="x", color_by="donor",
                                   filters={"level": "IC10"}, max_relative_se=None)
    finally:
        bot.turn_files.reset(token)
    assert "Figure status: ok" in text and "12 rows shown as x by molecule" in text
    evidence = turn.evidence[-1]
    assert evidence.operation == "plot_table" and evidence.figures == 1 and len(turn.plots) == 1


def test_bot_plot_table_reports_ecx_rows_with_no_value(bot, files):  # noqa: F811
    for path in files:
        turn = _upload(bot, path)
    token = bot.turn_files.set(turn)
    try:
        bot.tool_build_data_table([p.name for p in files])
        original = dt.ecx_table

        def flat(table, documents, levels, kind="IC"):
            fit = next(iter(next(iter(documents[files[0].name].analyses.values())).results.fits.values()))
            fit.parameters["HillSlope"].estimates[0] = 1.0
            return original(table, documents, levels, kind)

        dt.ecx_table = flat
        try:
            text = bot.tool_plot_table(source="ecx", kind="jitter", x="molecule", y="x", max_relative_se=None)
        finally:
            dt.ecx_table = original
    finally:
        bot.turn_files.reset(token)
    assert "hidden: increasing curve; use kind=EC" in text and "Figure status: ok" in text


def test_bot_plot_table_charts_fit_columns_and_the_data_table(bot, files):  # noqa: F811
    turn, token = _turn(bot, files)
    try:
        fits = bot.tool_plot_table(source="fits", kind="bar", x="molecule", y="IC50")
        slope = bot.tool_plot_table(source="fits", kind="strip", x="molecule", y="HillSlope", yscale="linear", max_relative_se=None)
        data = bot.tool_plot_table(source="data", kind="scatter", x="x", y="y", color_by="molecule",
                                   yscale="linear", panel_by="table_title")
        bad = bot.tool_plot_table(source="nope", kind="jitter", x="molecule", y="IC50")
    finally:
        bot.turn_files.reset(token)
    assert "Figure status: ok" in fits and "fits shown as IC50 by molecule" in fits
    assert "Figure status: ok" in slope and "Figure status: ok" in data
    assert "source" in bad and "Figure status: failed" in bad


def _axes(plot_kwargs, files, tmp_path, monkeypatch):  # noqa: F811
    docs = _docs(files)
    figures = []
    monkeypatch.setattr(pl.plt, "close", figures.append)
    result = pl.plot(dt.build(docs), docs, tmp_path, color_by="derived_molecule", panel_by=["filename"], **plot_kwargs)
    return result, [ax for fig in figures for ax in fig.axes if ax.get_visible()]


def _curve_x(axes):
    return [float(max(line.get_xdata())) for ax in axes for line in ax.lines]


def test_padding_widens_the_sampled_curve(files, tmp_path, monkeypatch):  # noqa: F811
    narrow, axes10 = _axes({}, files, tmp_path, monkeypatch)
    wide, axes100 = _axes({"x_padding_pct": 100}, files, tmp_path, monkeypatch)
    assert narrow.curves == wide.curves > 0
    assert max(_curve_x(axes100)) > 10 * max(_curve_x(axes10))


def test_extension_is_marked_and_warned_only_beyond_the_default(files, tmp_path, monkeypatch):  # noqa: F811
    default, axes = _axes({}, files, tmp_path, monkeypatch)
    assert not any(line.get_alpha() == 0.55 for ax in axes for line in ax.lines)
    assert not any("extended" in w for w in default.warnings)
    wide, axes = _axes({"x_padding_pct": 100}, files, tmp_path, monkeypatch)
    assert any(line.get_alpha() == 0.55 for ax in axes for line in ax.lines)  # the dotted extrapolated parts
    assert "Curves extended 100% beyond the measured X range; the dotted parts are extrapolation." in wide.warnings


def test_bot_clamps_the_padding(bot, files, monkeypatch):  # noqa: F811
    turn, token = _turn(bot, files)
    seen = {}
    monkeypatch.setattr(bot.plotting, "plot", lambda *a, **k: seen.update(k) or pl.RenderResult("failed"))
    try:
        bot.tool_plot_data_table(x_padding_pct=1000)
        assert seen["x_padding_pct"] == 300
        bot.tool_plot_data_table()
        assert seen["x_padding_pct"] == 10
        bot.tool_plot_data_table(x_padding_pct=-5)
        assert seen["x_padding_pct"] == 0
    finally:
        bot.turn_files.reset(token)


def test_ecx_chart_says_how_many_plotted_values_are_extrapolated(bot, tmp_path):  # noqa: F811
    from test_fit_parameters import BISPECIFIC, SE
    from test_prism_skills import _prism

    narrow = _prism(tmp_path / "narrow.prism", [("t1", "JC 3303 CD4 Ki67", BISPECIFIC, 2)], x=[-1, 0], se=SE)
    turn = _upload(bot, narrow)
    token = bot.turn_files.set(turn)
    try:
        bot.tool_build_data_table([narrow.name])
        text = bot.tool_plot_table(source="ecx", kind="jitter", x="molecule", y="x", max_relative_se=None,
                                   filters={"level": "IC90"})
    finally:
        bot.turn_files.reset(token)
    # IC90 of the fits with logIC50 0 and 1 lies above the measured range [-1, 0]; the other two are inside.
    assert "Figure status: ok" in text
    assert "2 of 4 plotted values are extrapolated (outside the measured X range); 0 could not be checked." in text
