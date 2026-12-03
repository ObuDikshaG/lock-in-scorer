import pytest

from lockin import scoring
from lockin.validation import ValidationError, parse_architecture


def run(services, name="Test", provider="Other"):
    return scoring.assess(parse_architecture({"name": name, "provider": provider, "services": services}))


def ids(*names):
    return [{"service_id": n} for n in names]


def custom(name, levels, category="database"):
    attrs = {f["attribute"]: f["options"][lv]["value"] for f, lv in zip(scoring.FACTORS, levels)}
    return {"name": name, "category": category, "attributes": attrs}


@pytest.mark.parametrize("score,label", [
    (0, "Low"), (30, "Low"), (30.4, "Low"), (30.5, "Medium"), (31, "Medium"),
    (60, "Medium"), (60.4, "Medium"), (60.5, "High"), (61, "High"), (100, "High"), (None, "Not assessable"),
])
def test_classification_boundaries(score, label):
    assert scoring.classify(score) == label


def test_extreme_scores():
    assert run([custom("Zero", [0] * 6)])["overall"]["score"] == 0.0
    assert run([custom("Max", [2] * 6)])["overall"]["score"] == 100.0


def test_documented_worked_example():
    # Same numbers as the methodology page: 0.5, 1, 0.5, 0.5, 1, 0.5 -> 67.5
    assert scoring.score_attributes(custom("X", [1, 2, 1, 1, 2, 1])["attributes"])[0] == pytest.approx(67.5)


def test_deterministic():
    services = ids("aws-lambda", "aws-dynamodb", "nginx")
    assert run(services) == run(services)


def test_provider_does_not_change_score():
    services = ids("azure-postgresql", "aws-s3")
    assert run(services, provider="Microsoft Azure")["overall"]["score"] == run(services, provider="Google Cloud")["overall"]["score"]


def test_vendor_services_are_not_automatically_high_risk():
    for sid in ("azure-postgresql", "azure-aks", "azure-app-service", "aws-s3", "aws-eks", "gcp-cloud-run"):
        assert run(ids(sid))["overall"]["classification"] == "Low", sid
    assert run(ids("azure-aks", "azure-postgresql", "azure-app-service"))["overall"]["classification"] == "Low"


def test_proprietary_services_are_high_risk():
    for sid in ("azure-cosmos-db", "aws-dynamodb", "gcp-firestore"):
        assert run(ids(sid))["overall"]["classification"] == "High", sid


def test_unknown_service_is_flagged_not_scored():
    r = run(ids("nginx") + [{"name": "Mystery Platform", "category": "database"}])
    assert [u["name"] for u in r["unassessed"]] == ["Mystery Platform"]
    assert [s["name"] for s in r["services"]] == ["NGINX (self-managed)"]
    assert r["overall"]["coverage"] == {"rated": 1, "total": 2, "percent": 50}
    rng = r["overall"]["range_if_unassessed"]
    assert rng["min"] <= r["overall"]["score"] <= rng["max"]
    assert any("manually" in rec["title"] for rec in r["recommendations"])


def test_only_unknown_services_gives_no_score():
    r = run([{"name": "Mystery Platform"}])
    assert r["overall"]["score"] is None
    assert r["overall"]["classification"] == "Not assessable"


def test_contributions_add_up_to_overall_score():
    r = run(ids("aws-lambda", "aws-dynamodb", "azure-postgresql", "aws-cloudwatch", "nginx"))
    total = sum(s["contribution"] for s in r["services"])
    assert total == pytest.approx(r["overall"]["score"], abs=0.3)  # outputs are rounded to 1 decimal
    assert sum(f["contribution"] for f in r["factor_breakdown"]) == pytest.approx(r["overall"]["score"], abs=0.3)


def test_catalog_name_and_alias_matching():
    r = run([{"name": "amazon s3"}, {"name": "CosmosDB"}])
    assert {s["id"] for s in r["services"]} == {"aws-s3", "azure-cosmos-db"}
    assert r["unassessed"] == []


def test_declared_custom_service_is_scored_and_labelled():
    r = run([custom("Home-grown DB", [2, 2, 2, 2, 2, 2])])
    assert r["services"][0]["source"] == "user_declared"
    assert r["overall"]["classification"] == "High"


def test_high_risk_recommendation_suggests_lower_risk_catalog_options():
    r = run(ids("aws-dynamodb"))
    rec = next(x for x in r["recommendations"] if x["priority"] == "high")
    assert "DynamoDB" in rec["title"] and "PostgreSQL" in rec["detail"]


def test_duplicates_are_ignored():
    assert len(run(ids("aws-s3", "aws-s3") + [{"name": "Amazon S3 "}, {"name": "x"}, {"name": "X"}])["services"]) >= 1
    assert len(parse_architecture({"name": "a", "services": ids("aws-s3", "aws-s3")})["services"]) == 1


def test_compare():
    a = run(ids("azure-aks", "azure-postgresql"), name="Portable")
    b = run(ids("aws-lambda", "aws-dynamodb"), name="Native")
    c = scoring.compare(a, b)
    assert c["lower_risk"] == "a" and c["score_delta"] > 0 and "Portable" in c["summary"]
    assert scoring.compare(a, a)["lower_risk"] == "tie"


@pytest.mark.parametrize("payload", [
    None, [], {}, {"name": "", "services": ids("aws-s3")}, {"name": "x"}, {"name": "x", "services": []},
    {"name": "x", "services": [{"service_id": "nope"}]}, {"name": "x", "services": ["aws-s3"]},
    {"name": "x" * 81, "services": ids("aws-s3")}, {"name": "x", "provider": "Mars", "services": ids("aws-s3")},
    {"name": "x", "services": [{"name": "y", "category": "bogus"}]},
    {"name": "x", "services": [{"name": "y", "attributes": {"data_portability": "open_format"}}]},
    {"name": "x", "services": [{"name": "y"}] * 1 + [{"name": str(i)} for i in range(70)]},
])
def test_invalid_input_rejected(payload):
    with pytest.raises(ValidationError):
        parse_architecture(payload)
