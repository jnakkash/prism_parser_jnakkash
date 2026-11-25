"""Fit-parameter tables and charts built straight from the data table (Test Bot 2 log)."""

import asyncio
import math
import re
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from PIL import Image

from skills.prism_data_table import data_table as dt
from skills.prism_plotting import plotting as pl
from test_agent_output_claims import _client, _reply, ai_agent  # noqa: F401
from test_hardening import bot  # noqa: F401
from test_library_bot_integration import _command, _upload
from test_prism_skills import REAL, _docs, _prism

BISPECIFIC = ["CD45(10-mid)/IL2RB(13-lead)", "CD45(10-high)xCD3", "Isotype", "DUA1023"]
SE = [0.1, 0.2, None, 2.0]  # log10 units: 23%, 46%, not saved, 461% of the IC50


@pytest.fixture
def files(tmp_path):
    return [
        _prism(tmp_path / "20261015 CPI Assay DTX101 with FB and ANB.prism",
               [("t1", "JC 3303 CD4 Ki67", BISPECIFIC, 2), ("t2", "JC 2518 CD8 Ki67", BISPECIFIC, 2)], se=SE),
        _prism(tmp_path / "20261030 CHO APC DTX101.prism", [("t9", "ET 2597 CD4 Ki67", BISPECIFIC, 2)], se=SE),
    ]


def test_bispecific_labels_split_into_arm_columns_and_donors_are_normalized(files):
    table = dt.build(_docs(files))
    by_label = table.drop_duplicates("Dataset").set_index("Dataset")
    assert tuple(by_label.loc[BISPECIFIC[0], dt.ARMS]) == ("CD45", "medium", "IL2RB(13-lead)")
    assert tuple(by_label.loc[BISPECIFIC[1], dt.ARMS]) == ("CD45", "high", "CD3")
    # No arm can be read from a plain label, so the label itself is the arm (the user's stated fallback).
    assert tuple(by_label.loc["Isotype", dt.ARMS]) == ("Isotype", "n/a", "n/a")
    assert set(table.derived_donor_group) == {"D03303", "D02518", "D02597"}
    # A lone 4-digit number in a title is the donor even when it is not a listed one; years and ratios are not.
    assert dt._infer("a.prism", "Div 1+ 3033", "x")["derived_donor_group"] == ("D03033", "rule")
    assert "derived_donor_group" not in dt._infer("a.prism", "Luc 2026 run 1:2000 CD25", "x")


def test_a_new_field_name_becomes_a_saved_column(files):
    docs = _docs(files)
    table = dt.build(docs)
    rules, report = dt.set_rule(table, [], "batch", "B7", {"title_contains": "CD8"})
    assert report["matched"] == 4 and report["updated"] == 4
    rebuilt = dt.build(docs, rules)
    assert set(rebuilt.loc[rebuilt.table_title.str.contains("CD8"), "derived_batch"]) == {"B7"}
    assert rebuilt.loc[~rebuilt.table_title.str.contains("CD8"), "derived_batch"].isna().all()
    assert "batch" in dt.summary(rebuilt, "groups")
    with pytest.raises(ValueError, match="letters"):
        dt.set_rule(table, [], "bad name!", "x")
    # Test Bot 1 replay: donor "251" by title or filename matched the date in 20251215 and tagged 88 datasets.
    assert dt._contains("20251215_DTX102 hTC", "251") is False and dt._contains("JC 251 CD4", "251") is True
    assert dt._contains("20251215_DTX102 hTC", "dtx102") is True
    cleared, report = dt.set_rule(rebuilt, rules, "batch", "clear")
    assert cleared == [] and report["removed"] == 1
    assert list(dt.summary_frame(rebuilt, "groups").columns) == ["category", "value", "source", "datasets", "observations"]
    assert len(dt.summary_frame(rebuilt, "missing")) > 0
    assert dt.column(rebuilt, "donor") == "derived_donor_group" and dt.column(rebuilt, "file") == "filename"


def test_fit_table_has_one_row_per_saved_fit_with_metadata_and_relative_se(files):
    docs = _docs(files)
    fits = dt.fit_table(dt.build(docs), docs)
    assert len(fits) == 12 and fits.fit_uid.notna().all()
    row = fits[(fits.table_title == "JC 3303 CD4 Ki67") & (fits.Dataset == BISPECIFIC[0])].iloc[0]
    assert row.derived_molecule == BISPECIFIC[0] and row.derived_donor_group == "D03303"
    assert row.derived_anchor_arm == "CD45" and row.fit_status == "COMPLETED"
    # Prism saves SE for the log midpoint only: IC50 = 10**LogIC50 and its relative SE is SE(log) x ln 10.
    assert row.IC50 == pytest.approx(0.1) and row.IC50_rel_se_pct == pytest.approx(10 * math.log(10))
    kept, hidden = dt.select_fits(fits, "ic50", max_relative_se=100)
    assert len(kept) == 6 and hidden == {"SE above 100% of the estimate": 3, "no saved SE": 3}
    everything, none_hidden = dt.select_fits(fits, "IC50", max_relative_se=None)
    assert len(everything) == 12 and not none_hidden
    one_file, _ = dt.select_fits(fits, "IC50", filters={"filename": files[1].name}, max_relative_se=None)
    assert len(one_file) == 4
    with pytest.raises(ValueError, match="IC50"):
        dt.select_fits(fits, "Kd")
    matrix = dt.fit_matrix(kept, "IC50")
    # One matrix per file: molecules in rows, that file's tables in columns.
    assert [m.shape for m in matrix.values()] == [(2, 2), (2, 1)]
    assert matrix[files[0].name].loc[BISPECIFIC[0], "JC 3303 CD4 Ki67"] == "0.1"


def test_parameter_chart_has_categories_on_x_one_panel_per_file_and_reports_hidden_fits(files, tmp_path, monkeypatch):
    docs = _docs(files)
    fits = dt.fit_table(dt.build(docs), docs)
    figures = []
    monkeypatch.setattr(pl.plt, "close", figures.append)
    result = pl.plot_parameters(fits, tmp_path / "out", color_by="derived_donor_group")
    text = result.message()
    assert result.status == "ok" and "6 fits shown" in text, text
    assert "3 hidden: SE above 100% of the estimate" in text and "3 hidden: no saved SE" in text
    panels = [ax for ax in figures[0].axes if ax.get_visible()]
    from prism_extractor.plotting import theme

    assert sorted(ax.get_title().replace(chr(10), " ") for ax in panels) == sorted(
        theme.readable_source(p.name) for p in files)  # panel titles are readable experiment names
    for ax in panels:
        assert [t.get_text().replace(chr(10), "") for t in ax.get_xticklabels()] == sorted(BISPECIFIC[:2])  # names, wrapped
        assert ax.get_yscale() == "log" and ax.get_ylim()[1] < 1e3
    legend = [t.get_text() for t in figures[0].legends[0].get_texts()]
    assert legend == ["D02518", "D02597", "D03303"]
    with Image.open(result.png_paths[0]) as image:
        assert max(image.size) <= pl.MAX_PIXELS
    bars = pl.plot_parameters(fits, tmp_path / "out", chart="bar", max_relative_se=None, panel_by=None)
    assert bars.status == "ok" and "12 fits shown" in bars.message()
    empty = pl.plot_parameters(fits, tmp_path / "out", filters={"Dataset": "nope"})
    assert empty.status == "failed" and not empty.png_paths


def test_previews_use_three_significant_figures():
    assert dt.sig(1234.5678) == "1230" and dt.sig(0.049749) == "0.0497" and dt.sig(3.9e17) == "3.9e+17"
    assert dt.sig(float("inf")) == "inf" and dt.sig(None) == "" and dt.sig("COMPLETED") == "COMPLETED"


def test_bot_makes_the_chart_and_table_without_a_review(bot, ai_agent, files, monkeypatch):  # noqa: F811
    for path in files:
        turn = _upload(bot, path)
    names = [p.name for p in files]
    seen = {}

    def model(user_text, chat_history, tool_registry):
        tool_registry["build_data_table"](names)
        seen["groups"] = tool_registry["build_data_table"]([], show="groups")
        seen["exports"] = len(bot.turn_files.get().exports)
        seen["table"] = tool_registry["build_fit_table"](parameter="IC50", max_relative_se=100)
        seen["matrix"] = tool_registry["build_fit_table"](layout="matrix")
        seen["csv"] = [pd.read_csv(path) for path in bot.turn_files.get().exports[2:]]
        return tool_registry["plot_fit_parameters"](x="molecule", color_by="donor", panel_by="file"), []

    monkeypatch.setattr(ai_agent, "process_message", model)
    replies = asyncio.run(_command(bot, "jitter of IC50 by molecule, panel per file, colored by donor"))
    assert "Figure status: ok" in replies[0] and "6 fits shown" in replies[0]
    assert seen["exports"] == 2 and "D03303" in seen["groups"]  # groups adds its own small CSV, not the data table
    assert "6 of 12 saved fits" in seen["table"] and "| 0.1 " in seen["table"] and "0.10000" not in seen["table"]
    assert BISPECIFIC[0] in seen["matrix"] and "| JC 3303 CD4 Ki67 " in seen["matrix"]
    texts = [m for m in replies if isinstance(m, str)]
    cards = [m.attachments[0].content for m in replies if not isinstance(m, str)]
    images = [block for card in cards for block in card["body"] if block["type"] == "Image"]
    assert len(images) == 1 and turn.review_revision is None  # the chart only: a table is never an image
    downloads = [action["title"] for action in cards[-1]["actions"]]
    assert [d.rsplit(".", 1)[1] for d in downloads] == ["csv"] * 4  # data, groups, fits, matrix; the chart is on its own card
    assert [a["title"] for a in next(c for c in cards if c["version"] == "1.5")["actions"]][:2] == ["Save PNG", "Save SVG"]
    assert sum(m.startswith("**") and "observations**" in m for m in texts) == 2  # preview and groups, posted as built
    table, matrix = seen["csv"]
    # The CSV holds every kept fit at full precision with its metadata; the chat preview is rounded.
    assert len(table) == 6 and {"filename", "Dataset", "derived_donor_group", "IC50", "IC50_rel_se_pct"} <= set(table)
    assert table.IC50.iloc[0] == pytest.approx(0.1) and list(matrix.columns[:2]) == ["filename", "molecule"]
    assert not any("Prism review" in m for m in texts)
    # The bot posts each fit table itself, as built, so the model cannot summarise it away.
    assert sum(m.startswith("**IC50 of saved fits** (preview)") for m in texts) == 1
    assert sum(m.startswith("**IC50 by molecule, ") for m in texts) == 2


def test_documents_are_parsed_once_per_file_version(bot, files, monkeypatch):  # noqa: F811
    turn = _upload(bot, files[0])
    parsed = []
    real = bot._parse_file
    monkeypatch.setattr(bot, "_parse_file", lambda path: parsed.append(path) or real(path))
    token = bot.turn_files.set(turn)
    try:
        bot.tool_build_data_table([files[0].name])
        bot.tool_build_fit_table()
        assert len(parsed) == 1
        (turn.uploads / files[0].name).write_bytes(files[1].read_bytes())  # a re-upload is parsed again
        bot.tool_build_fit_table()
        assert len(parsed) == 2
    finally:
        bot.turn_files.reset(token)


def test_every_tool_the_skills_name_is_registered(bot, ai_agent):  # noqa: F811
    schema = {tool["function"]["name"] for tool in ai_agent.TOOLS}
    assert schema == set(bot.TOOL_REGISTRY)
    for skill in (Path(bot.__file__).parent / "skills").glob("*/SKILL.md"):
        named = set(re.findall(r"`((?:build|edit|plot|review|render)_[a-z_]+)`", skill.read_text(encoding="utf-8")))
        assert named and named <= schema, f"{skill.parent.name} names tools the bot does not have: {named - schema}"
    assert "plot_fit_parameters" in ai_agent.SYSTEM_PROMPT and "Vignette" in ai_agent.SYSTEM_PROMPT


def test_round_limit_ends_with_a_report_of_what_was_done(bot, ai_agent, monkeypatch):  # noqa: F811
    sent = []

    def create(**kwargs):
        sent.append(kwargs)
        if kwargs["tool_choice"] == "none":
            return _reply("Made the jitter chart; the bar chart is still to do.")
        return _reply(tool="list_files")

    monkeypatch.setattr(ai_agent, "_get_client", lambda: _client(create))
    text, history = ai_agent.process_message("vignette", [], {"list_files": lambda **kw: "a.prism"})
    assert text.startswith("Made the jitter chart") and history[-1]["content"] == text
    # History keeps what really ran, so a later "did you run it?" is answered from the record (Test Bot 2 replay).
    assert history[-2]["role"] == "system" and history[-2]["content"].count("list_files(") == ai_agent._MAX_TOOL_ROUNDS
    assert len(sent) == ai_agent._MAX_TOOL_ROUNDS + 1 and ai_agent._MAX_TOOL_ROUNDS >= 12


@pytest.mark.skipif(not all(p.exists() for p in REAL), reason="local CPI Prism files not present")
def test_real_files_give_a_readable_ic50_chart(tmp_path):
    docs = _docs(REAL)
    fits = dt.fit_table(dt.build(docs), docs)
    assert len(fits) == 142 and fits.table_title.notna().all()
    kept, hidden = dt.select_fits(fits, "IC50", max_relative_se=100)
    # No real IC50 has an SE of its own; the limit must still keep the well-constrained fits (via SE of LogIC50).
    assert 40 < len(kept) < 142 and hidden["SE above 100% of the estimate"] > 20, hidden
    assert kept.IC50.between(1e-6, 1e4).all()  # runaway fits (1e17, 1e53) are gone
    result = pl.plot_parameters(fits, tmp_path, color_by="derived_anchor_arm")
    assert result.status == "ok" and len(result.png_paths) == 2, result.message()  # 3 wide panels, 2 per PNG


def test_a_misspelled_confirmation_is_still_the_users_confirmation(bot):  # noqa: F811
    # Final Playground replay: "confirm exlcusions" reached the model, which opened a new 115 s review.
    assert bot._confirmation_choice("confirm exlcusions") == (True, "exclusions")
    assert bot._confirmation_choice("CONFIRM then") == (True, None)
    assert bot._confirmation_choice("confirm groups.") == (True, "groups")
    assert bot._confirmation_choice("confirm the donor table looks right") == (False, None)
    assert bot._confirmation_choice("confirm receipt") == (False, None)
    token = bot.turn_files.set(bot.TurnFiles("nobody"))
    try:
        assert "never need one" in bot._confirm_analysis_message("confirm exlcusions")
    finally:
        bot.turn_files.reset(token)


@pytest.fixture
def fit_rows(files):
    docs = _docs(files)
    fits = dt.fit_table(dt.build(docs), docs)
    return fits.dropna(subset=["derived_molecule"])  # unannotated datasets fall back to their own label


@pytest.fixture
def bot_with_two_fit_files(bot, files):  # noqa: F811
    turn = _upload(bot, files[0], filename="a.prism")
    _upload(bot, files[1], filename="b.prism")
    token = bot.turn_files.set(turn)
    bot.tool_build_data_table(["a.prism", "b.prism"])
    yield bot
    bot.turn_files.reset(token)


def test_molecule_summary_matches_the_library_function(fit_rows):
    frame = dt.molecule_summary(fit_rows, parameters=["IC50"])
    assert list(frame.index) == sorted(set(fit_rows["derived_molecule"]))
    row = fit_rows[fit_rows["derived_molecule"] == frame.index[0]].iloc[0]
    assert row["IC50"] in frame.loc[frame.index[0]].to_numpy()  # full precision, untouched
    assert any(c.endswith("IC50 SE") for c in frame.columns)


def test_summary_layout_writes_the_summary_csv_for_all_named_files(bot_with_two_fit_files):
    reply = bot_with_two_fit_files.tool_build_fit_table(parameter="IC50", layout="summary",
                                                        filters={"filename": ["a.prism", "b.prism"]})
    assert "prism_molecule_summary.csv" in reply and "summary_by_molecule" in reply
    assert "a.prism" in reply and "b.prism" in reply


def _synthetic_fits(rows):
    """Saved-fit rows as fit_table gives them: (file, table, analysis, dataset, molecule, IC50)."""
    return pd.DataFrame([{"filename": f, "table_title": t, "analysis": a, "Dataset": d, "dataset_id": f"{t}-{i}",
                          "derived_molecule": m, "IC50": v, "IC50_se": v / 10} for i, (f, t, a, d, m, v) in enumerate(rows)])


def test_molecule_summary_keeps_repeated_molecules_and_second_analyses():
    fits = _synthetic_fits([("a.prism", "t1", "IC50 fit", "donor 1", "mAb", 1.5), ("a.prism", "t1", "IC50 fit", "donor 2", "mAb", 2.5),
                            ("a.prism", "t1", "IC50 fit", "donor 1", "Isotype", 9.5), ("a.prism", "t1", "IC90 fit", "donor 1", "mAb", 7.5)])
    frame = dt.molecule_summary(fits, parameters=["IC50"])
    cells = frame[[c for c in frame if c.endswith("| IC50")]]
    assert sorted(cells.stack().tolist()) == [1.5, 2.5, 7.5, 9.5]  # no fit lost, none averaged
    assert len(cells.columns) == 2 and any("IC90 fit" in c for c in cells)
    assert "mAb (donor 1)" in frame.index and "mAb (donor 2)" in frame.index and "Isotype" in frame.index


def test_molecule_summary_names_an_unannotated_dataset_by_its_label(fit_rows):
    fits = fit_rows.copy()
    fits.loc[fits.index[0], "derived_molecule"] = None
    assert fits.loc[fits.index[0], "Dataset"] in dt.molecule_summary(fits, parameters=["IC50"]).index


def test_summary_layout_reads_back_at_full_precision_and_names_files_it_could_not_cover(bot_with_two_fit_files):
    bot = bot_with_two_fit_files
    reply = bot.tool_build_fit_table(parameter="IC50", layout="summary", filters={"filename": ["a.prism", "b.prism"]})
    path = bot.turn_files.get().exports[-1]
    written = pd.read_csv(path)
    assert path.name == "prism_molecule_summary.csv" and written.shape[0] > 0
    assert any(v == pytest.approx(0.1, rel=1e-12) for v in written.filter(like="| IC50").to_numpy().ravel())
    reply = bot.tool_build_fit_table(parameter="IC50", layout="summary", max_relative_se=30,
                                     filters={"filename": ["a.prism", "b.prism", "c.prism"]})
    assert "c.prism" in reply and "no saved fits" in reply
    assert "b.prism" in reply
    hidden = bot.tool_build_fit_table(parameter="IC50", layout="summary", max_relative_se=1e-9,
                                      filters={"filename": ["a.prism", "b.prism"]})
    assert "No IC50 fits match" in hidden


def _fits(molecule, estimates, panel="a.prism", parameter="IC50"):
    """One saved-fit row per estimate, with the columns select_fits needs."""
    return pd.DataFrame({
        "filename": panel, "table_title": "T", "Dataset": [f"{molecule} {i}" for i in range(len(estimates))],
        "derived_molecule": molecule, "derived_donor_group": "D1", "r2": 0.99, "fit_status": "COMPLETED", parameter: [float(e) for e in estimates],
        f"{parameter}_se": 0.1, f"{parameter}_rel_se_pct": 10.0})


def test_iqr_rule_drops_only_the_far_point_and_names_it():
    fits = _fits("M1", [1.0, 1.1, 0.9, 1.05, 1000.0])
    kept, hidden = dt.select_fits(fits, parameter="IC50", outliers="iqr")
    assert sorted(kept["IC50"]) == [0.9, 1.0, 1.05, 1.1]
    assert hidden == {dt.OUTLIER_REASON: 1}
    assert [r["estimate"] for r in kept.attrs["outliers"]] == [1000.0]
    row = kept.attrs["outliers"][0]
    assert {"filename", "table_title", "Dataset", "lower", "upper", "group"} <= set(row) and row["upper"] < 1000.0
    assert "A fit is an outlier when" in dt.outlier_note(kept) and "M1 4" in dt.outlier_note(kept)


def test_iqr_rule_leaves_small_groups_alone_and_says_why():
    fits = _fits("M1", [1.0, 1.1, 1000.0])
    kept, hidden = dt.select_fits(fits, parameter="IC50", outliers="iqr")
    assert len(kept) == 3 and not hidden
    note = dt.outlier_note(kept)
    assert "No fit was dropped" in note and "at least 4 fits" in note


def test_iqr_rule_works_per_molecule():
    fits = pd.concat([_fits("M1", [1, 1.1, 0.9, 1.05]), _fits("M2", [100, 110, 90, 105])], ignore_index=True)
    assert len(dt.select_fits(fits, parameter="IC50", outliers="iqr")[0]) == 8


def test_iqr_rule_is_per_panel_ignores_non_positive_and_rejects_unknown_values():
    fits = pd.concat([_fits("M1", [1, 1.1, 0.9, 1.05], "a.prism"), _fits("M1", [1000, 1100, 900, 1050], "b.prism")],
                     ignore_index=True)
    assert len(dt.select_fits(fits, parameter="IC50", outliers="iqr", group=["derived_molecule", "filename"])[0]) == 8
    # zero and negative estimates are neither flagged nor counted toward the 4
    mixed = _fits("M1", [1.0, 1.1, 1000.0, 0.0, -5.0])
    kept, _ = dt.select_fits(mixed, parameter="IC50", outliers="iqr")
    assert len(kept) == 5
    with pytest.raises(ValueError, match="iqr"):
        dt.select_fits(fits, parameter="IC50", outliers="zscore")


def test_parameter_chart_states_the_outlier_rule_and_names_the_dropped_fit(tmp_path):
    fits = _fits("M1", [1.0, 1.1, 0.9, 1.05, 1000.0])
    result = pl.plot_parameters(fits, tmp_path, outliers="iqr")
    text = "\n".join(result.warnings)
    assert dt.OUTLIER_RULE.format(grouping="same molecule, same panel") in text and "M1 4" in text and "1 hidden: outlier (1.5 x IQR on log10)" in text


def test_note_lists_at_most_20_fits_says_how_many_more_and_shows_the_bounds():
    ordinary = [1 + 0.01 * i for i in range(100)]
    kept, _ = dt.select_fits(_fits("M1", ordinary + [1000.0 + i for i in range(22)]), "IC50", outliers="iqr")
    note = dt.outlier_note(kept)
    assert len(kept.attrs["outliers"]) == 22 and note.count("\n- ") == 20
    assert "and 2 more not listed here." in note and "in the CSV" not in note
    first = kept.attrs["outliers"][0]
    assert f"{dt.sig(first['lower'])} to {dt.sig(first['upper'])}" in note and "a.prism | T | M1 100" in note


def test_note_names_the_grouping_it_used_from_one_rule_sentence():
    kept, _ = dt.select_fits(_fits("M1", [1.0, 1.1, 0.9, 1.05, 1000.0]), "IC50", outliers="iqr")
    assert "(same molecule, same file)" in dt.outlier_note(kept, "same molecule, same file")
    assert "(same molecule, same panel)" in dt.outlier_note(kept)


def test_note_states_se_filter_untested_counts_and_that_it_is_a_screen():
    fits = pd.concat([_fits("M1", [1.0, 1.1, 0.9, 1.05, 1000.0]), _fits("M2", [1.0, 2.0, 3.0]),
                      _fits("M3", [1.0, 1.1, 0.9, 1.05, 0.0])], ignore_index=True)
    kept, _ = dt.select_fits(fits, "IC50", max_relative_se=50, outliers="iqr")
    note = dt.outlier_note(kept)
    assert "SE filter was on (above 50%" in note
    assert "Not tested: 4 fits" in note and "3 in groups of fewer than 4" in note and "1 with a non-positive" in note
    assert "This is a screen, not a statistical test: in groups of 4 to 6 fits it can flag a valid fit." in note
    off = dt.outlier_note(dt.select_fits(fits, "IC50", outliers="iqr")[0])
    assert "SE filter was off" in off


@pytest.mark.parametrize("parameter", ["HillSlope", "Top", "LogIC50"])
def test_rule_applies_to_ic50_and_ec50_only(parameter):
    fits = _fits("M1", [1.0, 1.1, 0.9, 1.05, 1000.0], parameter=parameter)
    kept, hidden = dt.select_fits(fits, parameter, outliers="iqr")
    assert len(kept) == 5 and not hidden
    assert dt.outlier_note(kept) == f"The outlier rule applies to IC50 and EC50 only; it was not applied to {parameter}."
    ec50 = _fits("M1", [1.0, 1.1, 0.9, 1.05, 1000.0], parameter="EC50")
    assert len(dt.select_fits(ec50, "ec50", outliers="iqr")[0]) == 4


def test_a_group_with_zero_spread_is_not_tested_and_the_note_says_so():
    kept, hidden = dt.select_fits(_fits("M1", [1, 1, 1, 1, 1.0001]), "IC50", outliers="iqr")
    assert len(kept) == 5 and not hidden
    assert "zero spread" in dt.outlier_note(kept) and "5 fits" in dt.outlier_note(kept)


def test_unannotated_fits_are_grouped_by_their_dataset_label():
    fits = _fits("M1", [1.0, 1.1, 0.9, 1.05, 1000.0, 1.02])
    fits["derived_molecule"], fits["Dataset"] = None, "X"
    kept, _ = dt.select_fits(fits, "IC50", outliers="iqr")
    assert sorted(kept["IC50"]) == [0.9, 1.0, 1.02, 1.05, 1.1]
    fits["Dataset"] = None  # missing both: not tested
    assert len(dt.select_fits(fits, "IC50", outliers="iqr")[0]) == 6


@pytest.fixture
def two_file_outliers(bot_with_two_fit_files, monkeypatch):
    fits = pd.concat([_fits("M1", [1.0, 1.1, 0.9, 1.05, 1000.0], "a.prism"),
                      _fits("M1", [1000.0, 1100.0, 900.0, 1050.0, 1.0], "b.prism")], ignore_index=True)
    monkeypatch.setattr(dt, "fit_table", lambda table, documents: fits)
    return bot_with_two_fit_files


def test_build_fit_table_with_the_rule_names_dropped_fits_per_file_and_their_bounds(two_file_outliers):
    reply = two_file_outliers.tool_build_fit_table(parameter="IC50", outliers="iqr")
    assert dt.OUTLIER_RULE.format(grouping="same molecule, same file") in reply
    assert "a.prism | T | M1 4 | 1000" in reply and "b.prism | T | M1 4 | 1" in reply
    assert "**8 of 10 saved fits**" in reply and "2 hidden: outlier (1.5 x IQR on log10)" in reply
    assert " to " in reply.split("a.prism | T | M1 4 | 1000")[1].splitlines()[0]


def test_build_fit_table_keeps_the_outlier_note_when_nothing_matches(two_file_outliers):
    reply = two_file_outliers.tool_build_fit_table(parameter="IC50", max_relative_se=1e-9, outliers="iqr")
    assert reply.startswith("No IC50 fits match") and "A fit is an outlier when" in reply


def test_note_says_when_fits_were_grouped_by_dataset_label():
    fits = pd.concat([_fits("M1", [1.0, 1.1, 0.9, 1.05, 1.02]), _fits("M1", [1.0, 1.1, 0.9, 1.05, 1000.0])],
                     ignore_index=True)
    fits.loc[5:, "derived_molecule"] = None
    fits.loc[5:, "Dataset"] = "M1"  # an unannotated dataset labelled like an assigned molecule joins that group
    note = dt.outlier_note(dt.select_fits(fits, "IC50", outliers="iqr")[0])
    assert "5 fits have no molecule assigned and were grouped by their dataset label." in note
    assert "have no molecule assigned" not in dt.outlier_note(dt.select_fits(_fits("M1", [1, 1.1, 0.9, 1.05]), "IC50",
                                                                           outliers="iqr")[0])


def test_every_fit_after_the_se_filter_is_tested_or_counted_as_untested():
    fits = pd.concat([_fits("M1", [1.0, 1.1, 0.9, 1.05, 1000.0]), _fits("M2", [1.0, 2.0, 3.0]),
                      _fits("M3", [1, 1, 1, 1]), _fits("M4", [1.0, 0.0, -1.0, 2.0, 2.1])], ignore_index=True)
    nokey = _fits("M5", [1.0, 1.1, 0.9, 1.05])
    nokey["derived_molecule"], nokey["Dataset"] = None, None
    fits = pd.concat([fits, nokey], ignore_index=True)
    kept, _ = dt.select_fits(fits, "IC50", outliers="iqr")
    info = kept.attrs["outlier_info"]
    assert info["total"] == len(fits) and info["nokey"] == 4
    assert info["tested"] + info["few"] + info["flat"] + info["nonpositive"] + info["nokey"] == info["total"]
    assert "4 with no molecule or dataset label" in dt.outlier_note(kept)
