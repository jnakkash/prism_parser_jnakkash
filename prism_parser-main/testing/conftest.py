import json
from pathlib import Path
from zipfile import ZipFile

import pytest


@pytest.fixture(autouse=True)
def _no_intent_classifier(monkeypatch):
    # Scripted fake models must not have their replies consumed by the intent classifier call.
    monkeypatch.setenv("PRISM_INTENT", "off")


@pytest.fixture
def sample_prism(tmp_path):
    path = tmp_path / "sample.prism"
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", json.dumps({
            "creator": "Synthetic fixture",
            "labNote": "QA-LOT-71",
            "sheets": {"data": ["sheet"]},
            "sheetAttributesMap": {"sheet": {"title": "Demo measurements"}},
        }))
        archive.writestr("data/sheets/sheet/sheet.json", json.dumps({
            "table": {"uid": "table", "xDataSet": "x", "dataSets": ["y"]},
        }))
        archive.writestr("data/sets/y.json", '{"title":"Signal"}')
        archive.writestr("data/tables/table/data.csv", "1,3,4\n2,5,6\n")
    return path


@pytest.fixture
def local_compat_prism():
    path = Path(__file__).parent / "xGVHD Hooke in vivo POC CD45 10 and 30.prism"
    if not path.is_file():
        pytest.skip("Optional local compatibility fixture is absent")
    return path
