"""Data Checks, slice 1 (spec data-checks): the rules with their skips, the stored result, the job, the endpoints."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from arp.api.auth import current_user
from arp.api.main import app
from arp.core.auth import Principal
from arp.db.engine import get_engine
from arp.domains.data_hub.checks import hits, page, run
from arp.domains.data_hub.ontology.check import check_ontology
from arp.platform.semantic.ontology import build_ontology
from tests.data_hub_helpers import SAP as SAP_ISIN
from tests.data_hub_helpers import SIEMENS as SIEMENS_ISIN
from tests.data_hub_helpers import data_hub, holdings_file
from tests.job_helpers import jobs, run_queued

ANA = Principal(user_id="ana", name="Ana", role="analyst", roles=["holdings_reader"])
READER = Principal(user_id="rea", name="Rea", role="viewer", roles=["holdings_reader"])
NO_HOLDINGS = Principal(user_id="nol", name="Nol", role="analyst")
CHECKS = "/api/data-hub/checks"
C1, C2, C3 = (str(uuid4()) for _ in range(3))
RULE_IDS = ["fact_has_source", "fact_unit_plain", "field_has_definition", "link_ends_exist", "company_has_official_id",
            "company_has_sector"]


def _sql(dsn: str, statement: str, **params):
    with get_engine(dsn).begin() as conn:
        return conn.execute(text(statement), params)


@pytest.fixture
def client(pg):
    app.dependency_overrides[current_user] = lambda: ANA
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)


def _as(who: Principal) -> None:
    app.dependency_overrides[current_user] = lambda: who


@pytest.fixture
def companies(pg):
    """C1: sector Energy and a current LEI. C2: neither. C3: neither, merged into C1 (as a merge writes it)."""
    for company_id, name, sector in ((C1, "Alpha", "Energy"), (C2, "Beta", None), (C3, "Gamma", None)):
        _sql(pg, "insert into companies (id, name, sector, country) values (:i, :n, :s, 'DE')", i=company_id, n=name, s=sector)
    _sql(pg, "insert into company_identifiers (company_id, scheme, value) values (:c, 'LEI', 'L1'), (:c, 'MERGED_INTO', :m)",
         c=C1, m=C3.upper())
    return pg


def _fact(dsn: str, company: str, *, status: str = "approved", unit: str = "EUR", source: bool = False, closed: bool = False,
          field: str = "t_x", value: str = "5", decided: bool = False) -> int:
    _sql(dsn, "insert into fields (field_id, kind) values (:f, 'extracted') on conflict do nothing", f=field)
    _sql(dsn, "insert into field_definitions (field_id, version, name, data_type, definition, released_at) "
              "values (:f, 1, 'Field X', 'number', '{}', now()) on conflict do nothing", f=field)
    source_id = None
    if source:
        _sql(dsn, "insert into data_sources (slug, name, kind, licence) values ('s', 'S', 'file', 'internal_only') on conflict do nothing")
        source_id = _sql(dsn, "select source_id from data_sources where slug = 's'").scalar_one()
    observation = _sql(dsn, "insert into field_observations (company_id, field_id, field_version, source_kind, value_state, source_id) "
                            "values (:c, :f, 1, 'manual', 'found', :s) returning id", c=company, f=field, s=source_id).scalar_one()
    decision = None
    if decided:
        _sql(dsn, "insert into runs (run_id, run_type, status) values ('r1', 'extraction', 'completed') on conflict do nothing")
        decision = _sql(dsn, "insert into review_decisions (run_id, row) values ('r1', '{}') returning id").scalar_one()
    return _sql(dsn, "insert into company_facts (company_id, field_id, period_end, status, observation_id, canonical_unit, value, "
                     "valid_to, decision_id) values (:c, :f, '2025-12-31', cast(:st as fact_status), :o, :u, cast(:v as jsonb), "
                     "case when :closed then now() end, :d) returning id",
                c=company, f=field, st=status, o=observation, u=unit, v=value, closed=closed, d=decision).scalar_one()


def _check(client, dsn: str) -> dict:
    assert client.post(CHECKS).status_code == 202
    run_queued(dsn)
    return client.get(CHECKS).json()


def _rule(state: dict, rule_id: str) -> dict:
    return next(r for r in state["rules"] if r["id"] == rule_id)


def test_before_the_first_check_the_page_has_six_rules_and_no_numbers(client, pg):  # AC-7, AC-8
    state = client.get(CHECKS).json()
    assert (state["last"], state["checking"], state["failed"], state["errors"]) == (None, None, False, 0)
    assert [r["id"] for r in state["rules"]] == RULE_IDS
    assert [r["level"] for r in state["rules"]] == ["error"] * 4 + ["gap"] * 2
    assert all(r["of"] is None and r["count"] is None for r in state["rules"][:4])
    assert all(r["before"] is None for r in state["rules"])
    spec = build_ontology(value_chain_built=True)
    assert state["model"] == {"kinds": len(spec.entity_kinds), "relations": state["model"]["relations"], "rules": 6}


def test_a_check_counts_what_breaks_a_rule_and_keeps_the_one_before(client, companies):  # AC-9, AC-10, AC-11
    fact = _fact(companies, C1)
    state = _check(client, companies)
    assert state["last"]["at"] and state["errors"] == 1
    assert (_rule(state, "fact_has_source")["count"], _rule(state, "fact_has_source")["of"]) == (1, 1)
    assert [(_rule(state, r)["count"], _rule(state, r)["of"]) for r in RULE_IDS[4:]] == [(1, 2), (1, 2)]
    _sql(companies, "update company_facts set valid_to = now() where id = :f", f=fact)
    state = _check(client, companies)
    assert (_rule(state, "fact_has_source")["count"], _rule(state, "fact_has_source")["before"], state["errors"]) == (0, 1, 0)


def test_a_sector_set_shows_at_once_without_a_new_check(client, companies):  # AC-12, AC-30, AC-31
    _check(client, companies)
    done = client.post(f"/api/data-hub/master/companies/{C2}/sector", json={"sector": "Utilities"})
    assert done.status_code == 201
    assert _rule(client.get(CHECKS).json(), "company_has_sector")["count"] == 0
    assert _sql(companies, "select sector from companies where id = :i", i=C2).scalar_one() == "Utilities"
    changes = client.get("/api/data-hub/changes").json()
    change = next(c for c in changes if c["title"] == "Set the sector of Beta to Utilities")
    assert change["can_undo"] is True
    assert client.post(f"/api/data-hub/changes/{change['change_id']}/undo").status_code in (200, 201)
    assert _sql(companies, "select sector from companies where id = :i", i=C2).scalar_one() is None


def test_the_sector_endpoint_refuses_what_is_no_sector_and_follows_a_merge(client, companies):  # AC-32, AC-54, AC-55, AC-59
    bad = client.post(f"/api/data-hub/master/companies/{C2}/sector", json={"sector": "Cars"})
    assert (bad.status_code, bad.json()["detail"]) == (422, "Not a known sector.")
    assert _sql(companies, "select sector from companies where id = :i", i=C2).scalar_one() is None
    _sql(companies, "update companies set sector = null where id = :i", i=C1)
    assert client.post(f"/api/data-hub/master/companies/{C3}/sector", json={"sector": "Energy"}).status_code == 201
    assert _sql(companies, "select sector from companies where id = :i", i=C1).scalar_one() == "Energy"
    assert _sql(companies, "select sector from companies where id = :i", i=C3).scalar_one() is None
    assert client.post(f"/api/data-hub/master/companies/{uuid4()}/sector", json={"sector": "Energy"}).status_code == 404
    _as(NO_HOLDINGS)
    assert client.post(f"/api/data-hub/master/companies/{C2}/sector", json={"sector": "Energy"}).status_code == 201


def test_two_requests_queue_one_check(client, pg):  # AC-13
    assert [client.post(CHECKS).status_code for _ in range(2)] == [202, 202]
    assert client.get(CHECKS).json()["checking"] == {"rule": 0}
    assert len(jobs(pg, "kind = 'data_check'")) == 1


def test_a_check_that_fails_leaves_the_result_as_it_was(client, companies, monkeypatch):  # AC-15
    first = _check(client, companies)
    monkeypatch.setattr(run, "check_ontology", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert client.post(CHECKS).status_code == 202
    run_queued(companies)
    state = client.get(CHECKS).json()
    assert state["failed"] is True and state["last"] == first["last"] and state["checking"] is None


def test_a_check_that_lost_its_job_keeps_no_result(client, companies, monkeypatch):  # AC-15
    first = _check(client, companies)
    monkeypatch.setattr(run, "still_mine", lambda: False)
    assert client.post(CHECKS).status_code == 202
    run_queued(companies)
    assert client.get(CHECKS).json()["last"] == first["last"]


def test_a_release_starts_a_check(pg):  # AC-16
    with data_hub(pg) as hub:
        hub.load(holdings_file(P1=[(SIEMENS_ISIN, "Siemens", 70), (SAP_ISIN, "SAP", 30)], P2=[(SIEMENS_ISIN, "Siemens", 50), (SAP_ISIN, "SAP", 50)]))
        assert hub.client.post(CHECKS).status_code == 202
        run_queued(pg)
        before = hub.get("/checks")["last"]
        state_id = hub.release()
        run_queued(pg)
        assert hub.get(f"/states/{state_id}")["status"] == "in_use"
        assert len(jobs(pg, "kind = 'data_check'")) == 2
        assert hub.get("/checks")["last"]["at"] > before["at"]


def _job_created(dsn: str, when: datetime) -> None:
    _sql(dsn, "insert into jobs (kind, params, status, max_attempts, created_at) values ('data_check', '{}', 'done', 1, :t)", t=when)


def test_the_clock_starts_a_check_when_none_was_made_since_01_00_utc(pg):  # AC-17
    now = datetime(2026, 12, 31, 9, 0, tzinfo=UTC)
    _job_created(pg, datetime(2026, 12, 31, 0, 59, tzinfo=UTC))
    assert run.start_nightly_check(pg, now) is True
    assert len(jobs(pg, "kind = 'data_check'")) == 2
    _sql(pg, "update jobs set status = 'done'")
    _job_created(pg, datetime(2026, 12, 31, 1, 0, tzinfo=UTC))
    assert run.start_nightly_check(pg, now) is False
    assert len(jobs(pg, "kind = 'data_check'")) == 3


def test_the_clock_before_01_00_looks_back_to_the_night_before(pg):
    now = datetime(2026, 12, 31, 0, 30, tzinfo=UTC)
    assert run.last_night(now) == datetime(2026, 12, 30, 1, 0, tzinfo=UTC)
    _job_created(pg, now - timedelta(hours=2))
    assert run.start_nightly_check(pg, now) is False


def test_the_first_turn_of_the_clock_queues_the_first_check(pg):  # AC-18
    assert run.start_nightly_check(pg, datetime.now(UTC)) is True
    assert [j["status"] for j in jobs(pg, "kind = 'data_check'")] == ["queued"]


def test_the_model_download_needs_rdflib(client, pg, monkeypatch):  # AC-34
    monkeypatch.setitem(sys.modules, "rdflib", None)
    answer = client.get(f"{CHECKS}/model/rules.ttl")
    assert (answer.status_code, answer.json()["detail"]) == (503, 'ontology export needs the rdf extra: pip install "arp[rdf]"')


def test_the_model_download_is_what_the_export_writes(client, pg, tmp_path):  # AC-33
    pytest.importorskip("rdflib")
    from arp.domains.data_hub.ontology.export import export_ontology

    answer = client.get(f"{CHECKS}/model/rules.ttl")
    assert answer.status_code == 200 and answer.headers["content-type"].startswith("text/turtle")
    assert 'filename="arp-rules.ttl"' in answer.headers["content-disposition"]
    export_ontology(tmp_path)
    assert answer.content == (tmp_path / "rules.ttl").read_bytes()
    assert client.get(f"{CHECKS}/model/other.ttl").status_code == 404


def test_a_list_is_cut_and_says_how_many_there_are(client, pg, monkeypatch):  # AC-58
    monkeypatch.setattr(hits, "HIT_CUT", 2)
    for name in "abc":
        _sql(pg, "insert into companies (id, name) values (:i, :n)", i=str(uuid4()), n=name)
    page = client.get(f"{CHECKS}/company_has_sector").json()
    assert (page["total"], len(page["hits"])) == (3, 2)


def test_a_company_hit_says_where_it_is_held_and_where_it_is_known_from(client, companies):  # AC-19, AC-20, AC-57
    _sql(companies, "insert into portfolios (portfolio_id, name, tags) values ('p1', 'World Fund', '{}')")
    _sql(companies, "insert into securities (security_id, name, asset_class, currency, company_uuid) values ('s', 'S', 'equity', 'EUR', :c)", c=C2)
    _sql(companies, "insert into holdings (kind, portfolio_id, security_id, as_of_date, weight_pct) values "
                    "('portfolio', 'p1', 's', '2026-01-01', 1), ('portfolio', 'p1', 's', '2026-02-01', 1)")
    page = client.get(f"{CHECKS}/company_has_sector").json()
    assert page["total"] == 1
    assert page["hits"] == [{"key": C2, "name": "Beta", "country": "DE", "number": None, "held_in": ["World Fund"], "known_from": None}]
    for doc_id, title, published, seen in (("d1", "Report 2025", "2026-03-01", "2025-01-01"), ("d2", "Report 2024", "2025-03-01", "2026-01-01")):
        _sql(companies, "insert into documents (doc_id, company_id, doc_type, title, content_key, published_at, first_seen_at) "
                        "values (:d, :c, 'ar', :t, :d, :p, :s)", d=doc_id, c=C2, t=title, p=published, s=seen)
    hit = client.get(f"{CHECKS}/company_has_official_id").json()["hits"][0]
    assert hit["known_from"] == {"kind": "document", "title": "Report 2025"}
    _sql(companies, "delete from documents")
    _fact(companies, C2, field="theme:a")
    assert client.get(f"{CHECKS}/company_has_official_id").json()["hits"][0]["known_from"] == {"kind": "theme_run"}


def test_a_value_hit_has_its_names_and_no_document(client, companies):  # AC-21
    _fact(companies, C1)
    hit = client.get(f"{CHECKS}/fact_has_source").json()["hits"][0]
    assert (hit["name"], hit["field"], hit["period_end"], hit["value"], hit["doc_id"], hit["document"], hit["status"]) == (
        "Alpha", "Field X", "2025-12-31", "5", None, None, "approved")
    assert client.get(f"{CHECKS}/nothing").status_code == 404


def test_a_gap_is_accepted_with_a_reason_and_taken_back(client, companies):  # AC-23, AC-24, AC-25, AC-26
    rule = f"{CHECKS}/company_has_official_id"
    done = client.post(f"{rule}/accept", json={"key": C2, "reason": "Private company"})
    assert done.status_code == 201
    page = client.get(rule).json()
    assert page["hits"] == [] and [(a["key"], a["reason"], a["by"]) for a in page["accepted"]] == [(C2, "Private company", "Ana")]
    state = client.get(CHECKS).json()
    assert (_rule(state, "company_has_official_id")["count"], _rule(state, "company_has_sector")["count"]) == (0, 1)
    assert client.post(f"{rule}/reopen", json={"key": C2}).status_code == 204
    assert [h["key"] for h in client.get(rule).json()["hits"]] == [C2]
    again = client.post(f"{rule}/reopen", json={"key": C2})
    assert (again.status_code, again.json()["detail"]) == (404, "This gap is not accepted.")
    client.post(f"{rule}/accept", json={"key": C2, "reason": "Private company"})
    _sql(companies, "insert into company_identifiers (company_id, scheme, value) values (:c, 'LEI', 'L2')", c=C2)
    page = client.get(rule).json()
    assert page["hits"] == [] and page["accepted"] == []


def test_what_cannot_be_accepted_is_refused(client, companies):  # AC-27, AC-28, AC-29, AC-56
    _fact(companies, C1)
    refused = client.post(f"{CHECKS}/fact_has_source/accept", json={"key": "1", "reason": "x"})
    assert (refused.status_code, refused.json()["detail"]) == (422, "Only gaps can be accepted.")
    blank = client.post(f"{CHECKS}/company_has_official_id/accept", json={"key": C2, "reason": "  "})
    assert (blank.status_code, blank.json()["detail"]) == (422, "Give a reason.")
    assert client.post(f"{CHECKS}/company_has_official_id/accept", json={"key": C2, "reason": "x" * 501}).status_code == 422
    closed = client.post(f"{CHECKS}/company_has_sector/accept", json={"key": C1, "reason": "x"})
    assert (closed.status_code, closed.json()["detail"]) == (404, "This is not an open gap.")


def test_a_reader_reads_but_changes_nothing_and_a_stranger_reads_nothing(client, companies):  # AC-35, AC-36
    _as(READER)
    assert client.get(CHECKS).status_code == 200
    assert client.post(CHECKS).status_code == 403
    assert client.post(f"{CHECKS}/company_has_sector/accept", json={"key": C2, "reason": "x"}).status_code == 403
    assert client.post(f"{CHECKS}/company_has_sector/reopen", json={"key": C2}).status_code == 403
    assert client.post(f"/api/data-hub/master/companies/{C2}/sector", json={"sector": "Energy"}).status_code == 403
    _as(NO_HOLDINGS)
    assert client.get(CHECKS).status_code == 403


def test_a_check_changes_no_row_but_its_own(client, companies):  # AC-37
    _fact(companies, C1)
    tables = [r[0] for r in _sql(companies, "select tablename from pg_tables where schemaname = current_schema() and tablename not in "
                                            "('app_documents', 'jobs', 'alembic_version', 'table_changes')")]

    def snapshot():
        return {t: _sql(companies, f'select count(*), md5(string_agg(x::text, \',\' order by x::text)) from "{t}" x').first() for t in tables}  # noqa: S608

    before, journal = snapshot(), "select distinct table_name from table_changes where id > :last"
    last = _sql(companies, "select coalesce(max(id), 0) from table_changes").scalar_one()
    _check(client, companies)
    assert snapshot() == before  # the journal of the two tables a check writes is the one exception
    assert {r[0] for r in _sql(companies, journal, last=last)} <= {"app_documents", "app_documents:data_checks", "jobs"}


def test_a_current_value_a_person_decided_names_a_source(companies):  # AC-52
    _fact(companies, C1, status="edited", decided=True)
    results = {r.rule.id: r.count for r in check_ontology(companies)}
    assert results["fact_has_source"] == 0
    _sql(companies, "delete from company_facts")
    _fact(companies, C1, status="auto_accepted")
    assert {r.rule.id: r.count for r in check_ontology(companies)}["fact_has_source"] == 1


def test_no_lock_is_held_while_the_progress_is_written(companies):
    """A held read lock blocks a migration, and the write of the progress then waits behind that migration for ever."""
    def lock_all(_number):
        _sql(companies, "set local lock_timeout = '1s'; lock table companies, company_identifiers, company_facts in access exclusive mode")

    assert len(check_ontology(companies, on_rule=lock_all)) == len(RULE_IDS)


def test_the_page_reads_the_accepted_gaps_before_its_transaction(client, companies, monkeypatch):
    read = page.store.accepted_gaps

    def locks_first(dsn, rule_id):
        _sql(companies, "set local lock_timeout = '1s'; lock table companies, company_identifiers in access exclusive mode")
        return read(dsn, rule_id)

    monkeypatch.setattr(page.store, "accepted_gaps", locks_first)
    assert client.get(CHECKS).status_code == 200


def test_a_closed_value_is_not_checked_and_a_merged_company_is_not_counted(companies):  # AC-1 to AC-5
    _fact(companies, C1, closed=True, unit="in €m")
    results = {r.rule.id: (r.count, r.of) for r in check_ontology(companies)}
    assert results["fact_has_source"] == (0, 0) and results["fact_unit_plain"] == (0, 0)
    assert results["company_has_official_id"] == (1, 2) and results["company_has_sector"] == (1, 2)
    for sector in ("unknown", "Unclassified"):
        _sql(companies, "update companies set sector = :s where id = :i", s=sector, i=C1)
        assert {r.rule.id: r.count for r in check_ontology(companies)}["company_has_sector"] == 2
