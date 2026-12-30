"""stewardiq-stewardos slice 8: GET /api/stewardship/review-queue against a database at Alembic head.

One database per module; every test re-seeds one item of each kind. Skipped without ARP_TEST_POSTGRES_DSN."""

from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, pool, text

from arp.api.auth import authorize, current_user
from arp.api.deps import get_engagement_store, get_stream_store
from arp.api.main import app
from arp.config import get_settings
from arp.core.auth import Principal
from arp.schemas.common import CompanyRef
from arp.schemas.portfolio import Holding, Portfolio, SecurityRef
from arp.stewardship.config_store import PolicyStore
from arp.storage.portfolio_store_factory import build_portfolio_store

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")

URL = "/api/stewardship/review-queue"
CLEAR = (
    "TRUNCATE vote_recommendation_events, vote_recommendations, vote_items, vote_meetings, holdings, security_resolutions, "
    "securities, portfolios, stw_client_exceptions, stw_validation_events, stw_evidence_assessments, stw_policy_activations, stw_policy_versions, "
    "stw_commitments, stw_activities, stw_objectives, stw_engagements, stw_companies CASCADE"
)
SEED = """
INSERT INTO stw_companies (company_id, source, name) VALUES ('TC1', 't', 'Test Corp');
INSERT INTO vote_meetings (meeting_id, source, company_id, issuer_name) VALUES ('M1', 't', 'TC1', 'Test Corp');
INSERT INTO vote_items (item_id, source, meeting_id, item_number, description)
  VALUES ('M1-6', 't', 'M1', '6', 'Approve Reverse Stock Split'), ('M1-7', 't', 'M1', '7', 'Other');
INSERT INTO vote_recommendations (rec_id, item_id, meeting_id, policy_version, item_kind, policy_direction, final_direction,
  status, trace, evaluated_by, override_by, override_reason, created_at, updated_at) VALUES
  ('vrec_6', 'M1-6', 'M1', 0, 'other', 'refer', 'against', 'override_requested', '[]', 'analyst2', 'analyst1', 'because', now(), '2026-12-10T10:00:00+00'),
  ('vrec_7', 'M1-7', 'M1', 0, 'other', 'refer', 'refer', 'refer', '[]', 'analyst2', NULL, NULL, now(), now());
INSERT INTO stw_engagements (engagement_id, source, company_id) VALUES ('e1', 't', 'TC1');
INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, recorded_by, status) VALUES ('cm1', 't', 'e1', 'Publish a target', 'analyst1', 'Broken');
INSERT INTO stw_client_exceptions (exception_id, source, client_id, client_name, legacy_company_id, exception_type, note, status, decision,
  extension_metadata, created_at) VALUES
  ('cexc_1', 'app', 'nordic', 'Nordic', :alpha, 'exclusion_list', 'n', 'open', 'pending', '{"created_by": "analyst1"}', '2026-12-11T10:00:00+00'),
  ('cexc_2', 'app', 'nordic', 'Nordic', :alpha, 'exclusion_list', 'n', 'active', 'adopt', '{"created_by": "analyst1"}', now());
"""


@pytest.fixture(scope="module")
def head_db():
    from arp.db.migrations import upgrade_head

    name = f"arp_rq_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        upgrade_head(dsn)
        yield dsn
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


@pytest.fixture
def db(head_db, monkeypatch, tmp_path):
    monkeypatch.setenv("ARP_POSTGRES_DSN", head_db)
    monkeypatch.setenv("ARP_STEWARDSHIP_STREAMS_DIR", str(tmp_path / "streams"))
    for cached in (get_settings, get_stream_store, get_engagement_store):
        cached.cache_clear()
    engine = create_engine(head_db, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.exec_driver_sql(CLEAR)
    store = build_portfolio_store(get_settings())
    alpha = store.save_company(CompanyRef(company_id="c_a", name="Alpha AG"))
    with engine.begin() as conn:
        conn.exec_driver_sql(SEED.replace("%", "%%").replace(":alpha", f"'{alpha}'"))
    store.save_security(SecurityRef(security_id="s_a", name="Alpha AG", asset_class="equity", currency="EUR", company_id="c_a"))
    store.save_portfolio(Portfolio(portfolio_id="p_n", name="p_n", tags=["client:nordic", "client_name:Nordic Sovereign"]))
    store.save_snapshot("p_n", "2026-06-30", [Holding(holder_id="p_n", security_id="s_a", as_of_date="2026-06-30", market_value_eur=5.0)])
    yield engine
    app.dependency_overrides.pop(current_user, None)
    app.dependency_overrides.pop(authorize, None)
    for cached in (get_settings, get_stream_store, get_engagement_store):
        cached.cache_clear()
    engine.dispose()


def _as(user: str, role: str) -> TestClient:
    principal = Principal(user_id=user, name=user, role=role)
    app.dependency_overrides[current_user] = lambda: principal
    app.dependency_overrides[authorize] = lambda: principal
    return TestClient(app)


def _stage_draft_and_version() -> None:
    from arp.stewardship.drafting import DraftStore

    dsn = get_settings().postgres_dsn
    DraftStore(dsn).save(
        {"draft_id": "drf_1", "company": "Test Corp", "theme": "climate", "type": "letter", "status": "draft", "created_by": "analyst1",
         "created_at": "2026-12-12T09:00:00+00:00", "history": [
             {"at": "2026-12-12T09:00:00+00:00", "by": "analyst1", "action": "created"},
             {"at": "2026-12-12T09:05:00+00:00", "by": "analyst3", "action": "edited"}]}  # fmt: skip
    )
    DraftStore(dsn).save(
        {"draft_id": "drf_2", "company": "Test Corp", "theme": "x", "type": "letter", "status": "approved", "created_by": "analyst1",
         "created_at": "2026-12-12T09:00:00+00:00", "history": []}  # fmt: skip
    )
    from arp.stewardship.sample import load_sample

    PolicyStore(dsn).save("voting_guidelines", _guidelines(), "n", "approver1", load_sample())


def _guidelines() -> dict:
    return PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", 0)


def test_one_item_of_each_kind_newest_first(db):
    _stage_draft_and_version()
    body = _as("approver2", "approver").get(URL).json()
    by_kind = {i["kind"]: i for i in body["items"]}
    assert sorted(by_kind) == ["client_exception", "guideline_version", "outreach_draft", "triage_item", "vote_override"]
    assert body["ballots"] == 2  # the override waits and so does the refer item
    assert body["to_decide"] == 1  # the refer item; the override is listed above
    override = by_kind["vote_override"]
    assert (override["ref"], override["title"], override["company"], override["staged_by"]) == (
        "vrec_6", "Item 6 Approve Reverse Stock Split: refer → against", "Test Corp", "analyst1")
    assert override["authors"] == ["analyst1", "analyst2"]
    draft = by_kind["outreach_draft"]
    assert (draft["ref"], draft["title"], draft["company"], draft["authors"]) == ("drf_1", "letter on climate", "Test Corp", ["analyst1", "analyst3"])
    version = by_kind["guideline_version"]
    assert (version["ref"], version["title"], version["staged_by"], version["authors"]) == ("1", "Voting guidelines version 1", "approver1", ["approver1"])
    exception = by_kind["client_exception"]
    assert (exception["ref"], exception["title"], exception["company"], exception["mandate_id"]) == (
        "cexc_1", "exclusion list · Nordic Sovereign", "Alpha AG", "nordic")
    triage = by_kind["triage_item"]
    assert (triage["title"], triage["category_label"], triage["staged_at"], triage["authors"]) == (
        "Broken commitment: Publish a target", "Broken commitment", None, ["analyst1"])
    stamps = [i["staged_at"] for i in body["items"] if i["staged_at"]]
    assert stamps == sorted(stamps, reverse=True)
    assert body["items"][-1]["kind"] == "triage_item"  # no staged_at: last


def test_an_activated_version_drops_out(db):
    _stage_draft_and_version()
    _as("approver2", "approver").post("/api/stewardship/policies/voting_guidelines/activate", json={"version": 1})
    kinds = [i["kind"] for i in _as("approver2", "approver").get(URL).json()["items"]]
    assert "guideline_version" not in kinds
