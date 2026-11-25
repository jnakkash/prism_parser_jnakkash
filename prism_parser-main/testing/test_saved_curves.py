import json
import math
from dataclasses import replace
from zipfile import ZipFile

import pandas as pd
import pytest

from prism_extractor import PrismDoc, PrismParser
from prism_extractor.models.results import DatasetFit, ParameterResult


LINEAR_IC50 = "[Inhibitor] vs. response -- Variable slope"
LOG_IC50 = "log(inhibitor) vs. response -- Variable slope"
LINEAR_EC50 = "[Agonist] vs. response -- Variable slope"
LOG_EC50 = "log(agonist) vs. response -- Variable slope"
LINEAR_DEFINITION = "Y=Bottom + (Top-Bottom)/(1+(IC50/X)^HillSlope)"
LOG_DEFINITION = "Y=Bottom + (Top-Bottom)/(1+10^((LogIC50-X)*HillSlope))"
DEFINITIONS = {
    LINEAR_IC50: LINEAR_DEFINITION,
    LOG_IC50: LOG_DEFINITION,
    LINEAR_EC50: "Y=Bottom + (X^HillSlope)*(Top-Bottom)/(X^HillSlope + EC50^HillSlope)",
    LOG_EC50: "Y=Bottom+(Top-Bottom)/(1+10^((LogEC50-X)*HillSlope))",
}


def _fit(equation, midpoint="IC50", slope=-1.0):
    return DatasetFit(
        equation=equation,
        parameters={
            name: ParameterResult(estimates=[value])
            for name, value in {
                "Bottom": 0,
                "Top": 100,
                "HillSlope": slope,
                midpoint: 1 if midpoint.startswith("log") else 10,
            }.items()
        },
    )


@pytest.mark.parametrize(
    "equation, midpoint, slope, low_response",
    [
        (LINEAR_IC50, "IC50", -1, 1000 / 11),
        (LOG_IC50, "logIC50", -1, 1000 / 11),
        (LINEAR_EC50, "EC50", 1, 100 / 11),
        (LOG_EC50, "logEC50", 1, 100 / 11),
    ],
)
def test_saved_hill_midpoint_and_round_trip(equation, midpoint, slope, low_response):
    from prism_extractor.curves import predict_from_x, predict_from_y, predict_from_ecx

    fit = _fit(equation, midpoint, slope)
    assert predict_from_x(fit, 10) == pytest.approx((10, 50, 50))
    assert predict_from_y(fit, 50) == pytest.approx((10, 50, 50))
    assert predict_from_x(fit, 1) == pytest.approx((1, low_response, low_response))
    assert predict_from_y(fit, low_response) == pytest.approx((1, low_response, low_response))
    assert predict_from_ecx(fit, low_response) == pytest.approx((1, low_response, low_response))


@pytest.mark.parametrize(
    "method,value,error",
    [
        ("predict_from_x", 0, "positive"),
        ("predict_from_x", -1, "positive"),
        ("predict_from_x", float("inf"), "finite"),
        ("predict_from_y", 0, "strictly between"),
        ("predict_from_y", 100, "strictly between"),
        ("predict_from_y", float("nan"), "finite"),
        ("predict_from_ecx", 0, "strictly between"),
        ("predict_from_ecx", 100, "strictly between"),
        ("predict_from_ecx", float("nan"), "finite"),
    ],
)
def test_saved_hill_rejects_invalid_targets(method, value, error):
    from prism_extractor import curves

    with pytest.raises(ValueError, match=error):
        getattr(curves, method)(_fit(LINEAR_IC50), value)


def test_scientific_predictions_require_supported_equation_and_parameters():
    from prism_extractor.curves import predict_from_x, sample_saved_curve

    unsupported = _fit("log(inhibitor) vs. response -- Variable slope (five parameters)")
    for predict in (lambda fit: predict_from_x(fit, 10), sample_saved_curve):
        with pytest.raises(ValueError, match="Unsupported.*equation"):
            predict(unsupported)
        with pytest.raises(ValueError, match="nonzero"):
            predict(_fit(LINEAR_IC50, slope=0))
        with pytest.raises(ValueError, match="IC50"):
            predict(_fit(LINEAR_IC50, midpoint="EC50"))
        mismatched = _fit(LINEAR_IC50).model_copy(update={
            "model_name": LINEAR_IC50,
            "model_definition": "Y=2*Bottom + (Top-Bottom)/(1+(IC50/X)^HillSlope)",
        })
        with pytest.raises(ValueError, match="Unsupported.*equation"):
            predict(mismatched)


@pytest.mark.parametrize("equation,midpoint", [(LINEAR_IC50, "IC50"), (LOG_IC50, "logIC50")])
def test_saved_curve_samples_match_scalar_predictions(equation, midpoint):
    from prism_extractor.curves import predict_from_x, sample_saved_curve

    fit = _fit(equation, midpoint)
    points = sample_saved_curve(fit, x_range=(1, 100), n_points=3)
    assert points["x"].tolist() == pytest.approx([1, 10, 100])
    assert points["y"].tolist() == pytest.approx([predict_from_x(fit, x).y for x in points["x"]])


def _write_fit(archive, analysis_id, title, table_id, equation, midpoint, csv, *, extra_dataset=False):
    col_uid = f"{table_id}-y"
    slope = 1 if equation in (LINEAR_EC50, LOG_EC50) else -1
    fit = _fit(equation, midpoint, slope)
    formula = DEFINITIONS[equation]
    model_name = f"{equation} (four parameters) "
    dataset_ids = [col_uid, "other-y"] if extra_dataset else [col_uid]
    records = {
        f"data/sheets/{table_id}/sheet.json": {
            "table": {"uid": table_id, "xDataSet": f"{table_id}-x", "dataSets": dataset_ids}
        },
        f"data/sets/{col_uid}.json": {"title": "Drug A"},
        f"analyses/{analysis_id}/parameters.json": {
            "analysisClass": "NONLINEAR_REGRESSION",
            "content": {
                "model": {"equation": {"name": model_name, "definition": formula + "\r\n"}},
                "modelComparison": {"type": "NO_COMPARISON"},
            },
        },
        f"analyses/{analysis_id}/sheet.json": {"inputDataSets": [{"uid": col_uid}], "title": title},
        f"analyses/{analysis_id}/results.json": {
            "content": {
                "models": {
                    "fit": {
                        "id": {"col": {"title": "Drug A", "uid": col_uid}},
                        "value": {
                            "equation": {"rep": {"value": "Rendered saved equation"}},
                            "status": "COMPLETED",
                            "parameters": {
                                name: {"rep": {"value": {"estimate": result.estimates[0]}}}
                                for name, result in fit.parameters.items()
                            },
                        },
                    }
                }
            },
        },
    }
    if extra_dataset:
        records["data/sets/other-y.json"] = {"title": "Drug B"}
    for name, record in records.items():
        archive.writestr(name, json.dumps(record))
    archive.writestr(f"data/tables/{table_id}/data.csv", csv)


@pytest.fixture
def saved_curves_document(tmp_path):
    path = tmp_path / "Saved curves.prism"
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", json.dumps({
            "sheets": {"data": ["linear", "log"]},
            "sheetAttributesMap": {"linear": {"title": "Linear X"}, "log": {"title": "Log X"}},
        }))
        _write_fit(archive, "fit-linear", "Curve", "linear", LINEAR_IC50, "IC50", "1,91\n10,50\n100,\n")
        _write_fit(archive, "fit-log", "Curve", "log", LOG_IC50, "logIC50", "-2,99\n1,50\n")
    return PrismParser(str(path)).parse()


def test_lookup_requires_unambiguous_fit_and_preserves_provenance(saved_curves_document):
    from prism_extractor.curves import curve_lookup

    doc = saved_curves_document
    with pytest.raises(ValueError, match="ambiguous"):
        curve_lookup(doc, "Drug A", x=10)
    result = curve_lookup(doc, "Drug A", analysis="fit-linear", x=[1, 100], y=50, ecx=[50])
    assert result["source_file"].tolist() == ["Saved curves.prism"] * 4
    assert result["analysis_id"].tolist() == ["fit-linear"] * 4
    assert result["input_table"].tolist() == ["Linear X"] * 4
    assert result["input_table_id"].tolist() == ["linear"] * 4
    assert result["col_uid"].tolist() == ["linear-y"] * 4
    assert result["fit_uid"].tolist() == ["fit"] * 4
    assert result["model"].tolist() == [f"{LINEAR_IC50} (four parameters)"] * 4
    assert result["unit_status"].tolist() == ["unknown"] * 4
    assert result["lookup"].tolist() == ["given_x", "given_x", "given_y", "given_ecx"]
    assert result["requested_ecx"].iloc[-1] == 50
    assert result["inferred_x"].tolist() == pytest.approx([1, 100, 10, 10])
    assert result["extrapolated"].tolist() == [False, True, False, False]


def test_lookup_compares_log_fits_to_the_saved_input_axis(saved_curves_document):
    from prism_extractor.curves import curve_lookup

    doc = PrismDoc.concat([saved_curves_document], labels=["project"])
    result = curve_lookup(doc, "log-y", analysis="fit-log", x=[0.001, 0.01, 5, 11])
    assert result["x_transform"].tolist() == ["log10"] * 4
    assert result["input_table"].tolist() == ["project/Log X"] * 4
    assert result["extrapolated"].tolist() == [True, False, False, True]

    analysis = next(model for model in doc.analyses.values() if model.analysis_id == "fit-log")
    result = curve_lookup(analysis, "Drug A", x=5)
    assert pd.isna(result["extrapolated"].iloc[0])


@pytest.mark.parametrize("analysis, xs", [("fit-linear", [1, 5, 10, 100, 0.5]), ("fit-log", [0.001, 0.01, 5, 11])])
def test_public_range_helper_matches_curve_lookup(saved_curves_document, analysis, xs):
    from prism_extractor.curves import _input_table, _select_fit, curve_lookup, is_extrapolated, observed_range

    doc = saved_curves_document
    key, model, _, fit = _select_fit(doc, "Drug A", analysis)
    _, table = _input_table(doc, key, model, fit)
    bounds = observed_range(table, fit)
    assert bounds is not None
    looked_up = curve_lookup(doc, "Drug A", analysis=analysis, x=xs)
    assert [is_extrapolated(fit, x, bounds) for x in xs] == looked_up["extrapolated"].tolist()
    assert is_extrapolated(fit, 1.0, None) is None
    assert observed_range(None, fit) is None


def test_lookup_does_not_use_guessed_replicate_assignment_for_bounds(tmp_path):
    from prism_extractor.curves import curve_lookup

    path = tmp_path / "Mixed replicates.prism"
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", json.dumps({"sheets": {"data": ["dose"]}}))
        _write_fit(
            archive, "fit", "Fit", "dose", LINEAR_IC50, "IC50", "1,82,90,91\n10,,45,46\n",
            extra_dataset=True,
        )

    result = curve_lookup(PrismParser(str(path)).parse(), "Drug A", x=10).iloc[0]
    assert result.input_table_id == "dose"
    assert pd.isna(result.extrapolated)


@pytest.mark.parametrize("labels", [["First", "Second"], None, ["Batch/First", "Batch"]])
def test_lookup_keeps_same_named_merged_documents_independent(saved_curves_document, labels):
    from prism_extractor.curves import curve_lookup

    doc = saved_curves_document
    fit = next(model for model in doc.analyses.values() if model.analysis_id == "fit-linear")
    first = replace(doc, analyses={"Left/Fit": fit}, tables={})
    second = replace(
        doc, analyses={"Right/Fit": fit}, tables={"Dose": doc.tables["Linear X"]},
    )
    merged = PrismDoc.concat([first, second], labels=labels)
    # Preserve the exact origin even when the merged document is itself merged again.
    merged = PrismDoc.concat([merged], labels=["Run"])
    selected = f"Run/{labels[0]}/Left/Fit" if labels else "Run/Left/Fit"
    result = curve_lookup(merged, "Drug A", analysis=selected, x=10).iloc[0]
    assert result.source_file == "Saved curves.prism"
    assert pd.isna(result.input_table)
    assert pd.isna(result.input_table_id)
    assert pd.isna(result.extrapolated)

    selected = f"Run/{labels[1]}/Right/Fit" if labels else "Run/Right/Fit"
    result = curve_lookup(merged, "Drug A", analysis=selected, x=10).iloc[0]
    assert result.input_table == (f"Run/{labels[1]}/Dose" if labels else "Run/Dose")
    assert result.input_table_id == "linear"
    assert not result.extrapolated


def test_lookup_rounds_log_scale_inverse_at_zero_boundary(tmp_path):
    from prism_extractor.curves import curve_lookup

    path = tmp_path / "Log boundary.prism"
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", json.dumps({"sheets": {"data": ["log"]}}))
        _write_fit(archive, "fit", "Fit", "log", LOG_IC50, "logIC50", "0,91\n1,50\n")

    y = math.nextafter(1000 / 11, 100)
    result = curve_lookup(PrismParser(str(path)).parse(), "Drug A", y=y).iloc[0]
    assert result.inferred_x == pytest.approx(1)
    assert result.inferred_x < 1
    assert not result.extrapolated


@pytest.mark.parametrize(
    "equation, midpoint, csv",
    [(LINEAR_EC50, "EC50", "1,9\n10,50\n"), (LOG_EC50, "logEC50", "0,9\n1,50\n")],
)
def test_lookup_accepts_saved_symbolic_stimulation_equations(tmp_path, equation, midpoint, csv):
    from prism_extractor.curves import curve_lookup

    path = tmp_path / "Stimulation.prism"
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", json.dumps({"sheets": {"data": ["dose"]}}))
        _write_fit(archive, "fit", "Fit", "dose", equation, midpoint, csv)

    result = curve_lookup(PrismParser(str(path)).parse(), "Drug A", x=1).iloc[0]
    assert result.inferred_y == pytest.approx(100 / 11)
    assert not result.extrapolated


def test_curve_lookup_tolerates_label_spacing_and_lists_names():
    # Real Prism labels such as "CTLA4 " carry trailing spaces; users type "ctla4".
    from prism_extractor import curve_lookup
    from prism_extractor.models.containers import AnalysisModel
    from prism_extractor.models.results import NonlinearRegressionResults

    fit = _fit(LINEAR_IC50, "IC50", -1)
    model = AnalysisModel(analysis_id="a", results=NonlinearRegressionResults.model_construct(fits={"CTLA4 ": fit}))
    assert not curve_lookup(model, "ctla4", x=[10]).empty
    with pytest.raises(KeyError, match="Fitted datasets: 'CTLA4 '"):
        curve_lookup(model, "HER2", x=[10])


@pytest.mark.parametrize("name, value, message", [
    ("Bottom", float("nan"), "finite"),
    ("Top", float("inf"), "finite"),
    ("Top", -5, "Top > Bottom"),  # Top below Bottom: no valid response range
    ("IC50", 0, "positive IC50"),
])
def test_nonfinite_or_out_of_range_parameters_are_refused(name, value, message):  # FR-014
    from prism_extractor.curves import predict_from_x, sample_saved_curve

    fit = _fit(LINEAR_IC50)
    fit.parameters[name] = ParameterResult(estimates=[value])
    for predict in (lambda f: predict_from_x(f, 10), sample_saved_curve):
        with pytest.raises(ValueError, match=message):
            predict(fit)
