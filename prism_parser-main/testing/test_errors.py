import zipfile

import pytest

from prism_extractor.errors import (
    ExportError,
    InvalidArchiveError,
    MalformedDocumentError,
    PrismError,
    UnsupportedOperationError,
)
from prism_extractor.extractors.base import PrismExtractor


def test_non_zip_raises_invalid_archive(tmp_path):
    path = tmp_path / "x.prism"
    path.write_text("not a zip")
    with pytest.raises(InvalidArchiveError) as info:
        PrismExtractor(path).extract()
    assert info.value.code == "invalid_archive"
    assert info.value.exit_code == 3
    assert info.value.path.endswith("x.prism")


def test_missing_document_json(tmp_path):
    path = tmp_path / "a.prism"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.txt", "x")
    with pytest.raises(InvalidArchiveError, match="document.json"):
        PrismExtractor(path).extract()


def test_malformed_document_json(tmp_path):
    path = tmp_path / "b.prism"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("document.json", "{not json")
    with pytest.raises(MalformedDocumentError) as info:
        PrismExtractor(path).extract()
    assert info.value.code == "malformed_document"
    assert info.value.exit_code == 3


@pytest.mark.parametrize(
    "cls",
    [
        PrismError,
        InvalidArchiveError,
        MalformedDocumentError,
        UnsupportedOperationError,
        ExportError,
    ],
)
def test_errors_are_value_errors(cls):
    assert issubclass(cls, ValueError)
