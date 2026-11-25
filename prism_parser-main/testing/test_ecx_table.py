"""Batch IC/EC table: one row per saved fit and level, with extrapolation flags and reasons."""

import math

import pandas as pd
import pytest

from fixtures import make_prism, nlr_parameters, nlr_results
from prism_extractor import PrismParser
from skills.prism_data_table import data_table as dt
from test_fit_parameters import BISPECIFIC, SE, files  # noqa: F401
from test_agent_output_claims import ai_agent  # noqa: F401
from test_hardening import bot  # noqa: F401
from test_prism_skills import _docs, _prism

LEVELS = [10, 20, 30, 90]
FIRST = {"filename": "20261015 CPI Assay DTX101 with FB and ANB.prism", "table_title": "JC 3303 CD4 Ki67"}


def _rows(frame, dataset, **where):
    mask = frame["Dataset"].eq(dataset)
    for key, value in {**FIRST, **where}.items():
        mask &= frame[key].eq(value)
    return frame[mask].set_index("level")


def test_ic_levels_solve_the_complementary_ecx(files):
    docs = _docs(files)
    frame = dt.ecx_table(dt.build(docs), docs, LEVELS)
    assert len(frame) == 12 * 4
    rows = _rows(frame, BISPECIFIC[0])  # logIC50 -1, HillSlope -1, Bottom 0, Top 100
    assert list(rows.index) == ["IC10", "IC20", "IC30", "IC90"]
    assert rows.ecx_pct.tolist() == [90, 80, 70, 10]
    assert rows.loc["IC10", "x"] == pytest.approx(0.1 / 9) and rows.loc["IC10", "y"] == pytest.approx(90)
    assert rows.loc["IC90", "x"] == pytest.approx(0.9) and rows.loc["IC90", "y"] == pytest.approx(10)
    assert {"filename", "table_title", "analysis", "Dataset", "derived_donor_group", "fit_uid", "level", "ecx_pct",
            "x", "y", "extrapolated", "reason", "midpoint_rel_se_pct"} <= set(frame)


def test_ec_kind_uses_levels_as_given(files):
    docs = _docs(files)
    frame = dt.ecx_table(dt.build(docs), docs, [10], kind="EC")
    row = _rows(frame, BISPECIFIC[0]).loc["EC10"]
    assert row.ecx_pct == 10 and row.x == pytest.approx(0.9)


def test_every_fit_is_kept_with_a_reason_when_it_has_no_value(files):
    docs = _docs(files)
    fit = next(iter(next(iter(docs[files[0].name].analyses.values())).results.fits.values()))
    fit.parameters["HillSlope"].estimates[0] = 1.0  # an increasing curve is not an inhibition curve
    frame = dt.ecx_table(dt.build(docs), docs, LEVELS)
    assert len(frame) == 48
    bad = frame[frame.reason.eq("increasing curve; use kind=EC")]
    assert len(bad) == 4 and bad.x.isna().all() and bad.y.isna().all() and bad.extrapolated.isna().all()
    as_ec = dt.ecx_table(dt.build(docs), docs, LEVELS, kind="EC")
    assert as_ec.reason.isna().all() and as_ec.x.notna().all()


def test_extrapolated_is_set_from_the_measured_range_and_empty_when_it_is_unknown(tmp_path, files, monkeypatch):
    narrow = _prism(tmp_path / "narrow.prism", [("t1", "JC 3303 CD4 Ki67", BISPECIFIC, 2)], x=[-1, 0], se=SE)
    docs = _docs([narrow])
    rows = _rows(dt.ecx_table(dt.build(docs), docs, [10, 90]), BISPECIFIC[1], filename="narrow.prism")
    # logIC50 0: IC10 sits at log X -0.95 (inside [-1, 0]), IC90 at 0.95 (outside).
    assert rows.extrapolated.tolist() == [False, True]
    monkeypatch.setattr(dt, "observed_range", lambda table, fit: None)
    unknown = dt.ecx_table(dt.build(docs), docs, [10, 90])
    assert unknown.extrapolated.isna().all() and unknown.x.notna().all()


@pytest.mark.parametrize("levels, message", [
    ([0], "between 0 and 100"), ([100], "between 0 and 100"), ([float("nan")], "between 0 and 100"),
    ([10, 10], "duplicate"), (list(range(1, 22)), "at most 20"), ([], "at least one"),
])
def test_levels_are_validated(files, levels, message):
    docs = _docs(files)
    with pytest.raises(ValueError, match=message):
        dt.ecx_table(dt.build(docs), docs, levels)
    with pytest.raises(ValueError, match="kind"):
        dt.ecx_table(dt.build(docs), docs, [10], kind="XX")


def test_midpoint_rel_se_matches_fit_table(files):
    docs = _docs(files)
    table = dt.build(docs)
    fits, frame = dt.fit_table(table, docs), dt.ecx_table(table, docs, [10])
    assert len(fits) == len(frame)
    for expected, got in zip(fits.IC50_rel_se_pct, frame.midpoint_rel_se_pct):
        assert got == pytest.approx(expected, nan_ok=True)
    assert frame.midpoint_rel_se_pct.isna().sum() == 3  # the fits Prism saved no SE for


def test_preview_uses_three_significant_figures(files):
    docs = _docs(files)
    frame = dt.ecx_table(dt.build(docs), docs, [10])
    preview = dt.ecx_preview(frame)
    assert preview["calculated x"].iloc[0] == dt.sig(frame.x.iloc[0]) and len(preview) == len(frame)
    assert preview["extrapolated"].map(lambda v: isinstance(v, str)).all()


def test_select_ecx_filters_and_counts_hidden_rows_by_reason(files):
    docs = _docs(files)
    frame = dt.ecx_table(dt.build(docs), docs, [10])
    kept, hidden = dt.select_ecx(frame, max_relative_se=100)
    assert len(kept) == 6
    assert hidden == {"SE above 100% of the midpoint estimate": 3, "no saved SE": 3}
    one_file, none_hidden = dt.select_ecx(frame, filters={"file": files[1].name})
    assert set(one_file.filename) == {files[1].name} and not none_hidden


ECF_MODEL = ("[Agonist] vs. response -- Find ECanything",
             "EC50=ECF / (F/(100-F))^(1/HillSlope)\r\nY=Bottom + (Top-Bottom)/(1+(EC50/X)^HillSlope)")
IC90 = {"ECF": 6.91, "F": 10}


def _ecf_path(tmp_path, *ecf, name="ecf.prism", ic50=True, slope=-1):
    """Datasets d1 and d2 on one table: a 4PL IC50 fit of d1 (unless ``ic50`` is False) and one Find-ECanything
    analysis per ``ecf`` dict (ECF, F, and optionally slope, status, uid, title, top). F 10 is Prism's IC90."""
    def fit(title, parameters, uid="d1", status="COMPLETED", fit_slope=slope, top=100):
        results = nlr_results("Drug", uid, bottom=0, top=top, slope=fit_slope, ic50=1)
        model = results["content"]["models"]["m0"]["value"]
        model["status"] = status
        rep = model["parameters"].pop("IC50")
        model["parameters"].update({key: {"rep0": {"value": {**rep["rep0"]["value"], "estimate": value}}}
                                    for key, value in parameters.items()})
        return {"parameters": nlr_parameters(*ECF_MODEL) if "ECF" in parameters else nlr_parameters(),
                "sheet": {"title": f"Nonlin fit of Drug - {title}", "inputDataSets": [{"uid": uid}]},
                "results": results}

    analyses = {"a1": fit("IC50", {"IC50": 1})} if ic50 else {}
    analyses.update({f"e{i}": fit(spec.get("title", "IC90"), {"ECF": spec["ECF"], "F": spec["F"]},
                                  spec.get("uid", "d1"), spec.get("status", "COMPLETED"), spec.get("slope", slope),
                                  spec.get("top", 100))
                     for i, spec in enumerate(ecf)})
    return make_prism(tmp_path / name, sheets={"s": {"uid": "t", "xDataSet": "x", "dataSets": ["d1", "d2"]}},
                      sets={"x": {"title": "X"}, "d1": {"title": "Drug"}, "d2": {"title": "Other"}},
                      tables={"t": "0.1,95,95\n1,50,50\n10,5,5\n"}, analyses=analyses)


def _table(*paths):
    docs = {path.name: PrismParser(str(path)).parse() for path in paths}
    return dt.build(docs), docs


def _ecf_doc(tmp_path, ecf_fits):
    """One dataset fitted as a 4PL IC50 curve, plus ``ecf_fits`` Find-ECanything fits saved with F 10 (Prism's IC90)."""
    return _table(_ecf_path(tmp_path, *({"ECF": 6.91 + i, "F": 10, "title": "second IC90" if i else "IC90"}
                                        for i in range(ecf_fits))))


def _ic50_row(frame):
    return frame[frame["analysis"].str.endswith("IC50")].iloc[0]


@pytest.fixture
def doc_with_ic50_and_ecf_fit(tmp_path):
    return _ecf_doc(tmp_path, 1)


def test_saved_ecf_sits_beside_the_calculated_value(doc_with_ic50_and_ecf_fit):
    frame = dt.ecx_table(*doc_with_ic50_and_ecf_fit, levels=[90], kind="IC")
    row = frame[frame["x"].notna()].iloc[0]
    assert row["saved_x"] == 6.91 and row["x_source"] == "calculated from the saved IC50 fit"
    assert row["saved_fit"].endswith("IC90")
    assert row["x"] == pytest.approx(9.0) and pd.isna(row["saved_note"])  # calculated and saved stay separate
    preview = dt.ecx_preview(frame)
    assert preview["saved x"].iloc[0] == dt.sig(6.91) and preview["saved from"].iloc[0].endswith("IC90")


def test_the_ecf_fit_row_shows_its_own_value_and_says_so(doc_with_ic50_and_ecf_fit):
    frame = dt.ecx_table(*doc_with_ic50_and_ecf_fit, levels=[10, 90], kind="IC")
    own = frame[frame["analysis"].str.endswith("IC90")].set_index("level")
    assert own.loc["IC90", "saved_x"] == 6.91 and own.loc["IC90", "saved_note"] == "this row is the saved ECF fit"
    assert own.loc["IC90", "saved_fit"].endswith("IC90") and pd.isna(own.loc["IC90", "x_source"])
    assert pd.isna(own.loc["IC10", "saved_x"])
    assert own.loc["IC10", "saved_note"] == "this row is a saved ECF fit for another level (F = 10)"


def test_two_ecf_fits_each_keep_their_own_value(tmp_path):
    frame = dt.ecx_table(*_ecf_doc(tmp_path, 2), levels=[90])
    first, second = (frame[frame["analysis"].eq(f"Nonlin fit of Drug - {t}")].iloc[0] for t in ("IC90", "second IC90"))
    assert first["saved_x"] == 6.91 and second["saved_x"] == 7.91  # never the other fit's value
    assert first["saved_note"] == second["saved_note"] == "this row is the saved ECF fit"
    assert second["saved_fit"] == "Nonlin fit of Drug - second IC90"


def test_no_saved_fit_leaves_the_saved_column_blank_with_a_reason(doc_with_ic50_and_ecf_fit):
    frame = dt.ecx_table(*doc_with_ic50_and_ecf_fit, levels=[10], kind="IC")
    row = frame[frame["x"].notna()].iloc[0]
    assert pd.isna(row["saved_x"]) and row["saved_note"] == "no saved ECF fit for this level"
    assert "saved x" not in dt.ecx_preview(frame)


def test_an_ic50_fit_without_any_ecf_fit_is_never_given_the_calculated_value(tmp_path):
    frame = dt.ecx_table(*_ecf_doc(tmp_path, 0), levels=[10, 90])
    assert frame["x"].notna().all() and frame["saved_x"].isna().all() and frame["saved_fit"].isna().all()
    assert set(frame["saved_note"]) == {"no saved ECF fit for this level"}


def test_two_saved_ecf_fits_for_one_level_are_not_picked_silently(tmp_path):
    frame = dt.ecx_table(*_ecf_doc(tmp_path, 2), levels=[90])
    row = _ic50_row(frame)
    assert pd.isna(row["saved_x"]) and row["saved_note"] == "more than one saved ECF fit for this level"


def test_ec_levels_match_f_as_given_on_an_increasing_fit(tmp_path):
    frame = dt.ecx_table(*_table(_ecf_path(tmp_path, IC90, slope=1)), levels=[10, 90], kind="EC")
    rows = frame[frame["analysis"].str.endswith("IC50")].set_index("level")
    assert rows.loc["EC10", "saved_x"] == 6.91 and pd.isna(rows.loc["EC10", "saved_note"])
    assert pd.isna(rows.loc["EC90", "saved_x"]) and rows.loc["EC90", "saved_note"] == "no saved ECF fit for this level"


def test_an_ecf_fit_of_another_dataset_or_file_does_not_match(tmp_path):
    other_dataset = dt.ecx_table(*_table(_ecf_path(tmp_path, {**IC90, "uid": "d2"})), levels=[90])
    assert _ic50_row(other_dataset)["saved_note"] == "no saved ECF fit for this level"
    ic50_only = _ecf_path(tmp_path, name="a.prism")
    ecf_only = _ecf_path(tmp_path, IC90, name="b.prism", ic50=False)  # same sheet and dataset ids, another file
    other_file = dt.ecx_table(*_table(ic50_only, ecf_only), levels=[90])
    assert _ic50_row(other_file)["saved_note"] == "no saved ECF fit for this level"
    assert pd.isna(_ic50_row(other_file)["saved_x"])


def test_a_saved_ecf_fit_prism_did_not_complete_is_named_but_not_shown(tmp_path):
    frame = dt.ecx_table(*_table(_ecf_path(tmp_path, {**IC90, "status": "INTERRUPTED"})), levels=[90])
    for row in (_ic50_row(frame), frame[frame["analysis"].str.endswith("IC90")].iloc[0]):
        assert pd.isna(row["saved_x"]) and row["saved_fit"].endswith("IC90")
        assert row["saved_note"] == "saved ECF fit not completed (INTERRUPTED)"


def test_a_saved_ecf_fit_running_the_wrong_way_is_named_but_not_shown(tmp_path):
    rising = dt.ecx_table(*_table(_ecf_path(tmp_path, {**IC90, "slope": 1}, name="up.prism")), levels=[90])
    row = _ic50_row(rising)
    assert row["x"] == pytest.approx(9.0) and pd.isna(row["saved_x"]) and row["saved_fit"].endswith("IC90")
    assert row["saved_note"] == "saved ECF fit is an increasing curve; not an IC value"
    # HillSlope -1 with Top below Bottom rises, as in two real HER2 ECF fits; the calculated path refuses it too.
    flipped = dt.ecx_table(*_table(_ecf_path(tmp_path, {**IC90, "top": -100}, name="flip.prism")), levels=[90])
    assert pd.isna(_ic50_row(flipped)["saved_x"])
    assert _ic50_row(flipped)["saved_note"] == "saved ECF fit is an increasing curve; not an IC value"


def test_a_falling_ecf_fit_with_top_below_bottom_is_named_but_not_an_ic_value(tmp_path):
    # Top < Bottom with HillSlope > 0 falls, like 20260227 2590 no CHO; F 10 is then not 90% inhibition.
    frame = dt.ecx_table(*_table(_ecf_path(tmp_path, {**IC90, "top": -100, "slope": 1})), levels=[90])
    row = _ic50_row(frame)
    assert pd.isna(row["saved_x"]) and row["saved_fit"].endswith("IC90")
    assert row["saved_note"] == "saved ECF fit has Top below Bottom, so its F = 10 is not IC90"


def test_ec_levels_show_a_saved_value_of_a_falling_fit_with_top_above_bottom(doc_with_ic50_and_ecf_fit):
    # EC is the percent of the Bottom-to-Top range as given, so a falling Top > Bottom fit counts, as the calculated x does.
    row = _ic50_row(dt.ecx_table(*doc_with_ic50_and_ecf_fit, levels=[10], kind="EC"))
    assert row["saved_x"] == 6.91 and pd.isna(row["saved_note"]) and row["x"] == pytest.approx(9.0)


def test_ec_levels_refuse_a_saved_fit_with_top_below_bottom(tmp_path):
    frame = dt.ecx_table(*_table(_ecf_path(tmp_path, {**IC90, "top": -100})), levels=[10], kind="EC")
    row = _ic50_row(frame)
    assert pd.isna(row["saved_x"]) and row["saved_note"] == "saved ECF fit has Top below Bottom, so its F = 10 is not EC10"


def test_a_saved_fit_without_a_usable_curve_is_named_but_not_shown(tmp_path):
    frame = dt.ecx_table(*_table(_ecf_path(tmp_path, {**IC90, "slope": 0})), levels=[90])
    row = _ic50_row(frame)
    assert pd.isna(row["saved_x"]) and row["saved_note"] == "saved ECF fit has no usable Top, Bottom or HillSlope"


def test_an_ecf_fit_without_a_known_input_table_is_not_matched(doc_with_ic50_and_ecf_fit, monkeypatch):
    original = dt.fitted_series
    monkeypatch.setattr(dt, "fitted_series", lambda source: ((i, None, f) for i, _, f in original(source)))
    frame = dt.ecx_table(*doc_with_ic50_and_ecf_fit, levels=[90])
    assert pd.isna(_ic50_row(frame)["saved_x"]) and _ic50_row(frame)["saved_note"] == "no saved ECF fit for this level"


def test_preview_puts_saved_rows_first_and_labels_both_values(tmp_path):
    frame = dt.ecx_table(*_ecf_doc(tmp_path, 0), levels=[10, 20, 30])
    frame = pd.concat([frame, dt.ecx_table(*_table(_ecf_path(tmp_path, IC90, name="z.prism")), levels=[90])])
    preview = dt.ecx_preview(frame, rows=2)
    assert list(preview.columns[4:8]) == ["calculated x", "extrapolated", "saved x", "saved from"]
    assert preview["saved x"].iloc[0] == dt.sig(6.91) and preview["saved from"].iloc[0].endswith("IC90")
    assert list(frame["level"].iloc[:3]) == ["IC10", "IC20", "IC30"]  # the CSV order is unchanged


def test_bot_reply_counts_saved_values_and_differences(bot, tmp_path):  # noqa: F811
    path = _ecf_path(tmp_path, IC90)
    turn, token = _ready(bot, [path])
    try:
        bot.tool_build_data_table([path.name])
        text = bot.tool_build_ecx_table(levels=[90])
        none = bot.tool_build_ecx_table(levels=[10])
    finally:
        bot.turn_files.reset(token)
    # IC50 row: calculated 9 vs saved 6.91; ECF row: saved 6.91, nothing calculated.
    assert ("2 rows have a saved ECF value (saved_x). They come from saved ECF fits in the file; 1 differ from the "
            "calculated x by more than 1%.") in text
    assert "Rows with a saved ECF value come first in the preview." in text and "saved x" in text
    assert "saved ECF value" not in none


def _ready(bot, files):
    from test_library_bot_integration import _upload

    for path in files:
        turn = _upload(bot, path)
    return turn, bot.turn_files.set(turn)


def test_bot_builds_the_ecx_table_in_one_call(bot, files):  # noqa: F811
    turn, token = _ready(bot, files)
    try:
        bot.tool_build_data_table([p.name for p in files])
        before = len(turn.exports)
        text = bot.tool_build_ecx_table()
        csv = pd.read_csv(turn.exports[-1])
    finally:
        bot.turn_files.reset(token)
    assert len(turn.exports) == before + 1 and turn.exports[-1].name.startswith("prism_ecx_table")
    assert len(csv) == 12 * 4 and csv.level.tolist()[:4] == ["IC10", "IC20", "IC30", "IC90"]
    assert csv.x.iloc[0] == pytest.approx(0.1 / 9, rel=1e-9)  # full precision in the CSV
    assert "IC10" in text and "IC90" in text and "midpoint" in text and "extrapolated" in text
    assert any(t.startswith("**IC levels") for t in turn.tables)
    evidence = turn.evidence[-1]
    assert evidence.operation == "build_ecx_table" and evidence.status == "ok" and evidence.queued == 1


def test_ecx_table_without_data_table_fails_clearly(bot, files):  # noqa: F811
    turn, token = _ready(bot, files[:1])
    try:
        text = bot.tool_build_ecx_table()
    finally:
        bot.turn_files.reset(token)
    assert "No data table yet" in text and turn.evidence[-1].status == "failed"


def test_ecx_table_reports_se_hidden_rows(bot, files):  # noqa: F811
    turn, token = _ready(bot, files)
    try:
        bot.tool_build_data_table([p.name for p in files])
        text = bot.tool_build_ecx_table(levels=[10], max_relative_se=100)
        csv = pd.read_csv(turn.exports[-1])
    finally:
        bot.turn_files.reset(token)
    assert len(csv) == 6
    assert "3 hidden: SE above 100% of the midpoint estimate" in text and "3 hidden: no saved SE" in text
    assert "not of the ICx" in text


def test_ecx_table_rejects_bad_levels_without_a_file(bot, files):  # noqa: F811
    turn, token = _ready(bot, files)
    try:
        bot.tool_build_data_table([p.name for p in files])
        before = len(turn.exports)
        text = bot.tool_build_ecx_table(levels=[0])
    finally:
        bot.turn_files.reset(token)
    assert "between 0 and 100" in text and len(turn.exports) == before and turn.evidence[-1].status == "failed"


def test_an_ecx_table_satisfies_the_fit_table_intent_and_the_schema_lists_the_tool(bot, ai_agent):  # noqa: F811
    import intent
    from tool_evidence import ToolEvidence

    done = [("build_ecx_table", {}, ToolEvidence("build_ecx_table", "ok"))]
    failed = [("build_ecx_table", {}, ToolEvidence("build_ecx_table", "failed"))]
    assert intent.satisfied("fit_table", done) and not intent.satisfied("fit_table", failed)
    assert "build_ecx_table" in {t["function"]["name"] for t in ai_agent.TOOLS}
    assert "build_ecx_table" in ai_agent.SYSTEM_PROMPT
    assert "call build_ecx_table and read saved_x beside x" in ai_agent.SYSTEM_PROMPT
    described = next(t["function"]["description"] for t in ai_agent.TOOLS if t["function"]["name"] == "build_ecx_table")
    assert "saved_x" in described and "calculated" in described
