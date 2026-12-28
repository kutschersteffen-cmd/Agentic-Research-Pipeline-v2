"""Spec showcase-stewardship-fixes, PR B: engagement state, trigger scan and contacts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.auth import current_user
from arp.api.routers import engagement, stewardship
from arp.config import Settings
from arp.ingestion.registry import DocumentSourceRegistry
from arp.schemas.engagement import (
    Commitment,
    Contact,
    IssueStatus,
    MissingEvidence,
    log_commitment_verified,
)
from arp.stewardship.config_store import StreamStore
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore
from tests.conftest import PRINCIPAL

EVIDENCE_MSG = "Evidence is required to verify a commitment."
TODAY = datetime.now(UTC).date()
FUTURE = (TODAY + timedelta(days=30)).isoformat()
YESTERDAY = (TODAY - timedelta(days=1)).isoformat()


@pytest.fixture
def store(tmp_path, pg):
    s = EngagementStore(pg)
    s._test_streams_dir = tmp_path / "s"
    return s


def _client(store: EngagementStore, settings: Settings | None = None, registry=None) -> TestClient:
    app = FastAPI()
    app.include_router(engagement.router)
    app.include_router(stewardship.router)
    app.dependency_overrides[deps.get_engagement_store] = lambda: store
    app.dependency_overrides[deps.get_stream_store] = lambda: StreamStore(store._test_streams_dir)
    app.dependency_overrides[deps.settings_dep] = lambda: settings or Settings()
    app.dependency_overrides[deps.get_registry] = lambda: registry or DocumentSourceRegistry([])
    app.dependency_overrides[current_user] = lambda: PRINCIPAL
    return TestClient(app)


def _issue_with_commitment(client: TestClient, store: EngagementStore, company: str, target_date: str | None = None) -> tuple[str, str]:
    client.post("/api/engagement/records", json={"company_id": company, "name": company})
    issue_id = client.post(f"/api/engagement/records/{company}/issues?name={company}", json={"theme": "climate"}).json()["issue_id"]
    c = Commitment(text="Cut emissions", target_date=target_date, recorded_by=PRINCIPAL.name)
    store.add_commitment(company, issue_id, c)
    return issue_id, c.commitment_id


def _record(client, company):
    return client.get(f"/api/engagement/records/{company}").json()


def _issue(client, company, issue_id):
    return next(i for i in _record(client, company)["issues"] if i["issue_id"] == issue_id)


def _verify(store, company, issue_id, commitment_id, evidence=None):
    return log_commitment_verified(store, company, issue_id, commitment_id, PRINCIPAL.name, evidence)


# --- G5: evidence on verify (AC-72..79) ---


@pytest.mark.parametrize("evidence", ["  ", ""])
def test_blank_evidence_is_refused_and_nothing_changes(store, evidence):  # AC-72, 73, 74
    client = _client(store)
    issue_id, cid = _issue_with_commitment(client, store, "C72")
    with pytest.raises(MissingEvidence, match=EVIDENCE_MSG):
        _verify(store, "C72", issue_id, cid, evidence)
    issue = _issue(client, "C72", issue_id)
    assert issue["commitments"][0]["status"] == "open" and issue["status"] == "open"


def test_missing_evidence_is_refused_before_the_target_date(store):  # AC-75, 76
    client = _client(store)
    issue_id, cid = _issue_with_commitment(client, store, "C75", FUTURE)
    with pytest.raises(MissingEvidence, match=EVIDENCE_MSG):
        _verify(store, "C75", issue_id, cid)


def test_evidence_is_stored_on_verify(store):  # AC-77
    client = _client(store)
    issue_id, cid = _issue_with_commitment(client, store, "C77", FUTURE)
    _verify(store, "C77", issue_id, cid, "Board minutes 2026-11-01, p. 3")
    [c] = _issue(client, "C77", issue_id)["commitments"]
    assert (c["status"], c["evidence"]) == ("verified", "Board minutes 2026-11-01, p. 3")


@pytest.mark.parametrize("target_date", [None, YESTERDAY], ids=["undated", "due"])
def test_missing_evidence_passes_when_due_or_undated(store, target_date):  # AC-78, 79 (must not change)
    client = _client(store)
    issue_id, cid = _issue_with_commitment(client, store, "C78", target_date)
    _verify(store, "C78", issue_id, cid)
    assert _issue(client, "C78", issue_id)["commitments"][0]["status"] == "verified"


# --- G5: escalation of a resolved or closed issue (AC-88..91) ---


@pytest.mark.parametrize("status", ["resolved", "closed"])
def test_resolved_or_closed_issue_cannot_be_escalated(store, status):  # AC-88, 89, 90
    client = _client(store)
    company = f"E{status}"
    issue_id, _ = _issue_with_commitment(client, store, company)
    store.set_issue_status(company, issue_id, IssueStatus(status))
    before = _issue(client, company, issue_id)
    res = client.post(
        f"/api/engagement/records/{company}/issues/{issue_id}/escalate",
        json={"stage": "written_escalation_to_board", "reason": ""},
    )
    assert (res.status_code, res.json()["detail"]) == (409, "A resolved or closed issue cannot be escalated.")
    after = _issue(client, company, issue_id)
    assert after["escalation_stage"] == before["escalation_stage"]
    assert len(after["escalation_history"]) == len(before["escalation_history"])


def test_open_issue_can_still_be_escalated(store):  # AC-91 (must not change)
    client = _client(store)
    issue_id, _ = _issue_with_commitment(client, store, "E91")
    res = client.post(
        f"/api/engagement/records/E91/issues/{issue_id}/escalate", json={"stage": "written_escalation_to_board", "reason": ""}
    )
    assert res.status_code == 200
    assert _issue(client, "E91", issue_id)["escalation_stage"] == "written_escalation_to_board"


# --- G6: signals for companies not in the list (AC-106..109) ---


def _scan(client, signal_ids):
    return client.post(
        "/api/engagement/trigger-scan",
        json={
            "companies": [{"company_id": "C1", "name": "Acme"}],
            "signals": [{"company_id": c, "theme": "climate"} for c in signal_ids],
        },
    )


def test_scan_reports_unlisted_signals(store):  # AC-106, 107, 108, 109
    client = _client(store)
    res = _scan(client, ["C2"])
    assert res.status_code == 200
    assert not [e for e in res.json()["events"] if e["company_id"] == "C2"]
    assert res.json()["unlisted_signals"] == {"count": 1, "company_ids": ["C2"]}
    assert client.get("/api/engagement/records/C2").status_code == 404
    assert _scan(client, ["C1"]).json()["unlisted_signals"] == {"count": 0, "company_ids": []}
    assert _scan(client, ["C3", "C2", "C2"]).json()["unlisted_signals"] == {"count": 3, "company_ids": ["C2", "C3"]}


# --- G13: contact email (AC-147..151) ---

BAD_EMAIL = "Enter a valid email address, or leave it empty."


def test_contact_email_is_checked(store):  # AC-147, 148, 149, 150
    client = _client(store)
    client.post("/api/engagement/records", json={"company_id": "K", "name": "K"})
    url = "/api/engagement/records/K/contacts"
    for email in ["not-an-email", "a@b", "a b@c.de"]:
        res = client.post(url, json={"name": "A", "role": "IR", "email": email})
        assert (res.status_code, res.json()["detail"]) == (422, BAD_EMAIL), email
    assert _record(client, "K")["contacts"] == []
    for email in ["a@example.org", None, ""]:
        assert client.post(url, json={"name": "A", "role": "IR", "email": email}).status_code == 200
    assert len(_record(client, "K")["contacts"]) == 3


def test_stored_contact_with_a_bad_email_still_loads(store):  # AC-151 (must not change)
    store.get_or_create("K", "K")
    store.add_contact("K", Contact(name="A", role="IR", email="not-an-email"))
    res = _client(store).get("/api/engagement/records/K")
    assert res.status_code == 200 and res.json()["contacts"][0]["email"] == "not-an-email"
