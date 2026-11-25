"""Every bot figure exports a Teams preview, a 300 dpi PNG, SVG, PDF, plotted data and provenance."""

import json

import matplotlib.pyplot as plt
import pandas as pd
import pytest
from PIL import Image

import intent
from prism_extractor.plotting import theme
from prism_extractor.plotting.export import valid_pdf, valid_png, valid_svg
from skills.prism_plotting import plotting as pl
from test_agent_output_claims import ai_agent  # noqa: F401
from test_fit_parameters import files  # noqa: F401
from test_hardening import bot  # noqa: F401
from test_library_bot_integration import _review, _upload
from test_prism_skills import _docs


# pandas FutureWarning raised inside the production errorbar code (_sns.py), not a plotted-value change
pytestmark = pytest.mark.filterwarnings("ignore:Downcasting object dtype:FutureWarning")


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


@pytest.fixture
def turn(bot, files):  # noqa: F811
    for path in files:
        current = _upload(bot, path)
    token = bot.turn_files.set(current)
    bot.tool_build_data_table([p.name for p in files])
    yield current
    bot.turn_files.reset(token)


def _analysis(files):  # noqa: F811
    return _docs(files)[files[0].name].list_analyses()[0]


def _calls(bot, files):  # noqa: F811
    name = files[0].name
    return {
        "plot_raw": lambda **kw: bot.tool_plot_raw(name, **kw),
        "plot_fitted": lambda **kw: bot.tool_plot_fitted(name, _analysis(files), **kw),
        "plot_summary": lambda **kw: bot.tool_plot_summary(name, _analysis(files), **kw),
        "plot_data_table": lambda **kw: bot.tool_plot_data_table(**kw),
        "plot_fit_parameters": lambda **kw: bot.tool_plot_fit_parameters(**kw),
        "plot_table": lambda **kw: bot.tool_plot_table(**kw),
        "render_table_image": lambda **kw: bot.tool_render_table_image(**kw),
    }


def _check_set(turn, count=None):
    assert turn.figure_meta, "no figure was recorded"
    if count is not None:
        assert len(turn.figure_meta) == count
    for preview, meta in turn.figure_meta.items():
        path = turn.output / preview
        assert valid_png(path)
        with Image.open(path) as image:
            assert max(image.size) <= 1024 and path.stat().st_size < 1_000_000
        links = meta["links"]
        assert set(links) == {"full", "svg", "pdf", "data", "provenance"}
        full = turn.output / links["full"]
        assert valid_png(full)
        with Image.open(full) as image:
            # a canvas grown for several panels is fitted into the 3000 x 2100 box, never past it
            assert image.size[0] <= 3000 and image.size[1] <= 2100
            assert image.size[0] >= 2940 or image.size[1] >= 2058
        assert valid_svg(turn.output / links["svg"]) and valid_pdf(turn.output / links["pdf"])
        data = pd.read_csv(turn.output / links["data"])
        assert not data.empty and {"axes", "artist", "x", "y"} <= set(data.columns)
        provenance = json.loads((turn.output / links["provenance"]).read_text(encoding="utf-8"))
        assert provenance["figure"] == preview and provenance["tool"]
        assert {"title", "subtitle", "caption"} <= set(meta)
        # separate full files are never queued as chat downloads
        queued = {p.name for p in [*turn.plots, *turn.exports]}
        assert not queued & set(links.values())


@pytest.mark.parametrize("tool", ["plot_raw", "plot_fitted", "plot_summary", "plot_data_table",
                                  "plot_fit_parameters", "plot_table", "render_table_image"])
def test_every_figure_tool_writes_full_set(bot, turn, files, tool):  # noqa: F811
    intent_token = intent.TURN_INTENT.set("table_image")
    try:
        text = _calls(bot, files)[tool]()
    finally:
        intent.TURN_INTENT.reset(intent_token)
    assert "failed" not in text.lower().split("figure status:")[-1][:12], text
    _check_set(turn)


def test_review_figures_write_full_set(bot, files):  # noqa: F811
    current = _upload(bot, files[0])
    revision, _ = _review(bot, current, [files[0].name])
    token = bot.turn_files.set(current)
    try:
        bot.TOOL_REGISTRY["render_prism_review"](revision, "raw")
    finally:
        bot.turn_files.reset(token)
    _check_set(current)


def test_presentation_only_changes_no_data(bot, turn, files):  # noqa: F811
    calls = _calls(bot, files)
    for tool in ("plot_raw", "plot_data_table"):
        seen = set(turn.figure_meta)
        calls[tool]()
        plain = [meta for name, meta in turn.figure_meta.items() if name not in seen]
        seen = set(turn.figure_meta)
        calls[tool](title="A custom title", legend="below", font_scale=1.2, subtitle="s", caption="c")
        styled = [meta for name, meta in turn.figure_meta.items() if name not in seen]
        assert plain and len(plain) == len(styled)
        for before, after in zip(plain, styled):
            assert before["title"] != after["title"] == "A custom title"
            assert ((turn.output / before["links"]["data"]).read_bytes()
                    == (turn.output / after["links"]["data"]).read_bytes())
        turn.plots.clear()


def test_bad_presentation_rejected(bot, turn, files):  # noqa: F811
    before = sorted(p.name for p in turn.output.glob("*")) if turn.output.exists() else []
    for tool, call in _calls(bot, files).items():
        if tool == "render_table_image":
            continue
        text = call(font_scale=3)
        assert "font scale is between 0.8 and 1.6" in text, (tool, text)
    assert not turn.figure_meta and not turn.plots
    after = sorted(p.name for p in turn.output.glob("*")) if turn.output.exists() else []
    assert before == after


def test_presentation_keys_are_per_tool(bot, turn, files):  # noqa: F811
    assert bot.CUSTOMIZE_FIELDS["render_prism_review"] == ()
    assert set(bot.CUSTOMIZE_FIELDS["render_table_image"]) == {"title", "subtitle", "font_scale"}
    assert "xscale" not in bot.CUSTOMIZE_FIELDS["plot_summary"] and "xlabel" in bot.CUSTOMIZE_FIELDS["plot_summary"]
    assert "yscale" not in bot.CUSTOMIZE_FIELDS["plot_data_table"]
    assert set(bot.CUSTOMIZE_FIELDS["plot_raw"]) == set(bot.PRESENTATION_KEYS)
    assert "series" in bot.PRESENTATION_KEYS


def test_dropped_preview_keeps_its_own_full_figure(bot, turn, files, tmp_path):  # noqa: F811
    """R15: the exported full set belongs to the preview it sits next to, through every filter and truncation."""
    def _fig(profile, index):
        fig = plt.figure(figsize=profile.figsize)
        fig.add_subplot().plot([0, 1], [0, 10 * index])
        return fig

    builds = [lambda profile, i=i: _fig(profile, i) for i in (1, 2, 3)]
    out = turn.output
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, build in enumerate(builds, 1):
        fig = build(theme.TEAMS)
        path = out / f"fig_{i}.png"
        fig.savefig(path)
        plt.close(fig)
        paths.append(path)
    paths[0].write_bytes(b"corrupt")  # fails validation: dropped
    turn.plots[:] = [out / f"old{i}.png" for i in range(bot.MAX_FIGURES - 1)]  # one slot left: truncation
    result = pl.RenderResult("ok", png_paths=paths, builds=builds, raw_points=1, curves=0)
    bot._queue_figures(result, "plot_data_table")
    assert list(turn.figure_meta) == ["fig_2.png"]  # fig_1 invalid, fig_3 truncated
    data = pd.read_csv(out / turn.figure_meta["fig_2.png"]["links"]["data"])
    assert data["y"].max() == 20  # build 2, not build 1 or 3


def test_schemas_offer_exactly_the_customizable_fields(bot, ai_agent):  # noqa: F811
    properties = {t["function"]["name"]: set(t["function"]["parameters"]["properties"]) for t in ai_agent.TOOLS}
    for tool, fields in bot.CUSTOMIZE_FIELDS.items():
        own = {"xscale", "yscale"}  # the tools' own arguments keep their schemas
        assert set(fields) - own <= properties[tool], tool
    assert not properties["render_prism_review"] & set(bot.PRESENTATION_KEYS)
    assert "title" not in properties["list_files"]


# ---- fix round 1 -------------------------------------------------------------------------------------------


def test_csv_keeps_negative_numbers_and_still_neutralises_formulas(bot, tmp_path):  # noqa: F811
    cells = ["-0.52", "-1.5", "1e-5", "nan", "=SUM(A1)", "@x", "+cmd", "-cmd"]
    path = tmp_path / "d.csv"
    bot._write_figure_csv(pd.DataFrame({"text": cells, "x": range(len(cells))}), path)
    back = pd.read_csv(path, dtype=str, keep_default_na=False)["text"].tolist()
    assert back[:4] == cells[:4]
    assert back[4:] == ["'=SUM(A1)", "'@x", "'+cmd", "'-cmd"]


def test_data_csv_carries_full_float_precision():
    from prism_extractor.plotting.export import plotted_data_frame

    value = 0.1234567890123456
    fig = plt.figure()
    fig.add_subplot().plot([1.0, 2.0], [value, 2 * value])
    frame = plotted_data_frame(fig)
    assert frame["y"].tolist() == [value, 2 * value]
    assert pd.read_csv(pd.io.common.StringIO(frame.to_csv(index=False)))["y"].tolist() == [value, 2 * value]


def test_failed_extra_roles_keep_the_preview_and_are_listed(bot, turn, files, monkeypatch):  # noqa: F811
    from prism_extractor.plotting import export

    real = export._write

    def no_svg(fig, path, fmt, dpi):
        if fmt == "svg":
            raise OSError("disk")
        return real(fig, path, fmt, dpi)

    def no_csv(frame, path):
        raise OSError("disk")

    monkeypatch.setattr(export, "_write", no_svg)
    monkeypatch.setattr(bot, "_write_figure_csv", no_csv)
    _calls(bot, files)["plot_raw"]()
    assert turn.plots and turn.figure_meta
    for preview, meta in turn.figure_meta.items():
        assert valid_png(turn.output / preview)
        assert set(meta["missing"]) == {"svg", "data"}
        assert set(meta["links"]) == {"full", "pdf", "provenance"}
        details = json.loads((turn.output / meta["links"]["provenance"]).read_text(encoding="utf-8"))
        assert set(details["missing"]) == {"svg", "data"}


def test_provenance_names_sources_args_and_versions(bot, turn, files):  # noqa: F811
    import hashlib

    _calls(bot, files)["plot_raw"](title="T")
    meta = next(iter(turn.figure_meta.values()))
    text = (turn.output / meta["links"]["provenance"]).read_text(encoding="utf-8")
    details = json.loads(text)
    assert {"tool", "args", "presentation", "revision", "theme", "app_version", "exported", "sources"} <= set(details)
    expected = hashlib.sha256((turn.uploads / files[0].name).read_bytes()).hexdigest()
    assert details["sources"] == [{"name": files[0].name, "sha256": expected}]
    assert details["args"]["filename"] == files[0].name and details["presentation"]["title"] == "T"
    assert "url" not in text.lower() and "token" not in text.lower()
    bot.tool_build_data_table([p.name for p in files])
    bot.tool_plot_data_table()
    table_meta = list(turn.figure_meta.values())[-1]
    table_details = json.loads((turn.output / table_meta["links"]["provenance"]).read_text(encoding="utf-8"))
    assert {s["name"] for s in table_details["sources"]} == {p.name for p in files} and table_details["revision"]


def test_library_figure_builds_render_the_real_publication_profile(bot):
    """The full PNG/SVG/PDF of a library figure come from build(publication): 10 in wide, not the teams canvas."""
    from prism_extractor.plotting.plotter import PrismPlotter
    from test_library_plots import _document

    document = _document(40)

    def render(presentation):
        return PrismPlotter().plot_raw(document, presentation=presentation)

    first = render(theme.Presentation())
    (build,) = bot._figure_builds(render, theme.Presentation(), first)
    teams, publication = build(theme.TEAMS), build(theme.PUBLICATION)
    assert teams.get_size_inches()[0] == pytest.approx(8.0, abs=0.05)
    assert publication.get_size_inches()[0] == pytest.approx(10.0, abs=0.05)
    plt.close("all")
