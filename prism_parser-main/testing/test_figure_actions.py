"""Card actions: owner and stale checks, per-figure locking, background redraw into a new revision."""

import asyncio
import copy
import hashlib
import json
import threading
import time

import matplotlib.pyplot as plt
import pytest
from microsoft_agents.activity import Activity

import figure_actions
import figure_cards
import figure_store
from config import DefaultConfig
from test_figure_exports import turn  # noqa: F401
from test_fit_parameters import files  # noqa: F401
from test_hardening import bot  # noqa: F401
from test_library_bot_integration import _authorized
from test_teams_cards import _inputs, _walk, synthetic  # noqa: F401

pytestmark = pytest.mark.filterwarnings("ignore:Downcasting object dtype:FutureWarning")


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")
    figure_actions._LOCKS.clear()


class Ctx:
    """The parts of a TurnContext a card action uses."""

    def __init__(self, activity, adapter):
        self.activity, self.adapter, self.identity = activity, adapter, object()
        self.updates, self.sent = [], []

    async def update_activity(self, activity):
        self.updates.append(activity)

    async def send_activity(self, activity):
        self.sent.append(activity)


class Adapter:
    def __init__(self):
        self.pushed, self.references = [], []

    async def continue_conversation_with_claims(self, identity, activity, callback):
        assert activity.type == "event" and activity.name == "ContinueConversation"
        self.references.append(activity)
        ctx = Ctx(activity, self)
        await callback(ctx)
        self.pushed.extend(ctx.updates)


def click(actor="A", *, kind="invoke", reply_to="msg-1", data=None):
    value = {"action": {"type": "Action.Execute", "verb": (data or {}).get("verb"), "data": data}} if kind == "invoke" else data
    activity = Activity.model_validate({
        "type": kind, **({"name": "adaptiveCard/action"} if kind == "invoke" else {}),
        "channelId": "msteams", "conversation": {"id": "shared"}, "from": {"id": actor}, "recipient": {"id": "bot"},
        **({"replyToId": reply_to} if reply_to else {}), "serviceUrl": "http://127.0.0.1", "value": value})
    return Ctx(activity, Adapter())


def payload(record, verb="figure.customize", **inputs):
    return {"verb": verb, "figure_id": record.figure_id, "revision": record.revision, **inputs}


def run(coro):
    return asyncio.run(coro)


async def act(ctx, data):
    body = await figure_actions.handle(ctx, data)
    await asyncio.gather(*figure_actions._TASKS)  # let the background redraw finish
    return body


def real_record(bot, turn):  # noqa: F811
    bot.tool_plot_data_table()
    return figure_store.load(next(iter(turn.figure_meta.values()))["figure_id"])


def card_text(body):
    assert body["statusCode"] == 200 and body["type"] == figure_actions.CARD
    return json.dumps(body["value"], ensure_ascii=False)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---- checks that need no redraw ----------------------------------------------------------------------------

def test_parse_action_allowlists_everything():
    good = {"verb": "figure.reset", "figure_id": "a" * 32, "revision": 1, "title": "x"}
    action = figure_actions.parse_action(good)
    assert (action.verb, action.figure_id, action.revision, action.inputs) == ("figure.reset", "a" * 32, 1, {"title": "x"})
    for bad in ({**good, "verb": "figure.delete"}, {**good, "figure_id": "../" + "a" * 29}, {**good, "figure_id": "A" * 32},
                {**good, "revision": "x"}, {**good, "revision": True}, {**good, "revision": -1}, {**good, "extra": [1]},
                {**good, "extra": {"a": 1}}, {**good, "extra": "y" * 1001}, "figure.reset", None):
        with pytest.raises(ValueError):
            figure_actions.parse_action(bad)


def test_missing_record(bot, tmp_path, monkeypatch):  # noqa: F811
    synthetic(tmp_path, monkeypatch)
    data = {"verb": "figure.customize", "figure_id": "f" * 32, "revision": 0}
    ctx = click(data=data)
    body = run(act(ctx, data))
    assert body == {"statusCode": 200, "type": figure_actions.MESSAGE, "value": figure_actions.MISSING}
    assert not ctx.updates and not figure_actions._TASKS


def stored(tmp_path, monkeypatch, actor="A", **kw):
    """A synthetic record owned by the same key a click from ``actor`` produces."""
    record = synthetic(tmp_path, monkeypatch, **kw)
    from bot_storage import turn_owner

    record.owner = turn_owner(click(actor).activity)
    figure_store.save(record)
    return record


def test_non_owner_refused(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, "A", revision=1)
    before = digest(DefaultConfig.ARTIFACT_ROOT / "figures" / record.figure_id / "spec.json")
    for verb in figure_actions.VERBS:
        ctx = click("B", data=payload(record, verb, title="mine"))
        body = run(act(ctx, payload(record, verb, title="mine")))
        assert body["type"] == figure_actions.MESSAGE and body["value"] == figure_actions.NOT_OWNER
        assert not ctx.updates and not ctx.adapter.pushed and not figure_actions._TASKS
    assert digest(DefaultConfig.ARTIFACT_ROOT / "figures" / record.figure_id / "spec.json") == before
    # an owner field in the card data is never trusted
    forged = {**payload(record, "figure.refresh_downloads"), "owner": record.owner}
    ctx = click("B", data=forged)
    assert run(act(ctx, forged))["value"] == figure_actions.NOT_OWNER


def test_stale_revision_returns_current(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, revision=3)
    ctx = click(data=None)
    body = run(act(ctx, {**payload(record, "figure.customize", title="x"), "revision": 1}))
    assert "Revision 4" in card_text(body) and len(ctx.updates) == 1 and not figure_actions._TASKS  # message refreshed too
    assert figure_store.load(record.figure_id).revision == 3


def test_flag_off_refuses_actions(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch)
    monkeypatch.setattr(DefaultConfig, "ENABLE_FIGURE_CARD_ACTIONS", False, raising=False)
    ctx = click()
    body = run(act(ctx, payload(record, "figure.refresh_downloads")))
    assert body["type"] == figure_actions.MESSAGE and not ctx.updates


def test_restart_reverts_updating(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, revision=1)
    record.state, record.state_since = "updating", time.time()
    figure_store.save(record)
    assert figure_actions.revert_updating() == 1
    again = figure_store.load(record.figure_id)
    assert again.state == "ready" and again.revision == 1 and sorted(again.revisions) == [0, 1]
    assert figure_actions.revert_updating() == 0


def test_stale_updating_reverts_when_clicked(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch)
    record.state, record.state_since = "updating", time.time() - 500
    figure_store.save(record)
    ctx = click()
    body = run(act(ctx, payload(record, "figure.refresh_downloads")))
    assert "Already updating" not in card_text(body) and figure_store.load(record.figure_id).state == "ready"
    record.state, record.state_since = "updating", time.time()
    figure_store.save(record)
    assert "Already updating" in card_text(run(act(click(), payload(record, "figure.refresh_downloads"))))


def test_refresh_resigns_preview_and_links(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch)
    ctx = click(data=None)
    first = figure_cards.figure_card(record)
    import bot_storage

    real = time.time()
    monkeypatch.setattr(bot_storage, "time", type("T", (), {"time": staticmethod(lambda: real + 120)}))
    body = run(act(ctx, payload(record, "figure.refresh_downloads")))
    second = body["value"]
    assert body["type"] == figure_actions.CARD and ctx.updates and ctx.updates[0].attachments[0].content == second
    urls = lambda c: [n["url"] for n in _walk(c) if "url" in n]  # noqa: E731
    assert len(urls(first)) == len(urls(second)) == 6
    for old, new in zip(urls(first), urls(second)):
        assert old != new and old.split("?")[0] == new.split("?")[0]
        assert int(new.split("exp=")[1].split("&")[0]) == int(old.split("exp=")[1].split("&")[0]) + 120
        assert _authorized(new).is_file()
    assert not ctx.adapter.pushed and figure_store.load(record.figure_id).revision == 0


def test_update_activity_targets_reply_to_id(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch)
    ctx = click(reply_to="the-card-77")
    run(act(ctx, payload(record, "figure.refresh_downloads")))
    assert [u.id for u in ctx.updates] == ["the-card-77"] and ctx.updates[0].type == "message"
    # with neither a reply_to_id nor a stored message id nothing can be updated
    ctx = click(reply_to=None)
    assert run(act(ctx, payload(record, "figure.refresh_downloads")))["type"] == figure_actions.MESSAGE


def test_reply_to_id_must_match_the_stored_message(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")
    record.message = {"activity_id": "saved-1"}
    figure_store.save(record)
    for reply_to in ("someone-elses-message", None):
        for verb in figure_actions.VERBS:
            ctx = click(reply_to=reply_to)
            body = run(act(ctx, payload(record, verb, title="x")))
            assert body["type"] == figure_actions.MESSAGE and "exp=" not in json.dumps(body)
            assert not ctx.updates and not ctx.adapter.pushed and not figure_actions._TASKS
    ctx = click(reply_to="saved-1")
    run(act(ctx, payload(record, "figure.refresh_downloads")))
    assert [u.id for u in ctx.updates] == ["saved-1"]


# ---- inputs -----------------------------------------------------------------------------------------------

def test_string_inputs_coerced(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")
    record.args = {"xscale": "log"}
    out = figure_actions.customize_presentation(record, {
        "font_scale": "1.2", "title": "  Dose response  ", "subtitle": "", "legend": "below", "xscale": "linear",
        "xlim_min": "0.5", "xlim_max": "100", "series_0_filled": "false", "series_0_hex": "#aabbcc",
        "series_0_linewidth": "3", "series_1_marker": "square"})
    assert out["font_scale"] == 1.2 and out["title"] == "Dose response" and "subtitle" not in out
    assert out["legend"] == "below" and out["xscale"] == "linear" and out["xlim"] == [0.5, 100.0]
    assert out["series"][0] == {"color": "#AABBCC", "marker": "circle", "filled": False, "linewidth": 3.0}
    assert out["series"][1]["marker"] == "square" and out["series"][1]["color"] == record.revisions[0].series[1]["color"]
    for bad in ({"font_scale": "9"}, {"font_scale": "abc"}, {"legend": "left"}, {"xscale": "sqrt"}, {"xlim_min": "1"},
                {"xlim_min": "5", "xlim_max": "1"}, {"series_0_hex": "red"}, {"series_0_filled": "maybe"},
                {"series_0_linewidth": "9"}, {"series_0_marker": "heart"}, {"yscale": "log"}, {"series_9_color": "#000000"},
                {"nonsense": "1"}, {"series_0_hex": "#12345G"}):
        with pytest.raises(ValueError):
            figure_actions.customize_presentation(record, bad)


def test_invalid_input_changes_nothing(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")
    ctx = click()
    body = run(act(ctx, payload(record, font_scale="9")))
    assert body["type"] == figure_actions.MESSAGE and "0.8 and 1.6" in body["value"]
    assert not ctx.updates and not figure_actions._TASKS and figure_store.load(record.figure_id).state == "ready"
    assert not figure_actions._lock(record.figure_id).locked()


def test_text_inputs_are_capped_and_literal(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")
    out = figure_actions.customize_presentation(record, {"title": "$x$ " + "y" * 500})
    assert out["title"].startswith("$x$") and len(out["title"]) == 504  # kept as typed here; from_args caps in the tool
    theme_text = figure_actions.theme.Presentation.from_args(out).title
    assert len(theme_text) == 200


# ---- background redraw (mocked) ---------------------------------------------------------------------------

def gated(monkeypatch, record):
    """Replace replay by a function that waits for the test; returns (started, release)."""
    started, release = threading.Event(), threading.Event()
    rev = record.revisions[0]

    def slow(rec, presentation):
        started.set()
        assert release.wait(10)
        return figure_store.Revision(rev.folder, rev.files, presentation, rev.sha256, time.time(), rev.series, rev.text)

    monkeypatch.setattr(figure_actions, "replay", slow)
    monkeypatch.setattr(figure_store, "sources_unchanged", lambda r: True)
    monkeypatch.setitem(figure_actions.TOOLS, record.tool, lambda **kw: None)
    return started, release


def test_invoke_reply_under_3s(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")
    started, release = gated(monkeypatch, record)
    ctx = click(data=payload(record, title="Slow"))

    async def scenario():
        began = time.perf_counter()
        await bot.on_invoke(ctx, None)
        elapsed = time.perf_counter() - began
        done = all(t.done() for t in figure_actions._TASKS)
        release.set()
        await asyncio.gather(*figure_actions._TASKS)
        return elapsed, done

    elapsed, done_at_reply = run(scenario())
    assert elapsed < 3 and not done_at_reply
    reply = ctx.sent[0]
    assert reply.type == "invokeResponse" and reply.value.status == 200
    assert reply.value.body["type"] == figure_actions.CARD and "Updating figure…" in json.dumps(reply.value.body["value"], ensure_ascii=False)
    assert [u.id for u in ctx.updates] == ["msg-1"]  # the original message shows the busy card at once
    assert len(ctx.adapter.pushed) == 1 and "Revision 2" in json.dumps(ctx.adapter.pushed[0].attachments[0].content)


def test_concurrent_click_busy(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")
    started, release = gated(monkeypatch, record)
    first, second = click(), click()

    async def scenario():
        await figure_actions.handle(first, payload(record, title="One"))
        again = await figure_actions.handle(second, payload(record, title="Two"))
        refresh = await figure_actions.handle(click(), payload(record, "figure.refresh_downloads"))
        release.set()
        await asyncio.gather(*figure_actions._TASKS)
        return again, refresh

    again, refresh = run(scenario())
    assert "Already updating" in card_text(again) and "Already updating" in card_text(refresh)
    assert "Updating figure…" in card_text(refresh) and "Save PNG" in card_text(refresh)
    assert "Customize" not in card_text(refresh)
    assert not second.updates and len(first.adapter.pushed) == 1
    assert figure_store.load(record.figure_id).revision == 1 and not figure_actions._lock(record.figure_id).locked()
    assert figure_store.load(record.figure_id).revisions[1].presentation["title"] == "One"


def test_source_changed_refused(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")  # its recorded source file does not exist
    called = []
    monkeypatch.setattr(figure_actions, "replay", lambda *a: called.append(a))
    ctx = click()
    run(act(ctx, payload(record, title="x")))
    pushed = json.dumps(ctx.adapter.pushed[0].attachments[0].content, ensure_ascii=False)
    assert figure_actions.SOURCE_CHANGED in pushed and "Revision 1" in pushed and not called
    after = figure_store.load(record.figure_id)
    assert after.revision == 0 and after.state == "ready"


def test_failed_redraw_reverts_to_the_last_card(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")
    monkeypatch.setattr(figure_store, "sources_unchanged", lambda r: True)

    def boom(*a):
        raise RuntimeError("secret detail https://signed.example/x?sig=1")

    monkeypatch.setattr(figure_actions, "replay", boom)
    ctx = click()
    run(act(ctx, payload(record, title="x")))
    pushed = json.dumps(ctx.adapter.pushed[0].attachments[0].content, ensure_ascii=False)
    assert figure_actions.FAILED in pushed and "secret" not in pushed and "Revision 1" in pushed
    assert figure_store.load(record.figure_id).state == "ready" and not figure_actions._lock(record.figure_id).locked()


def test_submit_fallback_routes(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch)
    data = payload(record, "figure.refresh_downloads")
    ctx = click(kind="message", data=data)
    reached = []

    async def ai(context):
        reached.append(context)

    monkeypatch.setattr(bot, "_handle_message", ai)
    run(bot.on_message(ctx, None))
    assert not reached
    assert set(u.id for u in ctx.updates) == {"msg-1"} and not ctx.sent
    ctx = click("B", kind="message", data=data)
    run(bot.on_message(ctx, None))
    assert ctx.sent == [figure_actions.NOT_OWNER] and not ctx.updates
    # a message that only looks similar is not routed
    ctx = click(kind="message", data={"verb": "other.thing"})
    run(bot.on_message(ctx, None))
    assert reached == [ctx]  # only a verb starting "figure." is routed away from the normal message path


def test_invoke_unknown_action_is_a_message(bot, tmp_path, monkeypatch):  # noqa: F811
    ctx = click(data={"verb": "figure.explode", "figure_id": "a" * 32, "revision": 0})
    run(bot.on_invoke(ctx, None))
    reply = ctx.sent[0]
    assert reply.type == "invokeResponse" and reply.value.body["type"] == figure_actions.MESSAGE


# ---- real redraws -------------------------------------------------------------------------------------------

def test_customize_creates_revision_and_updates_message(bot, turn, files):  # noqa: F811
    record = real_record(bot, turn)
    old = record.revisions[0]
    ctx = click()
    body = run(act(ctx, payload(record, title="My title", subtitle="", xlabel="Dose (nM)", font_scale="1.2")))
    assert "Updating figure…" in card_text(body)
    again = figure_store.load(record.figure_id)
    assert again.revision == 1 and again.state == "ready" and set(again.revisions) == {0, 1}
    new = again.revisions[1]
    assert new.folder != old.folder and new.presentation["title"] == "My title" and new.presentation["font_scale"] == 1.2
    assert new.text["title"].replace("\n", " ") == "My title"
    final = json.dumps(ctx.adapter.pushed[0].attachments[0].content)
    assert ctx.adapter.pushed[0].id == "msg-1" and "Revision 2" in final and new.folder in final
    # the old revision's links still work
    for name in old.files.values():
        assert (DefaultConfig.ARTIFACT_ROOT / old.folder / name).is_file()
    old_url = figure_cards.figure_card(again)  # the new card links the new folder
    assert new.folder in json.dumps(old_url) and old.folder not in json.dumps(old_url)
    assert (DefaultConfig.ARTIFACT_ROOT / old.folder / old.files["data"]).read_bytes() == (
        DefaultConfig.ARTIFACT_ROOT / new.folder / new.files["data"]).read_bytes()
    # no scratch record of the replay is left behind
    folders = [p.name for p in (DefaultConfig.ARTIFACT_ROOT / "figures").iterdir()]
    assert sorted(folders) == sorted(m["figure_id"] for m in turn.figure_meta.values())


def test_reset_uses_original(bot, turn, files):  # noqa: F811
    record = real_record(bot, turn)
    run(act(click(), payload(record, title="Changed", xscale="linear")))
    record = figure_store.load(record.figure_id)
    assert record.revisions[1].presentation["xscale"] == "linear" and record.revision == 1
    ctx = click()
    body = run(act(ctx, payload(record, "figure.reset")))
    assert "Updating figure…" in card_text(body)
    after = figure_store.load(record.figure_id)
    assert after.revision == 2
    assert after.revisions[2].presentation == record.presentation_original
    assert "xscale" not in after.revisions[2].presentation and "title" not in after.revisions[2].presentation
    assert after.revisions[2].text == record.revisions[0].text


def test_series_customize_figure_only(bot, turn, files):  # noqa: F811
    record = real_record(bot, turn)
    series = record.revisions[0].series
    assert series, "the figure exposes its series"
    from skills.prism_data_table import data_table as dt

    registry = turn.uploads / dt.STYLE_FILE
    before = digest(registry)
    turn.plots.clear()
    bot.tool_plot_fit_parameters(max_relative_se=None)
    other = figure_store.load(list(turn.figure_meta.values())[-1]["figure_id"])
    other_before = digest(DefaultConfig.ARTIFACT_ROOT / "figures" / other.figure_id / "spec.json")
    ctx = click()
    run(act(ctx, payload(record, series_0_hex="#112233", series_0_marker="square")))
    after = figure_store.load(record.figure_id)
    assert after.revision == 1
    style = after.revisions[1].presentation["series"]
    assert list(style) and next(iter(style.values()))["color"] == "#112233"
    assert next(iter(style.values()))["marker"] == "square"
    assert after.revisions[1].series[0]["color"] == "#112233"  # the redrawn figure shows it
    assert digest(registry) == before  # the styles registry is never written by an override
    assert digest(DefaultConfig.ARTIFACT_ROOT / "figures" / other.figure_id / "spec.json") == other_before
    # a second Customize that leaves series alone keeps the earlier override
    run(act(click(), payload(after, title="Again")))
    third = figure_store.load(record.figure_id)
    assert third.revision == 2 and third.revisions[2].series[0]["color"] == "#112233"


def test_source_changed_after_real_redraw_refused(bot, turn, files):  # noqa: F811
    record = real_record(bot, turn)
    source = turn.uploads / files[0].name
    source.write_bytes(source.read_bytes() + b" ")
    ctx = click()
    run(act(ctx, payload(record, title="x")))
    assert figure_actions.SOURCE_CHANGED in json.dumps(ctx.adapter.pushed[0].attachments[0].content, ensure_ascii=False)
    assert figure_store.load(record.figure_id).revision == 0


# ---- fix round 1 --------------------------------------------------------------------------------------------

def fast_replay(monkeypatch, record):
    rev = record.revisions[0]
    monkeypatch.setattr(figure_actions, "replay", lambda rec, pres: figure_store.Revision(
        rev.folder, rev.files, pres, rev.sha256, time.time(), rev.series, rev.text))
    monkeypatch.setattr(figure_store, "sources_unchanged", lambda r: True)
    monkeypatch.setitem(figure_actions.TOOLS, record.tool, lambda **kw: None)


def test_failed_push_then_refresh_recovers_the_card(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")
    fast_replay(monkeypatch, record)
    ctx = click()

    async def broken(identity, activity, callback):
        raise RuntimeError("no claims")

    ctx.adapter.continue_conversation_with_claims = broken
    run(act(ctx, payload(record, title="x")))
    assert figure_store.load(record.figure_id).revision == 1  # the redraw worked; only the push failed
    again = click()  # the message still shows the busy card, whose Refresh carries revision 0
    body = run(act(again, payload(record, "figure.refresh_downloads")))
    text = card_text(body)
    assert "Save PNG" in text and "Revision 2" in text and "Updating figure" not in text
    assert [u.id for u in again.updates] == ["msg-1"]
    assert "Revision 2" in json.dumps(again.updates[0].attachments[0].content, ensure_ascii=False)


def test_non_owner_checks_come_before_stale_and_busy(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, "A", revision=2, tool="plot_data_table")
    ctx = click("B")
    body = run(act(ctx, {**payload(record, "figure.refresh_downloads"), "revision": 0}))
    assert body["value"] == figure_actions.NOT_OWNER and "exp=" not in json.dumps(body) and not ctx.updates
    lock = figure_actions._lock(record.figure_id)

    async def held():
        await lock.acquire()
        try:
            return await figure_actions.handle(click("B"), payload(record, "figure.customize", title="x"))
        finally:
            lock.release()

    body = run(held())
    assert body["value"] == figure_actions.NOT_OWNER and "exp=" not in json.dumps(body)


def test_same_data_guard_refuses_changed_data(bot, turn, files):  # noqa: F811
    record = real_record(bot, turn)
    old = record.revisions[0]
    csv = DefaultConfig.ARTIFACT_ROOT / old.folder / old.files["data"]
    csv.write_bytes(csv.read_bytes() + b"1,2,3\n")  # the stored data no longer matches what a redraw produces
    before = {p.name for p in DefaultConfig.ARTIFACT_ROOT.iterdir()}
    ctx = click()
    run(act(ctx, payload(record, title="x")))
    pushed = json.dumps(ctx.adapter.pushed[0].attachments[0].content, ensure_ascii=False)
    assert "different data" in pushed and "Revision 1" in pushed
    after = figure_store.load(record.figure_id)
    assert after.revision == 0 and after.state == "ready"
    assert {p.name for p in DefaultConfig.ARTIFACT_ROOT.iterdir()} == before  # the replay folder is gone


def test_colour_only_change_keeps_the_scatter_marker(bot, turn, files):  # noqa: F811
    record = real_record(bot, turn)
    series = record.revisions[0].series
    assert series[1]["marker"] == "square"  # plot_data_table draws its second series with "s"
    _, inputs = _inputs(figure_cards.figure_card(record))
    assert {i["id"]: i for i in inputs}["series_1_marker"]["value"] == "square"
    run(act(click(), payload(record, series_1_hex="#112233")))
    after = figure_store.load(record.figure_id)
    assert after.revision == 1
    new = after.revisions[1].series[1]
    assert new["color"] == "#112233" and new["marker"] == "square"


def test_submit_path_updates_the_message_once(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")  # its source is missing: a fast refusal
    ctx = click(kind="message", data=payload(record, title="x"))

    async def scenario():
        await bot.on_message(ctx, None)
        await asyncio.gather(*figure_actions._TASKS)

    run(scenario())
    assert len(ctx.updates) == 1 and "Updating figure" in json.dumps(ctx.updates[0].attachments[0].content, ensure_ascii=False)
    assert len(ctx.adapter.pushed) == 1
    ctx = click(kind="message", data=payload(record, "figure.refresh_downloads"))
    run(bot.on_message(ctx, None))
    assert len(ctx.updates) == 1


# ---- restyle from chat (Task 9) -----------------------------------------------------------------------------

def test_restyle_keeps_the_data_and_adds_a_revision(bot, turn, files):  # noqa: F811
    record = real_record(bot, turn)
    old = record.revisions[0]
    before = (DefaultConfig.ARTIFACT_ROOT / old.folder / old.files["data"]).read_bytes()
    after = figure_actions.restyle(record.figure_id, {"title": "jTC CD45 KO vs Parental", "legend": "below"})
    assert after.revision == 1 and after.state == "ready"
    new = after.revisions[1]
    assert (DefaultConfig.ARTIFACT_ROOT / new.folder / new.files["data"]).read_bytes() == before
    assert new.presentation["title"] == "jTC CD45 KO vs Parental" and new.presentation["legend"] == "below"
    assert [s["label"] for s in new.series] == [s["label"] for s in old.series]  # the same series are shown
    assert figure_store.load(record.figure_id).revision == 1  # saved


def test_restyle_refuses_changed_source_and_bad_presentation(bot, tmp_path, monkeypatch):  # noqa: F811
    record = stored(tmp_path, monkeypatch, tool="plot_data_table")  # its recorded source file does not exist
    with pytest.raises(figure_actions.ReplayError, match="source file changed"):
        figure_actions.restyle(record.figure_id, {"title": "x"})
    monkeypatch.setattr(figure_store, "sources_unchanged", lambda r: True)
    with pytest.raises(ValueError):
        figure_actions.restyle(record.figure_id, {"font_scale": 9})
    after = figure_store.load(record.figure_id)
    assert after.revision == 0 and after.state == "ready"
    with pytest.raises(figure_actions.ReplayError):
        figure_actions.restyle("f" * 32, {"title": "x"})


def last_figure(bot, turn):  # noqa: F811
    """A plotting call that draws exactly one figure, and its record."""
    turn.plots.clear()
    bot.tool_plot_fit_parameters(max_relative_se=None, panel_by=None)
    ids = [m["figure_id"] for m in turn.figure_meta.values()]
    figure = bot._latest_figure(turn.owner)
    assert figure.figure_id == ids[-1] and [f.figure_id for f in bot._last_call_figures(turn.owner)] == [ids[-1]]
    return figure


def call_figures(bot, turn):  # noqa: F811
    """A plot_data_table call that draws several figures (one per panel group), and their records."""
    bot.tool_plot_data_table()
    figures = [figure_store.load(m["figure_id"]) for m in turn.figure_meta.values()]
    assert len(figures) >= 2
    return figures


def _chat_ctx(turn):
    ctx = click(kind="message")
    ctx.activity.text = "change the title"
    return ctx


def test_restyle_tool_updates_the_same_card(bot, turn, files):  # noqa: F811
    record = last_figure(bot, turn)
    record.message = {"activity_id": "card-7"}
    figure_store.save(record)
    turn.plots.clear()  # the figure was delivered in an earlier turn
    reply = bot.tool_restyle_figure(title="New title")
    assert reply.startswith("Updated the figure in place") and "(revision 2)" in reply
    ctx = _chat_ctx(turn)
    run(bot._deliver_restyled(ctx))
    assert [u.id for u in ctx.updates] == ["card-7"] and not ctx.sent and not turn.plots
    assert "New title" in json.dumps(ctx.updates[0].attachments[0].content, ensure_ascii=False)
    after = figure_store.load(record.figure_id)
    assert after.revision == 1 and after.revisions[1].presentation["title"] == "New title"


def test_restyle_tool_sends_a_new_card_without_a_stored_message(bot, turn, files):  # noqa: F811
    record = last_figure(bot, turn)
    turn.plots.clear()
    reply = bot.tool_restyle_figure(legend="below")
    assert "Sent as a new card because the earlier card could not be updated." in reply
    assert len(turn.plots) == 1 and turn.figure_meta[turn.plots[0].name]["figure_id"] == record.figure_id
    ctx = _chat_ctx(turn)
    run(bot._deliver_restyled(ctx))
    assert not ctx.updates


def test_restyle_tool_falls_back_when_the_update_fails(bot, turn, files):  # noqa: F811
    record = last_figure(bot, turn)
    record.message = {"activity_id": "card-7"}
    figure_store.save(record)
    turn.plots.clear()
    bot.tool_restyle_figure(title="Again")
    ctx = _chat_ctx(turn)

    async def refused(activity):
        raise RuntimeError("no update")

    ctx.update_activity = refused
    run(bot._deliver_restyled(ctx))
    assert any("Sent as a new card because the earlier card could not be updated." in str(m) for m in ctx.sent)
    assert len(turn.plots) == 1 and turn.figure_meta[turn.plots[0].name]["figure_id"] == record.figure_id


def test_restyle_tool_refusals_change_nothing(bot, turn, files):  # noqa: F811
    assert "no figure" in bot.tool_restyle_figure(title="x").lower()
    record = last_figure(bot, turn)
    turn.plots.clear()
    assert "Name what to change" in bot.tool_restyle_figure()
    assert "below" in bot.tool_restyle_figure(legend="left")
    assert "not available" in bot.tool_restyle_figure(xscale="log")  # a fit-parameter chart has no X scale option
    record.state, record.state_since = "updating", time.time()
    figure_store.save(record)
    assert figure_actions.BUSY in bot.tool_restyle_figure(title="x")
    after = figure_store.load(record.figure_id)
    assert after.revision == 0 and not turn.plots


# ---- fix round 1: every figure of the call, ownership ------------------------------------------------------

def test_restyle_tool_restyles_every_figure_of_the_call(bot, turn, files):  # noqa: F811
    figures = call_figures(bot, turn)
    for number, figure in enumerate(figures):
        figure.message = {"activity_id": f"card-{number}"}
        figure_store.save(figure)
    foreign = copy.deepcopy(figures[0])  # same call, another owner: never touched
    foreign.figure_id, foreign.owner, foreign.message = "d" * 32, "someone-else", {"activity_id": "their-card"}
    figure_store.save(foreign)
    turn.plots.clear()
    reply = bot.tool_restyle_figure(legend="below")
    assert reply == f"Updated {len(figures)} figures in place."
    for figure in figures:
        after = figure_store.load(figure.figure_id)
        assert after.revision == 1 and after.revisions[1].presentation["legend"] == "below"
        old, new = after.revisions[0], after.revisions[1]
        assert (DefaultConfig.ARTIFACT_ROOT / old.folder / old.files["data"]).read_bytes() == (
            DefaultConfig.ARTIFACT_ROOT / new.folder / new.files["data"]).read_bytes()
    assert sorted(turn.restyled) == sorted(f.figure_id for f in figures)
    assert figure_store.load(foreign.figure_id).revision == 0
    ctx = _chat_ctx(turn)
    run(bot._deliver_restyled(ctx))
    assert sorted(u.id for u in ctx.updates) == sorted(f"card-{n}" for n in range(len(figures))) and not ctx.sent


def test_restyle_tool_names_the_figures_sent_as_new_cards(bot, turn, files):  # noqa: F811
    figures = call_figures(bot, turn)
    figures[0].message = {"activity_id": "card-0"}
    figure_store.save(figures[0])
    turn.plots.clear()
    reply = bot.tool_restyle_figure(title="T")
    rest = len(figures) - 1
    assert reply.startswith("Updated 1 figure in place.")
    assert (f"Restyled {rest} more figures. Sent as new cards because the earlier cards could not be updated."
            if rest > 1 else "Restyled 1 more figure. " + bot.RESTYLE_NEW_CARD) in reply
    assert turn.restyled == [figures[0].figure_id] and len(turn.plots) == rest


def test_one_refused_figure_leaves_every_figure_of_the_call_unchanged(bot, turn, files):  # noqa: F811
    figures = call_figures(bot, turn)
    last = figures[-1].revisions[0]
    csv = DefaultConfig.ARTIFACT_ROOT / last.folder / last.files["data"]
    csv.write_bytes(csv.read_bytes() + b"1,2,3\n")  # its redraw would show different data
    turn.plots.clear()
    before = {p.name for p in DefaultConfig.ARTIFACT_ROOT.iterdir()}
    reply = bot.tool_restyle_figure(title="T")
    assert "different data" in reply
    for figure in figures:
        after = figure_store.load(figure.figure_id)
        assert after.revision == 0 and after.state == "ready"
    assert {p.name for p in DefaultConfig.ARTIFACT_ROOT.iterdir()} == before  # no redrawn folder is left
    assert not turn.restyled and not turn.plots


def test_other_owners_figures_are_never_selected_or_updated(bot, turn, files):  # noqa: F811
    from bot_storage import TurnFiles

    mine = last_figure(bot, turn)
    foreign = copy.deepcopy(mine)
    foreign.figure_id, foreign.owner, foreign.created = "d" * 32, "someone-else", time.time() + 100
    foreign.message = {"activity_id": "their-card"}
    figure_store.save(foreign)
    assert bot._latest_figure(turn.owner).figure_id == mine.figure_id
    assert [f.figure_id for f in bot._last_call_figures(turn.owner)] == [mine.figure_id]
    token = bot.turn_files.set(TurnFiles("stranger"))
    try:
        assert "There is no figure to change yet" in bot.tool_restyle_figure(title="x")
    finally:
        bot.turn_files.reset(token)
    turn.plots.clear()
    turn.restyled.append(foreign.figure_id)  # a foreign id in the queue is skipped
    ctx = _chat_ctx(turn)
    run(bot._deliver_restyled(ctx))
    assert not ctx.updates and not ctx.sent
    assert figure_store.load(foreign.figure_id).revision == 0
