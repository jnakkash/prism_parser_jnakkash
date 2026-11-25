import json
from zipfile import ZipFile

from prism_extractor import PrismParser


def test_analysis_reads_result_sheet_csv_and_keeps_it_out_of_inputs(tmp_path, caplog):
    archive_path = tmp_path / "analysis.prism"
    with ZipFile(archive_path, "w") as archive:
        archive.writestr("document.json", "{}")
        archive.writestr("analyses/fit/parameters.json", "{}")
        archive.writestr(
            "analyses/fit/result_sheets/view-id.json",
            json.dumps({"name": "Predicted values", "dataSheet": "owned-sheet"}),
        )
        archive.writestr(
            "analyses/fit/result_sheets/missing-view.json",
            json.dumps({"dataSheet": "missing-sheet"}),
        )
        archive.writestr(
            "data/sheets/owned-sheet/sheet.json",
            json.dumps(
                {
                    "table": {
                        "uid": "result-table",
                        "xDataSet": "dose",
                        "dataSets": ["prediction"],
                    }
                }
            ),
        )
        archive.writestr("data/sets/prediction.json", '{"title":"Prediction"}')
        archive.writestr("data/tables/result-table/data.csv", "1,3\n2,5\n3,7\n")

    document = PrismParser(str(archive_path)).parse()

    assert not document.tables
    result_tables = document.analyses["fit"].result_tables
    assert list(result_tables) == ["Predicted values"]
    result = result_tables["Predicted values"]
    assert result.data.index.tolist() == [1, 2, 3]
    assert result.data["Prediction"].tolist() == [3, 5, 7]
    assert result.prism_source == "analysis.prism"
    assert "No table data found for result sheet missing-view" in caplog.text
