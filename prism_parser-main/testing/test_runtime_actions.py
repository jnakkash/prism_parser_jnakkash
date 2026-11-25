"""Stable styles, metadata inference, dataset identity, figure accounting and enforced actions."""

import asyncio
import json

import pytest
from PIL import Image

import tool_evidence as te
from skills.prism_data_table import data_table as dt
from skills.prism_plotting import plotting as pl
from test_agent_output_claims import _client, _reply, ai_agent  # noqa: F401
from test_hardening import bot  # noqa: F401
from test_library_bot_integration import _context, _upload
from test_prism_skills import _docs, _prism, cpi_files  # noqa: F401

# ---- structured evidence ----------------------------------------------------------------------------------


def test_failed_result_mentioning_png_is_not_a_figure():
    text = "**Figure status: failed.** Could not draw prism_plot_1.png"
    evidence = te.from_legacy("plot_data_table", text)
    assert evidence.status == "failed" and te.figure_count([evidence]) == 0


def test_json_is_a_document_not_a_dict_repr():
    payload = json.loads(te.to_json(te.ToolEvidence("build_data_table", "ok", observations=12), "text"))
    assert payload["evidence"]["observations"] == 12 and payload["text"] == "text"


def test_legacy_adapter_marks_tool_errors_failed():
    assert te.from_legacy("x", "Error executing x: boom").status == "failed"
    assert te.from_legacy("x", "Unknown tool: x").status == "failed"
    assert te.from_legacy("x", "list").status == "ok"


# ---- stable styles ----------------------------------------------------------------------------------------


def test_style_is_stable_across_filters_new_categories_and_restarts(tmp_path):
    registry = {}
    both = pl.color_map(["A", "B"], registry=registry)
    only_b = pl.color_map(["B"], registry=registry)
    assert only_b["B"] == both["B"] and both["A"] != both["B"]
    pl.color_map(["A", "B", "C"], registry=registry)  # a new category never renumbers the others
    assert pl.color_map(["B"], registry=registry)["B"] == both["B"]
    dt.save_styles(tmp_path, {"derived_molecule": registry})
    restarted = dt.load_styles(tmp_path)["derived_molecule"]
    assert pl.color_map(["A", "B"], registry=restarted) == both


def test_each_color_by_field_has_its_own_order():
    state = {}
    pl.color_map(["x", "y"], registry=state.setdefault("derived_molecule", {}))
    pl.color_map(["y"], registry=state.setdefault("derived_donor_group", {}))
    assert pl.color_map(["y"], registry=state["derived_donor_group"])["y"][0] == pl.DUALITAS[0]
    assert pl.color_map(["y"], registry=state["derived_molecule"])["y"][0] == pl.DUALITAS[1]


def test_more_than_six_categories_stay_distinguishable():
    styles = pl.color_map([f"m{i}" for i in range(9)], registry={})
    assert len(set(styles.values())) == 9 and len({v[0] for v in styles.values()}) <= 6


def test_filtered_plot_registers_every_category_first(cpi_files, tmp_path):  # noqa: F811
    docs = _docs(cpi_files)
    table = dt.build(docs)
    state = {}
    pl.plot(table, docs, tmp_path / "o", filters={"Dataset": "Isotype"}, style_state=state)
    assert set(state["derived_molecule"]["order"]) >= {"10362", "10409", "DUA1023", "Isotype"}
    first = pl.color_map(["Isotype"], registry=state["derived_molecule"])
    pl.plot(table, docs, tmp_path / "o", style_state=state)
    assert pl.color_map(["Isotype"], registry=state["derived_molecule"]) == first


# ---- metadata inference -----------------------------------------------------------------------------------


@pytest.mark.parametrize("title,donor", [
    ("IL2 1000 nM CD4", None), ("Div 1+ 3033", "D03033"), ("Human 2518 CD8", "D02518"),
    ("B7-1234 1:1000 2026", None), ("Cyno 3303 CD4", "D03303"), ("50% 2000 ng", None)])
def test_donors_are_not_doses_dates_ratios_or_clones(title, donor):
    found = dt._infer("20260302 a.prism", title, "L").get("derived_donor_group")
    assert (found[0] if found else None) == donor


@pytest.mark.parametrize("name,expected", [
    ("20260302 a.prism", "2026-03-02"), ("2026-03-02 a.prism", "2026-03-02"), ("JMK20260302 a.prism", "2026-03-02"),
    ("20261340 a.prism", None), ("2026-02-30 a.prism", None)])
def test_both_filename_date_formats_are_validated(name, expected):
    out = dt._infer(name, "t", "L")
    assert (out["derived_date"][0] if "derived_date" in out else None) == expected
    if expected:  # the original spelling stays as evidence
        assert out["_evidence"]["derived_date"] in name


def test_assay_system_never_overwrites_the_measured_population():
    out = dt._infer("20261030 CHO APC DTX101.prism", "CD8 Div 1+ 3033", "L")
    assert out["derived_cell_type"][0] == "CD8" and out["derived_assay_system"][0] == "CHO APC"
    jurkat = dt._infer("Jurkat stim.prism", "NK", "L")
    assert jurkat["derived_cell_type"][0] == "NK" and jurkat["derived_assay_system"][0] == "Jurkat-CHO cells"
    assert "derived_cell_type" not in dt._infer("20261030 CHO APC DTX101.prism", "Luc 1:2", "L")


# ---- identity ---------------------------------------------------------------------------------------------


def _prints(paths):
    return {p.name: dt.fingerprint(p) for p in paths}


def test_observation_ids_ignore_selection_order_and_annotations(cpi_files):  # noqa: F811
    docs, prints = _docs(cpi_files), _prints(cpi_files)
    forward = dt.build(docs, fingerprints=prints)
    reverse = dt.build(dict(reversed(list(docs.items()))), fingerprints=prints)
    merged = forward.merge(reverse, on="observation_id", suffixes=("", "_r"))
    assert len(merged) == len(forward) == len(reverse)
    assert (merged["filename"] == merged["filename_r"]).all() and (merged["y"].fillna(-1) == merged["y_r"].fillna(-1)).all()
    rule = [{"field": "derived_donor_group", "value": "D9", "where": {}}]
    annotated = dt.build(docs, rule, prints)
    assert set(annotated.observation_id) == set(forward.observation_id)
    assert annotated.attrs["rules_version"] != forward.attrs["rules_version"]
    assert annotated.attrs["revision"] != forward.attrs["revision"]


def test_duplicate_labels_do_not_multiply_measurements(tmp_path):
    docs = _docs([_prism(tmp_path / "Dup.prism", [("t", "JC 3303 CD4 Ki67", ["A", "A"], 2)])])
    table = dt.build(docs)
    assert len(table) == 6 * 2 * 2 and table.observation_id.is_unique


def test_replacing_a_file_changes_revision_and_reports_the_rebuild(bot, tmp_path):  # noqa: F811
    path = _prism(tmp_path / "a.prism", [("t1", "JC 3303 CD4 Ki67", ["10362"], 2)])
    turn = _upload(bot, path)
    token = bot.turn_files.set(turn)
    try:
        first = bot.TOOL_REGISTRY["build_data_table"](["a.prism"])
        before = dt.load_state(turn.uploads)["revision"]
        replacement = _prism(tmp_path / "b.prism", [("t1", "JC 3303 CD4 Ki67", ["10362", "10409"], 2)])
        (turn.uploads / "a.prism").write_bytes(replacement.read_bytes())
        second = bot.TOOL_REGISTRY["build_data_table"]()
    finally:
        bot.turn_files.reset(token)
    after = dt.load_state(turn.uploads)["revision"]
    assert before and after and before != after
    assert "changed since the last build" in second and "changed since" not in first


def test_state_is_scoped_to_the_owner_and_survives_a_restart(bot, tmp_path):  # noqa: F811
    path = _prism(tmp_path / "a.prism", [("t1", "JC 3303 CD4 Ki67", ["10362"], 2)])
    mine, other = _upload(bot, path, "A"), _upload(bot, path, "B")
    token = bot.turn_files.set(mine)
    try:
        bot.TOOL_REGISTRY["build_data_table"](["a.prism"])
        bot.TOOL_REGISTRY["edit_data_table"]("molecule", "label")
    finally:
        bot.turn_files.reset(token)
    assert dt.load_state(other.uploads)["rules"] == [] and dt.load_state(other.uploads)["files"] == []
    state = dt.load_state(mine.uploads)  # fresh read from disk, as after a restart
    assert state["files"] == ["a.prism"] and state["rules"][0]["value"] == "label"
    assert "http" not in json.dumps(state)


# ---- figure accounting and delivery -----------------------------------------------------------------------


def _png(path):
    Image.new("RGB", (20, 20), "white").save(path)
    return path


def _render(paths, status="ok"):
    return pl.RenderResult(status, png_paths=list(paths), raw_points=4, curves=1)


def test_limit_leaving_zero_images_is_a_failed_figure(bot, tmp_path):  # noqa: F811
    turn = _upload(bot, _prism(tmp_path / "a.prism", [("t1", "x", ["A"], 2)]))
    turn.plots[:] = [tmp_path / f"old{i}.png" for i in range(bot.MAX_FIGURES)]
    token = bot.turn_files.set(turn)
    try:
        text = bot._queue_figures(_render([_png(tmp_path / "n1.png"), _png(tmp_path / "n2.png")]))
        evidence = bot.turn_files.get().evidence[-1]
    finally:
        bot.turn_files.reset(token)
    assert "Figure status: failed" in text and evidence.status == "failed" and evidence.figures == 0
    assert te.figure_count([evidence]) == 0


def test_partial_limit_and_corrupt_png_downgrade_the_status(bot, tmp_path):  # noqa: F811
    turn = _upload(bot, _prism(tmp_path / "a.prism", [("t1", "x", ["A"], 2)]))
    turn.plots[:] = [tmp_path / f"old{i}.png" for i in range(bot.MAX_FIGURES - 1)]
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not an image")
    token = bot.turn_files.set(turn)
    try:
        text = bot._queue_figures(_render([_png(tmp_path / "n1.png"), _png(tmp_path / "n2.png"), bad]))
    finally:
        bot.turn_files.reset(token)
    assert "Figure status: partial" in text and "failed validation" in text and "omitted" in text
    assert [p.name for p in turn.plots][-1] == "n1.png" and bad not in turn.plots


def test_one_failed_card_keeps_the_other_figures_and_every_download(bot, tmp_path):  # noqa: F811
    turn = _upload(bot, _prism(tmp_path / "a.prism", [("t1", "x", ["A"], 2)]))
    first, second = _png(tmp_path / "one.png"), _png(tmp_path / "two.png")
    turn.plots[:] = [first, second]
    sent = []

    async def refuse_first(message):
        if not sent:
            sent.append("x")
            raise RuntimeError("connector down")

    ctx, replies = _context("A", "", send=refuse_first)
    token = bot.turn_files.set(turn)
    try:
        asyncio.run(bot._send_plot_inline_images(ctx))
        summary = bot.delivery_summary(turn)
    finally:
        bot.turn_files.reset(token)
    assert (turn.figures.delivered, turn.figures.failed) == (1, 1) and turn.exports == [first, second]
    assert "1 of 2 figures were submitted" in summary and "download card" in summary
    assert "viewed" not in summary


# ---- enforced actions -------------------------------------------------------------------------------------

OK_PLOT = "**Figure status: ok.** 1 PNG, 4 raw points, 1 saved fit curves."
FAILED_PLOT = "**Figure status: failed.** No data table yet; see prism_plot_1.png"


def _run(ai_agent, monkeypatch, intent, replies, tools, text="Plot the CPI readout against titration"):
    iterator, sent = iter(replies), []
    client = _client(lambda **kw: sent.append(kw["input"][-1]) or next(iterator))
    monkeypatch.setattr(ai_agent, "_get_client", lambda: client)
    monkeypatch.setattr(ai_agent, "_classify", lambda *a: intent)
    return ai_agent.process_message(text, [], tools), sent


def _tool(results, calls):
    queue = iter(results)
    return lambda **kw: calls.append(kw) or next(queue)


def test_promise_without_action_is_continued_until_the_tool_runs(ai_agent, monkeypatch):  # noqa: F811
    calls = []
    (out, _), sent = _run(
        ai_agent, monkeypatch, "plot_raw",
        [_reply("I'll make that plot for you now."), _reply(tool="plot_data_table"), _reply("Done: 1 figure.")],
        {"plot_data_table": _tool([OK_PLOT], calls)})
    assert calls and out == "Done: 1 figure." and "plot_data_table" in sent[1]["content"]


def test_explain_requests_are_not_forced_into_tools(ai_agent, monkeypatch):  # noqa: F811
    (out, _), sent = _run(ai_agent, monkeypatch, "explain", [_reply("It shows dose response.")], {},
                          text="What does this plot mean?")
    assert out == "It shows dose response." and len(sent) == 1


def test_an_unsuitable_tool_does_not_satisfy_the_request(ai_agent, monkeypatch):  # noqa: F811
    calls = []
    (out, _), _ = _run(
        ai_agent, monkeypatch, "plot_raw",
        [_reply(tool="list_files"), _reply("Here are your files."), _reply(tool="plot_data_table"), _reply("Plotted.")],
        {"list_files": lambda **kw: "a.prism", "plot_data_table": _tool([OK_PLOT], calls)})
    assert calls and out == "Plotted."


def test_recovery_after_a_failed_call_prepares_the_prerequisite(ai_agent, monkeypatch):  # noqa: F811
    plot, build = [], []
    (out, _), sent = _run(
        ai_agent, monkeypatch, "plot_raw",
        [_reply(tool="plot_data_table"), _reply(tool="build_data_table"),
         _reply(tool="plot_data_table"), _reply("Plotted from the rebuilt table.")],
        {"plot_data_table": _tool([FAILED_PLOT, OK_PLOT], plot), "build_data_table": _tool(["built"], build)})
    assert len(plot) == 2 and len(build) == 1 and out == "Plotted from the rebuilt table."
    payload = json.loads(sent[1]["output"])  # structured JSON reaches the model
    assert payload["evidence"]["status"] == "failed" and "No data table" in payload["text"]


def test_a_failed_result_that_names_a_png_never_satisfies_the_request(ai_agent, monkeypatch):  # noqa: F811
    calls = []
    replies = [_reply(tool="plot_data_table"), _reply("Here is prism_plot_1.png."),
               _reply(tool="plot_data_table"), _reply("The plot is ready."),
               _reply(tool="plot_data_table"), _reply("All done.")]
    (out, _), _ = _run(ai_agent, monkeypatch, "plot_raw", replies, {"plot_data_table": _tool([FAILED_PLOT] * 3, calls)})
    assert len(calls) == 3  # bounded: corrections stop after the third failure
    assert "Not completed" in out and "No data table yet" in out


def test_classifier_failure_enforces_nothing(monkeypatch):
    import intent

    monkeypatch.delenv("PRISM_INTENT", raising=False)

    def broken(**kw):
        raise RuntimeError("down")

    assert intent.classify("plot it", [], _client(broken), "m") == "other"


def test_classifier_sees_recent_history_to_tell_make_from_explain(monkeypatch):
    import intent

    monkeypatch.delenv("PRISM_INTENT", raising=False)
    captured = []
    client = _client(lambda **kw: captured.append(kw["input"][0]["content"]) or _reply('{"intent": "plot_raw"}'))
    history = [{"role": "assistant", "content": "Here is the IC50 plot."}]
    assert intent.classify("Make this plot again", history, client, "m") == "plot_raw"
    assert "Here is the IC50 plot." in captured[0]


def test_requirements_demand_the_right_successful_tool():
    import intent

    ok = te.ToolEvidence("build_data_table", "ok")
    assert intent.satisfied("inspect", [("build_data_table", {}, ok)])
    assert not intent.satisfied("inventory", [("build_data_table", {"show": "preview"}, ok)])
    assert intent.satisfied("inventory", [("build_data_table", {"show": "groups"}, ok)])
    assert not intent.satisfied("plot_raw", [("plot_data_table", {}, te.ToolEvidence("plot_data_table", "ok"))])
    assert not intent.satisfied("edit_metadata", [("edit_data_table", {}, te.ToolEvidence("edit_data_table", "failed"))])
    assert intent.satisfied("explain", [])
