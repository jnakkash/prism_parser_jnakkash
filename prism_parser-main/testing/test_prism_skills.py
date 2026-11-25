"""Data-table and plotting skills, and the bot path that uses them."""

import asyncio
import io
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from PIL import Image

from prism_extractor import PrismParser
from skills.prism_data_table import data_table as dt
from skills.prism_plotting import plotting as pl
from test_hardening import bot  # noqa: F401
from test_library_bot_integration import _authorized, _command, _context, _upload
from test_saved_curves import LOG_DEFINITION, LOG_IC50

LOG_X = [-3, -2, -1, 0, 1, 2]
JMK = Path(__file__).with_name("JMK20260302 B7 SP34 CHO DTX102 Leads Human Cyno.prism")


def _prism(path, tables, *, fits=True, x=LOG_X, midpoint="logIC50", ranges=False, se=None):
    """Write a y_replicates Prism file. tables: [(table_id, title, labels, replicates)].

    ``se`` lists the saved SE of the log midpoint per dataset position (None leaves it out, as Prism does).
    """
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", json.dumps({
            "sheets": {"data": [t[0] for t in tables]},
            "sheetAttributesMap": {t[0]: {"title": t[1]} for t in tables},
        }))
        for table_id, title, labels, reps in tables:
            uids = [f"{table_id}-{i}" for i in range(len(labels))]
            archive.writestr(f"data/sheets/{table_id}/sheet.json", json.dumps({"title": title, "table": {
                "uid": table_id, "xDataSet": f"{table_id}-x", "dataSets": uids, "dataFormat": "y_replicates",
                "replicatesCount": reps}}))
            for uid, label in zip(uids, labels):
                # Older Prism files describe replicates as index ranges such as "0~1" and "2".
                described = ({"replicate ranges": [{"range": f"0~{reps - 2}"}, {"range": str(reps - 1)}]} if ranges
                             else {"replicates": [{}] * reps})
                archive.writestr(f"data/sets/{uid}.json", json.dumps({"title": label, **described}))
            rows = []
            for value in x:
                cells = [str(value)]
                for i in range(len(labels)):
                    # Same saved model as the fit below: Top 100, Bottom 0, HillSlope -1.
                    y = 100 / (1 + 10 ** (value - (i % 3 - 1)))
                    cells += [f"{y + r:.3f}" for r in range(reps)]
                rows.append(",".join(cells))
            archive.writestr(f"data/tables/{table_id}/data.csv", "\n".join(rows) + "\n")
            if not fits:
                continue
            analysis = f"fit-{table_id}"
            archive.writestr(f"analyses/{analysis}/parameters.json", json.dumps({
                "analysisClass": "NONLINEAR_REGRESSION", "content": {
                    "model": {"equation": {"name": f"{LOG_IC50} (four parameters) ",
                                           "definition": LOG_DEFINITION + "\r\n"}},
                    "modelComparison": {"type": "NO_COMPARISON"}}}))
            archive.writestr(f"analyses/{analysis}/sheet.json", json.dumps(
                {"title": f"Nonlin fit of {title}", "inputDataSets": [{"uid": u} for u in uids]}))
            archive.writestr(f"analyses/{analysis}/results.json", json.dumps({"content": {"models": {
                f"m{i}": {"id": {"col": {"title": label, "uid": uid}}, "value": {
                    "status": "COMPLETED", "parameters": {
                        name: {"rep": {"value": {"estimate": value, **(
                            {"se": se[i % len(se)]} if se and name == midpoint and se[i % len(se)] is not None
                            else {})}}}
                        for name, value in {"Bottom": 0, "Top": 100, "HillSlope": -1,
                                            midpoint: i % 3 - 1}.items()}}}
                for i, (uid, label) in enumerate(zip(uids, labels))}}}))
    return path


@pytest.fixture
def cpi_files(tmp_path):
    labels = ["10362", "10409", "DUA1023", "Isotype"]
    return [
        _prism(tmp_path / "20250708 CPI Lead Mol Sel Take 2.prism",
               [("t1", "JC 3303 CD4 Ki67", labels, 2), ("t2", "JC 2518 CD8 Ki67", labels, 2)]),
        _prism(tmp_path / "20261015 CPI Assay DTX101 with FB and ANB.prism",
               [("t1", "ET 2597 CD25 Primary", labels, 3)]),
        _prism(tmp_path / "20261030 CHO APC DTX101.prism", [("t9", "Luc 1:2", ["10362", "Isotype"], 2)]),
    ]


def _docs(paths):
    return {p.name: PrismParser(str(p)).parse() for p in paths}


@pytest.fixture
def two_identical_docs(tmp_path):
    doc = PrismParser(str(_prism(tmp_path / "a.prism", [("t1", "JC 3303 CD4 Ki67", ["10362", "Isotype"], 2)]))).parse()
    same = {"sha256": "x", "size": 1}
    return {"a.prism": doc, "a 5.prism": doc}, {"a.prism": same, "a 5.prism": same}


def test_identical_copies_build_one_table_and_are_named(two_identical_docs):
    documents, prints = two_identical_docs
    table = dt.build(documents, fingerprints=prints)
    assert table["observation_id"].is_unique
    assert set(table["filename"]) == {"a.prism", "a 5.prism"}
    assert table.attrs["identical_files"] == [["a 5.prism", "a.prism"]]
    assert "identical copies" in dt.summary(table)


def test_table_has_every_column_reconciled_counts_and_separate_identities(cpi_files):
    table = dt.build(_docs(cpi_files))
    assert list(table.columns[:len(dt.NATIVE)]) == dt.NATIVE
    assert all(f in table and f"{f}_source" in table for f in dt.FIELDS)
    expected = 6 * (4 * 2 * 2 + 4 * 3 + 2 * 2)  # x rows × replicate columns, per table
    assert len(table) == expected and table.observation_id.is_unique
    assert set(table.status) == {"valid"}
    cpi = table[table.filename.str.contains("CPI")]
    assert set(cpi.derived_molecule) == {"10362", "10409", "DUA1023", "Isotype"}
    assert set(cpi.derived_molecule_source) == {"rule"}
    # The same label in two files and two tables stays separate datasets.
    same = table[table.Dataset.eq("10362")].drop_duplicates(["filename", "sheet_id", "dataset_id"])
    assert len(same) == 4
    assert set(table.loc[table.table_title.eq("JC 3303 CD4 Ki67"), "derived_donor_group"]) == {"D03303"}
    assert set(table.loc[table.table_title.eq("ET 2597 CD25 Primary"), "derived_operator"]) == {"ET"}
    chp = table.filename.str.contains("CHO APC")  # the assay system is kept apart from the measured cell population
    assert set(table.loc[chp, "derived_assay_system"]) == {"CHO APC"}
    assert set(table.loc[chp, "derived_cell_type_source"]) == {"missing"}  # never assumed to be Jurkat-CHO
    assert set(table.loc[table.table_title.eq("Luc 1:2"), "derived_ratio"]) == {"1:2"}
    assert set(table.derived_date_source) == {"source"}


def test_rule_reaches_the_whole_table_and_survives_a_rebuild(tmp_path):
    labels = [f"M{i}" for i in range(270)]
    docs = _docs([_prism(tmp_path / "Large panel.prism", [("big", "Screen", labels, 1)], fits=False)])
    table = dt.build(docs)
    assert table.derived_molecule.isna().all()
    rules, report = dt.set_rule(table, [], "molecule", "label", {"filename": "Large", "labels": [*labels, "nope"]})
    assert report == {"matched": 270, "updated": 270, "unchanged": 0, "unresolved": ["nope"]}
    dt.save_state(tmp_path / "user", {"files": list(docs), "rules": rules})
    state = dt.load_state(tmp_path / "user")
    rebuilt = dt.build(docs, state["rules"])
    assert rebuilt.derived_molecule.nunique() == 270 and set(rebuilt.derived_molecule_source) == {"user"}
    assert len(rebuilt) == len(table)
    assert "270" in dt.summary(rebuilt, "groups") or "M269" in dt.summary(rebuilt, "groups")


def test_plot_overlays_linked_fits_in_the_points_colors(cpi_files, tmp_path, monkeypatch):
    docs = _docs(cpi_files)
    table = dt.build(docs)
    figures = []
    monkeypatch.setattr(pl.plt, "close", figures.append)
    result = pl.plot(table, docs, tmp_path / "out", filters={"filename": cpi_files[0].name})
    assert result.status == "ok", result.message()
    assert result.raw_points == 6 * 4 * 2 * 2 and result.curves == 8
    for ax in figures[0].axes:
        if not ax.get_visible():
            continue
        points = {tuple(np.round(c.get_facecolor()[0][:3], 3)) for c in ax.collections}
        lines = {tuple(np.round(np.array(Image.new("RGB", (1, 1), l.get_color()).getpixel((0, 0))) / 255, 3))
                 for l in ax.get_lines()}
        assert lines and lines <= points
    with Image.open(result.png_paths[0]) as image:
        assert max(image.size) <= pl.MAX_PIXELS
    assert pl.color_map(["b", "a"]) == pl.color_map(["a", "b"])
    assert pl.color_map(["a"])["a"][0] == pl.DUALITAS[0]


def test_unverified_x_and_invalid_log_values_are_reported_not_hidden(tmp_path):
    docs = _docs([_prism(tmp_path / "Plain.prism", [("p", "Titration", ["A"], 1)], fits=False, x=[-1, 0, 1, 10])])
    table = dt.build(docs)
    result = pl.plot(table, docs, tmp_path / "out")
    assert result.status == "partial" and result.raw_points == 2
    text = result.message()
    assert "2 points with X ≤ 0" in text and "no verified X transform" in text and "raw points only" in text
    empty = pl.plot(table, docs, tmp_path / "out", filters={"Dataset": "missing"})
    assert empty.status == "failed" and not empty.png_paths
    assert "No figure was produced" in empty.message()


def test_unannotated_datasets_are_colored_by_their_label(tmp_path):
    docs = _docs([_prism(tmp_path / "Jurkat stim.prism", [("j", "Luc", ["DUA1023", "Isotype"], 1)])])
    table = dt.build(docs)
    assert table.derived_molecule.isna().all()
    result = pl.plot(table, docs, tmp_path / "out")
    assert result.status == "ok" and "2 datasets have no molecule annotation" in result.message()


def test_bot_builds_the_table_then_sends_the_figure_inline_before_downloads(bot, cpi_files, monkeypatch):  # noqa: F811
    import ai_agent

    for path in cpi_files:
        turn = _upload(bot, path)
    names = [p.name for p in cpi_files]

    def model(user_text, chat_history, tool_registry):
        built = tool_registry["build_data_table"](names)
        assert "observations" in built
        edited = tool_registry["edit_data_table"]("condition", "No wash", {"title_contains": "Primary"})
        assert "Matched 4 datasets" in edited
        return tool_registry["plot_data_table"](filters={"derived_marker_or_readout": "Ki67"}), []

    monkeypatch.setattr(ai_agent, "process_message", model)
    replies = asyncio.run(_command(bot, "Combine the CPI files and plot readout vs titration by molecule"))
    assert "Figure status: ok" in replies[0]
    cards = [m.attachments[0] for m in replies if not isinstance(m, str)]
    # The Agents Playground shows an image/png attachment as "not supported yet", so every chart is a card image.
    assert {c.content_type for c in cards} == {"application/vnd.microsoft.card.adaptive"}
    shown = [block["url"] for block in cards[0].content["body"] if block["type"] == "Image"]
    assert len(shown) == 1 and "/plots/" in shown[0]
    with Image.open(io.BytesIO(_authorized(shown[0]).read_bytes())) as png:
        png.verify()
    downloads = [action["title"] for action in cards[-1].content["actions"]]
    assert any(title.endswith(".csv") for title in downloads) and not any(t.endswith(".png") for t in downloads)
    assert [a["title"] for a in cards[0].content["actions"]][:2] == ["Save PNG", "Save SVG"]  # the figure's own downloads
    state = dt.load_state(turn.uploads)
    assert state["files"] == names and state["rules"][0]["value"] == "No wash"


def test_rejected_inline_figure_falls_back_to_the_hosted_image_card(bot, tmp_path):  # noqa: F811
    # The Agents Playground connector refused 200 KB data URIs, so users got no figure at all.
    turn = _upload(bot, _prism(tmp_path / "a.prism", [("t1", "JC 3303 CD4 Ki67", ["10362"], 2)]))
    png = tmp_path / "prism_plot_1.png"
    Image.new("RGB", (40, 40), "white").save(png)
    turn.plots.append(png)

    async def refuse_data_uri(message):
        if message.attachments[0].content_type == "image/png":
            raise RuntimeError("413 from connector")

    ctx, replies = _context("A", "", send=refuse_data_uri)
    token = bot.turn_files.set(turn)
    try:
        asyncio.run(bot._send_plot_inline_images(ctx))
    finally:
        bot.turn_files.reset(token)
    card = replies[-1].attachments[0]
    assert card.content_type == "application/vnd.microsoft.card.adaptive"
    assert "/plots/" in card.content["body"][1]["url"] and turn.exports == [png]


def test_ai_cannot_hand_over_a_figure_no_tool_made(bot, monkeypatch):  # noqa: F811
    import ai_agent
    from test_agent_output_claims import _client, _reply

    replies = iter([_reply(tool="list_files"), _reply("Here's the figure you asked for."), _reply("No figure yet.")])
    sent = []
    client = _client(lambda **kw: sent.append(kw["input"][-1]) or next(replies))
    monkeypatch.setattr(ai_agent, "_get_client", lambda: client)
    text, _ = ai_agent.process_message("plot it", [], {"list_files": lambda **kw: "a.prism"})
    assert text == "No figure yet." and "No tool produced a figure" in sent[-1]["content"]


def test_older_replicate_ranges_and_capitalized_logic50_still_overlay_fits(tmp_path):
    path = _prism(tmp_path / "Old CPI.prism", [("o", "CD4 Ki-67", ["A", "B"], 3)], midpoint="LogIC50", ranges=True)
    docs = _docs([path])
    assert all(t.column_uids and not t.column_assignment_inferred for t in docs[path.name].tables.values())
    table = dt.build(docs)
    assert set(table.derived_marker_or_readout) == {"Ki67"}
    result = pl.plot(table, docs, tmp_path / "out")
    assert result.status == "ok" and result.curves == 2, result.message()


REAL = [Path(__file__).with_name(n) for n in ("20250708 CPI Lead Mol Sel Take 2.prism",
        "20261015 CPI Assay DTX101 with FB and ANB.prism", "20261030 CHO APC DTX101.prism")]


@pytest.mark.skipif(not all(p.exists() for p in REAL), reason="local CPI Prism files not present")
def test_real_cpi_files_link_tables_and_overlay_saved_fits(tmp_path):
    docs = _docs(REAL)
    assert not any(t.column_assignment_inferred for d in docs.values() for t in d.tables.values())
    table = dt.build(docs)
    assert set(table.derived_marker_or_readout.dropna()) == {"Ki67"}
    results = {p.name: pl.plot(table, docs, tmp_path, filters={"filename": p.name}, name=p.stem[:8]) for p in REAL}
    assert results[REAL[1].name].curves > 40 and results[REAL[2].name].curves > 40
    assert results[REAL[0].name].curves > 30  # its fits read Transform X results
    # Two NK/CD8 fits run far above the data; the panel axis stays on the measurements.
    assert "beyond the measured Y range" in results[REAL[2].name].message()


@pytest.mark.skipif(not REAL[0].exists(), reason="local CPI Prism file not present")
def test_transform_x_fits_link_to_raw_datasets(tmp_path):
    docs = _docs(REAL[:1])
    table = dt.build(docs)
    curves, transforms, unlinked, _ = pl._fits(docs, table)
    cd4 = table.loc[table.table_title.eq("CPI CD4 %Ki-67+"), pl.LINK].drop_duplicates()
    linked = curves.merge(cd4, on=pl.LINK)
    # 12 fits; NIST is saved with Top <= Bottom and is skipped with its reason.
    assert linked.drop_duplicates("dataset_id").shape[0] == 11 and unlinked == 0
    assert transforms[(REAL[0].name, cd4.sheet_id.iat[0])] == "linear"
    # Concentration space (raw 0.00061-10 plus padding), not log values (-3.2 to 1).
    assert linked.x.between(1e-4, 100).all() and linked.x.max() > 5
    result = pl.plot(table, docs, tmp_path, filters={"table_title": "CPI CD4 %Ki-67+"})
    assert result.curves == 11 and "no unique linked" not in result.message(), result.message()


@pytest.mark.skipif(not REAL[0].exists(), reason="local CPI Prism file not present")
def test_transform_x_mismatch_stays_unlinked(tmp_path):
    copy = tmp_path / REAL[0].name
    with ZipFile(REAL[0]) as source, ZipFile(copy, "w") as target:
        for item in source.infolist():
            data = source.read(item)
            if item.filename == "data/sets/3EA82624-10A9-4289-8801-9163A1B9450F.json":  # output column A
                dataset = json.loads(data)
                dataset["title"] = "renamed"
                data = json.dumps(dataset).encode()
            target.writestr(item, data)
    docs = _docs([copy])
    table = dt.build(docs)
    result = pl.plot(table, docs, tmp_path / "out", filters={"table_title": "CPI CD4 %Ki-67+"})
    assert result.curves == 0 and "no unique linked input dataset" in result.message(), result.message()


@pytest.mark.skipif(not JMK.exists(), reason="local Prism fixture not present")
def test_replicate_tables_keep_raw_points_under_saved_fits():
    from prism_extractor.plotting._review import prepare_fitted

    doc = PrismParser(str(JMK)).parse()
    replicate = [t for t in doc.tables.values() if t.column_uids]
    assert replicate and not any(t.column_assignment_inferred for t in replicate)
    assert len(prepare_fitted(doc).raw) > 0


def test_preview_is_one_table_native_then_derived(cpi_files):
    table = dt.build(_docs(cpi_files))
    lines = [line for line in dt.summary(table).splitlines() if line.startswith("|")]
    header = [cell.strip() for cell in lines[0].strip("|").split("|")]
    assert header[:9] == ["filename", "sheet_id", "table_title", "dataset_id", "Dataset", "x", "y", "Replicate", "status"]
    assert header[9:] == dt.FIELDS  # derived fields in the same table, after the native ones
    assert len(lines) == 2 + len(cpi_files) * 3  # header, rule, then a few rows per file


@pytest.mark.skipif(not all(p.exists() for p in REAL[:2]), reason="local CPI Prism files not present")
def test_transform_x_failed_fits_keep_their_warning_and_unlinked_counts_stay_per_file(tmp_path):
    docs = _docs(REAL[:2])
    table = dt.build(docs)
    result = pl.plot(table, docs, tmp_path, filters={"table_title": "CPI CD4 %Ki-67+"})
    assert result.status == "partial" and "Overlay unavailable for 1 fits" in result.message(), result.message()
    other = table[table.filename.eq(REAL[1].name)]
    alone = _docs(REAL[1:2])
    assert pl._fits(docs, other)[2] == pl._fits(alone, other)[2]


def test_native_columns_put_x_and_y_before_replicate():
    assert dt.NATIVE == ["observation_id", "filename", "sheet_id", "table_title", "dataset_id", "Dataset",
                         "col_uid", "x", "y", "Replicate", "status"]
