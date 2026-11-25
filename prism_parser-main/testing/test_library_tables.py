import json
from pathlib import Path
from weakref import ref
from zipfile import ZipFile

import pandas as pd
import pytest

from prism_extractor import PrismParser

from test_hardening import bot


def _inventory_archive(path, second_dataset="signal"):
    with ZipFile(path, "w") as archive:
        def write_json(name, value):
            archive.writestr(name, json.dumps(value))

        write_json("document.json", {
            "sheets": {"data": ["first", "second"]},
            "sheetAttributesMap": {
                "first": {"title": "First"},
                "second": {"title": "Second"},
            },
        })
        for sheet_id, dataset_id in (("first", "signal"), ("second", second_dataset)):
            write_json(f"data/sheets/{sheet_id}/sheet.json", {
                "table": {"uid": sheet_id, "xDataSet": "dose", "dataSets": [dataset_id]},
            })
            archive.writestr(f"data/tables/{sheet_id}/data.csv", "1,3\n2,5\n")
        for dataset_id in dict.fromkeys(("signal", second_dataset)):
            write_json(f"data/sets/{dataset_id}.json", {"title": "Signal"})

        write_json("analyses/generic/parameters.json", {"analysisClass": "ANOVA"})
        write_json("analyses/generic/results.json", {})
        for view, label in (
            ("a", "Saved results (c)"),
            ("b", "Saved results"),
            ("c", "Saved results"),
        ):
            write_json(f"analyses/generic/result_sheets/{view}.json", {
                "name": label, "dataSheet": "first",
            })
        write_json("analyses/generic/result_sheets/First.json", {})

        write_json(
            "analyses/fit/parameters.json", {"analysisClass": "NONLINEAR_REGRESSION"},
        )
        write_json("analyses/fit/sheet.json", {"inputDataSets": [{"uid": "missing"}]})
        write_json("analyses/fit/results.json", {"content": {"models": {
            "model": {"id": {"col": {"title": "Orphan fit"}}, "value": {}},
        }}})
        write_json(
            "analyses/empty/parameters.json", {"analysisClass": "NONLINEAR_REGRESSION"},
        )
        write_json("analyses/empty/results.json", {"content": {"models": {}}})


def test_inventory_partial_success_and_unique_datasets(bot, sample_prism, monkeypatch):
    first = bot.PRISM_FILES_DIR / "First Project.prism"
    second = bot.PRISM_FILES_DIR / "Second Project.prism"
    bad = bot.PRISM_FILES_DIR / "broken.prism"
    _inventory_archive(first)
    second.write_bytes(sample_prism.read_bytes())
    bad.write_bytes(b"not a Prism archive")
    parse = PrismParser.parse
    calls = []

    def observe_parse(parser):
        calls.append(parser.prism_file.name)
        return parse(parser)

    monkeypatch.setattr(PrismParser, "parse", observe_parse)
    preview = bot.inventory_files([first.name, bad.name, second.name, first.name])

    assert calls == [first.name, bad.name, second.name]
    assert preview.index(first.name) < preview.index(bad.name) < preview.index(second.name)
    assert "Error" in preview
    assert "2 tables, 3 analyses, 1 dataset, 1 saved fit" in preview
    assert "No input tables linked" in preview
    assert "Unresolved input" in preview
    assert "No result model registered" in preview
    assert "Orphan fit" in preview


def test_inventory_caps_unique_selections(bot, sample_prism):
    names = [f"Selection {i}.prism" for i in range(11)]
    for name in names:
        (bot.PRISM_FILES_DIR / name).write_bytes(sample_prism.read_bytes())

    preview = bot.inventory_files([names[0], *names])

    assert all(name in preview for name in names[:10])
    assert names[10] not in preview
    assert "10" in preview


def test_inventory_uses_only_the_current_owners_uploads(bot, sample_prism):
    owner = bot.TurnFiles("owner")
    owner.uploads.mkdir(parents=True)
    (owner.uploads / sample_prism.name).write_bytes(sample_prism.read_bytes())
    for turn, expected in ((owner, "1 table"), (bot.TurnFiles("other"), "Error")):
        token = bot.turn_files.set(turn)
        try:
            assert expected in bot.inventory_files([sample_prism.name])
        finally:
            bot.turn_files.reset(token)


def test_table_and_file_summaries_preserve_names_and_unique_ids(tmp_path):
    from prism_extractor.tables import summarize_files

    path = tmp_path / "Fixture.prism"
    _inventory_archive(path)
    doc = PrismParser(str(path)).parse()

    tables = doc.summarize_tables()
    assert tables["table"].tolist() == ["First", "Second"]
    assert tables["datasets"].tolist() == [["Signal"], ["Signal"]]
    assert tables["replicates"].tolist() == [[], []]
    files = summarize_files({"Exact display name.prism": doc})
    assert files.to_dict("records") == [{
        "source_file": "Exact display name.prism",
        "tables": 2,
        "analyses": 3,
        "datasets": 1,
        "saved_fits": 1,
    }]
    assert summarize_files({}).columns.tolist() == files.columns.tolist()


def test_file_summary_distinguishes_dataset_ids_with_identical_labels(tmp_path, sample_prism):
    from prism_extractor.tables import summarize_files

    path = tmp_path / "Same labels.prism"
    _inventory_archive(path, second_dataset="other_signal")
    docs = {file.name: PrismParser(str(file)).parse() for file in (path, sample_prism)}

    assert summarize_files(docs)["datasets"].tolist() == [2, 1]
    assert docs[sample_prism.name].summarize_tables()["replicates"].tolist() == [["Rep_1", "Rep_2"]]


def test_result_view_metadata_is_scoped_and_collisions_preserve_each_view(tmp_path):
    path = tmp_path / "Fixture.prism"
    _inventory_archive(path)
    doc = PrismParser(str(path)).parse()

    generic = doc.analyses["generic"]
    assert generic.summary_df().empty
    assert doc.analyses["empty"].summary_df().empty
    assert len(generic.result_tables) == 4
    assert {table.metadata["result_view_id"] for table in generic.result_tables.values()} == {
        "a", "b", "c", "First",
    }
    saved = generic.result_tables["Saved results"]
    assert saved.metadata["result_view_name"] == "Saved results"
    assert saved.sheet_id == "first"
    assert saved.data.index.tolist() == [1, 2]
    assert saved.data["Signal"].tolist() == [3, 5]
    assert generic.result_tables["First"].sheet_id == "first"
    assert "result_view_name" not in doc.tables["First"].metadata


def _saved_fit(name, uid):
    return {"id": {"col": {"title": name, "uid": uid}}, "value": {}}


def test_inventory_checks_declared_dataset_ids_not_other_columns_or_result_sheets(bot):
    path = bot.PRISM_FILES_DIR / "Fit scope.prism"
    with ZipFile(path, "w") as archive:
        records = {
            "document.json": {
                "sheets": {"data": ["source"]},
                "sheetAttributesMap": {"source": {"title": "alias"}},
            },
            "data/sheets/source/sheet.json": {"table": {"uid": "source", "dataSets": ["a", "b"]}},
            "data/sheets/result/sheet.json": {"table": {"uid": "result", "dataSets": ["alias", "a"]}},
            "analyses/fit/parameters.json": {"analysisClass": "NONLINEAR_REGRESSION"},
            "analyses/fit/sheet.json": {"inputDataSets": [{"uid": "a"}, {"uid": "alias"}]},
            "analyses/fit/result_sheets/saved.json": {"dataSheet": "result"},
            "analyses/fit/results.json": {"content": {"models": {
                "1": _saved_fit("Linked", "a"),
                "2": _saved_fit("Other column", "b"),
                "3": _saved_fit("Result only", "alias"),
            }}},
        }
        for name, value in records.items():
            archive.writestr(name, json.dumps(value))
        archive.writestr("data/tables/source/data.csv", "1,2\n")
        archive.writestr("data/tables/result/data.csv", "1,2\n")

    reply = bot.inventory_files([path.name])
    assert "Unresolved input: alias" in reply
    assert "Fit Other column has no linked dataset ID" in reply
    assert "Fit Result only has no linked dataset ID" in reply
    assert "Fit Linked" not in reply

    document = PrismParser(str(path)).parse()
    analysis = document.analyses["fit"]
    assert analysis.input_dataset_ids == ["a", "alias"]
    analysis.input_dataset_ids = None
    analysis.input_tables = ["source"]
    warnings = list(bot._inventory_warnings(document))
    assert warnings == ["fit: Fit Result only has no linked dataset ID."]


def test_saved_fits_keep_distinct_uids_with_the_same_title():
    from prism_extractor import AnalysisModel, PrismDoc, summarize_files
    from prism_extractor.models import DocumentMeta
    from prism_extractor.models.results import NonlinearRegressionResults

    models = {
        "one": _saved_fit("Signal", "a"),
        "two": _saved_fit("Signal", "b"),
        "three": _saved_fit("Signal (a)", "c"),
    }
    results = NonlinearRegressionResults.model_validate({"content": {"models": models}})

    assert [(fit.col_uid, fit.dataset_name) for fit in results.fits.values()] == [
        ("a", "Signal"), ("b", "Signal"), ("c", "Signal (a)"),
    ]
    assert results.fits["Signal (a)"].col_uid == "c"
    analysis = AnalysisModel("fit", results=results)
    document = PrismDoc(DocumentMeta(), analyses={"fit": analysis})
    assert summarize_files({"Fit.prism": document})["saved_fits"].tolist() == [3]


def test_inventory_releases_each_parsed_document_before_the_next(bot, monkeypatch):
    from prism_extractor.models import DocumentMeta, PrismDoc

    previous_document = None

    def parse_file(_path):
        nonlocal previous_document
        assert previous_document is None or previous_document() is None
        document = PrismDoc(DocumentMeta())
        previous_document = ref(document)
        return None, document, {}

    monkeypatch.setattr(bot, "_prism_path", Path)
    monkeypatch.setattr(bot, "_parse_file", parse_file)

    reply = bot.inventory_files(["First.prism", "Second.prism"])
    assert "Error" not in reply
    assert "Second.prism**: 0 tables" in reply


@pytest.mark.parametrize("backend", ["seaborn"])
@pytest.mark.parametrize("linked, raw_uid, duplicate_columns", [
    (False, "a", False),
    (True, "a", False),
    (True, None, False),
    (True, "a", True),
])
def test_fitted_plot_matches_same_title_fits_by_raw_dataset_id(backend, linked, raw_uid, duplicate_columns):
    from prism_extractor import AnalysisModel, PrismDoc, PrismPlotter, TableModel
    from prism_extractor.models import DocumentMeta
    from prism_extractor.models.results import NonlinearRegressionResults
    from test_saved_curves import LINEAR_DEFINITION, LINEAR_IC50

    models = {"one": _saved_fit("Signal", "a"), "two": _saved_fit("Signal", "b")}
    for model, bottom in zip(models.values(), [0, 100]):
        model["value"]["parameters"] = {
            name: {"r1": {"value": {"estimate": estimate}}}
            for name, estimate in {"Bottom": bottom, "Top": bottom + 10, "HillSlope": 1, "IC50": 1}.items()
        }
    results = NonlinearRegressionResults.model_validate({"content": {"models": models}})
    for saved in results.fits.values():
        saved.model_name, saved.model_definition = LINEAR_IC50, LINEAR_DEFINITION
    fit = AnalysisModel(
        "fit",
        input_tables=["Measurements"] if linked else [],
        results=results,
    )
    raw = pd.DataFrame({"Signal": [1, 2]}, index=pd.Index([1, 2], name="XData"))
    if duplicate_columns:
        raw = pd.concat([raw, raw], axis=1)
    table = TableModel("source", raw, column_map={"Signal": raw_uid} if raw_uid else {})
    document = PrismDoc(DocumentMeta(), tables={"Measurements": table}, analyses={"fit": fit})

    import matplotlib.pyplot as plt

    plotter = PrismPlotter(backend=backend, figure_mode="single")
    figure = plotter.plot_fitted(document)
    if raw_uid is None or not linked:
        # Reviewed path never guesses a table or dataset by label.
        assert figure is None
        reasons = set(plotter.prepare_fitted(document).audit.fit_reason)
        assert reasons == {"No unique linked input table and dataset"}
        return
    try:
        assert figure is not None
        points = [len(c.get_offsets()) for c in figure.axes[0].collections]
        curves = [line.get_ydata() for line in figure.axes[0].lines]
    finally:
        plt.close(figure)
    # Only fit "a" (Bottom 0) links by dataset UID; fit "b" (Bottom 100) never draws.
    assert len(curves) == 1
    assert max(curves[0]) < 10
    # Repeated label: column_map maps "Signal" to UID "a" only, so both copies keep
    # UID "a" and all 4 points plot with the curve (pinned current reviewed behavior).
    assert points == [4 if duplicate_columns else 2]
