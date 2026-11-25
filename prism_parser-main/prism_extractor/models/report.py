"""Intake report: what the parser skipped, guessed or could not support."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class IntakeRecord:
    level: Literal["info", "warning", "error"]
    code: str
    message: str
    source_file: str | None = None
    sheet_id: str | None = None
    uid: str | None = None
