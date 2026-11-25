"""Hostile archives must be refused, and extraction temp dirs must not leak."""

import tempfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest

from prism_extractor import PrismParser
from prism_extractor.extractors import base

from fixtures import make_prism

SHEET = {"s": {"uid": "t", "dataSets": ["A"]}}


def _build(path, extra):
    return make_prism(
        path,
        sheets=SHEET,
        sets={"A": {"title": "A"}},
        tables={"t": "1\n"},
        extra_members=extra,
    )


def _symlink():
    info = ZipInfo("link")
    info.external_attr = 0o120777 << 16
    return info


def _mark_encrypted(path):
    """ZipFile.writestr resets flag_bits, so set the encrypted bit in the central
    directory entry of enc.txt after the archive is written."""
    data = bytearray(Path(path).read_bytes())
    at = data.rindex(b"enc.txt")  # last hit is the central directory entry
    data[at - 46 + 8] |= 0x1
    Path(path).write_bytes(data)


HOSTILE = {
    "traversal": [("../outside", "x")],
    "symlink": [(_symlink(), "target")],
    "encrypted": [("enc.txt", "x")],
    "device_name": [("CON.txt", "x")],
    "case_duplicate": [("a.txt", "1"), ("A.txt", "2")],
}


@pytest.mark.parametrize("case", HOSTILE)
def test_hostile_archive_rejected(tmp_path, case):
    path = _build(tmp_path / "bad.prism", HOSTILE[case])
    if case == "encrypted":
        _mark_encrypted(path)
    with pytest.raises(ValueError, match="(?i)unsafe"):
        PrismParser(str(path)).parse()


def test_member_count_cap(tmp_path, monkeypatch):
    path = _build(tmp_path / "many.prism", None)
    monkeypatch.setattr(base, "MAX_ARCHIVE_MEMBERS", 1)
    with pytest.raises(ValueError, match="(?i)too many"):
        PrismParser(str(path)).parse()


def test_temp_dir_removed_after_success_and_failure(tmp_path, monkeypatch):
    created = []
    real = tempfile.mkdtemp

    def record(*args, **kwargs):
        created.append(real(*args, **kwargs))
        return created[-1]

    monkeypatch.setattr(base.tempfile, "mkdtemp", record)
    PrismParser(str(_build(tmp_path / "ok.prism", None))).parse()
    # Malformed document.json fails after extraction, so mkdtemp has run.
    bad = tmp_path / "bad.prism"
    with ZipFile(bad, "w") as archive:
        archive.writestr("document.json", "{not json")
    with pytest.raises(Exception):
        PrismParser(str(bad)).parse()
    assert len(created) == 2
    assert not any(Path(p).exists() for p in created)
