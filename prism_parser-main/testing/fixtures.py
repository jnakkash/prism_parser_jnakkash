"""Synthetic .prism archive builders shared by the reliability tests."""

import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo


def make_prism(
    path: Path,
    *,
    sheets: dict[str, dict],
    sets: dict[str, dict],
    tables: dict[str, str],
    titles: dict[str, str] | None = None,
    analyses: dict[str, dict] | None = None,
    extra_members: list[tuple[str | ZipInfo, str]] | None = None,
) -> Path:
    """Write a minimal archive: sheets map id -> the `table` dict of sheet.json."""
    titles = titles or {}
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "document.json",
            json.dumps(
                {
                    "creator": "Synthetic fixture",
                    "sheets": {"data": list(sheets)},
                    "sheetAttributesMap": {
                        sid: {"title": titles.get(sid, sid)} for sid in sheets
                    },
                }
            ),
        )
        for sid, table in sheets.items():
            archive.writestr(
                f"data/sheets/{sid}/sheet.json", json.dumps({"table": table})
            )
        for uid, body in sets.items():
            archive.writestr(f"data/sets/{uid}.json", json.dumps(body))
        for uid, csv in tables.items():
            archive.writestr(f"data/tables/{uid}/data.csv", csv)
        for aid, parts in (analyses or {}).items():
            archive.writestr(
                f"analyses/{aid}/parameters.json", json.dumps(parts["parameters"])
            )
            archive.writestr(f"analyses/{aid}/sheet.json", json.dumps(parts["sheet"]))
            if parts.get("results") is not None:
                archive.writestr(
                    f"analyses/{aid}/results.json", json.dumps(parts["results"])
                )
        for name, content in extra_members or []:
            archive.writestr(name, content)
    return path


def nlr_parameters(
    name: str = "[Inhibitor] vs. response -- Variable slope",
    definition: str = "Y=Bottom + (Top-Bottom)/(1+(IC50/X)^HillSlope)",
) -> dict:
    """parameters.json body for a nonlinear regression analysis."""
    return {
        "analysisClass": "NONLINEAR_REGRESSION",
        "content": {
            "model": {"equation": {"name": name, "definition": definition}},
            "modelComparison": {"type": "NO_COMPARISON"},
        },
    }


def nlr_results(
    col_title: str,
    col_uid: str,
    *,
    bottom: float,
    top: float,
    slope: float,
    ic50: float,
    se: float | None = 0.5,
    r2: float = 0.99,
    rmse: float = 1.5,
    aicc: float = -10.0,
) -> dict:
    """results.json body with one model, in the shape results.py reads."""

    def param(estimate: float) -> dict:
        value = {
            "estimate": estimate,
            "se": "undefined" if se is None else se,
            "ci": {"level": 95.0, "lower": 0.0, "upper": 1.0},
        }
        return {"rep0": {"value": value}}

    model = {
        "id": {"col": {"title": col_title, "uid": col_uid}},
        "value": {
            "status": "OK",
            "equation": {"rep0": {"value": f"Y={bottom}+({top}-{bottom})/(1+...)"}},
            "parameters": {
                "Bottom": param(bottom),
                "Top": param(top),
                "HillSlope": param(slope),
                "IC50": param(ic50),
            },
            "goodnessOfFit": {
                "df": 5,
                "r2": {"rep0": {"value": r2}},
                "adjR2": r2 - 0.01,
                "rmse": rmse,
                "aicc": aicc,
                "ss": {"rep0": {"value": 12.0}},
                "syx": 1.7,
            },
        },
    }
    return {"content": {"status": {"error": "OK"}, "models": {"m0": model}}}
