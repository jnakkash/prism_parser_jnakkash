"""Card actions of a figure: Customize, Reset and Refresh downloads (spec 8.5, 8.6).

Trust boundary: the card ``data`` is client input. Only ``verb``, ``figure_id``, ``revision`` and the form inputs are
read; who may act is decided from the incoming activity alone, and every input is validated before any work starts.
A card action never edits a figure in place: it redraws the recorded tool call into a new revision.
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
import time
from dataclasses import dataclass

from microsoft_agents.activity import Activity, Attachment

import figure_cards
import figure_store
import intent
from bot_storage import TurnFiles, turn_files, turn_owner
from config import DefaultConfig
from prism_extractor.plotting import theme

logger = logging.getLogger(__name__)

VERBS = ("figure.customize", "figure.reset", "figure.refresh_downloads")
CARD = "application/vnd.microsoft.card.adaptive"
MESSAGE = "application/vnd.microsoft.activity.message"
MISSING = "This figure is no longer available; ask the bot to plot again."
NOT_OWNER = "Only the person who created this figure can change it."
SOURCE_CHANGED = "The source file changed or was removed; ask the bot to plot again."
BUSY = "Already updating"
FAILED = "Could not update the figure; the previous version is unchanged."
UNAVAILABLE = "This option is not available for this figure."
STALE_SECONDS = 120

TOOLS: dict = {}  # tool name -> function; app.py sets this to TOOL_REGISTRY (this module never imports app)
_LOCKS: dict[str, asyncio.Lock] = {}
_TASKS: set = set()
_ID = re.compile(r"[0-9a-f]{32}")
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
_TEXT = ("title", "subtitle", "caption", "xlabel", "ylabel")
_SCALES = ("linear", "log")


class ReplayError(Exception):
    """A redraw that must not be applied; the message is shown to the user."""


@dataclass(frozen=True)
class CardAction:
    verb: str
    figure_id: str
    revision: int
    inputs: dict


def parse_action(data: dict) -> CardAction:
    if not isinstance(data, dict):
        raise ValueError("This action is not recognised.")
    verb, figure_id, revision = data.get("verb"), data.get("figure_id"), data.get("revision")
    if verb not in VERBS:
        raise ValueError("This action is not recognised.")
    if not isinstance(figure_id, str) or not _ID.fullmatch(figure_id):
        raise ValueError("This action is not recognised.")
    if isinstance(revision, bool) or not isinstance(revision, int):
        try:
            revision = int(str(revision), 10) if isinstance(revision, str) else None
        except ValueError:
            revision = None
    if revision is None or not 0 <= revision < 10**6:
        raise ValueError("This action is not recognised.")
    inputs = {k: v for k, v in data.items() if k not in ("verb", "figure_id", "revision")}
    if len(inputs) > 200 or any(not isinstance(k, str) or len(k) > 64 for k in inputs):
        raise ValueError("This action is not recognised.")
    for value in inputs.values():
        if value is not None and (not isinstance(value, (str, int, float, bool)) or
                                  (isinstance(value, str) and len(value) > 1000)):
            raise ValueError("The values you entered are not valid.")
    return CardAction(verb, figure_id, revision, inputs)


def _message(text: str) -> dict:
    return {"statusCode": 200, "type": MESSAGE, "value": text}


def _card(card: dict) -> dict:
    return {"statusCode": 200, "type": CARD, "value": card}


def _attachment_activity(message_id: str, card: dict) -> Activity:
    # The adapter updates the message named by ``id``; TurnContext.update_activity supplies the conversation.
    return Activity(type="message", id=message_id, attachments=[Attachment(content_type=CARD, content=card)])


# ---- inputs -----------------------------------------------------------------------------------------------

def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _number(value, what: str) -> float:
    try:
        if isinstance(value, bool):
            raise ValueError
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be a number.") from None
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError(f"{what} must be a number.")
    return number


def _flag(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    raise ValueError("Filled must be true or false.")


def _allowed_keys(tool: str, rev: figure_store.Revision) -> set[str]:
    fields = theme.CUSTOMIZE_FIELDS.get(tool, ())
    keys = {k for k in fields if k not in ("xlim", "ylim", "series")}
    keys |= {f"{a}lim_{b}" for a in "xy" for b in ("min", "max") if f"{a}lim" in fields}
    if "series" in fields:
        for i, s in enumerate(rev.series[:figure_cards.MAX_SERIES_ROWS]):
            kinds = set(s.get("kinds") or [])
            bar_only = "bar" in kinds and not kinds & {"points", "line"}
            keys |= {f"series_{i}_color", f"series_{i}_hex"}
            if not bar_only:
                keys |= {f"series_{i}_marker", f"series_{i}_filled"}
            if "line" in kinds:
                keys.add(f"series_{i}_linewidth")
    return keys


def customize_presentation(record: figure_store.FigureRecord, inputs: dict) -> dict:
    """The full presentation of the next revision: the current one with the submitted form fields applied.

    A blank field unsets its option. Strings are coerced here and the result is validated by
    ``Presentation.from_args``. ``xscale``/``yscale`` stay in the result; the replay passes them as tool arguments
    (they are recorded call arguments, not presentation). Raises ValueError with a message for the user.
    """
    rev = record.revisions[record.revision]
    if not set(inputs) <= _allowed_keys(record.tool, rev):
        raise ValueError(UNAVAILABLE)
    new = dict(rev.presentation)
    for key in _TEXT:
        if key in inputs:
            if _blank(inputs[key]):
                new.pop(key, None)
            else:
                new[key] = str(inputs[key]).strip()
    if "legend" in inputs:
        if inputs["legend"] not in ("right", "below", "none"):
            raise ValueError("The legend goes 'right', 'below' or 'none'.")
        new["legend"] = inputs["legend"]
    if "font_scale" in inputs and not _blank(inputs["font_scale"]):
        new["font_scale"] = _number(inputs["font_scale"], "The font size")
    for axis in "xy":
        if f"{axis}scale" in inputs and not _blank(inputs[f"{axis}scale"]):
            if inputs[f"{axis}scale"] not in _SCALES:
                raise ValueError("The scale is 'linear' or 'log'.")
            new[f"{axis}scale"] = inputs[f"{axis}scale"]
        low, high = inputs.get(f"{axis}lim_min"), inputs.get(f"{axis}lim_max")
        if f"{axis}lim_min" in inputs or f"{axis}lim_max" in inputs:
            if _blank(low) and _blank(high):
                new.pop(f"{axis}lim", None)
            elif _blank(low) or _blank(high):
                raise ValueError(f"Give both {axis.upper()} limits, or leave both empty.")
            else:
                low, high = _number(low, f"The {axis.upper()} limit"), _number(high, f"The {axis.upper()} limit")
                if low >= high:
                    raise ValueError(f"The {axis.upper()} minimum must be below the maximum.")
                new[f"{axis}lim"] = [low, high]
    series = {int(k): dict(v) for k, v in (new.get("series") or {}).items()}
    for row, s in enumerate(rev.series[:figure_cards.MAX_SERIES_ROWS]):
        given = {key: inputs[f"series_{row}_{key}"] for key in ("color", "hex", "marker", "filled", "linewidth")
                 if not _blank(inputs.get(f"series_{row}_{key}"))}
        if not given:
            continue
        current = {"color": (s.get("color") or "").upper(), "marker": s.get("marker"),  # None: keep as drawn
                   "filled": bool(s.get("filled", True)), "linewidth": s.get("linewidth")}
        style = dict(current)
        if "hex" in given:
            if not _HEX.fullmatch(str(given["hex"]).strip()):
                raise ValueError("A colour is written as #RRGGBB.")
            style["color"] = str(given["hex"]).strip().upper()
        elif "color" in given:
            style["color"] = str(given["color"]).upper()
        if "marker" in given:
            style["marker"] = given["marker"]
        if "filled" in given:
            style["filled"] = _flag(given["filled"])
        if "linewidth" in given:
            style["linewidth"] = _number(given["linewidth"], "The line thickness")
        same = (style["color"], style["marker"], style["filled"]) == (
            current["color"], current["marker"], current["filled"])
        width = style["linewidth"]
        if same and (width is None or current["linewidth"] is None or abs(width - current["linewidth"]) < 1e-9):
            continue  # unchanged rows keep any earlier override
        series[s["index"]] = style
    if series:
        new["series"] = series
    else:
        new.pop("series", None)
    theme.Presentation.from_args({k: v for k, v in new.items() if k not in ("xscale", "yscale")})
    return new


# ---- replay -----------------------------------------------------------------------------------------------

def replay(record: figure_store.FigureRecord, presentation: dict) -> figure_store.Revision:
    """Redraw the recorded call with ``presentation`` in a fresh turn and return the new revision (blocking).

    Raises ReplayError when the tool is unknown, the redraw fails, or its plotted data differs from the current one.
    """
    tool = TOOLS.get(record.tool or "")
    if tool is None:
        raise ReplayError(FAILED)
    fields = theme.CUSTOMIZE_FIELDS[record.tool]
    options = dict(presentation)
    args = dict(record.args)
    for key in ("xscale", "yscale"):  # recorded tool arguments: the submitted value overrides the recorded one
        if key in options and key in fields:
            args[key] = options[key]
    given = {k: v for k, v in options.items() if k in fields and k not in ("xscale", "yscale")}
    turn = TurnFiles(record.owner)
    token = turn_files.set(turn)
    intent_token = intent.TURN_INTENT.set("table_image") if record.tool == "render_table_image" else None
    try:
        tool(**args, **given)
        scratch = []
        for meta in turn.figure_meta.values():
            fresh = figure_store.load(meta.get("figure_id", ""))
            if fresh:
                scratch.append(fresh)
        chosen = next((f for f in scratch if f.figure_index == record.figure_index), None)
        if chosen is None:
            raise ReplayError(FAILED)
        new = chosen.revisions[0]
        new.presentation = {**new.presentation, **{k: options[k] for k in ("xscale", "yscale") if k in options}}
        _same_data(record.revisions[record.revision], new)
        return new
    except BaseException:
        shutil.rmtree(turn.output, ignore_errors=True)  # this replay's own, fresh folder
        raise
    finally:
        for fresh_id in {m.get("figure_id") for m in turn.figure_meta.values()}:
            if fresh_id:
                figure_store.discard(fresh_id)
        if intent_token is not None:
            intent.TURN_INTENT.reset(intent_token)
        turn_files.reset(token)


def restyle(figure_id: str, presentation: dict) -> figure_store.FigureRecord:
    """Redraw a figure with another ``presentation`` into a new revision and save the record (blocking).

    The recorded call is replayed with its own arguments, so the data, the series and the fits stay the same; a redraw
    whose plotted data differs is refused. The record is saved ``ready`` whatever happens. Raises ReplayError or
    ValueError with a message for the user. Card actions (``_redraw``) and the chat tool both call it.
    """
    return restyle_all({figure_id: presentation})[0]


def restyle_all(presentations: dict[str, dict]) -> list[figure_store.FigureRecord]:
    """``restyle`` for several figures (figure id -> presentation), all or nothing: when one redraw is refused or
    fails, no record gains a revision and the files already redrawn are removed. Every record is saved ``ready``."""
    records = [r for r in (figure_store.load(i) for i in presentations) if r is not None]
    made: list[figure_store.Revision] = []
    try:
        if len(records) < len(presentations):
            raise ReplayError(MISSING)
        for record in records:
            if not figure_store.sources_unchanged(record):
                raise ReplayError(SOURCE_CHANGED)
            theme.Presentation.from_args({k: v for k, v in presentations[record.figure_id].items()
                                          if k not in ("xscale", "yscale")})
        for record in records:
            made.append(replay(record, presentations[record.figure_id]))
    except BaseException:
        kept = {rev.folder for record in records for rev in record.revisions.values()}
        for rev in made:
            if rev.folder not in kept:  # only a redraw's own fresh folder
                shutil.rmtree(DefaultConfig.ARTIFACT_ROOT / rev.folder, ignore_errors=True)
        raise
    else:
        for record, rev in zip(records, made):
            figure_store.add_revision(record, rev)
    finally:
        for record in records:
            _ready(record)
            figure_store.save(record)
    return records


def _same_data(old: figure_store.Revision, new: figure_store.Revision) -> None:
    try:
        before = (DefaultConfig.ARTIFACT_ROOT / old.folder / old.files["data"]).read_bytes()
        after = (DefaultConfig.ARTIFACT_ROOT / new.folder / new.files["data"]).read_bytes()
    except (KeyError, OSError):
        raise ReplayError("The redrawn data could not be checked, so the figure was not changed.") from None
    if before != after:
        raise ReplayError("The redrawn figure would show different data, so the figure was not changed.")


# ---- state ------------------------------------------------------------------------------------------------

def _lock(figure_id: str) -> asyncio.Lock:
    return _LOCKS.setdefault(figure_id, asyncio.Lock())


def _ready(record: figure_store.FigureRecord) -> None:
    record.state, record.state_since = "ready", time.time()


def revert_updating(*, older_than: float = 0.0) -> int:
    """Put records stuck in ``updating`` back to ``ready`` at their last saved revision (a restart killed the redraw).

    Records whose lock is held belong to a live redraw and are skipped. Returns how many were reverted."""
    count = 0
    try:
        folders = list((DefaultConfig.ARTIFACT_ROOT / "figures").iterdir())
    except OSError:
        return 0
    for folder in folders:
        record = figure_store.load(folder.name)
        if record is None or record.state != "updating" or time.time() - record.state_since < older_than:
            continue
        if _LOCKS.get(record.figure_id) is not None and _LOCKS[record.figure_id].locked():
            continue
        try:
            _ready(record)
            figure_store.save(record)
            count += 1
        except Exception as exc:
            logger.warning("A stuck figure record was not reverted (%s).", type(exc).__name__)
    return count


async def _show(context, message_id: str, card: dict) -> None:
    try:
        await context.update_activity(_attachment_activity(message_id, card))
    except Exception as exc:  # the invoke reply still reaches the clicking client
        logger.warning("Figure card was not updated in place (%s).", type(exc).__name__)


async def _push(adapter, identity, reference, message_id: str, card: dict) -> None:
    """Update the card from outside the invoke turn; the invoke TurnContext is closed by now."""
    async def callback(ctx):
        await ctx.update_activity(_attachment_activity(message_id, card))

    try:
        await adapter.continue_conversation_with_claims(identity, reference.get_continuation_activity(), callback)
    except Exception as exc:
        logger.warning("Figure card was not updated after the redraw (%s).", type(exc).__name__)


async def _redraw(figure_id: str, presentation: dict, message_id: str, adapter, identity, reference,
                  lock: asyncio.Lock) -> None:
    try:
        notice = None
        try:
            await asyncio.to_thread(restyle, figure_id, presentation)
        except ReplayError as exc:
            notice = str(exc)
        except Exception as exc:
            logger.warning("Figure redraw failed (%s).", type(exc).__name__)
            notice = FAILED
        record = figure_store.load(figure_id)
        if record is None:
            return
        await _push(adapter, identity, reference, message_id, figure_cards.figure_card(record, notice=notice))
    finally:
        lock.release()


# ---- entry point ------------------------------------------------------------------------------------------

async def handle(context, data: dict) -> dict:
    """Run one card action; returns the Universal Action response body (a card or a message)."""
    try:
        action = parse_action(data)
    except ValueError as exc:
        return _message(str(exc))
    record = figure_store.load(action.figure_id)
    if record is None:
        return _message(MISSING)
    if turn_owner(context.activity) != record.owner:  # never from card data: only the activity's own sender
        return _message(NOT_OWNER)
    if not DefaultConfig.ENABLE_FIGURE_CARD_ACTIONS:
        return _message("Figure actions are turned off.")
    lock = _lock(record.figure_id)
    if record.state == "updating" and not lock.locked() and time.time() - record.state_since >= STALE_SECONDS:
        _ready(record)
        figure_store.save(record)
    stored_id = (record.message or {}).get("activity_id")
    message_id = context.activity.reply_to_id if not stored_id else stored_id
    if not message_id or (stored_id and context.activity.reply_to_id != stored_id):
        # a client-supplied id never redirects an update to another message of the conversation
        return _message("This card cannot be updated; ask the bot to plot again.")
    if action.revision != record.revision:  # a stale card: show the current one on the message too
        card = figure_cards.figure_card(record, busy=lock.locked() or record.state == "updating")
        if not lock.locked():
            await _show(context, message_id, card)
        return _card(card)
    if lock.locked() or record.state == "updating":
        return _card(figure_cards.figure_card(record, busy=True, notice=BUSY))

    if action.verb == "figure.refresh_downloads":
        await lock.acquire()
        try:
            card = figure_cards.figure_card(record)
            await _show(context, message_id, card)
        finally:
            lock.release()
        return _card(card)

    if not figure_cards.customizable(record) or record.tool not in TOOLS:
        return _message("This figure cannot be changed here; ask the bot to plot it again.")
    if action.verb == "figure.reset":
        if record.revision < 1:
            return _card(figure_cards.figure_card(record))
        presentation = dict(record.presentation_original)
    else:
        try:
            presentation = customize_presentation(record, action.inputs)
        except ValueError as exc:
            return _message(str(exc))
    await lock.acquire()  # held until the redraw ends, never across a wait for the invoke reply
    try:
        record.state, record.state_since = "updating", time.time()
        figure_store.save(record)
        busy = figure_cards.figure_card(record, busy=True)
        await _show(context, message_id, busy)
        task = asyncio.create_task(_redraw(record.figure_id, presentation, message_id, context.adapter,
                                           context.identity, context.activity.get_conversation_reference(), lock))
    except BaseException:
        _ready(record)
        try:
            figure_store.save(record)
        finally:
            lock.release()
        raise
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return _card(busy)
