"""The agent must not report a generated file unless a tool ran in that turn."""

import json
from types import SimpleNamespace

import pytest

from test_hardening import bot  # noqa: F401  (sets the environment before ai_agent is imported)


@pytest.fixture
def ai_agent(bot):  # noqa: F811
    import sys

    loaded = "ai_agent" in sys.modules
    import ai_agent as module

    yield module
    if not loaded:  # test_hardening checks import-time defaults, so leave the module unimported
        sys.modules.pop("ai_agent", None)


def _reply(content=None, tool=None):
    """A Responses API result: text, or one function_call item."""
    if tool:
        call = SimpleNamespace(type="function_call", call_id="call-1", name=tool,
                               arguments=json.dumps({"filename": "a.prism"}))
        return SimpleNamespace(output=[call], output_text="")
    return SimpleNamespace(output=[SimpleNamespace(type="message")], output_text=content or "")


def _client(create):
    return SimpleNamespace(responses=SimpleNamespace(create=create))


def test_claimed_chart_without_tool_call_gets_one_corrective_round(ai_agent, monkeypatch):
    # Live replay: "and a bar chart of its parameters" got "Generated ... summary_x.png" with no tool call.
    replies = iter([
        _reply("Generated the parameter chart.\n\nGenerated:\n- summary_a.png\nUse the download card."),
        _reply(tool="list_files"),
        _reply("Here is the chart from the tool."),
    ])
    sent = []
    client = _client(lambda **kw: sent.append(kw["input"][-1]) or next(replies))
    monkeypatch.setattr(ai_agent, "_get_client", lambda: client)
    called = []
    text, _ = ai_agent.process_message("and a bar chart of its parameters", [], {"list_files": lambda **kw: called.append(kw) or "ok"})
    assert called and text == "Here is the chart from the tool."
    assert sent[1]["role"] == "system" and "no tool ran" in sent[1]["content"]


def test_plain_answer_without_tools_is_unchanged(ai_agent, monkeypatch):
    replies = iter([_reply("A Prism file is a ZIP archive of tables and analyses.")])
    client = _client(lambda **kw: next(replies))
    monkeypatch.setattr(ai_agent, "_get_client", lambda: client)
    text, _ = ai_agent.process_message("what is a prism file?", [], {})
    assert text.startswith("A Prism file")


def test_prompt_carries_the_routing_rules(ai_agent):
    prompt = ai_agent.SYSTEM_PROMPT
    for phrase in ("Never use a project convention", "One request, one figure set", "call restyle_figure",
                   "A vignette is one figure per method",
                   "build_fit_table for the molecule matrix (text and CSV; a table image only when the user "
                   "explicitly asks for an image)"):
        assert phrase in prompt
    schema = next(t["function"] for t in ai_agent.TOOLS if t["function"]["name"] == "restyle_figure")
    assert set(schema["parameters"]["properties"]) == {
        "title", "subtitle", "caption", "xlabel", "ylabel", "legend", "xscale", "yscale", "font_scale"}
    assert not schema["parameters"]["required"]


@pytest.mark.parametrize("status", ["ok", "failed"])
@pytest.mark.parametrize("intent", ["plot_raw", "plot_params", "table_image"])
def test_a_restyle_satisfies_a_plot_intent_without_a_correction_round(ai_agent, monkeypatch, intent, status):
    # "Change the title" classified as a plot request must not be pushed into a second plotting call.
    import tool_evidence as te
    from bot_storage import TurnFiles, turn_files

    replies = iter([_reply(tool="restyle_figure"), _reply("Updated the figure in place (revision 2).")])
    sent = []
    client = _client(lambda **kw: sent.append(list(kw["input"])) or next(replies))
    monkeypatch.setattr(ai_agent, "_get_client", lambda: client)
    monkeypatch.setattr(ai_agent, "_classify", lambda *a: intent)

    def restyle(**kw):
        # a refused restyle (e.g. "not available") is answered by its reason, never by a new figure
        te.record(te.ToolEvidence("restyle_figure", status, figures=int(status == "ok")))
        return "Updated the figure in place (revision 2)."

    token = turn_files.set(TurnFiles("owner"))
    try:
        text, _ = ai_agent.process_message("change the title to X", [], {"restyle_figure": restyle})
    finally:
        turn_files.reset(token)
    assert text == "Updated the figure in place (revision 2)."
    assert len(sent) == 2  # no correction round
    assert not any(isinstance(m, dict) and m.get("role") == "system" for m in sent[-1])


def test_only_figure_intents_accept_a_restyle():
    import intent
    import tool_evidence as te

    refused = [("restyle_figure", {}, te.ToolEvidence("restyle_figure", "failed", errors=["not available"]))]
    assert all(intent.satisfied(i, refused) for i in ("plot_raw", "plot_params", "table_image"))
    assert not any(intent.satisfied(i, refused) for i in ("fit_table", "inspect", "edit_metadata", "formal_review"))
