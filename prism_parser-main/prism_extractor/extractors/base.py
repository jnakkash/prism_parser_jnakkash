"""
Base extractor interface
"""

import zipfile
import tempfile
import shutil
from pathlib import Path
import stat
from typing import Literal, Optional
from ..models import PrismDoc, DocumentMeta
from ..models.report import IntakeRecord
import json
from pydantic import ValidationError
from ..errors import InvalidArchiveError, MalformedDocumentError, PrismError

MAX_ARCHIVE_MEMBERS = 20_000
MAX_EXPANDED_BYTES = 512 * 1024 * 1024
_WINDOWS_DEVICE_NAMES = {
    "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
    *(f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "123456789¹²³"),
}


def safe_component(value: str) -> bool:
    """Accept one portable path component, never a drive, path or stream."""
    return (
        isinstance(value, str)
        and value not in {"", ".", ".."}
        and not any(c in '/\\:*?"<>|' or ord(c) < 32 for c in value)
        and not value.endswith((" ", "."))
        and value.split(".", 1)[0].rstrip().upper() not in _WINDOWS_DEVICE_NAMES
    )


def validate_prism_archive(archive: zipfile.ZipFile) -> None:
    """Check extraction costs and member paths before writing any files."""
    entries = archive.infolist()
    if len(entries) > MAX_ARCHIVE_MEMBERS:
        raise InvalidArchiveError("Prism archive contains too many members.")
    if sum(member.file_size for member in entries) > MAX_EXPANDED_BYTES:
        raise InvalidArchiveError("Prism archive exceeds the expanded size limit.")
    seen = set()
    for member in entries:
        name = member.orig_filename.rstrip("/")
        folded = name.casefold()
        if (
            any(not safe_component(part) for part in name.split("/"))
            or stat.S_ISLNK(member.external_attr >> 16)
            or member.flag_bits & 1
            or folded in seen
        ):
            raise InvalidArchiveError(
                "Prism archive contains an unsafe or duplicate member."
            )
        seen.add(folded)
    if "document.json" not in archive.NameToInfo:
        raise InvalidArchiveError(
            "Prism archive must contain document.json at its root."
        )


class PrismExtractor:
    """Simple interface for Prism file extraction"""

    def __init__(self, prism_file: Path):
        self.prism_file = Path(prism_file)
        self.temp_dir: Optional[str] = None
        self.records: list[IntakeRecord] = []

    def _note(
        self,
        level: Literal["info", "warning", "error"],
        code: str,
        message: str,
        *,
        sheet_id: str | None = None,
        uid: str | None = None,
    ) -> None:
        """Record a skipped or guessed input instead of dropping it silently."""
        record = IntakeRecord(level, code, message, None, sheet_id, uid)
        # A sheet read twice is reported once, at the more severe level.
        rank = {"info": 0, "warning": 1, "error": 2}
        for i, old in enumerate(self.records):
            if (old.code, old.sheet_id, old.uid) == (code, sheet_id, uid):
                if rank[level] > rank[old.level]:
                    self.records[i] = record
                return
        self.records.append(record)

    def extract(self) -> PrismDoc:
        """Extract Prism file and return document"""
        try:
            with zipfile.ZipFile(self.prism_file, "r") as zf:
                validate_prism_archive(zf)
                if not self.temp_dir:
                    self.temp_dir = tempfile.mkdtemp()
                zf.extractall(self.temp_dir)

                # Parse document metadata
                doc_path = Path(self.temp_dir) / "document.json"
                try:
                    with open(doc_path) as f:
                        doc_data = json.load(f)
                    metadata = DocumentMeta.model_validate(doc_data)
                except (json.JSONDecodeError, ValidationError) as exc:
                    raise MalformedDocumentError(
                        f"document.json is not a valid Prism document: {exc}"
                    ) from exc
                document = PrismDoc(metadata=metadata)

                return document

        except zipfile.BadZipFile as exc:
            self.cleanup()
            path = str(self.prism_file)
            if self.prism_file.suffix.lower() == ".pzf":
                raise InvalidArchiveError(
                    "Legacy PZF is unsupported. "
                    "Save a copy as .prism in GraphPad Prism.",
                    path=path,
                ) from exc
            raise InvalidArchiveError(
                "Expected a ZIP-based GraphPad Prism .prism document.", path=path
            ) from exc
        except Exception as exc:
            self.cleanup()
            if isinstance(exc, PrismError) and exc.path is None:
                exc.path = str(self.prism_file)
            raise

    def cleanup(self):
        """Explicitly cleanup temp directory"""
        if self.temp_dir:
            shutil.rmtree(self.temp_dir)
            self.temp_dir = None

    def _get_temp_path(self, relative_path: str) -> Path:
        """Helper to get temp file paths"""
        if not self.temp_dir:
            raise RuntimeError("Temp directory not initialized")
        return Path(self.temp_dir) / relative_path
