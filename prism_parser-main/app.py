# app.py
"""
Prism Parser Agent — Microsoft 365 Agents SDK
===============================================

Main application module for the Prism Parser bot.

This file wires together:
  • The **Microsoft 365 Agents SDK** (AgentApplication, TurnState, CloudAdapter)
  • The **prism_extractor** parsing pipeline (PrismParser → PrismDoc)
  • An **Azure OpenAI function-calling agent** (ai_agent.py) that uses gpt-5.6-sol
    to interpret natural-language queries and invoke tool functions
  • An **aiohttp web server** (start_server.py) exposing /api/messages

Architecture
------------
Inbound messages arrive via the Bot Framework protocol, are dispatched by
AgentApplication to the ``on_message`` handler, which:

  1. Attempts to route through the AI agent (``ai_agent.process_message``),
     which calls Azure OpenAI with a balanced two-mode system prompt.
     The model either answers conversationally or invokes one of the 20
     tool functions defined in ``TOOL_REGISTRY`` via function calling.
  2. If the AI agent is unavailable (misconfigured, network error),
     falls back to a legacy if/elif slash-command router.

Tool functions (``tool_*``) are pure-string helpers shared by both the
AI agent and the legacy router.  Each accepts parsed arguments and returns
markdown-formatted text ready for ``send_activity()``.

Chat history is maintained per-conversation in a module-level dict
(``_CHAT_HISTORIES``) to give the AI multi-turn context.

Tool Functions (20)
-------------------
  list_files, parse_file, get_metadata, list_tables, show_table,
  show_long_format, list_analyses, show_results, show_analysis_summary,
  export_data, analyze_file, list_raw_datasets, show_raw_dataset,
  show_source_code, plot_raw, plot_fitted, plot_summary,
  export_analyses, export_long, merge_files
"""

# Note 1: Python's standard library is a collection of modules built into every Python
# installation. You import them by name without installing anything extra.

import asyncio  # Standard library — needed to offload sync AI calls to a thread.
# Note 2: asyncio implements Python's event loop for asynchronous (non-blocking) I/O.
# When code is marked "async", Python can pause it while waiting for I/O (network,
# disk) and run other tasks in the meantime, making the server responsive to many
# users at once without spawning a new thread per request.

import os   # Standard library — environment introspection and path manipulation.
# Note 3: os.environ is a dict-like object mapping environment variable names to their
# string values. Reading sensitive config (API keys, client IDs) from env vars instead
# of hard-coding them in source is a security best practice.

import sys  # Standard library — needed to modify sys.path for Azure compatibility.
# Note 4: sys.path is the list of directories Python searches when you write
# "import something". Inserting the project root ensures our local modules
# (prism_extractor, ai_agent, etc.) are found before any globally-installed packages.

import logging  # Standard library — structured logging for diagnostics.
# Note 5: The logging module lets you emit messages at severity levels (DEBUG, INFO,
# WARNING, ERROR, CRITICAL). Using logger.info/warning instead of print() makes it
# easy to filter messages in production and route them to files or monitoring systems.

import re   # Standard library — used for filename sanitization.
from collections import Counter
from collections.abc import Iterator
import hashlib
import time
from dataclasses import asdict, dataclass, replace
from tempfile import NamedTemporaryFile
from datetime import datetime
from difflib import get_close_matches
from functools import wraps
from threading import Lock
from unicodedata import category
from urllib.parse import unquote, urlsplit
from weakref import WeakValueDictionary
from zipfile import BadZipFile, ZipFile

import aiohttp  # Async HTTP client — used to download Teams file attachments.
import pandas as pd
from pydantic import TypeAdapter, ValidationError
# Note 6: aiohttp is the async equivalent of the popular requests library. Because it is
# fully async, it integrates naturally with asyncio: an "async with session.get(url)"
# call suspends only the current coroutine, freeing the event loop to handle other
# incoming Bot Framework messages during the download.

# Note 7: load_dotenv reads a ".env" file and injects its key=value pairs into
# os.environ. Doing this *before* any config imports ensures every module that
# reads os.environ at import time sees the correct values. The absolute path
# calculation (os.path.abspath + os.path.dirname) makes this work regardless of
# the current working directory when Python is invoked.
# Load .env file BEFORE any config imports so env vars are available.
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
os.environ.setdefault("MPLBACKEND", "Agg")

_app_dir = os.path.dirname(os.path.abspath(__file__))  # Directory containing app.py.
# Note 8: __file__ is a special Python variable holding the path of the current script.
# os.path.abspath resolves it to an absolute path so it works correctly no matter
# where the process was started from. This pattern is common when code needs to
# locate sibling files at a known location relative to the script itself.
for _p in [_app_dir, "/home/site/wwwroot"]:             # Both local dir and Azure deploy dir.
    if _p not in sys.path:                               # Avoid duplicate entries.
        sys.path.insert(0, _p)                           # Prepend so our code takes priority.

# ── Microsoft 365 Agents SDK imports ──────────────────────────────────────
# Note 9: The Microsoft 365 Agents SDK follows the same "application + adapter"
# pattern as the original Bot Framework SDK. AgentApplication acts as the
# central router: you register handlers (on_message, on_invoke, etc.) and the
# SDK calls the right one when an Activity arrives. The generic type parameter
# [TurnState] tells Python's type checker what state object each handler receives.
from microsoft_agents.hosting.core import (
    AgentApplication,   # The core SDK class that registers message/event handlers
                        # and dispatches inbound Activities to the correct handler.
    TurnState,          # Per-turn state bag (conversation state, user state, etc.).
                        # Used as the generic type parameter for AgentApplication.
    TurnContext,        # Provides access to the current Activity and methods to
                        # send responses (send_activity, update_activity, etc.).
    MemoryStorage,      # In-memory storage backend for conversation/user state.
                        # Suitable for dev/testing; swap for Blob/Cosmos in prod.
)
from microsoft_agents.hosting.aiohttp import CloudAdapter  # Bot Framework protocol
                                                           # adapter for aiohttp.
# Note 10: The CloudAdapter translates raw HTTP POST requests from the Bot Framework
# Service into Activity objects and back. It also verifies the JWT tokens that the
# Bot Framework Service includes in each request, ensuring only Microsoft's servers
# can send messages to your bot.
from microsoft_agents.activity import Activity, Attachment, InvokeResponse  # Cards and invoke replies.
from microsoft_agents.activity import load_configuration_from_env
from microsoft_agents.authentication.msal import MsalConnectionManager

# ── Local project imports ─────────────────────────────────────────────────
from start_server import start_server                     # Creates and runs the aiohttp server.
from bot_analysis_workflow import (
    DATASET_KEYS, GROUP_FIELDS, MAX_REVIEW_FILES, MAX_REVIEW_ROWS, AggregationSettings,
    Decision, FitCriteria, ProposedGroup, WorkflowDraft, WorkflowError, WorkflowStore,
    build_review, file_fingerprint,
)
import intent as intent_module
from tool_evidence import ToolEvidence, record
from bot_storage import TurnFiles, asset_url, turn_files, turn_owner
from bot_workflow_outputs import (
    OUTPUT_SETTINGS, CurveAxis, OutputKind, OutputTable, QueryPoints, plotter_for, prepare_output,
)
from prism_extractor.curves import curve_lookup
from prism_extractor.extractors.base import safe_component, validate_prism_archive
import figure_store                                        # Persisted figure records and call recording.
import figure_actions                                      # Card actions: customize, reset, refresh.
import figure_cards                                        # One Adaptive Card per figure.
import file_auth                                           # Bearer token for Teams file downloads.
from config import DefaultConfig                          # Configuration — reads env vars.
from prism_extractor.parser import PrismParser            # Main parser — opens a .prism ZIP and
                                                          # orchestrates the extraction pipeline.
from prism_extractor.models.containers import (
    PrismDoc,        # Root document container returned by PrismParser.parse().
    # Note 11: PrismDoc is a dataclass-like container that aggregates all extracted
    # data: tables (dict of TableModel), analyses (dict of AnalysisModel), raw
    # datasets, and the file metadata. Separating the document model from the parser
    # is a "separation of concerns" design — the parser extracts, the model stores.
    TableModel,      # Wraps a pandas DataFrame + Prism sheet metadata.
    AnalysisModel,   # Wraps a statistical analysis + its result tables.
)
from prism_extractor.models.parsers import DocumentMeta   # Pydantic model for file-level metadata.
from prism_extractor.plotting.quality import FitFilter
from prism_extractor import __version__ as APP_VERSION
from prism_extractor.plotting import theme
from prism_extractor.plotting._style import MAX_FIGURES, MAX_QUERY_POINTS
from prism_extractor.plotting.export import export_figure_set, plotted_data_frame
from prism_extractor.plotting.theme import CUSTOMIZE_FIELDS, PRESENTATION_KEYS  # noqa: F401  (re-exported)
from prism_extractor.plotting.tables import table_preview
from prism_extractor.tables import summarize_files
from chat_export import chat_html
from skills.prism_data_table import data_table
from skills.prism_plotting import plotting
from pathlib import Path  # Object-oriented filesystem paths — used for all path ops.
import json               # Standard library — used to serialise summary.json and
                          # format analysis parameters for display.

logger = logging.getLogger(__name__)
# Note 12: getLogger(__name__) creates a logger whose name is the module's fully
# qualified name (e.g., "app"). This means log messages from this file are
# distinguishable from those in other modules, and the logging hierarchy lets
# you configure verbosity per-module in settings without touching the code.

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
# Note 13: pathlib.Path is the modern, object-oriented way to work with file paths
# in Python 3.4+. Expressions like Path(__file__).parent / "testing" use the
# "/" operator (overloaded on Path) to join path segments — far more readable
# than os.path.join(__file__, "..", "testing"). Path objects also expose methods
# like .is_dir(), .glob(), .read_text(), making filesystem operations concise.

# PRISM_FILES_DIR — directory where the bot looks for .prism files.
# Defaults to the ``testing/`` folder adjacent to this script, which holds
# sample files used during development and QA.
PRISM_FILES_DIR = Path(__file__).parent / "testing"

# EXPORT_DIR — directory where CSV exports and the summary.json are written.
# Mirrors the output directory used by the standalone analyze_prism.py script.
EXPORT_DIR = Path(__file__).parent / "analysis_output"

# ---------------------------------------------------------------------------
# Teams File Attachment Handling
# ---------------------------------------------------------------------------
# Note 14: Teams delivers file uploads not as raw HTTP multipart data but as a
# special JSON attachment whose content_type is "application/vnd.microsoft.teams.
# file.download.info". The payload includes a time-limited downloadUrl that the
# bot must GET to retrieve the actual file bytes. This two-step approach means
# Teams controls access (the URL expires) without the bot needing special storage
# permissions on the user's OneDrive account just to read an uploaded file.

# Content-type string that Teams uses when a user uploads a file in chat.
# The attachment's ``content`` dict contains a ``downloadUrl`` for direct GET.
TEAMS_FILE_DOWNLOAD_CONTENT_TYPE = (
    "application/vnd.microsoft.teams.file.download.info"
)

# The bot accepts the ZIP-based .prism format.
ALLOWED_EXTENSIONS = {".prism"}

# Reject files larger than 50 MB to prevent abuse.
MAX_FILE_SIZE = 50 * 1024 * 1024

# Teams file consent card content types.
FILE_CONSENT_CARD_CONTENT_TYPE = (
    "application/vnd.microsoft.teams.card.file.consent"
)
FILE_INFO_CARD_CONTENT_TYPE = (
    "application/vnd.microsoft.teams.card.file.info"
)

# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------
# Note 15: load_configuration_from_env reads the SDK's expected environment
# variables (e.g., CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENT_ID) and
# returns a nested dict. Passing **_SDK_CONFIG unpacks that dict as keyword
# arguments to MsalConnectionManager and AgentApplication, which keeps the call
# sites clean even though the underlying config structure is deeply nested.

# Parse CONNECTIONS__SERVICE_CONNECTION__SETTINGS__* env vars into the nested
# dict structure the SDK expects, then create an MSAL-based connection manager
# so the CloudAdapter can acquire tokens for outbound Bot Framework calls.
_SDK_CONFIG = load_configuration_from_env(os.environ)
_CONNECTION_MANAGER = MsalConnectionManager(**_SDK_CONFIG)
_ADAPTER = CloudAdapter(connection_manager=_CONNECTION_MANAGER)
file_auth.CONNECTION_MANAGER = _CONNECTION_MANAGER

# Create the main AgentApplication instance.
AGENT_APP = AgentApplication[TurnState](
    storage=MemoryStorage(), adapter=_ADAPTER, **_SDK_CONFIG
)

# Per-conversation chat history (keyed by conversation ID).
# Note 16: Using a plain Python dict as a per-conversation memory store is the
# simplest approach for single-instance deployments. In production with multiple
# replicas you would replace this with a distributed store (Redis, Azure Blob,
# Azure Cosmos DB) so all replicas share history. The dict maps each conversation
# ID string to a list of {"role": ..., "content": ...} message dicts compatible
# with the OpenAI chat completions API format.
_CHAT_HISTORIES: dict[str, list[dict]] = {}
# Everything each user typed and everything the bot sent, for "export chat to HTML". In memory, like the history.
_TRANSCRIPTS: dict[str, list[dict]] = {}
_TRANSCRIPT_LIMIT = 400
_TRANSCRIPT_IMAGE_BYTES = 3_000_000

# Serialize turns for one owner without holding locks for inactive owners.
_OWNER_LOCKS: WeakValueDictionary = WeakValueDictionary()
_ANALYSIS_REVIEWS = WorkflowStore()
_INLINE_REVIEW_ROWS = 5
_INLINE_REVIEW_BYTES = 12_000
_INLINE_REVIEW_LABEL_CHARS = 256
_WORKFLOW_QUERY_VALUES = TypeAdapter(QueryPoints)
_WORKFLOW_GROUPS = TypeAdapter(list[ProposedGroup])
_REVIEW_DELIVERY_RETRY = (
    "This transport did not acknowledge the review. "
    "Open Prism Parser in Teams and run `/review` again to enable confirmation."
)

# Pending plot images to display inline and offer for download.


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
# These pure utility functions encapsulate reusable logic so the async
# handlers stay concise.  None of them depend on the SDK or TurnContext,
# making them easy to unit-test independently.
# ---------------------------------------------------------------------------

def _input_roots() -> tuple[Path, ...]:
    turn = turn_files.get()
    return (turn.uploads, PRISM_FILES_DIR) if turn else (PRISM_FILES_DIR,)


def _prism_path(filename: str) -> Path | None:
    if not safe_component(filename) or Path(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        return None
    for directory in _input_roots():
        root = directory.resolve()
        path = root / filename
        try:
            if path.resolve().parent == root and path.is_file():
                return path
        except (OSError, RuntimeError):
            continue
    return None


def _available_files() -> list[str]:
    return sorted({
        path.name
        for root in _input_roots() if root.is_dir()
        for path in root.iterdir()
        if _prism_path(path.name) is not None
    })


def _file_not_found(filename: str) -> str:
    """Not-found message naming the closest real files, so the agent can retry with an exact name."""
    words = lambda text: re.sub(r"[^0-9a-z]+", " ", text.lower().removesuffix(".prism")).split()
    wanted = [w for w in words(filename) if w not in {"the", "file", "prism"}]
    names = _available_files()
    # A word counts when it starts a word of the filename: "jmk" matches "JMK20260302", "5" does not match "CD45".
    hits = {w: {n for n in names if any(v.startswith(w) for v in words(n))} for w in wanted}
    # Rarer words decide: "obligate" or a date beats "analysis" or "1", which most filenames share.
    weight = {w: 1 / len(found) for w, found in hits.items() if found}
    scores = {n: sum(weight[w] for w in weight if n in hits[w]) for n in names}
    ranked = sorted(scores.values(), reverse=True)
    best, second = (ranked + [0, 0])[:2]
    close = [n for n in names if best and scores[n] == best and best * 2 >= sum(weight.values())]
    if close and second and best < 1.5 * second:  # no clear winner: offer the close runners-up too
        close = [n for n in names if scores[n] >= second]
    shown = _inventory_label(filename[:160])
    if close:
        return (f"File not found: **{shown}**. Closest available: "
                + ", ".join(f"`{n}`" for n in close[:5])
                + (". Retry with that exact filename." if len(close) == 1 else ". Ask which one the user means."))
    return f"File not found: **{shown}**. Available files: " + (", ".join(f"`{n}`" for n in names[:20]) or "none")


def _files_context() -> str | None:
    names = _available_files()
    if not names:
        return None
    shown = ", ".join(f"`{name}`" for name in names[:60])
    more = f" and {len(names) - 60} more (call list_files)" if len(names) > 60 else ""
    return ("Available Prism files for this user (exact names): " + shown + more + ". When the user describes a "
            "file loosely, pick the matching name from this list; never invent or combine filenames. The user "
            "cannot see this note, so never refer to it as listed or shown above.")


def _export_dir() -> Path:
    turn = turn_files.get()
    return turn.output if turn else EXPORT_DIR


def _output_path(stem: str, suffix: str, directory: Path | None = None) -> Path:
    directory = directory or _export_dir()
    directory.mkdir(parents=True, exist_ok=True)
    safe = _sanitize_filename(stem)[:160].rstrip(" .")
    if not safe_component(safe):
        safe = "file"
    path = directory / f"{safe}{suffix}"
    index = 2
    while path.exists():
        path = directory / f"{safe}-{index}{suffix}"
        index += 1
    return path


def _queue_output(path: Path, *, plot: bool = False) -> None:
    turn = turn_files.get()
    if turn:
        (turn.plots if plot else turn.exports).append(path)


def _sanitize_filename(name: str) -> str:
    """Strip dangerous characters from a user-supplied filename.

    Keeps only alphanumerics, hyphens, underscores, dots, and spaces.
    Collapses any path separators so a malicious name like
    ``../../etc/passwd`` becomes ``etc_passwd``.
    """
    # Note 18: Never trust user-supplied filenames directly. A classic attack is
    # "path traversal" where a filename like "../../etc/passwd" escapes the
    # intended directory and overwrites arbitrary files. Replacing "/" and "\"
    # with "_" neutralises this before any filesystem operation occurs. This is
    # the "sanitise inputs" principle of defensive programming.

    # Replace path separators with underscores.
    name = name.replace("/", "_").replace("\\", "_")
    # Note 19: re.sub(pattern, replacement, string) replaces every substring
    # matching the regex with the replacement. The character class [^A-Za-z0-9._\- ]
    # matches anything that is NOT in the safe set, so all unsafe characters become
    # underscores in one pass. The "+" quantifier in the second re.sub collapses
    # consecutive underscores into one, keeping the name readable.
    # Keep only safe characters.
    name = re.sub(r"[^A-Za-z0-9._\- ]", "_", name)
    # Collapse consecutive underscores.
    name = re.sub(r"_+", "_", name).strip("_")
    return name or "uploaded_file"


AUTH_REJECTED = object()  # returned when the file host needs an authorisation Prism does not have


async def _download_teams_attachment(
    attachment, tenant_id: str | None = None, channel_id: str | None = None,
) -> tuple[Path, str] | object | None:
    """Stream an attachment to a temporary file, then validate it before publish."""
    content = attachment.content or {}
    if hasattr(content, "model_dump"):
        content = content.model_dump()
    if not isinstance(content, dict):
        return None
    url = content.get("downloadUrl")
    turn = turn_files.get()
    original = attachment.name or ""
    name = _sanitize_filename(original)
    if not turn or not isinstance(url, str) or not safe_component(name):
        return None
    if Path(name).suffix.lower() not in ALLOWED_EXTENSIONS:
        return None
    temporary = None
    try:
        target = urlsplit(url)
        if target.scheme != "https" and not (
            target.scheme == "http"
            and target.hostname in {"localhost", "127.0.0.1", "::1"}
            and DefaultConfig.ALLOW_LOOPBACK_UPLOADS
        ):
            return None
        on_teams = channel_id == "msteams"  # other channels can forge attachments: never send our token there
        token = await file_auth.file_token(url, content.get("tenantId") or tenant_id) if on_teams else None
        headers = {"Authorization": f"Bearer {token}"} if token else None
        if on_teams and not token and "tempauth" not in target.query.lower() and target.scheme == "https":
            logger.warning("Prism upload rejected: no file token and no signed link.")
            return AUTH_REJECTED
        turn.uploads.mkdir(parents=True, exist_ok=True)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as session:
            async with session.get(url, headers=headers) as response:
                response.raise_for_status()
                if response.content_length is not None and response.content_length > MAX_FILE_SIZE:
                    return None
                with NamedTemporaryFile(dir=turn.uploads, delete=False) as output:
                    temporary = Path(output.name)
                    size = 0
                    async for chunk in response.content.iter_chunked(64 * 1024):
                        size += len(chunk)
                        if size > MAX_FILE_SIZE:
                            logger.warning("Prism upload exceeded the size limit.")
                            return None
                        output.write(chunk)
        with ZipFile(temporary) as archive:
            validate_prism_archive(archive)
        name = turn.upload_filename(name, original)
        destination = turn.uploads / name
        temporary.replace(destination)
        try:
            turn.remember_upload_name(name, original)
        except OSError:
            logger.warning("Could not record the Prism upload display name.")
        return destination, name
    except (aiohttp.ClientError, OSError, ValueError, TimeoutError, BadZipFile) as exc:
        logger.warning("Prism upload rejected (%s).", type(exc).__name__)
        if isinstance(exc, aiohttp.ClientResponseError) and exc.status in (401, 403):
            return AUTH_REJECTED
        return None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _figure_record(turn, preview: Path):
    """The record behind a queued preview, or None (no card actions, plain image card)."""
    figure_id = (turn.figure_meta.get(preview.name) or {}).get("figure_id")
    record = figure_store.load(figure_id) if figure_id else None
    return record if record and record.owner == turn.owner else None


def _figure_paths(record) -> list[Path]:
    rev = record.revisions[record.revision]
    return [DefaultConfig.ARTIFACT_ROOT / rev.folder / name for name in rev.files.values()]


def _remember_card(context: TurnContext, turn, record, receipt) -> None:
    """Keep the message id of the delivered card so a card action can update it in place."""
    turn.card_linked.update(p.name for p in _figure_paths(record))
    message_id = getattr(receipt, "id", None)
    if not isinstance(message_id, str) or not message_id.strip():
        return  # a buffered reply has no id: the card works, but cannot be updated in place
    try:
        record.message = {"activity_id": message_id,
                          "conversation": context.activity.get_conversation_reference().model_dump(
                              mode="json", by_alias=True, exclude_none=True)}
        figure_store.save(record)
    except Exception as exc:
        logger.warning("Figure card message id was not saved (%s).", type(exc).__name__)


async def _send_plot_inline_images(context: TurnContext) -> None:
    """Show each pending plot PNG in the chat, before the download card that also carries it.

    Each PNG goes as an Adaptive Card image that references the signed /plots/ URL.
    """
    turn = turn_files.get()
    if not turn or not turn.plots:
        return

    for img_path in turn.plots:
        if not img_path.exists():
            continue
        # Always a card with the hosted image. An image/png data-URI attachment is accepted by the Agents
        # Playground when small and then shown as "image/png is not supported yet", with no error to catch.
        reply = Activity.create_reply(context.activity)
        record = _figure_record(turn, img_path)
        card = None
        if record:
            try:
                card = figure_cards.figure_card(record)
            except Exception as exc:  # one broken card must not cost the other figures or the download card
                logger.warning("Figure card was not built (%s).", type(exc).__name__)
        if card is None:
            if record:  # no figure card: the whole set goes to the download card
                turn.exports.extend(p for p in _figure_paths(record) if p.is_file() and p not in turn.exports)
            record = None  # the plain card with the hosted image
            card = {
                "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                "type": "AdaptiveCard",
                "version": "1.4",
                "body": [
                    {
                        "type": "TextBlock",
                        "text": img_path.stem.replace("_", " "),  # keep the file's casing (xGVHD, CD45)
                        "weight": "Bolder",
                        "size": "Medium",
                    },
                    {
                        "type": "Image",
                        "url": asset_url("plots", turn.id, img_path.name),
                        "size": "Auto",
                        "msTeams": {"allowExpand": True},
                    },
                ],
            }
        reply.attachments = [Attachment(content_type="application/vnd.microsoft.card.adaptive", content=card)]
        try:
            receipt = await context.send_activity(reply)
            turn.figures.delivered += 1
            if record:
                _remember_card(context, turn, record, receipt)
                continue  # every file is on the figure's own card: no second download card for it
        except Exception as exc:  # one failed card must not lose the other figures or any download
            turn.figures.failed += 1
            logger.warning("Inline figure %s was not delivered (%s).", img_path.name, type(exc).__name__)
            if record:  # the whole set falls back to the download card
                turn.exports.extend(p for p in _figure_paths(record) if p.is_file() and p not in turn.exports)
        # Always queue for download via file consent card, even when the inline card failed.
        turn.exports.append(img_path)

    turn.plots.clear()


RESTYLE_NEW_CARD = "Sent as a new card because the earlier card could not be updated."


def _queue_restyled(turn, figure) -> None:
    """Queue the figure's current revision as a new figure card (its earlier card cannot be updated)."""
    rev = figure.revisions[figure.revision]
    preview = DefaultConfig.ARTIFACT_ROOT / rev.folder / rev.files["preview"]
    turn.figure_meta[preview.name] = {"figure_id": figure.figure_id}
    turn.plots.append(preview)


async def _deliver_restyled(context: TurnContext) -> None:
    """Show each figure restyled this turn on its existing card, with the update a Customize click uses. A card that
    cannot be updated is sent again as a new card (queued before the plots go out) and the user is told."""
    turn = turn_files.get()
    if not turn or not turn.restyled:
        return
    for figure_id in dict.fromkeys(turn.restyled):
        figure = figure_store.load(figure_id)
        if figure is None or figure.owner != turn.owner:
            continue
        message_id = (figure.message or {}).get("activity_id")
        if message_id:
            try:
                card = figure_cards.figure_card(figure)
                await context.update_activity(figure_actions._attachment_activity(message_id, card))
                continue
            except Exception as exc:
                logger.warning("Restyled figure card was not updated in place (%s).", type(exc).__name__)
        _queue_restyled(turn, figure)
        await context.send_activity(RESTYLE_NEW_CARD)
    turn.restyled.clear()


def delivery_summary(turn) -> str:
    """Say how many queued figures were submitted to Teams. A submitted card is not proof of viewing."""
    counts = turn.figures
    if not counts.failed:
        return ""
    return (f"{counts.delivered} of {counts.delivered + counts.failed} figures were submitted to Teams inline; "
            f"{counts.failed} could not be sent. Every queued figure is still on the download card as a PNG.")


def _connector_acknowledged(receipt) -> bool:
    """A buffered SDK reply has no connector activity ID."""
    activity_id = getattr(receipt, "id", None)
    return isinstance(activity_id, str) and bool(activity_id.strip())


async def _send_file_consent_cards(
    context: TurnContext, *, proposal: list[Path] | None = None,
    review_commands: list[str] | None = None,
) -> bool:
    """Send a single Adaptive Card with direct download links for all exports.

    Previously this used Teams **file consent cards** (one per file), which
    Teams *always* prompts the user to Accept/Decline because they request
    permission to upload to the user's OneDrive. There is no
    "remember-my-choice" mechanism for that card type — it is a Teams
    platform requirement.

    Instead, we now serve files directly from the bot's own web server
    (``/exports/{filename}`` route in ``start_server.py``) and present
    them in a single Adaptive Card with ``Action.OpenUrl`` buttons.
    The user gets one tidy card per turn with one-click downloads — no
    consent prompts, no per-file approvals.
    """
    turn = turn_files.get()
    if not turn:
        return False
    paths = turn.exports if proposal is None else proposal

    # De-duplicate while preserving order (a file may be queued by both
    # _send_plot_inline_images and an export tool in the same turn).
    seen: set[str] = set()
    files: list[Path] = []
    for fp in paths:
        key = fp.name
        if key in seen or not fp.exists() or (proposal is None and key in turn.card_linked):
            continue
        seen.add(key)
        files.append(fp)

    if proposal is not None and len(files) != len(proposal):
        return False
    if not files:
        return False

    def _human_size(n: int) -> str:
        for unit in ("B", "KB", "MB", "GB"):
            if n < 1024 or unit == "GB":
                return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
            n /= 1024
        return f"{n:.1f} GB"

    body: list[dict] = [
        {
            "type": "TextBlock",
            "text": f"📁 {len(files)} file{'s' if len(files) != 1 else ''} ready to download",
            "weight": "Bolder",
            "size": "Medium",
            "wrap": True,
        }
    ]
    actions: list[dict] = []
    for fp in files:
        size = _human_size(fp.stat().st_size)
        body.append({
            "type": "TextBlock",
            "text": f"• **{fp.name}** — {size}",
            "wrap": True,
            "spacing": "Small",
        })
        actions.append({
            "type": "Action.OpenUrl",
            "title": f"⬇ {fp.name}",
            "url": asset_url("exports", turn.id, fp.name),
        })
    for command in review_commands or []:
        body.append({"type": "TextBlock", "text": command, "wrap": True})

    card = Activity.create_reply(context.activity)
    card.attachments = [
        Attachment(
            content_type="application/vnd.microsoft.card.adaptive",
            content={
                "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                "type": "AdaptiveCard",
                "version": "1.4",
                "body": body,
                "actions": actions,
            },
        )
    ]
    delivered = await context.send_activity(card)
    if proposal is None:
        turn.exports.clear()
    return _connector_acknowledged(delivered)


#Main Entry Point from Azure Bot
def _parse_file(path: Path) -> tuple[PrismParser, PrismDoc, dict]:
    """Parse a Prism file and return (parser, doc, summary).

    Source / Call Chain
    -------------------
    - Calls: ``PrismParser`` from ``prism_extractor/parser.py``
    - Calls: ``PrismParser.parse()`` → returns ``PrismDoc`` (``prism_extractor/models/containers.py``)
    - Calls: ``PrismParser.get_summary()`` → returns dict
    - Internally, ``PrismParser.parse()`` delegates to:
        • ``DataExtractor``   (``prism_extractor/extractors/data.py``)   → builds ``TableModel`` objects
        • ``AnalysisExtractor`` (``prism_extractor/extractors/analysis.py``) → builds ``AnalysisModel`` objects
        • ``DocumentMeta``    (``prism_extractor/models/parsers.py``)   → parses document metadata
    - Called by: every ``tool_*`` function in this file

    Parameters
    ----------
    path : Path
        Absolute or relative path to a .prism file.

    Returns
    -------
    tuple[PrismParser, PrismDoc, dict]
        - parser  : the PrismParser instance (retained in case callers need
          low-level archive access).
        - doc     : PrismDoc with tables, analyses, metadata.
        - summary : compact dict with counts (tables, analyses, datasets).
    """
    # Note 22: _parse_file is the single entry point into the prism_extractor
    # pipeline. Returning a tuple (parser, doc, summary) from one function call
    # avoids re-parsing the same file multiple times within a single tool
    # invocation. The caller unpacks only what it needs using the underscore
    # convention for unused values: "_, doc, _" discards parser and summary.
    parser = PrismParser(str(path))   # Instantiate with string path.
    doc = parser.parse()              # Run the full extraction pipeline.
    summary = parser.summarize(doc)    # { "tables": N, "analyses": N, "datasets": N }
    return parser, doc, summary


@dataclass(frozen=True)
class _InventoryRecord:
    filename: str
    counts: dict[str, int] | None = None
    warnings: tuple[str, ...] = ()
    more_warnings: int = 0
    error: str | None = None
    labels: int = 0  # distinct dataset labels across the tables (one label shared by several tables counts once)
    unread: tuple[tuple[str, int], ...] = ()  # (analysis type, count) of analyses without parsed results


def _inventory_label(value: object) -> str:
    """Render project labels as single-line Markdown text."""
    return re.sub(r"([\\`*_{}\[\]<>!])", r"\\\1", " ".join(str(value).splitlines()))


def _source_display_name(filename: str) -> str:
    turn = turn_files.get()
    return turn.upload_display_name(filename) if turn else filename


def _inventory_source_label(filename: str) -> str:
    display = _source_display_name(filename)
    original = display[:_INLINE_REVIEW_LABEL_CHARS].encode("utf-8", errors="replace").decode("utf-8")
    label = _inventory_label(filename[:_INLINE_REVIEW_LABEL_CHARS])
    return f"{_inventory_label(original)} ({label})" if display != filename else label


def _inventory_warnings(document: PrismDoc) -> Iterator[str]:
    tables = {table.sheet_id: table for table in document.tables.values()}
    tables.update(document.tables)
    document_ids = {uid for table in document.tables.values() for uid in table.dataset_ids}
    for title, analysis in document.analyses.items():
        label = _inventory_label(title)
        input_ids = analysis.input_dataset_ids
        if input_ids is None:
            inputs = analysis.input_tables
            missing = [name for name in inputs if name not in tables]
            linked_ids = {uid for name in inputs if name in tables for uid in tables[name].dataset_ids}
        else:
            inputs = input_ids
            missing = [uid for uid in inputs if uid not in document_ids]
            linked_ids = document_ids.intersection(inputs)
        if not inputs:
            yield f"{label}: No input tables linked."
        elif missing:
            names = ", ".join(map(_inventory_label, missing[:5]))
            if len(missing) > 5:
                names += f" and {len(missing) - 5} more"
            yield f"{label}: Unresolved input: {names}."
        if analysis.parse_error:
            if analysis.parse_error.startswith("No result model registered"):
                yield f"{label}: No result model registered for this analysis type."
            else:
                yield f"{label}: Could not read the typed analysis results."
        if analysis.results is None:
            continue
        for name, fit in analysis.results.fits.items():
            if fit.col_uid not in linked_ids:
                yield f"{label}: Fit {_inventory_label(name)} has no linked dataset ID."


def _inventory_record(filename: str, path: Path) -> _InventoryRecord:
    try:
        _, document, _ = _parse_file(path)
    except Exception as exc:
        logger.warning("Prism inventory could not parse a selection (%s).", type(exc).__name__)
        return _InventoryRecord(filename, error="Could not parse the Prism file.")

    counts = summarize_files({filename: document}).iloc[0].drop(labels="source_file").to_dict()
    warnings = []
    more_warnings = 0
    for warning in _inventory_warnings(document):
        if len(warnings) < 5:
            warnings.append(warning)
        else:
            more_warnings += 1
    labels = {str(label).strip() for table in document.tables.values()
              for label in table.data.columns.get_level_values(0)} - {""}
    unread = Counter(analysis.analysis_type or "unknown type"
                     for analysis in document.analyses.values() if analysis.results is None)
    return _InventoryRecord(filename, counts, tuple(warnings), more_warnings, labels=len(labels),
                            unread=tuple(unread.items()))


def inventory_files(filenames: list[str]) -> str:
    """Preview up to ten distinct Prism selections, keeping per-file failures."""
    records: list[_InventoryRecord] = []
    seen_paths: set[Path] = set()
    capped = False
    for filename in dict.fromkeys(filenames):
        path = _prism_path(filename)
        if path in seen_paths:
            continue
        if len(records) == 10:
            capped = True
            break
        if path is None:
            records.append(_InventoryRecord(filename, error=_file_not_found(filename)))
            continue
        seen_paths.add(path)
        records.append(_inventory_record(filename, path))

    if not records:
        return "Select at least one .prism file to inventory."

    parts = ["**Prism file inventory**"]
    for record in records:
        label = _inventory_source_label(record.filename)
        row = record.counts
        if row is None:
            parts.append(f"- **{label}**: Error. {record.error}")
            continue
        metrics = ", ".join(
            f"{row[column]} {singular if row[column] == 1 else plural}"
            for column, singular, plural in (
                ("tables", "table", "tables"), ("analyses", "analysis", "analyses"),
                ("datasets", "dataset", "datasets"), ("saved_fits", "saved fit", "saved fits"),
            )
        )
        labels = f"{record.labels} distinct dataset {'label' if record.labels == 1 else 'labels'}"
        parts.append(f"- **{label}**: {metrics}, {labels}")
        parts.extend(f"  - Not read: {_inventory_label(kind)} ({count})" for kind, count in record.unread)
        parts.extend(f"  - {warning}" for warning in record.warnings)
        if record.more_warnings:
            parts.append(f"  - {record.more_warnings} more warnings.")
    if capped:
        parts.append("Inventory is limited to 10 selections per request.")
    return "\n".join(parts)


def _review_fingerprint(filename: str) -> str | None:
    path = _prism_path(filename) if turn_files.get() else None
    return file_fingerprint(path, MAX_FILE_SIZE) if path else None


class _ReviewFilesNotFound(WorkflowError):
    """No selected review file resolved; the message names the closest real files."""


def _analysis_review_owner() -> str:
    turn = turn_files.get()
    if turn is None:
        raise WorkflowError("Open an analysis review from a Teams message.")
    return turn.owner


def _prepare_analysis_review(
    filenames: list[str], *, definitions: pd.DataFrame | None = None,
    fit_filter: FitFilter | None = None, aggregation: AggregationSettings | None = None,
    table_titles: dict | None = None,
) -> WorkflowDraft:
    """Parse selected files once and stage a metadata-only review in this turn.

    ``table_titles``, when given, is filled with ``(source_file, table_id) -> title`` for the agent.
    """
    owner = _analysis_review_owner()
    names = list(dict.fromkeys(filenames))
    if not 0 < len(names) <= MAX_REVIEW_FILES:
        raise WorkflowError(f"Select between 1 and {MAX_REVIEW_FILES} Prism files.")
    documents = {}
    fingerprints = {}
    warnings = []
    missing = []
    seen_paths = set()
    for name in names:
        path = _prism_path(name)
        fingerprint = file_fingerprint(path, MAX_FILE_SIZE) if path else None
        if not fingerprint:
            warnings.append(f"{name[:160]} is unavailable.")
            if path is None:
                missing.append(name)
            continue
        if path in seen_paths:
            continue
        seen_paths.add(path)
        try:
            _, doc, _ = _parse_file(path)
        except Exception as exc:
            logger.warning("Prism review could not parse a selection (%s).", type(exc).__name__)
            warnings.append(f"Could not parse {name[:160]}.")
            continue
        documents[name] = doc
        fingerprints[name] = fingerprint
        if table_titles is not None:
            table_titles.update({(name, table.sheet_id): title for title, table in doc.tables.items()})
    if not documents:
        raise _ReviewFilesNotFound("No selected Prism files could be read. "
                                   + " ".join([_file_not_found(name) for name in missing] or warnings))
    review = build_review(documents, definitions=definitions, fit_filter=fit_filter, warnings=tuple(warnings),
                          aggregation=aggregation)
    return _ANALYSIS_REVIEWS.open(owner, fingerprints, review, _review_fingerprint)


def _get_analysis_review(revision: str) -> WorkflowDraft:
    """Resolve a revision for the current turn and revalidate its input identity."""
    try:
        return _ANALYSIS_REVIEWS.get(_analysis_review_owner(), revision, _review_fingerprint)
    except WorkflowError:
        # Live replay: the agent reused an old revision right after creating a new one in the same turn.
        current = getattr(turn_files.get(), "review_revision", None)
        if current and current != revision:
            raise WorkflowError(f"Review {revision} is no longer current. Use the current review {current}.") from None
        raise


def _inline_review_decisions(draft: WorkflowDraft) -> set[Decision]:
    return _render_analysis_review_preview(draft)[1]


def _mark_analysis_review_delivered(
    revision: str, decisions: set[Decision], *, full_details: bool = False,
) -> WorkflowDraft:
    """Record delivery after sending the preview or a complete signed proposal."""
    draft = _get_analysis_review(revision)
    eligible = draft.pending if full_details else _inline_review_decisions(draft)
    delivered = decisions & eligible
    if not delivered:
        return draft
    return _ANALYSIS_REVIEWS.offer(_analysis_review_owner(), revision, delivered, _review_fingerprint)


def _format_analysis_review(draft: WorkflowDraft) -> str:
    """Show bounded review details with commands only for fully displayed decisions."""
    return _render_analysis_review_preview(draft)[0]


def _render_analysis_review_preview(
    draft: WorkflowDraft, *, include_commands: bool = True,
) -> tuple[str, set[Decision]]:
    review = draft.review
    limit = _INLINE_REVIEW_ROWS
    parts = [f"**Prism review** `{draft.revision}`"]
    # Keep room for the notices, confirmation commands and output options.
    remaining = _INLINE_REVIEW_BYTES - 512 - len(parts[0].encode("utf-8"))
    inline = set(draft.pending)
    omitted = False

    def label(value: str) -> str:
        bounded = value[:_INLINE_REVIEW_LABEL_CHARS].encode("utf-8", errors="replace").decode("utf-8")
        return _inventory_label(bounded) + ("…" if len(bounded) < len(value) else "")

    def add(text: str, decision: Decision | None = None, exact_values: tuple[str, ...] = ()) -> None:
        nonlocal remaining, omitted
        size = len(text.encode("utf-8")) + 1
        if decision and (size > remaining or any(
            len(value) > _INLINE_REVIEW_LABEL_CHARS
            or value.encode("utf-8", errors="replace").decode("utf-8") != value
            or " ".join(value.splitlines()) != value
            for value in exact_values
        )):
            inline.discard(decision)
        if size <= remaining:
            parts.append(text)
            remaining -= size
        else:
            omitted = True

    for item in review.inventory:
        counts = ", ".join(
            f"{count} {singular if count == 1 else plural}"
            for count, singular, plural in (
                (item.tables, "table", "tables"), (item.analyses, "analysis", "analyses"),
                (item.datasets, "dataset", "datasets"), (item.saved_fits, "saved fit", "saved fits"),
            )
        )
        add(f"- **{_inventory_source_label(item.source_file)}** · {counts}")
    for warning in review.warnings:
        add(f"- {label(warning)}")

    proposed = [group for group in review.groups if group.has_fields]
    unknown = [group for group in review.groups if not group.has_fields]
    if len(proposed) > limit:
        inline.discard("groups")
    if review.groups:
        add("\n**Dataset groups**")
    for group in (proposed + unknown)[:limit]:
        key = group.key
        identifiers = key.source_file, key.table_id, key.analysis_id or "raw table", key.dataset_id
        identity = " / ".join(map(label, identifiers))
        fields = tuple(getattr(group.fields, field) or "Unknown" for field in GROUP_FIELDS)
        values = ", ".join(
            f"{name.replace('_', ' ')} = {label(value)}"
            for name, value in zip(GROUP_FIELDS, fields)
        )
        display_label = group.display_label or "Unknown label"
        add(
            f"- {label(display_label)} ({identity}) · {values}",
            "groups" if group.has_fields else None, (display_label, *identifiers, *fields),
        )
    if len(review.groups) > limit:
        add(f"- {len(review.groups) - limit} more dataset entries.")

    candidates = review.exclusion_candidates
    if len(candidates) > limit:
        inline.discard("exclusions")
    candidate_ids = {id(fit) for fit in candidates}
    other_fits = [fit for fit in review.fits if id(fit) not in candidate_ids]
    if review.fits:
        add("\n**Saved fits**")
    for fit in (*candidates, *other_fits)[:limit]:
        identifiers = (
            fit.source_file, fit.key.table_id if fit.key else "unknown table", fit.analysis_id,
            fit.col_uid or "unknown dataset", fit.fit_uid or "unknown fit ID",
        )
        anchor = " / ".join(map(label, identifiers))
        details = [fit.status]
        candidate = id(fit) in candidate_ids
        if fit.equation:
            details.append(fit.equation)
        if fit.r2 is not None:
            details.append(f"R² {fit.r2:g}")
        details.extend(fit.warnings)
        if fit.decision:
            report = fit.decision
            disposition = "Proposed exclusion" if candidate else "Fit review"
            details.append(f"{disposition} for {report['parameter']} · {report['reason']}")
            for metric, limit_name, title in (
                ("relative_se_pct", "max_relative_se", "relative SE"),
                ("relative_ci_width_pct", "max_relative_ci_width", "relative CI width"),
            ):
                if report[limit_name] is not None:
                    observed = f"{report[metric]}%" if report[metric] is not None else "unknown"
                    details.append(f"{title} {observed} (limit {report[limit_name]}%)")
            if report["ci_level"] is not None:
                details.append(f"CI level {report['ci_level']}%")
        add(
            f"- {label(fit.display_label)} ({anchor}) · " + ", ".join(map(label, details)),
            "exclusions" if candidate else None, (fit.display_label, *identifiers, *details),
        )
    if len(review.fits) > limit:
        add(f"- {len(review.fits) - limit} more fit entries.")

    if omitted:
        parts.append("\nSome review rows exceeded the inline display limit.")
    if review.aggregation:
        inline.discard("groups")
        add(f"\n**Aggregation membership** · {len(review.aggregation.members)} selected datasets. "
            "The complete proposal lists each saved fit, units and X transform.")
    for choice, command in zip(sorted(draft.pending), draft.confirmation_commands()):
        if choice in inline and include_commands:
            parts.append(f"\nConfirm {choice} with `{command}`.")
        elif choice not in inline:
            parts.append(f"\nOpen the complete {choice} proposal before confirming.")
    if not review.available_decisions:
        parts.append("\nGrouping and fit exclusions are open for review.")
    parts.append("\n**Output options** · raw, fitted, parameters, saved results, molecules, aggregate.")
    return "\n".join(parts), inline


_PLAIN_CONFIRMATION = re.compile(
    r"(?:i\s+(?:just\s+)?)?(?:confirm(?:ed)?|approved?)(?:\s+([a-z]+))?(?:\s+then)?[\s.!]*", re.I)


def _confirmation_choice(text: str) -> tuple[bool, str | None]:
    """(is this a plain confirmation, which decision). A typo such as "confirm exlcusions" still counts."""
    plain = _PLAIN_CONFIRMATION.fullmatch(text.strip())
    if not plain:
        return False, None
    word = (plain.group(1) or "it").lower()
    if word in ("it", "then"):
        return True, None
    close = get_close_matches(word, ("groups", "exclusions"), n=1, cutoff=0.7)
    return bool(close), close[0] if close else None


def _is_plain_confirmation(text: str) -> bool:
    return _confirmation_choice(text)[0]


def _confirm_analysis_message(text: str) -> str:
    plain, choice = _confirmation_choice(text)
    if plain:
        # The user's own words confirm the one draft they own; the model never reaches this path.
        revision = _ANALYSIS_REVIEWS.pending_revision(_analysis_review_owner())
        if revision is None:
            return ("Nothing is waiting for confirmation. Charts and tables never need one: "
                    "say what you want to see and it is made directly.")
        text = f"/confirm-analysis {revision}" + (f" {choice}" if choice else "")
    match = re.fullmatch(r"/confirm-analysis\s+([0-9a-f]{32})(?:\s+(groups|exclusions))?", text, re.I)
    if match is None:
        return "Usage: `/confirm-analysis REVISION [groups|exclusions]`."
    revision, choice = match.groups()
    decision = choice.lower() if choice else None
    try:
        draft = _ANALYSIS_REVIEWS.confirm(
            _analysis_review_owner(), revision.lower(), decision, _review_fingerprint,
        )
    except WorkflowError as exc:
        if plain and decision is None and "Specify the decision" in str(exc):
            return 'Both groups and exclusions are pending. Reply "confirm groups" or "confirm exclusions".'
        return str(exc)
    confirmed = decision or next(iter(draft.confirmed))
    return f"Confirmed {confirmed} for review `{draft.revision}`."


def _validation_message(exc: ValidationError) -> str:
    error = exc.errors(include_input=False, include_context=False, include_url=False)[0]
    field = ".".join(map(str, error["loc"]))
    return f"Invalid workflow settings{f' for {_inventory_label(field)}' if field else ''}. {error['msg']}."


def review_prism_fits(
    filenames: list[str], *, definitions: list[dict] | None = None,
    fit_filter: dict | None = None, aggregation: dict | None = None,
) -> str:
    """Stage a review and leave all approval presentation to Teams transport."""
    turn = turn_files.get()
    if turn is None:
        return "Open an analysis review from a Teams message."
    try:
        if definitions is not None and len(definitions) > MAX_REVIEW_ROWS:
            raise WorkflowError("Select a narrower set of datasets for the review.")
        proposal = _WORKFLOW_GROUPS.validate_python(definitions) if definitions is not None else []
        criteria = FitCriteria.model_validate(fit_filter) if fit_filter is not None else None
        membership = AggregationSettings.model_validate(aggregation) if aggregation is not None else None
        titles: dict = {}
        draft = _prepare_analysis_review(
            filenames,
            definitions=pd.DataFrame([row.model_dump() for row in proposal]) if proposal else None,
            fit_filter=FitFilter(**criteria.model_dump()) if criteria else None,
            aggregation=membership,
            table_titles=titles,
        )
    except ValidationError as exc:
        return _validation_message(exc)
    except _ReviewFilesNotFound as exc:  # already escaped; real filenames must stay copyable
        return str(exc)[:1500]
    except (ValueError, TypeError) as exc:
        return _inventory_label(str(exc)[:512])
    turn.review_revision = draft.revision
    return (_render_analysis_review_preview(draft, include_commands=False)[0]
            + _review_identities(draft.review, titles))


_MODEL_IDENTITY_ROWS = 300


def _review_identities(review, titles: dict | None = None) -> str:
    """Agent-only list of scoped identifiers: the Teams preview shows 5 rows, so the
    agent could not otherwise propose definitions or aggregation members for the rest.
    A fit and its raw dataset share mappings, so raw rows are listed only when they have no fit."""
    titles = titles or {}

    def title(source_file, table_id):
        return titles.get((source_file, table_id), "unknown title")

    lines = ["\n\n**Saved fit identifiers** (agent reference; a definition for a fit also applies to its raw "
             "dataset) (source_file | table_id | table title | analysis_id | dataset_id | fit_uid | label)"]
    fitted = set()
    rows = 0
    for fit in review.fits:
        table_id = fit.key.table_id if fit.key else "unknown"
        fitted.add((fit.source_file, table_id, fit.col_uid))
        if rows < _MODEL_IDENTITY_ROWS:
            rows += 1
            lines.append(" | ".join(_inventory_label(str(v)) for v in (
                fit.source_file, table_id, title(fit.source_file, table_id), fit.analysis_id,
                fit.col_uid or "unknown", fit.fit_uid or "unknown", fit.display_label)))
    unfitted = [g for g in review.groups if g.key.analysis_id is None
                and (g.key.source_file, g.key.table_id, g.key.dataset_id) not in fitted]
    if unfitted:
        lines.append("\n**Raw datasets without a saved fit** (source_file | table_id | table title | "
                     "analysis_id | dataset_id | label)")
    for group in unfitted:
        if rows >= _MODEL_IDENTITY_ROWS:
            break
        rows += 1
        key = group.key
        lines.append(" | ".join(_inventory_label(str(v)) for v in (
            key.source_file, key.table_id, title(key.source_file, key.table_id), "null (raw table)",
            key.dataset_id, group.display_label or "unknown label")))
    if rows < len(review.fits) + len(unfitted):
        lines.append(f"Listed {rows} of {len(review.fits) + len(unfitted)} identifiers; select fewer files for "
                     "a complete list.")
    return "\n".join(lines)


def _spreadsheet_value(value):
    if isinstance(value, tuple):
        return tuple(_spreadsheet_value(part) for part in value)
    if isinstance(value, str) and value:
        first_visible = next((char for char in value if not char.isspace() and category(char) != "Cf"), "")
        if value[0] in "\t\r\n" or first_visible in ("=", "+", "-", "@", "＝", "＋", "－", "＠"):
            return "'" + value
    return value


def _spreadsheet_axis(axis: pd.Index) -> pd.Index:
    names = [_spreadsheet_value(name) for name in axis.names]
    if isinstance(axis, pd.MultiIndex):
        return pd.MultiIndex.from_arrays([
            pd.Index(
                [_spreadsheet_value(value) for value in axis.get_level_values(level)],
                tupleize_cols=False,
            )
            for level in range(axis.nlevels)
        ], names=names)
    return pd.Index(
        [_spreadsheet_value(value) for value in axis],
        name=names[0],
        tupleize_cols=False,
    )


def _save_workflow_csv(table: OutputTable, *, stem_prefix: str = "") -> Path:
    frame = table.data
    source = table.source_column
    if source in frame:
        labels = {name: _source_display_name(name) for name in frame[source].dropna().unique()}
        name = "source_display_name"
        suffix = ("",) * (frame.columns.nlevels - 1)
        column = (name, *suffix) if isinstance(frame.columns, pd.MultiIndex) else name
        while column in frame or column in frame.index.names:
            name += "_"
            column = (name, *suffix) if isinstance(frame.columns, pd.MultiIndex) else name
        frame = frame.copy()
        frame[column] = frame[source].map(labels)
    safe = frame.copy()
    for index, dtype in enumerate(frame.dtypes):
        if not pd.api.types.is_numeric_dtype(dtype):
            safe.isetitem(index, frame.iloc[:, index].map(_spreadsheet_value))
    safe.columns = _spreadsheet_axis(safe.columns)
    if table.keep_index:
        safe.index = _spreadsheet_axis(safe.index)
    path = _output_path(stem_prefix + table.name, ".csv")
    try:
        safe.to_csv(path, index=table.keep_index, encoding="utf-8")
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path


def _save_workflow_tables(tables: list[OutputTable], *, stem_prefix: str) -> list[Path]:
    paths = []
    try:
        for table in tables:
            paths.append(_save_workflow_csv(table, stem_prefix=stem_prefix))
    except Exception:
        for path in paths:
            path.unlink(missing_ok=True)
        raise
    return paths


def _complete_review_proposal(draft: WorkflowDraft, decisions: set[Decision]) -> list[Path]:
    prefix = f"review-{draft.revision}-"
    tables = []
    if "groups" in decisions:
        groups = [{
            **asdict(group.key), **asdict(group.fields),
            "display_label": group.display_label, "evidence": group.evidence,
        } for group in draft.review.groups if group.has_fields]
        tables.append(OutputTable("groups", pd.DataFrame(groups)))
        if draft.review.aggregation:
            group_by_key = {group.key: group.fields.aggregation_group for group in draft.review.groups}
            membership = [{**member.model_dump(), "aggregation_group": group_by_key[member.key()]}
                          for member in draft.review.aggregation.members]
            tables.append(OutputTable("membership", pd.DataFrame(membership)))
    if "exclusions" in decisions:  # a CSV has no length limit, unlike the chat text it replaces
        tables.append(OutputTable("exclusions", pd.DataFrame([{
            "dataset": fit.display_label, "source_file": fit.source_file, "analysis_id": fit.analysis_id,
            "fit_uid": fit.fit_uid, **(fit.decision or {}),
        } for fit in draft.review.exclusion_candidates])))
    return _save_workflow_tables(tables, stem_prefix=prefix)


async def _deliver_analysis_review(context: TurnContext) -> bool:
    turn = turn_files.get()
    if turn is None or turn.review_revision is None:
        return False
    revision = turn.review_revision
    draft = await asyncio.to_thread(_get_analysis_review, revision)
    preview, inline = _render_analysis_review_preview(draft)
    receipt = await context.send_activity(preview)
    if draft.pending and not _connector_acknowledged(receipt):
        await context.send_activity(_REVIEW_DELIVERY_RETRY)
        return True
    if inline:
        await asyncio.to_thread(_mark_analysis_review_delivered, revision, inline)

    # Keep the bounded, tool-safe preview available for the owner's natural-language follow-up.
    history = _CHAT_HISTORIES.get(turn.owner, [])
    model_preview, _ = _render_analysis_review_preview(draft, include_commands=False)
    _CHAT_HISTORIES[turn.owner] = [*history[-19:], {"role": "assistant", "content": model_preview}]

    details = draft.pending - inline
    if not details:
        return True
    commands = {
        decision: f"After reviewing the complete {decision} proposal, send {command}"
        for decision, command in zip(sorted(draft.pending), draft.confirmation_commands())
        if decision in details
    }
    delivered = set()
    paths = await asyncio.to_thread(_complete_review_proposal, draft, details)
    if await _send_file_consent_cards(context, proposal=paths,
                                      review_commands=[commands[d] for d in sorted(details)]):
        delivered |= details
    if delivered:
        await asyncio.to_thread(_mark_analysis_review_delivered, revision, delivered, full_details=True)
    if delivered != details:
        await context.send_activity(_REVIEW_DELIVERY_RETRY)
    return True


def _reserve_query_points(count: int) -> None:
    turn = turn_files.get()
    if turn:
        if turn.query_points + count > MAX_QUERY_POINTS:
            raise WorkflowError(f"Select up to {MAX_QUERY_POINTS} query points across all requests in this turn.")
        turn.query_points += count


def _workflow_parse(path: Path) -> PrismDoc:
    try:
        return _parse_file(path)[1]
    except Exception as exc:
        logger.warning("Could not parse an owned Prism workflow input (%s).", type(exc).__name__)
        raise WorkflowError("Could not parse a selected Prism file.") from None


def _workflow_preview(frame: pd.DataFrame, *, columns: list[str] | None = None) -> str:
    if frame.empty:
        return ""
    preview = table_preview(frame if columns is None else frame[columns])
    header = " · ".join(_inventory_label(str(label)[:80]) for label in preview.data.columns)
    lines = [
        " · ".join(_inventory_label(str(value)[:80]) for value in row)
        for row in preview.data.itertuples(index=False, name=None)
    ]
    return "\n" + "\n".join([header, *lines]) + f"\n{preview.total_rows} rows in the CSV."


def query_saved_curve(
    filename: str, analysis: str, dataset: str, axis: CurveAxis, values: list[float],
) -> str:
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    try:
        if axis not in ("x", "y", "ecx") or not analysis or not dataset:
            raise WorkflowError("Select an analysis, a dataset, and one axis (x, y or ecx).")
        validated = _WORKFLOW_QUERY_VALUES.validate_python(values)
        _reserve_query_points(len(validated))
        frame = curve_lookup(_workflow_parse(path), dataset, analysis=analysis, **{axis: validated})
        frame["source_file"] = filename
        _queue_output(_save_workflow_csv(OutputTable("saved-curve-query", frame)))
    except ValidationError as exc:
        return _validation_message(exc)
    except KeyError as exc:  # missing analysis/dataset: message lists the real names for a retry
        return _inventory_label(str(exc.args[0] if exc.args else exc)[:768])
    except (ValueError, OverflowError) as exc:
        return _inventory_label(str(exc)[:512])
    return (
        "**Saved curve query** · concentration is unlogged. Units are unknown. "
        "ECx is the percentage of the fitted Bottom-to-Top response range. "
        "An unknown extrapolation flag means the observed range could not be verified."
        + _workflow_preview(frame, columns=[f"requested_{axis}", "inferred_x", "inferred_y",
                                           "inferred_ecx", "extrapolated"])
    )


def _find_table(doc: PrismDoc, table_name: str) -> tuple[str, TableModel] | None:
    """Case-insensitive table lookup.

    Source / Call Chain
    -------------------
    - Operates on: ``PrismDoc.tables`` dict (``prism_extractor/models/containers.py``)
    - Returns: ``TableModel`` (``prism_extractor/models/containers.py``)
    - Called by: ``tool_show_table``, ``tool_show_long_format``, ``tool_plot_raw``

    Parameters
    ----------
    doc : PrismDoc
        Parsed document.
    table_name : str
        User-supplied table name.

    Returns
    -------
    tuple[str, TableModel] | None
        (actual_key, TableModel) if found, else None.
    """
    # Note 23: Case-insensitive lookup avoids forcing the user or AI model to
    # remember exact capitalisation of table or analysis names. Comparing
    # tname.lower() == table_name.lower() is more robust than an exact match
    # and works for names like "Body Weight" vs "body weight". This is a
    # common pattern when mapping user-supplied strings to internal keys.
    for tname, tobj in doc.tables.items():
        if tname.lower() == table_name.lower():
            return (tname, tobj)
    return None


def _find_analysis(doc: PrismDoc, name: str) -> tuple[str, AnalysisModel] | None:
    """Case-insensitive analysis lookup.

    Source / Call Chain
    -------------------
    - Operates on: ``PrismDoc.analyses`` dict (``prism_extractor/models/containers.py``)
    - Returns: ``AnalysisModel`` (``prism_extractor/models/containers.py``)
    - Called by: ``tool_show_results``, ``tool_show_analysis_summary``,
      ``tool_plot_fitted``, ``tool_plot_summary``, ``tool_export_analyses``

    Parameters
    ----------
    doc : PrismDoc
        Parsed document.
    name : str
        User-supplied analysis name.

    Returns
    -------
    tuple[str, AnalysisModel] | None
        (actual_key, AnalysisModel) if found, else None.
    """
    lower = name.lower()
    for aname, aobj in doc.analyses.items():
        if aname.lower() == lower:
            return (aname, aobj)
    # Partial match: user may supply just the analysis or table portion
    for aname, aobj in doc.analyses.items():
        if lower in aname.lower() or aname.lower().startswith(lower):
            return (aname, aobj)
    return None


def _cols_preview(columns, limit: int = 5) -> str:
    """Return a truncated column list string.

    Source / Call Chain
    -------------------
    - Operates on: ``pandas.Index`` from ``TableModel.data.columns``
      (``prism_extractor/models/containers.py``)
    - Called by: ``tool_list_tables``, ``tool_analyze_file``

    Parameters
    ----------
    columns : Index-like
        DataFrame column index (or any iterable).
    limit : int
        Maximum number of column names to include (default 5).

    Returns
    -------
    str
        Comma-separated column names, possibly truncated.
    """
    cols = list(columns)[:limit]
    text = ", ".join(str(c) for c in cols)
    if len(columns) > limit:
        text += ", ..."
    return text


def _export_tables(doc: PrismDoc, prism_path: Path) -> list[str]:
    """Export all tables to CSV + summary.json.  Returns list of created filenames.

    Source / Call Chain
    -------------------
    - Reads: ``PrismDoc.tables`` (``prism_extractor/models/containers.py``)
      → each ``TableModel.data`` is a ``pandas.DataFrame``
    - Reads: ``PrismDoc.metadata`` → ``DocumentMeta`` (``prism_extractor/models/parsers.py``)
    - Reads: ``PrismDoc.analyses`` → ``AnalysisModel`` (``prism_extractor/models/containers.py``)
    - Writes to: ``EXPORT_DIR`` (``analysis_output/``)
    - Mirrors: ``analyze_prism.py`` standalone export logic
    - Called by: ``tool_export_data``, ``tool_analyze_file``

    Parameters
    ----------
    doc : PrismDoc
        The parsed document whose tables will be exported.
    prism_path : Path
        The original .prism file path — recorded in summary.json.

    Returns
    -------
    list[str]
        Filenames (not full paths) of every file created in EXPORT_DIR.
    """
    created = []                     # Accumulator for created filenames.

    # ── Write one CSV per table ───────────────────────────────────────
    for table_name, table in doc.tables.items():
        # Sanitise the table name so it's safe for use as a filename.
        safe_name = table_name.replace(" ", "_").replace("/", "_")
        csv_path = _output_path(safe_name, ".csv")
        has_prism_axis = any(
            name in {"XData", "RowTitles"} for name in table.data.index.names
        )
        table.data.to_csv(csv_path, index=has_prism_axis)
        created.append(csv_path.name)
        _queue_output(csv_path)

    # ── Build and write summary.json ──────────────────────────────────
    metadata = doc.metadata
    summary_data = {
        "file": str(prism_path),   # Source file for traceability.
        "metadata": {
            "creator": metadata.creator,            # Who created the Prism file.
            "created": metadata.created,            # Creation timestamp.
            "format_version": metadata.format_version,  # Prism format version.
        },
        "tables": {
            name: {
                "shape": list(table.data.shape),                    # [rows, cols]
                "columns": [str(c) for c in table.data.columns],   # Column names.
                "row_count": len(table.data),                       # Row count.
            }
            for name, table in doc.tables.items()
        },
        "analyses": {
            name: {
                "source_table": (
                    analysis.input_tables[0] if analysis.input_tables else "Unknown"
                ),
                "analysis_type": analysis.analysis_type,
            }
            for name, analysis in doc.analyses.items()
        }
        if doc.analyses
        else {},
    }

    summary_path = _output_path("summary", ".json")
    # Note 24: json.dump's default=str parameter is a fallback serialiser.
    # When json.dump encounters a value it does not know how to serialise
    # (e.g. a datetime, numpy int64, or pandas Timestamp), it calls str()
    # on it instead of raising TypeError. This is a pragmatic choice for
    # diagnostic/export JSON where lossy string conversion is preferable to
    # a crash. For production APIs where type fidelity matters, define a
    # custom JSONEncoder instead.
    with open(summary_path, "w") as f:
        json.dump(summary_data, f, indent=2, default=str)  # default=str handles
                                                            # non-serialisable types.
    created.append(summary_path.name)
    _queue_output(summary_path)

    return created


def _metadata_block(meta: DocumentMeta) -> str:
    """Format full metadata as a markdown table.

    Source / Call Chain
    -------------------
    - Operates on: ``DocumentMeta`` (``prism_extractor/models/parsers.py``)
    - Accesses: ``meta.creator``, ``meta.created``, ``meta.format_version``,
      ``meta.sheet_attributes_map``
    - Called by: ``tool_get_metadata``, ``tool_analyze_file``

    Parameters
    ----------
    meta : DocumentMeta
        The metadata object from PrismDoc.metadata.

    Returns
    -------
    str
        A complete markdown table string ready for send_activity().
    """
    # Start with the three standard fields.
    lines = [
        f"| Creator | {meta.creator or '—'} |",
        f"| Created | {meta.created or '—'} |",
        f"| Format Version | {meta.format_version or '—'} |",
    ]

    # Pydantic v2 exposes allowed undeclared metadata through model_extra.
    for key, value in (meta.model_extra or {}).items():
        if not key.startswith("_"):
            label = key.replace("|", "\\|").replace("\n", " ").replace("\r", " ")
            text = str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")
            lines.append(f"| {label} | {text} |")

    # If the metadata includes a sheet_attributes_map, list sheet titles.
    sam = meta.sheet_attributes_map
    if sam:
        sheet_names = ", ".join(
            attr.get("title", sid[:8]) if isinstance(attr, dict) else str(attr)
            for sid, attr in sam.items()
        )
        lines.append(f"| Sheets | {sheet_names} |")

    # Assemble the final markdown table with header.
    header = "| Field | Value |\n|---|---|"
    return header + "\n" + "\n".join(lines)


# ---------------------------------------------------------------------------
# Tool Functions (20)
# ---------------------------------------------------------------------------
# Each tool_* function encapsulates one bot capability and returns a plain
# markdown string.  They are called in two ways:
#   1. By the AI agent (ai_agent.py) via Azure OpenAI function-calling —
#      the model selects a tool from the 20 JSON schemas in TOOLS[],
#      and process_message() dispatches to TOOL_REGISTRY[name].
#   2. By the legacy slash-command router in on_message() when the AI
#      agent is unavailable.
# All functions are stateless and framework-independent (no TurnContext),
# making them easy to test in isolation.
# ---------------------------------------------------------------------------


def tool_list_files() -> str:
    """List all available .prism files that can be used with other tools.

    Source / Call Chain
    -------------------
    - Calls: ``_available_files()`` (this file, ``app.py``)
      which scans ``PRISM_FILES_DIR`` (``testing/``) for ``.prism`` / ``.pzf`` files
    - AI agent schema: ``list_files`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/list``
    """
    files = _available_files()
    if not files:
        return "No .prism files found in the data directory."
    parts = [f"**Available Prism files** ({len(files)}):\n"]
    for f in files:
        display = _source_display_name(f)
        suffix = f" ({_inventory_label(display[:_INLINE_REVIEW_LABEL_CHARS])})" if display != f else ""
        parts.append(f"- `{f}`{suffix}")
    return "\n".join(parts)


def tool_parse_file(filename: str) -> str:
    """Parse a Prism file and return a compact summary.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` (this file) → ``PrismParser`` (``prism_extractor/parser.py``)
    - Reads: ``PrismDoc.metadata`` → ``DocumentMeta`` (``prism_extractor/models/parsers.py``)
    - AI agent schema: ``parse_file`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/parse <file>``, ``/info <file>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, summary = _parse_file(path)
    meta = doc.metadata
    return (
        f"**File:** {path.name}\n\n"
        f"| Metric | Value |\n|---|---|\n"
        f"| Tables | {summary['tables']} |\n"
        f"| Analyses | {summary['analyses']} |\n"
        f"| Raw Datasets | {summary['datasets']} |\n"
        f"| Creator | {meta.creator or '—'} |\n"
        f"| Created | {meta.created or '—'} |\n"
        f"| Format Version | {meta.format_version or '—'} |"
    )


def tool_get_metadata(filename: str) -> str:
    """Return full document metadata as a markdown table.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``_metadata_block()`` (this file) to format ``DocumentMeta``
      (``prism_extractor/models/parsers.py``)
    - AI agent schema: ``get_metadata`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/metadata <file>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    return f"**Metadata for {path.name}:**\n\n{_metadata_block(doc.metadata)}"


def tool_list_tables(filename: str) -> str:
    """List all tables in a Prism file with shapes and column previews.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Reads: ``PrismDoc.tables`` → dict of ``TableModel`` (``prism_extractor/models/containers.py``)
    - Calls: ``_cols_preview()`` (this file) for column name truncation
    - AI agent schema: ``list_tables`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/tables <file>``, ``/list-tables <file>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    rows = []
    for name, table in doc.tables.items():
        shape = table.data.shape
        rows.append(f"| {name} | {shape[0]} | {shape[1]} | {_cols_preview(table.data.columns)} |")
    header = "| Table | Rows | Cols | Columns |\n|---|---|---|---|"
    return f"**Tables in {path.name}:**\n\n{header}\n" + "\n".join(rows)


def tool_show_table(filename: str, table_name: str) -> str:
    """Show the first 10 rows of a specific table.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``_find_table()`` (this file) → case-insensitive lookup in ``PrismDoc.tables``
    - Reads: ``TableModel.data`` (``pandas.DataFrame``) from ``prism_extractor/models/containers.py``
    - AI agent schema: ``show_table`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/show <file> <table>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    matched = _find_table(doc, table_name)
    if not matched:
        return f"Table **{table_name}** not found. Available: {', '.join(doc.list_tables())}"
    tname, tobj = matched
    preview = tobj.data.head(10).to_markdown()
    return f"**{tname}** ({tobj.data.shape[0]} rows x {tobj.data.shape[1]} cols):\n\n{preview}"


def tool_show_long_format(filename: str, table_name: str) -> str:
    """Show a table in long (melted) format — first 15 rows.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``_find_table()`` (this file) → lookup in ``PrismDoc.tables``
    - Calls: ``TableModel.to_long_format()`` (``prism_extractor/models/containers.py``)
      which melts the wide DataFrame into long format using ``pandas.melt``
    - AI agent schema: ``show_long_format`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/long <file> <table>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    matched = _find_table(doc, table_name)
    if not matched:
        return f"Table **{table_name}** not found. Available: {', '.join(doc.list_tables())}"
    tname, tobj = matched
    long_df = tobj.to_long_format()
    preview = long_df.head(15).to_markdown()
    return f"**{tname}** — long format ({long_df.shape[0]} rows x {long_df.shape[1]} cols):\n\n{preview}"


def tool_list_analyses(filename: str) -> str:
    """List all analyses with types, inputs, result tables, and parse status.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Reads: ``PrismDoc.analyses`` → dict of ``AnalysisModel`` (``prism_extractor/models/containers.py``)
    - Calls: ``AnalysisModel.get_summary()`` (``prism_extractor/models/containers.py``)
    - AI agent schema: ``list_analyses`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/analyses <file>``, ``/list-analyses <file>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    if not doc.analyses:
        return "No analyses found in this file."
    parts = [f"**Analyses in {path.name}:**\n"]
    for aname, analysis in doc.analyses.items():
        s = analysis.get_summary()
        inputs = ", ".join(analysis.input_tables) if analysis.input_tables else "—"
        result_names = ", ".join(analysis.result_tables.keys()) if analysis.result_tables else "—"
        parts.append(f"### {aname}")
        parts.append(f"- **Type:** {analysis.analysis_type}")
        parts.append(f"- **Input tables:** {inputs}")
        parts.append(f"- **Result tables ({s['results']}):** {result_names}")
        if s.get("parsed"):
            parts.append("- **Results parsed:** ✅ (use `/summary` to view)")
        elif s.get("parse_error"):
            parts.append(f"- **Parse error:** {s['parse_error']}")
        if analysis.metadata:
            meta_str = json.dumps(analysis.metadata, indent=2, default=str)
            if len(meta_str) > 500:
                meta_str = meta_str[:500] + "\n  ..."
            parts.append(f"- **Metadata:**\n```json\n{meta_str}\n```")
        parts.append("")
    return "\n".join(parts)


def tool_show_results(filename: str, analysis_name: str) -> str:
    """Show result tables for a specific analysis.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``_find_analysis()`` (this file) → lookup in ``PrismDoc.analyses``
    - Reads: ``AnalysisModel.result_tables`` → dict of ``TableModel``
      (``prism_extractor/models/containers.py``)
    - AI agent schema: ``show_results`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/results <file> <analysis>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    if not doc.analyses:
        return "No analyses found in this file."
    matched = _find_analysis(doc, analysis_name)
    if not matched:
        return f"Analysis **{analysis_name}** not found. Available: {', '.join(doc.list_analyses())}"
    aname, aobj = matched
    if not aobj.result_tables:
        return f"Analysis **{aname}** has no result tables."
    parts = [f"**Result tables for analysis {aname}:**\n"]
    for rname, rtable in aobj.result_tables.items():
        parts.append(f"**{rname}** ({rtable.data.shape[0]}r x {rtable.data.shape[1]}c):\n")
        parts.append(rtable.data.head(10).to_markdown())
        parts.append("")
    return "\n".join(parts)


def tool_show_analysis_summary(filename: str, analysis_name: str) -> str:
    """Show a curve-fit / regression summary for a specific analysis.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``_find_analysis()`` (this file) → lookup in ``PrismDoc.analyses``
    - Calls: ``AnalysisModel.summary_df()`` (``prism_extractor/models/containers.py``)
      which builds a MultiIndex DataFrame from parsed regression results
      (``prism_extractor/models/results.py``)
    - AI agent schema: ``show_analysis_summary`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/summary <file> <analysis>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    if not doc.analyses:
        return "No analyses found in this file."
    matched = _find_analysis(doc, analysis_name)
    if not matched:
        return f"Analysis **{analysis_name}** not found. Available: {', '.join(doc.list_analyses())}"
    aname, aobj = matched
    sdf = aobj.summary_df()
    if sdf.empty:
        if aobj.parse_error:
            return f"**{aname}** — results could not be parsed: {aobj.parse_error}"
        return f"**{aname}** — no parsed regression/curve-fit results available."
    # Flatten MultiIndex columns for readable markdown.
    sdf.columns = [f"{g}:{n}" for g, n in sdf.columns]
    preview = sdf.to_markdown(index=False)
    return f"**Analysis summary — {aname}:**\n\n{preview}"


def tool_export_data(filename: str, format: str = "wide") -> str:
    """Export all tables to CSV + summary.json and return the file list.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Wide format: calls ``_export_tables()`` (this file) which writes
      ``TableModel.data.to_csv()`` for each table
    - Long format: calls ``TableModel.to_long_format()``
      (``prism_extractor/models/containers.py``) then writes CSV
    - Writes to: ``EXPORT_DIR`` (``analysis_output/``)
    - AI agent schema: ``export_data`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/export <file>``, ``/export-long <file>``

    Parameters
    ----------
    format : str
        'wide' (default) exports tables as-is; 'long' melts each table to
        long format before writing.
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    if format == "long":
        exported = []
        for tname, table in doc.tables.items():
            safe = tname.replace(" ", "_").replace("%", "pct")
            csv_path = _output_path(safe, ".csv")
            table.to_long_format().to_csv(csv_path, index=False)
            exported.append(csv_path.name)
            _queue_output(csv_path)
        listing = "\n".join(f"- {f}" for f in exported)
        return f"**Exported {len(exported)} files (long format):**\n\n{listing}"
    else:
        exported = _export_tables(doc, path)
        listing = "\n".join(f"- {f}" for f in exported)
        return f"**Exported {len(exported)} files:**\n\n{listing}"


def tool_analyze_file(filename: str) -> str:
    """Full analysis pipeline: metadata + tables + analyses + CSV export.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``_metadata_block()`` (this file) → formats ``DocumentMeta``
      (``prism_extractor/models/parsers.py``)
    - Calls: ``_cols_preview()`` (this file) for column name truncation
    - Calls: ``_export_tables()`` (this file) → writes CSVs + summary.json
    - Reads: ``PrismDoc.tables``, ``PrismDoc.analyses``, ``PrismDoc.metadata``
      (all from ``prism_extractor/models/containers.py``)
    - AI agent schema: ``analyze_file`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/analyze <file>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, summary = _parse_file(path)
    meta = doc.metadata
    parts = [f"## Full Analysis: {path.name}\n"]
    parts.append("### Metadata\n")
    parts.append(_metadata_block(meta))
    parts.append("\n### Summary\n")
    parts.append(
        f"| Metric | Count |\n|---|---|\n"
        f"| Tables | {summary['tables']} |\n"
        f"| Analyses | {summary['analyses']} |\n"
        f"| Raw Datasets | {summary['datasets']} |"
    )
    parts.append("\n### Tables\n")
    parts.append("| Table | Rows | Cols | Columns (first 5) | Index |\n|---|---|---|---|---|")
    for tname, table in doc.tables.items():
        idx = table.data.index.name if hasattr(table.data.index, "name") and table.data.index.name else "RangeIndex"
        parts.append(
            f"| {tname} | {table.data.shape[0]} | {table.data.shape[1]} "
            f"| {_cols_preview(table.data.columns)} | {idx} |"
        )
    if doc.analyses:
        parts.append("\n### Analyses\n")
        parts.append("| Analysis | Type | Inputs | Result Tables |\n|---|---|---|---|")
        for aname, analysis in doc.analyses.items():
            inputs = ", ".join(analysis.input_tables) if analysis.input_tables else "—"
            result_names = ", ".join(analysis.result_tables.keys()) if analysis.result_tables else "—"
            label = aname.replace("|", "\\|").replace("\n", " ").replace("\r", " ")
            parts.append(f"| {label} | {analysis.analysis_type} | {inputs} | {result_names} |")
    exported = _export_tables(doc, path)
    parts.append("\n### Exported Files\n")
    for fname in exported:
        parts.append(f"- {fname}")
    return "\n".join(parts)


def tool_list_raw_datasets(filename: str) -> str:
    """List all raw dataset IDs and titles.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Reads: ``PrismDoc.raw_datasets`` (``prism_extractor/models/containers.py``)
      which contains the unprocessed JSON from the Prism ZIP archive
    - AI agent schema: ``list_raw_datasets`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/raw <file>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    if not doc.raw_datasets:
        return "No raw datasets found in this file."
    parts = [f"**Raw datasets in {path.name}** ({len(doc.raw_datasets)}):\n"]
    for did, dobj in doc.raw_datasets.items():
        title = "—"
        if isinstance(dobj, dict):
            title = dobj.get("title", dobj.get("name", "—"))
            if isinstance(title, dict):
                title = title.get("string", str(title))
        parts.append(f"- `{did}` — {title}")
    return "\n".join(parts)


def tool_show_raw_dataset(filename: str, dataset_id: str) -> str:
    """Show the JSON content of a specific raw dataset.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Reads: ``PrismDoc.raw_datasets[key]`` (``prism_extractor/models/containers.py``)
    - Uses: ``json.dumps()`` to format the raw dict as pretty-printed JSON
    - AI agent schema: ``show_raw_dataset`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/raw-dataset <file> <id>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    if not doc.raw_datasets:
        return "No raw datasets found in this file."
    matched_key = None
    for k in doc.raw_datasets:
        if k.lower() == dataset_id.lower() or dataset_id.lower() in k.lower():
            matched_key = k
            break
    if not matched_key:
        return (
            f"Dataset `{dataset_id}` not found. "
            f"Available: {', '.join(list(doc.raw_datasets.keys())[:10])}"
        )
    raw = doc.raw_datasets[matched_key]
    content = json.dumps(raw, indent=2, default=str)
    if len(content) > 3000:
        content = content[:3000] + "\n... (truncated)"
    return f"**Raw dataset `{matched_key}`:**\n\n```json\n{content}\n```"


# ---------------------------------------------------------------------------
# Source-code introspection tool
# ---------------------------------------------------------------------------
# Allows the AI agent (or users via slash commands) to read project source
# code.  Supports listing available modules, showing full files (truncated
# to 200 lines), or extracting a specific function/class by name.
# Maps logical module names to their file paths (relative to app dir).
_CODE_MAP: dict[str, str] = {
    "app":              "app.py",
    "ai_agent":         "ai_agent.py",
    "config":           "config.py",
    "parser":           "prism_extractor/parser.py",
    "base_extractor":   "prism_extractor/extractors/base.py",
    "data_extractor":   "prism_extractor/extractors/data.py",
    "analysis_extractor": "prism_extractor/extractors/analysis.py",
    "models_containers": "prism_extractor/models/containers.py",
    "models_parsers":   "prism_extractor/models/parsers.py",
    "models_results":   "prism_extractor/models/results.py",
    "plotting_plotter": "prism_extractor/plotting/plotter.py",
    "skill_plotting":   "skills/prism_plotting/plotting.py",      # plot, plot_parameters
    "skill_data_table": "skills/prism_data_table/data_table.py",  # build, fit_table, set_rule
    "start_server":     "start_server.py",
}


def tool_show_source_code(module: str, symbol: str = "") -> str:
    """Return source code from a project module, optionally filtered to a symbol.

    Source / Call Chain
    -------------------
    - Reads: source files on disk via ``_CODE_MAP`` (maps logical names to file paths)
    - Calls: ``_extract_symbol()`` (this file) for symbol-level extraction
    - AI agent schema: ``show_source_code`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/code <module> [symbol]``

    Parameters
    ----------
    module : str
        Logical module name (e.g. 'parser', 'data_extractor', 'app').
        Use 'list' to see all available modules.
    symbol : str, optional
        Function or class name to extract (e.g. 'PrismParser', 'tool_export_data').
        If empty, returns the full file (truncated to 200 lines).
    """
    # List mode
    if module.lower() == "list":
        lines = ["**Available source modules:**\n"]
        for key, path in _CODE_MAP.items():
            lines.append(f"- `{key}` → {path}")
        return "\n".join(lines)

    # Resolve module
    file_rel = _CODE_MAP.get(module.lower())
    if not file_rel:
        return (
            f"Unknown module `{module}`. "
            f"Available: {', '.join(_CODE_MAP.keys())}. Use module='list' to see paths."
        )

    file_path = Path(_app_dir) / file_rel
    if not file_path.is_file():
        return f"Source file not found: {file_rel}"

    source = file_path.read_text(encoding="utf-8")

    # If a specific symbol requested, extract it
    if symbol:
        snippet = _extract_symbol(source, symbol)
        if snippet:
            return f"**`{symbol}`** from `{file_rel}` —\n\n```python\n{snippet}\n```"
        return f"Symbol `{symbol}` not found in `{file_rel}`. Showing first 120 lines instead.\n\n```python\n" + "\n".join(source.splitlines()[:120]) + "\n```"

    # Full file — truncate
    lines = source.splitlines()
    if len(lines) > 200:
        preview = "\n".join(lines[:200])
        return f"**{file_rel}** ({len(lines)} lines, showing first 200):\n\n```python\n{preview}\n```\n\n*(truncated — ask for a specific symbol for more detail)*"
    return f"**{file_rel}** ({len(lines)} lines):\n\n```python\n{source}\n```"


def _extract_symbol(source: str, symbol: str) -> str | None:
    """Extract a top-level function or class definition from source text.

    Source / Call Chain
    -------------------
    - Pure string operation (no external dependencies)
    - Called by: ``tool_show_source_code``

    Note 27: This is source-code introspection without the AST module.
    Instead of parsing Python syntax into an abstract syntax tree (which
    would be the "correct" approach), it uses indentation rules: a new
    def/class at the same or lesser indent level signals the end of the
    previous block. This is simpler and sufficient for well-formatted code,
    but would fail on unusual nesting. The trade-off (simplicity vs. rigour)
    is intentional for a diagnostic/education tool.
    """
    lines = source.splitlines()
    start = None
    indent = None

    for i, line in enumerate(lines):
        stripped = line.lstrip()
        # Match def or class with the symbol name
        if stripped.startswith((f"def {symbol}", f"class {symbol}")):
            start = i
            indent = len(line) - len(stripped)
            continue
        # Once we found the start, look for the end
        if start is not None and i > start:
            if stripped == "":
                continue  # skip blank lines
            current_indent = len(line) - len(stripped)
            # A new definition at the same or lesser indent ends our block
            if current_indent <= indent and stripped and not stripped.startswith(('#', '"""', "'''")):
                # Check if this is a new def/class at same level
                if stripped.startswith(("def ", "class ", "@")):
                    return "\n".join(lines[start:i])

    if start is not None:
        return "\n".join(lines[start:])
    return None


# ---------------------------------------------------------------------------
# Plotting Tool Functions
# ---------------------------------------------------------------------------
PLOT_DIR = Path(__file__).parent / "analysis_output" / "plots"
_PLOT_LOCK = Lock()


def _file_source(args: dict) -> list[Path]:
    path = _prism_path(args["filename"])
    return [path] if path else []


def _table_sources(_args: dict) -> list[Path]:
    paths = (_prism_path(name) for name in data_table.load_state(_table_folder())["files"])
    return [path for path in paths if path]


def _table_revision(_args: dict):
    return data_table.load_state(_table_folder()).get("revision")


def _review_sources(revision: str) -> list[Path]:
    paths = (_prism_path(name) for name, _ in _get_analysis_review(revision).fingerprints)
    return [path for path in paths if path]


def _serialize_plot(tool):
    @wraps(tool)
    def run(*args, **kwargs):
        with _PLOT_LOCK:
            return tool(*args, **kwargs)

    return run


def _close_matplotlib_figures(figures: list) -> None:
    for figure in figures:
        if hasattr(figure, "savefig"):
            import matplotlib.pyplot as plt
            plt.close(figure)


def _figures_of(result) -> list:
    return [f for f in (result if isinstance(result, list) else [result]) if hasattr(f, "savefig")]


class _Build:
    """``build(profile) -> Figure`` for one library figure. The figure already drawn for the preview profile is
    reused once; every other profile re-renders with the same data and presentation."""

    def __init__(self, render, presentation, index, spare):
        self.render, self.presentation, self.index, self.spare = render, presentation, index, spare

    def __call__(self, profile):
        if profile.name == self.presentation.profile and self.spare is not None:
            figure, self.spare = self.spare, None
            return figure
        figures = _figures_of(self.render(replace(self.presentation, profile=profile.name)))
        for number, other in enumerate(figures):
            if number != self.index:
                _close_matplotlib_figures([other])
        return figures[self.index]

    def close(self) -> None:
        if self.spare is not None:
            _close_matplotlib_figures([self.spare])
            self.spare = None


def _figure_builds(render, presentation, first) -> list:
    """One build per figure of ``first`` = ``render(presentation)``; ``render(p)`` draws the same figures again."""
    return [_Build(render, presentation, number, figure) for number, figure in enumerate(_figures_of(first))]


def _presentation(tool: str, given: dict, existing: tuple = ()) -> "theme.Presentation":
    """The validated presentation of a figure tool call. ``existing`` names arguments the tool already applies itself
    (xscale, yscale); an argument the tool does not customize is refused, never ignored."""
    values = {k: given[k] for k in PRESENTATION_KEYS if given.get(k) is not None and k not in existing}
    refused = sorted(set(values) - set(CUSTOMIZE_FIELDS[tool]))
    if refused:
        raise ValueError(f"{tool} cannot change {', '.join(refused)}.")
    return theme.Presentation.from_args(values)


def _rejected(tool: str, exc: Exception) -> str:
    record(ToolEvidence(tool, "failed", errors=[str(exc)]))
    return f"**Figure status: failed.** {exc}"


def _csv_cell(value):
    """A plain number stays as written (a negative table value must not gain a quote); other text is neutralised."""
    if isinstance(value, str):
        try:
            float(value)
            return value
        except ValueError:
            pass
    return _spreadsheet_value(value)


def _write_figure_csv(frame: pd.DataFrame, path: Path) -> None:
    """The plotted numbers as CSV; text cells that could run as spreadsheet formulas are neutralised."""
    safe = frame.copy()
    for index, dtype in enumerate(frame.dtypes):
        if not pd.api.types.is_numeric_dtype(dtype):
            safe.isetitem(index, frame.iloc[:, index].map(_csv_cell))
    safe.to_csv(path, index=False, encoding="utf-8")


def _export_full_set(build, stem: str, folder: Path, presentation, tool: str, index: int = 0) -> dict:
    """Write ``<stem>.png`` (Teams preview), ``_full.png`` (300 dpi), ``.svg``, ``.pdf``, ``_data.csv`` and
    ``_provenance.json``. A valid preview is always kept: a role that fails is left out of ``links`` and named in
    ``missing``. Raises only when the preview itself cannot be written."""
    seen = {}

    def collect(fig):
        seen["data"] = plotted_data_frame(fig)
        try:
            seen["series"] = theme.extract_series(fig)
        except Exception:  # the record then offers no per-series options; the export itself is unaffected
            seen["series"] = []
        seen["text"] = {t.get_gid(): " ".join(t.get_text().split()) for t in fig.texts
                        if t.get_gid() in ("figure-title", "figure-subtitle", "figure-caption")}

    report = export_figure_set(build, stem, folder, font_scale=presentation.font_scale, collect=collect)
    if not report.ok or "data" not in seen:
        for path in report.files.values():
            path.unlink(missing_ok=True)
        raise WorkflowError("No chart is available for the selected data.")
    links = {role: report.files[role].name for role in ("full", "svg", "pdf") if role in report.files}
    missing = [role for role in ("full", "svg", "pdf") if role not in links]
    data, provenance = folder / f"{stem}_data.csv", folder / f"{stem}_provenance.json"
    try:
        _write_figure_csv(seen["data"], data)
        links["data"] = data.name
    except Exception as exc:
        data.unlink(missing_ok=True)
        missing.append("data")
        logger.warning("Figure data of %s was not written (%s).", stem, type(exc).__name__)
    call = figure_store.current_call.get()
    sources = figure_store.source_records(call.sources) if call else []
    shown = {k: v for k, v in asdict(presentation).items() if v is not None and k != "profile"}
    details = {
        "figure": f"{stem}.png", "tool": tool, "args": call.args if call else {}, "presentation": shown,
        "revision": call.revision if call else None, "theme": theme.THEME_VERSION, "app_version": APP_VERSION,
        "exported": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sources": [{"name": s["name"], "sha256": s["sha256"]} for s in sources],
        "files": {role: path.name for role, path in report.files.items()},
        "dimensions": {role: list(size) for role, size in report.dimensions.items()},
        "status": report.status, "missing": missing, "layout_issues": report.layout_issues,
    }
    try:
        provenance.write_text(json.dumps(details, indent=2, default=str), encoding="utf-8")
        links["provenance"] = provenance.name
    except Exception as exc:
        provenance.unlink(missing_ok=True)
        missing.append("provenance")
        logger.warning("Figure provenance of %s was not written (%s).", stem, type(exc).__name__)
    for role in missing:
        logger.warning("Figure export: %s of %s is missing (%s).", role, stem, report.status.get(role, "failed"))
    text = seen["text"]
    meta = {"title": text.get("figure-title", ""), "subtitle": text.get("figure-subtitle", ""),
            "caption": text.get("figure-caption", ""), "links": links, "missing": missing}
    turn = turn_files.get()
    if turn:  # a card action redraws from this record; the export itself never depends on it
        try:
            names = {"preview": f"{stem}.png", **links}
            digests = {n: hashlib.sha256((folder / n).read_bytes()).hexdigest() for n in names.values()}
            revision = figure_store.Revision(folder.name, names, shown, digests, time.time(), seen["series"],
                                            {k: meta[k] for k in ("title", "subtitle", "caption")})
            figure = figure_store.create(turn.owner, call, index, revision)
            figure.sources = sources
            figure_store.save(figure)
            meta["figure_id"] = figure.figure_id
        except Exception as exc:
            logger.warning("Figure record of %s was not saved (%s).", stem, type(exc).__name__)
    return meta


def _remove_figure_files(directory: Path, stem: str) -> None:
    for suffix in (".png", "_full.png", ".svg", ".pdf", "_data.csv", "_provenance.json"):
        (directory / f"{stem}{suffix}").unlink(missing_ok=True)


def _save_plot(builds: list, name: str, tool: str = "") -> Path | list[Path]:
    """Export every figure as a full set and return the preview path(s).

    Source / Call Chain
    -------------------
    - Receives: ``_Build`` callables (one per figure) made by ``_figure_builds`` from ``PrismPlotter`` output
      (``prism_extractor/plotting/plotter.py``, rendered with ``_sns.py``)
    - Writes to: the turn's export folder, or ``PLOT_DIR`` (``analysis_output/plots/``) outside a turn
    - Records: ``turn.figure_meta[preview name]`` with the links to the other files; only previews are queued
    - Called by: ``tool_plot_raw``, ``tool_plot_fitted``, ``tool_plot_summary``, ``render_prism_review``
    """
    turn = turn_files.get()
    directory = _export_dir() if turn else PLOT_DIR
    paths, metas = [], {}
    try:
        if turn and len(builds) + len(turn.plots) > MAX_FIGURES:
            raise WorkflowError(f"Select up to {MAX_FIGURES} figures across all requests in this turn.")
        if not builds:
            raise WorkflowError("No chart is available for the selected data.")
        for index, build in enumerate(builds):
            stem = f"{name}_{index}" if len(builds) > 1 else name
            path = _output_path(stem, ".png", directory)
            paths.append(path)
            presentation = getattr(build, "presentation", None) or theme.Presentation()
            metas[path.name] = _export_full_set(build, path.stem, directory, presentation, tool or name, index)
    except Exception:
        for path in paths:
            _remove_figure_files(directory, path.stem)
        raise
    finally:
        for build in builds:
            getattr(build, "close", lambda: None)()
    if turn:
        turn.figure_meta.update(metas)
    return paths[0] if len(paths) == 1 else paths


@_serialize_plot
@figure_store.records_call("render_prism_review", lambda a: _review_sources(a["revision"]),
                           lambda a: a["revision"])
def render_prism_review(
    revision: str, kind: OutputKind, *, settings: dict | None = None,
) -> str:
    """Render a selected view from a current owner-scoped review."""
    try:
        if kind not in OUTPUT_SETTINGS:
            raise WorkflowError("Choose raw, fitted, parameters, saved_results, molecules or aggregate.")
        options = OUTPUT_SETTINGS[kind].model_validate({} if settings is None else settings)
        draft = _get_analysis_review(revision)
        plotter = plotter_for(draft, options)
        _reserve_query_points(len(getattr(options, "ecx", None) or getattr(options, "query_x", None) or []))
        documents = {}
        for filename, _ in draft.fingerprints:
            path = _prism_path(filename)
            if path is None:
                raise WorkflowError("A selected file is unavailable. Regenerate the review preview.")
            documents[filename] = _workflow_parse(path)
        _get_analysis_review(revision)
        output = prepare_output(documents, draft, options, plotter)
    except ValidationError as exc:
        return _validation_message(exc)
    except (ValueError, OverflowError) as exc:
        return _inventory_label(str(exc)[:512])
    except ImportError as exc:
        logger.warning("Prism review rendering dependency unavailable (%s).", type(exc).__name__)
        return "Chart rendering is unavailable on this server. The numeric outputs can still be exported."

    notes = [output.message]
    for table in output.tables:
        if table.name == "fit-audit" and not table.data.empty:
            reasons = table.data.loc[table.data["fit_reason"].notna() | table.data["guide_warnings"].notna()]
            notes.append(_workflow_preview(reasons, columns=["dataset", "fit_reason", "guide_warnings"]))
    try:
        # Every table is a CSV download; chat gets the name and size only.
        tables = [table for table in output.tables if not table.data.empty]
        for table, path in zip(tables, _save_workflow_tables(tables, stem_prefix=f"{kind}-")):
            _queue_output(path)
            notes.append(f"**{_inventory_label(table.name)}**: {len(table.data)} rows in the CSV download {path.name}.")
    except (OSError, UnicodeError) as exc:
        figures = output.figure if isinstance(output.figure, list) else [output.figure]
        _close_matplotlib_figures(figures)
        logger.warning("Could not write Prism review CSVs (%s).", type(exc).__name__)
        return "Could not prepare the review downloads."
    if output.figure is not None:
        try:
            builds = _figure_builds(lambda p: prepare_output(documents, draft, options, plotter, p).figure,
                                    theme.Presentation(), output.figure)
            paths = _save_plot(builds, f"{kind}-review", "render_prism_review")
            for path in paths if isinstance(paths, list) else [paths]:
                _queue_output(path, plot=True)
        except WorkflowError as exc:
            notes.append(str(exc))
        except Exception as exc:
            logger.warning("Could not write Prism review PNG (%s).", type(exc).__name__)
            notes.append("PNG export failed. The CSVs are ready.")
    return "\n".join(note for note in notes if note)


@_serialize_plot
@figure_store.records_call("plot_raw", _file_source)
def tool_plot_raw(filename: str, table_name: str = "", backend: str = "seaborn",
                  xscale: str = "linear", yscale: str = "linear",
                  title: str | None = None, subtitle: str | None = None, caption: str | None = None,
                  legend: str | None = None, font_scale: float | None = None, xlabel: str | None = None,
                  ylabel: str | None = None, xlim: list | None = None, ylim: list | None = None,
                  series: dict | None = None) -> str:
    """Generate a scatter plot of raw table data and save as PNG.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``_find_table()`` (this file) if a specific table is requested
    - Creates: ``PrismPlotter`` (``prism_extractor/plotting/plotter.py``)
      which delegates to either:
        • ``_sns.py`` (``prism_extractor/plotting/_sns.py``) for seaborn/matplotlib
    - Calls: ``PrismPlotter.plot_raw()`` → returns a figure object
    - Calls: ``_save_plot()`` (this file) → writes PNG to ``analysis_output/plots/``
    - AI agent schema: ``plot_raw`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/plot <file> [table]``
    """
    from prism_extractor.plotting import PrismPlotter
    try:
        presentation = _presentation("plot_raw", locals(), existing=("xscale", "yscale"))
    except ValueError as exc:
        return _rejected("plot_raw", exc)
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    plotter = PrismPlotter(backend=backend, n_cols=3, xscale=xscale, yscale=yscale)
    target = doc
    if table_name:
        matched = _find_table(doc, table_name)
        if not matched:
            return f"Table **{table_name}** not found. Available: {', '.join(doc.list_tables())}"
        _, target = matched

    def render(p):
        return plotter.plot_raw(target, presentation=p)

    try:
        first = render(presentation)
    except ValueError as exc:
        if table_name:
            return _rejected("plot_raw", exc)
        return f"Could not plot all tables: {exc}. Try specifying a table name."
    except Exception as exc:
        if table_name:
            raise
        return f"Could not plot all tables: {exc}. Try specifying a table name."
    dest = _save_plot(_figure_builds(render, presentation, first), f"raw_{path.stem}_{table_name or 'all'}",
                      "plot_raw")
    if isinstance(dest, list):
        for path in dest:
            _queue_output(path, plot=True)
        names = ', '.join(f"`{d.name}`" for d in dest)
        return f"**Raw data plot:** {names}"
    _queue_output(dest, plot=True)
    return f"**Raw data plot:** `{dest.name}`"


@_serialize_plot
@figure_store.records_call("plot_fitted", _file_source)
def tool_plot_fitted(filename: str, analysis_name: str, backend: str = "seaborn",
                     xscale: str = "linear", yscale: str = "linear",
                     title: str | None = None, subtitle: str | None = None, caption: str | None = None,
                     legend: str | None = None, font_scale: float | None = None, xlabel: str | None = None,
                     ylabel: str | None = None, xlim: list | None = None, ylim: list | None = None,
                     series: dict | None = None) -> str:
    """Generate a scatter plot with fitted curves overlaid and save as PNG.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``_find_analysis()`` (this file) → lookup in ``PrismDoc.analyses``
    - Creates: ``PrismPlotter`` (``prism_extractor/plotting/plotter.py``)
    - Calls: ``PrismPlotter.plot_fitted()`` → reviewed pipeline
      (``prepare_fitted`` → ``plot_prepared_fitted``, ``plotting/_review.py``);
      draws only fits with a validated saved equation and a linked input
      table/dataset, returns ``None`` otherwise
    - Calls: ``_save_plot()`` (this file) → writes PNG to ``analysis_output/plots/``
    - AI agent schema: ``plot_fitted`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/plot-fitted <file> <analysis>``
    """
    from prism_extractor.plotting import PrismPlotter
    try:
        presentation = _presentation("plot_fitted", locals(), existing=("xscale", "yscale"))
    except ValueError as exc:
        return _rejected("plot_fitted", exc)
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    if not doc.analyses:
        return "No analyses found in this file."
    matched = _find_analysis(doc, analysis_name)
    if not matched:
        return f"Analysis **{analysis_name}** not found. Available: {', '.join(doc.list_analyses())}"
    aname, _ = matched
    plotter = PrismPlotter(backend=backend, n_cols=3, xscale=xscale, yscale=yscale)

    def render(p):
        return plotter.plot_fitted(doc, analysis=aname, presentation=p)

    try:
        fig = render(presentation)
    except ValueError as exc:
        return _rejected("plot_fitted", exc)
    if fig is None:
        return f"**{aname}** has no fitted curves to plot (no parsed regression results)."
    dest = _save_plot(_figure_builds(render, presentation, fig), f"fitted_{path.stem}_{aname}", "plot_fitted")
    if isinstance(dest, list):
        for path in dest:
            _queue_output(path, plot=True)
        names = ', '.join(f"`{d.name}`" for d in dest)
        return f"**Fitted plot:** {names}"
    _queue_output(dest, plot=True)
    return f"**Fitted plot:** `{dest.name}`"


@_serialize_plot
@figure_store.records_call("plot_summary", _file_source)
def tool_plot_summary(filename: str, analysis_name: str, backend: str = "seaborn",
                      yscale: str = "linear",
                      title: str | None = None, subtitle: str | None = None, caption: str | None = None,
                      legend: str | None = None, font_scale: float | None = None, xlabel: str | None = None,
                      ylabel: str | None = None, xlim: list | None = None, ylim: list | None = None,
                      series: dict | None = None) -> str:
    """Generate parameter estimate bar charts for an analysis and save as PNG.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``_find_analysis()`` (this file) → lookup in ``PrismDoc.analyses``
    - Creates: ``PrismPlotter`` (``prism_extractor/plotting/plotter.py``)
    - Calls: ``PrismPlotter.plot_analysis_summary()`` which reads
      ``AnalysisModel.summary_df()`` (``prism_extractor/models/containers.py``)
    - Calls: ``_save_plot()`` (this file) → writes PNG to ``analysis_output/plots/``
    - AI agent schema: ``plot_summary`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/plot-summary <file> <analysis>``
    """
    from prism_extractor.plotting import PrismPlotter
    try:
        presentation = _presentation("plot_summary", locals(), existing=("yscale",))
    except ValueError as exc:
        return _rejected("plot_summary", exc)
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    if not doc.analyses:
        return "No analyses found in this file."
    matched = _find_analysis(doc, analysis_name)
    if not matched:
        return f"Analysis **{analysis_name}** not found. Available: {', '.join(doc.list_analyses())}"
    aname, _ = matched
    plotter = PrismPlotter(backend=backend, n_cols=3, xscale="linear", yscale=yscale)

    def render(p):
        return plotter.plot_analysis_summary(doc, analysis=aname, presentation=p)

    try:
        fig = render(presentation)
    except ValueError as exc:
        return _rejected("plot_summary", exc)
    if fig is None:
        return f"**{aname}** has no summary data to plot."
    dest = _save_plot(_figure_builds(render, presentation, fig), f"summary_{path.stem}_{aname}", "plot_summary")
    if isinstance(dest, list):
        for path in dest:
            _queue_output(path, plot=True)
        names = ', '.join(f"`{d.name}`" for d in dest)
        return f"**Summary plot:** {names}"
    _queue_output(dest, plot=True)
    return f"**Summary plot:** `{dest.name}`"


def tool_export_analyses(filename: str) -> str:
    """Export all analysis summaries to a single CSV and return the file list.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``PrismDoc.summarize_all_analyses()`` (``prism_extractor/models/containers.py``)
      which iterates all ``AnalysisModel`` objects, calls ``summary_df()`` on each,
      and concatenates into one DataFrame
    - Writes to: ``EXPORT_DIR`` (``analysis_output/``)
    - AI agent schema: ``export_analyses`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/export-analyses <file>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    if not doc.analyses:
        return "No analyses found in this file."
    summary_df = doc.summarize_all_analyses()
    if summary_df.empty:
        return "No parseable analysis results to export."
    out = _output_path(f"{path.stem}_analyses", ".csv")
    summary_df.to_csv(out)
    _queue_output(out)
    return (
        f"**Analysis summaries** ({len(summary_df)} rows, {len(summary_df.columns)} columns) "
        f"are in the CSV download: {out.name}.\n\n"
        f"Preview:\n\n{summary_df.head(10).to_markdown()}"
    )


def tool_export_long(filename: str) -> str:
    """Export all tables as a single long-format CSV.

    Source / Call Chain
    -------------------
    - Calls: ``_parse_file()`` → ``PrismParser`` (``prism_extractor/parser.py``)
    - Calls: ``PrismDoc.to_long_format()`` (``prism_extractor/models/containers.py``)
      which calls ``TableModel.to_long_format()`` on each table and concatenates
    - Writes to: ``EXPORT_DIR`` (``analysis_output/``)
    - AI agent schema: ``export_long`` in ``ai_agent.py`` TOOLS[]
    - Slash commands: ``/export-long <file>``
    """
    path = _prism_path(filename)
    if path is None:
        return _file_not_found(filename)
    _, doc, _ = _parse_file(path)
    if not doc.tables:
        return "No tables found in this file."
    long_df = doc.to_long_format()
    if long_df.empty:
        return "Long-format conversion produced an empty DataFrame."
    csv_name = f"{path.stem}_long.csv"
    csv_path = _output_path(Path(csv_name).stem, ".csv")
    csv_name = csv_path.name
    long_df.to_csv(csv_path, index=False)
    _queue_output(csv_path)
    return (
        f"**Exported long-format data** to `{csv_name}` "
        f"({len(long_df)} rows, {len(long_df.columns)} columns)\n\n"
        f"Preview (first 10 rows):\n\n{long_df.head(10).to_markdown(index=False)}"
    )


class _MergeInputError(ValueError):
    """A merge failure that can be explained to the user."""


def _merge_path(filename: str) -> Path:
    path = _prism_path(filename)
    if path is None:
        raise _MergeInputError(_file_not_found(filename))
    return path


def _merge_document(path: Path) -> PrismDoc:
    try:
        _, document, _ = _parse_file(path)
    except Exception as exc:
        logger.warning("Prism merge could not parse an input (%s).", type(exc).__name__)
        raise _MergeInputError(f"Could not parse **{_inventory_label(path.name)}** as a Prism file.") from exc
    return document


def _declared_merge_sheet_ids(document: PrismDoc, filename: str) -> list[str]:
    """Read the original sheet index, including sheets the parser skipped."""
    sheets = (document.metadata.model_extra or {}).get("sheets", {})
    sheet_ids = sheets.get("data", []) if isinstance(sheets, dict) else None
    if not isinstance(sheet_ids, list) or not all(map(safe_component, sheet_ids)):
        raise _MergeInputError(f"Could not read the data sheet list in **{_inventory_label(filename)}**.")
    return list(dict.fromkeys(sheet_ids))


def _merge_label(path: Path, used: set[str]) -> str:
    stem = _sanitize_filename(path.stem).strip(" .") or "file"
    label = stem
    index = 2
    while label.casefold() in used:
        label = f"{stem}-{index}"
        index += 1
    used.add(label.casefold())
    return label


def _merge_csvs(
    merged: PrismDoc,
    *,
    export_long: bool,
    export_tables: bool = False,
    export_analyses: bool = False,
    require_selected_rows: bool = False,
) -> list[Path]:
    """Publish a batch of exports only after every requested CSV is written."""
    created = []

    def write(stem: str, frame: pd.DataFrame) -> None:
        path = _output_path(stem, ".csv")
        created.append(path)
        frame.to_csv(path, index=False)

    try:
        if export_long:
            combined = merged.to_long_format()
            if combined.empty:
                raise _MergeInputError("The selected Prism data has no mergeable rows.")
            if require_selected_rows:
                populated = set(combined["table_source"])
                empty = [name for name in merged.tables if name not in populated]
                if empty:
                    names = ", ".join(map(_inventory_label, empty))
                    raise _MergeInputError(f"These selected tables have no mergeable rows: {names}.")
            write("merged_long", combined)
        if export_tables:
            for name, table in merged.tables.items():
                stem = name.replace(" ", "_").replace("/", "_")
                write(f"merged_{stem}", table.to_long_format())
        if export_analyses:
            summary = merged.summarize_all_analyses()
            if not summary.empty:
                write("merged_analyses", summary.reset_index())
    except Exception as exc:
        for path in created:
            try:
                path.unlink(missing_ok=True)
            except OSError as cleanup_error:
                logger.warning("Prism merge could not remove an incomplete export (%s).", type(cleanup_error).__name__)
        if isinstance(exc, _MergeInputError):
            raise
        logger.warning("Prism merge could not write its CSV batch (%s).", type(exc).__name__)
        raise _MergeInputError("Could not write the merge CSV exports.") from exc

    for path in created:
        _queue_output(path)
    return created


def tool_merge_files(
    filenames: str,
    export_tables: bool = False,
    export_analyses: bool = False,
    export_long: bool = True,
) -> str:
    """Append all Prism table rows to one CSV, with optional companion exports."""
    names = [name.strip() for name in filenames.split(",") if name.strip()]
    if len(names) < 2:
        return "Please provide at least 2 comma-separated filenames to merge."

    try:
        paths = [_merge_path(name) for name in names]
        used_labels: set[str] = set()
        labels = [_merge_label(path, used_labels) for path in paths]
        documents = []
        for path in paths:
            document = _merge_document(path)
            loaded = {table.sheet_id for table in document.tables.values()}
            missing = [sheet_id for sheet_id in _declared_merge_sheet_ids(document, path.name) if sheet_id not in loaded]
            if missing:
                sheets = ", ".join(map(_inventory_label, missing[:5]))
                if len(missing) > 5:
                    sheets += f" and {len(missing) - 5} more"
                raise _MergeInputError(f"Could not read data sheets in **{_inventory_label(path.name)}**: {sheets}.")
            documents.append(document)
        merged = PrismDoc.concat(documents, labels=labels)
        created = _merge_csvs(
            merged, export_long=export_long, export_tables=export_tables, export_analyses=export_analyses,
        )
    except _MergeInputError as exc:
        return str(exc)

    parts = [
        f"**Merged {len(names)} files** into a combined dataset.",
        f"- **Tables:** {len(merged.tables)}",
        f"- **Analyses:** {len(merged.analyses)}",
        f"- **Datasets:** {len(merged.raw_datasets)}",
    ]
    if created:
        parts.append(f"- **Exported:** {len(created)} CSV {'file' if len(created) == 1 else 'files'}")
        parts.extend(f"  - {path.name}" for path in created)
    elif export_tables:
        parts.append("The requested exports contain no data.")
    else:
        parts.append("Use `export_tables`, `export_analyses`, or `export_long` to save output.")
    return "\n".join(parts)


def _merge_table_key(document: PrismDoc, filename: str, reference: str) -> str:
    sheet_ids = _declared_merge_sheet_ids(document, filename)
    loaded = {table.sheet_id: key for key, table in document.tables.items()}
    if reference in sheet_ids:
        matches = [reference]
    else:
        matches = []
        for sheet_id in sheet_ids:
            attributes = document.metadata.sheet_attributes_map.get(sheet_id)
            title = attributes.get("title") if isinstance(attributes, dict) else None
            original_title = title if isinstance(title, str) else (
                sheet_id[:8] if isinstance(attributes, dict) else f"Table_{sheet_id[:8]}"
            )
            if reference == original_title:
                matches.append(sheet_id)
    label = _inventory_label(reference)
    source = _inventory_label(filename)
    if len(matches) > 1:
        ids = ", ".join(
            _inventory_label(sheet_id) + (" (unavailable)" if sheet_id not in loaded else "")
            for sheet_id in matches
        )
        raise _MergeInputError(f"Which table titled **{label}** in **{source}** do you mean? Use a sheet ID: {ids}.")
    if not matches:
        raise _MergeInputError(f"Table not found: **{label}** in **{source}**. Use its exact title or sheet ID.")
    sheet_id = matches[0]
    if sheet_id not in loaded:
        raise _MergeInputError(f"Could not read data sheet **{_inventory_label(sheet_id)}** in **{source}**.")
    return loaded[sheet_id]


def tool_merge_tables(selections: list[dict[str, str]]) -> str:
    """Append rows from specific owned sheets, in selection order."""
    if (
        not isinstance(selections, list)
        or len(selections) < 2
        or any(
            not isinstance(item, dict)
            or item.keys() != {"filename", "table"}
            or any(not isinstance(value, str) or not value.strip() for value in item.values())
            for item in selections
        )
    ):
        return "Provide at least 2 distinct selections with exact filename and table fields."

    documents: dict[Path, tuple[str, PrismDoc]] = {}
    used_labels: set[str] = set()
    selected_docs = []
    labels = []
    seen = set()
    try:
        for item in selections:
            path = _merge_path(item["filename"])
            canonical_path = path.resolve()
            if canonical_path not in documents:
                documents[canonical_path] = (_merge_label(path, used_labels), _merge_document(path))
            label, document = documents[canonical_path]
            key = _merge_table_key(document, path.name, item["table"])
            table = document.tables[key]
            identity = (canonical_path, table.sheet_id)
            if identity in seen:
                raise _MergeInputError(
                    f"Table **{_inventory_label(key)}** in **{_inventory_label(path.name)}** was already selected."
                )
            seen.add(identity)
            selected_docs.append(PrismDoc(document.metadata, tables={key: table}))
            labels.append(label)
        merged = PrismDoc.concat(selected_docs, labels=labels)
        created = _merge_csvs(merged, export_long=True, require_selected_rows=True)
    except _MergeInputError as exc:
        return str(exc)

    return f"**Merged {len(selections)} tables** into one CSV download: {created[0].name}."


def _table_folder() -> Path:
    turn = turn_files.get()
    return turn.uploads if turn else EXPORT_DIR


_TABLE_DOCUMENTS: dict[tuple, PrismDoc] = {}  # parsed files, keyed by path, modified time and size
_TABLE_DOCUMENT_LIMIT = 24


def _table_document(path: Path) -> PrismDoc:
    """Parse once per file version: a real file takes seconds, and every table or chart call needs all of them."""
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if key not in _TABLE_DOCUMENTS:
        document = _merge_document(path)
        while len(_TABLE_DOCUMENTS) >= _TABLE_DOCUMENT_LIMIT:
            _TABLE_DOCUMENTS.pop(next(iter(_TABLE_DOCUMENTS)))
        _TABLE_DOCUMENTS[key] = document
    return _TABLE_DOCUMENTS[key]


def _data_table(state: dict) -> tuple[pd.DataFrame, dict[str, PrismDoc]]:
    """Rebuild the user's table from their selected files and saved rules."""
    documents, prints = {}, {}
    for name in state["files"]:
        path = _merge_path(name)
        documents[name], prints[name] = _table_document(path), data_table.fingerprint(path)
    table = data_table.build(documents, state["rules"], prints)
    saved = state.get("fingerprints") or {}
    # A replaced or edited file must never reuse the previous results: the revision follows file contents.
    table.attrs["files_changed"] = sorted(n for n in prints if n in saved and saved[n] != prints[n])
    if saved != prints or state.get("revision") != table.attrs["revision"]:
        state["fingerprints"], state["revision"] = prints, table.attrs["revision"]
        data_table.save_state(_table_folder(), state)
    return table, documents


def _changed_note(table) -> list:
    changed = table.attrs.get("files_changed") or []
    return [f"Source file changed since the last build, so the table was rebuilt: {', '.join(changed)}."] if changed else []


def _table_columns(table: pd.DataFrame, filters: dict | None) -> dict:
    """Filter keys as the user said them ("donor", "file") resolved to table columns."""
    return {data_table.column(table, key): wanted for key, wanted in (filters or {}).items()}


def tool_build_data_table(filenames: list[str] | str | None = None, show: str = "preview") -> str:
    """Combine files into one enriched long table, save the selection and send the CSV."""
    filenames = filenames or []
    names = [n.strip() for n in (filenames.split(",") if isinstance(filenames, str) else filenames) if n.strip()]
    if [n.lower() for n in names] == ["all"]:
        names = _available_files()
        if not names:
            record(ToolEvidence("build_data_table", "failed", errors=["no Prism files available"]))
            return "No Prism files are available."
    folder = _table_folder()
    state = data_table.load_state(folder)
    if names:
        state["files"] = list(dict.fromkeys(names))
    if not state["files"]:
        record(ToolEvidence("build_data_table", "failed", errors=["no files selected"]))
        return "Name the Prism files to combine."
    try:
        table, _ = _data_table(state)
    except _MergeInputError as exc:
        record(ToolEvidence("build_data_table", "failed", errors=[str(exc)]))
        return str(exc)
    data_table.save_state(folder, state)
    available = _available_files()
    covers = f"Table covers {len(state['files'])} of {len(available)} available files: {', '.join(state['files'])}."
    if len(state["files"]) < len(available):
        covers += f' Say "all files" to include the other {len(available) - len(state["files"])}.'
    text = data_table.summary(table, show)
    text = "\n".join([*_changed_note(table), "", text]) if _changed_note(table) else text
    if show == "preview":
        path = _output_path("prism_data_table", ".csv")
        table.to_csv(path, index=False)
    else:  # groups or gaps: the full list is its own small CSV; the 6 MB data table is not sent again
        path = _output_path(f"prism_table_{show}", ".csv")
        data_table.summary_frame(table, show).to_csv(path, index=False)
    _queue_output(path)
    record(ToolEvidence("build_data_table", "ok", observations=len(table), artifacts=[path.name], queued=1,
                        revision=table.attrs.get("revision"), details={"show": show}))
    turn = turn_files.get()
    if turn:  # live replays: the model wrote "shown above" without showing the table, so the bot posts it
        turn.tables.append(f"{text}\n\n{covers}")
    return (f"{covers}\n{'Built the data table' if show == 'preview' else 'Summary'} (CSV download: {path.name}).\n\n{text}\n\n"
            "The bot posts the table above to the user, as written, in the message below your reply. Say in a few "
            "lines what it shows and name the CSV; do not re-type the table.")


def tool_edit_data_table(field: str, value: str, where: dict | None = None) -> str:
    """Apply one metadata rule to the whole table and keep it for later turns."""
    folder = _table_folder()
    state = data_table.load_state(folder)
    if not state["files"]:
        record(ToolEvidence("edit_data_table", "failed", errors=["no data table yet"]))
        return "Build the data table first."
    try:
        table, _ = _data_table(state)
        state["rules"], report = data_table.set_rule(table, state["rules"], field, value, where)
        # The rule applies to every available file, so say where it matches outside the current table.
        documents, prints, unreadable = {}, {}, []
        for n in (n for n in _available_files() if n not in state["files"]):
            try:  # an unrelated bad file must not block the rule for the selected files
                documents[n], prints[n] = _table_document(_merge_path(n)), data_table.fingerprint(_merge_path(n))
            except _MergeInputError:
                unreadable.append(n)
        rows = data_table.build(documents, [], prints).drop_duplicates(data_table.KEY).to_dict("records") if documents else []
        elsewhere = [r["filename"] for r in rows if data_table._matches(where, r)]
    except (_MergeInputError, ValueError) as exc:
        record(ToolEvidence("edit_data_table", "failed", errors=[str(exc)]))
        return str(exc)
    data_table.save_state(folder, state)
    saved = report["matched"] > 0 or "removed" in report
    record(ToolEvidence("edit_data_table", "partial" if report.get("unresolved") or not saved else "ok",
                        revision=table.attrs.get("revision"),
                        warnings=[f"labels not found: {', '.join(report['unresolved'])}"] if report.get("unresolved") else [],
                        errors=[] if saved else ["the rule matched no dataset"], details=report))
    if "removed" in report:
        return f"Removed {report['removed']} saved rule(s) for {field}; the rule-based values apply again."
    unresolved = ", ".join(report["unresolved"]) or "none"
    unreadable_note = f" Could not read: {', '.join(unreadable)}." if unreadable else ""
    outside = (f"{len(elsewhere)} in other available files (not in the table: "
               f"{', '.join(sorted(set(elsewhere))) or 'none'})")
    # set_rule keeps a rule that matches nothing, so it is saved even then; say that it is not applied yet.
    head = (f"Saved the rule {field} = {value}; it is not applied to any dataset in the current table." if not report["matched"]
            else f"Applied and saved: {field} = {value}.")
    return (f"{head} Matched {report['matched']} datasets in the current table and {outside}. "
            f"Updated {report['updated']}, unchanged {report['unchanged']}. Labels not found: {unresolved}.{unreadable_note}")


@_serialize_plot
@figure_store.records_call("plot_data_table", _table_sources, _table_revision)
def tool_plot_data_table(
    color_by: str = "derived_molecule", panel_by: list[str] | None = None,
    filters: dict | None = None, xscale: str = "log", overlay_fits: bool = True, x_padding_pct: float = 10,
    title: str | None = None, subtitle: str | None = None, caption: str | None = None, legend: str | None = None,
    font_scale: float | None = None, xlabel: str | None = None, ylabel: str | None = None,
    xlim: list | None = None, ylim: list | None = None, series: dict | None = None,
) -> str:
    """Plot the user's data table with linked saved fits and queue only validated PNGs.

    ``x_padding_pct`` (0 to 300) extends each curve past the measured X range on both sides.
    """
    try:
        presentation = _presentation("plot_data_table", locals(), existing=("xscale",))
    except ValueError as exc:
        return _rejected("plot_data_table", exc)
    state = data_table.load_state(_table_folder())
    if not state["files"]:
        record(ToolEvidence("plot_data_table", "failed", errors=["no data table yet"]))
        return "No data table yet. Call build_data_table with the files first."
    turn = turn_files.get()
    try:
        table, documents = _data_table(state)
        styles = data_table.load_styles(_table_folder())
        result = plotting.plot(
            table, documents, _export_dir(), color_by=data_table.column(table, color_by),
            panel_by=[data_table.column(table, c) for c in panel_by or ["filename", "table_title"]],
            filters=_table_columns(table, filters),
            xscale="log" if xscale == "log" else "linear", overlay_fits=overlay_fits,
            name=_figure_stem("prism_plot"), style_state=styles,
            x_padding_pct=min(300.0, max(0.0, float(x_padding_pct))), presentation=presentation,
        )
        result.warnings += _changed_note(table)
    except (_MergeInputError, ValueError) as exc:
        record(ToolEvidence("plot_data_table", "failed", errors=[str(exc)]))
        return f"**Figure status: failed.** {exc}"
    data_table.save_styles(_table_folder(), styles)
    return _queue_figures(result, "plot_data_table", presentation)


def _figure_stem(stem: str) -> str:
    """A PNG name no earlier chart in this turn used, so a second chart never overwrites the first."""
    directory, name, index = _export_dir(), stem, 1
    while (directory / f"{name}_1.png").exists():
        index += 1
        name = f"{stem}-{index}"
    return name


def _queue_figures(result, operation: str = "plot_data_table", presentation=None) -> str:
    """Validate, limit, export and queue a skill's PNGs, then say exactly how many reached the queue.

    ``result.builds[i]`` belongs to ``result.png_paths[i]``; they are filtered and truncated together, so the full
    set exported for a preview always draws that preview's figure.
    """
    turn = turn_files.get()
    presentation = presentation or theme.Presentation()
    rendered = len(result.png_paths)
    builds = [*result.builds, *[None] * (rendered - len(result.builds))]
    pairs = [(path, build, index) for index, (path, build) in enumerate(zip(result.png_paths, builds))
             if plotting.valid_png(path)]  # index: the PNG's position among the tool call's PNGs
    if len(pairs) < rendered:
        result.warnings.append(f"{rendered - len(pairs)} rendered image(s) failed validation and were dropped.")
    if turn:
        room = max(0, MAX_FIGURES - len(turn.plots))
        if len(pairs) > room:
            result.warnings.append(f"Only {MAX_FIGURES} figures can be sent per turn; {len(pairs) - room} omitted.")
            pairs = pairs[:room]
    exported, metas = [], {}
    for path, build, index in pairs:
        if build is None:  # a renderer without per-profile builds: the preview alone
            exported.append((path, build))
            continue
        try:
            metas[path.name] = _export_full_set(build, path.stem, path.parent, presentation, operation, index)
        except Exception as exc:  # the preview is lost with the failed set: drop the figure, keep the others
            logger.warning("Figure export failed for %s (%s).", operation, type(exc).__name__)
            _remove_figure_files(path.parent, path.stem)
            continue
        exported.append((path, build))
    good = [path for path, _ in exported]
    if len(good) < len(pairs):
        result.warnings.append(f"{len(pairs) - len(good)} figure(s) could not be exported and were dropped.")
    result.png_paths, result.builds = good, [build for _, build in exported]
    if result.status != "failed":  # status follows what was actually queued, not what was drawn
        if not good:
            result.status = "failed"
            result.warnings.append("No valid figure could be queued.")
        elif len(good) < rendered:
            result.status = "partial"
    for path in good:
        _queue_output(path, plot=True)
    if turn:
        turn.figure_meta.update(metas)
        turn.figures.requested += rendered
        turn.figures.rendered += len(good)
        turn.figures.queued += len(good)
    record(ToolEvidence(operation, result.status, curves=result.curves, observations=result.raw_points or None,
                        figures=len(good), artifacts=[p.name for p in good], warnings=list(result.warnings),
                        queued=len(good)))
    return result.message()


# Tables pool a molecule across files no more than charts pool it across panels: one group per molecule and file.
_TABLE_GROUP, _TABLE_GROUPING = ["derived_molecule", "filename"], "same molecule, same file"
_NO_OUTLIER_RULE = data_table.OUTLIER_NOT_APPLIED.format(what="these values")


def _fit_table(parameter: str, filters: dict | None, max_relative_se: float | None, outliers: str | None = None):
    """The user's saved fits with their metadata: (all fits, fits to show, hidden counts, parameter name)."""
    state = data_table.load_state(_table_folder())
    if not state["files"]:
        raise ValueError("No data table yet. Call build_data_table with the files first.")
    table, documents = _data_table(state)
    fits = data_table.fit_table(table, documents)
    name = data_table.parameter_name(fits, parameter)
    kept, hidden = data_table.select_fits(fits, name, filters, max_relative_se, outliers, _TABLE_GROUP)
    return fits, kept, hidden, name


def tool_build_fit_table(
    parameter: str = "IC50", layout: str = "long", filters: dict | None = None,
    max_relative_se: float | None = None, outliers: str | None = None,
) -> str:
    """Send the saved fit parameters as a CSV download with a short preview in chat. No review is involved."""
    try:
        fits, kept, hidden, name = _fit_table(parameter, filters, max_relative_se, outliers)
        if kept.empty:
            record(ToolEvidence("build_fit_table", "failed", errors=[f"no {name} fits match"]))
            return (f"No {name} fits match the selection. Hidden: {hidden or 'none'}."
                    + (f"\n{data_table.outlier_note(kept, _TABLE_GROUPING)}" if outliers else ""))
        if layout == "matrix":  # one matrix per file; the CSV stacks them with a filename column
            matrices = data_table.fit_matrix(kept, name)
            full = pd.concat([m.reset_index().assign(filename=f) for f, m in matrices.items()], ignore_index=True)
            full = full[["filename", *[c for c in full.columns if c != "filename"]]].fillna("")
            previews = {f"{name} by molecule, {filename}": matrix.reset_index().head(15)
                        for filename, matrix in matrices.items()}
        elif layout == "summary":  # the library's Dualitas summary: one row per molecule across every kept file
            summary = data_table.molecule_summary(
                kept, [name, *(n for n in ("HillSlope", "Top", "Bottom") if f"{n}_se" in kept)])
            full = summary.reset_index()
            previews = {"Molecule summary, estimate and SE per table (derived, from saved fits)":
                        data_table.summary_preview(summary, 15)}
        else:
            full = kept.drop(columns="hidden_reason")
            previews = {f"{name} of saved fits": data_table.fit_preview(kept, name, rows=15)}
        path = _output_path("prism_molecule_summary" if layout == "summary"
                            else f"prism_fit_{name}_{'matrix' if layout == 'matrix' else 'table'}", ".csv")
        full.to_csv(path, index=False)
        _queue_output(path)
        record(ToolEvidence("build_fit_table", "ok", observations=len(kept), artifacts=[path.name], queued=1,
                            warnings=[f"{n} hidden: {r}" for r, n in hidden.items()]))
    except (_MergeInputError, ValueError) as exc:
        record(ToolEvidence("build_fit_table", "failed", errors=[str(exc)]))
        return str(exc)
    parts = [f"**{len(kept)} of {len(fits)} saved fits** are in the CSV download {path.name} "
             f"({len(full)} rows, {len(full.columns)} columns, full precision)."]
    parts += [f"- {count} hidden: {reason}." for reason, count in hidden.items()]
    if outliers:
        parts.append(data_table.outlier_note(kept, _TABLE_GROUPING))
    if layout == "summary":
        parts.append(f"Built with prism_extractor.summary_by_molecule. Files covered: "
                     f"{', '.join(sorted(kept['filename'].unique()))}. Estimates and SEs are as saved in Prism, "
                     "not refitted; the CSV has full precision.")
        named = next((v if isinstance(v, (list, tuple, set)) else [v] for k, v in (filters or {}).items()
                      if data_table.column(fits, k) == "filename"), [])
        for file in (f for f in named if str(f) not in set(kept["filename"])):
            parts.append(f"- Not covered: {file}, " + (f"all its fits are hidden (SE filter or no saved {name})."
                         if str(file) in set(fits["filename"]) else "no saved fits found for this file."))
    turn = turn_files.get()
    for title, shown in previews.items():
        # disable_numparse keeps the 3-figure text as written.
        text = f"**{title}** (preview)\n\n{shown.to_markdown(index=False, disable_numparse=True)}"
        parts.append("\n" + text)
        if turn:
            turn.tables.append(text)
    # The model summarised tables instead of showing them, so the bot posts each preview itself.
    parts.append("\nThe bot posts this preview to the user, as written, in the message below your reply, and the "
                 "download card carries the CSV. Say in one or two lines what the table shows; do not re-type it. "
                 "Tables are CSV downloads. Send a table image only when the user explicitly asks for one.")
    return "\n".join(parts)


def _ecx_table(levels, kind: str, filters: dict | None, max_relative_se: float | None):
    """The user's saved fits as ICx/ECx rows: (all rows, rows to show, hidden counts)."""
    state = data_table.load_state(_table_folder())
    if not state["files"]:
        raise ValueError("No data table yet. Call build_data_table with the files first.")
    table, documents = _data_table(state)
    frame = data_table.ecx_table(table, documents, levels if levels else [10, 20, 30, 90], kind)
    kept, hidden = data_table.select_ecx(frame, filters, max_relative_se)
    return frame, kept, hidden


def tool_build_ecx_table(
    levels: list[float] | None = None, kind: str = "IC", filters: dict | None = None,
    max_relative_se: float | None = None,
) -> str:
    """Send ICx/ECx levels of every saved fit as one CSV (one row per fit and level) with a short preview in chat."""
    try:
        frame, kept, hidden = _ecx_table(levels, kind, filters, max_relative_se)
        if kept.empty:
            record(ToolEvidence("build_ecx_table", "failed", errors=["no fits match"]))
            return f"No saved fits match the selection. Hidden: {hidden or 'none'}."
        path = _output_path(f"prism_ecx_table_{kind}", ".csv")
        kept.to_csv(path, index=False)
        _queue_output(path)
        valued = kept["x"].notna()
        outside = int(kept["extrapolated"].eq(True).sum())
        unknown = int((valued & kept["extrapolated"].isna()).sum())
        reasons = kept.loc[~valued, "reason"].fillna("no value").value_counts().sort_index().to_dict()
        record(ToolEvidence("build_ecx_table", "ok", observations=len(kept), artifacts=[path.name], queued=1,
                            warnings=[f"{n} hidden: {r}" for r, n in hidden.items()]
                            + [f"{n} without a value: {r}" for r, n in reasons.items()]))
    except (_MergeInputError, ValueError) as exc:
        record(ToolEvidence("build_ecx_table", "failed", errors=[str(exc)]))
        return str(exc)
    names = ", ".join(dict.fromkeys(kept["level"]))
    parts = [f"**{len(kept)} rows** ({names}; one per saved fit and level) are in the CSV download {path.name} "
             f"({len(kept.columns)} columns, full precision).",
             f"- {int(valued.sum())} rows have a value; {outside} of them are extrapolated (outside the measured X "
             f"range); {unknown} could not be checked against the measured range."]
    parts += [f"- {n} without a value: {r}." for r, n in reasons.items()]
    parts += [f"- {n} hidden: {r}." for r, n in hidden.items()]
    if max_relative_se is not None:
        parts.append("The SE filter uses the SE of the fit's midpoint (IC50/EC50), not of the ICx value.")
    saved = kept["saved_x"].notna()
    if saved.any():
        differ = int((((kept["saved_x"] - kept["x"]) / kept["x"]).abs() > 0.01).sum())  # NaN x compares False
        parts.append(f"{int(saved.sum())} rows have a saved ECF value (saved_x). They come from saved ECF fits in the file; "
                     f"{differ} differ from the calculated x by more than 1%. "
                     "Rows with a saved ECF value come first in the preview.")
    turn = turn_files.get()
    shown = data_table.ecx_preview(kept, 15).to_markdown(index=False, disable_numparse=True)
    text = f"**{kind} levels of saved fits** (preview)\n\n{shown}"
    parts.append("\n" + text)
    if turn:
        turn.tables.append(text)
    parts.append("\nThe bot posts this preview to the user, as written, in the message below your reply, and the "
                 "download card carries the CSV. Say in one or two lines what the table shows and flag extrapolated "
                 "values; do not re-type it. Tables are CSV downloads. Send a table image only when the user "
                 "explicitly asks for one.")
    return "\n".join(parts)


@_serialize_plot
@figure_store.records_call("plot_fit_parameters", _table_sources, _table_revision)
def tool_plot_fit_parameters(
    parameter: str = "IC50", chart: str = "jitter", x: str = "molecule", color_by: str | None = None,
    panel_by: str | None = "filename", filters: dict | None = None, max_relative_se: float | None = 100,
    yscale: str = "log", title: str | None = None, subtitle: str | None = None, caption: str | None = None,
    legend: str | None = None, font_scale: float | None = None, xlabel: str | None = None,
    ylabel: str | None = None, ylim: list | None = None, series: dict | None = None, outliers: str | None = None,
) -> str:
    """Chart one saved fit parameter with categories on X, straight from the data table. No review is involved."""
    try:
        presentation = _presentation("plot_fit_parameters", locals(), existing=("yscale",))
    except ValueError as exc:
        return _rejected("plot_fit_parameters", exc)
    try:
        state = data_table.load_state(_table_folder())
        if not state["files"]:
            record(ToolEvidence("plot_fit_parameters", "failed", errors=["no data table yet"]))
            return "**Figure status: failed.** No data table yet. Call build_data_table with the files first."
        table, documents = _data_table(state)
        styles = data_table.load_styles(_table_folder())
        result = plotting.plot_parameters(
            data_table.fit_table(table, documents), _export_dir(), parameter=parameter,
            chart="bar" if chart == "bar" else "jitter", x=x, color_by=color_by, panel_by=panel_by or None,
            filters=filters, max_relative_se=max_relative_se, yscale="linear" if yscale == "linear" else "log",
            name=_figure_stem("prism_parameters"), style_state=styles, presentation=presentation, outliers=outliers,
        )
        result.warnings += _changed_note(table)
    except (_MergeInputError, ValueError) as exc:
        record(ToolEvidence("plot_fit_parameters", "failed", errors=[str(exc)]))
        return f"**Figure status: failed.** {exc}"
    data_table.save_styles(_table_folder(), styles)
    return _queue_figures(result, "plot_fit_parameters", presentation)


@_serialize_plot
@figure_store.records_call("plot_table", _table_sources, _table_revision)
def tool_plot_table(
    source: str = "fits", kind: str = "jitter", x: str = "molecule", y: str = "IC50", color_by: str | None = None,
    panel_by: str | None = "filename", filters: dict | None = None, max_relative_se: float | None = 100,
    yscale: str = "log", xscale: str = "linear", ecx_levels: list[float] | None = None, ecx_kind: str = "IC",
    title: str | None = None, subtitle: str | None = None, caption: str | None = None, legend: str | None = None,
    font_scale: float | None = None, xlabel: str | None = None, ylabel: str | None = None,
    ylim: list | None = None, series: dict | None = None, outliers: str | None = None,
) -> str:
    """Chart any column of the saved fit table, the ICx/ECx table or the data table. No review is involved."""
    try:
        presentation = _presentation("plot_table", locals(), existing=("xscale", "yscale"))
    except ValueError as exc:
        return _rejected("plot_table", exc)
    try:
        state = data_table.load_state(_table_folder())
        if not state["files"]:
            record(ToolEvidence("plot_table", "failed", errors=["no data table yet"]))
            return "**Figure status: failed.** No data table yet. Call build_data_table with the files first."
        if source not in ("fits", "ecx", "data"):
            raise ValueError("source must be fits, ecx or data.")
        table, documents = _data_table(state)
        styles = data_table.load_styles(_table_folder())
        hidden, noun, ecx_note = {}, "rows", []
        if source == "data":
            frame, _ = data_table.select_ecx(table[table["status"].eq("valid")], filters)
            noun = "observations"
            ecx_note = [_NO_OUTLIER_RULE] * bool(outliers)
        elif source == "fits":
            fits = data_table.fit_table(table, documents)
            try:
                y = data_table.parameter_name(fits, y)
            except ValueError:  # not a saved parameter: any other column, with no SE filter
                frame, _ = data_table.select_ecx(fits, filters)
                ecx_note = [_NO_OUTLIER_RULE] * bool(outliers)
            else:
                frame, hidden = data_table.select_fits(fits, y, filters, max_relative_se, outliers,
                                                       ["derived_molecule", *([panel_by] if panel_by else [])])
                if outliers:
                    ecx_note = [data_table.outlier_note(frame, "same molecule, same panel" if panel_by else "same molecule")]
            noun = "fits"
        else:
            full = data_table.ecx_table(table, documents, ecx_levels or [10, 20, 30, 90], ecx_kind)
            frame, hidden = data_table.select_ecx(full, filters, max_relative_se)
            if outliers:
                ecx_note.append(_NO_OUTLIER_RULE)
            y = {"concentration": "x", "response": "y"}.get(str(y).strip().lower(), y)
            empty = frame["x"].isna()
            for reason, count in frame.loc[empty, "reason"].fillna("no value").value_counts().sort_index().items():
                hidden[reason] = hidden.get(reason, 0) + int(count)
            frame = frame[~empty]
            extrapolated = int(frame["extrapolated"].eq(True).sum())
            unchecked = int(frame["extrapolated"].isna().sum())
            ecx_note += [f"{extrapolated} of {len(frame)} plotted values are extrapolated (outside the measured X "
                        f"range); {unchecked} could not be checked."]
        result = plotting.plot_columns(
            frame, _export_dir(), y=y, kind=kind, x=x, color_by=color_by, panel_by=panel_by or None,
            yscale="linear" if yscale == "linear" else "log", xscale="log" if xscale == "log" else "linear",
            name=_figure_stem("prism_table"), style_state=styles, noun=noun, presentation=presentation,
        )
        result.warnings[:0] = [f"{count} hidden: {reason}." for reason, count in hidden.items()]
        result.warnings += ecx_note + _changed_note(table)
    except (_MergeInputError, ValueError) as exc:
        record(ToolEvidence("plot_table", "failed", errors=[str(exc)]))
        return f"**Figure status: failed.** {exc}"
    data_table.save_styles(_table_folder(), styles)
    return _queue_figures(result, "plot_table", presentation)


@_serialize_plot
@figure_store.records_call("render_table_image", _table_sources, _table_revision)
def tool_render_table_image(
    source: str = "fits", parameter: str = "IC50", layout: str = "long", filters: dict | None = None,
    max_relative_se: float | None = None, digits: int = 3, max_rows: int = 40,
    ecx_levels: list[float] | None = None, ecx_kind: str = "IC", title: str | None = None,
    subtitle: str | None = None, font_scale: float | None = None, outliers: str | None = None,
) -> str:
    """Draw a fit or ICx/ECx table as an image. Only when the user explicitly asked; the full CSV comes too."""
    if intent_module.TURN_INTENT.get() != "table_image":
        record(ToolEvidence("render_table_image", "failed", errors=["the user did not ask for a table image"]))
        return ("Tables come as CSV, so no image was made. Send the CSV download and its preview; the user can ask "
                "for a table figure or image to get one.")
    try:
        presentation = _presentation("render_table_image", locals())
        _state = data_table.load_state(_table_folder())
        if digits not in (2, 3):
            raise ValueError("digits must be 2 or 3.")
        if source == "ecx":
            _, kept, hidden = _ecx_table(ecx_levels, ecx_kind, filters, max_relative_se)
            full, text, heading = kept, data_table.ecx_preview(kept, len(kept), digits), f"{ecx_kind} levels of saved fits"
            stem = f"prism_ecx_table_{ecx_kind}"
        elif source == "fits":
            _, kept, hidden, name = _fit_table(parameter, filters, max_relative_se, outliers)
            if layout == "matrix":
                def stacked(places):
                    matrices = data_table.fit_matrix(kept, name, digits=places)
                    both = pd.concat([m.reset_index().assign(filename=f) for f, m in matrices.items()],
                                     ignore_index=True)
                    return both[["filename", *[c for c in both.columns if c != "filename"]]].fillna("")

                full, text = stacked(None), stacked(digits)  # the CSV keeps full precision, the image is rounded
            else:
                full, text = kept.drop(columns="hidden_reason"), data_table.fit_preview(kept, name, len(kept), digits)
            heading, stem = f"{name} of saved fits", f"prism_fit_{name}_{'matrix' if layout == 'matrix' else 'table'}"
        else:
            raise ValueError("source must be fits or ecx.")
        if kept.empty:
            record(ToolEvidence("render_table_image", "failed", errors=["no rows match"]))
            return f"No saved fits match the selection. Hidden: {hidden or 'none'}."
        result = plotting.table_image(text, _export_dir(), title=f"{heading} ({digits} significant figures)",
                                      max_rows=max(1, int(max_rows)), name=_figure_stem("prism_table_image"),
                                      presentation=presentation)
        result.warnings[:0] = [f"{n} hidden: {r}." for r, n in hidden.items()]
        if outliers:
            result.warnings.append(data_table.outlier_note(kept, _TABLE_GROUPING) if source == "fits" else _NO_OUTLIER_RULE)
        path = _output_path(stem, ".csv")
        full.to_csv(path, index=False)
        _queue_output(path)
    except (_MergeInputError, ValueError) as exc:
        record(ToolEvidence("render_table_image", "failed", errors=[str(exc)]))
        return f"**Figure status: failed.** {exc}"
    return (_queue_figures(result, "render_table_image", presentation)
            + f"\nThe full-precision CSV ({len(full)} rows) is on the download card as {path.name}.")


def _posted(text: str) -> str:
    """Have the bot post a tool's list itself: the model wrote "listed above" without showing it."""
    turn = turn_files.get()
    if turn:
        turn.tables.append(text)
    return (f"{text}\n\nThe bot posts this list to the user, as written, in the message below your reply. "
            "Refer to it as the list below; do not re-type it.")


def _record_chat(owner: str, role: str, **entry) -> None:
    log = _TRANSCRIPTS.setdefault(owner, [])
    log.append({"role": role, "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), **entry})
    del log[:-_TRANSCRIPT_LIMIT]


def _record_activity(owner: str, activity) -> None:
    """Keep what the bot just sent: text as written, chart cards with their PNG bytes, download cards by filename."""
    if isinstance(activity, str):
        _record_chat(owner, "bot", text=activity)
        return
    turn = turn_files.get()
    for attachment in getattr(activity, "attachments", None) or []:
        content = attachment.content if isinstance(attachment.content, dict) else {}
        body = content.get("body", [])
        images = []
        for block in body:
            if block.get("type") != "Image":
                continue
            name = unquote(urlsplit(block.get("url", "")).path.rsplit("/", 1)[-1])
            path = turn.output / name if turn and safe_component(name) else None
            png = None
            if path and path.is_file() and path.stat().st_size <= _TRANSCRIPT_IMAGE_BYTES:
                png = path.read_bytes()  # kept now: the signed file expires and is pruned later
            images.append({"name": name, "png": png})
        texts = [block.get("text", "") for block in body if block.get("type") == "TextBlock"]
        downloads = [action.get("title", "").lstrip("⬇ ").strip() for action in content.get("actions", [])]
        if images:
            _record_chat(owner, "bot", title=texts[0] if texts else "", images=images)
        elif downloads:
            _record_chat(owner, "bot", downloads=downloads,
                         text="\n".join(t for t in texts[1 + len(downloads):] if t))
        elif texts:
            _record_chat(owner, "bot", text="\n\n".join(texts))


def tool_export_chat() -> str:
    """Write the whole chat so far as one self-contained HTML download."""
    turn = turn_files.get()
    entries = list(_TRANSCRIPTS.get(turn.owner, [])) if turn else []
    if not entries:
        return "There is no chat to export yet."
    path = _output_path(f"prism_chat_{datetime.now():%Y%m%d-%H%M}", ".html")
    path.write_text(chat_html(entries, exported=f"{datetime.now():%Y-%m-%d %H:%M}"), encoding="utf-8")
    _queue_output(path)
    prompts = sum(entry["role"] == "user" for entry in entries)
    images = sum(len(entry.get("images") or []) for entry in entries)
    return (f"**Chat exported** to {path.name}: {prompts} prompts, {len(entries)} messages and {images} charts in one "
            "HTML file (charts embedded, tables included). It is on the download card. The export covers the chat "
            "up to this request.")


def _owner_figures(owner: str) -> list:
    # shortcut: loads every record under figures/; fine while FIGURE_RETENTION_DAYS keeps it small, index it if not.
    try:
        folders = list((DefaultConfig.ARTIFACT_ROOT / "figures").iterdir())
    except OSError:
        return []
    return [r for r in (figure_store.load(folder.name) for folder in folders) if r and r.owner == owner]


def _latest_figure(owner: str):
    """The owner's most recently drawn figure record, or None."""
    return max(_owner_figures(owner), key=lambda r: r.created, default=None)


def _last_call_figures(owner: str) -> list:
    """Every figure of the plotting call that drew the owner's most recent figure, in drawing order."""
    records = _owner_figures(owner)
    newest = max(records, key=lambda r: r.created, default=None)
    if newest is None or not newest.call_id:  # a record from before call ids: itself only
        return [newest] if newest else []
    return sorted((r for r in records if r.call_id == newest.call_id), key=lambda r: r.figure_index)


def tool_restyle_figure(
    title: str | None = None, subtitle: str | None = None, caption: str | None = None, xlabel: str | None = None,
    ylabel: str | None = None, legend: str | None = None, xscale: str | None = None, yscale: str | None = None,
    font_scale: float | None = None,
) -> str:
    """Change the look of the owner's most recent plot on its existing cards: text, legend, axis scale, font size.

    Every figure drawn by that plotting call gets a new revision. Presentation only: ``figure_actions.restyle_all``
    replays the recorded call with its own data, selection and fits, and refuses (changing no figure) a redraw that
    would plot other data. An empty string restores a text field's default.
    """
    given = {k: v for k, v in {"title": title, "subtitle": subtitle, "caption": caption, "xlabel": xlabel,
                               "ylabel": ylabel, "legend": legend, "xscale": xscale, "yscale": yscale,
                               "font_scale": font_scale}.items() if v is not None}
    turn = turn_files.get()
    figures = _last_call_figures(turn.owner) if turn else []
    if not figures:
        return _rejected("restyle_figure", WorkflowError("There is no figure to change yet; ask for a plot first."))
    if not given:
        return _rejected("restyle_figure", WorkflowError(
            "Name what to change: the title, subtitle, caption, axis titles, legend, scale or font size."))
    if any(not figure_cards.customizable(f) or f.tool not in figure_actions.TOOLS for f in figures):
        return _rejected("restyle_figure", WorkflowError(
            "This figure cannot be changed here; ask the bot to plot it again."))
    if any(f.state == "updating" and time.time() - f.state_since < figure_actions.STALE_SECONDS for f in figures):
        return _rejected("restyle_figure", WorkflowError(f"{figure_actions.BUSY}; try again in a moment."))
    try:
        presentations = {f.figure_id: figure_actions.customize_presentation(f, given) for f in figures}
        for figure in figures:  # a card click meanwhile shows "Already updating"
            figure.state, figure.state_since = "updating", time.time()
            figure_store.save(figure)
        figures = figure_actions.restyle_all(presentations)  # saves every record ready, whatever happens
    except (figure_actions.ReplayError, ValueError) as exc:
        return _rejected("restyle_figure", exc)
    except Exception as exc:
        logger.warning("Figure restyle failed (%s).", type(exc).__name__)
        return _rejected("restyle_figure", WorkflowError(figure_actions.FAILED))
    record(ToolEvidence("restyle_figure", "ok", figures=len(figures),
                        artifacts=[f.revisions[f.revision].files["preview"] for f in figures]))
    queued = {(turn.figure_meta.get(p.name) or {}).get("figure_id") for p in turn.plots}
    pending = [f for f in figures if f.figure_id in queued]  # its first card has not gone out yet
    in_place = [f for f in figures if f not in pending and (f.message or {}).get("activity_id")]
    new_cards = [f for f in figures if f not in pending and f not in in_place]
    turn.restyled.extend(f.figure_id for f in in_place)
    for figure in new_cards:
        _queue_restyled(turn, figure)
    if len(figures) == 1:
        shown = f"revision {figures[0].revision + 1}"  # as the card numbers it
        if pending:
            return f"Updated the figure ({shown}); its card goes out with this reply."
        if in_place:
            return f"Updated the figure in place ({shown})."
        return f"Restyled the figure ({shown}). {RESTYLE_NEW_CARD}"
    if not pending and not new_cards:
        return f"Updated {len(figures)} figures in place."
    parts = [f"Updated {_count(len(in_place), 'figure')} in place."] if in_place else []
    if pending:
        parts.append(f"Updated {_count(len(pending), 'figure')}; their cards go out with this reply.")
    if new_cards:
        more = "more " if parts else ""
        parts.append(f"Restyled 1 {more}figure. {RESTYLE_NEW_CARD}" if len(new_cards) == 1 else
                     f"Restyled {len(new_cards)} {more}figures. "
                     "Sent as new cards because the earlier cards could not be updated.")
    return " ".join(parts)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


# Tool registry — maps tool names used in ai_agent.py TOOLS[] schemas
# to their implementations.  The AI agent calls TOOL_REGISTRY[name](**args)
# for each function-call the model emits.
# Note 26: TOOL_REGISTRY is the "dispatch table" pattern. Instead of a long
# if/elif chain like "if name == 'parse_file': ...", a dict maps each string
# name directly to the callable. TOOL_REGISTRY[name](**args) then calls the
# right function in O(1) time regardless of how many tools exist. This is
# the same idea as a switch/case in other languages, but more Pythonic and
# easier to extend: adding a new tool is just adding one dict entry.
TOOL_REGISTRY: dict[str, callable] = {
    "list_files": lambda: _posted(tool_list_files()),
    "parse_file": tool_parse_file,
    "get_metadata": tool_get_metadata,
    "list_tables": tool_list_tables,
    "show_table": tool_show_table,
    "show_long_format": tool_show_long_format,
    "list_analyses": tool_list_analyses,
    "show_results": tool_show_results,
    "show_analysis_summary": tool_show_analysis_summary,
    "export_data": tool_export_data,
    "export_analyses": tool_export_analyses,
    "export_long": tool_export_long,
    "merge_files": tool_merge_files,
    "merge_tables": tool_merge_tables,
    "analyze_file": tool_analyze_file,
    "list_raw_datasets": tool_list_raw_datasets,
    "show_raw_dataset": tool_show_raw_dataset,
    "show_source_code": tool_show_source_code,
    "plot_raw": tool_plot_raw,
    "plot_fitted": tool_plot_fitted,
    "plot_summary": tool_plot_summary,
    "inventory_files": inventory_files,
    "query_saved_curve": query_saved_curve,
    "review_prism_fits": review_prism_fits,
    "render_prism_review": render_prism_review,
    "build_data_table": tool_build_data_table,
    "edit_data_table": tool_edit_data_table,
    "plot_data_table": tool_plot_data_table,
    "build_fit_table": tool_build_fit_table,
    "build_ecx_table": tool_build_ecx_table,
    "plot_table": tool_plot_table,
    "render_table_image": tool_render_table_image,
    "plot_fit_parameters": tool_plot_fit_parameters,
    "export_chat": tool_export_chat,
    "restyle_figure": tool_restyle_figure,
}
figure_actions.TOOLS = TOOL_REGISTRY  # card actions redraw a figure by calling its recorded tool


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------
# Async handlers registered on AGENT_APP.  The SDK dispatches inbound
# Activities based on the registration method:
#
#   • conversation_update("membersAdded") — auto-greets new users with
#     the help card (natural-language examples + slash-command reference).
#
#   • message("/help") — exact-match for the /help command.
#
#   • activity("message") — catch-all for every other message.  This is
#     the main entry point:
#       1. Retrieves per-conversation chat history from _CHAT_HISTORIES.
#       2. Passes the message + history + TOOL_REGISTRY to the AI agent
#          (ai_agent.process_message), which calls Azure OpenAI gpt-5.6-sol.
#       3. The AI either responds conversationally or invokes tool
#          functions via function-calling (up to 6 rounds).
#       4. If the AI is unavailable, falls back to direct slash-command
#          dispatch via if/elif on the lowered text.
# ---------------------------------------------------------------------------

async def _help(context: TurnContext, _: TurnState):
    """Send the help card listing all available commands."""
    await context.send_activity(
        "**Prism Parser**\n\n"
        "Upload one or more ZIP-based GraphPad Prism files (.prism), then ask in plain English. "
        "Use the file and sheet names when several are available.\n\n"
        "**Try asking**\n"
        '- "Inventory these files and tell me which ones have warnings."\n'
        '- "Show the original measurements and export the saved result table for Dose response."\n'
        '- "Combine these files into one table with molecule, donor and readout, then plot the titrations '
        'colored by molecule with the saved fits."\n'
        '- "Molecule is the dataset label for the hTC file" (saved and reused for later tables and plots).\n'
        '- "Combine the Dose tables from these two files into one CSV."\n'
        '- "Use the saved fit to predict the response at X=10, or find its EC50."\n'
        '- "Review the fit uncertainty and propose grouping by molecule and treatment."\n'
        '- "Plot the raw data and fitted curves, colored by treatment, in separate panels."\n'
        '- "Make a bar or jitter chart of the fitted parameters with uncertainty, '
        'or export a molecule-by-parameter table."\n'
        '- "After I confirm the members, plot the member mean and range and export the counts."\n\n'
        "**Charts and downloads**\n"
        "Every chart is shown in the chat and is also a PNG download. Every table is a CSV download. "
        "You can ask for linear or log axes, separate figures, or ECx guides on saved fits. "
        "CSV, JSON and chart downloads use signed links that expire after 15 minutes. "
        "Use the confirmation command shown in a review to approve proposed groups or exclusions.\n\n"
        "**Slash Commands:**\n\n"
        "💡 Replace `myfile.prism` with your actual filename "
        "(use `/list` to see available files).\n\n"
        "**Data & Metadata:**\n"
        "- `/list` — Show available .prism files\n"
        "- `/info myfile.prism` — Print file summary (tables, analyses, metadata)\n"
        "- `/analyze myfile.prism` — Full analysis (metadata + tables + analyses + CSV/JSON export)\n"
        "- `/parse myfile.prism` — Parse and show summary with metadata\n"
        "- `/metadata myfile.prism` — Show full document metadata\n"
        "- `/list-tables myfile.prism` — List all table IDs\n"
        "- `/tables myfile.prism` — List all data tables\n"
        "- `/table myfile.prism | Body weight` — Show a specific table (first 10 rows)\n"
        "- `/long myfile.prism | Body weight` — Show table in long (melted) format\n\n"
        "**Analyses:**\n"
        "- `/list-analyses myfile.prism` — List all analysis IDs\n"
        "- `/analyses myfile.prism` — List all analyses\n"
        "- `/results myfile.prism | Survival` — Show result tables for an analysis\n"
        "- `/summary myfile.prism | Survival` — Show curve-fit / regression summary\n\n"
        "**Export:**\n"
        "- `/export myfile.prism` — Export all tables to CSV + summary JSON\n"
        "- `/exportanalyses myfile.prism` — Show analysis (fit) summaries in chat\n"
        "- `/exportlong myfile.prism` — Export all tables as long-format CSV\n"
        "- `/merge file1.prism, file2.prism` — Download one combined CSV. Add `--per-table` for per-table CSVs or `--analyses` to show fit summaries in chat.\n"
        "- `/merge-tables file1.prism | Table One | file2.prism | Table Two` — Combine selected tables by title or sheet ID.\n"
        "- `/raw myfile.prism` — List raw dataset IDs\n"
        "- `/raw myfile.prism | dataset_0` — Show a specific raw dataset\n\n"
        "**Plotting** (generates chart images):\n"
        "- `/plot myfile.prism` — Scatter plot of all raw table data\n"
        "- `/plot myfile.prism | Body weight` — Scatter plot of a specific table\n"
        "- `/plotfit myfile.prism | Survival` — Raw data with fitted curves overlaid\n"
        "- `/plotsummary myfile.prism | Survival` — Parameter estimate bar charts\n\n"
        "**Prism review workflows:**\n"
        "- `/inventory file1.prism, file2.prism` — Count tables, datasets and saved fits and check warnings\n"
        "- `/curve myfile.prism | analysis_id | dataset_id | ecx | 20,50` — Query a saved model by X, Y or ECx\n"
        "- `/review myfile.prism` — Preview dataset groups, saved fits and available outputs\n"
        "- `/confirm-analysis REVISION [groups|exclusions]` — Confirm the complete proposal shown by the bot\n"
        "- `confirm` — Confirm the pending review you were shown last\n"
        "- `/analysis-output REVISION | raw` — Download raw, fitted, parameters, saved_results, molecules or aggregate output\n\n"
        "- `/export-chat` — Download the whole chat (prompts, replies, tables, charts) as one HTML file\n"
        "- `/help` — Show this message"
    )


# Register _help for:
#   1. The "membersAdded" conversation-update event — auto-greet new users.
#   2. The literal message "/help" — explicit help request.
AGENT_APP.conversation_update("membersAdded")(_help)
AGENT_APP.message("/help")(_help)


@AGENT_APP.activity("invoke")
async def on_invoke(context: TurnContext, state: TurnState):
    if context.activity.name == "fileConsent/invoke":
        await context.send_activity("This export card has expired. Run the export command again.")
    elif context.activity.name == "adaptiveCard/action":
        await _figure_invoke(context)


async def _figure_invoke(context: TurnContext) -> None:
    """Universal Action: the clicked verb and form inputs arrive as ``value.action``; reply within 3 s."""
    value = context.activity.value if isinstance(context.activity.value, dict) else {}
    action = value.get("action") if isinstance(value.get("action"), dict) else {}
    data = action.get("data") if isinstance(action.get("data"), dict) else {}
    data = {**data, "verb": action.get("verb") or data.get("verb")}
    try:
        body = await figure_actions.handle(context, data)
    except Exception as exc:
        logger.warning("Figure card action failed (%s).", type(exc).__name__)
        body = {"statusCode": 200, "type": figure_actions.MESSAGE, "value": "Could not complete that action."}
    await context.send_activity(Activity(type="invokeResponse", value=InvokeResponse(status=200, body=body)))


async def _figure_submit(context: TurnContext, data: dict) -> None:
    """The Action.Submit fallback of a card action, sent as a message by clients without Action.Execute."""
    try:
        body = await figure_actions.handle(context, data)
    except Exception as exc:
        logger.warning("Figure card action failed (%s).", type(exc).__name__)
        body = {"type": figure_actions.MESSAGE, "value": "Could not complete that action."}
    if body["type"] == figure_actions.MESSAGE:
        await context.send_activity(body["value"])
    # a card reply was already written to the message by ``handle``, the one place that updates it


def _run_slash_command(text: str) -> str:
    lower = text.lower()
    words = text.split(maxsplit=1)
    command = words[0].lower() if words else ""
    arguments = words[1] if len(words) == 2 else ""
    if command == "/export-chat":
        return tool_export_chat()
    if command == "/inventory":
        return inventory_files([name.strip() for name in arguments.split(",") if name.strip()])
    if command == "/curve":
        fields = [field.strip() for field in arguments.split("|")]
        if len(fields) == 5 and all(fields):
            try:
                values = [float(value.strip()) for value in fields[4].split(",")]
            except ValueError:
                return "Supply comma-separated numeric query values."
            return query_saved_curve(*fields[:3], fields[3].lower(), values)
        return "Usage: `/curve file.prism | analysis_id | dataset_id | x|y|ecx | 20,50`."
    if command == "/review":
        files, separator, options = arguments.partition("|")
        try:
            settings = json.loads(options) if separator else {}
            if not isinstance(settings, dict) or set(settings) - {"definitions", "fit_filter", "aggregation"}:
                raise ValueError
        except ValueError:
            return "Supply a JSON review object with definitions, fit_filter or aggregation after the filename list."
        return review_prism_fits([name.strip() for name in files.split(",") if name.strip()], **settings)
    if command == "/analysis-output":
        fields = [field.strip() for field in arguments.split("|", 2)]
        if len(fields) < 2 or not all(fields[:2]):
            return "Usage: `/analysis-output REVISION | KIND [| JSON settings]`."
        try:
            settings = json.loads(fields[2]) if len(fields) == 3 else {}
            if not isinstance(settings, dict):
                raise ValueError
        except ValueError:
            return "Supply a JSON output settings object after the output kind."
        return render_prism_review(fields[0], fields[1].lower(), settings=settings)
    if lower == "/list":
        result = tool_list_files()
    elif lower.startswith("/info"):
        result = tool_parse_file(text[len("/info"):].strip())
    elif lower.startswith("/analyze"):
        result = tool_analyze_file(text[len("/analyze"):].strip())
    elif lower.startswith("/parse"):
        result = tool_parse_file(text[len("/parse"):].strip())
    elif lower.startswith("/metadata"):
        result = tool_get_metadata(text[len("/metadata"):].strip())
    elif lower.startswith("/exportanalyses "):
        rest = text[len("/exportanalyses "):].strip()
        result = tool_export_analyses(rest) if rest else "Usage: `/exportanalyses myfile.prism`"
    elif lower.startswith("/exportlong "):
        rest = text[len("/exportlong "):].strip()
        result = tool_export_long(rest) if rest else "Usage: `/exportlong myfile.prism`"
    elif lower.startswith("/export"):
        result = tool_export_data(text[len("/export"):].strip())
    elif lower.startswith("/list-tables"):
        result = tool_list_tables(text[len("/list-tables"):].strip())
    elif lower.startswith("/list-analyses"):
        result = tool_list_analyses(text[len("/list-analyses"):].strip())
    elif lower.startswith("/tables"):
        result = tool_list_tables(text[len("/tables"):].strip())
    elif lower.startswith("/long "):
        rest = text[len("/long "):].strip()
        if "|" in rest:
            filename, table_name = (s.strip() for s in rest.split("|", 1))
            result = tool_show_long_format(filename, table_name)
        else:
            result = "Usage: `/long myfile.prism | Body weight`"
    elif lower.startswith("/table "):
        rest = text[len("/table "):].strip()
        if "|" in rest:
            filename, table_name = (s.strip() for s in rest.split("|", 1))
            result = tool_show_table(filename, table_name)
        else:
            result = "Usage: `/table myfile.prism | Body weight`"
    elif lower.startswith("/results "):
        rest = text[len("/results "):].strip()
        if "|" in rest:
            filename, analysis_name = (s.strip() for s in rest.split("|", 1))
            result = tool_show_results(filename, analysis_name)
        else:
            result = "Usage: `/results myfile.prism | Survival`"
    elif lower.startswith("/analyses"):
        result = tool_list_analyses(text[len("/analyses"):].strip())
    elif lower.startswith("/summary "):
        rest = text[len("/summary "):].strip()
        if "|" in rest:
            filename, analysis_name = (s.strip() for s in rest.split("|", 1))
            result = tool_show_analysis_summary(filename, analysis_name)
        else:
            result = "Usage: `/summary myfile.prism | Survival`"
    elif lower == "/merge" or lower.startswith("/merge "):
        rest = text[len("/merge"):].strip()
        flags = set()
        while match := re.search(r"(?:^|\s)(--per-table|--analyses)$", rest, re.IGNORECASE):
            flags.add(match[1].lower())
            rest = rest[:match.start()].rstrip()
        result = tool_merge_files(
            rest, export_tables="--per-table" in flags, export_analyses="--analyses" in flags
        ) if rest else "Usage: `/merge file1.prism, file2.prism [--per-table] [--analyses]`"
    elif lower == "/merge-tables" or lower.startswith("/merge-tables "):
        fields = [field.strip() for field in text[len("/merge-tables"):].split("|")]
        if len(fields) < 4 or len(fields) % 2 or not all(fields):
            result = "Usage: `/merge-tables file1.prism | Table One | file2.prism | Table Two`"
        else:
            result = tool_merge_tables([
                {"filename": filename, "table": table}
                for filename, table in zip(fields[::2], fields[1::2])
            ])
    elif lower.startswith("/raw"):
        rest = text[len("/raw"):].strip()
        if not rest:
            result = "Usage: `/raw myfile.prism` or `/raw myfile.prism | dataset_id`"
        elif "|" in rest:
            filename, dataset_id = (s.strip() for s in rest.split("|", 1))
            result = tool_show_raw_dataset(filename, dataset_id)
        else:
            result = tool_list_raw_datasets(rest)
    elif lower.startswith("/plotfit "):
        rest = text[len("/plotfit "):].strip()
        if "|" in rest:
            filename, analysis_name = (s.strip() for s in rest.split("|", 1))
            result = tool_plot_fitted(filename, analysis_name)
        else:
            result = "Usage: `/plotfit myfile.prism | Survival`"
    elif lower.startswith("/plotsummary "):
        rest = text[len("/plotsummary "):].strip()
        if "|" in rest:
            filename, analysis_name = (s.strip() for s in rest.split("|", 1))
            result = tool_plot_summary(filename, analysis_name)
        else:
            result = "Usage: `/plotsummary myfile.prism | Survival`"
    elif lower.startswith("/plot"):
        rest = text[len("/plot"):].strip()
        if not rest:
            result = "Usage: `/plot myfile.prism` or `/plot myfile.prism | Body weight`"
        elif "|" in rest:
            filename, table_name = (s.strip() for s in rest.split("|", 1))
            result = tool_plot_raw(filename, table_name=table_name)
        else:
            result = tool_plot_raw(rest)
    else:
        result = f"Unknown command: `{text.split()[0]}`. Type `/help` for available commands."
    return result


def _sweep_figures() -> None:
    """Remove expired figure records; a failure is logged and never reaches the turn."""
    try:
        figure_store.sweep()
    except Exception as exc:
        logger.warning("Figure record sweep failed (%s).", type(exc).__name__)


@AGENT_APP.activity("message")
async def on_message(context: TurnContext, state: TurnState):
    submitted = context.activity.value
    if isinstance(submitted, dict) and str(submitted.get("verb", "")).startswith("figure."):
        await _figure_submit(context, submitted)  # the Action.Submit fallback of a figure card, before the AI
        return
    owner = turn_owner(context.activity)
    lock = _OWNER_LOCKS.setdefault(owner, asyncio.Lock())
    async with lock:
        token = turn_files.set(TurnFiles(owner))
        await asyncio.to_thread(_sweep_figures)
        text = (context.activity.text or "").strip()
        if text:
            _record_chat(owner, "user", text=text)
        send = context.send_activity

        async def recorded(activity):  # every reply, card and chart goes into the exportable transcript
            receipt = await send(activity)
            _record_activity(owner, activity)
            return receipt

        context.send_activity = recorded
        try:
            await _handle_message(context)
        finally:
            turn_files.reset(token)


async def _handle_message(context: TurnContext):

    """AI-powered message handler with legacy command fallback.

    Primary path (AI agent):
      1. Retrieve or initialise per-conversation chat history.
      2. Delegate to ``ai_agent.process_message()`` which sends the
         user text + history + 20 tool schemas to Azure OpenAI gpt-5.6-sol.
      3. The model either answers directly (AI mode) or emits
         function calls (Tool mode) that are dispatched via TOOL_REGISTRY.
      4. Updated chat history is persisted back to _CHAT_HISTORIES.

    Fallback path (legacy slash commands):
      If the AI agent raises (import failure, network error, missing
      config), slash commands are routed via an if/elif chain that
      calls the same tool_* functions directly.

    Chat history is stored in ``_CHAT_HISTORIES`` (module-level dict)
    keyed by conversation ID.  This is equivalent to MemoryStorage
    since state is already in-memory only.
    """
    text = (context.activity.text or "").strip()

    # ── Handle Teams file attachments ──────────────────────────────────
    uploaded_files: list[str] = []
    rejected_files: list[str] = []

    attachments = context.activity.attachments or []
    for att in attachments:
        if att.content_type == TEAMS_FILE_DOWNLOAD_CONTENT_TYPE:
            result = await _download_teams_attachment(att, getattr(context.activity.conversation, "tenant_id", None), context.activity.channel_id)
            if result is AUTH_REJECTED:
                rejected_files.append(
                    f"{_inventory_label((att.name or 'unknown')[:_INLINE_REVIEW_LABEL_CHARS])} "
                    "(Prism is not authorised to download this file; ask the bot administrator)")
            elif result:
                _path, fname = result
                uploaded_files.append(fname)
            else:
                raw_name = att.name or "unknown"
                ext = Path(raw_name).suffix.lower()
                raw_name = _inventory_label(raw_name[:_INLINE_REVIEW_LABEL_CHARS])
                if ext == ".pzf":
                    rejected_files.append(f"{raw_name} (save a copy as .prism in GraphPad Prism)")
                elif ext not in ALLOWED_EXTENSIONS:
                    rejected_files.append(
                        f"{raw_name} (only {', '.join(sorted(ALLOWED_EXTENSIONS))} files are accepted)"
                    )
                else:
                    rejected_files.append(f"{raw_name} (invalid, oversized, or unavailable Prism archive)")

    # Notify the user about rejected files immediately.
    if rejected_files:
        msg = "**Could not process:**\n" + "\n".join(
            f"- {f}" for f in rejected_files
        )
        await context.send_activity(msg)

    # If there is no text AND no uploaded files, nothing to do.
    if not text and not uploaded_files:
        return

    # ── Slash-command router (runs BEFORE AI agent) ───────────────────
    # Slash commands are deterministic and don't need the AI. Process them
    # directly so the user always gets an immediate, predictable response.
    lower = text.lower().strip()
    if lower.split(maxsplit=1)[:1] == ["/confirm-analysis"] or _is_plain_confirmation(text):
        sender = context.activity.from_property
        if not sender or sender.role not in (None, "user"):
            await context.send_activity("Confirmation requires a direct message from the reviewing user.")
            return
        result = await asyncio.to_thread(_confirm_analysis_message, text)
        await context.send_activity(result)
        return
    if lower.startswith("/") and lower != "/help":
        try:
            result = await asyncio.to_thread(_run_slash_command, text)
            if not await _deliver_analysis_review(context):
                await context.send_activity(result)
            await _send_plot_inline_images(context)
            await _send_file_consent_cards(context)
            return
        except Exception as exc:
            logger.warning("Prism command or delivery failed (%s).", type(exc).__name__)
            await context.send_activity("Could not complete the command or deliver its results.")
            return

    # Add upload context only after slash routing has consumed the original text.
    if uploaded_files or rejected_files:
        file_notes = [f"[Uploaded file: {name}]" for name in uploaded_files]
        file_notes.extend(f"[Rejected upload: {entry}]" for entry in rejected_files)
        text = " ".join([text, *file_notes]).strip()

    # ── Retrieve or initialise chat history ────────────────────────────
    owner = turn_files.get().owner
    chat_history = list(_CHAT_HISTORIES.get(owner, []))

    # ── Try AI agent ──────────────────────────────────────────────────
    try:
        # Note 29: Lazy import — "import ai_agent" is placed inside the try
        # block rather than at the top of the file. This means if the AI
        # module is misconfigured (missing API key, missing package), the bot
        # still starts and can handle file uploads and slash commands. The
        # ImportError is caught by the outer except and triggers the legacy
        # fallback. This is the "graceful degradation" pattern: critical
        # features work even when optional features fail.
        from ai_agent import TURN_CONTEXT, process_message  # Lazy import avoids startup failure if AI not configured.

        # Live replays: the model invented filenames ("20260227_..._jTC_...") from loose references.
        # Giving it the exact names each turn removes the guesswork.
        TURN_CONTEXT.set(_files_context())

        # Note 30: asyncio.to_thread runs a blocking (synchronous) function in
        # a separate thread so it does not block the event loop. process_message
        # calls the OpenAI SDK which is synchronous (blocking I/O). Running it
        # in a thread lets the bot continue processing other messages or events
        # while waiting for the OpenAI API response. This is the standard
        # pattern for bridging sync libraries into async Python code.
        ai_response, chat_history = await asyncio.to_thread(
            process_message,
            user_text=text,
            chat_history=chat_history,
            tool_registry=TOOL_REGISTRY,
        )

        # Persist updated history.
        _CHAT_HISTORIES[owner] = chat_history
        if len(chat_history) > 1 and chat_history[-2]["role"] == "system":  # what ran, for developer review
            _record_chat(owner, "bot", title="Tools", tools=chat_history[-2]["content"].splitlines()[1:])

        await _deliver_analysis_review(context)
        if ai_response:
            await context.send_activity(ai_response)
        for table in turn_files.get().tables:  # tables, exactly as the tool built them
            if len(table) > 20_000:  # stay under the chat message size; the CSV has every row
                table = table[:20_000].rsplit("\n", 1)[0] + "\n\nThe rest is in the CSV download."
            await context.send_activity(table)
        await _deliver_restyled(context)  # before the plots: a card that cannot be updated joins them
        # Display any plot images inline, then offer all files for download.
        await _send_plot_inline_images(context)
        if summary := delivery_summary(turn_files.get()):
            await context.send_activity(summary)
        await _send_file_consent_cards(context)
        return

    except Exception as exc:
        logger.warning("Prism agent or delivery unavailable (%s).", type(exc).__name__)
        await context.send_activity(
            "Could not complete the request or deliver its results. Type `/help` for available slash commands."
        )


# ═══════════════════════════════════════════════════════════════════════════
# Entry Point
# ═══════════════════════════════════════════════════════════════════════════
# Note 32: The "if __name__ == '__main__'" guard is a Python idiom that means
# "only run this block when executing this file directly, not when it is
# imported as a module by another script or test". Without this guard, calling
# "import app" from another file would immediately try to start the web server.
# With the guard, importing the module is safe and only "python app.py" starts
# the server. This is standard practice for Python scripts that also serve as
# importable modules.
# When executed directly (``python app.py``):
#   1. Uses ``MsalConnectionManager`` to get the default connection's auth
#      config (CLIENT_ID / TENANT_ID) for JWT audience validation.
#   2. Calls ``start_server()`` which boots the aiohttp web server on
#      port 3978 (configurable via PORT env var), exposing /api/messages.
#   3. The AI agent (ai_agent.py) is lazily imported on first message,
#      so Azure OpenAI config only needs to be present when handling
#      user messages, not at server startup.
if __name__ == "__main__":
    # Use the connection manager's default connection config as auth settings.
    # This provides the correct CLIENT_ID / TENANT_ID for JWT audience
    # validation on Azure, and falls back gracefully for local dev.
    import sys
    if "--local" in sys.argv:
        # Local dev with M365 Agents Playground — skip JWT validation.
        from microsoft_agents.hosting.core import AgentAuthConfiguration
        auth_config = AgentAuthConfiguration(anonymous_allowed=True)
    else:
        auth_config = _CONNECTION_MANAGER.get_default_connection_configuration()

    if "--local" not in sys.argv:
        file_auth.warn_if_client_secret(_CONNECTION_MANAGER)
    figure_actions.revert_updating()  # a restart ended any redraw in flight: show the last finished revision
    try:
        start_server(AGENT_APP, auth_config)  # Blocks until the server stops.
    except Exception as error:
        raise error  # Re-raise so the process exits with a non-zero code.
