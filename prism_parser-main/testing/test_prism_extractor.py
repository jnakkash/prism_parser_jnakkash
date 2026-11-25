from prism_extractor import PrismParser


def test_prism_parser(sample_prism):
    parser = PrismParser(str(sample_prism))
    assert parser.get_summary() == {
        "tables": 1,
        "analyses": 0,
        "datasets": 1,
        "creator": "Synthetic fixture",
    }


def test_local_prism_compatibility(local_compat_prism):
    parser = PrismParser(str(local_compat_prism))
    document = parser.parse()
    assert set(document.tables) == {
        "Body weight", "GVHD Score", "Survival", "10% body weight loss",
    }
    assert len(document.analyses) == 2
