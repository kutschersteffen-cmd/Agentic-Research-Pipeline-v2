"""Company merge fixes (spec company-merge-fixes, audit bundle H10): AC-1..AC-27."""

import os
import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from alembic import command
from sqlalchemy import create_engine, make_url, pool, select, text
from typer.testing import CliRunner

from arp.cli.db import db_app
from arp.db import models as m
from arp.db.companies import merge, resolve
from arp.db.company_list import list_companies
from arp.db.company_view import _holders, identifiers_of, resolve_ref, search
from arp.db.observations import ObservationIn, record
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.schemas.common import CompanyRef
from arp.storage.postgres_portfolio_store import positions_by_identifier


@pytest.fixture
def db(monkeypatch):
    """A new database at Alembic head, also the app's DSN. Dropped afterwards."""
    from arp.config import get_settings
    from arp.db.migrations import alembic_config

    base = os.environ.get("ARP_TEST_POSTGRES_DSN")
    if not base:
        pytest.fail("ARP_TEST_POSTGRES_DSN is required: docker compose up -d postgres", pytrace=False)
    name = f"arp_merge_{uuid.uuid4().hex[:10]}"
    admin = create_engine(base, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(base).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        command.upgrade(alembic_config(dsn), "head")
        monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
        get_settings.cache_clear()
        yield dsn
    finally:
        get_settings.cache_clear()
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def _cli(*args):
    return CliRunner().invoke(db_app, ["companies", *args])


def _merged(a, b):
    out = _cli("merge", str(a), str(b))
    assert out.exit_code == 0, out.output


def _company(s, name, isin=None):
    ids = [("ISIN", isin)] if isin else [("UNIVERSE", name.lower())]
    return resolve(s, ids, name=name, allow_create=True).company_id


def _two(db, names=("zz-merge-a", "zz-merge-b")):
    with transaction(db) as s:
        return _company(s, names[0], "DE000A000001"), _company(s, names[1], "DE000B000002")


def _sql(db, sql, **params):
    with transaction(db) as s:
        s.execute(text("SET LOCAL session_replication_role = replica"))  # fixtures skip foreign keys they do not test
        return s.execute(text(sql), params)


def _scalar(db, sql, **params):
    with transaction(db) as s:
        return s.execute(text(sql), params).scalar()


def _run(db, run_id="r1"):
    with transaction(db) as s:
        s.add(m.Run(run_id=run_id, run_type="extraction", status=m.RunStatus.COMPLETED))


def test_a_pair_in_one_run_merges(db):  # AC-1, AC-1b, AC-1c
    a, b = _two(db)
    _run(db)
    with transaction(db) as s:
        s.add_all(m.RunCompany(run_id="r1", company_id=c, ordinal=i, ref={"k": i}) for i, c in enumerate((a, b)))
        s.add_all(m.RunResult(run_id="r1", result_key=f"k{i}", company_id=c, result={}) for i, c in enumerate((a, b)))
    out = _cli("merge", str(a), str(b))
    assert out.exit_code == 0
    with transaction(db) as s:
        assert s.execute(select(m.RunCompany.company_id, m.RunCompany.ref)).all() == [(a, {"k": 0})]
        assert set(s.scalars(select(m.RunResult.company_id))) == {a}


def test_shared_relation_theme_exposure_and_held_document_merge(db):  # AC-2, AC-3, AC-3b
    a, b = _two(db)
    with transaction(db) as s:
        x = _company(s, "zz-merge-x", "DE000X000003")
        s.add_all(m.CompanyRelation(subject_id=c, object_id=x, kind="supplier_of", source="t",
                                    effective_date=date(2024, 1, 1), published_at=date(2024, 6, 1)) for c in (a, b))
        s.add(m.Document(doc_id="d1", company_id=a, doc_type="annual_report", title="t", content_key="k"))
    _run(db)
    for c in (a, b):
        _sql(db, "INSERT INTO run_held_documents (run_id, company_id, doc_id) VALUES ('r1', :c, 'd1')", c=c)
        _sql(db, "INSERT INTO company_theme_exposures (company_id, run_id, taxonomy_id, taxonomy_version, node_id, activity_id, "
                 "verdict, exposure_estimate) VALUES (:c, 'r1', 't', 1, 'n1', 'a1', 'include', 'minor')", c=c)
    _merged(a, b)
    assert _scalar(db, "SELECT count(*) FROM company_relations WHERE subject_id = :a AND object_id = :x", a=a, x=x) == 1
    assert _scalar(db, "SELECT count(*) FROM company_relations WHERE subject_id = :b", b=b) == 0
    for table in ("run_held_documents", "company_theme_exposures"):
        assert _scalar(db, f"SELECT count(*) FROM {table} WHERE company_id = :a", a=a) == 1
        assert _scalar(db, f"SELECT count(*) FROM {table} WHERE company_id = :b", b=b) == 0


def _text_id_fixture(db, a, b):
    chunk = ("INSERT INTO document_chunks (chunk_id, doc_id, company_id, doc_type, content_key, parser_version, chunker_version, "
             "section_id, char_start, char_end, page, token_count, text) VALUES (:id, 'd1', :c, 'ar', 'k', 'p', 'c', 's', 0, 1, 1, 1, 'x')")
    for i, c in enumerate((str(b), str(b), str(b), str(a))):
        _sql(db, chunk, id=f"c{i}", c=c)
    other = str(uuid.uuid4())
    _sql(db, "INSERT INTO portfolio_events (stream, company_id, payload) VALUES ('news', :c, '{}'), ('news', :o, '{}')", c=str(b), o=other)
    _sql(db, "INSERT INTO portfolio_observations (company_id, field_id, observed_at, source, payload) "
             "VALUES (:c, 'f', '2026-12-01T00:00:00Z', 's', '{}')", c=str(b))
    _sql(db, "INSERT INTO ontology_action_logs (action_id, action_kind, status, target_entity_kind, target_entity_id, rationale, "
             "proposed_by, proposed_at, company_id) VALUES ('a1', 'k', 's', 'e', 'i', 'r', 'p', now(), :c)", c=str(b))
    _sql(db, "INSERT INTO desk_chats (id, owner_id, title) VALUES (1, 'o', 't')")
    _sql(db, "INSERT INTO desk_uploads (chat_id, owner_id, filename, stored_path, size_bytes, sha256, saved_company_id, "
             "detected_company_id) VALUES (1, 'o', 'f', 'p', 1, 's', :c, :c)", c=str(b))
    return other


def test_merge_moves_text_ids_and_json_ids(db):  # AC-4, AC-5, AC-5b, AC-6
    a, b = _two(db)
    other = _text_id_fixture(db, a, b)
    payload = f'{{"companies": [{{"company_uuid": "{b}"}}, {{"company_uuid": "{b}"}}]}}'
    _sql(db, "INSERT INTO app_documents (namespace, doc_key, payload) VALUES ('theme_tracking', '2026-W50', CAST(:p AS jsonb)), "
             "('elsewhere', 'k', CAST(:p AS jsonb))", p=payload)
    _merged(a, b)
    assert _scalar(db, "SELECT count(*) FROM document_chunks WHERE company_id = :a", a=str(a)) == 4
    assert _scalar(db, "SELECT count(*) FROM document_chunks WHERE company_id = :b", b=str(b)) == 0
    for table, col in (("portfolio_events", "company_id"), ("portfolio_observations", "company_id"),
                       ("ontology_action_logs", "company_id"), ("desk_uploads", "saved_company_id"),
                       ("desk_uploads", "detected_company_id")):
        assert _scalar(db, f"SELECT count(*) FROM {table} WHERE {col} = :a", a=str(a)) == 1
        assert _scalar(db, f"SELECT count(*) FROM {table} WHERE {col} = :b", b=str(b)) == 0
    assert _scalar(db, "SELECT count(*) FROM portfolio_events WHERE company_id = :o", o=other) == 1
    moved = _scalar(db, "SELECT payload::text FROM app_documents WHERE namespace = 'theme_tracking'")
    assert moved.count(str(a)) == 2 and str(b) not in moved
    assert str(b) in _scalar(db, "SELECT payload::text FROM app_documents WHERE namespace = 'elsewhere'")


def test_merge_refuses_a_pair_it_cannot_merge(db):  # AC-7, AC-7b, AC-8, AC-9, AC-9b
    a, b = _two(db)
    with transaction(db) as s:
        z = _company(s, "zz-merge-z", "DE000Z000004")
        record(s, [ObservationIn(
            company_id=a, field_id="revenue", field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=date(2025, 12, 31),
            value=1, value_state=m.ValueState.FOUND, route=m.Route.AUTO_ACCEPT)])
        s.add(m.CompanyClassification(company_id=a, scheme="GICS", code="101010", basis="reported", source="t"))
    out = _cli("merge", str(a), str(a))
    assert out.exit_code == 1 and out.output.splitlines()[0] == "cannot merge a company into itself"
    assert _scalar(db, "SELECT count(*) FROM company_facts WHERE company_id = :a AND valid_to IS NULL", a=a) == 1
    assert _scalar(db, "SELECT count(*) FROM company_classifications WHERE company_id = :a AND valid_to IS NULL", a=a) == 1
    assert _scalar(db, "SELECT count(*) FROM company_identifiers WHERE scheme = 'MERGED_INTO'") == 0
    assert _cli("merge", str(z), str(b)).exit_code == 0
    out = _cli("merge", str(b), str(a))
    assert out.exit_code == 1 and out.output.splitlines()[0] == f"{b} was merged into {z}"
    out = _cli("merge", str(a), str(b))
    assert out.exit_code == 1 and out.output.splitlines()[0] == f"{b} was merged into {z}"
    ghost = uuid.uuid4()
    out = _cli("merge", str(a), str(ghost))
    assert out.exit_code == 1 and out.output.splitlines()[0] == f"unknown company {ghost}"


def _fact(s, company, value, route):
    record(s, [ObservationIn(
        company_id=company, field_id="revenue", field_version=1, source_kind=m.SourceKind.EXTRACTION,
        period_end=date(2025, 12, 31), value=value, value_state=m.ValueState.FOUND, route=route)])


def _current(db, company):
    with transaction(db) as s:
        return s.execute(select(m.CompanyFact.value, m.CompanyFact.status).where(
            m.CompanyFact.company_id == company, m.CompanyFact.valid_to.is_(None))).all()


def _approve(db, company):
    _sql(db, "UPDATE company_facts SET status = 'approved' WHERE company_id = :c AND valid_to IS NULL", c=company)


def test_the_better_reviewed_fact_stays(db):  # AC-10, AC-11, AC-12
    a, b = _two(db)
    with transaction(db) as s:
        _fact(s, a, 1000, m.Route.AUTO_ACCEPT)
        _fact(s, b, 999, m.Route.AUTO_ACCEPT)
    _approve(db, b)
    with transaction(db) as s:
        merge(s, a, b)
    assert _current(db, a) == [(999, m.FactStatus.APPROVED)]

    with transaction(db) as s:
        c, d = _company(s, "zz-merge-c", "DE000C000005"), _company(s, "zz-merge-d", "DE000D000006")
        _fact(s, c, 1000, m.Route.AUTO_ACCEPT)
        _fact(s, d, 999, m.Route.AUTO_ACCEPT)
    _approve(db, c)
    _sql(db, "UPDATE company_facts SET status = 'pending_review' WHERE company_id = :d AND valid_to IS NULL", d=d)
    with transaction(db) as s:
        merge(s, c, d)
    assert _current(db, c) == [(1000, m.FactStatus.APPROVED)]

    with transaction(db) as s:
        e, f = _company(s, "zz-merge-e", "DE000E000007"), _company(s, "zz-merge-f", "DE000F000008")
        _fact(s, e, 1000, m.Route.AUTO_ACCEPT)
        _fact(s, f, 999, m.Route.AUTO_ACCEPT)
    _approve(db, e)
    _approve(db, f)
    with transaction(db) as s:
        merge(s, e, f)
    assert _current(db, e) == [(1000, m.FactStatus.APPROVED)]


def test_a_run_company_merged_away_files_under_the_survivor(db):  # AC-13, AC-13b, AC-13c
    a, b = _two(db)
    with transaction(db) as s:
        z = _company(s, "zz-merge-z", "DE000Z000004")
        merge(s, a, b)
        merge(s, z, a)  # chain: b into a, a into z
    store = RunStore(db, None)
    saved = store.save_companies("r1", [CompanyRef(company_id="old", name="old export", entity_id=b)])
    assert [c.entity_id for c in saved] == [z]
    with transaction(db) as s:
        assert s.scalars(select(m.RunCompany.company_id).where(m.RunCompany.run_id == "r1")).all() == [z]


def test_merged_away_companies_leave_list_and_search(db):  # AC-14, AC-15, AC-15b, AC-16
    a, b = _two(db)
    with transaction(db) as s:
        c = _company(s, "zz-merge-c", "DE000C000005")
        merge(s, a, b)
        x = _company(s, "zz-merge-x", "DE000X000003")
        s.add(m.CompanyIdentifier(company_id=x, scheme=str(m.IdScheme.MERGED_INTO), value=str(x).upper()))  # legacy `merge X X`
        s.flush()
        listed = list_companies(s, q="zz-merge-")
        assert listed.total == 3 and {r.id for r in listed.rows} == {a, c, x}
        hits = search(s, "zz-merge-")
        assert {h.id for h in hits} == {a, c, x}
        assert not [i for h in hits for i in h.identifiers if i.scheme == "MERGED_INTO"]
        assert resolve_ref(s, str(b)) == a
        assert any(i.scheme == "MERGED_INTO" for i in identifiers_of(s, a))  # the record itself still shows the alias


class _Store:
    def __init__(self, positions, portfolios=()):
        self.positions, self.portfolios = positions, portfolios  # {date: [(isin, weight)]}

    def list_holders(self):
        return []

    def list_portfolios(self):
        return [SimpleNamespace(portfolio_id=p) for p in self.portfolios]

    def list_snapshot_dates(self, holder_id, kind="portfolio"):
        return sorted(self.positions)

    def load_snapshot(self, holder_id, as_of, kind="portfolio"):
        return [SimpleNamespace(isin=i, weight_pct=w, issuer_key=None, security_id=i) for i, w in self.positions[as_of]]

    def list_securities(self):
        return []

    def held_by_identifier(self, day):
        return positions_by_identifier(self, day)


def _holder_weights(positions, today=date(2026, 12, 20)):
    ids = [SimpleNamespace(scheme="ISIN", value="US0000000001"), SimpleNamespace(scheme="ISIN", value="US0000000002")]
    return [h.weight_pct for h in _holders(_Store(positions, ["P1"]), uuid.uuid4(), ids, today)]


def test_the_holdings_tab_sums_the_positions_of_one_holder():  # AC-17, AC-17b, AC-17c, AC-18b
    assert _holder_weights({"2026-11-30": [("US0000000001", 2.1), ("US0000000002", 1.9), ("US0000000003", 7.0)]}) == [4.0]
    assert _holder_weights({"2026-10-31": [("US0000000001", 5.0)], "2026-11-30": [("US0000000001", 2.0)]}) == [2.0]
    assert _holder_weights({"2026-11-30": [("US0000000001", None), ("US0000000002", 1.5)]}) == [1.5]
    assert _holder_weights({"2026-11-30": [("US0000000001", None)]}) == [None]


def test_constituent_import_carries_the_isin(tmp_path, pg):  # AC-18
    from openpyxl import Workbook

    from arp.portfolio.constituent_import import import_constituent_files
    from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

    wb = Workbook()
    ws = wb.active
    ws.title = "2026-10-02"
    for col, v in enumerate([None, "Name", "ISIN", "Country", "Currency", "Exchange", "Type of Security", "Rating", "Primary Listing",
                             "Industry Classification", "Weighting"], 1):
        ws.cell(row=4, column=col, value=v)
    for col, v in enumerate([None, "Apple", "US0378331005", "Vereinigte Staaten von Amerika", "USD", None, "Aktien", None, None,
                             "Informationstechnologie", 0.5], 1):
        ws.cell(row=5, column=col, value=v)
    path = tmp_path / "Constituent_IE00TESTFUND.xlsx"
    wb.save(path)
    store = PostgresPortfolioStore(pg)
    import_constituent_files(store, [path], 100.0)
    assert [h.isin for h in store.load_snapshot("portfolio_ie00testfund", "2026-10-02")] == ["US0378331005"]


def test_the_isic5_table_is_the_chained_official_mapping():  # AC-19
    import csv
    from pathlib import Path

    import arp.db.company_enrich as enrich

    rows = list(csv.DictReader((Path(enrich.__file__).parent / "reference" / "nace21_isic5.csv").open()))
    assert list(rows[0]) == ["nace21", "isic5", "rule"] and {r["rule"] for r in rows} == {"unique", "same_code"}
    table = {r["nace21"]: r["isic5"] for r in rows}
    assert len(table) >= 500 and table["20.15"] == "2012" and table["08.11"] == "0810"


def _isic_csv(tmp_path, *codes):
    path = tmp_path / "isic.csv"
    path.write_text('"ISIC Rev 5 Code","ISIC Rev 5 Title"\n' + "".join(f'"{c}","t"\n' for c in codes))
    return path


def test_isic5_enrich_uses_the_table(db, tmp_path):  # AC-20, AC-21, AC-21b
    with transaction(db) as s:
        for nace, isin in (("20.15", "DE000A000001"), ("08.11", "DE000B000002")):
            s.add(m.CompanyClassification(company_id=_company(s, nace, isin), scheme="NACE2.1", code=nace, basis="reported", source="t"))

    def run(*codes):
        return CliRunner().invoke(db_app, ["companies", "enrich", "--isic5", str(_isic_csv(tmp_path, *codes))]).stdout

    assert run("2012", "0810").startswith("0 sic, 2 isic5")
    assert run("0811").startswith("0 sic, 0 isic5")
    with transaction(db) as s:
        codes = set(s.scalars(select(m.CompanyClassification.code).where(m.CompanyClassification.scheme == "ISIC5")))
    assert codes == {"2012", "0810"}


def _legacy_merged_database(db):
    """B was merged into A by the old code: chunks and a text id stay on B, a run company was filed on B afterwards."""
    a, b = _two(db)
    _text_id_fixture(db, a, b)
    with transaction(db) as s:
        merge(s, a, b)
    _sql(db, "UPDATE document_chunks SET company_id = :b WHERE chunk_id IN ('c0', 'c1', 'c2')", b=str(b))
    _sql(db, "INSERT INTO portfolio_events (stream, company_id, payload) VALUES ('news', :b, '{}')", b=str(b))
    _run(db, "r2")
    with transaction(db) as s:
        s.add_all(m.RunCompany(run_id="r2", company_id=c, ordinal=i, ref={}) for i, c in enumerate((a, b)))
    return a, b


def _counts(db):
    tables = _scalar(db, "SELECT string_agg(table_name, ',') FROM information_schema.tables WHERE table_schema = 'public' "
                         "AND table_type = 'BASE TABLE'").split(",")
    return {t: _scalar(db, f'SELECT count(*) FROM "{t}"') for t in tables}


def test_repair_merged_dry_run_then_apply(db):  # AC-22, AC-22b, AC-22c, AC-23, AC-23b
    a, b = _legacy_merged_database(db)
    before = _counts(db)
    out = _cli("repair-merged")
    assert out.exit_code == 0
    assert out.stdout.splitlines() == ["document_chunks.company_id 3", "portfolio_events.company_id 1",
                                       "run_companies.company_id 1", "dry run: nothing written"]
    assert _counts(db) == before
    out = _cli("repair-merged", "--apply")
    assert out.exit_code == 0 and out.stdout.splitlines()[-1] == "repaired 5 rows"
    assert _scalar(db, "SELECT count(*) FROM run_companies WHERE company_id = :b", b=b) == 0
    assert _scalar(db, "SELECT count(*) FROM document_chunks WHERE company_id = :b", b=str(b)) == 0
    assert _cli("repair-merged").stdout == "nothing to repair\n"


def test_repair_follows_a_chain_to_the_final_survivor(db):  # AC-22d
    y, x = _two(db)
    with transaction(db) as s:
        z = _company(s, "zz-merge-z", "DE000Z000004")
        # the old code let Z be merged into X after X had been merged into Y
        s.add_all([m.CompanyIdentifier(company_id=y, scheme=str(m.IdScheme.MERGED_INTO), value=str(x).upper()),
                   m.CompanyIdentifier(company_id=x, scheme=str(m.IdScheme.MERGED_INTO), value=str(z).upper())])
    _sql(db, "INSERT INTO portfolio_events (stream, company_id, payload) VALUES ('news', :z, '{}')", z=str(z))
    assert _cli("repair-merged", "--apply").exit_code == 0
    assert _scalar(db, "SELECT count(*) FROM portfolio_events WHERE company_id = :y", y=str(y)) == 1
    assert _cli("repair-merged").stdout == "nothing to repair\n"


def test_repair_lists_a_company_merged_into_itself(db):  # AC-24
    a, _ = _two(db)
    with transaction(db) as s:
        _fact(s, a, 1, m.Route.AUTO_ACCEPT)
        s.add(m.CompanyIdentifier(company_id=a, scheme=str(m.IdScheme.MERGED_INTO), value=str(a).upper()))
        s.execute(text("UPDATE company_facts SET valid_to = now()"))
    out = _cli("repair-merged")
    assert out.stdout.splitlines()[0] == f"self-merged: {a}"
    assert _scalar(db, "SELECT count(*) FROM company_facts WHERE valid_to IS NULL") == 0


def test_a_clean_merge_keeps_what_it_always_kept(db):  # AC-25, AC-26
    a, b = _two(db)
    with transaction(db) as s:
        s.add_all(m.CompanyClassification(company_id=c, scheme="GICS", code="101010", basis="reported", source="t") for c in (a, b))
        s.add_all([m.CompanyRelation(subject_id=a, object_id=b, kind="supplier_of", source="t", effective_date=date(2024, 1, 1),
                                     published_at=date(2024, 6, 1)),
                   m.CompanyRelation(subject_id=b, object_id=a, kind="supplier_of", source="t", effective_date=date(2024, 1, 1),
                                     published_at=date(2024, 6, 1))])
    _merged(a, b)
    assert _scalar(db, "SELECT count(*) FROM company_classifications WHERE company_id = :a AND valid_to IS NULL", a=a) == 1
    assert _scalar(db, "SELECT count(*) FROM company_relations") == 0
    with transaction(db) as s:
        assert s.scalar(select(m.CompanyIdentifier.company_id).where(
            m.CompanyIdentifier.scheme == "MERGED_INTO", m.CompanyIdentifier.value == str(b).upper())) == a
        assert resolve_ref(s, str(b)) == a


def test_the_pr_adds_no_alembic_revision():  # AC-27
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    if subprocess.run(["git", "merge-base", "origin/main", "HEAD"], cwd=root, capture_output=True).returncode:
        pytest.skip("origin/main is not fetched")
    diff = subprocess.run(["git", "diff", "--name-only", "origin/main...HEAD", "--", "backend/migrations/versions"],
                          cwd=root, capture_output=True, text=True).stdout
    assert [f for f in diff.splitlines() if f.endswith(".py")] == []
