"""Safe CSV export helpers: portable filenames, flat columns, no silent overwrite."""

import hashlib
import json
import re
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from .errors import ExportError
from .extractors.base import safe_component

_MAX_STEM = 120
_UNSAFE = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


def safe_filename(key: str, taken: set[str], suffix: str = ".csv") -> str:
    """Return a unique portable filename for `key` and record it in `taken`."""
    stem = _UNSAFE.sub("_", key).rstrip(". ")[:_MAX_STEM].rstrip(". ")
    if not safe_component(stem):
        stem = f"_{stem}"[:_MAX_STEM]
    folded = {t.casefold() for t in taken}  # case-insensitive filesystems
    base, n = stem, 1
    while (name := f"{stem}{suffix}").casefold() in folded:
        n += 1
        tail = f"-{n}"
        stem = f"{base[: _MAX_STEM - len(tail)]}{tail}"
    taken.add(name)
    return name


def default_labels(files: Sequence[str]) -> list[str]:
    """File stems; duplicates become `stem`, `stem-2`, ..."""
    used: set[str] = set()
    labels = []
    for file in files:
        stem = Path(file).stem
        label, n = stem, 1
        while label in used:
            n += 1
            label = f"{stem}-{n}"
        used.add(label)
        labels.append(label)
    return labels


def flatten_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Join MultiIndex column levels with `|`."""
    if not isinstance(df.columns, pd.MultiIndex):
        return df
    out = df.copy()
    out.columns = ["|".join(str(p) for p in col) for col in df.columns]
    return out


def write_csv(
    df: pd.DataFrame,
    out_dir: Path,
    key: str,
    taken: set[str],
    *,
    overwrite: bool = False,
    index: bool = False,
) -> Path:
    dest = Path(out_dir) / safe_filename(key, taken)
    if dest.exists() and not overwrite:
        raise ExportError(f"Refusing to overwrite {dest}", path=str(dest))
    flatten_columns(df).to_csv(dest, index=index)
    return dest


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def write_manifest(
    path: Path, *, command: str, inputs: list[Path], docs: list, options: dict, outputs: list[Path]
) -> Path:
    """Write a run record: inputs by name and hash, options, counts, intake warnings, output names.

    No measurement values and no folders, so the same inputs and options give the same file anywhere.
    """
    from . import __version__

    dest = Path(path)
    if dest.resolve() in {Path(o).resolve() for o in outputs}:
        raise ExportError(f"Manifest path is also an export: {dest}", path=str(dest))

    def fits(doc):
        return sum(len(getattr(a.results, "fits", None) or {}) for a in doc.analyses.values())

    manifest = {
        "parser_version": __version__,
        "command": command,
        "inputs": [{"name": Path(f).name, "sha256": _sha256(f), "size": Path(f).stat().st_size} for f in inputs],
        "options": options,
        "counts": [
            {"name": Path(f).name, "tables": len(d.tables), "analyses": len(d.analyses),
             "datasets": len(d.raw_datasets), "fits": fits(d)}
            for f, d in zip(inputs, docs)
        ],
        # Messages can carry exception text with temp folders; code and location identify the warning.
        "warnings": [
            {"source_file": r.source_file, "level": r.level, "code": r.code, "sheet_id": r.sheet_id, "uid": r.uid}
            for d in docs for r in d.report
        ],
        "outputs": sorted(Path(o).name for o in outputs),
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return dest
