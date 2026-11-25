from prism_extractor import PrismParser


def test_xy_and_replicate_labels_are_preserved(sample_prism):
    doc = PrismParser(str(sample_prism)).parse()
    table = doc.tables["Demo measurements"].data
    assert table.index.tolist() == [1, 2]
    assert list(table.columns) == [("Signal", "Rep_1"), ("Signal", "Rep_2")]
    assert table.to_numpy().tolist() == [[3, 4], [5, 6]]
