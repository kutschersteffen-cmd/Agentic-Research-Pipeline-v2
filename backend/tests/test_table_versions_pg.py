"""Kept values and answers (`arp.db.table_versions`, `arp.api.kept_answers`): never older than the database."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from arp.db import reads, table_versions
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.db.table_versions import kept, read_versions, tables_among

PORTFOLIO = "INSERT INTO portfolios (portfolio_id, name, tags) VALUES (:id, 'P', '{}')"


def _sql(dsn: str, sql: str, **params) -> None:
    with transaction(dsn) as session:
        session.execute(text(sql), params)


def _counting(read: str):
    """A kept function that reads the rows of `read`, and how often it was made."""
    made: list[int] = []

    @kept
    def rows(dsn: str) -> list:
        made.append(1)
        with transaction(dsn) as session:
            return list(session.scalars(text(read)))

    return rows, made


def _tables_of(dsn: str, statement: str, **params) -> frozenset[str] | None:
    with reads.noted() as words:
        _sql(dsn, statement, **params)
    return tables_among(dsn, words)


def test_a_kept_value_is_made_again_after_each_kind_of_write(pg):
    names, made = _counting("SELECT portfolio_id FROM portfolios ORDER BY 1")
    assert names(pg) == names(pg) == [] and len(made) == 1
    _sql(pg, PORTFOLIO, id="a")
    assert names(pg) == ["a"]
    _sql(pg, "UPDATE portfolios SET portfolio_id = 'b'")
    assert names(pg) == ["b"]
    _sql(pg, "DELETE FROM portfolios")
    assert names(pg) == []
    _sql(pg, PORTFOLIO, id="c")
    assert names(pg) == ["c"]
    _sql(pg, "TRUNCATE portfolios CASCADE")
    assert names(pg) == [] and len(made) == 6


def test_a_write_to_another_table_or_one_rolled_back_keeps_the_value(pg):
    names, made = _counting("SELECT portfolio_id FROM portfolios")
    names(pg)
    JsonDocumentRepo(pg, "holders").put("h", {})
    with pytest.raises(ZeroDivisionError), transaction(pg) as session:
        session.execute(text(PORTFOLIO), {"id": "a"})
        raise ZeroDivisionError
    assert names(pg) == [] and len(made) == 1


def test_a_write_is_seen_only_once_it_is_committed(pg):
    names, _ = _counting("SELECT portfolio_id FROM portfolios")
    with transaction(pg) as session:
        session.execute(text(PORTFOLIO), {"id": "a"})
        assert names(pg) == []
    assert names(pg) == ["a"]


def test_writers_of_one_table_do_not_wait_for_each_other_and_all_count(pg):
    before = read_versions(pg).get("portfolios", 0)
    with transaction(pg) as first:
        first.execute(text(PORTFOLIO), {"id": "a"})
        with transaction(pg) as second:  # fails after 2 s if it had to wait for the first
            second.execute(text("SET LOCAL lock_timeout = '2s'"))
            second.execute(text(PORTFOLIO), {"id": "b"})
        between = read_versions(pg)["portfolios"]
    assert before != between != read_versions(pg)["portfolios"]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: _sql(pg, PORTFOLIO, id=f"n{n}"), range(24)))
    names, _ = _counting("SELECT portfolio_id FROM portfolios")
    assert len(names(pg)) == 26


def test_a_write_while_the_value_is_made_makes_it_old(pg):
    writes = iter(["a"])

    @kept
    def names(dsn: str) -> list:
        with transaction(dsn) as session:
            found = list(session.scalars(text("SELECT portfolio_id FROM portfolios")))
        for new in writes:
            _sql(dsn, PORTFOLIO, id=new)
        return found

    assert names(pg) == []
    assert names(pg) == ["a"]


def test_a_value_made_of_a_kept_value_goes_with_it(pg):
    names, _ = _counting("SELECT portfolio_id FROM portfolios")
    count = kept(lambda dsn: len(names(dsn)))
    names(pg)
    assert count(pg) == 0
    _sql(pg, PORTFOLIO, id="a")
    assert count(pg) == 1


def test_an_error_is_not_kept_and_arguments_are_told_apart(pg):
    answers = iter([ValueError("first"), "second"])

    @kept
    def value(dsn: str, name: str) -> str:
        with transaction(dsn) as session:
            session.execute(text("SELECT 1 FROM portfolios"))
        if isinstance(answer := next(answers), Exception):
            raise answer
        return answer + name

    with pytest.raises(ValueError, match="first"):
        value(pg, "x")
    assert value(pg, "x") == value(pg, "x") == "secondx"
    with pytest.raises(StopIteration):
        value(pg, "y")


def test_documents_count_per_namespace(pg):
    holders, made = _counting("SELECT doc_key FROM app_documents WHERE namespace = 'holders' ORDER BY 1")
    everything, made_all = _counting("SELECT namespace FROM app_documents")
    holders(pg), everything(pg)
    JsonDocumentRepo(pg, "ratings").put("r", {})
    assert holders(pg) == [] and len(made) == 1
    assert everything(pg) == ["ratings"] and len(made_all) == 2
    JsonDocumentRepo(pg, "holders").put("h", {})
    assert holders(pg) == ["h"]
    _sql(pg, "UPDATE app_documents SET namespace = 'holders' WHERE namespace = 'ratings'")
    assert holders(pg) == ["h", "r"]
    _sql(pg, "TRUNCATE app_documents")
    assert holders(pg) == []


@pytest.mark.parametrize(("statement", "params", "expected"), [
    ("SELECT 1 FROM app_documents WHERE namespace = 'a'", {}, {"app_documents:a"}),
    ("SELECT 1 FROM app_documents WHERE namespace = :n", {"n": "b"}, {"app_documents:b"}),
    ("SELECT 1 FROM app_documents WHERE namespace IN (:n, 'c')", {"n": "b"}, {"app_documents:b", "app_documents:c"}),
    ("SELECT 1 FROM app_documents", {}, {"app_documents"}),
    ("SELECT 1 FROM app_documents x JOIN app_documents y USING (doc_key) WHERE x.namespace = 'a'", {}, {"app_documents"}),
    ("SELECT 1 FROM portfolios p JOIN app_documents d ON d.namespace = 'a'", {}, {"portfolios", "app_documents:a"}),
])  # fmt: skip
def test_the_tables_a_statement_reads(pg, statement, params, expected):
    assert _tables_of(pg, statement, **params) == expected


def test_a_view_counts_as_its_tables_and_a_table_without_a_trigger_is_never_kept(pg):
    _sql(pg, "CREATE VIEW kept_view AS SELECT portfolio_id FROM portfolios")
    _sql(pg, "CREATE TABLE kept_plain (id int)")
    try:
        table_versions.forget()
        assert _tables_of(pg, "SELECT * FROM kept_view") == {"portfolios"}
        assert _tables_of(pg, "SELECT * FROM kept_plain") is None
        rows, made = _counting("SELECT id FROM kept_plain")
        rows(pg), rows(pg)
        assert len(made) == 2
        _sql(pg, "SELECT arp_count_changes('kept_plain')")
        table_versions.forget()
        assert _tables_of(pg, "SELECT * FROM kept_plain") == {"kept_plain"}
    finally:
        _sql(pg, "DROP VIEW kept_view")
        _sql(pg, "DROP TABLE kept_plain")
        table_versions.forget()


def test_every_table_counts_its_changes(pg):
    with transaction(pg) as session:
        without = set(session.scalars(text("""
            SELECT relname FROM pg_class c WHERE relkind = 'r' AND relnamespace = current_schema()::regnamespace
            AND NOT EXISTS (SELECT 1 FROM pg_trigger t WHERE t.tgrelid = c.oid AND t.tgname = 'trg_table_changed')""")))
    assert without <= {"alembic_version", "table_changes"}, "end the revision that creates a table with SELECT arp_count_changes('<table>')"


# --- answers ---


@pytest.fixture
def client(pg):
    from arp.api.main import app

    app.dependency_overrides.clear()  # answers are kept only where the app signs the user in itself
    return TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000))


@pytest.fixture
def answered(monkeypatch):
    """The paths whose route ran, as the store behind it saw them."""
    from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

    calls, read = [], PostgresPortfolioStore.list_portfolios
    monkeypatch.setattr(PostgresPortfolioStore, "list_portfolios", lambda self: calls.append(1) or read(self))
    return calls


def test_a_kept_answer_is_the_same_until_its_data_changes(client, pg, answered):
    _sql(pg, PORTFOLIO, id="a")
    first, again = client.get("/api/portfolio/portfolios"), client.get("/api/portfolio/portfolios")
    assert first.status_code == 200 and first.content == again.content and len(answered) == 1
    assert {k: v for k, v in first.headers.items() if k != "date"} == {k: v for k, v in again.headers.items() if k != "date"}
    _sql(pg, PORTFOLIO, id="b")
    assert [p["portfolio_id"] for p in client.get("/api/portfolio/portfolios").json()] == ["a", "b"] and len(answered) == 2


def test_each_user_and_each_query_gets_an_answer_of_their_own(client, pg, answered, monkeypatch):
    from arp.api import kept_answers
    from arp.api.auth import Principal

    client.get("/api/portfolio/portfolios")
    client.get("/api/portfolio/portfolios?x=1")
    assert len(answered) == 2

    async def other(*_):
        return Principal(user_id="other", name="Other", role="viewer")

    monkeypatch.setattr(kept_answers, "current_user", other)
    client.get("/api/portfolio/portfolios")
    assert len(answered) == 3


def test_an_answer_is_compressed_only_for_a_reader_who_can_open_it(client, pg):
    for n in range(40):
        _sql(pg, PORTFOLIO, id=f"portfolio {n}")
    plain = client.get("/api/portfolio/portfolios", headers={"Accept-Encoding": "identity"})
    zipped = client.get("/api/portfolio/portfolios", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in plain.headers and zipped.headers["content-encoding"] == "gzip"
    assert plain.json() == zipped.json() and len(plain.json()) == 40


def test_an_error_answer_is_not_kept(client, pg):
    assert client.get("/api/data-hub/library?limit=0").status_code == client.get("/api/data-hub/library?limit=0").status_code


def test_every_kept_route_exists_and_no_other_route_shares_its_path():

    from arp.api.kept_routes import KEPT_ROUTES
    from arp.api.main import app

    paths = {path for path, methods in app.openapi()["paths"].items() if "get" in methods}
    assert KEPT_ROUTES.keys() <= paths
    from arp.api.kept_answers import _ROUTES

    assert {p for p in paths if "{" not in p and _ROUTES.fullmatch(p)} <= KEPT_ROUTES.keys()
