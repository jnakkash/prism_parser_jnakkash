"""Private turn storage and expiring links for Teams cards."""

import hashlib
import hmac
import json
import os
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote
from uuid import uuid4

from config import DefaultConfig
from prism_extractor.extractors.base import safe_component


@dataclass
class FigureCounts:
    """Requested, rendered, queued and delivered figures are different states."""
    requested: int = 0
    rendered: int = 0
    queued: int = 0
    delivered: int = 0
    failed: int = 0


@dataclass
class TurnFiles:
    owner: str
    id: str = field(default_factory=lambda: uuid4().hex)
    exports: list[Path] = field(default_factory=list)
    plots: list[Path] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)  # markdown tables sent as written, after the reply
    review_revision: str | None = None
    evidence: list = field(default_factory=list)  # ToolEvidence records, drained by the agent loop
    figures: "FigureCounts" = field(default_factory=lambda: FigureCounts())
    query_points: int = 0
    figure_meta: dict = field(default_factory=dict)  # preview file name -> {title, subtitle, caption, links}
    card_linked: set[str] = field(default_factory=set)  # file names a figure card already links (Task 7)
    restyled: list[str] = field(default_factory=list)  # figure ids whose existing card shows a new revision

    @property
    def uploads(self) -> Path:
        return DefaultConfig.UPLOAD_ROOT / self.owner

    @property
    def output(self) -> Path:
        return DefaultConfig.ARTIFACT_ROOT / self.id

    def _upload_name_record(self, filename: str) -> Path:
        digest = hashlib.sha256(os.path.normcase(filename).encode()).hexdigest()
        return self.uploads / ".display-names" / f"{digest}.json"

    def upload_filename(self, safe_name: str, original: str) -> str:
        if not (self.uploads / safe_name).exists() or self.upload_display_name(safe_name) == original:
            return safe_name
        stem, extension = Path(safe_name).stem, Path(safe_name).suffix
        digest = hashlib.sha256(original.encode("utf-8", errors="surrogatepass")).hexdigest()[:12]
        candidate_stem = f"{stem[:150]}-{digest}"
        candidate = f"{candidate_stem}{extension}"
        index = 2
        while (self.uploads / candidate).exists() and self.upload_display_name(candidate) != original:
            candidate = f"{candidate_stem}-{index}{extension}"
            index += 1
        return candidate

    @staticmethod
    def _upload_version(path: Path) -> list[int]:
        stat = path.stat()
        return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns]

    def remember_upload_name(self, filename: str, original: str) -> None:
        """Persist the original display name alongside this owned upload version."""
        record = self._upload_name_record(filename)
        if filename == original:
            record.unlink(missing_ok=True)
            return
        record.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(dir=record.parent, mode="w", encoding="utf-8", delete=False) as output:
                temporary = Path(output.name)
                json.dump([self._upload_version(self.uploads / filename), original], output)
            temporary.replace(record)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def upload_display_name(self, filename: str) -> str:
        if not safe_component(filename):
            return filename
        try:
            record = self._upload_name_record(filename)
            version, original = json.loads(record.read_text(encoding="utf-8"))
            if isinstance(original, str) and version == self._upload_version(self.uploads / filename):
                return original
        except (OSError, ValueError):
            pass
        return filename


turn_files = ContextVar[TurnFiles | None]("turn_files", default=None)


def turn_owner(activity) -> str:
    conversation = activity.conversation
    sender = activity.from_property
    if not conversation or not conversation.id or not sender or not sender.id:
        return uuid4().hex
    tenant = getattr(conversation, "tenant_id", None)
    identity = [activity.channel_id, tenant, conversation.id, sender.id]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _signature(route: str, turn_id: str, name: str, expires: int) -> str:
    payload = json.dumps([route, turn_id, name, expires]).encode()
    return hmac.new(DefaultConfig.ASSET_SIGNING_KEY, payload, hashlib.sha256).hexdigest()


def asset_url(route: str, turn_id: str, name: str) -> str:
    expires = int(time.time()) + DefaultConfig.ASSET_TTL_SECONDS
    signature = _signature(route, turn_id, name, expires)
    base = DefaultConfig.BOT_ENDPOINT.rstrip("/")
    return f"{base}/{route}/{turn_id}/{quote(name, safe='')}?exp={expires}&sig={signature}"


def valid_asset_signature(
    route: str, turn_id: str, name: str, expiry: str, signature: str
) -> bool:
    if not (re.fullmatch("[0-9]{1,12}", expiry) and re.fullmatch("[0-9a-f]{64}", signature)):
        return False
    expires = int(expiry)
    return time.time() < expires and hmac.compare_digest(
        _signature(route, turn_id, name, expires), signature
    )


def authorized_asset(
    route: str, turn_id: str, name: str, expiry: str, signature: str
) -> Path | None:
    if not (
        re.fullmatch("[0-9a-f]{32}", turn_id)
        and safe_component(name)
        and valid_asset_signature(route, turn_id, name, expiry, signature)
    ):
        return None
    root = DefaultConfig.ARTIFACT_ROOT.resolve()
    path = root / turn_id / name
    try:
        if path.resolve().parent == root / turn_id and path.is_file():
            return path
    except (OSError, RuntimeError):
        return None
    return None
