import asyncio
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import pandas as pd
import pytest

from bot_storage import authorized_asset
from prism_extractor import PrismDoc, PrismParser
from prism_extractor.cli import build_parser
from test_hardening import bot


def _archive(path, sheets):
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", json.dumps({
            "sheets": {"data": [sheet[0] for sheet in sheets]},
            "sheetAttributesMap": {sid: {"title": title} for sid, title, _, _ in sheets},
        }))
        for sid, _, axes, csv in sheets:
            sheet = json.dumps({
                "table": {"uid": sid, "dataSets": ["signal"], **axes},
            }) if axes is not None else "{malformed"
            archive.writestr(f"data/sheets/{sid}/sheet.json", sheet)
            if csv is not None:
                archive.writestr(f"data/tables/{sid}/data.csv", csv)
        archive.writestr("data/sets/signal.json", '{"title":"Signal"}')
        archive.writestr("analyses/fit/parameters.json", '{"analysisClass":"NONLINEAR_REGRESSION"}')
        archive.writestr("analyses/fit/sheet.json", '{"inputDataSets":[{"uid":"signal"}]}')
        archive.writestr("analyses/fit/results.json", json.dumps({
            "content": {"models": {"fit": {"id": {"col": {"title": "Signal", "uid": "signal"}}, "value": {}}}},
        }))
    return path


@pytest.fixture
def turn(bot):
    current = bot.TurnFiles("owner")
    token = bot.turn_files.set(current)
    try:
        yield current
    finally:
        bot.turn_files.reset(token)


def test_file_merge_matches_upstream_long_export(bot, turn, tmp_path):
    axes = {"xDataSet": "dose"}
    a = _archive(bot.PRISM_FILES_DIR / "a.prism", [("dose_a", "Dose", axes, "1,3\n2,5\n")])
    b = _archive(bot.PRISM_FILES_DIR / "b.prism", [("dose_b", "Dose", axes, "1,7\n3,9\n")])

    response = bot.tool_merge_files(f"{a.name}, {b.name}")
    assert len(turn.exports) == 1
    assert "**Tables:** 2" in response
    assert "**Analyses:** 2" in response
    assert "**Datasets:** 2" in response
    combined = pd.read_csv(turn.exports[0])
    assert combined[["prism_source", "table_source", "x", "y"]].values.tolist() == [
        ["a.prism", "a/Dose", 1, 3],
        ["a.prism", "a/Dose", 2, 5],
        ["b.prism", "b/Dose", 1, 7],
        ["b.prism", "b/Dose", 3, 9],
    ]
    args = build_parser().parse_args([
        "merge", str(a), str(b), "--labels", "a", "b", "--export-long", str(tmp_path / "cli.csv"),
    ])
    args.func(args)
    assert turn.exports[0].read_bytes() == (tmp_path / "cli.csv").read_bytes()
    merged = PrismDoc.concat([PrismParser(str(p)).parse() for p in (a, b)], labels=["a", "b"])
    assert list(merged.analyses) == ["a/fit", "b/fit"]
    assert list(merged.raw_datasets) == ["a/signal", "b/signal"]

    turn.exports.clear()
    bot.tool_merge_files(f"{a.name}, {b.name}", export_long=False)
    assert not turn.exports
    reply = bot._run_slash_command(f"/merge {a.name}, {b.name} --per-table --analyses")
    assert len(turn.exports) == 4  # two tables, the combined CSV and the analysis (fit) summaries
    summaries = pd.read_csv(next(path for path in turn.exports if "analyses" in path.name))
    assert len(summaries) >= 2 and "merged_analyses" in reply
    assert sorted(pd.read_csv(path)["y"].tolist() for path in turn.exports if "Dose" in path.name) == [[3, 5], [7, 9]]


def test_selected_table_merge_same_file_and_cross_file(bot, turn, monkeypatch):
    mixed_axes = {"rowTitlesDataSet": "label", "xDataSet": "dose"}
    a = _archive(bot.PRISM_FILES_DIR / "a.prism", [
        ("xy", "Dose", mixed_axes, "day one,1,3,4\n"),
        ("group", "Categories", {"rowTitlesDataSet": "label"}, "Control,5\n"),
        ("omit", "Unselected", {}, "100\n"),
    ])
    b = _archive(bot.PRISM_FILES_DIR / "b.prism", [("xy", "Dose", mixed_axes, "day two,1,7,8\n")])
    parse = PrismParser.parse
    called = []

    def observe(parser):
        called.append(parser.prism_file.name)
        return parse(parser)

    monkeypatch.setattr(PrismParser, "parse", observe)
    bot._run_slash_command(f"/merge-tables {a.name} | Categories | {a.name} | xy")
    assert len(turn.exports) == 1
    assert called == ["a.prism"]
    combined = pd.read_csv(turn.exports[0], keep_default_na=False)
    assert combined["table_source"].tolist() == ["a/Categories", "a/Dose", "a/Dose"]
    assert combined["y"].tolist() == [5, 3, 4]
    assert combined["group"].tolist() == ["Control", "", ""]
    assert combined["x"].tolist() == ["", "1.0", "1.0"]
    assert combined["row_title"].tolist() == ["Control", "day one", "day one"]
    assert "XData" not in combined
    assert combined["Replicate"].tolist() == ["", "Rep_1", "Rep_2"]

    turn.exports.clear()
    called.clear()
    result = bot.tool_merge_tables([
        {"filename": b.name, "table": "Dose"},
        {"filename": a.name, "table": "group"},
        {"filename": b.name, "table": "xy-missing"},
    ])
    assert "Table not found" in result
    assert not turn.exports
    called.clear()
    bot.tool_merge_tables([
        {"filename": b.name, "table": "Dose"},
        {"filename": a.name, "table": "group"},
        {"filename": a.name, "table": "Dose"},
    ])
    assert called == ["b.prism", "a.prism"]
    assert len(turn.exports) == 1
    combined = pd.read_csv(turn.exports[0])
    assert combined["prism_source"].tolist() == ["b.prism", "b.prism", "a.prism", "a.prism", "a.prism"]
    assert combined["y"].tolist() == [7, 8, 5, 3, 4]


def test_table_merge_rejects_unresolved_selections_without_artifacts(bot, turn):
    a = _archive(bot.PRISM_FILES_DIR / "a.prism", [
        ("first", "Duplicate", {}, "3\n"),
        ("second", "Duplicate", {}, "4\n"),
        ("third", "Unique", {}, "5\n"),
        ("empty", "Empty", {"xDataSet": "dose"}, "1,\n"),
        ("headerless", "Headerless", {"xDataSet": "dose", "rowTitlesDataSet": "label"}, ""),
    ])
    _archive(bot.PRISM_FILES_DIR / "empty.prism", [("empty", "Empty", {"xDataSet": "dose"}, "1,\n")])
    _archive(bot.PRISM_FILES_DIR / "empty2.prism", [("empty", "Empty", {"xDataSet": "dose"}, "2,\n")])
    (bot.PRISM_FILES_DIR / "broken.prism").write_bytes(b"invalid archive")
    another_owner = bot.TurnFiles("other")
    another_owner.uploads.mkdir(parents=True)
    _archive(another_owner.uploads / "private.prism", [("first", "Unique", {}, "1\n")])

    for filename, table, expected in [
        (a.name, "third", "already selected"),
        (a.name, "Duplicate", "Which table"),
        (a.name, "Missing", "Table not found"),
        ("private.prism", "first", "File not found"),
        ("../a.prism", "first", "File not found"),
        ("broken.prism", "first", "Could not parse"),
        (a.name, "Empty", "no mergeable rows"),
        (a.name, "Headerless", "no mergeable rows"),
    ]:
        response = bot.tool_merge_tables([
            {"filename": a.name, "table": "Unique"},
            {"filename": filename, "table": table},
        ])
        assert expected in response
        if table == "Duplicate":
            assert "first" in response and "second" in response
        assert not turn.exports
        assert not turn.output.exists()

    for selections in (
        [{"filename": a.name, "table": "third"}],
        [{"filename": a.name, "table": "third"}, {"filename": a.name}],
        [{"filename": a.name, "table": "third"}, {"filename": a.name, "table": 123}],
        [{"filename": a.name, "table": "third"}, {"filename": a.name, "table": "first", "extra": "one"}],
    ):
        assert "selections" in bot.tool_merge_tables(selections)
        assert not turn.exports
    assert "no mergeable rows" in bot.tool_merge_files("empty.prism, empty2.prism").lower()
    assert not turn.exports
    assert not turn.output.exists()
    bot.tool_merge_tables([
        {"filename": a.name, "table": "first"},
        {"filename": a.name, "table": "second"},
    ])
    csv = pd.read_csv(turn.exports[0])
    assert csv["sheet_id"].tolist() == ["first", "second"]
    assert csv["table_source"].nunique() == 2


def test_file_merge_keeps_colliding_normalized_labels(bot, turn):
    filenames = ["a!.prism", "a.prism", "a-2.prism"]
    for filename, value in zip(filenames, [1, 2, 3]):
        _archive(bot.PRISM_FILES_DIR / filename, [("dose", "Dose", {}, f"{value}\n")])
    bot.tool_merge_files(", ".join(filenames))
    combined = pd.read_csv(turn.exports[0])
    assert combined["prism_source"].tolist() == filenames
    assert combined["y"].tolist() == [1, 2, 3]
    assert combined["table_source"].nunique() == 3


@pytest.fixture(params=[(None, "12\n"), ({}, None)], ids=["bad-sheet-json", "missing-csv"])
def partially_readable_archives(bot, request):
    axes, csv = request.param
    a = _archive(bot.PRISM_FILES_DIR / "a.prism", [
        ("usable", "Dose", {}, "1\n"),
        ("unreadable", "Dose", axes, csv),
    ])
    b = _archive(bot.PRISM_FILES_DIR / "b.prism", [("other", "Other", {}, "2\n")])
    return a, b


def test_file_merge_rejects_unreadable_declared_sheets(bot, turn, partially_readable_archives):
    a, b = partially_readable_archives
    assert list(PrismParser(str(a)).parse().tables) == ["Dose"]
    result = bot.tool_merge_files(f"{a.name}, {b.name}")
    assert "could not read" in result.lower()
    assert "a.prism" in result and "unreadable" in result
    assert not turn.exports
    assert not turn.output.exists()


def test_table_merge_accounts_for_unreadable_duplicate_titles(bot, turn, partially_readable_archives):
    a, b = partially_readable_archives
    for reference, expected in (("Dose", "Which table"), ("unreadable", "Could not read")):
        result = bot.tool_merge_tables([
            {"filename": a.name, "table": reference},
            {"filename": b.name, "table": "Other"},
        ])
        assert expected in result
        assert "a.prism" in result and "unreadable" in result
        if reference == "Dose":
            assert "usable" in result
        assert not turn.exports
        assert not turn.output.exists()

    bot.tool_merge_tables([
        {"filename": b.name, "table": "Other"},
        {"filename": a.name, "table": "usable"},
    ])
    combined = pd.read_csv(turn.exports[0])
    assert combined["sheet_id"].tolist() == ["other", "usable"]


@pytest.mark.parametrize(("axes", "csv"), [
    ({"xDataSet": "dose"}, "11\n21\n"),
    ({"xDataSet": "dose", "rowTitlesDataSet": "labels"}, "11\n21\n"),
    ({"xDataSet": "dose", "rowTitlesDataSet": "labels"}, "day one,11\nday two,21\n"),
], ids=["x-only", "missing-x-and-y", "row-titles-and-x"])
def test_merge_does_not_export_axes_as_y(bot, turn, axes, csv):
    a = _archive(bot.PRISM_FILES_DIR / "a.prism", [("incomplete", "Incomplete", axes, csv)])
    b = _archive(bot.PRISM_FILES_DIR / "b.prism", [("dose", "Dose", {"xDataSet": "dose"}, "11,9\n")])

    result = bot.tool_merge_tables([
        {"filename": a.name, "table": "Incomplete"},
        {"filename": b.name, "table": "Dose"},
    ])
    assert "no mergeable rows" in result
    assert not turn.exports
    assert not turn.output.exists()

    bot.tool_merge_files("a.prism, b.prism")
    assert len(turn.exports) == 1
    combined = pd.read_csv(turn.exports[0])
    assert combined[["prism_source", "x", "y"]].values.tolist() == [["b.prism", 11, 9]]


def test_merge_staging_rolls_back_on_companion_write_failure(bot, turn, monkeypatch):
    for filename in ("a.prism", "b.prism"):
        _archive(bot.PRISM_FILES_DIR / filename, [("table", "Dose", {}, "1\n")])
    to_csv = pd.DataFrame.to_csv

    def fail_second(frame, path, *args, **kwargs):
        if path.name == "merged_a_Dose.csv":
            path.write_text("partial")
            raise OSError("synthetic write failure")
        return to_csv(frame, path, *args, **kwargs)

    monkeypatch.setattr(pd.DataFrame, "to_csv", fail_second)
    result = bot.tool_merge_files("a.prism, b.prism", export_tables=True)
    assert "Could not write" in result
    assert not turn.exports
    assert not list(turn.output.glob("*.csv"))


def test_default_merge_sends_one_signed_download(bot):
    from microsoft_agents.activity import Activity

    for filename in ("a.prism", "b.prism"):
        _archive(bot.PRISM_FILES_DIR / filename, [("table", "Dose", {}, "1\n")])
    activity = Activity.model_validate({
        "type": "message", "text": "/merge a.prism, b.prism",
        "serviceUrl": "http://127.0.0.1",
        "channelId": "msteams", "conversation": {"id": "test"},
        "from": {"id": "owner"}, "recipient": {"id": "bot"},
    })
    replies = []

    async def send(message):
        replies.append(message)

    asyncio.run(bot.on_message(SimpleNamespace(activity=activity, send_activity=send), None))
    cards = [reply for reply in replies if not isinstance(reply, str)]
    assert len(cards) == 1
    actions = cards[0].attachments[0].content["actions"]
    assert len(actions) == 1
    link = urlsplit(actions[0]["url"])
    _, route, turn_id, filename = link.path.split("/")
    query = parse_qs(link.query)
    path = authorized_asset(route, turn_id, filename, query["exp"][0], query["sig"][0])
    assert path is not None
    assert authorized_asset(route, turn_id, filename, query["exp"][0], "0" * 64) is None
    assert pd.read_csv(path)["prism_source"].tolist() == ["a.prism", "b.prism"]
