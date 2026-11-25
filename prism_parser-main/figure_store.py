"""Persisted figure records: the tool call that drew a figure, its revisions and the files it read.

A record lets a card action redraw the same figure with other presentation options. It lives in
``ARTIFACT_ROOT/figures/<id>/spec.json``; no token, signed URL or file content is ever stored.
"""

from __future__ import annotations

import functools
import hashlib
import inspect
import json
import logging
import os
import re
import shutil
import sys
import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from config import DefaultConfig
from prism_extractor.plotting import theme

logger = logging.getLogger(__name__)

_ID = re.compile(r"[0-9a-f]{32}")
KEEP_REVISIONS = 5
# The tool applies these itself, so a replay needs them with the other arguments.
_KEPT_ARGS = ("xscale", "yscale")


@dataclass
class RecordedCall:
    tool: str
    args: dict
    sources: list[Path] = field(default_factory=list)
    revision: str | None = None  # data revision (review or data table) the figure was drawn from
    call_id: str = field(default_factory=lambda: uuid4().hex)  # shared by every figure this call draws


# The one source of truth for the running figure tool: provenance and the saved record both read it.
current_call: ContextVar[RecordedCall | None] = ContextVar("prism_current_call", default=None)


def records_call(tool: str, sources: Callable[[dict], list[Path]],
                 revision: Callable[[dict], str | None] | None = None):
    """Decorator: for the duration of the call, ``current_call`` holds its arguments (presentation keys aside),
    the files it reads and the data revision. The context is reset when the call ends, whatever happens."""
    def decorate(fn):
        signature = inspect.signature(fn)

        @functools.wraps(fn)
        def run(*args, **kwargs):
            bound = signature.bind_partial(*args, **kwargs)
            bound.apply_defaults()
            given = dict(bound.arguments)
            shown = {k: v for k, v in given.items() if k not in theme.PRESENTATION_KEYS or k in _KEPT_ARGS}
            try:
                found = list(dict.fromkeys(sources(given)))
                data_revision = revision(given) if revision else None
            except Exception as exc:  # a missing file is reported by the tool itself
                logger.warning("Figure sources unresolved for %s (%s).", tool, type(exc).__name__)
                found, data_revision = [], None
            token = current_call.set(RecordedCall(tool, shown, found, data_revision))
            try:
                return fn(*args, **kwargs)
            finally:
                current_call.reset(token)

        return run

    return decorate


@dataclass
class Revision:
    folder: str  # export folder (turn id) under ARTIFACT_ROOT holding the files
    files: dict[str, str]  # role -> file name
    presentation: dict
    sha256: dict[str, str]  # file name -> SHA-256
    created: float
    series: list[dict]  # theme.extract_series of this figure; gids are local to the figure
    text: dict = field(default_factory=dict)  # title, subtitle, caption as drawn: the card's alt text


@dataclass
class FigureRecord:
    figure_id: str
    owner: str
    tool: str | None
    args: dict
    figure_index: int
    presentation_original: dict
    revision: int
    revisions: dict[int, Revision]
    sources: list[dict]
    message: dict | None
    state: str
    state_since: float
    created: float
    theme_version: str
    call_id: str = ""  # the drawing call's id; records saved before it existed have none


def _roots() -> tuple[Path, ...]:
    # app is read at call time: figure_store must not import it, and the replay rig overrides PRISM_FILES_DIR.
    prism_dir = getattr(sys.modules.get("app"), "PRISM_FILES_DIR", None)
    return (DefaultConfig.UPLOAD_ROOT, DefaultConfig.ARTIFACT_ROOT, *([Path(prism_dir)] if prism_dir else []))


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_records(paths) -> list[dict]:
    """``{name, path, sha256}`` per readable file; ``path`` is relative to the upload or artifact root."""
    records = []
    for path in paths:
        path = Path(path)
        try:
            digest = _digest(path)
        except OSError:
            logger.warning("A figure source file could not be hashed.")
            continue
        relative = path.name
        for root in _roots():
            try:
                relative = path.resolve().relative_to(root.resolve()).as_posix()
                break
            except ValueError:
                continue
        records.append({"name": path.name, "path": relative, "sha256": digest})
    return records


def sources_unchanged(record: FigureRecord) -> bool:
    """Every recorded source still exists with the recorded hash. A figure drawn by a tool whose sources never
    resolved counts as changed: nothing can show its data is the same."""
    if record.tool and not record.sources:
        return False
    for source in record.sources:
        for root in _roots():
            path = root / source["path"]
            try:
                if path.is_file():
                    if _digest(path) != source["sha256"]:
                        return False
                    break
            except OSError:
                return False
        else:
            return False
    return True


def create(owner: str, call: RecordedCall | None, figure_index: int, revision: Revision) -> FigureRecord:
    now = time.time()
    return FigureRecord(
        figure_id=uuid4().hex, owner=owner, tool=call.tool if call else None, args=dict(call.args) if call else {},
        figure_index=figure_index, presentation_original=dict(revision.presentation), revision=0,
        revisions={0: revision}, sources=source_records(call.sources) if call else [], message=None,
        state="ready", state_since=now, created=now, theme_version=theme.THEME_VERSION,
        call_id=call.call_id if call else "")


def _folder(figure_id: str) -> Path | None:
    if isinstance(figure_id, str) and _ID.fullmatch(figure_id):
        return DefaultConfig.ARTIFACT_ROOT / "figures" / figure_id
    return None


def discard(figure_id: str) -> None:
    """Delete one record folder (a replay's scratch record); touches only ``figures/<id>``."""
    folder = _folder(figure_id)
    if folder is not None:
        shutil.rmtree(folder, ignore_errors=True)


def save(record: FigureRecord) -> None:
    folder = _folder(record.figure_id)
    if folder is None:
        raise ValueError("Invalid figure id.")
    folder.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=folder, delete=False, encoding="utf-8", suffix=".tmp") as output:
        try:
            json.dump(asdict(record), output, default=str)
        except BaseException:
            output.close()
            Path(output.name).unlink(missing_ok=True)
            raise
    try:
        os.replace(output.name, folder / "spec.json")
    except BaseException:
        Path(output.name).unlink(missing_ok=True)
        raise


def load(figure_id: str) -> FigureRecord | None:
    folder = _folder(figure_id)
    if folder is None:
        return None
    try:
        data = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
        data["revisions"] = {int(k): Revision(**v) for k, v in data["revisions"].items()}
        return FigureRecord(**data)
    except (OSError, ValueError, TypeError, KeyError):
        return None


def add_revision(record: FigureRecord, revision: Revision) -> FigureRecord:
    record.revision += 1
    record.revisions[record.revision] = revision
    for number in sorted(record.revisions)[:-KEEP_REVISIONS]:
        del record.revisions[number]
    return record


def sweep(now: float | None = None) -> int:
    """Delete record folders older than ``FIGURE_RETENTION_DAYS``; returns how many. Touches only ``figures/<id>``."""
    now = time.time() if now is None else now
    limit = now - DefaultConfig.FIGURE_RETENTION_DAYS * 86400
    removed = 0
    try:
        folders = [p for p in (DefaultConfig.ARTIFACT_ROOT / "figures").iterdir()
                   if p.is_dir() and _ID.fullmatch(p.name)]
    except OSError:
        return 0
    for folder in folders:
        try:
            written = (folder / "spec.json").stat().st_mtime  # save rewrites spec.json: its mtime is the last write
            if written >= limit:
                continue  # fresh: not parsed
            record = load(folder.name)
            stamp = (max([record.created, *(r.created for r in record.revisions.values())]) if record
                     else written)
        except (OSError, TypeError, ValueError):
            continue
        if stamp < limit:
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
    return removed
