"""Skipped or guessed input is reported, never silent."""

import json
from zipfile import ZipFile

import pytest
from prism_extractor import PrismParser
from prism_extractor.errors import PrismError

from fixtures import make_prism


def _bad_sheets(tmp_path):
    return make_prism(
        tmp_path / "bad.prism",
        sheets={"s1": {"uid": "../evil"}, "s2": {"uid": "missing"}},
        sets={},
        tables={},
    )


def test_skipped_sheets_are_reported_not_silent(tmp_path, capsys):
    doc = PrismParser(_bad_sheets(tmp_path)).parse()
    assert doc.tables == {}
    by_code = {r.code: r for r in doc.report}
    assert by_code["sheet_bad_uid"].sheet_id == "s1"
    assert by_code["sheet_missing_csv"].sheet_id == "s2"
    assert by_code["sheet_bad_uid"].source_file == "bad.prism"
    assert capsys.readouterr().out == ""


def test_sheet_folder_missing_entirely(tmp_path):
    path = tmp_path / "nodata.prism"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "document.json", json.dumps({"sheets": {"data": ["s1"]}})
        )
    doc = PrismParser(path).parse()
    assert [(r.code, r.sheet_id) for r in doc.report] == [("sheet_missing_json", "s1")]


def test_strict_raises_on_error_records(tmp_path):
    with pytest.raises(PrismError, match="sheet_bad_uid"):
        PrismParser(_bad_sheets(tmp_path), strict=True).parse()


def test_inferred_layout_is_warned(tmp_path):
    path = make_prism(
        tmp_path / "inf.prism",
        sheets={"s1": {"uid": "t1", "xDataSet": "x", "dataSets": ["d1"]}},
        sets={"x": {}, "d1": {"title": "A"}},
        tables={"t1": "1,3,4\n2,5,6\n"},
    )
    report = PrismParser(path).parse().report
    inferred = [r for r in report if r.code == "layout_inferred"]
    assert len(inferred) == 1
    assert inferred[0].level == "warning" and inferred[0].sheet_id == "s1"


def test_unsupported_analysis_is_info(tmp_path):
    path = make_prism(
        tmp_path / "surv.prism",
        sheets={},
        sets={},
        tables={},
        analyses={
            "a2": {
                "parameters": {"analysisClass": "SURVIVAL"},
                "sheet": {"title": "Surv"},
                "results": {"content": {}},
            }
        },
    )
    rec = [r for r in PrismParser(path).parse().report if r.code == "analysis_unsupported"]
    assert len(rec) == 1 and rec[0].level == "info"


def test_clean_file_has_no_error_records(sample_prism):
    doc = PrismParser(sample_prism).parse()
    assert not [r for r in doc.report if r.level == "error"]


def _with_result_sheet(tmp_path, name, sheets, sets, tables, result_sheet):
    return make_prism(
        tmp_path / name,
        sheets=sheets,
        sets=sets,
        tables=tables,
        analyses={
            "a1": {"parameters": {"analysisClass": "SURVIVAL"}, "sheet": {"title": "A"}}
        },
        extra_members=[("analyses/a1/result_sheets/x.json", json.dumps(result_sheet))],
    )


def test_legacy_result_sheet_probe_miss_is_not_an_error(tmp_path):
    p = _with_result_sheet(tmp_path, "legacy.prism", {}, {}, {}, {})
    doc = PrismParser(p, strict=True).parse()
    assert not [r for r in doc.report if r.level == "error"]


def test_no_duplicate_records_across_passes(tmp_path):
    p = _with_result_sheet(
        tmp_path,
        "dup.prism",
        {"s1": {"uid": "t1", "xDataSet": "x", "dataSets": ["d1"]}},
        {"x": {}, "d1": {"title": "A"}},
        {"t1": "1,3,4\n2,5,6\n"},
        {"dataSheet": "s1"},
    )
    keys = [(r.code, r.sheet_id, r.uid) for r in PrismParser(p).parse().report]
    assert keys.count(("layout_inferred", "s1", None)) == 1
    assert len(keys) == len(set(keys))


def test_corrupt_referenced_dataset_is_error_and_strict_raises(tmp_path):
    p = make_prism(
        tmp_path / "corrupt.prism",
        sheets={"s1": {"uid": "t1", "dataSets": ["A", "B"]}},
        sets={"A": {"title": "A"}},
        tables={"t1": "1,2\n"},
        extra_members=[("data/sets/B.json", "{not json")],
    )
    report = PrismParser(p).parse().report
    assert [r.level for r in report if r.code == "dataset_unreadable" and r.uid == "B"] == [
        "error"
    ]
    with pytest.raises(PrismError, match="dataset_unreadable"):
        PrismParser(p, strict=True).parse()


def test_missing_dataset_json_is_warned_and_values_kept(tmp_path):
    kw = dict(sheets={"s1": {"uid": "t1", "dataSets": ["A"]}}, tables={"t1": "7\n"})
    ok = make_prism(tmp_path / "ok.prism", sets={"A": {"title": "A"}}, **kw)
    assert not [r for r in PrismParser(ok).parse().report if r.code == "dataset_missing"]
    bad = make_prism(tmp_path / "bad.prism", sets={}, **kw)
    doc = PrismParser(bad).parse()
    rec = [r for r in doc.report if r.code == "dataset_missing"]
    assert len(rec) == 1 and rec[0].level == "warning" and rec[0].uid == "A"
    assert rec[0].sheet_id == "s1"
    assert doc.tables[next(iter(doc.tables))].data.iloc[0, 0] == 7


def test_result_sheet_with_missing_csv_is_warning_only(tmp_path):
    p = _with_result_sheet(tmp_path, "rs.prism", {}, {}, {}, {"dataSheet": "r1"})
    with ZipFile(p, "a") as archive:
        archive.writestr("data/sheets/r1/sheet.json", json.dumps({"table": {"uid": "rt"}}))
    doc = PrismParser(p, strict=True).parse()
    assert not [r for r in doc.report if r.level == "error"]
    rec = [r for r in doc.report if r.code == "result_sheet_unreadable"]
    assert len(rec) >= 1 and all(r.level == "warning" for r in rec)
    assert "sheet_missing_csv" in rec[0].message


def test_concat_tags_report_source_with_label(sample_prism, tmp_path):
    from prism_extractor.models import PrismDoc

    p = _bad_sheets(tmp_path)
    d1, d2 = PrismParser(p).parse(), PrismParser(p).parse()
    merged = PrismDoc.concat([d1, d2], labels=["a", "b"])
    sources = [r.source_file for r in merged.report]
    assert sources[: len(d1.report)] == ["a:bad.prism"] * len(d1.report)
    assert sources[len(d1.report):] == ["b:bad.prism"] * len(d2.report)
