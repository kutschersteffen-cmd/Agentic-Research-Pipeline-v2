"""A merge as a recorded change and its undo (spec data-hub, slice 1): AC-1..AC-10, AC-86, AC-87."""

from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text

from arp.api.auth import current_user
from arp.api.main import app
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.change_journal import RELEASE, InTheWay, recording, undo
from arp.db.session import transaction
from arp.domains.data_hub.public import merge_companies
from arp.stewardship.trigger_store import trigger_id
from tests.test_company_merge_fixes import _cli, _company, _fact, db  # noqa: F401

ANA = Principal(user_id="ana", name="Ana", role="analyst")
NOT_JOURNALLED = {"data_changes", "change_journal", "jobs", "alembic_version", "table_changes", "company_logos"}  # table_changes only counts up; logos: see 0057
HOLDING = "INSERT INTO holdings (portfolio_id, security_id, as_of_date, company_id) VALUES (:p, :sec, '2026-11-30', :c)"


@pytest.fixture
def client(db):  # noqa: F811
    app.dependency_overrides[current_user] = lambda: ANA
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)


def _tables(s) -> list[str]:
    return list(s.scalars(text("SELECT relname FROM pg_class WHERE relkind = 'r' AND relnamespace = current_schema()::regnamespace")))


def _rows(dsn) -> dict[str, list[str]]:
    """Every row of every journalled table, as text."""
    with transaction(dsn) as s:
        return {t: sorted(s.scalars(text(f'SELECT x::text FROM "{t}" x'))) for t in _tables(s) if t not in NOT_JOURNALLED}


def _full_company(s, name, isin):
    """A company with a holding, a document, a current fact and a current classification."""
    company = _company(s, name, isin)
    s.execute(text("INSERT INTO securities (security_id, name, asset_class, currency, company_uuid) VALUES (:sec, 'x', 'equity', 'EUR', :c)"), {"sec": isin, "c": company})
    s.execute(text(HOLDING), {"p": f"P-{name}", "sec": isin, "c": company})
    s.add(m.Document(doc_id=f"doc-{name}", company_id=company, doc_type="annual_report", title="t", content_key="k"))
    s.add(m.CompanyClassification(company_id=company, scheme="GICS", code="101010", basis="reported", source="t"))
    _fact(s, company, len(name), m.Route.AUTO_ACCEPT)
    return company


@pytest.fixture
def pair(db):  # noqa: F811
    with transaction(db) as s:
        return _full_company(s, "Alpha", "DE000A000001"), _full_company(s, "Beta AG", "DE000B000002")


def _merge(client, keep, drop):
    answer = client.post("/api/data-hub/companies/merge", json={"keep": str(keep), "drop": str(drop)})
    assert answer.status_code == 201, answer.text
    return answer.json()


def _undo(client, change):
    return client.post(f"/api/data-hub/changes/{change['change_id']}/undo")


def test_a_merge_moves_everything_that_names_the_company_by_its_id_and_the_undo_takes_it_back(db, pair, client):  # noqa: F811
    keep, drop = map(str, pair)
    was, now = trigger_id(drop, "clti"), trigger_id(keep, "clti")
    documents = {
        "alert_rules": {"company_ids": [drop, keep]},
        "portfolio_groups": {"versions": [{"kind": "companies", "members": [keep, drop]}]},
        "stewardship_drafts": {"company_id": drop},
    }
    logged = [("stewardship_notes", {"company_id": drop}), ("stewardship_programmes", {"issuer_id": drop}),
              ("stewardship_triggers", {"event": "run", "triggers": [{"issuer_id": drop, "rule": "clti"}]}),
              ("stewardship_triggers", {"event": "transition", "trigger_id": was})]
    observation = {"company_id": drop, "field_id": "f", "value": 1}
    alert = {"alert": {"company_id": drop, "scope_id": drop}}
    with transaction(db) as s:
        s.execute(text("UPDATE securities SET company_id = company_uuid::text"))
        s.execute(text("INSERT INTO security_resolutions (security_id, company_id, company_uuid, confidence, method, needs_review, resolved_at)"
                       " VALUES ('DE000B000002', CAST(:d AS text), CAST(CAST(:d AS text) AS uuid), 1, 'manual', false, '2026-01-01')"), {"d": drop})
        s.execute(text("INSERT INTO value_chain_link_rules (subject, kind, parts, set_by, set_at) VALUES ('company:' || :d, 'sector', '[]', 'x', '2026-01-01')"), {"d": drop})
        s.execute(text("INSERT INTO stw_companies (company_id, source, external_id, name) VALUES (:d, 'app', 'E1', 'Beta AG')"), {"d": drop})
        s.execute(text("INSERT INTO stw_engagements (engagement_id, source, company_id) VALUES ('e1', 'app', :d)"), {"d": drop})
        s.execute(text("INSERT INTO portfolio_events (stream, scope_id, payload) VALUES ('alert', :d, CAST(:p AS jsonb))"), {"d": drop, "p": json.dumps(alert)})
        s.execute(text("INSERT INTO portfolio_observations (company_id, field_id, observed_at, source, payload)"
                       " VALUES (:d, 'f', '2026-01-01', 'extracted', CAST(:p AS jsonb))"), {"d": drop, "p": json.dumps(observation)})
        for namespace, payload in documents.items():
            s.execute(text("INSERT INTO app_documents (namespace, doc_key, payload) VALUES (:n, 'x', CAST(:p AS jsonb))"), {"n": namespace, "p": json.dumps(payload)})
        for log, body in logged:
            s.execute(text("INSERT INTO app_log_rows (log, body) VALUES (:l, CAST(:b AS jsonb))"), {"l": log, "b": json.dumps(body)})
    before = _rows(db)
    change = _merge(client, keep, drop)

    after = {t: "\n".join(rows) for t, rows in _rows(db).items() if t not in ("companies", "company_identifiers")}
    assert [t for t, rows in after.items() if drop in rows or was in rows] == []
    assert after["app_log_rows"].count(now) == 1 and after["app_documents"].count(keep) == 3  # a list names the company once
    assert f"({keep},app,E1,\"Beta AG\"" in after["stw_companies"]
    assert _undo(client, change).status_code == 200
    assert _rows(db) == before


def test_undo_of_a_merge_restores_every_row(db, pair, client):  # AC-1, AC-2  # noqa: F811
    before = _rows(db)
    change = _merge(client, *pair)
    assert (change["title"], change["by_name"], change["can_undo"]) == ("Merged Beta AG into Alpha", "Ana", True)
    merged = _rows(db)
    assert merged["holdings"] != before["holdings"] and merged["company_classifications"] != before["company_classifications"]

    undone = _undo(client, change)

    assert undone.status_code == 200 and undone.json()["undone_by_name"] == "Ana" and undone.json()["can_undo"] is False
    assert _rows(db) == before


def test_what_came_after_the_merge_stays(db, pair, client):  # AC-3  # noqa: F811
    change = _merge(client, *pair)
    with transaction(db) as s:
        s.add(m.CompanyIdentifier(company_id=pair[0], scheme="LEI", value="NEW"))
    assert _undo(client, change).status_code == 200
    with transaction(db) as s:
        assert s.scalar(text("SELECT company_id FROM company_identifiers WHERE value = 'NEW'")) == pair[0]


def test_a_later_merge_is_in_the_way(db, pair, client):  # AC-4  # noqa: F811
    with transaction(db) as s:
        third = _full_company(s, "Gamma", "DE000C000003")
    first, second = _merge(client, pair[1], pair[0]), _merge(client, third, pair[1])
    before = _rows(db)
    answer = _undo(client, first)
    assert answer.status_code == 409
    assert answer.json()["detail"] == {
        "message": "1 later changes are in the way.",
        "blocked_by": [{"change_id": second["change_id"], "kind": "merge", "title": "Merged Beta AG into Gamma"}],
    }
    assert _rows(db) == before
    assert _undo(client, second).status_code == 200 and _undo(client, first).status_code == 200  # newest first works


def test_an_edit_outside_a_change_is_in_the_way(db, pair, client):  # noqa: F811
    change = _merge(client, *pair)
    with transaction(db) as s:
        third = _company(s, "Gamma", "DE000C000003")
        s.execute(text("UPDATE holdings SET company_id = :c WHERE portfolio_id = 'P-Beta AG'"), {"c": third})
    assert _undo(client, change).json()["detail"]["blocked_by"] == [{"change_id": None, "kind": None, "title": "Edited in holdings"}]


def test_a_taken_unique_value_is_in_the_way(db):  # noqa: F811
    with transaction(db) as s:
        s.add(m.AppDocument(namespace="n", doc_key="k", payload={}))
    with transaction(db) as s, recording(s, "test", "t", ANA) as change:
        s.execute(text("DELETE FROM app_documents WHERE namespace = 'n'"))
        change_id = change.change_id
    with transaction(db) as s:
        s.add(m.AppDocument(namespace="n", doc_key="k", payload={"new": 1}))
    with transaction(db) as s, pytest.raises(InTheWay) as refused:
        undo(s, change_id, ANA)
    assert [b.title for b in refused.value.blocked_by] == ["Edited in app_documents"]


def test_undo_once_and_only_known_changes(pair, client):  # AC-5
    change = _merge(client, *pair)
    _undo(client, change)
    again = _undo(client, change)
    assert (again.status_code, again.json()["detail"]) == (409, "Already undone.")
    unknown = _undo(client, {"change_id": uuid.uuid4()})
    assert (unknown.status_code, unknown.json()["detail"]) == (404, "Unknown change.")


def test_preview_counts_and_changes_nothing(db, pair, client):  # AC-6  # noqa: F811
    before = _rows(db)
    answer = client.get("/api/data-hub/companies/merge-preview", params={"keep": str(pair[0]), "drop": str(pair[1])})
    assert answer.status_code == 200
    moves = {move["what"]: move["rows"] for move in answer.json()["moves"]}
    assert (moves["Holdings"], moves["Documents"], moves["Values"]) == (1, 1, 2)  # the fact and its observation
    assert _rows(db) == before


def test_merge_undo_merge_again(pair, client):  # AC-7
    first = _merge(client, *pair)
    _undo(client, first)
    second = _merge(client, *pair)
    listed = client.get("/api/data-hub/changes", params={"kind": "merge"}).json()
    assert [(c["change_id"], c["undone_at"] is None) for c in listed] == [(second["change_id"], True), (first["change_id"], False)]
    older = client.get("/api/data-hub/changes", params={"before": listed[0]["at"], "limit": 1}).json()
    assert [c["change_id"] for c in older] == [first["change_id"]]
    assert client.get("/api/data-hub/changes", params={"kind": "release"}).json() == []


def test_refusals(db, pair, client):  # AC-8  # noqa: F811
    keep, drop = map(str, pair)
    same = client.post("/api/data-hub/companies/merge", json={"keep": keep, "drop": keep})
    assert (same.status_code, same.json()["detail"]) == (422, "cannot merge a company into itself")
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    before = _rows(db)
    assert client.post("/api/data-hub/companies/merge", json={"keep": keep, "drop": drop}).status_code == 403
    assert _rows(db) == before


def test_every_table_is_journalled(db):  # AC-9  # noqa: F811
    with transaction(db) as s:
        journalled = set(s.scalars(text("SELECT tgrelid::regclass::text FROM pg_trigger WHERE tgname = 'trg_change_journal'")))
        missing = set(_tables(s)) - NOT_JOURNALLED - journalled
    assert not missing, f"call `SELECT arp_journal_table('<table>')` in the migration that creates: {sorted(missing)}"


def test_only_writes_inside_the_block_are_journalled(db):  # AC-10  # noqa: F811
    with transaction(db) as s:
        s.execute(text("INSERT INTO companies (name) VALUES ('before')"))
        with recording(s, "test", "t", ANA):
            s.execute(text("INSERT INTO companies (name) VALUES ('inside')"))
        s.execute(text("UPDATE companies SET name = 'after' WHERE name = 'before'"))
        s.execute(text("DELETE FROM companies WHERE name = 'after'"))
        assert s.execute(text("SELECT op, new_row ->> 'name' FROM change_journal")).all() == [("I", "inside")]


def test_json_null_and_sql_null_come_back_as_they_were(db):  # AC-86  # noqa: F811
    with transaction(db) as s:
        s.execute(text("CREATE TABLE zz_nulls (id int PRIMARY KEY, j jsonb, twice int GENERATED ALWAYS AS (id * 2) STORED)"))
        s.execute(text("SELECT arp_journal_table('zz_nulls')"))
        s.execute(text("INSERT INTO zz_nulls (id, j) VALUES (1, 'null'), (2, NULL), (3, 'null'), (4, NULL)"))
        before = s.execute(text("SELECT id, j IS NULL, twice FROM zz_nulls ORDER BY id")).all()
        with recording(s, "test", "t", ANA) as change:
            s.execute(text("DELETE FROM zz_nulls WHERE id < 3"))
            s.execute(text("UPDATE zz_nulls SET j = '1' WHERE id >= 3"))
        undo(s, change.change_id, ANA)
        assert s.execute(text("SELECT id, j IS NULL, twice FROM zz_nulls ORDER BY id")).all() == before


def test_a_release_is_in_the_way_and_goes_back_elsewhere(db, pair, client):  # AC-87  # noqa: F811
    change = _merge(client, *pair)
    with transaction(db) as s, recording(s, RELEASE, "November 2026", ANA) as release:
        s.execute(text("DELETE FROM holdings WHERE portfolio_id = 'P-Beta AG'"))
        s.execute(text(HOLDING), {"p": "P-Beta AG", "sec": "DE000B000002", "c": pair[0]})
        release_id = str(release.change_id)
    answer = _undo(client, change)
    assert answer.status_code == 409
    assert answer.json()["detail"]["blocked_by"] == [{"change_id": release_id, "kind": "release", "title": "November 2026"}]
    refused = _undo(client, {"change_id": release_id})
    assert (refused.status_code, refused.json()["detail"]) == (409, "Go back on the page Release.")


def test_history_a_release_wrote_stays(db):  # decision 2, keep_inserted  # noqa: F811
    with transaction(db) as s:
        with recording(s, RELEASE, "r", ANA) as change:
            s.execute(text("INSERT INTO portfolio_events (stream, company_id, payload) VALUES ('news', 'c', '{}')"))
            s.execute(text("INSERT INTO companies (name) VALUES ('inside')"))
        undo(s, change.change_id, ANA, keep_inserted=("portfolio_events",))
        assert s.scalar(text("SELECT count(*) FROM portfolio_events")) == 1
        assert s.scalar(text("SELECT count(*) FROM companies WHERE name = 'inside'")) == 0


def test_the_command_line_merge_can_be_undone(db, pair, client):  # decision 5  # noqa: F811
    before = _rows(db)
    assert _cli("merge", *map(str, pair)).exit_code == 0
    [change] = client.get("/api/data-hub/changes").json()
    assert change["by_name"] == "Command line"
    assert _undo(client, change).status_code == 200 and _rows(db) == before


def test_a_refused_merge_leaves_no_change(db, pair):  # noqa: F811
    with pytest.raises(ValueError), transaction(db) as s:
        merge_companies(s, pair[0], uuid.uuid4(), ANA)
    with transaction(db) as s:
        assert s.scalar(text("SELECT count(*) FROM data_changes")) == 0


def _put_holding(s, portfolio, security, company):
    s.execute(text(HOLDING), {"p": portfolio, "sec": security, "c": company})


def test_holdings_and_votes_loaded_after_the_merge_go_back_too(db, pair, client):  # noqa: F811
    keep, drop = pair
    with transaction(db) as s:
        _put_holding(s, "P-apart", "DE000B000002", keep)  # held apart from its security before the merge: not the merge's doing
    change = _merge(client, keep, drop)
    with transaction(db) as s:
        _put_holding(s, "P-later", "DE000B000002", keep)
        _put_holding(s, "P-own", "DE000A000001", keep)
        s.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, company_uuid) VALUES ('m', 't', 'DE000B000002', :c)"), {"c": keep})
        s.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, company_uuid) VALUES ('i', 't', 'm', :c)"), {"c": keep})
        s.execute(text("INSERT INTO vote_decisions (decision_id, source, item_id, vote, company_uuid) VALUES ('d', 't', 'i', 'for', :c)"), {"c": keep})
    assert _undo(client, change).status_code == 200
    with transaction(db) as s:
        held = dict(s.execute(text("SELECT portfolio_id, company_id FROM holdings")).all())
        votes = [s.scalar(text(f"SELECT company_uuid FROM {table}")) for table in ("vote_meetings", "vote_items", "vote_decisions")]
    assert held == {"P-Alpha": keep, "P-Beta AG": drop, "P-apart": keep, "P-later": drop, "P-own": keep}
    assert votes == [drop] * 3


@pytest.mark.parametrize("filed_under", ["DE000A000001", "DE000B000002"])
def test_what_is_loaded_under_a_stewardship_company_the_merge_added_does_not_block_the_undo(db, pair, client, filed_under):  # noqa: F811
    keep, drop = map(str, pair)
    with transaction(db) as s:
        s.execute(text("UPDATE securities SET company_id = company_uuid::text"))
        s.execute(text("INSERT INTO stw_companies (company_id, source, name) VALUES (:d, 'app', 'Beta AG')"), {"d": drop})
    change = _merge(client, keep, drop)
    with transaction(db) as s:
        s.execute(text("INSERT INTO securities (security_id, isin, name, asset_class, currency, company_uuid, company_id)"
                       " VALUES ('later', 'DE000B000002', 'x', 'equity', 'EUR', CAST(CAST(:k AS text) AS uuid), CAST(:k AS text))"), {"k": keep})
        s.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, company_uuid, company_id)"
                       " VALUES ('m', 't', :isin, CAST(CAST(:k AS text) AS uuid), CAST(:k AS text))"), {"k": keep, "isin": filed_under})
    assert _undo(client, change).status_code == 200
    owner = drop if filed_under == "DE000B000002" else keep
    with transaction(db) as s:
        assert s.execute(text("SELECT company_uuid::text, company_id FROM securities WHERE security_id = 'later'")).one() == (drop, drop)
        assert s.execute(text("SELECT company_uuid::text, company_id FROM vote_meetings")).one() == (owner, owner)
        assert set(s.scalars(text("SELECT company_id FROM stw_companies"))) == {drop, owner}  # the added one stays only while it is used


def test_an_alert_rule_edited_since_the_merge_gets_its_companies_back(db, pair, client):  # noqa: F811
    keep, drop = map(str, pair)
    with transaction(db) as s:
        s.execute(text("INSERT INTO app_documents (namespace, doc_key, payload) VALUES ('alert_rules', 'x', CAST(:p AS jsonb))"),
                  {"p": json.dumps({"company_ids": [drop], "name": "a"})})
    change = _merge(client, keep, drop)
    with transaction(db) as s:
        s.execute(text("UPDATE app_documents SET payload = payload || '{\"name\": \"b\"}'"))
    assert _undo(client, change).status_code == 200
    with transaction(db) as s:
        assert s.scalar(text("SELECT payload FROM app_documents")) == {"company_ids": [drop], "name": "b"}


def test_a_restricted_company_stays_restricted(db, pair, client):  # noqa: F811
    keep, drop = pair
    with transaction(db) as s:
        s.get_one(m.Company, drop).is_restricted = True
    change = _merge(client, keep, drop)
    with transaction(db) as s:
        assert s.get_one(m.Company, keep).is_restricted
    _undo(client, change)
    with transaction(db) as s:
        assert not s.get_one(m.Company, keep).is_restricted and s.get_one(m.Company, drop).is_restricted


def test_the_kept_company_takes_over_a_country_and_sector_it_does_not_have(db, pair, client):  # noqa: F811
    keep, drop = pair

    def set_and_read(**wanted):
        with transaction(db) as s:
            for name, value in wanted.items():
                setattr(s.get_one(m.Company, keep if name.startswith("keep") else drop), name.split("_")[1], value)
            return s.get_one(m.Company, keep).country, s.get_one(m.Company, keep).sector

    set_and_read(keep_country=None, keep_sector="Unknown", drop_country="DE", drop_sector="Materials")
    change = _merge(client, keep, drop)
    assert set_and_read() == ("DE", "Materials")
    _undo(client, change)
    assert set_and_read(keep_country="FR") == ("FR", "Unknown")
    _merge(client, keep, drop)
    assert set_and_read() == ("FR", "Materials")


def test_opposite_merges_at_the_same_time(db, pair):  # noqa: F811
    keep, drop = pair
    with ThreadPoolExecutor(1) as pool, transaction(db) as first:
        merge_companies(first, keep, drop, ANA)

        def opposite():
            with transaction(db) as second:
                merge_companies(second, drop, keep, ANA)

        waiting = pool.submit(opposite)
        with pytest.raises(TimeoutError):
            waiting.result(timeout=1)  # it waits for the first merge
        first.commit()
        with pytest.raises(ValueError, match="was merged into"):
            waiting.result(timeout=20)


def test_undo_under_another_time_zone(db):  # noqa: F811
    with transaction(db) as s:
        s.execute(text("SET LOCAL timezone = 'Asia/Tokyo'"))
        with recording(s, "test", "t", ANA) as change:
            s.add(m.AppDocument(namespace="n", doc_key="k", payload={}))
        change_id = change.change_id
    with transaction(db) as s:
        s.execute(text("SET LOCAL timezone = 'Europe/Berlin'"))
        undo(s, change_id, ANA)
        assert s.scalar(text("SELECT count(*) FROM app_documents")) == 0
        assert s.scalar(text("SHOW timezone")) == "Europe/Berlin"


def _entry(company, *themes):
    return {"company_uuid": str(company), "themes": list(themes)}


@pytest.mark.parametrize("edited", ["another company", "the kept company"])
def test_a_later_edit_of_an_engagement_list(db, pair, client, edited):  # noqa: F811
    keep, drop = map(str, pair)
    line = {"company_uuid": drop, "action": "added"}
    listed = m.AppDocument(namespace="engagement_lists", doc_key="2026", payload={
        "entries": [_entry(keep, "Pay"), _entry(drop, "Climate")], "history": [line]})  # fmt: skip
    with transaction(db) as s:
        s.add(listed)
    change = _merge(client, keep, drop)
    other = str(uuid.uuid4())
    changed = other if edited == "another company" else keep
    with transaction(db) as s:
        row = s.scalars(select(m.AppDocument)).one()
        entries = [e for e in row.payload["entries"] if e["company_uuid"] != changed]
        later = {"company_uuid": changed, "action": "themes"}
        row.payload = {"entries": [*entries, _entry(changed, "Tax")], "history": [*row.payload["history"], later]}
    answer = _undo(client, change)
    with transaction(db) as s:
        payload = s.scalars(select(m.AppDocument)).one().payload
    if changed == keep:
        assert answer.json()["detail"]["blocked_by"] == [{"change_id": None, "kind": None, "title": "Edited in app_documents"}]
        return
    assert answer.status_code == 200
    assert payload == {"entries": [_entry(keep, "Pay"), _entry(drop, "Climate"), _entry(other, "Tax")], "history": [line, later]}


def test_going_back_after_an_undone_merge(db, pair, client):  # noqa: F811
    """The undo of the merge gives a holding the release wrote back to the dropped company; the release can still be undone."""
    keep, drop = pair
    before = _rows(db)
    merged = _merge(client, keep, drop)
    with transaction(db) as s:
        with recording(s, RELEASE, "November 2026", ANA) as release:
            _put_holding(s, "P-released", "DE000B000002", keep)
        release_id = release.change_id
    second = _merge(client, _company_of(db), keep)
    with transaction(db) as s, pytest.raises(InTheWay) as refused:
        undo(s, release_id, ANA)
    assert [str(b.change_id) for b in refused.value.blocked_by] == [second["change_id"]]  # a merge that still counts blocks
    assert _undo(client, second).status_code == 200 and _undo(client, merged).status_code == 200
    with transaction(db) as s:
        undo(s, release_id, ANA)
        s.execute(text("DELETE FROM companies WHERE name = 'Gamma'"))
    assert _rows(db) == before


def _company_of(dsn):
    with transaction(dsn) as s:
        gamma = m.Company(name="Gamma")
        s.add(gamma)
        s.flush()
        return gamma.id


def test_undo_takes_rows_added_to_two_tables_in_turn_table_by_table(db):  # noqa: F811
    """As an ESG load writes them: a security and the holding that points at it, again and again."""
    with transaction(db) as s:
        company = _company(s, "Alpha", "DE000A000001")
    before = _rows(db)
    with transaction(db) as s, recording(s, "load", "Load", ANA) as change:
        for n in range(30):
            s.execute(text("INSERT INTO securities (security_id, name, asset_class, currency) VALUES (:sec, 'x', 'equity', 'EUR')"), {"sec": f"S{n}"})
            s.execute(text(HOLDING), {"p": "P", "sec": f"S{n}", "c": company})
        change_id = change.change_id
    statements = []
    with transaction(db) as s:
        event.listen(s.connection().engine, "before_cursor_execute", count := lambda *args: statements.append(args[2]))
        undo(s, change_id, ANA)
        event.remove(s.connection().engine, "before_cursor_execute", count)
    assert _rows(db) == before
    assert sum("DELETE FROM" in statement for statement in statements) == 2
