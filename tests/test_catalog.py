import json

from lockin import scoring


def test_factor_weights_sum_to_one():
    assert abs(sum(f["weight"] for f in scoring.FACTORS) - 1.0) < 1e-9


def test_catalog_entries_are_valid_and_unique():
    services = scoring.load_catalog()["services"]
    ids = [s["id"] for s in services]
    assert len(ids) == len(set(ids))
    for s in services:
        assert s["category"] in scoring.CATEGORIES, s["id"]
        scoring.check_attributes(s["attributes"])
        assert s["basis"].strip(), f"{s['id']} needs a rationale"


def test_examples_are_valid():
    from lockin.validation import parse_architecture
    with open(scoring.DATA_FILE.parent / "examples.json", encoding="utf-8") as fh:
        for ex in json.load(fh)["examples"]:
            result = scoring.assess(parse_architecture(ex))
            assert result["overall"]["score"] is not None
