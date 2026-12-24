"""Engagement case studies, slice 1 over HTTP and the database (spec engagement-case-studies): the rows a person
sees through `/api/stewardship/case-studies`."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text, update

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.config import get_settings
from arp.db import models as m
from arp.db.engine import get_engine
from arp.db.postgres_models import StwCompanyModel, StwEventModel, StwObjectiveModel
from arp.db.session import transaction
from arp.domains.stewardiq.reporting.voice_demo import voice_demo_seed
from arp.schemas.engagement import IssueStatus
from arp.stewardship.config_store import PolicyStore
from arp.storage.postgres_engagement_store import PostgresEngagementStore
from tests.case_study_helpers import make_x_in_db

URL = "/api/stewardship/case-studies"
ANALYST = Principal(user_id="analyst_a", name="Analyst A", role="analyst")
APPROVER = Principal(user_id="approver_b", name="Approver B", role="approver")
VIEWER = Principal(user_id="viewer_v", name="Viewer V", role="viewer")


@pytest.fixture
def client(pg, monkeypatch, tmp_path):
    monkeypatch.setenv("ARP_ENGAGEMENTS_DIR", str(tmp_path / "engagements"))
    get_settings.cache_clear()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def as_(client: TestClient, principal: Principal) -> TestClient:
    app.dependency_overrides[current_user] = lambda: principal
    return client


def link_register(dsn: str, company_id: str = "alpha", *, restricted: bool = False, sector: str | None = "Steel") -> uuid.UUID:
    """A registry company for the stewardship company, with its ISIN, expired LEI and ticker."""
    with transaction(dsn) as s:
        company = m.Company(name="Alpha Steel AG", sector=sector, is_restricted=restricted)
        s.add(company)
        s.flush()
        s.add_all([
            m.CompanyIdentifier(company_id=company.id, scheme="ISIN", value="DE000A0TEST1"),
            m.CompanyIdentifier(company_id=company.id, scheme="TICKER", value="ALPS", valid_to=date(2020, 1, 1)),
        ])  # fmt: skip
        s.execute(update(StwCompanyModel).where(StwCompanyModel.company_id == company_id).values(company_uuid=company.id))
        return company.id


def seed_scope1(
    dsn: str, company: uuid.UUID, year: int, value: float, *, status: str = "approved", licence: m.Licence | None = None, unit: str = "t",
    month: int = 12, raw: tuple[float, str] | None = None, slug: str | None = None,
) -> None:  # fmt: skip
    """`value` is the canonical value in `unit`; `raw` is what the report said (value, unit) when that differs."""
    end = date(year, month, 28)
    with transaction(dsn) as s:
        if s.get(m.Field, "scope1") is None:
            s.add(m.Field(field_id="scope1", kind=m.FieldKind.EXTRACTED))
            s.add(m.FieldDefinition(field_id="scope1", version=1, name="Scope 1", data_type="number", unit="t", definition={}))
        source_id = None
        if licence is not None or slug is not None:
            source = m.DataSource(
                slug=slug or f"src_{year}",
                name="Provider X",
                kind=m.SourceKindDS.API,
                licence=licence or m.Licence.REDISTRIBUTABLE,
            )
            s.add(source)
            s.flush()
            source_id = source.source_id
        obs = m.FieldObservation(
            company_id=company, field_id="scope1", field_version=1, source_kind=m.SourceKind.PROVIDER if source_id else m.SourceKind.EXTRACTION,
            source_id=source_id, period_end=end, basis="", value=raw[0] if raw else value, value_state=m.ValueState.FOUND, unit=raw[1] if raw else unit,
            canonical_value=value, canonical_unit=unit,
        )  # fmt: skip
        s.add(obs)
        s.flush()
        s.add(m.CompanyFact(
            company_id=company, field_id="scope1", period_end=end, basis="", value=raw[0] if raw else value, canonical_value=value,
            canonical_unit=unit, status=m.FactStatus(status), observation_id=obs.id,
        ))  # fmt: skip


def path(issue_id: str, company_id: str = "alpha", tail: str = "") -> str:
    return f"{URL}/{company_id}/{issue_id}{tail}"


def release(client, issue_id, who=APPROVER, *, anonymous=False, sha=None, checked=False):
    as_(client, who)
    named = client.get(path(issue_id)).json()["anonymous" if anonymous else "named"]
    return client.post(
        path(issue_id, tail="/release"),
        json={"content_sha256": sha or named["content_sha256"], "anonymous": anonymous, "identity_checked": checked},
    )


def test_issue_x_reads_as_the_record_has_it_ac1_2_3_4_58(client, pg):
    issue = make_x_in_db(pg)
    body = as_(client, VIEWER).get(path(issue)).json()
    named = body["named"]
    assert body["version"] == 0 and named["problems"] == [] and named["released"] is None
    c = named["content"]
    assert c["reason"] == "No target for scope 1 emissions." and c["next_step"] == "The engagement is closed."
    assert "Set a 2030 target" in c["goal"] and "2026-06-30" in c["goal"]
    assert all(t in c["result"] for t in ("Target of 30 % published.", "Report 2025", "Target set."))
    assert [(e["date"], e["text"]) for e in c["timeline"]] == [
        ("2025-02-03", "Opened"), ("2025-04-10", "Commitment made"), ("2025-04-10", "Meeting"),
        ("2026-04-20", "Commitment verified"), ("2026-05-04", "Closed"),
    ]  # fmt: skip
    assert c["header"]["sector"] == "Steel" and "Met Erika Muster." not in str(body)
    assert client.get(path("iss_nope")).status_code == 404 and client.get(path(issue, "nobody")).status_code == 404


def test_no_reason_is_a_gap_ac5(client, pg):
    issue = make_x_in_db(pg, rationale=None)
    problems = as_(client, VIEWER).get(path(issue)).json()["named"]["problems"]
    assert [(p["code"], p["part"]) for p in problems] == [("gap", "reason")]


def test_a_person_edits_and_a_stale_version_is_refused_ac19_20_22_26(client, pg):
    issue = make_x_in_db(pg)
    assert as_(client, VIEWER).put(path(issue), json={"version": 0, "texts": {"reason": "x"}}).status_code == 403
    first = as_(client, ANALYST).put(path(issue), json={"version": 0, "texts": {"reason": "Emissions had no target."}})
    assert first.status_code == 200 and first.json()["version"] == 1
    assert first.json()["named"]["content"]["reason"] == "Emissions had no target."
    assert first.json()["overridden"] == ["reason"] and len(first.json()["authors"]) == 1  # the screen offers "Back to the record" and no Release to them
    stale = client.put(path(issue), json={"version": 0, "texts": {"reason": "Other."}})
    assert stale.status_code == 409 and stale.json()["version"] == 1
    assert stale.json()["named"]["content"]["reason"] == "Emissions had no target."
    assert client.put(path(issue), json={"version": 1, "texts": {"reason": "x" * 601}}).status_code == 422
    assert client.put(path(issue), json={"version": 1, "texts": {"colour": "x"}}).status_code == 422
    number = client.put(path(issue), json={"version": 1, "texts": {"result": "Emissions fell by 45 %."}}).json()
    assert [(p["code"], p["value"]) for p in number["named"]["problems"]] == [("number", "45")]
    back = client.put(path(issue), json={"version": 2, "texts": {"reason": None}}).json()
    assert back["named"]["content"]["reason"] == "No target for scope 1 emissions."
    assert back["overridden"] == ["result"]


def test_the_figure_is_chosen_from_the_ledger_ac27_30_31(client, pg):
    issue = make_x_in_db(pg)
    figure = {"field_id": "scope1", "year_from": 2024, "year_to": 2026}
    as_(client, ANALYST)
    assert client.put(path(issue), json={"version": 0, "figure": figure}).status_code == 422  # not linked to the register
    company = link_register(pg)
    seed_scope1(pg, company, 2024, 100.0, licence=None)
    seed_scope1(pg, company, 2026, 80.0, raw=(0.08, "kt"))  # the report said 0.08 kt; the ledger's canonical value is 80 t
    shown = client.put(path(issue), json={"version": 0, "figure": figure}).json()["named"]
    assert shown["problems"] == [] and shown["content"]["figure"]["change"] == "-20.0 %"
    assert (shown["content"]["figure"]["from"]["value"], shown["content"]["figure"]["to"]["unit"]) == (100.0, "t")
    with transaction(pg) as s:
        s.execute(
            update(m.CompanyFact).where(m.CompanyFact.period_end == date(2026, 12, 28)).values(status=m.FactStatus.PENDING_REVIEW)
        )
    pending = client.get(path(issue)).json()["named"]
    assert (
        [p["code"] for p in pending["problems"]] == ["figure"]
        and pending["content"]["figure"] is None
        and "80" not in str(pending["content"])
    )


def test_a_provider_value_with_an_internal_licence_cannot_be_shown_ac31(client, pg):
    issue = make_x_in_db(pg)
    company = link_register(pg)
    seed_scope1(pg, company, 2024, 100.0)
    seed_scope1(pg, company, 2026, 80.0, licence=m.Licence.INTERNAL_ONLY)
    body = (
        as_(client, ANALYST)
        .put(path(issue), json={"version": 0, "figure": {"field_id": "scope1", "year_from": 2024, "year_to": 2026}})
        .json()
    )
    assert [p["code"] for p in body["named"]["problems"]] == ["figure"]


def test_a_second_person_releases_ac33_36_37_39_40(client, pg):
    issue = make_x_in_db(pg)
    as_(client, ANALYST).put(path(issue), json={"version": 0, "texts": {"reason": "Emissions had no target."}})
    stale = release(client, issue, sha="0" * 64)
    assert stale.status_code == 409
    mine = as_(client, ANALYST).put(path(issue), json={"version": 1, "texts": {"goal": "Set a target."}})
    assert mine.status_code == 200
    assert release(client, issue, ANALYST).status_code == 403
    done = release(client, issue, APPROVER)
    assert done.status_code == 200
    released = done.json()["named"]["released"]
    assert (
        released["by"] == "approver_b"
        and released["content"]["reason"] == "Emissions had no target."
        and released["record_changed"] is False
    )
    listed = {row["issue_id"]: row for row in as_(client, VIEWER).get(URL).json()}
    assert listed[issue]["released"] == {"named": True, "anonymous": False} and listed[issue]["company"] == "Alpha Steel AG"
    # an author who is an approver cannot release the text they wrote
    other = make_x_in_db(pg, company_id="beta", name="Beta AG")
    as_(client, APPROVER).put(path(other, "beta"), json={"version": 0, "texts": {"reason": "Mine."}})
    sha = client.get(path(other, "beta")).json()["named"]["content_sha256"]
    refused = client.post(path(other, "beta", "/release"), json={"content_sha256": sha})
    assert refused.status_code == 403
    assert refused.json()["detail"] == "Four-eyes rule: releasing a case study needs an approver who is not an author"
    as_(client, APPROVER.model_copy(update={"approves_own": True}))  # the dev sign-in without a token
    assert client.post(path(other, "beta", "/release"), json={"content_sha256": sha}).status_code == 200


def test_a_gap_blocks_the_release_ac40_42(client, pg):
    gap = make_x_in_db(pg, rationale=None)
    blocked = release(client, gap)
    assert blocked.status_code == 409 and [p["code"] for p in blocked.json()["problems"]] == ["gap"]
    simulated = make_x_in_db(pg, company_id="gamma", name="Gamma AG", data_source="mock_voice_seed")
    as_(client, APPROVER)
    sha = client.get(path(simulated, "gamma")).json()["named"]["content_sha256"]
    res = client.post(path(simulated, "gamma", "/release"), json={"content_sha256": sha})
    assert res.status_code == 409 and [p["code"] for p in res.json()["problems"]] == ["simulated"]
    assert client.get(path(simulated, "gamma")).json()["named"]["released"] is None


def test_a_released_version_keeps_its_content_when_the_record_changes_ac44_46_47(client, pg):
    issue = make_x_in_db(pg)
    assert release(client, issue).status_code == 200
    assert release(client, issue, anonymous=True).status_code == 422  # identity not confirmed
    assert release(client, issue, anonymous=True, checked=True).status_code == 200
    with transaction(pg) as s:
        s.execute(update(StwObjectiveModel).values(outcome="Target of 35 % published."))
    body = client.get(path(issue)).json()
    assert body["named"]["released"]["record_changed"] is True
    assert "30 %" in str(body["named"]["released"]["content"]) and "35 %" in str(body["named"]["content"])
    as_(client, ANALYST).put(path(issue), json={"version": 0, "texts": {"goal": "A new goal."}})
    assert "A new goal." not in str(client.get(path(issue)).json()["named"]["released"])
    gone = as_(client, APPROVER).post(path(issue, tail="/withdraw"), json={"anonymous": True})
    assert (
        gone.status_code == 200 and gone.json()["anonymous"]["released"] is None and gone.json()["named"]["released"] is not None
    )
    assert client.post(path(issue, tail="/withdraw"), json={"anonymous": True}).status_code == 404
    assert as_(client, ANALYST).post(path(issue, tail="/withdraw"), json={"anonymous": False}).status_code == 403


def test_the_anonymous_version_uses_every_name_and_identifier_of_the_register_ac48_55(client, pg):
    issue = make_x_in_db(pg)
    company = link_register(pg)
    with transaction(pg) as s:  # a company merged into it, with its own name and ISIN
        old = m.Company(name="Old Alpha Works plc")
        s.add(old)
        s.flush()
        s.add(m.CompanyIdentifier(company_id=old.id, scheme="ISIN", value="GB000OLDALP1"))
        s.add(m.CompanyIdentifier(company_id=company, scheme="MERGED_INTO", value=str(old.id).upper()))
    as_(client, ANALYST).put(
        path(issue),
        json={
            "version": 0,
            "texts": {"reason": "Alpha Steel AG (GB000OLDALP1, formerly Old Alpha Works) and ALPS had no target."},
        },
    )
    anon = client.get(path(issue)).json()["anonymous"]
    assert anon["problems"] == [] and anon["content"]["header"]["company"] == "Steel company"
    assert anon["content"]["reason"] == "the company (the company, formerly the company) and the company had no target."
    assert "Alpha" not in str(anon["content"]) and "DE000A0TEST1" not in str(anon["content"])
    assert client.get(path(issue, "alpha")).json()["linked"] is True


def test_a_restricted_company_cannot_be_released_ac43(client, pg):
    issue = make_x_in_db(pg)
    link_register(pg, restricted=True)
    res = release(client, issue)
    assert res.status_code == 409 and [p["code"] for p in res.json()["problems"]] == ["restricted"]


def test_the_list_costs_the_same_number_of_queries_for_any_number_of_issues_ac59(client, pg):
    store = PostgresEngagementStore(pg)

    def queries() -> int:
        count = []
        engine = get_engine(pg)
        listener = lambda *_: count.append(1)  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        try:
            as_(client, VIEWER).get(URL)
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        return len(count)

    make_x_in_db(pg)
    for i in range(19):
        store.open_issue(f"c{i}", f"Company {i}", theme="climate_transition")
    twenty = queries()
    for i in range(19, 199):
        store.open_issue(f"c{i}", f"Company {i}", theme="climate_transition")
    assert len(client.get(URL).json()) == 200 and queries() == twenty


def test_the_old_text_route_is_unchanged_ac60(client, pg):
    issue = make_x_in_db(pg)
    assert as_(client, VIEWER).get(f"/api/stewardship/case-study/alpha/{issue}").json() == {
        "company_id": "alpha", "company": "Alpha Steel AG", "issue_id": issue, "theme": "climate_transition", "status": "closed",
        "text": (
            "Alpha Steel AG: climate transition\n\nWhy we engaged. Opened on 2025-02-03 (manual).\n\n"
            "What we did. 1 meeting. Highest escalation step: private engagement.\n\n"
            "Escalation steps. None beyond private engagement.\n\nCommitments. Kept: Publish a target. \n\nOutcome. Closed: Target set."
        ),
        "style_flags": [],
        "provenance": "Compiled from the engagement record (escalation history, correspondence, commitments); no model-written text.",
    }  # fmt: skip


def test_a_stored_assessment_alone_shows_no_influence_level_ac16(client, pg):
    with transaction(pg) as s:
        for n in range(6):
            s.add(m.Company(name=f"Voice {n} AG"))
    voice_demo_seed(pg)
    result = {
        n: as_(client, VIEWER).get(path(f"voice_demo_{n}", f"voice_demo_{n}")).json()["named"]["content"]["result"]
        for n in (1, 3, 4, 5)
    }
    with transaction(pg) as s:
        stored = dict(s.execute(text("SELECT case_id, reportable_influence_level FROM v_voice_layer_a_external")).all())
    assert (stored["voice_demo_1"], stored["voice_demo_3"]) == (4, 2)
    assert not [n for n, words in result.items() if "Influence level" in words]


def test_the_latest_period_of_a_year_is_the_value_of_that_year_ac27(client, pg):
    issue = make_x_in_db(pg)
    company = link_register(pg)
    seed_scope1(pg, company, 2024, 100.0)
    seed_scope1(pg, company, 2026, 90.0, month=6)
    seed_scope1(pg, company, 2026, 80.0, month=12)
    figure = {"field_id": "scope1", "year_from": 2024, "year_to": 2026}
    shown = as_(client, ANALYST).put(path(issue), json={"version": 0, "figure": figure}).json()["named"]["content"]["figure"]
    assert (shown["to"]["value"], shown["change"]) == (80.0, "-20.0 %")


def test_a_simulated_value_cannot_be_shown_ac31(client, pg):
    issue = make_x_in_db(pg)
    company = link_register(pg)
    seed_scope1(pg, company, 2024, 100.0)
    seed_scope1(pg, company, 2026, 80.0, slug="simulated")
    body = (
        as_(client, ANALYST)
        .put(path(issue), json={"version": 0, "figure": {"field_id": "scope1", "year_from": 2024, "year_to": 2026}})
        .json()
    )
    assert [p["code"] for p in body["named"]["problems"]] == ["figure"] and body["named"]["content"]["figure"] is None


def test_the_active_phrase_blocklist_applies_ac41(client, pg):
    issue = make_x_in_db(pg)
    store = PolicyStore(pg)
    version = store.save(
        "phrase_blocklist", {"phrases": [{"phrase": "zorbleflux-grade", "category": "overclaiming"}]}, "", "designer_one", {}
    )
    edit = {"version": 0, "texts": {"reason": "A zorbleflux grade plan."}}
    assert as_(client, ANALYST).put(path(issue), json=edit).json()["named"]["problems"] == []  # saved, not active yet
    store.activate("phrase_blocklist", version, "approver_two")
    assert [(p["code"], p["part"]) for p in client.get(path(issue)).json()["named"]["problems"]] == [("phrase", "reason")]


def test_the_close_date_is_the_last_status_event_to_resolved_or_closed_ac15(client, pg):
    issue = make_x_in_db(pg)
    store = PostgresEngagementStore(pg)
    for status, day in ((IssueStatus.RESOLVED, 1), (IssueStatus.OPEN, 2), (IssueStatus.CLOSED, 3), (IssueStatus.STALLED, 4)):
        store.set_issue_status("alpha", issue, status)
        with transaction(pg) as s:
            s.execute(
                update(StwEventModel)
                .where(StwEventModel.event_id == select(func.max(StwEventModel.event_id)).scalar_subquery())
                .values(at=datetime(2026, 6, day, 12, tzinfo=UTC))
            )
    store.set_issue_status("alpha", issue, IssueStatus.CLOSED)  # closed again; the last event is the one that counts
    with transaction(pg) as s:
        s.execute(
            update(StwEventModel)
            .where(StwEventModel.event_id == select(func.max(StwEventModel.event_id)).scalar_subquery())
            .values(at=datetime(2026, 6, 5, 12, tzinfo=UTC))
        )
    assert as_(client, VIEWER).get(path(issue)).json()["named"]["content"]["timeline"][-1] == {
        "date": "2026-06-05",
        "text": "Closed",
    }


def test_a_figure_needs_two_different_years_ac27(client, pg):
    issue = make_x_in_db(pg)
    same = {"field_id": "scope1", "year_from": 2025, "year_to": 2025}
    assert as_(client, ANALYST).put(path(issue), json={"version": 0, "figure": same}).status_code == 422
