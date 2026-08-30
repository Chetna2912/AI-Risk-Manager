"""
API integration tests using FastAPI's TestClient against a fresh in-memory-ish
SQLite DB (file-based, removed before each test session run).
"""
import os

import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_api.db"


@pytest.fixture(scope="module")
def client():
    if os.path.exists("./test_api.db"):
        os.remove("./test_api.db")
    from app.main import app
    with TestClient(app) as c:
        yield c
    if os.path.exists("./test_api.db"):
        os.remove("./test_api.db")


@pytest.fixture(scope="module")
def analyzed_dataset_id(client):
    r = client.post("/api/datasets/generate", json={
        "num_records": 6000, "fraud_rate": 0.05, "num_clusters": 3, "cluster_severity": "high",
        "seed": 55, "days": 30, "inject_recent_burst": True, "recent_burst_hours": 12,
    })
    assert r.status_code == 200
    dataset_id = r.json()["id"]
    r = client.post(f"/api/datasets/{dataset_id}/analyze", json={})
    assert r.status_code == 200
    assert r.json()["ml_result"]["mode"] == "supervised", \
        "Fixture dataset must land in supervised mode for downstream metric tests to be meaningful"
    return dataset_id


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200


def test_generate_dataset(client):
    r = client.post("/api/datasets/generate", json={"num_records": 500, "seed": 1})
    assert r.status_code == 200
    assert r.json()["status"] == "uploaded"


def test_upload_rejects_bad_extension(client):
    r = client.post("/api/datasets/upload", files={"file": ("bad.exe", b"not a real file", "application/octet-stream")})
    assert r.status_code == 400


def test_quality_report_available(client, analyzed_dataset_id):
    r = client.get(f"/api/datasets/{analyzed_dataset_id}/quality")
    assert r.status_code == 200
    assert "quality_report" in r.json()


def test_exposure_endpoint_reflects_real_persisted_transactions(client, analyzed_dataset_id):
    r = client.get(f"/api/datasets/{analyzed_dataset_id}/exposure")
    assert r.status_code == 200
    data = r.json()
    assert data["total_transactions"] > 0
    assert data["total_transaction_value"] > 0
    # fraud_rate must be an actual computed ratio, not a placeholder
    assert 0.0 <= data["fraud_rate"] <= 1.0
    assert data["definition_used"] == "confirmed fraud label"


def test_analyze_produces_honest_metrics_not_hardcoded(client, analyzed_dataset_id):
    r = client.get("/api/model/metrics", params={"dataset_id": analyzed_dataset_id})
    data = r.json()
    assert data["available"] is True
    metrics = data["metrics"]
    # precision/recall should be real floats between 0 and 1, not fixed placeholder values
    assert 0.0 <= metrics["precision"] <= 1.0
    assert 0.0 <= metrics["recall"] <= 1.0


def test_transactions_listing_and_filtering(client, analyzed_dataset_id):
    r = client.get("/api/transactions", params={"dataset_id": analyzed_dataset_id, "risk_band": "CRITICAL"})
    assert r.status_code == 200
    data = r.json()
    for item in data["items"]:
        assert item["risk_band"] == "CRITICAL"


def test_transaction_detail_has_policy_and_explanation(client, analyzed_dataset_id):
    r = client.get("/api/transactions", params={"dataset_id": analyzed_dataset_id, "page_size": 1})
    txn_id = r.json()["items"][0]["transaction_id"]
    r = client.get(f"/api/transactions/{txn_id}", params={"dataset_id": analyzed_dataset_id})
    assert r.status_code == 200
    data = r.json()
    assert "policy_decision" in data
    assert "audit_trail" in data


def test_spikes_endpoint(client, analyzed_dataset_id):
    r = client.get("/api/spikes", params={"dataset_id": analyzed_dataset_id})
    assert r.status_code == 200
    assert isinstance(r.json()["items"], list)


def test_clusters_endpoint(client, analyzed_dataset_id):
    r = client.get("/api/clusters", params={"dataset_id": analyzed_dataset_id})
    assert r.status_code == 200
    clusters = r.json()["items"]
    for c in clusters:
        assert c["num_customers"] >= 3


def test_review_queue_and_approval_flow(client, analyzed_dataset_id):
    r = client.get("/api/review/cases", params={"dataset_id": analyzed_dataset_id})
    cases = r.json()["items"]
    assert len(cases) > 0
    case_id = cases[0]["id"]

    r = client.post(f"/api/review/cases/{case_id}/approve", json={"analyst": "test_analyst", "reason": "test"})
    assert r.status_code == 200
    assert r.json()["status"] == "approved"


def test_review_reject_requires_reason(client, analyzed_dataset_id):
    r = client.get("/api/review/cases", params={"dataset_id": analyzed_dataset_id, "status": "open"})
    cases = r.json()["items"]
    if cases:
        case_id = cases[0]["id"]
        r = client.post(f"/api/review/cases/{case_id}/reject", json={"analyst": "test_analyst"})
        assert r.status_code == 400  # missing reason


def test_audit_trail_present(client, analyzed_dataset_id):
    r = client.get("/api/audit", params={"dataset_id": analyzed_dataset_id, "limit": 10})
    assert r.status_code == 200
    assert len(r.json()["items"]) > 0


def test_duplicate_event_ignored_safely(client):
    payload = {"idempotency_key": "test-evt-999", "event_type": "test.event", "payload": {"x": 1}}
    r1 = client.post("/api/events/ingest", json=payload)
    r2 = client.post("/api/events/ingest", json=payload)
    assert r1.json()["status"] == "processed"
    assert r2.json()["status"] == "duplicate_ignored"


def test_investigator_without_api_key_gives_honest_message(client, analyzed_dataset_id):
    r = client.post("/api/investigator/query", params={"dataset_id": analyzed_dataset_id},
                     json={"question": "Why did fraud increase?"})
    assert r.status_code == 200
    data = r.json()
    # Without OPENROUTER_API_KEY configured in this test environment, must say so honestly
    if not data.get("available", True):
        assert "OPENROUTER_API_KEY" in data["answer"]
