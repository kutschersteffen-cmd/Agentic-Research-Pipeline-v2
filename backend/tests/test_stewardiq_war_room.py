"""stewardiq-issuer-war-room-design: the Issuer War-Room API, history, brief and demo seed.

Each test gets its own database at Alembic head on ARP_TEST_POSTGRES_DSN's server (the `0004` tables are not in
the shared test schema). Skipped without ARP_TEST_POSTGRES_DSN, except the repo-fact rows.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine, make_url, pool, text

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
needs_pg = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
BASE = "/api/stewardship/issuers"


@pytest.fixture
def db(monkeypatch):
    """A new database at Alembic head, also the app's DSN. Dropped afterwards."""
    from arp.api.deps import get_engagement_store, get_portfolio_store, get_stream_store
    from arp.config import get_settings
    from arp.db.migrations import alembic_config

    def clear_caches():  # the routes cache stores built on this throwaway database
        get_settings.cache_clear()
        get_engagement_store.cache_clear()
        get_portfolio_store.cache_clear()
        get_stream_store.cache_clear()

    name = f"arp_wr_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        command.upgrade(alembic_config(dsn), "head")
        monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
        clear_caches()
        yield dsn
    finally:
        clear_caches()
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def _sql(dsn: str, *statements: str, **params):
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            out = None
            for s in statements:
                out = conn.execute(text(s), params)
            return out.scalar() if out is not None and out.returns_rows else None
    finally:
        engine.dispose()


def _company(dsn: str, name: str = "Test Issuer X", sector: str = "Power & Utilities", isin: str | None = "DE000TEST0001"):
    cuuid = _sql(dsn, "INSERT INTO companies (name, sector, country) VALUES (:n, :s, 'DE') RETURNING id", n=name, s=sector)
    if isin:
        _sql(dsn, "INSERT INTO company_identifiers (company_id, scheme, value) VALUES (:u, 'ISIN', :i)", u=cuuid, i=isin)
    return str(cuuid)


def _engagement(dsn: str, eid: str, stw: str, cuuid: str | None = None, **cols):
    _sql(dsn, "INSERT INTO stw_companies (source, company_id, name) VALUES ('test', :c, :c) ON CONFLICT DO NOTHING", c=stw)
    extra = "".join(f", {k}" for k in cols)
    vals = "".join(f", :{k}" for k in cols)
    _sql(dsn, f"INSERT INTO stw_engagements (source, engagement_id, company_id, company_uuid{extra}) VALUES ('test', :e, :c, :u{vals})",
         e=eid, c=stw, u=cuuid, **cols)


@pytest.fixture
def client():
    from arp.api.main import app

    return TestClient(app, client=("127.0.0.1", 5000))


def _wr(client, cuuid: str) -> dict:
    r = client.get(f"{BASE}/{cuuid}/warroom")
    assert r.status_code == 200, r.text
    return r.json()


@needs_pg
def test_ac_1_2_bad_and_unknown_uuid(db, client):
    assert client.get(f"{BASE}/not-a-uuid/warroom").json() == {"detail": "company_uuid must be a UUID"}
    u = str(uuid.uuid4())
    r = client.get(f"{BASE}/{u}/warroom")
    assert (r.status_code, r.json()) == (404, {"detail": f"Unknown company {u}"})


@needs_pg
def test_ac_3_4_5_36_empty_issuer(db, client):
    w = _wr(client, x := _company(db))
    assert all(w[k] == [] for k in ("engagements", "objectives", "programme_assessments", "voice_assessments", "votes"))
    assert w["watchdog"]["counts"] == {"total": 0, "open": 0, "fulfilled": 0, "broken": 0}
    assert [p["programme_id"] for p in w["programmes"]] == [
        "ai", "climate", "governance", "nature", "norm_violations", "supply_chain"]
    assert {(p["status"], p["objective_count"]) for p in w["programmes"]} == {("none", 0)}
    assert (w["issuer_name"], w["country"], w["identifiers"], w["company_uuid"]) == (
        "Test Issuer X", "DE", {"ISIN": "DE000TEST0001"}, x)


@needs_pg
def test_ac_6_7_8_engagement_links(db, client):
    x, y = _company(db), _company(db, "Other Co", isin=None)
    _engagement(db, "e1", "isin_DE000TEST0001")
    _sql(db, "INSERT INTO stw_companies (source, company_id, name, company_uuid) VALUES ('test', 'acme', 'Acme', :u)", u=x)
    _engagement(db, "e2", "acme")
    _engagement(db, "e3", "other", cuuid=y)
    assert [e["engagement_id"] for e in _wr(client, x)["engagements"]] == ["e1", "e2"]


@needs_pg
def test_ac_9_role_cap(db, client):
    x = _company(db)
    _engagement(db, "e1", "isin_DE000TEST0001", collaboration_mode="Collaborative", coalition_role="Passive Signatory")
    e = _wr(client, x)["engagements"][0]
    assert (e["voice_eligible"], e["max_allowed_influence"], e["coalition_role"]) == (True, 2, "Passive Signatory")


def _objective(dsn, oid="o1", eid="e1", programme="climate"):
    _sql(dsn, "INSERT INTO stw_objectives (source, objective_id, engagement_id, programme_id) VALUES ('test', :o, :e, :p)",
         o=oid, e=eid, p=programme)


def _event(dsn, cuuid, eid, programme, action, at, exit_code=None):
    _sql(dsn, "INSERT INTO stw_programme_lifecycle_events (lifecycle_event_id, company_uuid, programme_id, action, "
              "exit_reason_code, actor_id, effective_at) VALUES (:i, :u, :p, :a, :x, 'alice', :t)",
         i=eid, u=cuuid, p=programme, a=action, x=exit_code, t=at)


@needs_pg
def test_ac_10_11_12_programme_status(db, client):
    x = _company(db)
    _engagement(db, "e1", "isin_DE000TEST0001")
    _objective(db)
    status = {p["programme_id"]: (p["status"], p["objective_count"]) for p in _wr(client, x)["programmes"]}
    assert status["climate"] == ("enrolled", 1)
    assert {v[0] for k, v in status.items() if k != "climate"} == {"none"}
    _event(db, x, "l1", "climate", "INCLUDE", "2026-01-01")
    _event(db, x, "l2", "climate", "TERMINATE", "2026-06-01", "objectives_met")
    _event(db, x, "l3", "nature", "PROPOSE", "2026-02-01")
    status = {p["programme_id"]: p["status"] for p in _wr(client, x)["programmes"]}
    assert (status["climate"], status["nature"]) == ("exited", "proposed")


@needs_pg
def test_ac_13_watchdog_counts(db, client):
    x = _company(db)
    _engagement(db, "e1", "isin_DE000TEST0001")
    for i, s in enumerate(("open", "Monitoring", "Fulfilled", "verified", "Broken", "missed", "Withdrawn")):
        _sql(db, "INSERT INTO stw_commitments (source, commitment_id, engagement_id, text, status) VALUES ('test', :c, 'e1', 't', :s)",
             c=f"c{i}", s=s)
    assert _wr(client, x)["watchdog"]["counts"] == {"total": 7, "open": 2, "fulfilled": 2, "broken": 2}


@needs_pg
def test_ac_14_latest_programme_assessment(db, client):
    x = _company(db)
    _sql(db, "INSERT INTO stw_programme_expectations (expectation_id, programme_id, title, expectation_rule) "
             "VALUES ('x1', 'climate', 'Target', 'has a target')")
    for aid, st, at in (("a1", "Gap", "2026-01-01"), ("a2", "Met", "2026-05-01")):
        _sql(db, "INSERT INTO stw_programme_assessments (assessment_id, company_uuid, expectation_id, status, "
                 "assessed_at, assessed_by) VALUES (:a, :u, 'x1', :s, :t, 'alice')", a=aid, u=x, s=st, t=at)
    pa = _wr(client, x)["programme_assessments"]
    assert [(a["status"], a["programme_id"]) for a in pa] == [("Met", "climate")]


def _voice(dsn, date="2026-05-02"):
    _sql(dsn, "INSERT INTO stw_evidence_assessments (assessment_id, objective_id, engagement_id, assessment_date, "
              "assessed_by, investor_described_outputs, verifiable_outcomes, external_confounders, "
              "supporting_artifact_ref, influence_level, influence_rationale, validation_status) VALUES ('v1', 'o1', "
              "'e1', :d, 'alice', 'out', 'outcome', 'market moved too', 'ref', 3, 'why', 'Pending Review')", d=date)


@needs_pg
def test_ac_15_voice_assessment(db, client):
    x = _company(db)
    _engagement(db, "e1", "isin_DE000TEST0001")
    _objective(db)
    _voice(db)
    v = _wr(client, x)["voice_assessments"]
    assert [(a["influence_level"], a["validation_required"], a["validation_status"], a["validator_name"]) for a in v] == [
        (3, True, "Pending Review", None)]


def _vote(dsn, oid="o1"):
    _sql(dsn, "INSERT INTO vote_meetings (source, meeting_id, isin, meeting_date) VALUES ('test', 'm1', 'DE000TEST0001', '2026-05-01')",
         "INSERT INTO vote_items (source, item_id, meeting_id, item_number, description) "
         "VALUES ('test', 'i1', 'm1', '3', 'Approve climate plan')",
         "INSERT INTO vote_decisions (source, decision_id, item_id, vote, against_management, decided_by) "
         "VALUES ('test', 'd1', 'i1', 'FOR', false, 'carol')")
    if oid:
        _sql(dsn, "INSERT INTO stw_objective_vote_links (objective_id, vote_item_id, link_type) "
                  "VALUES (:o, 'i1', 'alignment_check')", o=oid)


@needs_pg
def test_ac_16_votes_by_isin(db, client):
    x = _company(db)
    _engagement(db, "e1", "isin_DE000TEST0001")
    _objective(db)
    _vote(db)
    v = _wr(client, x)["votes"]
    assert [(i["item_number"], i["vote"], i["against_management"], i["linked_objective_ids"]) for i in v] == [
        ("3", "FOR", False, ["o1"])]


@needs_pg
def test_ac_17_18_19_issuer_list(db, client):
    assert client.get(BASE).json() == {"issuers": []}
    x = _company(db)
    z = _company(db, "Alpha Corp", isin=None)
    _company(db, "Nobody", isin=None)
    _engagement(db, "e1", "isin_DE000TEST0001")
    _engagement(db, "z1", "alpha", cuuid=z)
    _engagement(db, "z2", "alpha", cuuid=z)
    rows = client.get(BASE).json()["issuers"]
    assert [(r["name"], r["engagement_count"], r["company_uuid"]) for r in rows] == [
        ("Alpha Corp", 2, z), ("Test Issuer X", 1, x)]
    assert [r["name"] for r in client.get(BASE, params={"q": "alpha"}).json()["issuers"]] == ["Alpha Corp"]


@needs_pg
def test_ac_20_to_23_history(db, client):
    x = _company(db)
    _engagement(db, "e1", "isin_DE000TEST0001")
    _objective(db)
    _sql(db, "INSERT INTO stw_activities (source, activity_id, engagement_id, occurred_at, summary, logged_by) "
             "VALUES ('test', 'a1', 'e1', '2026-03-01', 'Call with CFO', 'bob')",
         "INSERT INTO stw_commitments (source, commitment_id, engagement_id, text, status, made_at) "
         "VALUES ('test', 'c1', 'e1', 'Publish SBTi target', 'open', '2026-04-01')")
    _vote(db)
    items = client.get(f"{BASE}/{x}/history").json()["items"]
    assert [(i["id"], i["kind"]) for i in items] == [("d1", "vote"), ("c1", "commitment"), ("a1", "dialogue")]
    [c] = client.get(f"{BASE}/{x}/history", params={"kind": "commitment"}).json()["items"]
    assert c["summary"] == "open: Publish SBTi target" and c["occurred_at"].startswith("2026-04-01")
    [v] = client.get(f"{BASE}/{x}/history", params={"kind": "vote"}).json()["items"]
    assert v["summary"] == "Item 3: Approve climate plan (FOR)"
    r = client.get(f"{BASE}/{x}/history", params={"kind": "escalation"})
    assert (r.status_code, r.json()["detail"]) == (422, "kind must be one of: all, dialogue, commitment, vote")


@needs_pg
def test_ac_24_25_37_38_brief(db, client):
    x = _company(db)
    lines = client.get(f"{BASE}/{x}/brief").text.splitlines()
    assert (lines[2], lines[4], lines[5]) == (
        "Programmes enrolled: none", "Commitments: 0 open, 0 fulfilled, 0 broken", "Latest VOICE assessment: none")
    _engagement(db, "e1", "isin_DE000TEST0001")
    _objective(db)
    _voice(db)
    r = client.get(f"{BASE}/{x}/brief")
    assert r.headers["content-type"].startswith("text/markdown")
    lines = r.text.splitlines()
    assert lines[0] == "# PM brief: Test Issuer X"
    assert lines[2] == "Programmes enrolled: Climate"
    assert lines[5] == "Latest VOICE assessment: L3 Pending Review (2026-05-02)"
    assert len(lines) == 8


@needs_pg
def test_ac_26_27_sector_barriers(db, client):
    b = _wr(client, _company(db))["sector_barriers"]
    assert b["sector"] == "Power & Utilities" and b["barriers"]
    assert {i["sector"] for i in b["barriers"]} == {"Power & Utilities"}
    assert {i["region"] for i in b["barriers"]} <= {"EU", "US", "China"}
    assert {i["rating"] for i in b["barriers"]} <= {"H", "M", "L"}
    assert _wr(client, _company(db, "Soft", "Software", isin=None))["sector_barriers"] == {"sector": None, "barriers": []}


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v)


# --- company-page AC-20 to AC-25, AC-53: the shareholder meetings with our votes ---


def _meeting(dsn, mid, cuuid, date, source="vds", kind="Annual"):
    _sql(dsn, "INSERT INTO vote_meetings (source, meeting_id, company_uuid, meeting_date, meeting_type) VALUES (:s, :m, :u, :d, :k)",
         s=source, m=mid, u=cuuid, d=date, k=kind)


def _item(dsn, mid, number, *votes, management="FOR"):
    """An item and one decision per vote: (vote, against_management, rationale)."""
    item = f"{mid}-{number}"
    _sql(dsn, "INSERT INTO vote_items (source, item_id, meeting_id, item_number, description, management_recommendation) "
         "VALUES ('test', :i, :m, :n, 'Resolution', :r)", i=item, m=mid, n=number, r=management)
    for k, (vote, against, why) in enumerate(votes):
        _sql(dsn, "INSERT INTO vote_decisions (source, decision_id, item_id, vote, against_management, rationale) "
             "VALUES ('test', :d, :i, :v, :a, :w)", d=f"{item}-{k}", i=item, v=vote, a=against, w=why)


def _meetings(client, cuuid) -> list[dict]:
    r = client.get(f"{BASE}/{cuuid}/meetings")
    assert r.status_code == 200, r.text
    return r.json()["meetings"]


@needs_pg
def test_own_votes_replace_a_fund_filing_of_the_same_date(db, client):
    x = _company(db)
    _meeting(db, "own", x, "2026-05-20")
    _item(db, "own", "1", ("FOR", False, None))
    _item(db, "own", "2", ("AGAINST", True, "Too few women on the board"))
    _meeting(db, "fund", x, "2026-05-20", source="npx_urth_demo", kind=None)
    _meeting(db, "fund-older", x, "2025-05-21", source="npx_urth_demo", kind=None)
    _meeting(db, "undated", x, None)
    found = _meetings(client, x)
    assert [(m["meeting_id"], m["source"], len(m["items"])) for m in found] == [
        ("own", "vds", 2), ("fund-older", "npx_urth_demo", 0), ("undated", "vds", 0)]
    assert found[0]["items"][1] == {
        "item_number": "2", "description": "Resolution", "proponent": None, "management_recommendation": "FOR",
        "vote": "AGAINST", "against_management": True, "rationale": "Too few women on the board"}


@needs_pg
def test_two_own_meetings_on_one_date_both_stay(db, client):
    x = _company(db)
    _meeting(db, "annual", x, "2026-05-20")
    _meeting(db, "special", x, "2026-05-20", kind="Special")
    assert [m["meeting_type"] for m in _meetings(client, x)] == ["Annual", "Special"]


@needs_pg
def test_items_come_in_natural_order_with_one_vote_each(db, client):
    x = _company(db)
    _meeting(db, "m", x, "2026-05-20")
    _item(db, "m", "10", ("FOR", False, None), ("AGAINST", True, "Second fund"))
    _item(db, "m", "2")
    _item(db, "m", "1a", ("FOR", None, None), ("FOR", None, "Same vote"))
    items = _meetings(client, x)[0]["items"]
    assert [(i["item_number"], i["vote"], i["against_management"], i["rationale"]) for i in items] == [
        ("1a", "FOR", False, "Same vote"), ("2", None, False, None), ("10", "split", True, "Second fund")]


@needs_pg
def test_bad_and_unknown_company(db, client):
    assert client.get(f"{BASE}/not-a-uuid/meetings").status_code == 422
    assert client.get(f"{BASE}/{uuid.uuid4()}/meetings").status_code == 404
    assert _meetings(client, _company(db)) == []


@needs_pg
def test_an_engagement_says_why_and_its_activities_name_it(db, client):
    x = _company(db)
    _engagement(db, "e1", "isin_DE000TEST0001", source_detail="Votes against", milestone_stage="raised", severity="high")
    _sql(db, "INSERT INTO stw_activities (source, activity_id, engagement_id, summary) VALUES ('test', 'a1', 'e1', 'Call')")
    _sql(db, "INSERT INTO stw_commitments (source, commitment_id, engagement_id, text, status) VALUES ('test', 'c1', 'e1', 'T', 'open')")
    engagement = client.get(f"{BASE}/{x}/warroom").json()["engagements"][0]
    assert (engagement["reason"], engagement["stage"], engagement["priority"]) == ("Votes against", "raised", "high")
    items = {i["id"]: i for i in client.get(f"{BASE}/{x}/history").json()["items"]}
    assert items["a1"]["engagement_id"] == "e1"
    assert "engagement_id" not in items["c1"]


@needs_pg
def test_ac_32_no_removed_feature_keys(db, client):
    x = _company(db)
    _engagement(db, "e1", "isin_DE000TEST0001")
    _objective(db)
    _voice(db)
    _vote(db)
    bad = [k for k in _keys(_wr(client, x)) if any(w in k.lower() for w in ("escalation", "tier", "override"))]
    assert bad == []


@needs_pg
def test_ac_34_seed_twice(db):
    for _ in range(2):
        out = subprocess.run([sys.executable, "scripts/seed_war_room_demo.py", "--dsn", db], cwd=BACKEND,
                             capture_output=True, text=True, check=True).stdout
        assert out.strip() == "seeded 2 issuers"
    assert _sql(db, "SELECT count(*) FROM stw_engagements WHERE source = 'war_room_demo'") == 2
    assert _sql(db, "SELECT count(*) FROM companies WHERE name IN ('RWE AG', 'BASF SE')") == 2


@needs_pg
def test_seed_keeps_engagement_records_readable(db, client):
    """The seeded objectives and commitments fit the engagement record model, so the worklist and the
    engagement records still answer after the demo seed (a seed without objective_type made both 500)."""
    subprocess.run([sys.executable, "scripts/seed_war_room_demo.py", "--dsn", db], cwd=BACKEND, check=True,
                   capture_output=True)
    assert client.get("/api/stewardship/worklist").status_code == 200
    assert client.get("/api/engagement/records").status_code == 200
    from arp.storage.postgres_engagement_store import PostgresEngagementStore

    # the store on this test's database, which the endpoint's store may not be after other suites ran
    assert "wrdemo_rwe" in {r.company_id for r in PostgresEngagementStore(db).list_all()}


def test_ac_33_no_removed_feature_words():
    files = ["backend/arp/domains/stewardiq/war_room.py", "backend/arp/api/routers/stewardship_war_room.py",
             "frontend/src/features/stewardiq/IssuerWarRoom.tsx"]
    r = subprocess.run(["git", "grep", "-n", "-i", "-E", "escalation|coverage_tier|override", "--", *files], cwd=REPO,
                       capture_output=True, text=True)
    assert r.returncode == 1, r.stdout


def test_ac_42_only_get_routes():
    from arp.api.main import app

    paths = {p: ops for p, ops in app.openapi()["paths"].items() if p.startswith(BASE)}
    assert len(paths) == 7  # with `stewardship` of spec company-stewardship-page and `company-360` of spec company-360
    assert {m for ops in paths.values() for m in ops} == {"get"}


def test_ac_35_needs_a_token(tmp_path, monkeypatch):
    from arp.api.auth import authorize, current_user
    from arp.api.main import app
    from arp.config import get_settings

    users = tmp_path / "users.json"
    users.write_text(json.dumps({"users": [{"token": "tok", "user_id": "v", "name": "V", "role": "viewer"}]}))
    monkeypatch.setenv("ARP_AUTH_MODE", "local")
    monkeypatch.setenv("ARP_SANDBOX_SHARED_SECRET", "s")
    monkeypatch.setenv("ARP_USERS_FILE", str(users))
    get_settings.cache_clear()
    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides.pop(current_user, None)
    try:
        r = TestClient(app).get(BASE)
        assert (r.status_code, r.json()["detail"]) == (401, "Missing or invalid bearer token")
    finally:
        get_settings.cache_clear()


# --- company-page slice 4: start an engagement from the company page (AC-30..AC-33, AC-65) ---

def _start(client, ref: str, **body):
    return client.post(f"/api/engagement/companies/{ref}/issues", json={"theme": "Pay", "reason": "r", "severity": "high"} | body)


@needs_pg
@pytest.mark.parametrize("isin", ["DE000TEST0001", None])
def test_started_engagement_shows_in_the_war_room_and_the_ledger(db, client, isin):  # AC-30, AC-31
    company = _company(db, isin=isin)
    started = _start(client, company)
    assert started.status_code == 201
    (row,) = client.get(f"{BASE}/{company}/warroom").json()["engagements"]
    assert (row["engagement_id"], row["theme"], row["reason"], row["priority"]) == (started.json()["engagement_id"], "Pay", "r", "high")
    listed = client.get(f"/api/companies/{company}/ledger?tab=stewardship").json()["content"]["engagements"]
    assert [e["theme"] for e in listed] == ["Pay"]
    assert _sql(db, "SELECT company_id FROM stw_companies WHERE company_uuid = :u", u=company) == (f"isin_{isin}" if isin else company)


@needs_pg
@pytest.mark.parametrize("stored, linked", [("acme", True), ("isin_DE000TEST0001", False)])
def test_started_engagement_uses_the_stewardship_company_that_is_there(db, client, stored, linked):  # AC-32
    company = _company(db)
    _sql(db, "INSERT INTO stw_companies (source, company_id, name, company_uuid) VALUES ('test', :c, 'Acme', :u)", c=stored, u=company if linked else None)
    assert _start(client, company).status_code == 201
    assert _sql(db, "SELECT string_agg(company_id, ',') FROM stw_companies") == stored
    assert _sql(db, "SELECT company_id FROM stw_engagements") == stored


@needs_pg
def test_start_engagement_refusals(db, client, monkeypatch):  # AC-33
    from arp.api.auth import Principal, authorize, current_user
    from arp.api.main import app

    company = _company(db)
    assert _start(client, company, theme="  ").status_code == 422
    assert _start(client, "no-such-company").status_code == 404
    monkeypatch.delitem(app.dependency_overrides, authorize)
    monkeypatch.setitem(app.dependency_overrides, current_user, lambda: Principal(user_id="v", name="v", role="viewer"))
    assert _start(client, company).status_code == 403
    assert _sql(db, "SELECT count(*) FROM stw_engagements") == 0


# --- company-page slice 4: the fact sheet's stewardship part (AC-63) ---

def _sheet(client, company: str) -> list[str]:
    r = client.post("/api/reports/standard/company", json={"format": "xlsx", "scope": {"company": company}})
    assert r.status_code == 200, r.text
    return [str(c.value) for row in load_workbook(io.BytesIO(r.content)).active.iter_rows() for c in row if c.value is not None]


@needs_pg
def test_fact_sheet_counts_the_agm_once_and_names_the_last_contact(db, client):  # AC-63
    company = _company(db)
    _start(client, company)
    _meeting(db, "own", company, "2026-05-20")
    _item(db, "own", "1", ("FOR", False, None))
    _item(db, "own", "2", ("AGAINST", True, "Too few women on the board"))
    _meeting(db, "fund", company, "2026-05-20", source="npx_urth_demo", kind=None)
    _item(db, "fund", "1", ("FOR", False, None))
    cells = _sheet(client, company)
    assert "20 May 2026" in cells and "1 of 2 against management" in cells
    assert any(c.startswith("1 meeting in the votes data: 2 items, 1 against management") for c in cells)
    assert "Held in" not in cells and "Main risks" not in cells and "Transition" not in cells


@needs_pg
def test_filed_votes_of_the_index_fund_are_not_ours(db, client):
    company = _company(db)
    _meeting(db, "fund", company, "2025-05-21", source="npx_urth_demo")
    _item(db, "fund", "1", ("AGAINST", True, None))

    def shown() -> tuple:
        brief = client.get(f"{BASE}/{company}/brief").text.splitlines()[-1]
        history = client.get(f"{BASE}/{company}/history", params={"kind": "vote"}).json()["items"]
        return brief, [c for c in _sheet(client, company) if " in the votes data: " in c], len(history)

    assert shown() == ("Votes against management: 0 of 0", [], 0)
    _meeting(db, "own", company, "2026-05-20")
    _item(db, "own", "1", ("FOR", False, None))
    _item(db, "own", "2", ("AGAINST", True, None))
    assert shown() == ("Votes against management: 1 of 2", ["1 meeting in the votes data: 2 items, 1 against management (50.0 %)."], 2)
