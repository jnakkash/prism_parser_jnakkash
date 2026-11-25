"""Structured evidence of what a tool call did, so the agent never infers success from text."""

import json
import re
from dataclasses import asdict, dataclass, field

from bot_storage import turn_files


@dataclass
class ToolEvidence:
    operation: str
    status: str  # ok | partial | failed
    revision: str | None = None  # dataset revision the result was built from
    observations: int | None = None
    curves: int | None = None
    figures: int = 0  # validated PNGs queued for the user (never inferred from text)
    artifacts: list = field(default_factory=list)  # CSV or PNG file names
    warnings: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    queued: int | None = None
    delivered: int | None = None  # filled by the delivery step when known
    details: dict = field(default_factory=dict)  # operation specific, e.g. matched/updated/show


def record(evidence: ToolEvidence) -> ToolEvidence:
    """Attach evidence to the current turn. Outside a turn (tests, CLI) nothing is stored."""
    turn = turn_files.get()
    if turn is not None:
        turn.evidence.append(evidence)
    return evidence


def drain() -> list:
    turn = turn_files.get()
    if turn is None:
        return []
    taken, turn.evidence[:] = list(turn.evidence), []
    return taken


_FAILED_TEXT = re.compile(r"^(Error executing |Unknown tool)", re.M)
_FIGURE_LINE = re.compile(r"\*\*Figure status: (ok|partial|failed)", re.I)


def from_legacy(operation: str, text: str) -> ToolEvidence:
    """Adapter for tools that record no evidence: only explicit status lines count, never file names."""
    text = str(text)
    figure = _FIGURE_LINE.search(text)
    if _FAILED_TEXT.search(text) or (figure and figure.group(1).lower() == "failed"):
        return ToolEvidence(operation, "failed", errors=[text[:300]])
    if figure:
        return ToolEvidence(operation, figure.group(1).lower(), figures=1)
    return ToolEvidence(operation, "ok")


def figure_count(evidence) -> int:
    return sum(e.figures for e in evidence if e.status != "failed")


def to_json(evidence: ToolEvidence, text: str) -> str:
    """The model sees one consistent JSON document: the evidence, then the Markdown the user will get."""
    return json.dumps({"evidence": asdict(evidence), "text": str(text)}, default=str)
