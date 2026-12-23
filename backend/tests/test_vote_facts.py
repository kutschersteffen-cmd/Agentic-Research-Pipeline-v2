"""stewardiq-stewardos slice 2 (facts from proxy statements, demo companies, SEC lab): the extraction schema and its
facts, `arp voting facts`, the committed 2026 proxy statements and the SEC lab route. The model is replaced by a
stand-in; the EDGAR source too. Uses the F-meeting of test_stewardship_voting_api. Skipped without ARP_TEST_POSTGRES_DSN
except the two tests that need no database."""

# ruff: noqa: F811  (the fixtures are imported from test_stewardship_voting_api and used by name)
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text

from arp.domains.stewardiq import vote_facts
from arp.domains.stewardiq.vote_facts import Read
from tests.test_stewardship_voting_api import BASE, CU1, DSN, _as, db, head_db  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
needs_db = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
TEXT = "Test Corp audit fees were $10 and other fees $2 for fiscal 2025. Anna Berg is independent. Carl Dahl sits on 4 boards."


def read_of(**fields) -> dict[str, Read]:
    return {k: v if isinstance(v, Read) else Read(*v) for k, v in fields.items()}


def stand_in(monkeypatch, read):
    async def fake(text, title, company_name, settings):
        return read

    monkeypatch.setattr(vote_facts, "read_document", fake)


def facts_of(db) -> list[dict]:
    with db.connect() as conn:
        return [
            dict(r) for r in conn.execute(text("SELECT * FROM vote_governance_facts ORDER BY fact_key, director_name")).mappings()
        ]


def test_schema_file_is_what_the_code_builds():  # the golden schema.json is never edited by hand
    path = ROOT / "backend/tests/golden/proxy_governance_facts/schema.json"
    built = vote_facts.voting_schema().model_dump(mode="json")
    assert json.loads(path.read_text()) == built, (
        "regenerate it: json.dumps(voting_schema().model_dump(mode='json'), indent=1, ensure_ascii=False)"
    )
    ids = [f["field_id"] for f in built["fields"]]
    assert len(ids) == len(set(ids)) == 70 + 20 * 8 and {"director_1_name", "director_20_roles", "fees_fiscal_period", "pay_fiscal_period"} <= set(ids)


def test_to_facts_maps_directors_fees_and_roles():  # the mapping of slice 2
    facts = vote_facts.to_facts(read_of(
        board_independence_pct=(72.7, "q1", 4), controlled_company=("false", "q2"), audit_fees=(10.0, "q3"), non_audit_fees=(2.0, "q4"),
        fees_fiscal_period=("fiscal year ended December 31, 2025", None),
        director_1_name=("Anna Berg", None), director_1_independent=(True, "q5"), director_1_roles=("board_chair, cfo, audit_committee_member", "q6"),
        director_2_independent=(True, "q7"), director_3_name=("  ", None), director_3_mandates=(3, "q8"),
        director_4_name=("Carl Dahl", None), director_4_mandates=("many", "q9"), director_4_attendance_pct=(70, "q10"),
        director_5_name=("Eva Fox", None), director_5_roles=("none", "q11"), director_6_name=("Ben Gil", None), director_6_roles=("cfo", "q12"),
    ))  # fmt: skip
    by = {(f["fact_key"], f["director_name"]): f for f in facts}
    assert set(by) == {
        ("board_independence_pct", None), ("controlled_company", None), ("audit_fees", None), ("non_audit_fees", None),
        ("independent", "Anna Berg"), ("roles", "Anna Berg"), ("attendance_pct", "Carl Dahl"), ("roles", "Eva Fox"),
    }  # a director with no name, a value that is no number or a role not on the list is dropped; "none" is a known "no role"  # fmt: skip
    assert by[("controlled_company", None)]["value_bool"] is False and by[("board_independence_pct", None)]["page"] == 4
    assert by[("roles", "Anna Berg")]["value_text"] == "board_chair,audit_committee_member"
    assert by[("roles", "Eva Fox")]["value_text"] == ""
    assert (by[("audit_fees", None)]["fiscal_period"], by[("non_audit_fees", None)]["fiscal_period"]) == ("FY2025", "FY2025")
    assert by[("board_independence_pct", None)]["fiscal_period"] is None


def test_fee_without_a_fiscal_year_is_dropped():  # AC-194, mapping part
    assert (
        vote_facts.to_facts(read_of(audit_fees=(10.0, "q"), non_audit_fees=(2.0, "q"), fees_fiscal_period=("last year", None)))
        == []
    )
    assert vote_facts.to_facts(read_of(audit_fees=(10.0, "q"), non_audit_fees=(2.0, "q"))) == []


@needs_db
def test_facts_command_stores_grounded_and_ungrounded_values(db, monkeypatch):  # AC-31b
    from typer.testing import CliRunner

    from arp import cli

    with db.begin() as conn:
        conn.execute(text("UPDATE vote_documents SET text = :t WHERE document_id = 'D1'"), {"t": TEXT})
    stand_in(monkeypatch, read_of(
        director_1_name=("Anna Berg", None), director_1_independent=(True, "Anna Berg is independent", 3),
        director_2_name=("Carl Dahl", None), director_2_mandates=(4, "Carl Dahl sits on 4 boards", 3),
        board_independence_pct=(45.0, "The board is 45% independent", 5),
    ))  # fmt: skip
    r = CliRunner().invoke(cli.app, ["voting", "facts", "--meeting", "M1", "--document", "D1"])
    assert (r.exit_code, r.output.strip()) == (0, "facts 3 stored, 2 grounded"), r.output
    got = {f["fact_key"]: f for f in facts_of(db)}
    assert {k: (f["source"], f["grounded"], f["page"], f["document_id"]) for k, f in got.items()} == {
        "independent": ("extraction", True, 3, "D1"), "mandates": ("extraction", True, 3, "D1"), "board_independence_pct": ("extraction", False, 5, "D1"),
    }  # fmt: skip
    again = CliRunner().invoke(cli.app, ["voting", "facts", "--meeting", "M1", "--document", "D1"])
    assert again.output.strip() == "facts 3 stored, 2 grounded" and len(facts_of(db)) == 3  # the same facts, not three more
    missing = CliRunner().invoke(cli.app, ["voting", "facts", "--meeting", "M1", "--document", "nope"])
    assert (missing.exit_code, "Unknown document nope" in missing.output) == (1, True)

    async def no_model(*args):
        raise RuntimeError("no key")

    monkeypatch.setattr(vote_facts, "read_document", no_model)
    down = CliRunner().invoke(cli.app, ["voting", "facts", "--meeting", "M1", "--document", "D1"])
    assert (down.exit_code, "The model could not be reached" in down.output) == (1, True)


@needs_db
def test_fee_facts_carry_the_fiscal_period(db, monkeypatch):  # AC-194
    from typer.testing import CliRunner

    from arp import cli

    run = lambda: CliRunner().invoke(cli.app, ["voting", "facts", "--meeting", "M1", "--document", "D1"])  # noqa: E731
    stand_in(
        monkeypatch, read_of(audit_fees=(10.0, TEXT[:30]), non_audit_fees=(2.0, TEXT[:30]), fees_fiscal_period=("FY2025", None))
    )
    assert run().exit_code == 0
    assert [(f["fact_key"], f["fiscal_period"]) for f in facts_of(db)] == [("audit_fees", "FY2025"), ("non_audit_fees", "FY2025")]
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts"))
    stand_in(monkeypatch, read_of(audit_fees=(10.0, TEXT[:30]), non_audit_fees=(2.0, TEXT[:30])))
    assert run().output.strip() == "facts 0 stored, 0 grounded" and facts_of(db) == []


# --- Demo data and companies -------------------------------------------------------------------------------------


@needs_db
def test_committed_proxy_statements_load_with_companies_and_grounded_facts(
    db, identifiers_cleared
):  # AC-28, AC-29, AC-30, AC-55c
    from arp.db.session import transaction
    from arp.domains.stewardiq.vote_demo import load_demo
    from arp.grounding import is_grounded

    folder = ROOT / "data/voting/proxy_2026"
    readme = (folder / "README.md").read_text()
    for entry in json.loads((folder / "documents.json").read_text()):  # AC-30
        digest = hashlib.sha256((folder / "documents" / entry["file"]).read_bytes()).hexdigest()
        assert digest in readme and entry["source_url"] in readme, entry["file"]
    with db.begin() as conn:
        for n, (isin, day) in enumerate([("US49456B1017", "2026-05-13"), ("US6703461052", "2026-05-14")]):
            conn.execute(
                text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES (:m, 't', :i, :d)"),
                {"m": f"R{n}", "i": isin, "d": f"{day}T00:00:00+00"},
            )
    dsn = db.url.render_as_string(hide_password=False)
    counts = load_demo(folder, dsn)
    assert counts["documents"] == 2 and counts["facts"] == len(json.loads((folder / "facts.json").read_text()))
    assert load_demo(folder, dsn) == {"documents": 0, "facts": 0}
    with transaction(dsn) as s:
        rows = s.execute(text(
            "SELECT m.meeting_id, c.name, i.value FROM vote_meetings m JOIN companies c ON c.id = m.company_uuid "
            "JOIN company_identifiers i ON i.company_id = c.id AND i.scheme = 'CIK' ORDER BY m.meeting_id"
        )).all()  # fmt: skip
    assert [tuple(r) for r in rows] == [("R0", "Kinder Morgan, Inc.", "1506307"), ("R1", "Nucor Corporation", "73309")]
    for meeting, minimum in (("R1", 10), ("R0", 10)):
        detail = _as("viewer1").get(f"{BASE}/meetings/{meeting}").json()
        assert len(detail["facts"]) >= minimum and detail["company_uuid"] is not None
        for fact in detail["facts"]:
            assert fact["document_id"] and fact["page"] and fact["quote"] and fact["grounded"], fact
            doc = _as("viewer1").get(f"{BASE}/documents/{fact['document_id']}").json()
            assert is_grounded(fact["quote"], doc["text"])
    listed = {m["meeting_id"]: m["company_uuid"] for m in _as("viewer1").get(f"{BASE}/meetings?status=all").json()}
    assert listed["R0"] and listed["R1"] and listed["R0"] != listed["R1"]  # GET /meetings carries company_uuid


@needs_db
def test_load_demo_refuses_an_isin_and_cik_of_two_companies(db, identifiers_cleared):
    from arp.core.errors import ClientInputError
    from arp.domains.stewardiq.vote_demo import load_demo

    with db.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES ('R9', 't', 'US49456B1017', '2026-05-13T00:00:00+00')"
            )
        )
        conn.execute(text("INSERT INTO companies (id, name) VALUES ('c2c2c2c2-0000-4000-8000-000000000002', 'Other')"))
        conn.execute(
            text("INSERT INTO company_identifiers (company_id, scheme, value) VALUES (:c, 'ISIN', 'US49456B1017')"), {"c": CU1}
        )
        conn.execute(
            text(
                "INSERT INTO company_identifiers (company_id, scheme, value) VALUES ('c2c2c2c2-0000-4000-8000-000000000002', 'CIK', '1506307')"
            )
        )
    with pytest.raises(ClientInputError, match="ISIN US49456B1017 and CIK 1506307 belong to different companies"):
        load_demo(ROOT / "data/voting/proxy_2026", db.url.render_as_string(hide_password=False))


# --- SEC lab -----------------------------------------------------------------------------------------------------


class _Edgar:
    """Stands in for EdgarDocumentSource: answers with the newest given document filed by the day asked for, or fails like an unreachable SEC."""

    def __init__(self, docs=(), fail=False):
        self.docs, self.fail, self.asked = list(docs), fail, []

    async def fetch(self, company, doc_types=None, filed_by=None):
        self.asked.append((company.cik, filed_by))
        if self.fail:
            raise httpx.ConnectError("no route")
        return [d for d in self.docs if not filed_by or d.published_at[:10] <= filed_by][:1]


def _def14a(day="2025-03-01", text_=TEXT):
    from arp.schemas.common import DocType, SourceDocument

    return SourceDocument(
        company_id="x",
        doc_type=DocType.PROXY_DEF14A,
        title="Test Corp DEF 14A",
        source_url="https://sec.test/x",
        published_at=f"{day}T10:00:00.000Z",
        full_text=text_,
    )


def lab(source, user="analyst1", meeting="M1"):
    from arp.api.deps import get_edgar_source
    from arp.api.main import app

    client = _as(user)
    app.dependency_overrides[get_edgar_source] = lambda: source
    try:
        return client.post(f"{BASE}/meetings/{meeting}/lab")
    finally:
        app.dependency_overrides.pop(get_edgar_source, None)


@pytest.fixture
def identifiers_cleared(db):
    """The `db` fixture deletes the companies of a test, which `company_identifiers` rows point to: delete those after it."""
    yield
    with db.begin() as conn:
        conn.execute(text("DELETE FROM company_identifiers"))


@pytest.fixture
def with_cik(db, identifiers_cleared):
    with db.begin() as conn:
        conn.execute(text("INSERT INTO company_identifiers (company_id, scheme, value) VALUES (:c, 'CIK', '123456')"), {"c": CU1})


@needs_db
def test_lab_fetches_stores_and_reads_once(db, with_cik, monkeypatch):  # AC-57
    stand_in(monkeypatch, read_of(
        director_1_name=("Anna Berg", None), director_1_independent=(True, "Anna Berg is independent"),
        director_2_name=("Carl Dahl", None), director_2_mandates=(4, "Carl Dahl sits on 4 boards"), board_independence_pct=(45.0, "not in the text"),
    ))  # fmt: skip
    edgar = _Edgar([_def14a()])
    for _ in range(2):
        r = lab(edgar)
        assert r.status_code == 200 and r.json() == {
            "document_id": r.json()["document_id"],
            "title": "Test Corp DEF 14A",
            "filed_at": "2025-03-01",
            "facts_stored": 3,
            "grounded": 2,
        }
    assert edgar.asked == [("123456", "2025-05-14")] * 2
    with db.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM vote_documents WHERE form = 'DEF 14A' AND document_id <> 'D1'")).scalar() == 1
        )
    assert len(facts_of(db)) == 3


@needs_db
def test_lab_refusals(db, with_cik, monkeypatch):  # AC-58, AC-59
    stand_in(monkeypatch, {})
    with db.begin() as conn:
        conn.execute(text("DELETE FROM company_identifiers"))
    r = lab(_Edgar([_def14a()]))
    assert (r.status_code, r.json()["detail"]) == (422, "No CIK for Test Corp")
    with db.begin() as conn:
        conn.execute(text("INSERT INTO company_identifiers (company_id, scheme, value) VALUES (:c, 'CIK', '123456')"), {"c": CU1})
    r = lab(_Edgar([_def14a()]), user="viewer1")
    assert (r.status_code, r.json()["detail"]) == (403, "Requires role 'analyst' or higher")
    r = lab(_Edgar([_def14a("2025-06-01")]))  # filed after the meeting of 2025-05-14
    assert (r.status_code, r.json()["detail"]) == (404, "No DEF 14A on EDGAR for Test Corp before 2025-05-14")
    assert lab(_Edgar([])).status_code == 404
    r = lab(_Edgar(fail=True))
    assert (r.status_code, r.json()["detail"]) == (502, "EDGAR could not be reached")
    assert lab(_Edgar([_def14a()]), meeting="nope").status_code == 404
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM vote_documents")).scalar() == 1  # only D1: a refusal stores nothing

    r = lab(_Edgar([_def14a("2025-06-01"), _def14a("2025-03-01")]))  # the newest filing on or before the meeting
    assert (r.status_code, r.json()["filed_at"]) == (200, "2025-03-01")

    async def no_model(*args):
        raise RuntimeError("no key")

    monkeypatch.setattr(vote_facts, "read_document", no_model)
    r = lab(_Edgar([_def14a()]))
    assert (r.status_code, r.json()["detail"]) == (502, "The model could not be reached")
