"""The figure card: layout, signed links, one card per figure and no repeated download card."""

import asyncio
import json
import time

import matplotlib.pyplot as plt
import pytest

import figure_cards
import figure_store
from config import DefaultConfig
from prism_extractor.plotting import theme
from test_figure_exports import _calls, turn  # noqa: F401
from test_figure_store import _revision  # noqa: F401
from test_fit_parameters import files  # noqa: F401
from test_hardening import bot  # noqa: F401
from test_library_bot_integration import _authorized, _context

pytestmark = pytest.mark.filterwarnings("ignore:Downcasting object dtype:FutureWarning")


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


def _series(count=3, kinds=("points", "line")):
    return [{"index": i, "label": f"Molecule {i} alpha", "color": theme.CATEGORICAL[i % 6], "marker": "circle",
             "filled": True, "linewidth": 2.0 if "line" in kinds else None, "kinds": list(kinds)}
            for i in range(count)]


def synthetic(tmp_path, monkeypatch, *, series=None, tool="plot_raw", roles=("full", "svg", "pdf", "data", "provenance"),
              sources=True, revision=0):
    """A record whose files exist under a temporary artifact root; no figure is drawn."""
    monkeypatch.setattr(DefaultConfig, "ARTIFACT_ROOT", tmp_path / "artifacts", raising=False)
    monkeypatch.setattr(DefaultConfig, "UPLOAD_ROOT", tmp_path / "uploads", raising=False)
    monkeypatch.setattr(DefaultConfig, "ASSET_SIGNING_KEY", b"test-key", raising=False)
    folder = "a" * 32
    names = {"preview": "fig.png", **{r: f"fig_{r}.dat" for r in roles}}
    (DefaultConfig.ARTIFACT_ROOT / folder).mkdir(parents=True, exist_ok=True)
    for name in names.values():
        (DefaultConfig.ARTIFACT_ROOT / folder / name).write_bytes(b"x")
    rev = figure_store.Revision(folder, names, {}, {}, time.time(), series if series is not None else _series(),
                                {"title": "Raw data", "subtitle": "CD4 Ki67"})
    call = figure_store.RecordedCall(tool, {"filename": "f.prism", "xscale": "linear", "yscale": "log"})
    record = figure_store.create("owner-1", call, 0, rev)
    if sources:
        record.sources = [{"name": "f.prism", "path": "f.prism", "sha256": "0" * 64}]
    for _ in range(revision):
        figure_store.add_revision(record, rev)
    return record


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def test_card_layout(tmp_path, monkeypatch):
    card = figure_cards.figure_card(synthetic(tmp_path, monkeypatch, revision=2))
    assert card["version"] == "1.5" and card["msteams"] == {"width": "Full"}
    image = next(b for b in card["body"] if b["type"] == "Image")
    assert image["size"] == "Stretch" and image["msTeams"] == {"allowExpand": True}
    assert image["altText"] == "Raw data. CD4 Ki67" and "/plots/" in image["url"]
    titles = [a["title"] for a in card["actions"]]
    assert titles[:2] == ["Save PNG", "Save SVG"] and "Customize" in titles
    assert titles[-2:] == ["Reset", "Refresh downloads"]
    by_title = {a["title"]: a for a in card["actions"]}
    for title in ("PDF", "Plot data (CSV)", "Provenance (JSON)"):
        assert by_title[title]["mode"] == "secondary" and by_title[title]["type"] == "Action.OpenUrl"
    for title in ("Save PNG", "Save SVG"):
        assert "mode" not in by_title[title] and "/exports/" in by_title[title]["url"]
        assert _authorized(by_title[title]["url"]).is_file()
    assert card["body"][-1]["text"].startswith("Revision 3 · download links valid until ")
    assert card["body"][-1]["text"].endswith(" UTC")
    # data carries verb, figure id and revision, plus inputs: never an identity
    for node in _walk(card):
        if node.get("type") in ("Action.Execute", "Action.Submit"):
            data = node["data"]
            assert set(data) == {"verb", "figure_id", "revision"}
            assert not {"owner", "user", "from", "identity", "tenant", "sender", "aadObjectId"} & set(data)
            if node["type"] == "Action.Execute":
                assert node["fallback"] == {"type": "Action.Submit", "title": node["title"], "data": data}
    assert len(json.dumps(card)) < 100_000


def test_reset_only_after_a_first_revision(tmp_path, monkeypatch):
    titles = [a["title"] for a in figure_cards.figure_card(synthetic(tmp_path, monkeypatch))["actions"]]
    assert "Reset" not in titles and "Refresh downloads" in titles


def test_busy_card_keeps_downloads_and_refresh(tmp_path, monkeypatch):
    card = figure_cards.figure_card(synthetic(tmp_path, monkeypatch, revision=1), busy=True, notice="Already updating")
    assert [a["title"] for a in card["actions"]] == ["Save PNG", "Save SVG", "Refresh downloads"]
    assert any(b.get("text") == "Updating figure…" for b in card["body"])
    assert not {"Customize", "Reset"} & {a["title"] for a in card["actions"]}


def test_missing_download_is_left_out(tmp_path, monkeypatch):
    card = figure_cards.figure_card(synthetic(tmp_path, monkeypatch, roles=("full", "data")))
    assert [a["title"] for a in card["actions"]][:3] == ["Save PNG", "Plot data (CSV)", "Customize"]


def test_flag_off_downloads_only(tmp_path, monkeypatch):
    record = synthetic(tmp_path, monkeypatch, revision=1)
    monkeypatch.setattr(DefaultConfig, "ENABLE_FIGURE_CARD_ACTIONS", False, raising=False)
    card = figure_cards.figure_card(record)
    assert card["actions"] and {a["type"] for a in card["actions"]} == {"Action.OpenUrl"}


def test_no_tool_or_no_sources_offers_downloads_and_refresh_only(tmp_path, monkeypatch):
    for kwargs in ({"sources": False}, {"tool": "render_prism_review"}):
        titles = [a["title"] for a in figure_cards.figure_card(synthetic(tmp_path, monkeypatch, **kwargs))["actions"]]
        assert "Customize" not in titles and "Reset" not in titles and titles[-1] == "Refresh downloads"
    record = synthetic(tmp_path, monkeypatch)
    record.tool = None
    assert "Customize" not in [a["title"] for a in figure_cards.figure_card(record)["actions"]]


def _inputs(card, name="Customize"):
    sub = next(a["card"] for a in card["actions"] if a["title"] == name)
    return sub, [n for n in _walk(sub) if str(n.get("type", "")).startswith("Input.")]


def test_series_rows_from_record(tmp_path, monkeypatch):
    series = _series(14)
    series[1].update(kinds=["bar"], marker=None, linewidth=None, color="#123456")
    series[2].update(kinds=["points"], linewidth=None, filled=False)
    card = figure_cards.figure_card(synthetic(tmp_path, monkeypatch, series=series))
    sub, inputs = _inputs(card)
    ids = [i["id"] for i in inputs]
    rows = {int(i.split("_")[1]) for i in ids if i.startswith("series_")}
    assert rows == set(range(12))  # capped at 12 rows
    assert any(n.get("text") == figure_cards.SERIES_NOTICE for n in _walk(sub))
    assert not any("Molecule" in i or "alpha" in i for i in ids)  # ids never contain label text
    by_id = {i["id"]: i for i in inputs}
    assert "series_1_marker" not in by_id and "series_1_linewidth" not in by_id and "series_1_color" in by_id
    assert "series_2_linewidth" not in by_id and by_id["series_2_filled"]["value"] == "false"
    assert "series_0_linewidth" in by_id and by_id["series_0_linewidth"]["value"] == 2.0
    assert by_id["series_0_color"]["value"] == theme.CATEGORICAL[0]  # defaults are the current style
    assert by_id["series_1_color"]["value"] == "#123456" and by_id["series_0_marker"]["value"] == "circle"
    toggles = [n for n in _walk(sub) if n.get("type") == "Action.ToggleVisibility"]
    assert toggles and toggles[0]["targetElements"] == ["series_styles"]
    assert [a["title"] for a in sub["actions"]] == ["Apply"]  # Apply sits in the same card as every input
    short = figure_cards.figure_card(synthetic(tmp_path, monkeypatch, series=_series(3)))
    assert not any(n.get("text") == figure_cards.SERIES_NOTICE for n in _walk(short))


def test_axis_titles_on_every_chart_tool(bot, tmp_path, monkeypatch):  # noqa: F811
    import inspect

    chart_tools = [t for t, f in theme.CUSTOMIZE_FIELDS.items() if t not in ("render_table_image", "render_prism_review")]
    assert len(chart_tools) == 6
    for tool in chart_tools:
        assert {"xlabel", "ylabel"} <= set(theme.CUSTOMIZE_FIELDS[tool]), tool
        assert {"xlabel", "ylabel"} <= set(inspect.signature(bot.TOOL_REGISTRY[tool]).parameters), tool
        _, inputs = _inputs(figure_cards.figure_card(synthetic(tmp_path, monkeypatch, tool=tool)))
        assert {"xlabel", "ylabel"} <= {i["id"] for i in inputs}, tool
    _, inputs = _inputs(figure_cards.figure_card(synthetic(tmp_path, monkeypatch, tool="render_table_image")))
    assert {i["id"] for i in inputs} >= {"title", "subtitle", "font_scale"} and "xlabel" not in {i["id"] for i in inputs}


def _deliver(bot, current, send=None):  # noqa: F811
    sent = []

    async def keep(message):
        sent.append(message)
        if send:
            await send(message)

    ctx, replies = _context("A", "", send=keep)
    token = bot.turn_files.set(current)
    try:
        asyncio.run(bot._send_plot_inline_images(ctx))
        asyncio.run(bot._send_file_consent_cards(ctx))
    finally:
        bot.turn_files.reset(token)
    return replies, ctx


def _contents(replies):
    return [m.attachments[0].content for m in replies if not isinstance(m, str) and getattr(m, "attachments", None)]


def test_one_card_per_figure_and_no_download_card(bot, turn, files):  # noqa: F811
    bot.tool_plot_data_table()
    replies, _ = _deliver(bot, turn)
    cards = _contents(replies)
    figures = [c for c in cards if c["version"] == "1.5"]
    assert len(figures) == len(turn.figure_meta) == 2  # one card per figure
    download = [c for c in cards if "ready to download" in json.dumps(c)]
    assert len(download) == 1 and "prism_data_table.csv" in json.dumps(download[0])  # a table file, not a figure file
    for preview, meta in turn.figure_meta.items():
        record = figure_store.load(meta["figure_id"])
        assert record.message["activity_id"] in {str(n) for n in range(1, 10)}  # the receipt id is kept
        assert "conversation" in record.message and "token" not in json.dumps(record.message).lower()
        assert set(meta["links"].values()) | {preview} <= turn.card_linked
        assert not any(name in json.dumps(download[0]) for name in [preview, *meta["links"].values()])


def test_download_card_skips_card_linked(bot, turn, files):  # noqa: F811
    bot.tool_plot_data_table()
    csv = turn.output / "stats.csv"
    csv.write_text("a,b\n1,2\n")
    turn.exports.append(csv)
    replies, _ = _deliver(bot, turn)
    download = next(c for c in _contents(replies) if "ready to download" in json.dumps(c))
    text = json.dumps(download)
    assert "stats.csv" in text and not any(s in text for s in (".svg", ".pdf", "_full.png", "_provenance"))
    assert text.count("ready to download") == 1 and "2 files ready" in text


def test_failed_figure_card_falls_back_to_the_download_card(bot, turn, files):  # noqa: F811
    bot.tool_plot_data_table()

    async def refuse_figures(message):
        if "ready to download" not in json.dumps(message.attachments[0].content, default=str):
            raise RuntimeError("connector down")

    replies, _ = _deliver(bot, turn, send=refuse_figures)
    text = json.dumps(next(c for c in _contents(replies) if "ready to download" in json.dumps(c)))
    assert "_full.png" in text and ".svg" in text and turn.figures.failed == 2
    assert not turn.card_linked


def test_every_figure_card_starts_with_png_and_svg(bot, turn, files):  # noqa: F811
    for tool in ("plot_raw", "plot_data_table", "plot_fit_parameters"):
        turn.plots.clear()
        _calls(bot, files)[tool]()
        record = figure_store.load(list(turn.figure_meta.values())[-1]["figure_id"])
        titles = [a["title"] for a in figure_cards.figure_card(record)["actions"]]
        assert titles[:2] == ["Save PNG", "Save SVG"], tool


def test_card_links_are_signed_and_expire_together(bot, turn, files):  # noqa: F811
    bot.tool_plot_data_table()
    record = figure_store.load(next(iter(turn.figure_meta.values()))["figure_id"])
    card = figure_cards.figure_card(record)
    image = next(b for b in card["body"] if b["type"] == "Image")
    assert _authorized(image["url"]) == turn.output / record.revisions[0].files["preview"]
    for action in card["actions"]:
        if action["type"] == "Action.OpenUrl":
            assert _authorized(action["url"]).is_file()
    assert DefaultConfig.ASSET_TTL_SECONDS == 900


def test_card_build_failure_falls_back_to_plain_card_and_downloads(bot, turn, files, monkeypatch):  # noqa: F811
    bot.tool_plot_data_table()
    monkeypatch.setattr(figure_cards, "figure_card", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    replies, _ = _deliver(bot, turn)
    cards = _contents(replies)
    plain = [c for c in cards if c["version"] == "1.4" and any(b["type"] == "Image" for b in c["body"])]
    assert len(plain) == len(turn.figure_meta) == 2 and turn.figures.delivered == 2 and turn.figures.failed == 0
    download = json.dumps(next(c for c in cards if "ready to download" in json.dumps(c)))
    assert "_full.png" in download and ".svg" in download  # the whole set stays reachable
