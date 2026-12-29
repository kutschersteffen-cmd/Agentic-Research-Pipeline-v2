"""Audit package, slice 1 (spec audit-package): the ZIP for one observation or one run, read from the rows that exist."""

from __future__ import annotations

import hashlib
import json
import zipfile
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.db import models as m
from arp.db.companies import ensure_universe_company
from arp.db.observations import CitationIn, ObservationIn, record
from arp.db.postgres_models import DocumentChunkModel, DocumentSectionModel
from arp.db.session import transaction
from arp.db.trace_models import ModelCall, ModelCallChunk, RunAttempt

pytestmark = pytest.mark.usefixtures("pg")

HELLO = b"hello"
KEY = hashlib.sha256(HELLO).hexdigest()
CHECK = {"check_id": "model_diversity", "layer": 5, "outcome": "pass", "severity": "warn", "detail": ""}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class Seeded:
    o1: int
    o2: int
    calls: list[int]  # C1..C4
    company: object
    doc_file: Path


def _call(run_id, n, role, model, field_id, field_ids, company_id):
    return ModelCall(run_id=run_id, attempt_no=1, company_key="acme", company_id=company_id, field_id=field_id,
                     field_ids=field_ids, stage="extract", role=role, provider="p", model=model,
                     system=f"sys-C{n}", prompt=f"prompt-C{n}", answer={"n": n})


def _seed(tmp_path) -> Seeded:
    doc_file = tmp_path / "doc.bin"
    doc_file.write_bytes(HELLO)
    with transaction() as s:
        cid = ensure_universe_company(s, "acme", name="Acme AG")
        s.add(m.Run(run_id="run_a", run_type="extraction", status=m.RunStatus.COMPLETED, model="model-x",
                    verifier_model="model-y"))
        s.flush()
        s.add(RunAttempt(run_id="run_a", attempt_no=1, status="completed", principal="dev"))
        s.add(m.RunCompany(run_id="run_a", company_id=cid, ordinal=0, ref={"company_id": "acme"}))
        s.add(m.Document(doc_id="doc_1", company_id=cid, doc_type="report", title="Annual report 2024", content_key=KEY,
                         storage_uri=f"file://{doc_file}", source_url="https://example.org/ar.pdf"))
        s.add(DocumentSectionModel(section_id="sec", content_key=KEY, parser_version="p1", chunker_version="2", ordinal=0, heading="h",
                                   heading_path=[], role="body", level=1, kind="text", char_start=0, char_end=9,
                                   page_start=7, page_end=7))
        s.flush()
        s.add(DocumentChunkModel(chunk_id="ch_1", doc_id="doc_1", company_id="acme", doc_type="report", content_key=KEY,
                                 parser_version="p1", chunker_version="c1", section_id="sec", char_start=100,
                                 char_end=116, page=7, token_count=3, text="Scope 1: 1,234 t"))
        source = m.DataSource(slug="prov", name="Provider X", kind=m.SourceKindDS.API, licence=m.Licence.INTERNAL_ONLY)
        s.add(source)
        s.flush()
        load = m.SourceLoad(source_id=source.source_id, payload_sha="x", payload_uri="file:///srv/secret.json",
                            status=m.LoadStatus.OK if hasattr(m.LoadStatus, "OK") else list(m.LoadStatus)[0])
        s.add(load)
        s.flush()
        cite = CitationIn(doc_id="doc_1", content_key=KEY, page=7, quote="Scope 1: 1,234 t", char_start=100,
                          char_end=116, passage_id="ch_1", grounded=True)
        o1, o2 = record(s, [
            ObservationIn(company_id=cid, field_id="scope1_emissions", field_version=1, source_kind=m.SourceKind.EXTRACTION,
                          period_end=date(2024, 12, 31), value=1234, value_state=m.ValueState.FOUND, unit="tCO2e",
                          route=m.Route.AUTO_ACCEPT, run_id="run_a", checks=[CHECK], citations=[cite]),
            ObservationIn(company_id=cid, field_id="revenue", field_version=1, source_kind=m.SourceKind.PROVIDER,
                          period_end=date(2024, 12, 31), value=500, value_state=m.ValueState.FOUND,
                          route=m.Route.AUTO_ACCEPT, load_id=load.load_id)])
        calls = [_call("run_a", 1, "extractor", "model-x", "scope1_emissions", ["scope1_emissions"], cid),
                 _call("run_a", 2, "verifier", "model-y", "scope1_emissions", ["scope1_emissions"], cid),
                 _call("run_a", 3, "extractor", "model-x", None, ["scope1_emissions", "revenue"], cid),
                 _call("run_a", 4, "gate", "model-x", "revenue", ["revenue"], cid)]
        for c in calls:
            s.add(c)
            s.flush()
        s.add(ModelCallChunk(call_id=calls[0].call_id, chunk_id="ch_1", rank=1, sent=True))
        item = m.ReviewItem(run_id="run_a", company_id=cid, item_key="k1", observation_id=o1, payload={})
        s.add(item)
        s.flush()
        s.add(m.ReviewItemObservation(review_item_id=item.id, observation_id=o1))
        decision = m.ReviewDecision(run_id="run_a", review_item_id=item.id, decision=m.DecisionKind.APPROVE, row={},
                                    reviewer="Steffen", comment="checked p. 7")
        s.add(decision)
        s.add(m.ReviewCosign(run_id="run_a", review_item_id=item.id, row={}, reviewer="Anna"))
        s.flush()
        s.execute(update(m.CompanyFact).where(m.CompanyFact.observation_id == o1).values(decision_id=decision.id))
        return Seeded(o1, o2, [c.call_id for c in calls], cid, doc_file)


@pytest.fixture
def seeded(tmp_path) -> Seeded:
    return _seed(tmp_path)


@pytest.fixture
def client():
    app.dependency_overrides[current_user] = lambda: Principal(user_id="a", name="Ann", role="analyst")
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)


def _open(response) -> dict:
    assert response.status_code == 200, response.text
    z = zipfile.ZipFile(BytesIO(response.content))
    return {name: z.read(name) for name in z.namelist()}


def _observation_zip(client, seeded, which="o1") -> dict:
    return _open(client.get(f"/api/observations/{getattr(seeded, which)}/audit-package.zip"))


def _package(client, seeded, which="o1") -> dict:
    return json.loads(_observation_zip(client, seeded, which)["package.json"])


def _html(client, seeded) -> str:
    return _observation_zip(client, seeded)["index.html"].decode()


def test_zip_has_the_three_entries_and_matching_sums(client, seeded):
    r = client.get(f"/api/observations/{seeded.o1}/audit-package.zip")
    assert r.headers["content-type"] == "application/zip"
    assert r.headers["content-disposition"] == f'attachment; filename="audit-observation-{seeded.o1}.zip"'
    files = _open(r)
    assert list(files) == ["package.json", "index.html", "SHA256SUMS"]
    sums = files["SHA256SUMS"].decode()
    assert sums == (f"{hashlib.sha256(files['package.json']).hexdigest()}  package.json\n"
                    f"{hashlib.sha256(files['index.html']).hexdigest()}  index.html\n")


def test_package_names_the_value_its_evidence_and_its_decision(client, seeded):
    pkg = _package(client, seeded)
    assert (pkg["package_version"], pkg["scope"], pkg["generated_by"]["role"]) == (
        2, {"kind": "observation", "observation_id": seeded.o1}, "analyst")
    assert pkg["generated_at"].endswith("Z")
    (o,) = pkg["observations"]
    assert (o["id"], o["field_id"], o["value"], o["unit"], o["run_id"], o["company"]["name"]) == (
        seeded.o1, "scope1_emissions", 1234, "tCO2e", "run_a", "Acme AG")
    assert [f["valid_to"] for f in o["facts"]] == [None]
    (c,) = o["citations"]
    assert (c["doc_id"], c["page"], c["quote"], c["char_start"], c["char_end"], c["passage_id"],
            c["parser_version"], c["chunker_version"]) == ("doc_1", 7, "Scope 1: 1,234 t", 100, 116, "ch_1", "p1", "c1")
    (a,) = o["approvals"]  # reached through the review item and the fact's decision_id, once
    assert (a["decision"], a["reviewer"], a["comment"]) == ("approve", "Steffen", "checked p. 7") and a["decided_at"]
    assert [c["reviewer"] for c in o["cosigns"]] == ["Anna"]


def test_package_names_the_rate_table_and_the_qualifiers(client, seeded):
    with transaction() as s:
        s.execute(update(m.FieldObservation).where(m.FieldObservation.id == seeded.o1).values(
            fx_rate=1.08127, fx_rate_ref="fx_v2:EUR->USD:2023", qualifiers=["excluding divestments"]))
    (o,) = _package(client, seeded)["observations"]
    assert (o["fx_rate"], o["fx_rate_ref"], o["qualifiers"]) == (1.08127, "fx_v2:EUR->USD:2023", ["excluding divestments"])


def test_a_citation_without_a_passage_has_null_versions(client, seeded):
    with transaction() as s:
        s.add(m.ValueCitation(observation_id=seeded.o1, doc_id="doc_1", passage_id=None))
    citations = _package(client, seeded)["observations"][0]["citations"]
    assert [(c["parser_version"], c["chunker_version"]) for c in citations if c["passage_id"] is None] == [(None, None)]


def test_model_calls_follow_company_and_field(client, seeded):
    c1, c2, c3, _ = seeded.calls
    pkg = _package(client, seeded)
    assert pkg["observations"][0]["model_call_ids"] == [c1, c2, c3]  # C3 through field_ids; C4 is another field
    assert [c["call_id"] for c in pkg["model_calls"]] == [c1, c2, c3]
    first = pkg["model_calls"][0]
    assert (first["role"], first["model"], first["system"], first["prompt"]) == ("extractor", "model-x", "sys-C1", "prompt-C1")
    assert (first["system_sha256"], first["prompt_sha256"]) == (sha("sys-C1"), sha("prompt-C1"))
    assert first["chunks"] == [{"chunk_id": "ch_1", "rank": 1, "sent": True}]
    assert pkg["observations"][0]["model_diversity"] == {
        "extractor_models": ["model-x"], "verifier_models": ["model-y"], "check": CHECK}


def _link(observation_id: int, calls: list[int]) -> None:
    with transaction() as s:
        for c in s.scalars(select(ModelCall).where(ModelCall.call_id.in_(calls))):
            s.add(m.ObservationCall(observation_id=observation_id, call_id=c.call_id, role=c.role, model=c.model,
                                    prompt_version=c.prompt_version, called_at=c.created_at))


def test_linked_calls_replace_the_matching_ones(client, seeded):  # evidence-chain-pilot AC-19
    c1, c2, _, _ = seeded.calls
    assert _package(client, seeded)["observations"][0]["calls_linked_by"] == "match"
    _link(seeded.o1, [c1, c2])
    pkg = _package(client, seeded)
    (o,) = pkg["observations"]
    assert (o["model_call_ids"], o["calls_linked_by"]) == ([c1, c2], "id")
    assert [c["call_id"] for c in pkg["model_calls"]] == [c1, c2]


def test_a_linked_call_of_an_earlier_run_does_not_match_the_other_values_of_the_run(client, seeded):
    with transaction() as s:
        s.add(m.Run(run_id="run_0", run_type="extraction", status=m.RunStatus.COMPLETED))
        s.flush()
        earlier = _call("run_0", 8, "extractor", "model-old", "scope1_emissions", ["scope1_emissions"], seeded.company)
        s.add(earlier)
        s.flush()
        [other] = record(s, [ObservationIn(
            company_id=seeded.company, field_id="scope1_emissions", field_version=1, source_kind=m.SourceKind.EXTRACTION, value=900,
            period_end=date(2023, 12, 31), value_state=m.ValueState.FOUND, route=m.Route.AUTO_ACCEPT, run_id="run_a")])
        linked = earlier.call_id
    _link(other, [linked])
    run = json.loads(_open(client.get("/api/runs/run_a/audit-package.zip"))["package.json"])
    assert {o["id"]: (o["model_call_ids"], o["calls_linked_by"]) for o in run["observations"]} == {
        seeded.o1: (seeded.calls[:3], "match"), other: ([linked], "id")}


def test_linked_calls_of_an_earlier_run_are_in_the_package_and_a_deleted_one_is_named(client, seeded):  # AC-19
    with transaction() as s:
        s.add(m.Run(run_id="run_0", run_type="extraction", status=m.RunStatus.COMPLETED))
        s.flush()
        earlier = [_call("run_0", n, role, model, "scope1_emissions", ["scope1_emissions"], seeded.company)
                   for n, role, model in ((8, "extractor", "model-old"), (9, "verifier", "model-gone"))]
        s.add_all(earlier)
        s.flush()
        kept, gone = [c.call_id for c in earlier]
    _link(seeded.o1, [kept, gone])
    with transaction() as s:
        s.execute(delete(ModelCall).where(ModelCall.call_id == gone))
    files = _observation_zip(client, seeded)
    pkg = json.loads(files["package.json"])
    (o,) = pkg["observations"]
    assert o["model_call_ids"] == [kept, gone] and [c["call_id"] for c in pkg["model_calls"]] == [kept]
    assert (o["model_diversity"]["extractor_models"], o["model_diversity"]["verifier_models"]) == (["model-old"], ["model-gone"])
    assert f"Call {gone}: prompt and answer were deleted after the retention period" in files["index.html"].decode()
    run = json.loads(_open(client.get("/api/runs/run_a/audit-package.zip"))["package.json"])
    assert [c["call_id"] for c in run["model_calls"]] == [*seeded.calls, kept]


def test_a_call_without_company_id_is_matched_through_the_run_company_list(client, seeded):
    with transaction() as s:
        s.execute(update(ModelCall).where(ModelCall.call_id == seeded.calls[0]).values(company_id=None))
    assert seeded.calls[0] in _package(client, seeded)["observations"][0]["model_call_ids"]


def test_a_provider_observation_has_no_run_and_only_the_load_name_and_time(client, seeded):
    files = _observation_zip(client, seeded, "o2")
    pkg = json.loads(files["package.json"])
    (o,) = pkg["observations"]
    assert (pkg["run"], o["model_call_ids"], pkg["model_calls"], o["approvals"]) == (None, [], [], [])
    assert sorted(o["load"]) == ["fetched_at", "source_name"] and o["load"]["source_name"] == "Provider X"
    assert b"payload_uri" not in files["package.json"] and b"secret.json" not in files["package.json"]


def test_run_package_holds_every_observation_and_call_of_the_run(client, seeded):
    r = client.get("/api/runs/run_a/audit-package.zip")
    assert r.headers["content-disposition"] == 'attachment; filename="audit-run-run_a.zip"'
    files = _open(r)
    pkg = json.loads(files["package.json"])
    assert pkg["scope"] == {"kind": "run", "run_id": "run_a"}
    assert [o["id"] for o in pkg["observations"]] == [seeded.o1]
    assert [c["call_id"] for c in pkg["model_calls"]] == seeded.calls
    assert [(a["attempt_no"], a["principal"]) for a in pkg["run"]["attempts"]] == [(1, "dev")]
    html = files["index.html"].decode()
    before = html[:html.index("<h2>")]  # the run block comes first
    assert "<h1>Audit package · run run_a</h1>" in before
    assert all(t in before for t in ("extraction", "model-x", "model-y", "<h3>Run-level model calls</h3>"))
    assert sha("prompt-C4") in before  # a gate call belongs to no observation
    assert sha("prompt-C1") not in before


def test_unknown_observation_and_run_are_404(client):
    r = client.get("/api/observations/999999999/audit-package.zip")
    assert (r.status_code, r.json()["detail"]) == (404, "Observation not found")
    r = client.get("/api/runs/no_such_run/audit-package.zip")
    assert (r.status_code, r.json()["detail"]) == (404, "Run not found")


def test_a_viewer_gets_403_on_both_endpoints(seeded):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    try:
        for url in (f"/api/observations/{seeded.o1}/audit-package.zip", "/api/runs/run_a/audit-package.zip"):
            r = TestClient(app).get(url)
            assert (r.status_code, r.json()["detail"]) == (403, "Requires role 'analyst' or higher")
    finally:
        app.dependency_overrides.pop(current_user, None)


def test_a_run_with_more_than_5000_calls_is_413(client, seeded):
    with transaction() as s:
        n = s.scalar(select(func.count()).select_from(ModelCall))
        s.execute(ModelCall.__table__.insert(), [
            {"run_id": "run_a", "attempt_no": 1, "company_key": "acme", "field_ids": [], "stage": "extract",
             "role": "extractor", "system": "s", "prompt": "p"} for _ in range(5001 - n)])
    r = client.get("/api/runs/run_a/audit-package.zip")
    assert (r.status_code, r.json()["detail"]) == (413, "Run too large for one audit package: 5001 model calls (limit 5000)")


def test_the_page_lists_the_sections_in_order_and_the_hashes(client, seeded):
    html = _html(client, seeded)
    assert "<h1>Audit package · observation" in html and f"observation {seeded.o1}</h1>" in html
    h3 = [html.index(f"<h3>{t}</h3>") for t in ("Value", "Evidence", "Model calls", "Checks", "Human review")]
    assert h3 == sorted(h3)
    assert html.index("<h2>Documents</h2>") < html.index("<h2>About this package</h2>")
    assert sha("prompt-C1") in html and "checked p. 7" in html
    assert not any(tag in html for tag in ("<script", "<link", "<img"))
    assert '<a href="https://example.org/ar.pdf">' in html


def test_database_text_is_escaped_and_only_http_urls_become_links(client, seeded):
    with transaction() as s:
        s.execute(update(m.ValueCitation).values(quote="<script>alert(1)</script>"))
        s.execute(update(m.Document).values(source_url="javascript:alert(1)"))
    html = _html(client, seeded)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html and "<script" not in html
    assert 'href="javascript:' not in html and "javascript:alert(1)" in html


def test_without_a_review_the_page_says_so(client, seeded):
    with transaction() as s:
        s.execute(update(m.CompanyFact).values(decision_id=None))
        s.execute(delete(m.ReviewCosign))
        s.execute(delete(m.ReviewDecision))
    pkg = _package(client, seeded)
    assert pkg["observations"][0]["approvals"] == [] and "No human decision recorded." in _html(client, seeded)


def _rows() -> list:
    with transaction() as s:
        return [[{c.name: getattr(r, c.name) for c in t.__table__.columns} for r in s.scalars(select(t).order_by(
            t.__table__.primary_key.columns.values()[0]))]
            for t in (m.FieldObservation, m.ValueCitation, ModelCall, m.ReviewDecision, m.CompanyFact)]


def test_two_requests_give_the_same_package_and_change_no_row(client, seeded):
    before = _rows()
    first, second = _package(client, seeded), _package(client, seeded)
    first.pop("generated_at"), second.pop("generated_at")
    assert first == second and _rows() == before


def test_the_trail_and_the_call_detail_are_unchanged_by_a_package_request(client, seeded):
    with transaction() as s:
        fact_id = s.scalar(select(m.CompanyFact.id).where(m.CompanyFact.observation_id == seeded.o1))
    urls = [f"/api/facts/{fact_id}/trail", f"/api/model-calls/{seeded.calls[0]}"]
    before = [client.get(u).json() for u in urls]
    _package(client, seeded)
    assert [client.get(u).json() for u in urls] == before


def test_an_observation_package_leaves_out_another_companys_calls(client, seeded):
    with transaction() as s:
        other = ensure_universe_company(s, "beta", name="Beta SE")
        s.add(m.RunCompany(run_id="run_a", company_id=other, ordinal=1, ref={"company_id": "beta"}))
        s.add(ModelCall(run_id="run_a", attempt_no=1, company_key="beta", company_id=other, field_id="scope1_emissions",
                        field_ids=["scope1_emissions"], stage="extract", role="extractor", model="model-x",
                        system="s", prompt="beta prompt"))
    assert [c["prompt"] for c in _package(client, seeded)["model_calls"]] == ["prompt-C1", "prompt-C2", "prompt-C3"]


def _document(client, seeded) -> dict:
    return _package(client, seeded)["documents"][0]


def test_document_hash_comes_from_the_storage_uri_file(client, seeded):
    d = _document(client, seeded)
    assert (d["bytes_source"], d["document_sha256"], d["matches_content_key"]) == ("storage_uri", KEY, True)
    text = json.dumps(_package(client, seeded))
    assert '"storage_uri":' not in text and '"local_path":' not in text and str(seeded.doc_file) not in text  # keys, not values


def test_a_document_without_readable_bytes_is_still_listed(client, seeded):
    seeded.doc_file.unlink()
    d = _document(client, seeded)
    assert (d["bytes_source"], d["document_sha256"], d["matches_content_key"]) == (None, None, None)
    assert "not available" in _html(client, seeded)


def test_an_edgar_style_content_key_does_not_match_the_bytes(client, seeded):
    with transaction() as s:
        s.execute(update(m.Document).values(content_key="edgar-accession-x"))
    d = _document(client, seeded)
    assert (d["document_sha256"], d["matches_content_key"]) == (KEY, False)


def test_the_blob_store_is_read_when_the_storage_uri_file_is_gone(client, seeded, tmp_path):
    seeded.doc_file.unlink()
    blob = tmp_path / "blobs" / KEY[:2] / KEY
    blob.parent.mkdir(parents=True)
    blob.write_bytes(HELLO)
    d = _document(client, seeded)
    assert (d["bytes_source"], d["document_sha256"]) == ("blob_store", KEY)


def test_local_path_is_the_last_resort(client, seeded, tmp_path):
    local = tmp_path / "local.bin"
    local.write_bytes(HELLO)
    seeded.doc_file.unlink()
    with transaction() as s:
        s.execute(update(m.Document).values(local_path=str(local)))
    d = _document(client, seeded)
    assert (d["bytes_source"], d["document_sha256"]) == ("local_path", KEY)


def test_the_storage_uri_file_wins_over_the_blob_store(client, seeded, tmp_path):
    blob = tmp_path / "blobs" / KEY[:2] / KEY
    blob.parent.mkdir(parents=True)
    blob.write_bytes(b"other")
    d = _document(client, seeded)
    assert (d["bytes_source"], d["document_sha256"]) == ("storage_uri", KEY)


def test_ids_are_shown_neutral_and_the_texts_of_a_call_stay_as_hashed(client, seeded):
    sent = "Report prov:strata_jrc:revenue"
    with transaction() as s:
        s.execute(update(ModelCall).where(ModelCall.call_id == seeded.calls[0])
                  .values(prompt=sent, field_ids=["scope1_emissions", "prov:strata_jrc:revenue"]))
    call = next(c for c in _package(client, seeded)["model_calls"] if c["call_id"] == seeded.calls[0])
    assert call["field_ids"] == ["scope1_emissions", "prov:jrc:revenue"]
    assert (call["prompt"], call["prompt_sha256"]) == (sent, sha(sent))
