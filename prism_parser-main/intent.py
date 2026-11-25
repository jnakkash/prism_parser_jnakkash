"""What the user wants this turn, and the evidence that would show the bot actually did it."""

import json
import os
import re
from contextvars import ContextVar

INTENTS = ("explain", "inspect", "edit_metadata", "inventory", "plot_raw", "plot_params", "fit_table",
           "table_image", "formal_review", "other")

# The classified intent of the turn in progress; render_table_image refuses unless it is "table_image".
TURN_INTENT: ContextVar[str] = ContextVar("prism_turn_intent", default="other")

_PROMPT = (
    "Classify the user's latest message for a Prism data bot. Use the recent messages to tell a request to MAKE "
    "something from a question ABOUT something already shown.\n"
    "explain: asks what something means or how it works; no new output is wanted.\n"
    "inspect: wants files combined into one table, or the data shown.\n"
    "edit_metadata: gives or corrects labels, molecules, donors or other metadata to store.\n"
    "inventory: wants the list of groups or of datasets missing an assignment.\n"
    "plot_raw: wants a plot of raw measurements, optionally with saved fitted curves.\n"
    "plot_params: wants a chart of fitted parameters such as IC50 or EC50 by group.\n"
    "fit_table: wants the table of fitted parameters or of ICx/ECx levels (IC10, IC90, ...).\n"
    "table_image: explicitly asks for a table as an image or a figure (not merely a table, a summary or a CSV).\n"
    "formal_review: wants group or exclusion review, confirmation, or pooled/aggregated statistics.\n"
    "other: anything else, including listing files and general questions.\n"
    'Reply with JSON only: {"intent": "<one of the words above>"}.'
)

# intent -> (tool that must succeed, what the correction tells the model to call)
_TOOL = {"inspect": "build_data_table", "edit_metadata": "edit_data_table", "inventory": "build_data_table",
         "plot_raw": "plot_data_table", "plot_params": "plot_fit_parameters", "fit_table": "build_fit_table",
         "table_image": "render_table_image", "formal_review": "review_prism_fits"}
# other tools that also deliver the intent; a restyle of the figure just shown is the plot the user asked for
_ALSO = {"fit_table": {"build_ecx_table"}, "plot_params": {"plot_table", "restyle_figure"},
         "plot_raw": {"restyle_figure"}, "table_image": {"restyle_figure"}}
_ACTION = {"inspect": "combine the files and show the data", "edit_metadata": "store the metadata the user gave",
           "inventory": "list the groups or the missing assignments", "plot_raw": "make the plot",
           "plot_params": "make the fit-parameter chart", "fit_table": "build the fit-parameter table",
           "table_image": "draw the table as an image", "formal_review": "prepare the review"}


def classify(user_text: str, history: list, client, deployment: str) -> str:
    """One small model call. Any failure returns "other", which enforces nothing."""
    if os.environ.get("PRISM_INTENT") == "off":
        return "other"
    recent = [{"role": m["role"], "text": str(m["content"])[:300]} for m in history[-6:]
              if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
    try:
        response = client.responses.create(
            model=deployment, instructions=_PROMPT, reasoning={"effort": "low"},
            input=[{"role": "user", "content": json.dumps({"recent": recent, "message": user_text})}])
        match = re.search(r'"intent"\s*:\s*"(\w+)"', response.output_text or "")
        return match.group(1) if match and match.group(1) in INTENTS else "other"
    except Exception:
        return "other"


def satisfied(intent: str, executed: list) -> bool:
    """Did a call of the required tool succeed? ``executed`` holds (tool name, args, ToolEvidence) triples."""
    tool = _TOOL.get(intent)
    if tool is None:
        return True
    for name, args, evidence in executed:
        if name == "restyle_figure" and name in _ALSO.get(intent, ()):
            return True  # even refused: its reason is the answer, and a correction would redraw a duplicate
        if name not in {tool, *_ALSO.get(intent, ())} or evidence.status == "failed":
            continue
        if intent == "inventory" and (args or {}).get("show") not in ("groups", "missing"):
            continue
        if intent == "plot_raw" and not evidence.figures:
            continue
        if intent in ("plot_params", "table_image") and not evidence.figures:
            continue
        return True
    return False


def correction(intent: str, executed: list) -> str:
    failed = [e for _, _, e in executed if e.status == "failed"]
    reason = f" The last error was: {failed[-1].errors[-1][:200]}." if failed and failed[-1].errors else ""
    return (f"The user asked you to {_ACTION[intent]}, and no successful {_TOOL[intent]} call has run in this turn.{reason} "
            f"Call {_TOOL[intent]} now using the current file selection and stored metadata. If a prerequisite is "
            "missing, prepare it first (for a table, call build_data_table with the user's files). Ask the user "
            "only for something the tools cannot resolve.")


def unmet_note(intent: str, executed: list) -> str:
    failed = [e for _, _, e in executed if e.status == "failed" and e.errors]
    detail = f" Last error: {failed[-1].errors[-1][:200]}" if failed else ""
    return f"\n\n_Not completed: I could not {_ACTION[intent]} in this turn.{detail}_"
