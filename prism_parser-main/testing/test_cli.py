import csv
import json
from pathlib import Path

import pytest

from fixtures import make_prism, nlr_parameters, nlr_results
from prism_extractor.cli import main


def _lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def _two_sheets(tmp_path, titles):
    return make_prism(
        tmp_path / "two.prism",
        sheets={
            "s1": {"uid": "s1", "xDataSet": "x", "dataSets": ["y"]},
            "s2": {"uid": "s2", "xDataSet": "x", "dataSets": ["y"]},
        },
        sets={"x": {"title": "XData"}, "y": {"title": "Signal"}},
        tables={"s1": "1,3,4\n", "s2": "1,3,4\n"},
        titles=titles,
    )


def test_info_and_lists_exit_zero(sample_prism, capsys):
    assert main(["info", str(sample_prism)]) == 0
    assert "tables: 1" in capsys.readouterr().out
    assert main(["list-tables", str(sample_prism)]) == 0
    assert main(["list-analyses", str(sample_prism)]) == 0


def test_wide_export_keeps_x_and_replicate_headers(sample_prism, tmp_path):
    out = tmp_path / "out"
    assert main(["export-tables", str(sample_prism), "--output", str(out)]) == 0
    files = list(out.glob("*.csv"))
    assert len(files) == 1
    lines = _lines(files[0])
    assert lines[0] == "XData,Signal|Rep_1,Signal|Rep_2"
    assert lines[1] == "1,3,4"


def test_long_export_has_provenance_columns(sample_prism, tmp_path):
    out = tmp_path / "out"
    args = ["export-tables", str(sample_prism), "--format", "long", "--output"]
    assert main([*args, str(out)]) == 0
    header = set(_lines(next(out.glob("*.csv")))[0].split(","))
    wanted = "sheet_id,x,Dataset,Replicate,col_uid,y,layout_inferred".split(",")
    assert set(wanted) <= header


def test_hostile_title_exports_one_safe_file(tmp_path):
    path = _two_sheets(tmp_path, {"s1": "A/B: dose", "s2": "other"})
    out = tmp_path / "out"
    assert main(["export-tables", str(path), "--output", str(out)]) == 0
    assert len(list(out.glob("*.csv"))) == 2
    assert not any(p.is_dir() for p in out.iterdir())


def test_colliding_titles_get_unique_files(tmp_path):
    path = _two_sheets(tmp_path, {"s1": "x?", "s2": "x*"})
    out = tmp_path / "out"
    assert main(["export-tables", str(path), "--output", str(out)]) == 0
    assert sorted(p.name for p in out.glob("*.csv")) == ["x_-2.csv", "x_.csv"]


def test_existing_file_requires_overwrite(sample_prism, tmp_path, capsys):
    out = tmp_path / "out"
    args = ["export-tables", str(sample_prism), "--output", str(out)]
    assert main(args) == 0
    capsys.readouterr()
    assert main(args) == 5
    assert "export_error" in capsys.readouterr().err
    assert main([*args, "--overwrite"]) == 0


def test_bad_input_exit_codes(tmp_path, capsys):
    bad = tmp_path / "bad.prism"
    bad.write_text("not a zip")
    assert main(["info", str(bad)]) == 3
    err = capsys.readouterr().err
    assert "invalid_archive" in err and "Traceback" not in err
    assert main(["info", str(tmp_path / "missing.prism")]) == 2


def test_plot_without_fits_returns_unsupported(sample_prism, capsys):
    assert main(["plot", str(sample_prism), "--type", "fitted"]) == 4
    assert "unsupported_operation" in capsys.readouterr().err


def test_merge_default_labels_keep_both_files(sample_prism, tmp_path):
    single, merged = tmp_path / "single.csv", tmp_path / "merged.csv"
    assert main(["export-long", str(sample_prism), "--output", str(single)]) == 0
    files = [str(sample_prism)] * 2
    assert main(["merge", *files, "--export-long", str(merged)]) == 0
    with open(single, newline="") as f1, open(merged, newline="") as f2:
        n1, rows = len(list(csv.DictReader(f1))), list(csv.DictReader(f2))
    assert len(rows) == 2 * n1
    sources = {r["table_source"] for r in rows}
    assert any(s.startswith("sample/") for s in sources)
    assert any(s.startswith("sample-2/") for s in sources)


def test_export_analyses_and_long_smoke(sample_prism, tmp_path):
    out = tmp_path / "a"
    assert main(["export-analyses", str(sample_prism), "--output", str(out)]) == 0
    assert (out / "analyses_summary.csv").exists()
    long_csv = tmp_path / "sub" / "long.csv"
    assert main(["export-long", str(sample_prism), "--output", str(long_csv)]) == 0
    assert long_csv.exists()


def test_merge_bad_labels_clean_errors(sample_prism, tmp_path, capsys):
    f = str(sample_prism)
    assert main(["merge", f, f, "--labels", "a", "a"]) == 2
    err = capsys.readouterr().err
    assert "invalid_argument" in err and "labels" in err and "Traceback" not in err
    assert main(["merge", f, f, "--labels", "only_one"]) == 2
    err = capsys.readouterr().err
    assert "invalid_argument" in err and "labels" in err and "Traceback" not in err


def test_unexpected_exception_is_internal_error(sample_prism, capsys, monkeypatch):
    import prism_extractor.cli as cli

    def boom(args):
        raise KeyError("x")

    monkeypatch.setattr(cli, "cmd_info", boom)
    assert main(["info", str(sample_prism)]) == 1
    err = capsys.readouterr().err
    assert "internal_error" in err and "KeyError" in err and "Traceback" not in err


def test_wide_export_oneway_and_row_titles_headers(tmp_path):
    oneway = make_prism(
        tmp_path / "one.prism",
        sheets={"s": {"uid": "s", "dataSets": ["y"]}},
        sets={"y": {"title": "Signal"}},
        tables={"s": "3,4\n5,6\n"},
        titles={"s": "One"},
    )
    out = tmp_path / "o1"
    assert main(["export-tables", str(oneway), "--output", str(out)]) == 0
    lines = _lines(next(out.glob("*.csv")))
    assert lines[0] == "Row,Signal|Rep_1,Signal|Rep_2"
    assert lines[1] == "0,3,4"

    rt = make_prism(
        tmp_path / "rt.prism",
        sheets={
            "s": {
                "uid": "s",
                "xDataSet": "x",
                "rowTitlesDataSet": "r",
                "dataSets": ["y"],
            }
        },
        sets={"x": {"title": "XData"}, "r": {"title": "R"}, "y": {"title": "Signal"}},
        tables={"s": "a,1,3,4\nb,2,5,6\n"},
        titles={"s": "RT"},
    )
    out = tmp_path / "o2"
    assert main(["export-tables", str(rt), "--output", str(out)]) == 0
    lines = _lines(next(out.glob("*.csv")))
    assert lines[0] == "RowTitles,XData,Signal|Rep_1,Signal|Rep_2"
    assert lines[1] == "a,1,3,4"


def _skipped(tmp_path):
    return make_prism(
        tmp_path / "skip.prism",
        sheets={"s1": {"uid": "../evil"}},
        sets={},
        tables={},
    )


def test_report_goes_to_stderr_and_strict_exits_3(tmp_path, capsys):
    p = _skipped(tmp_path)
    assert main(["list-tables", str(p)]) == 0
    out = capsys.readouterr()
    assert "sheet_bad_uid" in out.err and "sheet_bad_uid" not in out.out
    assert main(["list-tables", str(p), "--strict"]) == 3
    assert "malformed_document" in capsys.readouterr().err


def test_inferred_layout_is_one_stderr_line_and_clean_file_is_silent(
    tmp_path, capsys
):
    sheet = {"uid": "t", "xDataSet": "x", "dataSets": ["d"]}
    inferred = make_prism(
        tmp_path / "inf.prism",
        sheets={"s1": sheet, "s2": sheet},
        sets={"x": {}, "d": {"title": "A"}},
        tables={"t": "1,3,4\n"},
    )
    assert main(["info", str(inferred)]) == 0
    err = capsys.readouterr().err
    assert err.count("layout_inferred") == 1 and "2 sheet(s)" in err
    clean = make_prism(
        tmp_path / "clean.prism",
        sheets={"s1": sheet},
        sets={"x": {}, "d": {"title": "A", "replicates": [0, 1]}},
        tables={"t": "1,3,4\n"},
    )
    assert main(["info", str(clean)]) == 0
    assert "prism: warning" not in capsys.readouterr().err


def test_manifest_lists_inputs_counts_warnings_and_outputs(tmp_path, sample_prism):
    code = main(["export-long", str(sample_prism), "--output", str(tmp_path / "long.csv"),
                 "--manifest", str(tmp_path / "run.json")])
    manifest = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert code == 0 and manifest["command"] == "export-long"
    assert manifest["inputs"][0]["name"] == sample_prism.name and len(manifest["inputs"][0]["sha256"]) == 64
    assert manifest["inputs"][0]["size"] == sample_prism.stat().st_size
    assert manifest["outputs"] == ["long.csv"] and "counts" in manifest and "warnings" in manifest
    assert manifest["counts"] == [{"name": sample_prism.name, "tables": 1, "analyses": 0, "datasets": 1, "fits": 0}]
    assert str(tmp_path) not in (tmp_path / "run.json").read_text(encoding="utf-8")  # names only


def test_same_inputs_give_the_same_manifest(tmp_path, sample_prism):  # AT-12
    texts = []
    for folder in ("first", "second"):
        out = tmp_path / folder
        assert main(["export-tables", str(sample_prism), "--output", str(out),
                     "--manifest", str(out / "run.json")]) == 0
        texts.append([(f.name, f.read_bytes()) for f in sorted(out.iterdir())])
    assert texts[0] == texts[1]  # the manifest and the CSV data


def test_manifest_on_merge_and_plot_and_warnings(tmp_path, sample_prism):
    skipped = _skipped(tmp_path)
    assert main(["merge", str(sample_prism), str(skipped), "--export-long", str(tmp_path / "m.csv"),
                 "--export-analyses", str(tmp_path / "a"), "--manifest", str(tmp_path / "m.json")]) == 0
    manifest = json.loads((tmp_path / "m.json").read_text(encoding="utf-8"))
    assert [i["name"] for i in manifest["inputs"]] == ["sample.prism", "skip.prism"]
    assert manifest["outputs"] == ["analyses_summary.csv", "m.csv"]
    assert any(w["code"] == "sheet_bad_uid" for w in manifest["warnings"])
    assert main(["export-analyses", str(sample_prism), "--output", str(tmp_path / "b"),
                 "--manifest", str(tmp_path / "b.json")]) == 0
    assert json.loads((tmp_path / "b.json").read_text(encoding="utf-8"))["outputs"] == ["analyses_summary.csv"]
    assert main(["plot", str(sample_prism), "--output", str(tmp_path / "p.png"),
                 "--manifest", str(tmp_path / "p.json")]) == 0
    assert "p.png" in json.loads((tmp_path / "p.json").read_text(encoding="utf-8"))["outputs"]


@pytest.mark.parametrize("command", ["info", "list-tables", "list-analyses", "export-tables",
                                     "export-analyses", "export-long", "plot", "merge"])
def test_every_command_has_help(command, capsys):  # FR-032
    with pytest.raises(SystemExit) as stop:
        main([command, "--help"])
    assert stop.value.code == 0 and "usage: prism " + command in capsys.readouterr().out


def test_merge_keeps_same_titled_tables_and_fits_of_two_files(tmp_path):  # AT-04
    paths = []
    for folder, ic50 in (("a", 10.0), ("b", 20.0)):
        (tmp_path / folder).mkdir()
        fit = nlr_results("Sample A", "d1", bottom=1, top=101, slope=1.2, ic50=ic50, se=0.4, r2=0.97, rmse=2.2, aicc=-3.5)
        paths.append(make_prism(
            tmp_path / folder / "run.prism",
            sheets={"s": {"uid": "t", "xDataSet": "x", "dataSets": ["d1"]}},
            sets={"x": {"title": "X"}, "d1": {"title": "Sample A"}},
            tables={"t": "1,2\n2,3\n"},
            titles={"s": "Dose response"},
            analyses={"a1": {"parameters": nlr_parameters(), "results": fit,
                             "sheet": {"title": "Fit", "inputDataSets": [{"uid": "d1"}]}}},
        ))
    out = tmp_path / "out"
    assert main(["merge", *map(str, paths), "--export-long", str(out / "long.csv"), "--export-analyses", str(out)]) == 0
    with open(out / "long.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 4 and {r["table_source"] for r in rows} == {"run/Dose response", "run-2/Dose response"}
    summary = (out / "analyses_summary.csv").read_text(encoding="utf-8")
    assert "run/Fit" in summary and "run-2/Fit" in summary and "10.0" in summary and "20.0" in summary


def test_manifest_path_may_not_replace_an_export(tmp_path, sample_prism, capsys):
    out = tmp_path / "x.csv"
    assert main(["export-long", str(sample_prism), "--output", str(out), "--manifest", str(out)]) == 5
    assert "export_error" in capsys.readouterr().err
    assert out.read_text(encoding="utf-8").startswith("prism_source,")  # the export, not the manifest


def _inventory_prism(tmp_path):
    return make_prism(
        tmp_path / "inv.prism",
        sheets={"s": {"uid": "t", "xDataSet": "x", "dataSets": ["d1", "d2"]}},
        sets={"x": {"title": "X"}, "d1": {"title": "Drug A", "replicates": [0, 1]},
              "d2": {"title": "Drug B", "replicates": [0, 1]}},
        tables={"t": "1,2,3,4,5\n2,3,4,5,6\n"},
        titles={"s": "Dose response"},
        analyses={"a1": {"parameters": nlr_parameters(), "sheet": {"title": "Fit", "inputDataSets": [{"uid": "d1"}]},
                         "results": nlr_results("Drug A", "d1", bottom=1, top=101, slope=1.2, ic50=12.5)}},
    )


def test_inventory_counts_labels_and_stable_uids(tmp_path, capsys):  # AT-01
    from prism_extractor import PrismParser

    path = _inventory_prism(tmp_path)
    assert main(["info", str(path)]) == 0
    assert capsys.readouterr().out.splitlines()[:3] == ["tables: 1", "analyses: 1", "datasets: 3"]
    assert main(["list-tables", str(path)]) == 0
    assert capsys.readouterr().out.splitlines() == ["Dose response"]
    assert main(["list-analyses", str(path)]) == 0
    assert capsys.readouterr().out.splitlines() == ["Fit"]
    first, second = (PrismParser(str(path)).parse() for _ in range(2))
    for doc in (first, second):  # the archive's own ids, the same on every parse
        table, analysis = doc.tables["Dose response"], doc.analyses["Fit"]
        assert table.sheet_id == "s" and table.column_map == {"Drug A": "d1", "Drug B": "d2"}
        assert table.column_uids == ["d1", "d1", "d2", "d2"]
        assert analysis.analysis_id == "a1" and analysis.results.fits["Drug A"].col_uid == "d1"


def test_wide_and_long_exports_hold_every_source_observation(tmp_path):  # FR-033
    path = _inventory_prism(tmp_path)
    source = {(1, "Drug A", "Rep_1", 2), (1, "Drug A", "Rep_2", 3), (1, "Drug B", "Rep_1", 4), (1, "Drug B", "Rep_2", 5),
              (2, "Drug A", "Rep_1", 3), (2, "Drug A", "Rep_2", 4), (2, "Drug B", "Rep_1", 5), (2, "Drug B", "Rep_2", 6)}
    assert main(["export-tables", str(path), "--output", str(tmp_path / "wide")]) == 0
    assert _lines(tmp_path / "wide" / "Dose response.csv") == [
        "XData,Drug A|Rep_1,Drug A|Rep_2,Drug B|Rep_1,Drug B|Rep_2", "1,2,3,4,5", "2,3,4,5,6"]
    assert main(["export-tables", str(path), "--format", "long", "--output", str(tmp_path / "long")]) == 0
    assert main(["export-long", str(path), "--output", str(tmp_path / "all.csv")]) == 0
    for file in (tmp_path / "long" / "Dose response.csv", tmp_path / "all.csv"):
        with open(file, newline="") as f:
            rows = list(csv.DictReader(f))
        assert {(int(r["x"]), r["Dataset"], r["Replicate"], int(r["y"])) for r in rows} == source
        assert len(rows) == len(source)
        assert all(r["sheet_id"] == "s" and r["col_uid"] == {"Drug A": "d1", "Drug B": "d2"}[r["Dataset"]] for r in rows)
    with open(tmp_path / "all.csv", newline="") as f:
        assert {(r["prism_source"], r["table_source"]) for r in csv.DictReader(f)} == {("inv.prism", "Dose response")}


@pytest.mark.parametrize("command", ["info", "list-tables", "list-analyses", "export-tables",
                                     "export-analyses", "export-long", "plot", "merge"])
def test_every_command_refuses_bad_and_missing_input(command, tmp_path, capsys):  # FR-032
    bad = tmp_path / "bad.prism"
    bad.write_text("not a zip")
    extra = ["--output", str(tmp_path / "out")] if command.startswith("export") else []
    assert main([command, str(bad), *extra]) == 3
    err = capsys.readouterr().err
    assert "invalid_archive" in err and "Traceback" not in err
    assert main([command, str(tmp_path / "missing.prism"), *extra]) == 2
    assert "file_not_found" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_traversal_archive_exits_nonzero_and_writes_nothing(tmp_path, monkeypatch, capsys):  # AT-10, FR-002
    import tempfile

    from prism_extractor.extractors import base

    created = []
    real = tempfile.mkdtemp
    monkeypatch.setattr(base.tempfile, "mkdtemp", lambda *a, **k: created.append(real(*a, **k)) or created[-1])
    root = tmp_path / "in" / "deep"
    root.mkdir(parents=True)
    path = make_prism(root / "evil.prism", sheets={"s": {"uid": "t", "dataSets": ["A"]}}, sets={"A": {"title": "A"}},
                      tables={"t": "1\n"}, extra_members=[("../../outside.txt", "x")])
    before = {p for p in tmp_path.rglob("*")}
    assert main(["export-tables", str(path), "--output", str(tmp_path / "out")]) == 3
    err = capsys.readouterr().err
    assert "invalid_archive" in err and "unsafe" in err.lower()
    assert {p for p in tmp_path.rglob("*")} == before  # nothing written beside or above the archive
    assert not (Path(tempfile.gettempdir()) / "outside.txt").exists()
    assert not any(Path(d).exists() for d in created)
