"""Pin the long-format column contract across the four table classes."""

import math

from prism_extractor import PrismParser

from fixtures import make_prism


def _table(tmp_path, sheet, sets, csv):
    path = make_prism(
        tmp_path / "t.prism",
        sheets={"s": {"uid": "t", **sheet}},
        sets=sets,
        tables={"t": csv},
    )
    return PrismParser(str(path)).parse().tables["s"]


def _combined(tmp_path, csv):
    return _table(
        tmp_path,
        {"xDataSet": "x", "rowTitlesDataSet": "r", "dataSets": ["A"]},
        {"x": {"title": "X"}, "r": {"title": "R"}, "A": {"title": "A"}},
        csv,
    )


def test_combined_axes_x_is_measured_x(tmp_path):
    long = _combined(tmp_path, "a,1,5\nb,2,6\n").to_long_format()
    assert long["x"].tolist() == [1, 2]
    assert long["row_title"].tolist() == ["a", "b"]
    assert long["y"].tolist() == [5, 6]  # no measurement dropped
    assert "XData" not in long.columns


def test_plain_xy_columns(tmp_path):
    table = _table(
        tmp_path,
        {"xDataSet": "x", "dataSets": ["A"]},
        {"x": {"title": "X"}, "A": {"title": "A"}},
        "1,3\n2,5\n",
    )
    assert set(table.to_long_format().columns) == {
        "sheet_id", "x", "dataset", "col_uid", "y", "layout_inferred",
    }


def test_blank_cells_follow_keep_missing(tmp_path):
    table = _table(
        tmp_path,
        {"xDataSet": "x", "dataSets": ["A"]},
        {"x": {"title": "X"}, "A": {"title": "A"}},
        "1,\n2,5\n",
    )
    assert len(table.to_long_format()) == 1
    kept = table.to_long_format(keep_missing=True)
    assert len(kept) == 2
    assert math.isnan(kept["y"].iloc[0])


def test_layout_inferred_flag(tmp_path, sample_prism):
    inferred = next(iter(PrismParser(str(sample_prism)).parse().tables.values()))
    assert inferred.to_long_format()["layout_inferred"].all()
    exact = _table(
        tmp_path,
        {"xDataSet": "x", "dataSets": ["A"]},
        {"x": {"title": "X"}, "A": {"title": "A", "replicates": [{}, {}]}},
        "1,10,11\n2,12,13\n",
    )
    assert not exact.to_long_format()["layout_inferred"].any()


def test_all_table_classes_accept_keep_missing(tmp_path):
    grouped = _table(
        tmp_path,
        {"rowTitlesDataSet": "r", "dataSets": ["A", "B"]},
        {"r": {"title": "R"}, "A": {"title": "A"}, "B": {"title": "B"}},
        "g1,5,6\ng2,7,\n",
    )
    long = grouped.to_long_format(keep_missing=True)
    assert len(long) == 4
    assert long["group"].tolist() == long["row_title"].tolist()
    assert "x" not in long.columns
    assert len(grouped.to_long_format()) == 3
    one_way = _table(
        tmp_path,
        {"dataSets": ["A", "B"]},
        {"A": {"title": "A"}, "B": {"title": "B"}},
        "5,6\n7,\n",
    )
    assert len(one_way.to_long_format(keep_missing=True)) == 4
    assert len(one_way.to_long_format()) == 3


def test_blank_or_text_x_does_not_raise(tmp_path):
    table = _combined(tmp_path, "a,,5\nb,text,6\n")
    long = table.to_long_format()
    assert long["x"].notna().all() and long["y"].notna().all()
    assert len(table.to_long_format(keep_missing=True)) == 2
