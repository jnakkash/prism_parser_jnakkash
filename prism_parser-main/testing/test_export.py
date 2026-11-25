import json

import pandas as pd
import pytest

from fixtures import make_prism
from prism_extractor import PrismDoc, PrismParser
from prism_extractor.errors import ExportError
from prism_extractor.export import (
    default_labels,
    flatten_columns,
    safe_filename,
    write_csv,
    write_manifest,
)
from prism_extractor.extractors.base import safe_component


def test_safe_filename_cases():
    taken: set[str] = set()
    name = safe_filename("A/B: dose", taken)
    assert "/" not in name and ":" not in name
    assert safe_filename("CON", taken).split(".")[0].upper() != "CON"
    dots = safe_filename("..", taken)
    assert dots and dots != ".."
    assert not safe_filename("name. ", taken).removesuffix(".csv").endswith((".", " "))
    assert len(safe_filename("x" * 300, taken)) <= 120 + len(".csv")
    assert safe_filename("x?", taken) == "x_.csv"
    assert safe_filename("x*", taken) == "x_-2.csv"
    for key in ["A/B: dose", "CON", "..", "name. ", "x" * 300, "?", ""]:
        result = safe_filename(key, taken)
        assert result.endswith(".csv") and safe_component(result)


def test_default_labels_dedupe():
    files = ["a/s.prism", "b/s.prism", "c/t.prism"]
    assert default_labels(files) == ["s", "s-2", "t"]


def test_flatten_columns():
    df = pd.DataFrame(
        [[1, 2]], columns=pd.MultiIndex.from_tuples([("A", "Rep_1"), ("A", "Rep_2")])
    )
    assert list(flatten_columns(df).columns) == ["A|Rep_1", "A|Rep_2"]


def test_write_csv_refuses_overwrite(tmp_path):
    df = pd.DataFrame({"a": [1]})
    taken: set[str] = set()
    path = write_csv(df, tmp_path, "t", taken)
    assert path.exists()
    with pytest.raises(ExportError) as err:
        write_csv(df, tmp_path, "t", set())
    assert err.value.code == "export_error"
    assert write_csv(df, tmp_path, "t", set(), overwrite=True) == path


def test_concat_collision_raises(tmp_path):
    path = make_prism(
        tmp_path / "d.prism",
        sheets={"s1": {"uid": "s1", "dataSets": ["ds"]}},
        sets={"ds": {"title": "DS"}},
        tables={"s1": "1\n2\n"},
        titles={"s1": "Tab"},
    )
    d = PrismParser(str(path)).parse()
    assert d.tables
    with pytest.raises(ValueError, match=r"Tab.*labels|labels"):
        PrismDoc.concat([d, d])
    key = next(iter(d.tables))
    with pytest.raises(ValueError) as err:
        PrismDoc.concat([d, d])
    assert repr(key) in str(err.value) and "labels" in str(err.value)
    with pytest.raises(ValueError):
        PrismDoc.concat([d, d], ["a", "a"])
    merged = PrismDoc.concat([d, d], ["a", "b"])
    assert list(merged.tables) == [f"a/{key}", f"b/{key}"]
    assert set(merged._table_origins) == set(merged.tables)


def test_safe_filename_case_insensitive_and_long_dedupe():
    taken: set[str] = set()
    a, b = safe_filename("x", taken), safe_filename("X", taken)
    assert a.casefold() != b.casefold()
    taken = set()
    a, b = safe_filename("X", taken), safe_filename("x", taken)
    assert a.casefold() != b.casefold()
    taken = set()
    names = [safe_filename("x" * 300, taken) for _ in range(12)]
    assert len(set(names)) == 12
    assert all(len(n) - len(".csv") <= 120 for n in names)


def test_default_labels_no_duplicate_with_existing_suffix():
    labels = default_labels(["a/s.prism", "b/s.prism", "c/s-2.prism"])
    assert len(set(labels)) == 3


def _docs_with_dataset(tmp_path, set_bodies):
    docs = []
    for i, (title, body) in enumerate(zip(["T1", "T2"], set_bodies)):
        path = make_prism(
            tmp_path / f"d{i}.prism",
            sheets={f"s{i}": {"uid": f"s{i}", "dataSets": ["ds"]}},
            sets={"ds": body},
            tables={f"s{i}": "1\n2\n"},
            titles={f"s{i}": title},
        )
        docs.append(PrismParser(str(path)).parse())
    assert docs[0].raw_datasets and docs[1].raw_datasets
    return docs


def test_concat_raw_dataset_collision(tmp_path):
    docs = _docs_with_dataset(tmp_path, [{"title": "A"}, {"title": "B"}])
    with pytest.raises(ValueError, match="Pass distinct labels"):
        PrismDoc.concat(docs)
    assert len(PrismDoc.concat(docs, ["a", "b"]).raw_datasets) == 2


def test_concat_identical_raw_dataset_merges_once(tmp_path):
    docs = _docs_with_dataset(tmp_path, [{"title": "A"}, {"title": "A"}])
    assert len(PrismDoc.concat(docs).raw_datasets) == 1
    assert len(PrismDoc.concat(docs, ["a", "b"]).raw_datasets) == 2


def test_write_manifest_has_the_documented_keys(tmp_path, sample_prism):
    import prism_extractor

    doc = PrismParser(str(sample_prism)).parse()
    dest = write_manifest(tmp_path / "m.json", command="export-long", inputs=[sample_prism], docs=[doc],
                          options={"strict": False}, outputs=[tmp_path / "x.csv"])
    manifest = json.loads(dest.read_text(encoding="utf-8"))
    assert sorted(manifest) == ["command", "counts", "inputs", "options", "outputs", "parser_version", "warnings"]
    assert manifest["parser_version"] == prism_extractor.__version__
    assert manifest["outputs"] == ["x.csv"] and manifest["options"] == {"strict": False}
