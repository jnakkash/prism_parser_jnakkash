import asyncio
import base64
import csv
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlsplit
from zipfile import ZipFile

import pytest
from microsoft_agents.activity import Activity, ResourceResponse

from test_hardening import bot
from test_library_tables import _inventory_archive
from test_saved_curves import LINEAR_IC50, LOG_IC50, _write_fit


def _context(actor, text, send=None, attachments=None, *, blank_ack=None):
    activity = Activity.model_validate({
        "type": "message", "channelId": "msteams", "conversation": {"id": "shared"},
        "from": {"id": actor}, "recipient": {"id": "bot"}, "text": text,
        "serviceUrl": "http://127.0.0.1", "attachments": attachments or [],
    })
    replies = []

    async def collect(message):
        if send:
            await send(message)
        replies.append(message)
        if blank_ack and blank_ack(message):
            return ResourceResponse()
        return ResourceResponse(id=str(len(replies)))

    return SimpleNamespace(activity=activity, send_activity=collect), replies


def _upload(bot, sample, actor="A", filename=None):
    owner = bot.turn_owner(_context(actor, "")[0].activity)
    turn = bot.TurnFiles(owner)
    turn.uploads.mkdir(parents=True, exist_ok=True)
    name = filename or sample.name
    (turn.uploads / name).write_bytes(sample.read_bytes())
    return turn


def _review(bot, turn, filenames, **settings):
    token = bot.turn_files.set(turn)
    try:
        result = bot.TOOL_REGISTRY["review_prism_fits"](filenames, **settings)
        return turn.review_revision, result
    finally:
        bot.turn_files.reset(token)


def _authorized(url):
    from bot_storage import authorized_asset

    parsed = urlsplit(url)
    route, turn_id, filename = parsed.path.strip("/").split("/")
    args = parse_qs(parsed.query)
    return authorized_asset(route, turn_id, unquote(filename), args["exp"][0], args["sig"][0])


async def _command(bot, text, actor="A"):
    ctx, replies = _context(actor, text)
    await bot.on_message(ctx, None)
    return replies


def _chat(replies):
    return "\n".join(message for message in replies if isinstance(message, str))


def _png_bytes(replies):
    """PNG bytes sent inline (data URI) or by signed card image URL."""
    images = []
    for message in replies:
        if isinstance(message, str):
            continue
        attachment = message.attachments[0]
        if attachment.content_type == "image/png":
            images.append(base64.b64decode(attachment.content_url.split(",", 1)[1]))
        for block in (attachment.content or {}).get("body", []):
            if block.get("type") == "Image":
                images.append(_authorized(block["url"]).read_bytes())
    return images


def _card_titles(replies):
    return [action["title"] for message in replies if not isinstance(message, str)
            for action in (message.attachments[0].content or {}).get("actions", [])]


def _assert_csv_download(replies, name):
    """Every table, fit results included, is offered as a CSV download."""
    assert any(title.endswith(name + ".csv") for title in _card_titles(replies)), f"{name} was not offered as a CSV"


def _csv_rows(replies, name):
    for message in replies:
        if isinstance(message, str):
            continue
        actions = (message.attachments[0].content or {}).get("actions", [])
        for action in actions:
            if action["title"].endswith(name + ".csv"):
                with _authorized(action["url"]).open(newline="", encoding="utf-8") as stream:
                    return list(csv.DictReader(stream))
    pytest.fail(f"Missing signed CSV {name}: {replies}")


@pytest.fixture
def saved_fit_file(tmp_path):
    path = tmp_path / "Fitted.prism"
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", json.dumps({
            "sheets": {"data": ["dose"]},
            "sheetAttributesMap": {"dose": {"title": "Dose response"}},
        }))
        _write_fit(archive, "fit-analysis", "Saved fit", "dose", LINEAR_IC50, "IC50", "1,91\n10,50\n100,9\n")
    return path


def test_workflow_registry_and_signed_artifacts(bot, sample_prism, monkeypatch):
    from ai_agent import RESPONSES_TOOLS, TOOLS

    old_tools = {
        "list_files", "parse_file", "get_metadata", "list_tables", "show_table",
        "show_long_format", "list_analyses", "show_results", "show_analysis_summary",
        "export_data", "export_analyses", "export_long", "merge_files", "merge_tables",
        "analyze_file", "list_raw_datasets", "show_raw_dataset", "show_source_code",
        "plot_raw", "plot_fitted", "plot_summary",
    }
    new_tools = {"inventory_files", "query_saved_curve", "review_prism_fits", "render_prism_review",
                 "build_data_table", "edit_data_table", "plot_data_table", "build_fit_table",
                 "plot_fit_parameters", "export_chat", "build_ecx_table",
                 "plot_table", "render_table_image", "restyle_figure"}
    assert {entry["function"]["name"] for entry in TOOLS} == set(bot.TOOL_REGISTRY) == old_tools | new_tools
    assert {t["name"] for t in RESPONSES_TOOLS} == set(bot.TOOL_REGISTRY)
    assert all(t["type"] == "function" and t["parameters"]["type"] == "object" for t in RESPONSES_TOOLS)
    # The Responses API defaults to strict, which makes the model fill every optional field.
    assert all(t["strict"] is False for t in RESPONSES_TOOLS)
    calls = []
    parse = bot._parse_file

    def counted(path):
        calls.append(path.name)
        return parse(path)

    monkeypatch.setattr(bot, "_parse_file", counted)
    _upload(bot, sample_prism)
    name = sample_prism.name

    async def command(actor, text):
        ctx, replies = _context(actor, text)
        await bot.on_message(ctx, None)
        return replies

    async def exercise():
        assert "1 table" in (await command("A", f"/inventory {name}, {name}"))[0]
        assert calls == [name]
        preview = await command("A", f"/review {name}, {name}")
        assert calls == [name, name]
        assert any("Prism review" in reply for reply in preview if isinstance(reply, str))
        revision = preview[-1].split("`")[1]
        foreign = await command("B", f"/analysis-output {revision} | raw")
        assert "regenerate" in foreign[0].lower()
        assert len(foreign) == 1
        raw = await command("A", f"/analysis-output {revision} | raw")
        assert calls == [name, name, name]
        contents = [reply.attachments[0].content or {} for reply in raw if not isinstance(reply, str)]
        csv_url = next(action["url"] for card in contents for action in card.get("actions", [])
                       if action["title"].endswith(".csv"))
        assert _png_bytes(raw)[0].startswith(b"\x89PNG")
        with _authorized(csv_url).open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert {row["source_file"] for row in rows} == {name}
        assert {float(row["x"]) for row in rows} == {1, 2}
        saved = await command("A", f"/analysis-output {revision} | saved_results")
        assert "no saved result" in saved[0].lower() and len(saved) == 1
        aggregate = await command("A", f"/analysis-output {revision} | aggregate")
        assert "confirmed" in aggregate[0].lower() and len(aggregate) == 1
        assert "Synthetic fixture" in (await command("A", f"/info {name}"))[0]

    asyncio.run(exercise())


def test_saved_result_sheet_download_keeps_prism_index_and_values(bot, tmp_path):
    path = tmp_path / "Result.prism"
    _inventory_archive(path)
    _upload(bot, path)

    async def exercise():
        preview = await _command(bot, f"/review {path.name}")
        revision = preview[0].split("`")[1]
        settings = json.dumps({"analysis": "generic", "result_sheet": "a"})
        replies = await _command(bot, f"/analysis-output {revision} | saved_results | {settings}")
        _assert_csv_download(replies, "saved-result-1")
        saved = str(_csv_rows(replies, "saved-result-1"))  # the values are in the CSV, not typed into chat
        assert "Signal" in saved and "3" in saved and "5" in saved

    asyncio.run(exercise())


def test_curve_tool_signed_lookup_and_per_turn_point_budget(bot, saved_fit_file, monkeypatch):
    import ai_agent

    _upload(bot, saved_fit_file)
    name = saved_fit_file.name
    calls = []
    parse = bot._parse_file

    def counted(path):
        calls.append(path.name)
        return parse(path)

    monkeypatch.setattr(bot, "_parse_file", counted)

    async def exercise():
        replies = await _command(bot, f"/curve {name} | fit-analysis | dose-y | X | 10,1000")
        _assert_csv_download(replies, "saved-curve-query")
        assert "· 50.0 ·" in replies[0] and "False" in replies[0] and "True" in replies[0]
        assert calls == [name]

        def model(user_text, chat_history, tool_registry):
            query = tool_registry["query_saved_curve"]
            query(name, "fit-analysis", "dose-y", "x", [10] * 24)
            return query(name, "fit-analysis", "dose-y", "ecx", [20, 50]), []

        monkeypatch.setattr(ai_agent, "process_message", model)
        replies = await _command(bot, "Evaluate saved curve points")
        assert "25 query points" in replies[0]
        assert calls == [name, name]
        _assert_csv_download(replies, "saved-curve-query")  # a lookup is a table, so it is also a CSV

    asyncio.run(exercise())


def test_aggregation_and_exclusions_join_exact_selected_models(bot, saved_fit_file):
    _upload(bot, saved_fit_file)
    _upload(bot, saved_fit_file, filename="Other.prism")
    source = saved_fit_file.name
    key = {"source_file": source, "table_id": "dose", "analysis_id": "fit-analysis", "dataset_id": "dose-y"}
    options = {
        "definitions": [{**key, "aggregation_group": "Treated", "molecule": "A"}],
        "aggregation": {"members": [{**key, "fit_uid": "fit", "x_unit": "nM", "y_unit": "%",
                                     "x_transform": "linear"}]},
        "fit_filter": {"parameter": "Top", "max_relative_se": 20},
    }

    async def exercise():
        preview = await _command(bot, f"/review {source}, Other.prism | {json.dumps(options)}")
        revision = preview[0].split("`")[1]
        membership = _csv_rows(preview, "-membership")
        assert [(row["source_file"], row["x_unit"], row["y_unit"], row["x_transform"]) for row in membership] == [
            (source, "nM", "%", "linear")
        ]
        output = f"/analysis-output {revision} | aggregate"
        assert "confirmed" in (await _command(bot, output))[0]
        assert (await _command(bot, f"/confirm-analysis {revision} groups"))[0].startswith("Confirmed groups")
        replies = await _command(bot, output + ' | {"query_x":[10],"fit_display":"range"}')
        _assert_csv_download(replies, "aggregate-summary")
        summary = _csv_rows(replies, "aggregate-summary")
        assert len(summary) == 1 and "fit_mean" in summary[0]
        points = _csv_rows(replies, "aggregate-observations")
        assert {row["source_file"] for row in points} == {source}
        assert [float(row["x"]) for row in points] == [1, 10, 100]
        assert (await _command(bot, f"/confirm-analysis {revision} exclusions"))[0].startswith("Confirmed exclusions")
        replies = await _command(bot, output + ' | {"query_x":[10]}')
        _assert_csv_download(replies, "aggregate-members")
        assert "missing or invalid standard error" in str(_csv_rows(replies, "aggregate-members"))
        assert len(_csv_rows(replies, "aggregate-observations")) == 3

    asyncio.run(exercise())


def test_aggregate_download_retains_saved_log_x_and_unusable_rows(bot, tmp_path):
    name = "Log.prism"
    path = tmp_path / name
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", json.dumps({"sheets": {"data": ["dose"]}}))
        _write_fit(archive, "fit-analysis", "Saved fit", "dose", LOG_IC50, "logIC50",
                   "-1,90\n1,50\n2,\n400,7\n,3\n")
    _upload(bot, path)
    key = {"source_file": name, "table_id": "dose", "analysis_id": "fit-analysis", "dataset_id": "dose-y"}
    member = {**key, "fit_uid": "fit", "x_unit": "nM", "y_unit": "%", "x_transform": "log10"}
    options = {"definitions": [{**key, "aggregation_group": "Sample"}], "aggregation": {"members": [member]}}

    async def exercise():
        proposal = await _command(bot, f"/review {name} | {json.dumps(options)}")
        revision = proposal[0].split("`")[1]
        assert (await _command(bot, f"/confirm-analysis {revision}"))[0].startswith("Confirmed")
        replies = await _command(bot, f"/analysis-output {revision} | aggregate")
        rows = _csv_rows(replies, "aggregate-observations")
        assert len(rows) == 5
        assert [float(row["source_x"]) if row["source_x"] else None for row in rows] == [-1, 1, 2, 400, None]
        assert [float(row["source_y"]) if row["source_y"] else None for row in rows] == [90, 50, None, 7, 3]
        assert {row["fit_uid"] for row in rows} == {"fit"}
        assert [float(row["x"]) for row in rows if row["raw_usable"] == "True"] == pytest.approx([0.1, 10])
        assert all(row["raw_reason"] for row in rows[2:])
        _assert_csv_download(replies, "aggregate-summary")

    asyncio.run(exercise())


def test_aggregate_proposal_requires_explicit_consistent_x_transform(bot, saved_fit_file):
    _upload(bot, saved_fit_file)
    name = saved_fit_file.name
    key = {"source_file": name, "table_id": "dose", "analysis_id": "fit-analysis", "dataset_id": "dose-y"}
    member = {**key, "fit_uid": "fit", "x_unit": "nM", "y_unit": "%"}
    options = {"definitions": [{**key, "aggregation_group": "Sample"}], "aggregation": {"members": [member]}}

    async def exercise():
        missing = await _command(bot, f"/review {name} | {json.dumps(options)}")
        assert "x\\_transform" in missing[0] and "Field required" in missing[0]
        assert len(missing) == 1
        member["x_transform"] = "log10"
        conflicting = await _command(bot, f"/review {name} | {json.dumps(options)}")
        assert "disagrees with the saved equation" in conflicting[0] and len(conflicting) == 1
        assert "uses linear X" in conflicting[0]  # names the saved transform so the agent can resubmit

    asyncio.run(exercise())


@pytest.mark.parametrize("incomplete_send", ["preview", "details"])
def test_blank_connector_ack_cannot_offer_review(bot, sample_prism, monkeypatch, incomplete_send):
    _upload(bot, sample_prism)
    name = sample_prism.name
    definitions = [{
        "source_file": name, "table_id": "sheet", "analysis_id": None, "dataset_id": "y", "molecule": "A",
    }]
    if incomplete_send == "details":
        monkeypatch.setattr(bot, "_INLINE_REVIEW_ROWS", 0)

    async def exercise():
        def blank(message):
            return isinstance(message, str) == (incomplete_send == "preview")

        ctx, replies = _context("A", f"/review {name} | {json.dumps({'definitions': definitions})}",
                                blank_ack=blank)
        await bot.on_message(ctx, None)
        revision = replies[0].split("`")[1]
        reply = (await _command(bot, f"/confirm-analysis {revision}"))[0]
        assert "delivery" in reply.lower()
        assert any("Open Prism Parser in Teams" in response for response in replies if isinstance(response, str))

    asyncio.run(exercise())




def test_upload_names_survive_sanitization_without_colliding(bot, sample_prism, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestServer

    monkeypatch.setattr(bot.DefaultConfig, "ALLOW_LOOPBACK_UPLOADS", True)
    payload = sample_prism.read_bytes()

    async def serve(_):
        return web.Response(body=payload)

    async def exercise():
        source = web.Application()
        source.router.add_get("/sample", serve)
        async with TestServer(source) as server:
            names = ("+Dose.prism", "=Dose.prism")
            attachments = [{
                "contentType": bot.TEAMS_FILE_DOWNLOAD_CONTENT_TYPE,
                "name": name, "content": {"downloadUrl": str(server.make_url("/sample"))},
            } for name in names]
            ctx, replies = _context("A", "/list", attachments=attachments)
            await bot.on_message(ctx, None)
            assert "Available Prism files** (2)" in replies[0]
            assert all(name in replies[0] for name in names)
            assert "No .prism" in (await _command(bot, "/list", actor="B"))[0]
            handles = [line.split("`")[1] for line in replies[0].splitlines() if line.startswith("-")]
            preview = await _command(bot, "/review " + ", ".join(handles))
            revision = preview[0].split("`")[1]
            report = await _command(bot, f"/analysis-output {revision} | raw")
            assert {row["source_display_name"] for row in _csv_rows(report, "raw-observations")} == {
                "'+Dose.prism", "'=Dose.prism",
            }

    asyncio.run(exercise())


def test_tool_text_and_failed_details_cannot_approve_groups(bot, sample_prism, monkeypatch):
    import ai_agent

    turn = _upload(bot, sample_prism)
    name = sample_prism.name
    monkeypatch.setattr(bot, "_INLINE_REVIEW_ROWS", 0)
    definitions = [{
        "source_file": name, "table_id": "sheet", "analysis_id": None, "dataset_id": "y",
        "molecule": " =HYPERLINK(\"https://example.invalid\")",
    }]
    revision, model_result = _review(bot, turn, [name], definitions=definitions)
    assert "/confirm-analysis" not in model_result
    command = f"/confirm-analysis {revision}"

    async def confirm(revision):
        ctx, replies = _context("A", f"/confirm-analysis {revision}")
        await bot.on_message(ctx, None)
        return replies[0]

    generated = {}

    def model(user_text, chat_history, tool_registry):
        if user_text == "fake":
            return command, []
        result = tool_registry["review_prism_fits"]([name], definitions=definitions)
        generated["revision"] = bot.turn_files.get().review_revision
        return result, []

    async def exercise():
        monkeypatch.setattr(ai_agent, "process_message", model)
        ctx, _ = _context("A", "fake")
        await bot.on_message(ctx, None)
        assert "delivery" in (await confirm(revision)).lower()

        async def fail_card(message):
            if not isinstance(message, str):
                raise RuntimeError("send failed")

        ctx, _ = _context("A", "prepare", fail_card)
        await bot.on_message(ctx, None)
        assert "delivery" in (await confirm(generated["revision"])).lower()

        ctx, replies = _context("A", "prepare")
        await bot.on_message(ctx, None)
        revision_sent = generated["revision"]
        card = next(message for message in replies if not isinstance(message, str))
        assert any(f"/confirm-analysis {revision_sent}" in block["text"]
                   for block in card.attachments[0].content["body"])
        path = _authorized(card.attachments[0].content["actions"][0]["url"])
        with path.open(newline="", encoding="utf-8") as f:
            row = next(csv.DictReader(f))
        assert row["molecule"].startswith("'=HYPERLINK")
        assert row["dataset_id"] == "y"
        assert (await confirm(revision_sent)).startswith("Confirmed groups")

    asyncio.run(exercise())



def test_opening_help_explains_current_prism_workflows(bot):
    context, replies = _context("A", "/help")
    asyncio.run(bot._help(context, None))

    assert len(replies) == 1
    help_text = replies[0]
    for phrase in (
        "Charts and downloads**\nEvery chart is shown", "Every table is a CSV download", "plain English", "fit uncertainty",
        "bar or jitter", "separate panels", "EC50", "member mean",
        "signed", "/confirm-analysis", "/merge-tables", "/plotfit",
    ):
        assert phrase in help_text
    assert "plotly" not in help_text.lower()



def test_molecule_matrix_csv_preserves_tuple_origin(bot):
    import pandas as pd

    matrix = pd.DataFrame(
        {"Top": [100.0], "IC50": [10.0]},
        index=pd.MultiIndex.from_tuples(
            [("a.prism", (0,), "=Compound")], names=["source_file", "origin", "molecule"],
        ),
    )
    saved = bot._spreadsheet_axis(matrix.index)

    assert saved[0] == ("a.prism", (0,), "'=Compound")
    assert saved.names == ["source_file", "origin", "molecule"]



def test_mixed_upload_passes_rejection_to_natural_language_agent(bot, monkeypatch, tmp_path):
    import ai_agent

    async def download(attachment, tenant_id=None, channel_id=None):
        if attachment.name == "valid.prism":
            return tmp_path / attachment.name, attachment.name
        return None

    prompts = []

    def model(user_text, chat_history, tool_registry):
        prompts.append(user_text)
        return "The valid file has been accepted.", chat_history

    def attachment(name):
        return {"name": name, "contentType": bot.TEAMS_FILE_DOWNLOAD_CONTENT_TYPE}

    monkeypatch.setattr(bot, "_download_teams_attachment", download)
    monkeypatch.setattr(ai_agent, "process_message", model)
    context, replies = _context(
        "mixed-actor",
        "Tell me which Prism files could be read.",
        attachments=[attachment("valid.prism"), attachment("invalid.prism")],
    )
    asyncio.run(bot.on_message(context, None))

    assert "invalid.prism" in replies[0]
    assert "[Uploaded file: valid.prism]" in prompts[0]
    assert "[Rejected upload: invalid.prism (invalid, oversized, or unavailable Prism archive)]" in prompts[0]


def test_saved_result_sheet_is_a_csv_and_never_a_table_image(bot, tmp_path):
    path = tmp_path / "Result.prism"
    _inventory_archive(path)
    _upload(bot, path)

    async def exercise():
        preview = await _command(bot, f"/review {path.name}")
        revision = preview[0].split("`")[1]
        settings = {"analysis": "generic", "result_sheet": "a", "backend": "matplotlib"}
        replies = await _command(bot, f"/analysis-output {revision} | saved_results | {json.dumps(settings)}")
        _assert_csv_download(replies, "saved-result-1")
        assert not _png_bytes(replies)  # a table is a CSV download, never an image
        refused = await _command(
            bot, f"/analysis-output {revision} | saved_results | {json.dumps({**settings, 'preview_png': True})}")
        assert "Invalid workflow settings" in refused[0]

    asyncio.run(exercise())


def test_missing_file_reply_names_closest_real_files(bot, sample_prism):
    # Live Playground run: loose references like "the Wuxi QC file" became guessed names.
    for name in ("20251215_Wuxi_QC_analysis 1.prism", "20251219_stress_test 2.prism", "notes.prism"):
        (bot.PRISM_FILES_DIR / name).write_bytes(sample_prism.read_bytes())
    unique = bot.tool_parse_file("Wuxi QC.prism")
    assert "Closest available: `20251215_Wuxi_QC_analysis 1.prism`" in unique and "exact filename" in unique
    several = bot.tool_list_tables("analysis.prism")
    assert "`20251215_Wuxi_QC_analysis 1.prism`" in several and "Ask which one" not in several
    none = bot.tool_show_table("zzz.prism", "Dose")
    assert "Available files:" in none and "`notes.prism`" in none
    assert "Closest available" in bot.inventory_files(["stress test.prism"])


def test_parameter_table_accepts_explicit_default_settings(bot, saved_fit_file):
    # Live Playground run: the model sent chart="table" with uncertainty="se" (the default) and was refused.
    turn = _upload(bot, saved_fit_file)
    revision, _ = _review(bot, turn, [saved_fit_file.name])
    render = bot.TOOL_REGISTRY["render_prism_review"]
    token = bot.turn_files.set(turn)
    try:
        table = render(revision, "parameters", settings={"chart": "table", "uncertainty": "se"})
        refused = render(revision, "parameters", settings={"chart": "table", "yscale": "log"})
    finally:
        bot.turn_files.reset(token)
    assert "Saved parameter estimates" in table
    assert "Choose a bar or jitter chart" in refused


def test_missing_file_words_match_word_starts_only(bot, sample_prism):
    # "xGVHD 5" must not match "... CD45 ..." through the substring "5".
    for name in ("xGVHD CD45 10 and 30.prism", "xGVHD CD45 10 and 30 5.prism"):
        (bot.PRISM_FILES_DIR / name).write_bytes(sample_prism.read_bytes())
    reply = bot.tool_parse_file("xGVHD 5.prism")
    assert "Closest available: `xGVHD CD45 10 and 30 5.prism`. Retry" in reply


def test_missing_file_ranks_best_partial_match(bot, sample_prism):
    # Live run: the model guessed "20260309_obligate_repeat_analysis 1.prism" (date taken from another file).
    for name in ("20250112_DTX102_hTC_act_obligate_repeat 1.prism", "20260309_jTC_act_analysis 1.prism",
                 "20251215_DTX102_hTC_activation_Wuxi_QC_analysis 1.prism", "20260227_DTX102_hTC_act_analysis 1.prism",
                 "20260302 DTX102 hTC act analysis.prism"):
        (bot.PRISM_FILES_DIR / name).write_bytes(sample_prism.read_bytes())
    reply = bot.tool_parse_file("20260309_obligate_repeat_analysis 1.prism")
    assert "Closest available: `20250112_DTX102_hTC_act_obligate_repeat 1.prism`. Retry" in reply


def test_missing_file_prefers_rare_words_over_shared_ones(bot, sample_prism):
    # Live run: "20260302 hTC act analysis 1.prism" tied three files on common words.
    for name in ("20251215_DTX102_hTC_activation_Wuxi_QC_analysis 1.prism", "20260227_DTX102_hTC_act_analysis 1.prism",
                 "20260302 DTX102 hTC act analysis.prism", "20260309_jTC_act_analysis 1.prism"):
        (bot.PRISM_FILES_DIR / name).write_bytes(sample_prism.read_bytes())
    reply = bot.tool_parse_file("20260302 hTC act analysis 1.prism")
    assert "Closest available: `20260302 DTX102 hTC act analysis.prism`. Retry" in reply


def test_review_tool_result_lists_every_identifier_for_the_agent(bot, saved_fit_file):
    # Live run: the 5-row preview hid the IDs the agent needed to group the remaining datasets.
    turn = _upload(bot, saved_fit_file)
    _, result = _review(bot, turn, [saved_fit_file.name])
    assert "Saved fit identifiers" in result and "Listed" not in result
    assert "dose-y" in result.split("Saved fit identifiers")[1]
    assert "| Dose response |" in result.split("Saved fit identifiers")[1]  # table title, for table-derived fields


def test_review_missing_file_names_closest_real_file(bot, saved_fit_file):
    # Final replay: review_prism_fits("stress test file.prism") said only "could not be read".
    turn = _upload(bot, saved_fit_file)
    (bot.PRISM_FILES_DIR / "20251219_DTX102_stress_test_analysis 2.prism").write_bytes(saved_fit_file.read_bytes())
    _, result = _review(bot, turn, ["stress test file.prism"])
    assert "Closest available: `20251219_DTX102_stress_test_analysis 2.prism`. Retry" in result


def test_fit_inherits_group_fields_from_its_raw_dataset():
    # Final replay: on a 96-row file the agent defined only raw rows, so the confirmed molecule matrix failed.
    import pandas as pd
    from bot_analysis_workflow import DatasetKey, _group_proposals

    raw, fit = DatasetKey("f.prism", "dose", None, "dose-y"), DatasetKey("f.prism", "dose", "fit-analysis", "dose-y")
    other_fit = DatasetKey("f.prism", "dose", "fit-analysis", "ctrl-y")
    raw_only = pd.DataFrame([{"source_file": "f.prism", "table_id": "dose", "analysis_id": None,
                              "dataset_id": "dose-y", "molecule": "Drug A"}])
    groups = {g.key: g for g in _group_proposals({raw: "Drug A", fit: "Drug A", other_fit: "Ctrl"}, raw_only)}
    assert groups[fit].fields.molecule == "Drug A"
    assert groups[fit].evidence == "Inherited from the same dataset's mapping"
    assert groups[other_fit].fields.molecule is None
    fit_only = raw_only.assign(analysis_id="fit-analysis")
    groups = {g.key: g for g in _group_proposals({raw: "Drug A", fit: "Drug A"}, fit_only)}
    assert groups[raw].fields.molecule == "Drug A"


def test_unknown_definition_rows_are_named_for_correction(bot, saved_fit_file):
    # Repeat replay: the agent sent an invented dataset_id and got only "one or more dataset identities".
    turn = _upload(bot, saved_fit_file)
    bad = [{"source_file": saved_fit_file.name, "table_id": "dose", "analysis_id": "fit-analysis",
            "dataset_id": "DUMMY-y", "molecule": "Drug A"}]
    _, result = _review(bot, turn, [saved_fit_file.name], definitions=bad)
    assert "1 definition rows match no dataset" in result and "DUMMY-y" in result


def test_large_exclusion_proposal_is_delivered_as_a_csv(bot, tmp_path):
    # Test Bot 2: the chat version answered "The exclusion proposal is too long to show" and blocked confirmation.
    path = tmp_path / "Six.prism"
    with ZipFile(path, "w") as archive:
        ids = [f"d{i}" for i in range(6)]
        archive.writestr("document.json", json.dumps({"sheets": {"data": ids}}))
        for i in ids:
            _write_fit(archive, f"fit-{i}", f"Fit {i}", i, LINEAR_IC50, "IC50", "1,91\n10,50\n100,9\n")
    _upload(bot, path)
    options = {"fit_filter": {"parameter": "IC50", "max_relative_se": 10}}

    async def exercise():
        replies = await _command(bot, f"/review {path.name} | {json.dumps(options)}")
        revision = replies[0].split("`")[1]
        cards = [m.attachments[0].content for m in replies if not isinstance(m, str)]
        assert any(title.endswith("exclusions.csv") for title in _card_titles(replies))
        assert any(f"/confirm-analysis {revision}" in block.get("text", "") for card in cards for block in card["body"])
        assert not any(isinstance(m, str) and "too long" in m for m in replies)
        confirmed = await _command(bot, f"/confirm-analysis {revision}")
        assert confirmed[0].startswith("Confirmed exclusions")

    asyncio.run(exercise())


def test_closest_file_offers_runners_up_when_no_clear_winner(bot, sample_prism):
    # Final replay: "20260227_DTX102_jTC_act_analysis 1.prism" (date from another file) suggested only the hTC file.
    for name in ("20260227_DTX102_hTC_act_analysis 1.prism", "20260309_jTC_act_analysis 1.prism",
                 "20251215_DTX102_hTC_activation_Wuxi_QC_analysis 1.prism"):
        (bot.PRISM_FILES_DIR / name).write_bytes(sample_prism.read_bytes())
    reply = bot.tool_parse_file("20260227_DTX102_jTC_act_analysis 1.prism")
    assert "`20260309_jTC_act_analysis 1.prism`" in reply and "Ask which one" in reply


def test_agent_receives_exact_available_filenames_each_turn(bot, sample_prism, monkeypatch):
    import ai_agent

    (bot.PRISM_FILES_DIR / "20260309_jTC_act_analysis 1.prism").write_bytes(sample_prism.read_bytes())
    seen = []

    def model(user_text, chat_history, tool_registry):
        seen.append(ai_agent.TURN_CONTEXT.get())
        return "ok", chat_history

    monkeypatch.setattr(ai_agent, "process_message", model)
    asyncio.run(_command(bot, "parse the jTC file"))
    assert seen and "`20260309_jTC_act_analysis 1.prism`" in seen[0] and "never invent" in seen[0]


def test_stale_revision_error_names_the_current_review(bot, saved_fit_file):
    # Final replay: the agent rendered an old revision right after creating a new review in the same turn.
    turn = _upload(bot, saved_fit_file)
    old, _ = _review(bot, turn, [saved_fit_file.name])
    new, _ = _review(bot, turn, [saved_fit_file.name], fit_filter={"parameter": "IC50", "max_relative_se": 50})
    token = bot.turn_files.set(turn)
    try:
        reply = bot.TOOL_REGISTRY["render_prism_review"](old, "raw")
    finally:
        bot.turn_files.reset(token)
    assert old != new and f"Use the current review {new}" in reply


@pytest.fixture
def bot_with_three_files(bot, tmp_path):
    from test_prism_skills import _prism

    turn = _upload(bot, _prism(tmp_path / "a.prism", [("t1", "WT 3303 CD4 Ki67", ["10362"], 2)]))
    for name, title in (("b.prism", "JC 3303 CD4 Ki67"), ("c.prism", "WT 3304 CD8 Ki67")):
        (turn.uploads / name).write_bytes(_prism(tmp_path / name, [("t1", title, ["10362"], 2)]).read_bytes())
    token = bot.turn_files.set(turn)
    yield bot
    bot.turn_files.reset(token)


def test_all_selects_every_available_file(bot_with_three_files):
    reply = bot_with_three_files.tool_build_data_table(filenames="all")
    assert "Table covers 3 of 3 available files: a.prism, b.prism, c.prism" in reply
    assert bot_with_three_files.tool_build_data_table(filenames=["all"]).startswith("Table covers 3 of 3")


def test_all_with_no_available_files_says_so(bot):
    assert "No Prism files are available" in bot.tool_build_data_table(filenames="all")


def test_reply_states_a_partial_selection(bot_with_three_files):
    reply = bot_with_three_files.tool_build_data_table(filenames=["a.prism"])
    assert "Table covers 1 of 3 available files" in reply and 'Say "all files" to include the other 2.' in reply


def test_rule_reports_matches_outside_the_table(bot_with_three_files):
    bot_with_three_files.tool_build_data_table(filenames=["a.prism"])  # titles in b.prism contain "JC"
    reply = bot_with_three_files.tool_edit_data_table(field="operator", value="JC", where={"title_contains": "JC"})
    assert "Matched 0 datasets in the current table and 1 in other available files (not in the table: b.prism)" in reply
    assert "c.prism" not in reply
    assert "not applied to any dataset in the current table" in reply


def test_rule_edit_survives_an_unreadable_extra_file(bot_with_three_files):
    turn = bot_with_three_files.turn_files.get()
    (turn.uploads / "bad.prism").write_bytes(b"not a zip")
    bot_with_three_files.tool_build_data_table(filenames=["a.prism"])
    reply = bot_with_three_files.tool_edit_data_table(field="operator", value="JC", where={"title_contains": "JC"})
    assert "1 in other available files (not in the table: b.prism)" in reply and "Could not read: bad.prism" in reply


def test_inventory_counts_distinct_labels_and_unread_analyses(bot, monkeypatch):
    # The CPI file shape: 3 tables share 12 dataset labels; 3 transform analyses have no result model.
    import pandas as pd

    from prism_extractor import AnalysisModel, PrismDoc, TableModel
    from prism_extractor.models import DocumentMeta

    labels = [f"1036{i}" for i in range(11)] + ["CTLA4 "]
    columns = pd.MultiIndex.from_product([labels, ["Rep_1", "Rep_2"]])
    tables = {f"t{n}": TableModel(f"t{n}", pd.DataFrame([[1.0] * len(columns)], columns=columns)) for n in range(3)}
    tables["t2"].data.columns = pd.MultiIndex.from_product([[*labels[:-1], "CTLA4"], ["Rep_1", "Rep_2"]])
    analyses = {f"a{n}": AnalysisModel(f"a{n}", analysis_type="TRANSFORM_X_CONCENTRATION") for n in range(3)}
    analyses["fit"] = AnalysisModel("fit", analysis_type="")
    document = PrismDoc(DocumentMeta(), tables=tables, analyses=analyses)
    monkeypatch.setattr(bot, "_prism_path", lambda name: bot.Path(name))
    monkeypatch.setattr(bot, "_parse_file", lambda path: (None, document, {}))

    reply = bot.inventory_files(filenames=["cpi.prism"])
    assert "12 distinct dataset labels" in reply
    assert r"  - Not read: TRANSFORM\_X\_CONCENTRATION (3)" in reply
    assert "  - Not read: unknown type (1)" in reply
