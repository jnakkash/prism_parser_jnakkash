from prism_extractor import PrismParser


def test_document_title_is_used_as_table_key(sample_prism):
    doc = PrismParser(str(sample_prism)).parse()
    assert list(doc.tables) == ["Demo measurements"]
