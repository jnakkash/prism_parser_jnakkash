"""A table is a CSV unless the user explicitly asks for an image of it."""

from types import SimpleNamespace

import pandas as pd
import pytest

import intent
from skills.prism_data_table import data_table as dt
from skills.prism_plotting import plotting as pl
from test_agent_output_claims import _client, _reply, ai_agent  # noqa: F401
from test_fit_parameters import files  # noqa: F401
from test_hardening import bot  # noqa: F401
from test_library_bot_integration import _upload
from test_prism_skills import _docs


class Asked:
    """Set the classified intent of the turn for the duration of a block."""

    def __init__(self, value):
        self.value = value

    def __enter__(self):
        self.token = intent.TURN_INTENT.set(self.value)

    def __exit__(self, *exc):
        intent.TURN_INTENT.reset(self.token)


def _turn(bot, files):  # noqa: F811
    for path in files:
        turn = _upload(bot, path)
    token = bot.turn_files.set(turn)
    bot.tool_build_data_table([p.name for p in files])
    return turn, token


def test_refuses_without_the_table_image_intent(bot, files):  # noqa: F811
    turn, token = _turn(bot, files)
    try:
        exports, plots = len(turn.exports), len(turn.plots)
        with Asked("fit_table"):
            text = bot.tool_render_table_image(source="fits")
    finally:
        bot.turn_files.reset(token)
    assert "Tables come as CSV" in text and "table figure or image" in text
    assert (len(turn.exports), len(turn.plots)) == (exports, plots)
    assert turn.evidence[-1].operation == "render_table_image" and turn.evidence[-1].status == "failed"


def test_draws_the_image_and_attaches_the_csv_when_asked(bot, files):  # noqa: F811
    turn, token = _turn(bot, files)
    try:
        exports = len(turn.exports)
        with Asked("table_image"):
            fits = bot.tool_render_table_image(source="fits", parameter="IC50")
            ecx = bot.tool_render_table_image(source="ecx", ecx_levels=[10, 90])
        csvs = [pd.read_csv(p) for p in turn.exports[exports:]]
    finally:
        bot.turn_files.reset(token)
    assert "Figure status: ok" in fits and "Figure status: ok" in ecx and len(turn.plots) == 2
    assert len(csvs) == 2 and len(csvs[0]) == 12 and len(csvs[1]) == 24  # full precision, every row
    assert csvs[0].IC50.iloc[0] == pytest.approx(0.1)
    assert "CSV" in fits and turn.evidence[-1].figures == 1


def test_digits_are_two_or_three(files):  # noqa: F811
    docs = _docs(files)
    frame = dt.ecx_table(dt.build(docs), docs, [10])
    assert frame.x.iloc[0] == pytest.approx(0.1 / 9)
    assert dt.ecx_preview(frame, digits=3)["calculated x"].iloc[0] == "0.0111"
    assert dt.ecx_preview(frame, digits=2)["calculated x"].iloc[0] == "0.011"
    fits = dt.fit_table(dt.build(docs), docs)
    assert dt.fit_preview(fits, "IC50", digits=2)["R²"].iloc[0] == dt.sig(fits.r2.iloc[0], 2)


def test_bad_digits_draw_nothing(bot, files):  # noqa: F811
    turn, token = _turn(bot, files)
    try:
        with Asked("table_image"):
            text = bot.tool_render_table_image(source="fits", digits=4)
    finally:
        bot.turn_files.reset(token)
    assert "digits must be 2 or 3" in text and not turn.plots and turn.evidence[-1].status == "failed"


def test_rows_beyond_max_rows_are_reported_and_kept_in_the_csv(bot, files):  # noqa: F811
    turn, token = _turn(bot, files)
    try:
        exports = len(turn.exports)
        with Asked("table_image"):
            text = bot.tool_render_table_image(source="fits", max_rows=5)
        csv = pd.read_csv(turn.exports[exports])
    finally:
        bot.turn_files.reset(token)
    assert "7 rows omitted from the image; all rows are in the CSV." in text and len(csv) == 12


def test_table_image_draws_a_valid_png(tmp_path):
    frame = pd.DataFrame({"file": ["a.prism"] * 3, "IC50": ["0.1", "1", "10"]})
    result = pl.table_image(frame, tmp_path, title="IC50 of saved fits", max_rows=2)
    assert result.status == "ok" and pl.valid_png(result.png_paths[0]) and result.raw_points == 2
    assert "1 rows omitted from the image; all rows are in the CSV." in result.warnings
    assert pl.table_image(frame.iloc[0:0], tmp_path, title="t").status == "failed"


def test_the_classifier_knows_the_table_image_intent(monkeypatch):
    monkeypatch.delenv("PRISM_INTENT", raising=False)  # conftest turns the classifier off
    assert "table_image" in intent.INTENTS and "table_image:" in intent._PROMPT
    stub = SimpleNamespace(responses=SimpleNamespace(
        create=lambda **kw: SimpleNamespace(output_text='{"intent": "table_image"}')))
    assert intent.classify("make that table a figure", [], stub, "m") == "table_image"
    done = [("render_table_image", {}, SimpleNamespace(status="ok", figures=1))]
    none = [("render_table_image", {}, SimpleNamespace(status="ok", figures=0))]
    assert intent.satisfied("table_image", done) and not intent.satisfied("table_image", none)


def test_the_system_prompt_states_the_new_table_rule(ai_agent):  # noqa: F811
    prompt = ai_agent.SYSTEM_PROMPT
    assert "never rendered as an image" not in prompt and "render_table_image" in prompt
    assert "explicitly asks" in prompt


def test_the_turn_intent_reaches_the_tools(ai_agent, monkeypatch):  # noqa: F811
    seen = []
    replies = iter([_reply(tool="list_files"), _reply("done")])
    monkeypatch.setattr(ai_agent, "_get_client", lambda: _client(lambda **kw: next(replies)))
    monkeypatch.setattr(ai_agent, "_classify", lambda *a: "table_image")
    monkeypatch.setattr(ai_agent.intent_module, "satisfied", lambda *a: True)
    token = intent.TURN_INTENT.set("other")
    try:
        ai_agent.process_message("make that table a figure", [],
                                 {"list_files": lambda **kw: seen.append(intent.TURN_INTENT.get()) or "ok"})
    finally:
        intent.TURN_INTENT.reset(token)
    assert seen == ["table_image"]


def test_matrix_csv_keeps_full_precision_while_the_image_is_rounded(bot, files, monkeypatch):  # noqa: F811
    real = dt.fit_table

    def odd(table, documents):
        fits = real(table, documents)
        fits.loc[fits.index[0], "IC50"] = 0.123456
        return fits

    monkeypatch.setattr(dt, "fit_table", odd)
    turn, token = _turn(bot, files)
    try:
        exports = len(turn.exports)
        with Asked("table_image"):
            text = bot.tool_render_table_image(source="fits", layout="matrix", digits=2)
        csv = pd.read_csv(turn.exports[exports], dtype=str)
    finally:
        bot.turn_files.reset(token)
    assert "Figure status: ok" in text and "0.123456" in csv.to_string() and "0.12 " not in csv.to_string()
    fits = odd(dt.build(_docs(files)), _docs(files))
    assert "0.123456" in dt.fit_matrix(fits, "IC50", digits=None)[files[0].name].to_string()
    rounded = dt.fit_matrix(fits, "IC50", digits=2)[files[0].name].to_string()
    assert "0.12" in rounded and "0.123456" not in rounded
