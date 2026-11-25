"""Persisted figure records: round trip, safe ids, source change detection, retention, call recording."""

import json
import os
import time
from types import SimpleNamespace

import matplotlib.pyplot as plt
import pytest

import figure_store
from config import DefaultConfig
from prism_extractor.plotting import theme
from test_figure_exports import _calls, _check_set  # noqa: F401
from test_fit_parameters import files  # noqa: F401
from test_figure_exports import turn  # noqa: F401
from test_hardening import bot  # noqa: F401


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(DefaultConfig, "ARTIFACT_ROOT", tmp_path / "artifacts", raising=False)
    monkeypatch.setattr(DefaultConfig, "UPLOAD_ROOT", tmp_path / "uploads", raising=False)
    return tmp_path


def _revision(**kw):
    values = dict(folder="a" * 32, files={"preview": "p.png"}, presentation={}, sha256={}, created=time.time(),
                  series=[])
    return figure_store.Revision(**{**values, **kw})


def _record(root, sources=()):
    call = figure_store.RecordedCall("plot_raw", {"filename": "f.pzfx"}, list(sources))
    return figure_store.create("owner-1", call, 0, _revision())


def test_roundtrip_atomic(root):
    record = _record(root)
    figure_store.save(record)
    folder = DefaultConfig.ARTIFACT_ROOT / "figures" / record.figure_id
    assert sorted(p.name for p in folder.iterdir()) == ["spec.json"]  # no temp file left behind
    loaded = figure_store.load(record.figure_id)
    assert loaded == record and loaded.revisions[0].files == {"preview": "p.png"}
    assert figure_store.load("f" * 32) is None


@pytest.mark.parametrize("bad", ["../x", "a" * 31, "A" * 32, "a" * 33, "", "../" + "a" * 29])
def test_load_rejects_bad_id(root, bad):
    (DefaultConfig.ARTIFACT_ROOT / "x").mkdir(parents=True)
    assert figure_store.load(bad) is None


def test_sources_changed_after_edit(root):
    source = root / "data.pzfx"
    source.write_bytes(b"one")
    DefaultConfig.UPLOAD_ROOT.mkdir(parents=True)
    inside = DefaultConfig.UPLOAD_ROOT / "owner-1.pzfx"
    inside.write_bytes(b"one")
    record = _record(root, [inside])
    assert record.sources[0]["name"] == "owner-1.pzfx" and not os.path.isabs(record.sources[0]["path"])
    assert figure_store.sources_unchanged(record)
    inside.write_bytes(b"two")
    assert not figure_store.sources_unchanged(record)
    inside.unlink()
    assert not figure_store.sources_unchanged(record)


def test_sweep_removes_old(root):
    old, new = _record(root), _record(root)
    old.created = time.time() - (DefaultConfig.FIGURE_RETENTION_DAYS + 1) * 86400
    old.revisions[0].created = old.created
    figure_store.save(old)
    figure_store.save(new)
    _age_file(old, DefaultConfig.FIGURE_RETENTION_DAYS + 1)
    stray = DefaultConfig.ARTIFACT_ROOT / "figures" / "not-a-figure-id"
    stray.mkdir()
    (stray / "keep.txt").write_text("x")
    assert figure_store.sweep() == 1
    assert figure_store.load(old.figure_id) is None and figure_store.load(new.figure_id) is not None
    assert (stray / "keep.txt").exists()


def test_add_revision_keeps_last_five(root):
    record = _record(root)
    for _ in range(7):
        figure_store.add_revision(record, _revision())
    assert record.revision == 7 and sorted(record.revisions) == [3, 4, 5, 6, 7]


def test_multi_figure_index(bot, root, monkeypatch):  # noqa: F811
    monkeypatch.setattr(bot.DefaultConfig, "ARTIFACT_ROOT", root / "artifacts", raising=False)
    from bot_storage import TurnFiles

    current = TurnFiles(owner="owner-2")
    token = bot.turn_files.set(current)

    def make(name):
        def build(profile):
            fig, ax = plt.subplots()
            ax.plot([1, 2, 3], [1, 2, 3], gid="series:0", label=name)
            return fig
        build.presentation = theme.Presentation()
        return build

    try:
        bot._save_plot([make("a"), make("b")], "multi", "plot_raw")
        previews = sorted(current.figure_meta)
        records = [figure_store.load(current.figure_meta[n]["figure_id"]) for n in previews]
        assert [r.figure_index for r in records] == [0, 1]
        assert records[1].revisions[0].series[0]["label"] == "b"  # series come from that figure itself
        # a dropped first PNG keeps the surviving figure's original position
        directory = current.output
        paths = []
        for index in (0, 1):
            path = directory / f"q_{index}.png"
            if index == 1:
                fig = make("c")(None)
                fig.savefig(path)
                plt.close(fig)
            paths.append(path)
        result = SimpleNamespace(png_paths=paths, builds=[make("x"), make("c")], warnings=[], status="ok",
                                 curves=0, raw_points=0, message=lambda: "ok")
        bot._queue_figures(result, "plot_raw")
        queued = figure_store.load(current.figure_meta["q_1.png"]["figure_id"])
        assert queued.figure_index == 1
    finally:
        bot.turn_files.reset(token)


def test_presentation_keys_not_in_args(bot, turn, files):  # noqa: F811
    _calls(bot, files)["plot_raw"](title="T", legend="below", font_scale=1.2, yscale="log")
    meta = next(iter(turn.figure_meta.values()))
    record = figure_store.load(meta["figure_id"])
    assert record.owner == turn.owner and record.tool == "plot_raw" and record.figure_index == 0
    assert record.args["filename"] == files[0].name and record.args["yscale"] == "log"
    assert not {"title", "subtitle", "caption", "legend", "font_scale", "series", "xlabel"} & set(record.args)
    assert record.presentation_original["title"] == "T" and record.presentation_original["legend"] == "below"
    provenance = json.loads((turn.output / meta["links"]["provenance"]).read_text(encoding="utf-8"))
    assert provenance["sources"] == [{k: s[k] for k in ("name", "sha256")} for s in record.sources]
    assert figure_store.sources_unchanged(record)
    assert figure_store.current_call.get() is None  # the call context never leaks past the tool


def test_table_tools_record_their_sources(bot, turn, files):  # noqa: F811
    bot.tool_plot_data_table()
    record = figure_store.load(list(turn.figure_meta.values())[-1]["figure_id"])
    assert {s["name"] for s in record.sources} == {p.name for p in files} and record.tool == "plot_data_table"
    assert all("://" not in s["path"] for s in record.sources)


def test_customize_text_is_literal(bot, turn, files):  # noqa: F811
    text = "$x$ <script> IC₅₀" + "y" * 500
    _calls(bot, files)["plot_raw"](title=text)
    meta = next(iter(turn.figure_meta.values()))
    shown = meta["title"].replace(chr(92) + "$", "$")  # mathtext is escaped, so the dollars draw as dollars
    assert shown.startswith("$x$ <script> IC₅₀")
    assert shown.replace(" ", "") == text[:200].replace(" ", "")  # capped at 200 characters; wrapping adds only breaks
    svg = (turn.output / meta["links"]["svg"]).read_text(encoding="utf-8")
    assert "<script" not in svg  # text is outlined (svg.fonttype=path): never markup
    record = figure_store.load(meta["figure_id"])
    assert len(record.presentation_original["title"]) <= 200


def _aged(record, days):
    record.created = time.time() - days * 86400
    for rev in record.revisions.values():
        rev.created = record.created
    return record


def _age_file(record, days):
    path = DefaultConfig.ARTIFACT_ROOT / "figures" / record.figure_id / "spec.json"
    stamp = time.time() - days * 86400
    os.utime(path, (stamp, stamp))


def test_sweep_survives_corrupt_record_and_still_removes_others(root):
    bad, old = _record(root), _aged(_record(root), DefaultConfig.FIGURE_RETENTION_DAYS + 1)
    figure_store.save(bad)
    figure_store.save(old)
    path = DefaultConfig.ARTIFACT_ROOT / "figures" / bad.figure_id / "spec.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["created"] = None
    path.write_text(json.dumps(data), encoding="utf-8")
    _age_file(bad, DefaultConfig.FIGURE_RETENTION_DAYS + 1)
    _age_file(old, DefaultConfig.FIGURE_RETENTION_DAYS + 1)
    assert figure_store.sweep() >= 1
    assert figure_store.load(old.figure_id) is None


def test_sweep_does_not_parse_fresh_folders(root, monkeypatch):
    fresh = _record(root)
    figure_store.save(fresh)

    def boom(_id):
        raise AssertionError("fresh record parsed")

    monkeypatch.setattr(figure_store, "load", boom)
    assert figure_store.sweep() == 0


def test_sweep_wrapper_survives_failure(bot, monkeypatch):  # noqa: F811
    def boom():
        raise RuntimeError("secret contents")

    monkeypatch.setattr(figure_store, "sweep", boom)
    bot._sweep_figures()  # must not raise


def test_save_failure_leaves_no_temp_and_keeps_old_spec(root, monkeypatch):
    record = _record(root)
    figure_store.save(record)
    folder = DefaultConfig.ARTIFACT_ROOT / "figures" / record.figure_id
    before = (folder / "spec.json").read_bytes()

    def boom(*_a, **_k):
        raise OSError("replace failed")

    monkeypatch.setattr(figure_store.os, "replace", boom)
    with pytest.raises(OSError):
        figure_store.save(record)
    assert sorted(p.name for p in folder.iterdir()) == ["spec.json"]
    assert (folder / "spec.json").read_bytes() == before


def test_unresolved_sources_fail_closed(root):
    with_tool = _record(root)  # tool set, no sources
    assert not figure_store.sources_unchanged(with_tool)
    no_tool = figure_store.create("o", None, 0, _revision())
    assert figure_store.sources_unchanged(no_tool)


def test_resolver_failure_is_logged_at_warning(caplog):
    def broken(_args):
        raise RuntimeError("x")

    @figure_store.records_call("t", broken)
    def tool(a=1):
        return figure_store.current_call.get()

    with caplog.at_level("WARNING", logger="figure_store"):
        assert tool().sources == []
    assert any(r.levelname == "WARNING" and "RuntimeError" in r.getMessage() for r in caplog.records)


def test_source_in_the_prism_files_dir_is_found_again(root, tmp_path, monkeypatch):
    folder = tmp_path / "testing"
    folder.mkdir()
    source = folder / "a.prism"
    source.write_bytes(b"one")
    monkeypatch.setattr(figure_store, "_roots", lambda: (tmp_path / "up", tmp_path / "art", folder))
    record = _record(root, [source])
    assert record.sources[0]["path"] == "a.prism"
    assert figure_store.sources_unchanged(record) is True


def test_changed_source_in_the_prism_files_dir_is_still_refused(root, tmp_path, monkeypatch):
    folder = tmp_path / "testing"
    folder.mkdir()
    source = folder / "a.prism"
    source.write_bytes(b"one")
    monkeypatch.setattr(figure_store, "_roots", lambda: (tmp_path / "up", tmp_path / "art", folder))
    record = _record(root, [source])
    source.write_bytes(b"two")
    assert figure_store.sources_unchanged(record) is False


def test_roots_include_the_apps_prism_files_dir(bot, monkeypatch, tmp_path):  # noqa: F811
    import app

    monkeypatch.setattr(app, "PRISM_FILES_DIR", tmp_path)
    assert tmp_path in figure_store._roots()
