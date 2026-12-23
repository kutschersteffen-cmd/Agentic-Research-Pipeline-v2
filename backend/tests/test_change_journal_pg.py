"""A merge as a recorded change and its undo (spec data-hub, slice 1): AC-1..AC-10, AC-86, AC-87."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from arp.api.auth import current_user
from arp.api.main import app
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.change_journal import RELEASE, InTheWay, recording, undo
from arp.db.session import transaction
from arp.domains.data_hub.public import merge_companies
from tests.test_company_merge_fixes import _cli, _company, _fact, db  # noqa: F401

ANA = Principal(user_id="ana", name="Ana", role="analyst")
NOT_JOURNALLED = {"data_changes", "change_journal", "jobs", "alembic_version"}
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
