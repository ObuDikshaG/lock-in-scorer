import json

PAYLOAD = {"name": "Demo", "provider": "Microsoft Azure", "services": [{"service_id": "azure-postgresql"}, {"service_id": "aws-dynamodb"}]}


def test_pages_and_health(client):
    assert client.get("/").status_code == 200
    page = client.get("/methodology")
    assert page.status_code == 200 and b"Scoring methodology" in page.data
    assert client.get("/health").get_json()["status"] == "ok"


def test_catalog_endpoint(client):
    data = client.get("/api/catalog").get_json()
    assert len(data["services"]) >= 30 and len(data["factors"]) == 6 and "database" in data["categories"]


def test_assess_ok(client):
    r = client.post("/api/assess", json=PAYLOAD)
    assert r.status_code == 200
    body = r.get_json()
    assert body["overall"]["classification"] in ("Low", "Medium", "High") and len(body["services"]) == 2


def test_assess_validation_errors(client):
    r = client.post("/api/assess", json={"name": "", "services": []})
    assert r.status_code == 400 and r.get_json()["details"]
    assert client.post("/api/assess", data="not json", content_type="text/plain").status_code == 400
    assert client.post("/api/assess", data="{bad", content_type="application/json").status_code == 400


def test_json_errors_for_api_paths(client):
    assert client.get("/api/assess").status_code == 405
    r = client.get("/api/nothing")
    assert r.status_code == 404 and r.get_json()["error"]
    assert client.get("/nothing").status_code == 404


def test_oversized_body_rejected(client):
    big = {"name": "x" * 200_000, "services": []}
    assert client.post("/api/assess", json=big).status_code == 413


def test_compare(client):
    other = {"name": "Other", "provider": "Other", "services": [{"service_id": "nginx"}]}
    r = client.post("/api/compare", json={"a": PAYLOAD, "b": other})
    assert r.status_code == 200 and r.get_json()["comparison"]["lower_risk"] == "b"
    bad = client.post("/api/compare", json={"a": PAYLOAD, "b": {}})
    assert bad.status_code == 400 and any(d.startswith("Architecture B") for d in bad.get_json()["details"])


def test_report_html_is_escaped_attachment(client):
    evil = dict(PAYLOAD, name="<script>alert(1)</script>")
    r = client.post("/api/report", json=evil)
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    text = r.get_data(as_text=True)
    assert "<script>alert(1)</script>" not in text and "&lt;script&gt;" in text
    assert "Vendor lock-in assessment" in text


def test_report_json_and_bad_format(client):
    r = client.post("/api/report?format=json", json=PAYLOAD)
    assert r.status_code == 200 and json.loads(r.data)["application"] == "Demo"
    assert client.post("/api/report?format=pdf", json=PAYLOAD).status_code == 400


def test_security_headers(client):
    h = client.get("/").headers
    assert "default-src 'self'" in h["Content-Security-Policy"]
    assert h["X-Content-Type-Options"] == "nosniff" and h["X-Frame-Options"] == "DENY"


def test_examples_endpoint(client):
    assert len(client.get("/api/examples").get_json()["examples"]) == 3
