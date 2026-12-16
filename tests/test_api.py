"""HTTP-level tests for the Flask API."""
import pytest


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.get_json()["status"] == "healthy"


def test_index_serves_ui(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"<html" in res.data.lower()


def test_rules(client):
    rules = client.get("/api/rules").get_json()
    assert len(rules) == 10
    assert {"id", "diagnosis", "urgency", "conditions", "confidence", "action"} <= rules[0].keys()


def test_triage_matches_ui_contract(client):
    body = {
        "symptoms": {"chest_pain": True, "sweating": True, "dizziness": True, "fever": False},
        "vitals": {"heart_rate": 130},
        "history": {"history_of_heart_disease": True},
    }
    res = client.post("/api/triage", json=body)
    assert res.status_code == 200
    data = res.get_json()
    assert data["diagnosis"] == "Possible Heart Attack"
    assert data["urgency"] == "Critical"
    assert data["status"] == "match"
    assert any(alt["rule_id"] == "R04" for alt in data["alternatives"])
    assert data["why_explanation"] and data["how_explanation"] and data["disclaimer"]


def test_spo2_from_ui_is_used(client):
    # Regression: the old production server read "oxygen_level" and ignored the UI's "spo2".
    res = client.post("/api/triage", json={"symptoms": {"shortness_of_breath": True}, "vitals": {"spo2": 88}})
    assert res.get_json()["diagnosis"] == "Respiratory Distress"


def test_legacy_oxygen_level_key_still_accepted(client):
    res = client.post("/api/triage", json={"symptoms": {"shortness_of_breath": True}, "vitals": {"oxygen_level": "88"}})
    assert res.get_json()["diagnosis"] == "Respiratory Distress"


def test_no_match(client):
    data = client.post("/api/triage", json={"symptoms": {}}).get_json()
    assert data["status"] == "no_match"
    assert data["diagnosis"] == "No diagnosis"


def test_unknown_symptoms_are_ignored(client):
    res = client.post("/api/triage", json={"symptoms": {"rash": True}})
    assert res.status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        ["fever"],
        "fever",
        {"symptoms": ["fever", "cough"]},
        {"symptoms": {"fever": "yes"}},
        {"history": "asthma"},
        {"vitals": [1, 2]},
        {"vitals": {"heart_rate": 1000}},
        {"vitals": {"heart_rate": "fast"}},
        {"vitals": {"heart_rate": True}},
        {"vitals": {"heart_rate": 72.5}},
        {"vitals": {"spo2": 20}},
    ],
)
def test_malformed_bodies_return_400(client, body):
    res = client.post("/api/triage", json=body)
    assert res.status_code == 400
    assert "error" in res.get_json()


def test_non_json_body_returns_400(client):
    res = client.post("/api/triage", data="fever", content_type="text/plain")
    assert res.status_code == 400


def test_oversized_body_rejected(client):
    res = client.post("/api/triage", json={"symptoms": {"x" * 20000: True}})
    assert res.status_code == 413
    assert "error" in res.get_json()


def test_unknown_api_route_is_json_404(client):
    res = client.get("/api/nope")
    assert res.status_code == 404
    assert res.get_json()["error"]


def test_security_headers(client):
    res = client.get("/api/health")
    assert res.headers["X-Content-Type-Options"] == "nosniff"


def test_evaluation_explains_every_rule(client):
    data = client.post(
        "/api/triage", json={"symptoms": {"headache": True, "nausea": True, "fever": True}}
    ).get_json()
    rows = {row["rule_id"]: row for row in data["evaluation"]}
    assert len(rows) == 10
    # Migraine has both conditions but is blocked by fever.
    assert rows["R03"]["missing"] == [] and rows["R03"]["blocked_by"] == ["fever"]
    assert not rows["R03"]["fired"]
    # Meningitis is one condition short.
    assert rows["R08"]["missing"] == ["light_sensitivity"]


def test_static_assets_served(client):
    for path in ("/assets/app.js", "/assets/styles.css"):
        assert client.get(path).status_code == 200
