"""The shared theme: palette, profiles, scoped styling, safe text, titles and layout validation."""

import matplotlib
import matplotlib.pyplot as plt
import pytest

from prism_extractor.plotting import theme


def _figure(profile=theme.TEAMS, labels=("A", "B")):
    fig, ax = plt.subplots(figsize=profile.figsize)
    for i, label in enumerate(labels):
        ax.plot([1, 2, 3], [i, i + 1, i + 2], label=label)
    ax.set_xlabel("Concentration (nM)")
    ax.set_ylabel("Response")
    return fig


def test_palette_values_are_exact():
    assert theme.DUALITAS == {"primary_blue": "#51AEE2", "secondary_blue": "#47A2D4", "yellow": "#F9B104",
                              "orange": "#FFA60D", "navy": "#00023D", "white": "#FFFFFF", "black": "#000000"}
    assert theme.CATEGORICAL[0] == "#51AEE2" and len(set(theme.CATEGORICAL)) == 6


def test_profiles_match_the_spec():
    t = theme.TEAMS
    assert t.figsize == (8.0, 5.5) and t.dpi == 128 and 17 <= t.title_pt <= 20 and 12 <= t.label_pt <= 14
    assert 10 <= t.tick_pt <= 12 and 10 <= t.legend_pt <= 12
    assert theme.PUBLICATION.dpi == 300 and theme.PUBLICATION.title_pt == t.title_pt  # readable, not just sharper


def test_theme_is_scoped_and_styles_are_applied():
    before = matplotlib.rcParams["axes.facecolor"], matplotlib.rcParams["font.family"]
    with theme.theme_context("teams"):
        assert matplotlib.rcParams["text.color"] == theme.DUALITAS["navy"]
        assert matplotlib.rcParams["axes.spines.top"] is False and matplotlib.rcParams["xtick.labelsize"] == 11
        assert theme.current_profile() is theme.TEAMS
    assert (matplotlib.rcParams["axes.facecolor"], matplotlib.rcParams["font.family"]) == before
    assert theme.current_profile() is theme.TEAMS


def test_safe_text_escapes_math_and_uuids():
    raw = "IC$_{50}$ 12a5f0c2-0f0a-4a43-9b2a-6a3b3c2d1e90 100%\x07"
    safe = theme.safe_text(raw)
    assert "12a5f0c2-0f0a" not in safe and "12a5f0c2" in safe and "\x07" not in safe
    fig, ax = plt.subplots()
    ax.set_title(safe)
    fig.canvas.draw()  # would raise a mathtext error if `$` were live
    plt.close(fig)


def test_readable_source_keeps_date_and_shortens():
    long = "20260302 CPI Lead Molecule Selection with very long descriptive suffix text.prism"
    short = theme.readable_source(long)
    assert len(short) <= 48 and short.startswith("20260302") and short.endswith("…")
    assert theme.readable_source("a_b.prism") == "a b"


def test_default_text_never_invents_and_follows_the_templates():
    assert theme.default_text("raw", readout="Ki67").title == "Ki67 across the concentration range"
    plain = theme.default_text("raw").title
    assert "None" not in plain and plain.startswith("Measurements")
    assert theme.default_text("params_jitter", parameter="IC50", category="molecule").title == \
        "Individual IC50 estimates by molecule"
    assert theme.default_text("skill_bar", parameter="IC50", category="molecule").title == \
        "IC50 by molecule: individual estimates and median"
    assert "not a confidence interval" in theme.default_text("aggregate_range").caption
    auc = theme.default_text("auc", lower=0.01, upper=10, units="nM", axis="log10 concentration", source="measured")
    assert auc.title == "Response AUC over 0.01–10 nM" and "measured data" in auc.caption


def test_presentation_overrides_and_validation():
    p = theme.Presentation.from_args({"title": "CD4 inhibition across donors", "legend": "below", "font_scale": 1.2,
                                      "unknown": 1})
    assert p.text(theme.FigureText("Default", None, "cap")) == theme.FigureText("CD4 inhibition across donors", None, "cap")
    with pytest.raises(ValueError):
        theme.Presentation.from_args({"profile": "poster"})
    with pytest.raises(ValueError):
        theme.Presentation.from_args({"font_scale": 3})


def test_apply_text_puts_title_subtitle_caption_in_the_image_and_layout_is_clean():
    with theme.theme_context("teams"):
        fig = _figure()
        theme.apply_text(fig, theme.FigureText("Individual IC50 estimates by molecule", "Ki67 · CD4",
                                               "Each point is one saved fit."))
        gids = {t.get_gid(): t.get_text() for t in fig.texts}
        assert gids["figure-title"].startswith("Individual IC50") and "Ki67" in gids["figure-subtitle"]
        assert "saved fit" in gids["figure-caption"]
        assert theme.validate_layout(fig) == []
        plt.close(fig)


@pytest.mark.parametrize("legend", ["right", "below"])
def test_legend_placement_has_reserved_space(legend):
    with theme.theme_context("teams"):
        fig = _figure(labels=[f"molecule {i}" for i in range(8)])
        theme.apply_text(fig, theme.FigureText("Title"), legend=legend)
        assert len(fig.legends) == 1 and theme.validate_layout(fig) == []
        box = fig.legends[0].get_window_extent(fig.canvas.get_renderer())
        axes_box = fig.axes[0].get_position().transformed(fig.transFigure)
        assert not box.overlaps(axes_box)
        plt.close(fig)


def test_long_title_wraps_and_stays_inside():
    with theme.theme_context("teams"):
        fig = _figure()
        theme.apply_text(fig, theme.FigureText("A very long informative title " * 6, "sub " * 40, "caption " * 40))
        assert theme.validate_layout(fig) == []
        plt.close(fig)


def test_validate_layout_flags_clipped_text_and_small_fonts():
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.set_title("This title is far too long to fit inside this tiny figure width at all", fontsize=14)
    ax.set_xlabel("x", fontsize=6)
    issues = theme.validate_layout(fig)
    assert any(i.startswith("clipped text") for i in issues) and any("below 10 pt" in i for i in issues)
    plt.close(fig)


def test_cmaps_are_continuous_not_the_categorical_palette():
    seq, div = theme.sequential_cmap(), theme.diverging_cmap()
    assert seq(0.0)[:3] == (1.0, 1.0, 1.0) and seq.N >= 256
    assert div(0.5)[:3] == pytest.approx((1.0, 1.0, 1.0), abs=0.01)
    assert len({tuple(seq(x / 10)) for x in range(11)}) == 11


def test_theme_context_restores_rcparams():
    before = dict(matplotlib.rcParams)
    with theme.theme_context("publication", 1.2):
        pass
    assert dict(matplotlib.rcParams) == before


def test_categorical_order():
    assert theme.CATEGORICAL == ("#51AEE2", "#F9B104", "#00023D", "#FFA60D", "#47A2D4", "#000000")


def test_teams_preview_within_card_limit(tmp_path):
    from PIL import Image
    from prism_extractor.plotting import export

    report = export.export_figure_set(lambda p: _figure(p), "fig", tmp_path, formats=("png",))
    preview = report.files["preview"]
    with Image.open(preview) as image:
        assert image.size == (1024, 704)
    assert preview.stat().st_size < 1_000_000


def test_series_style_validation():
    ok = theme.SeriesStyle("#51AEE2", "circle", True, 2.0)
    assert theme.Presentation.from_args({"series": {0: ok}}).series == {0: ok}
    for bad in (theme.SeriesStyle("blue", "circle"), theme.SeriesStyle("#51AEE2", "blob"),
                theme.SeriesStyle("#51AEE2", "circle", True, 9)):
        with pytest.raises(ValueError):
            theme.Presentation.from_args({"series": {0: bad}})


def _tagged_figure():
    fig, ax = plt.subplots(figsize=(8, 5.5))
    ax.plot([1, 2, 3], [1, 2, 3], "o-", label="A", gid="series:0")
    ax.scatter([1, 2, 3], [3, 2, 1], label="A", gid="series:0")
    ax.bar([1, 2], [1, 2], label="B", gid="series:1")
    return fig


def test_apply_series_styles_restyles_all_tagged_artists_and_legend():
    with theme.theme_context("teams"):
        fig = _tagged_figure()
        style = {0: theme.SeriesStyle("#F9B104", "square", False, 3.0)}
        theme.apply_text(fig, theme.FigureText("T"), series=style)
        line = fig.axes[0].lines[0]
        assert line.get_color() == "#F9B104" and line.get_marker() == "s" and line.get_linewidth() == 3.0
        assert line.get_markerfacecolor() == "white" and line.get_linestyle() == "-"
        scat = fig.axes[0].collections[0]
        assert matplotlib.colors.to_hex(scat.get_edgecolor()[0]).upper() == "#F9B104"
        info = {s["index"]: s for s in theme.extract_series(fig)}
        assert info[0]["color"] == "#F9B104" and info[0]["marker"] == "square" and info[0]["filled"] is False
        assert info[0]["kinds"] == ["line", "points"] and info[1]["kinds"] == ["bar"] and info[1]["label"] == "B"
        legend_line = fig.legends[0].get_lines()[0]
        assert legend_line.get_color() == "#F9B104"
        plt.close(fig)


def test_series_styles_change_no_data():
    from plot_snapshot import figure_data

    with theme.theme_context("teams"):
        fig = _tagged_figure()
        before = figure_data(fig)
        theme.apply_text(fig, theme.FigureText("T"), series={0: theme.SeriesStyle("#000000", "star", True, 4.0),
                                                              1: theme.SeriesStyle("#E69F00", "x")})
        assert figure_data(fig) == before
        plt.close(fig)


def _style(**kw):
    return theme.SeriesStyle(**{"color": "#F9B104", "marker": "square", **kw})


def test_errorbar_series_recoloured_caps_keep_marker():
    fig, ax = plt.subplots()
    ax.errorbar([1, 2, 3], [1, 2, 3], yerr=0.2, fmt="o-", capsize=3)
    for art in [*ax.lines, *ax.collections]:
        art.set_gid("series:0")
    cap_markers = [l.get_marker() for l in ax.lines if l.get_marker() in ("_", "|")]
    theme.apply_series_styles(fig, {0: _style(linewidth=3)})
    data, *rest = ax.lines
    assert data.get_color() == "#F9B104" and data.get_marker() == "s" and data.get_linewidth() == 3
    assert [l.get_marker() for l in rest if l.get_marker() in ("_", "|")] == cap_markers and cap_markers
    assert all(l.get_color() == "#F9B104" for l in rest)
    assert matplotlib.colors.to_hex(ax.collections[0].get_color()[0]).upper() == "#F9B104"
    info = theme.extract_series(fig)[0]
    assert "errorbar" in info["kinds"] and info["color"] == "#F9B104" and info["linewidth"] == 3
    plt.close(fig)


def test_band_recoloured():
    fig, ax = plt.subplots()
    ax.fill_between([1, 2, 3], [0, 1, 0], [1, 2, 1], gid="series:0")
    theme.apply_series_styles(fig, {0: _style()})
    assert matplotlib.colors.to_hex(ax.collections[0].get_facecolor()[0]).upper() == "#F9B104"
    assert theme.extract_series(fig)[0]["kinds"] == ["band"]
    plt.close(fig)


def test_multi_artist_series_extracts_one_hex_colour():
    fig, ax = plt.subplots()
    ax.scatter([1], [1], gid="series:0")
    ax.scatter([2], [2], gid="series:0")
    ax.bar([1], [1], gid="series:0")
    info = theme.extract_series(fig)
    assert len(info) == 1 and info[0]["color"].startswith("#") and len(info[0]["color"]) == 7
    plt.close(fig)


def test_markerless_curve_keeps_no_marker():
    fig, ax = plt.subplots()
    ax.plot([1, 2, 3], [1, 2, 3], "o", gid="series:0")
    ax.plot(range(200), range(200), gid="series:0")
    theme.apply_series_styles(fig, {0: _style()})
    points, curve = ax.lines
    assert points.get_marker() == "s" and curve.get_marker() == "None" and curve.get_color() == "#F9B104"
    plt.close(fig)


@pytest.mark.parametrize("bad", [
    {0: {"marker": "circle"}}, {0: {"color": "#51AEE2"}}, {"x": _style()}, {-1: _style()},
    {0: _style(filled="yes")}, {0: _style(color=5)}, {0: _style(color="#12")}, {0: _style(marker="blob")},
    {0: _style(linewidth=9)}, {0: _style(linewidth="2")}, {0: "circle"}, [1],
])
def test_series_from_args_rejects_bad_input_with_value_error(bad):
    with pytest.raises(ValueError):
        theme.Presentation.from_args({"series": bad})


# --- fix round 2: tick labels that overlap, and labels that wrap mid-word ---

def _tick_figure(labels, width=4.0, rotation=0):
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(width, 3))
    ax.bar(range(len(labels)), [1] * len(labels))
    ax.set_xticks(range(len(labels)), labels, rotation=rotation)
    return fig


def test_validate_layout_reports_overlapping_tick_labels():
    with theme.theme_context("teams"):
        crowded = _tick_figure(["a long category name"] * 6, width=3.0)
        assert any(i.startswith("overlapping tick labels") for i in theme.validate_layout(crowded))
        roomy = _tick_figure(["one", "two", "three"], width=8.0)
        assert not any("tick labels" in i for i in theme.validate_layout(roomy))
        empty = _tick_figure(["", "", ""], width=3.0)  # empty labels never overlap
        assert not any("tick labels" in i for i in theme.validate_layout(empty))


def test_wrap_words_breaks_at_spaces_and_punctuation_only():
    text = "CD45(10-mid)/IL2RB(13-lead) · JC 2518 CD8 Ki67"
    lines = theme.wrap_words(text, 20).split("\n")
    assert all(len(line) <= 20 for line in lines) and "".join(lines).replace(" ", "") == text.replace(" ", "")
    assert lines[0] == "CD45(10-mid)/"  # after the slash, not inside "IL2RB(13-lead)"
    assert not any(line.startswith(("ead)", "lead)")) for line in lines)
    assert theme.wrap_words("x" * 25, 10).split("\n") == ["x" * 10, "x" * 10, "x" * 5]  # a single long token is hard-split
