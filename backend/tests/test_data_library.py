"""The Data Library (spec data-hub, slice 4): the search over four kinds, the page of a document and a value, hiding, and adding."""

from __future__ import annotations

import io
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from arp.api.auth import Principal, authorize, current_user
from arp.api.main import app
from arp.config import get_settings
from arp.db import models as m
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import ThemeGraphModel, ThemeGraphNodeModel
from arp.db.session import transaction
from arp.domains.data_hub.library import intake
from arp.retrieval.index import index_documents
from arp.retrieval.registry_factory import get_document_content_store
from arp.schemas.common import DocType, SourceDocument
from arp.storage.document_store import derive_doc_id
from arp.storage.factories import get_portfolio_store, get_run_store
from tests.transition_barrier_helpers import pdf_with

BASE = "/api/data-hub/library"
CUT = "Scope 3 emissions were reduced by 10.6%"
READER = Principal(user_id="ann", name="ann", role="analyst")
HOLDER = Principal(user_id="ann", name="ann", role="analyst", roles=["holdings_reader"])
VIEWER = Principal(user_id="vic", name="vic", role="viewer")


def as_user(user: Principal) -> None:
    app.dependency_overrides.pop(authorize, None)  # the suite's stand-in, which lets everyone do everything
    app.dependency_overrides[current_user] = lambda: user


@pytest.fixture
def client(pg, tmp_path, monkeypatch):
    for name, value in {"DOCUMENTS_DIR": tmp_path / "documents", "RUNS_DIR": tmp_path / "runs", "DOCUMENT_STORE_DIR": tmp_path / "store",
                        "HYBRID_RETRIEVAL_ENABLED": "false", "EVIDENCE_PROFILE": "fulltext", "PDF_PARSER": "text", "MAX_UPLOAD_BYTES": "1000000",
                        "JOBS_IN_PROCESS": "true"}.items():
        monkeypatch.setenv(f"ARP_{name}", str(value))
    caches = (get_settings, get_document_content_store, get_run_store, get_portfolio_store)
    for cached in caches:
        cached.cache_clear()
    as_user(READER)
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.pop(current_user, None)
    for cached in caches:
        cached.cache_clear()


def company(name: str, key: str) -> SimpleNamespace:
    with transaction() as s:
        row = m.Company(name=name)
        s.add(row)
        s.flush()
        s.add(m.CompanyIdentifier(company_id=row.id, scheme="UNIVERSE", value=key.upper()))
        return SimpleNamespace(id=row.id)


def add_document(owner: SimpleNamespace, title: str, *pages: str, doc_type: DocType = DocType.SUSTAINABILITY_REPORT, parsed: bool = True) -> str:
    """A registered and indexed document without a file; not `parsed`: its text is only left in the search index."""
    text, breaks = "\n\n".join(pages), [sum(len(p) + 2 for p in pages[:i]) for i in range(len(pages))]
    doc_id = derive_doc_id(str(owner.id), doc_type.value, title)
    with transaction() as s:
        s.add(m.Document(doc_id=doc_id, company_id=owner.id, doc_type=doc_type.value, title=title, content_key=title))
    if parsed:
        get_document_content_store().get_or_compute(title, key_kind="file_bytes", parser_version="test", source_suffix=".pdf", byte_size=1,
                                                    compute=lambda: (text, breaks))
    index_documents([SourceDocument(doc_id=doc_id, company_id=str(owner.id), doc_type=doc_type, title=title, full_text=text,
                                    page_breaks=breaks, content_key=title, parser_version="test")], get_settings(), embed=False)
    return doc_id


def add_value(owner: SimpleNamespace, doc_id: str | None = None, *, value: float = 10.6, year: int = 2025, page: int = 2, name: str = "Scope 3 cut",
              status: m.FactStatus = m.FactStatus.AUTO_ACCEPTED, run_id: str | None = None) -> int:
    field_id = name.lower().replace(" ", "_")
    with transaction() as s:
        if s.get(m.Field, field_id) is None:
            s.add(m.Field(field_id=field_id, kind=m.FieldKind.EXTRACTED))
            s.flush()
            s.add(m.FieldDefinition(field_id=field_id, version=1, name=name, data_type="number", definition="A test field."))
            s.flush()
        shared = {"company_id": owner.id, "field_id": field_id, "period_end": date(year, 12, 31), "value": value}
        obs = m.FieldObservation(**shared, field_version=1, source_kind=m.SourceKind.EXTRACTION, value_state=m.ValueState.FOUND,
                                 unit="%", run_id=run_id)
        s.add(obs)
        s.flush()
        if doc_id:
            s.add(m.ValueCitation(observation_id=obs.id, doc_id=doc_id, page=page, quote=CUT, grounded=True))
        fact = m.CompanyFact(**shared, status=status, observation_id=obs.id)
        s.add(fact)
        s.flush()
        return fact.id


def get(client, path: str = "", **params) -> dict:
    r = client.get(f"{BASE}{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


# --- the search --------------------------------------------------------------------------------------------------


def test_every_kind_is_there_with_ten_rows_and_the_newest_first(client):  # AC-60
    acme = company("Acme Power", "acme")
    for n in range(12):
        add_document(acme, f"report {n}.pdf", "Text.")
    body = get(client)
    assert set(body) == {"passages", "documents", "values", "results", "lists"} and body["passages"] is None
    assert (body["documents"]["total"], len(body["documents"]["rows"])) == (12, 10)
    assert [r["title"] for r in body["documents"]["rows"]][:2] == ["report 11.pdf", "report 10.pdf"]

    one = get(client, kind="documents", offset=10)
    assert [r["title"] for r in one["documents"]["rows"]] == ["report 1.pdf", "report 0.pdf"]
    assert client.get(BASE, params={"kind": "documents", "limit": 101}).status_code == 422


def test_a_sentence_finds_its_passage_with_document_and_page(client):  # AC-61
    acme = company("Acme Power", "acme")
    add_document(acme, "climate.pdf", "Our plan.", f"In 2025 our {CUT} against 2020.")
    add_document(company("Beta", "beta"), "other.pdf", "Nothing about it.")
    [hit] = get(client, q="scope 3 reduced")["passages"]
    assert CUT in hit["text"] and (hit["document"], hit["company"], hit["page"]) == ("climate.pdf", "Acme Power", 2)
    assert get(client, q="scope 3 reduced", company="beta")["passages"] == []


def test_the_passage_that_holds_a_whole_sentence_comes_before_those_with_some_of_its_words(client):
    acme = company("Acme Power", "acme")
    for n in range(12):
        add_document(acme, f"other {n}.pdf", f"Table {n}: scope 3 emissions reduced 10, scope 3 emissions reduced 10.")
    add_document(acme, "climate.pdf", f"In a long year with many other things to tell, {CUT}, which we say once.")
    assert get(client, q=f"{CUT}.")["passages"][0]["document"] == "climate.pdf"
    assert [p["document"] for p in get(client, q="10.6%")["passages"]] == ["climate.pdf"]


def test_every_word_must_be_found_and_wildcards_are_plain_text(client):
    acme, beta = company("Acme Power", "acme"), company("Beta", "beta")
    add_document(acme, "climate_2025.pdf", "Text.")
    add_document(beta, "climate 2024.pdf", "Text.")
    add_value(acme, value=10.6)
    add_value(beta, value=99)
    assert [r["title"] for r in get(client, q="acme climate")["documents"]["rows"]] == ["climate_2025.pdf"]
    assert [r["title"] for r in get(client, q="climate_")["documents"]["rows"]] == ["climate_2025.pdf"]
    assert get(client, q="acme sustainability report")["documents"]["total"] == 1
    assert [r["company"] for r in get(client, q="scope acme 2025")["values"]["rows"]] == ["Acme Power"]
    assert [r["value"] for r in get(client, q="99")["values"]["rows"]] == [99]
    assert get(client, q="zzz")["values"] == {"total": 0, "rows": [], "by_status": {"Checked by a person": 0, "Taken over by ARP": 0, "To review": 0}}


def test_values_carry_their_status_and_page_and_can_be_filtered(client):
    acme = company("Acme Power", "acme")
    doc = add_document(acme, "climate.pdf", "a", CUT)
    states = m.FactStatus
    for year, status in enumerate((states.APPROVED, states.EDITED, states.AUTO_ACCEPTED, states.PENDING_REVIEW, states.HELD), 2021):
        add_value(acme, doc, year=year, status=status)
    body = get(client, kind="values")["values"]
    assert body["by_status"] == {"Checked by a person": 2, "Taken over by ARP": 1, "To review": 2}
    first = body["rows"][0]
    assert (first["field"], first["unit"], first["year"], first["page"], first["document"], first["status"]) == ("Scope 3 cut", "%", 2025, 2, "climate.pdf", "To review")
    review = get(client, kind="values", status="To review")["values"]
    assert (review["total"], [r["year"] for r in review["rows"]]) == (2, [2025, 2024])
    assert get(client, kind="values", status="no such status")["values"]["total"] == 0


def test_a_theme_verdict_carries_the_name_of_its_activity_and_is_found_by_it(client):
    acme = company("Acme Power", "acme")
    add_value(acme, name="theme:tgn_1")
    with transaction() as s:
        s.add(ThemeGraphModel(taxonomy_id="T", taxonomy_version=1, created_by="test"))
        s.flush()
        s.add(ThemeGraphNodeModel(taxonomy_id="T", taxonomy_version=1, node_id="tgn_1", activity_id="tgn_1", kind="BusinessActivity",
                                  name="makes wind turbine parts", sources=[], status="approved", proposer={"kind": "user"},
                                  proposed_at=datetime(2026, 12, 1, tzinfo=UTC), methodology_version="v1"))
    assert [r["field"] for r in get(client, kind="values")["values"]["rows"]] == ["Makes wind turbine parts"]
    assert get(client, q="turbine", kind="values")["values"]["total"] == 1


def test_a_closed_value_is_not_listed_and_its_page_names_the_current_one(client):
    acme = company("Acme Power", "acme")
    old = add_value(acme, value=1)
    with transaction() as s:
        s.get(m.CompanyFact, old).valid_to = func.now()
    new = add_value(acme, value=2)
    assert [r["fact_id"] for r in get(client)["values"]["rows"]] == [new]
    assert get(client, f"/values/{old}")["current_fact_id"] == new and get(client, f"/values/{new}")["current_fact_id"] is None
    assert (get(client, f"/values/{old}")["withdrawn"], get(client, f"/values/{new}")["withdrawn"]) == (False, False)
    with transaction() as s:
        s.get(m.CompanyFact, new).valid_to = func.now()
    assert get(client, f"/values/{new}")["withdrawn"] is True


def test_a_document_names_its_own_page_for_a_value_that_quotes_two_documents(client):
    acme = company("Acme Power", "acme")
    first, second = add_document(acme, "annual.pdf", "One.", CUT), add_document(acme, "climate.pdf", "One.", "Two.", CUT)
    fact = add_value(acme, first, page=2)
    with transaction() as s:
        s.add(m.ValueCitation(observation_id=s.get(m.CompanyFact, fact).observation_id, doc_id=second, page=3, quote=CUT, grounded=True))
    assert [(v["page"], v["document"]) for v in get(client, f"/documents/{second}")["value_rows"]] == [(3, "climate.pdf")]


def run(status: str, done: int = 0, **params) -> str:
    store = get_run_store()
    with transaction() as s:
        run_id = f"run_{s.scalar(select(func.count()).select_from(m.Run))}"
        s.add(m.Run(run_id=run_id, run_type="extraction", status=status, params=params, company_count=3, completed_count=done))
    assert store.load_manifest(run_id).run_id == run_id
    return run_id


def test_results_say_how_the_run_ended_and_what_uses_them(client):
    acme = company("Acme Power", "acme")
    ids = {name: run(status, done, schema_name=name) for name, status, done in (
        ("a", "running", 0), ("b", "completed", 3), ("c", "failed", 0), ("d", "cancelled", 1), ("e", "partially_completed", 2), ("f", "completed", 3))}
    with transaction() as s:
        s.add(m.ReviewItem(run_id=ids["f"], item_key="k", payload={}))
        s.add(m.RunCompany(run_id=ids["b"], company_id=acme.id, ordinal=0, ref={}))
    rows = get(client, kind="results")["results"]["rows"]
    assert {r["name"]: r["status"] for r in rows} == {
        "a": "Running", "b": "Finished", "c": "Never finished", "d": "Stopped early", "e": "Stopped early", "f": "Values to review"}
    assert [r["name"] for r in get(client, kind="results", company="acme")["results"]["rows"]] == ["b"]
    assert [r["name"] for r in get(client, kind="results", status="Never finished")["results"]["rows"]] == ["c"]


def test_a_run_keeps_what_it_produced_and_cites(client):  # new-screens AC-39
    acme, beta = company("Acme Power", "acme"), company("Beta Steel", "beta")
    first, second = run("completed", 3, schema_name="one"), run("completed", 3, schema_name="two")
    cited, other = add_document(acme, "annual.pdf", "One.", CUT), add_document(beta, "report.pdf", "One.", CUT)
    add_value(acme, cited, run_id=first)
    add_value(beta, other, name="Other cut", run_id=second)
    add_value(acme, name="Typed by hand")
    answer = get(client, run=first)
    assert (answer["documents"]["total"], answer["values"]["total"], [r["run_id"] for r in answer["results"]["rows"]]) == (1, 1, [first])
    assert (answer["lists"]["total"], answer["passages"]) == (0, None)
    assert [d["title"] for d in get(client, kind="documents", run=second)["documents"]["rows"]] == ["report.pdf"]
    assert get(client, kind="values", run=first, company="beta")["values"]["total"] == 0  # it combines with company
    assert get(client, kind="values", run=first, q="no such word")["values"]["total"] == 0  # and with the search
    assert client.get(BASE, params={"run": "no_such_run"}).status_code == 404


def test_lists_hold_schemas_datasets_and_portfolios_only_with_the_grant(client):
    with transaction() as s:
        s.add_all([m.DataSchema(schema_id="climate", version=v, name=f"Climate v{v}", body={"fields": [{}] * v}, saved_at=func.now()) for v in (1, 2)])
        s.add(m.DataSchema(schema_id="stub", version=1, name="No body"))
    JsonDocumentRepo(get_settings().postgres_dsn, "argus_datasets").put("barriers:1", {
        "project_id": "barriers", "version": 1, "created_at": "2026-12-01T10:00:00+00:00", "created_by": "ann", "year": 2025, "addon_id": None,
        "schema_ref": {"schema_id": "climate", "version": 2}, "counts": {"approved": 7, "not_disclosed": 0, "open": 0}, "values": []})
    run("completed", 1, schema_id="climate", schema_name="Climate run")
    from arp.schemas.portfolio import Portfolio

    get_portfolio_store().save_portfolio(Portfolio(portfolio_id="p1", name="Global Fund"))
    rows = {r["kind"]: r for r in get(client, kind="lists")["lists"]["rows"]}
    assert set(rows) == {"Schema", "Argus dataset"}
    assert (rows["Schema"]["name"], rows["Schema"]["size"], [u["label"] for u in rows["Schema"]["used_by"]]) == ("Climate v2", "2 fields, version 2", ["Climate run"])
    assert rows["Argus dataset"]["size"] == "7 approved values"
    as_user(HOLDER)
    assert [r["name"] for r in get(client, q="global fund")["lists"]["rows"]] == ["Global Fund"]
    assert get(client, company=str(company("Acme Power", "acme").id))["lists"]["total"] == 0


# --- pages and hiding --------------------------------------------------------------------------------------------


def test_the_document_page_has_its_text_values_and_uses(client):
    acme = company("Acme Power", "acme")
    doc = add_document(acme, "climate.pdf", "Our plan.", f"In 2025 our {CUT}.")
    run_id = run("completed", 1, schema_name="Climate")
    fact = add_value(acme, doc, run_id=run_id)
    page = get(client, f"/documents/{doc}")
    assert (page["pages"], page["read"], page["hidden"], page["file_url"], page["values"]) == (2, True, False, None, 1)
    assert [v["fact_id"] for v in page["value_rows"]] == [fact]
    assert [(u["kind"], u["id"]) for u in page["used_by"]] == [("run", run_id), ("company", str(acme.id))]
    assert CUT in get(client, f"/documents/{doc}/text", page=2)["text"]
    assert client.get(f"{BASE}/documents/{doc}/text", params={"page": 3}).status_code == 404
    assert [x["page"] for x in get(client, f"/documents/{doc}/find", q="scope 3  EMISSIONS")["matches"]] == [2]
    assert get(client, f"/documents/{doc}/find", q="absent")["matches"] == []

    value = get(client, f"/values/{fact}")
    assert (value["quote"], value["page"], value["doc_id"], value["year"], value["review"]) == (CUT, 2, doc, 2025, None)
    assert [u["kind"] for u in value["used_by"]] == ["run", "company"]


def test_a_document_whose_parsed_text_is_gone_is_read_from_the_index(client):
    acme = company("Acme Power", "acme")
    long = [" ".join(f"Sentence {n} of page {p} says something about water." for n in range(60)) for p in (1, 2)]
    doc = add_document(acme, "old.pdf", *long, parsed=False)
    got = [get(client, f"/documents/{doc}/text", page=p) for p in (1, 2)]
    assert got[0]["pages"] == 2 and "Sentence 59 of page 2" in got[1]["text"]
    joined = " ".join(g["text"] for g in got)
    assert all(joined.count(f"Sentence {n} of page {p} ") == 1 for n in range(60) for p in (1, 2))


def test_unknown_things_are_404(client):
    for path in ("/documents/doc_x", "/documents/doc_x/text", "/documents/doc_x/reading", "/values/999999"):
        assert client.get(f"{BASE}{path}").status_code == 404
    assert client.post(f"{BASE}/documents/doc_x/hide").status_code == 404
    assert client.get(BASE, params={"company": "nobody"}).status_code == 404


def test_a_hidden_document_leaves_lists_and_passages_but_stays_behind_its_value(client):  # AC-62
    acme = company("Acme Power", "acme")
    doc = add_document(acme, "climate.pdf", "Our plan.", CUT)
    fact = add_value(acme, doc)
    as_user(VIEWER)
    assert client.post(f"{BASE}/documents/{doc}/hide").status_code == 403
    as_user(READER)
    assert client.post(f"{BASE}/documents/{doc}/hide").status_code == 204
    body = get(client, q="scope 3 reduced")
    assert body["documents"]["total"] == 0 and body["passages"] == []
    assert get(client)["documents"]["total"] == 0
    assert [r["doc_id"] for r in get(client, kind="documents", status="Hidden")["documents"]["rows"]] == [doc]
    assert get(client, f"/values/{fact}")["doc_id"] == doc and get(client, f"/documents/{doc}")["hidden"] is True
    assert CUT in get(client, f"/documents/{doc}/text", page=2)["text"]
    assert client.post(f"{BASE}/documents/{doc}/show").status_code == 204
    assert get(client)["documents"]["total"] == 1


# --- adding ------------------------------------------------------------------------------------------------------


def report(*pages: str) -> bytes:
    return pdf_with([f"{p} This page has enough text for a text layer to be found." for p in pages])


def check(client, name: str, data: bytes) -> dict:
    r = client.post(f"{BASE}/documents/check", files={"file": (name, data)})
    assert r.status_code == 200, r.text
    return r.json()


def add(client, name: str, data: bytes, **form):
    form = {"company_id": "acme", "kind": "annual_report", "year": "2025", **form}
    return client.post(f"{BASE}/documents", files={"file": (name, data)}, data=form)


def stored() -> int:
    with transaction() as s:
        return s.scalar(select(func.count()).select_from(m.Document))


def test_a_report_is_proposed_added_read_and_found(client):  # AC-67
    acme = company("Acme Power", "acme")
    data = report("Acme Power annual report 2025.", "Revenue rose to 12 million.")
    proposal = check(client, "acme-2025.pdf", data)
    assert (proposal["company_id"], proposal["company"], proposal["kind"], proposal["year"], proposal["problem"]) == ("ACME", "Acme Power", "annual_report", 2025, None)
    assert stored() == 0

    r = add(client, "acme-2025.pdf", data, company_id=proposal["company_id"])
    assert r.status_code == 202 and r.json()["status"] == "reading"
    from arp.job_runtime.jobs import join_in_process_jobs

    join_in_process_jobs()
    doc = r.json()["doc_id"]
    assert get(client, f"/documents/{doc}/reading") == {"doc_id": doc, "title": "acme-2025.pdf", "status": "ready", "pages": 2, "pages_read": 2, "error": None}
    body = get(client, q="acme-2025")
    assert [x["doc_id"] for x in body["documents"]["rows"]] == [doc]
    assert get(client, q="revenue rose")["passages"][0]["page"] == 2
    page = get(client, f"/documents/{doc}")
    assert page["company_id"] == str(acme.id) and client.get(page["file_url"]).content == data


def test_without_an_exact_company_name_the_person_chooses(client):
    company("Acme Power", "acme")
    proposal = check(client, "report.pdf", report("Some other company."))
    assert (proposal["company_id"], proposal["kind"], proposal["year"], proposal["problem"]) == (None, None, None, None)


def test_the_same_bytes_under_another_name_are_already_here(client):  # AC-64
    company("Acme Power", "acme"), company("Beta", "beta")
    data = report("Acme Power annual report 2025.")
    doc = add(client, "one.pdf", data).json()["doc_id"]
    again = check(client, "two.pdf", data)
    assert again["problem"] == "Same file is already here" and again["existing"] == {"doc_id": doc, "title": "one.pdf"}
    r = add(client, "two.pdf", data, company_id="beta")
    assert (r.status_code, r.json()["detail"], stored()) == (409, "Same file is already here", 1)


def locked_pdf() -> bytes:
    from pypdf import PdfReader, PdfWriter

    writer, out = PdfWriter(clone_from=PdfReader(io.BytesIO(report("Acme Power.")))), io.BytesIO()
    writer.encrypt("secret", algorithm="RC4-128")
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize(("name", "data", "reason"), [
    ("locked.pdf", locked_pdf(), "This file is protected with a password."),  # AC-65
    ("scan.pdf", pdf_with([None]), "This file is a scan without readable text."),
    ("cut.pdf", report("Acme Power.")[:200], "This file is damaged or not complete."),
    ("sheet.xlsx", b"not a zip", "This file is damaged or not complete."),
    ("empty.html", b"<html></html>", "This file holds no text."),
    ("none.pdf", b"", "This file is empty."),
    ("tool.exe", b"MZ", "Only PDF, Word (.docx), Excel (.xlsx) and HTML files can be added."),
], ids=["locked", "scan", "cut", "sheet", "no-text", "empty", "type"])
def test_an_unreadable_file_says_why_and_is_not_registered(client, name, data, reason):
    company("Acme Power", "acme")
    assert check(client, name, data)["problem"] == reason
    r = add(client, name, data)
    assert (r.status_code, r.json()["detail"], stored()) == (422, reason, 0)


def test_a_file_that_fails_while_it_is_read_is_taken_out_again(client, monkeypatch, tmp_path):
    company("Acme Power", "acme")

    def broken(*args, **kwargs):
        raise ValueError("boom")

    monkeypatch.setattr(intake, "parse_file_with_report", broken)
    doc = add(client, "one.pdf", report("Acme Power.")).json()["doc_id"]
    from arp.job_runtime.jobs import join_in_process_jobs

    join_in_process_jobs()
    state = get(client, f"/documents/{doc}/reading")
    assert (state["status"], state["error"], stored()) == ("failed", intake.NOT_READ, 0)
    assert not list((tmp_path / "documents").rglob("*.pdf"))


def finish_reading() -> None:
    from arp.job_runtime.jobs import join_in_process_jobs

    join_in_process_jobs()


def test_a_file_that_was_there_before_stays_when_reading_fails(client, monkeypatch, tmp_path):
    company("Acme Power", "acme")
    data, folder = report("Acme Power."), tmp_path / "documents" / "ACME" / "annual_report"
    folder.mkdir(parents=True)
    (folder / "earlier.pdf").write_bytes(data)
    monkeypatch.setattr(intake, "parse_file_with_report", lambda *a, **k: 1 / 0)
    add(client, "one.pdf", data)
    finish_reading()
    assert stored() == 0 and (folder / "earlier.pdf").read_bytes() == data


def test_an_outage_while_indexing_does_not_blame_the_file(client, monkeypatch):
    company("Acme Power", "acme")
    data = report("Acme Power.")
    with monkeypatch.context() as broken:
        broken.setattr(intake, "index_rows", lambda *a, **k: 1 / 0)
        doc = add(client, "one.pdf", data).json()["doc_id"]
        finish_reading()
    assert get(client, f"/documents/{doc}/reading")["error"] == intake.READ_STOPPED
    assert add(client, "one.pdf", data).status_code == 202


def test_a_reading_that_was_given_up_never_turns_ready(client, monkeypatch):
    company("Acme Power", "acme")
    dsn = get_settings().postgres_dsn
    monkeypatch.setattr(intake, "index_rows", lambda settings, content, rows, **k: intake.fail(dsn, rows[0].doc_id, intake.READ_STOPPED))
    doc = add(client, "one.pdf", report("Acme Power.")).json()["doc_id"]
    finish_reading()
    assert get(client, f"/documents/{doc}/reading")["status"] == "failed" and stored() == 0


def indexed() -> list[int]:
    from arp.db import postgres_models as pm

    with transaction(get_settings().postgres_dsn) as session:
        return [session.scalar(select(func.count()).select_from(t)) for t in (pm.DocumentChunkModel, pm.DocumentSectionModel, pm.DocumentIndexStateModel)]


@pytest.mark.parametrize("fault", [False, True], ids=["ended", "error"])
@pytest.mark.parametrize("late", [False, True], ids=["after", "before"])
def test_a_document_taken_out_leaves_the_search_index(client, monkeypatch, late, fault):
    """The reading is given up right after the index was written, or just before it: its thread then still writes."""
    company("Acme Power", "acme")
    dsn, real = get_settings().postgres_dsn, intake.index_rows

    def given_up(settings, content, rows, **k):
        if late:
            intake.fail(dsn, rows[0].doc_id, intake.READ_STOPPED)
        real(settings, content, rows, **k)
        assert min(indexed()) > 0
        if not late:
            intake.fail(dsn, rows[0].doc_id, intake.READ_STOPPED)
        if fault:
            raise RuntimeError("boom")

    monkeypatch.setattr(intake, "index_rows", given_up)
    add(client, "one.pdf", report("Acme Power reduced its scope 3 emissions."))
    finish_reading()
    assert (stored(), indexed()) == (0, [0, 0, 0])


def test_signs_the_pdf_reader_escaped_are_shown_as_they_stand(client):
    company("Acme Power", "acme")
    data = report("Polyurethanes &amp; Construction Chemicals grew.")
    doc = add(client, "one.pdf", data).json()["doc_id"]
    finish_reading()
    assert get(client, q="Polyurethanes")["passages"][0]["text"].count("Polyurethanes & Construction") == 1
    assert "Polyurethanes & Construction" in get(client, f"/documents/{doc}/text", page=1)["text"]


def test_a_figure_counts_only_as_a_whole_one():
    from arp.domains.data_hub.library.passages import _held

    assert [_held(t, ["scope", "3"]) for t in ("Scope 3 fell", "scope 13% by 2030", "scope 98.3%", "scopes 1, 2 and 3.")] == [2, 1, 1, 2]


def test_adding_that_breaks_off_leaves_nothing_behind(client, monkeypatch, tmp_path):
    company("Acme Power", "acme")
    data = report("Acme Power.")
    with monkeypatch.context() as broken:
        broken.setattr(intake, "_set_identity", lambda *a: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            add(client, "one.pdf", data)
    assert stored() == 0 and not list((tmp_path / "documents").rglob("*.pdf"))
    assert add(client, "one.pdf", data).status_code == 202


@pytest.mark.parametrize("key", [None, "ARP:6f0c2b1e"], ids=["no-key", "provisional"])
def test_a_document_of_a_company_without_a_plain_key_is_filed_with_it(client, key):
    owner = company("Acme Power", key or "x")
    if key is None:
        with transaction() as s:
            s.query(m.CompanyIdentifier).filter_by(company_id=owner.id).delete()
    data = report("Acme Power annual report 2025.")
    ref = check(client, "one.pdf", data)["company_id"] if key else str(owner.id)
    r = add(client, "one.pdf", data, company_id=ref)
    assert r.status_code == 202, r.text
    assert get(client, f"/documents/{r.json()['doc_id']}")["company_id"] == str(owner.id)
    with transaction() as s:
        assert s.scalar(select(func.count()).select_from(m.Company)) == 1


def test_a_report_that_opens_with_pictures_can_be_added(client):
    company("Acme Power", "acme")
    text = "Acme Power annual report 2025. This page has enough text for a text layer to be found, and some more of it."
    assert check(client, "one.pdf", pdf_with([None, None, None, text, text]))["problem"] is None


def test_a_reading_no_job_works_on_ends(client):
    dsn, repo = get_settings().postgres_dsn, JsonDocumentRepo(get_settings().postgres_dsn, intake.READS)
    old = {"title": "a.pdf", "status": "reading", "at": (intake.datetime.now(intake.UTC) - timedelta(days=1)).isoformat()}
    repo.put("doc_old", {"doc_id": "doc_old", **old})
    repo.put("doc_new", {"doc_id": "doc_new", **old, "at": intake.datetime.now(intake.UTC).isoformat()})
    assert intake.sweep(dsn) == 1
    assert intake.reading_of(dsn, "doc_old").error == intake.READ_STOPPED and intake.reading_of(dsn, "doc_new").status == "reading"


async def test_a_web_address_is_fetched_with_a_limit_and_never_inside_our_network(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr("arp.net_safety.assert_safe_fetch_target", lambda url: None)

    def answer(request: httpx.Request) -> httpx.Response:
        return {"/report": httpx.Response(200, content=b"%PDF-", headers={"content-type": "application/pdf"}),
                "/big": httpx.Response(200, content=b"x" * 1_000_001)}.get(request.url.path, httpx.Response(404))

    transport = httpx.MockTransport(answer)
    got = await intake.fetch("https://example.com/report", settings, transport=transport)
    assert (got.name, got.data) == ("report.pdf", b"%PDF-")
    for path, reason in (("/big", "This file is larger than 1 MB."), ("/gone", "The web address answered with error 404.")):
        with pytest.raises(intake.RefusedFile, match=reason):
            await intake.fetch(f"https://example.com{path}", settings, transport=transport)
    monkeypatch.undo()
    with pytest.raises(intake.RefusedFile, match="cannot be used"):
        await intake.fetch("http://127.0.0.1/report", settings, transport=transport)


def test_a_viewer_cannot_add_and_a_file_or_an_address_is_needed(client):
    company("Acme Power", "acme")
    assert client.post(f"{BASE}/documents/check").status_code == 422
    as_user(VIEWER)
    assert add(client, "one.pdf", report("Acme Power.")).status_code == 403
