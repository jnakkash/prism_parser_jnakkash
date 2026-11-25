"""Skill renderers (plot, plot_columns, plot_parameters, table_image): theme, in-image titles, per-profile builds."""

import itertools

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from PIL import Image

from prism_extractor.plotting import theme
from skills.prism_data_table import data_table as dt
from skills.prism_plotting import plotting
from test_prism_skills import _docs, _prism

BISPECIFIC = ["CD45(10-mid)/IL2RB(13-lead)", "CD45(10-high)xCD3", "Isotype", "DUA1023"]
SE = [0.1, 0.2, None, 2.0]


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


@pytest.fixture
def study(tmp_path):
    files = [
        _prism(tmp_path / "20261015 CPI Assay DTX101 with FB and ANB.prism",
               [("t1", "JC 3303 CD4 Ki67", BISPECIFIC, 2), ("t2", "JC 2518 CD8 Ki67", BISPECIFIC, 2)], se=SE),
        _prism(tmp_path / "20261030 CHO APC DTX101.prism", [("t9", "ET 2597 CD4 Ki67", BISPECIFIC, 2)], se=SE),
    ]
    docs = _docs(files)
    table = dt.build(docs)
    return table, dt.fit_table(table, docs), docs, tmp_path / "out"


def figure(result, index=0, profile=theme.TEAMS):
    with theme.theme_context(profile):
        return result.builds[index](profile)


def title(fig):
    return next(t.get_text().replace("\n", " ") for t in fig.texts if t.get_gid() == "figure-title")


def clean(result):
    assert result.status in ("ok", "partial"), result.message()
    assert not any(w.startswith("Layout check") for w in result.warnings), result.warnings
    assert result.builds and len(result.builds) == len(result.png_paths)


def test_previews_are_teams_sized_and_builds_export_every_profile(study):
    table, fits, docs, out = study
    result = plotting.plot(table, docs, out, filters={"filename": table.filename.iat[0]})
    clean(result)
    with Image.open(result.png_paths[0]) as image:
        assert image.size[0] == 1024
    assert not list(out.glob("*_full.png")) and not list(out.glob("*.svg"))  # the bot exports other profiles later
    full = figure(result, 0, theme.PUBLICATION)
    assert full.get_size_inches()[0] == theme.PUBLICATION.figsize[0] and full.dpi == theme.PUBLICATION.dpi


def test_s1_raw_and_fitted_titles(study):
    table, fits, docs, out = study
    one = {"table_title": "JC 3303 CD4 Ki67"}
    raw = plotting.plot(table, docs, out, overlay_fits=False, filters=one)
    clean(raw)
    assert title(figure(raw)).endswith("across the concentration range")
    fitted = plotting.plot(table, docs, out / "f", filters=one)
    clean(fitted)
    assert "saved dose-response fits" in title(figure(fitted))


@pytest.mark.parametrize("chart,expected", [
    ("jitter", "Individual IC50 estimates by molecule"),
    ("bar", "IC50 by molecule: individual estimates and median")])
def test_parameter_titles(study, chart, expected):
    table, fits, docs, out = study
    result = plotting.plot_parameters(fits, out, chart=chart, max_relative_se=None)
    clean(result)
    assert title(figure(result)) == expected


def test_plot_table_columns_have_a_generic_title(study):
    table, fits, docs, out = study
    frame, _ = dt.select_fits(fits, "IC50", None, None)
    result = plotting.plot_columns(frame, out, y="IC50", kind="box", noun="fits")
    clean(result)
    assert title(figure(result)) == "IC50 by molecule"


def test_extrapolated_segment_still_dotted(study):
    table, fits, docs, out = study
    result = plotting.plot(table, docs, out, filters={"table_title": "JC 3303 CD4 Ki67"}, x_padding_pct=100)
    clean(result)
    ax = figure(result).axes[0]
    measured = table[table.table_title.eq("JC 3303 CD4 Ki67")]["x"]
    dotted = [line for line in ax.lines if line.get_linestyle() == ":"]
    assert dotted and any(np.min(l.get_xdata()) < 10 ** float(measured.min()) for l in dotted)
    assert any(line.get_linestyle() != ":" for line in ax.lines)  # the measured part stays solid


def test_series_override_figure_only(study, tmp_path):
    table, fits, docs, out = study
    state = {}
    plain = plotting.plot(table, docs, out, style_state=state, filters={"table_title": "JC 3303 CD4 Ki67"})
    dt.save_styles(tmp_path / "s", state)
    before = (tmp_path / "s" / dt.STYLE_FILE).read_bytes()
    series = {0: theme.SeriesStyle("#D55E00", "square", filled=False)}
    styled = plotting.plot(table, docs, out / "x", style_state=state, presentation=theme.Presentation(series=series),
                           filters={"table_title": "JC 3303 CD4 Ki67"})
    dt.save_styles(tmp_path / "s", state)
    assert (tmp_path / "s" / dt.STYLE_FILE).read_bytes() == before
    assert "D55E00" not in repr(state).upper()
    recolored = [l for l in figure(styled).axes[0].lines if l.get_gid() == "series:0"]
    assert recolored and {l.get_color().upper() for l in recolored} == {"#D55E00"}
    assert not any(l.get_color().upper() == "#D55E00" for l in figure(plain).axes[0].lines)


def test_series_gids_cover_points_and_curves(study):
    table, fits, docs, out = study
    result = plotting.plot(table, docs, out, filters={"table_title": "JC 3303 CD4 Ki67"})
    ax = figure(result).axes[0]
    points = [c for c in ax.collections if len(c.get_offsets())]
    assert points and all((c.get_gid() or "").startswith("series:") for c in points)
    assert ax.lines and all((l.get_gid() or "").startswith("series:") for l in ax.lines)
    # a dataset's points and its saved curve share one index; every molecule has both
    assert {c.get_gid() for c in points} == {l.get_gid() for l in ax.lines}
    columns = plotting.plot_columns(*[dt.select_fits(dt.fit_table(table, docs), "IC50", None, None)[0]], out / "c",
                                    y="IC50", kind="jitter", noun="fits")
    dots = [c for c in figure(columns).axes[0].collections if c.get_gid()]
    assert dots and all(c.get_gid().startswith("series:") for c in dots)


def test_no_internal_key_reaches_a_legend_title_or_tick(study):
    table, fits, docs, out = study
    for result in (plotting.plot(table, docs, out), plotting.plot_parameters(fits, out / "p", max_relative_se=None)):
        for fig in (figure(result, i) for i in range(len(result.builds))):
            texts = [t.get_text() for t in fig.findobj(plt.Text)]
            assert not any('["' in t or "\\[" in t or ".prism" in t for t in texts), texts


def test_non_finite_points_are_not_drawn(study):
    table, fits, docs, out = study
    bad = table.copy()
    bad.loc[bad.index[:3], "y"] = np.nan
    result = plotting.plot(bad, docs, out, overlay_fits=False)
    drawn = np.concatenate([c.get_offsets() for fig in map(lambda i: figure(result, i), range(len(result.builds)))
                            for ax in fig.axes for c in ax.collections])
    assert np.isfinite(drawn).all() and len(drawn) == result.raw_points


def test_user_text_axis_titles_and_legend_overrides_reach_the_image(study):
    table, fits, docs, out = study
    words = theme.Presentation(title="CD4 across donors", subtitle="Ki67", caption="Each point is one well.",
                               xlabel="Dose (nM)", ylabel="% Ki67", legend="below", font_scale=1.2)
    result = plotting.plot(table, docs, out, filters={"table_title": "JC 3303 CD4 Ki67"}, presentation=words)
    clean(result)
    fig = figure(result)
    assert title(fig) == "CD4 across donors"
    assert fig.axes[0].get_xlabel() == "Dose (nM)" and fig.axes[0].get_ylabel() == "% Ki67"


def test_numerous_categories_split_into_separately_titled_panels(tmp_path):
    labels = [f"molecule {i:02d} " + "x" * 12 for i in range(30)]
    docs = _docs([_prism(tmp_path / "20260302 CPI Many.prism", [("t1", "JC 2518 CD4 Ki67", labels, 2)], se=[0.1] * 30)])
    fits = dt.fit_table(dt.build(docs), docs)
    result = plotting.plot_parameters(fits, tmp_path / "o", chart="jitter", max_relative_se=None, panel_by=None)
    clean(result)
    assert len(result.png_paths) == 2  # 30 categories: 3 panels of at most 12, two per figure
    assert "(categories 1-12 of 30)" in figure(result, 0).axes[0].get_title()
    assert result.raw_points == 30 and "3 panels" in result.message()


def test_long_names_and_math_like_text_are_literal_and_clean(study):
    table, fits, docs, out = study
    long = "IC$_{50}$ " + "very long descriptive molecule name " * 4
    fits = fits.assign(derived_molecule=fits["derived_molecule"].replace({"DUA1023": long}))
    result = plotting.plot_parameters(fits, out, max_relative_se=None,
                                      presentation=theme.Presentation(title="$x$ " + "title " * 30))
    clean(result)
    assert title(figure(result)).startswith(r"\$x\$")


def test_one_per_puts_each_panel_in_its_own_figure(study):
    table, fits, docs, out = study
    many = plotting.plot(table, docs, out)
    one = plotting.plot(table, docs, out / "o", presentation=theme.Presentation(one_per="panel"))
    assert len(many.png_paths) == 2 and len(one.png_paths) == 3  # three panels, two per figure by default
    assert many.raw_points == one.raw_points and many.curves == one.curves


def test_empty_selection_returns_a_failed_result_without_images(study):
    table, fits, docs, out = study
    result = plotting.plot(table, docs, out, filters={"derived_cell_type": "NK"})
    assert result.status == "failed" and not result.png_paths and not result.builds


def test_table_image_is_themed_and_rebuilds_per_profile(tmp_path):
    frame = pd.DataFrame({"file": ["a.prism"] * 3, "IC50": ["0.1", "1", "10"]})
    result = plotting.table_image(frame, tmp_path, title="IC50 of saved fits")
    clean(result)
    assert title(figure(result)) == "IC50 of saved fits"
    assert figure(result, 0, theme.PUBLICATION).dpi == theme.PUBLICATION.dpi


def test_a_bad_presentation_is_refused(study):
    table, fits, docs, out = study
    with pytest.raises(TypeError):
        plotting.plot(table, docs, out, presentation="nope")


def _within_card(result, profile_width):
    """Teams previews fit the 1024 px card; every profile build is no wider than the profile and no taller than wide."""
    for path in result.png_paths:
        with Image.open(path) as image:
            assert max(image.size) <= 1024, image.size
    for profile in (theme.TEAMS, theme.PUBLICATION):
        for i in range(len(result.builds)):
            width, height = figure(result, i, profile).get_size_inches()
            assert width <= profile.figsize[0] + 1e-6 and height <= width + 1e-6, (profile.name, width, height)


def test_two_panel_plot_preview_fits_the_teams_card(study):
    table, fits, docs, out = study
    result = plotting.plot(table, docs, out, filters={"filename": table.filename.iat[0]})
    assert len(result.builds) == 1 and len(figure(result).axes) >= 2
    clean(result)
    _within_card(result, 8.0)


def test_twelve_category_columns_preview_fits_the_teams_card(tmp_path):
    labels = [f"molecule {i:02d}" for i in range(12)]
    docs = _docs([_prism(tmp_path / "20260302 CPI Twelve.prism", [("t1", "JC 2518 CD4 Ki67", labels, 2)], se=[0.1] * 12)])
    fits = dt.fit_table(dt.build(docs), docs)
    frame, _ = dt.select_fits(fits, "IC50", None, None)
    result = plotting.plot_columns(frame, tmp_path / "o", y="IC50", kind="jitter", noun="fits")
    clean(result)
    assert result.raw_points == 12
    _within_card(result, 8.0)


def caption(fig):
    return next((t.get_text().replace("\n", " ") for t in fig.texts if t.get_gid() == "figure-caption"), "")


def test_visible_series_never_share_colour_and_marker_whatever_the_registry():
    registry = {"order": [f"old{i}" for i in range(40)]}  # a long session
    values = ["old0", "old11", "old36", "ANB", "Tofacitinib"]
    styles = plotting.color_map(values, registry=registry)
    pairs = [(c, m) for c, m, _ in styles.values()]
    assert len(set(pairs)) == len(pairs)
    assert registry["order"][:40] == [f"old{i}" for i in range(40)]  # nothing renumbered


def test_36_series_have_distinct_styles_and_order_follows_the_registry():
    styles = plotting.color_map([f"s{i:02d}" for i in range(36)])
    assert len({(c, m) for c, m, _ in styles.values()}) == 36
    registry = {"order": ["b", "a"]}
    assert plotting.color_map(["a", "b"], registry=registry)["b"][0] == plotting.DUALITAS[0]


def test_near_colours_differ_by_marker_for_18_series():
    # 18, not 36: with 6 markers each colour uses every marker by 36 series, so near colours must meet there.
    styles = plotting.color_map([f"s{i:02d}" for i in range(18)])
    near = [{plotting.DUALITAS[a], plotting.DUALITAS[b]} for a, b in plotting.NEAR_COLOURS]
    for (c1, m1, _), (c2, m2, _) in itertools.combinations(styles.values(), 2):
        assert not ({c1, c2} in near and m1 == m2)


def test_more_than_36_series_say_that_styles_repeat(tmp_path):
    frame = pd.DataFrame({"derived_molecule": [f"m{i:02d}" for i in range(37)], "IC50": np.linspace(1, 37, 37),
                          "filename": "a.prism"})
    many = plotting.plot_columns(frame, tmp_path / "m", y="IC50", noun="fits")
    few = plotting.plot_columns(frame.head(36), tmp_path / "f", y="IC50", noun="fits")
    assert "Colours and markers repeat after 36 series." in caption(figure(many))
    assert "repeat" not in caption(figure(few))


@pytest.fixture
def one_table_ki67(tmp_path):
    docs = _docs([_prism(tmp_path / "20261015 CPI Assay.prism", [("t1", "CD4 %Ki67+ JC", BISPECIFIC, 2)], se=SE)])
    return dt.build(docs), docs, tmp_path / "out"


def test_y_axis_names_the_readout(one_table_ki67):
    table, docs, out = one_table_ki67
    fig = figure(plotting.plot(table, docs, out))
    assert fig.axes[0].get_ylabel() == "CD4 %Ki67+"


def test_y_axis_names_the_shared_readout_across_panels(study):
    table, fits, docs, out = study
    fig = figure(plotting.plot(table, docs, out, filters={"filename": table.filename.iat[0]}))
    assert [ax.get_ylabel() for ax in fig.axes] == ["Ki67", "Ki67"]


def test_y_axis_says_response_without_one_readout(tmp_path):
    docs = _docs([_prism(tmp_path / "Plain.prism", [("p", "Titration", ["A"], 1)])])
    fig = figure(plotting.plot(dt.build(docs), docs, tmp_path / "out"))
    assert fig.axes[0].get_ylabel() == "Response"


def test_lone_panel_y_axis_drops_donor_and_operator_tokens(study):
    table, fits, docs, out = study
    fig = figure(plotting.plot(table, docs, out, filters={"table_title": "JC 3303 CD4 Ki67"}))
    assert fig.axes[0].get_ylabel() == "CD4 Ki67"


def test_shown_set_without_collision_keeps_registry_styles():
    registry = {"order": ["a", "b", "c", "d", "e", "f"]}
    full = plotting.color_map(list("abcdef"), registry=registry)
    shown = plotting.color_map(["a", "b", "c"], registry=registry)  # blue, yellow, navy: no pair looks alike
    assert shown == {v: full[v] for v in "abc"}
    assert plotting.color_map(["c"], registry=registry)["c"] == full["c"]


def test_shown_set_with_colliding_registry_styles_gets_distinct_rank_styles():
    registry = {"order": [f"old{i}" for i in range(6)] + ["x"]}
    shown = plotting.color_map(["old0", "x"], registry=registry)  # registry indexes 0 and 6: the same blue
    assert shown["old0"][0] != shown["x"][0]
    near = plotting.color_map(["old0", "old4"], registry=registry)  # the two blues
    assert {near["old0"][0], near["old4"][0]} == {plotting.DUALITAS[0], plotting.DUALITAS[1]}


def test_the_same_call_twice_gives_the_same_styles():
    registry = {"order": [f"old{i}" for i in range(20)]}
    values = ["old3", "old9", "old15", "new"]
    assert plotting.color_map(values, registry=registry) == plotting.color_map(values, registry=registry)


def test_lone_panel_y_axis_never_comes_out_empty(tmp_path):
    docs = _docs([_prism(tmp_path / "20261015 CPI Assay.prism", [("t1", "JC 3303", BISPECIFIC, 2)], se=SE)])
    table = dt.build(docs).assign(derived_marker_or_readout="Ki67")  # readout from a user rule, not the title
    fig = figure(plotting.plot(table, docs, tmp_path / "out"))
    assert fig.axes[0].get_ylabel() == "JC 3303"


LONG_TITLE = "JC 3303 CD4 %Ki67+ of live CD3+ T cells after 5 days restimulation with anti-CD3/CD28 beads 1:4"


def test_long_lone_panel_y_label_fits_the_teams_figure(tmp_path):
    docs = _docs([_prism(tmp_path / "20261015 CPI Assay.prism", [("t1", LONG_TITLE, BISPECIFIC, 2)], se=SE)])
    result = plotting.plot(dt.build(docs), docs, tmp_path / "out")
    assert not any(w.startswith("Layout check") for w in result.warnings), result.warnings
    assert figure(result).axes[0].get_ylabel().strip()


def test_short_lone_panel_y_label_is_unchanged(one_table_ki67):
    table, docs, out = one_table_ki67
    assert figure(plotting.plot(table, docs, out)).axes[0].get_ylabel() == "CD4 %Ki67+"
