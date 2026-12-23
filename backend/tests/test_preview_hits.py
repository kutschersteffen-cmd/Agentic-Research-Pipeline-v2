"""schema-workbench slice 6: the search-term preview over HTTP (AC-99, AC-100, AC-101, AC-133)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.routers import preview_hits
from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.db import models as m
from arp.db.postgres_models import DocumentChunkModel, DocumentSectionModel
from arp.db.session import transaction
from arp.retrieval.sections import CHUNKER_VERSION

URL = "/api/extraction/preview-hits"


def _index(dsn: str, name: str, *chunks: tuple[str, int, str, str]) -> str:
    """A registry company with one current chunk per (doc type, page, text, doc id); returns its id."""
    with transaction(dsn) as s:
        company = m.Company(name=name)
        s.add(company)
        s.flush()
        for i, (doc_type, page, text, doc_id) in enumerate(chunks):
            key = f"{company.id}-{i}"
            s.add(DocumentSectionModel(section_id=f"sec_{key}", content_key=key, parser_version="p", chunker_version="2", ordinal=0, heading="h",
                                       heading_path=[], role="body", level=1, kind="text", char_start=0, char_end=5,
                                       page_start=page, page_end=page))
            s.flush()
            s.add(DocumentChunkModel(chunk_id=f"chk_{key}", doc_id=doc_id, company_id=str(company.id), doc_type=doc_type,
                                     content_key=key, parser_version="p", chunker_version=CHUNKER_VERSION, section_id=f"sec_{key}",
                                     char_start=i, char_end=i + 5, page=page, token_count=1, text=text))
        return str(company.id)


@pytest.fixture
def api(pg, tmp_path):
    app = FastAPI()
    app.add_exception_handler(ClientInputError, lambda _r, e: JSONResponse({"detail": str(e)}, status_code=400))  # as main.py
    app.include_router(preview_hits.router)
    app.dependency_overrides[deps.settings_dep] = lambda: Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")
    e1 = _index(pg, "e1", ("10-K", 9, "The PEM stack " + "x" * 400, "d1"), ("10-K", 3, "A PEM stack here", "d1"),
                ("10-K", 5, "a stack of PEM cells", "d1"), ("annual_report", 1, "PEM stack in a report", "d2"))
    u1 = _index(pg, "u1", ("10-K", 1, "nothing relevant", "d3"))
    return TestClient(app), e1, u1


def test_counts_phrase_hits_and_lists_samples_in_page_order(api):  # AC-99
    c, e1, u1 = api
    body = c.post(URL, json={"keywords": ["PEM stack"], "company_ids": [e1, u1], "doc_types": ["10-K"]}).json()
    assert (body["chunks"], body["companies_with_hits"], body["companies_without_hits"]) == (2, 1, [u1])
    assert [s["page"] for s in body["samples"]] == [3, 9]
    assert all(len(s["text"]) <= 300 for s in body["samples"]) and body["samples"][1]["text"].startswith("The PEM stack")


def test_no_doc_types_means_every_type_and_samples_stop_at_three(api):
    c, e1, u1 = api
    body = c.post(URL, json={"keywords": ["pem"], "company_ids": [u1, e1]}).json()
    assert body["chunks"] == 4 and len(body["samples"]) == 3 and {s["company_id"] for s in body["samples"]} == {e1}


def test_samples_follow_the_order_of_company_ids(api, pg):
    c, e1, _ = api
    e2 = _index(pg, "e2", ("10-K", 1, "PEM stack", "d0"))
    body = c.post(URL, json={"keywords": ["PEM stack"], "company_ids": [e2, e1]}).json()
    assert [s["company_id"] for s in body["samples"]] == [e2, e1, e1]


def test_keywords_without_a_searchable_word_are_a_400(api):  # AC-100
    c, e1, _ = api
    r = c.post(URL, json={"keywords": ["the", "&"], "company_ids": [e1]})
    assert (r.status_code, r.json()["detail"]) == (400, "Give at least one search term.")


def test_limits_are_a_422(api):  # AC-101
    c, e1, _ = api
    assert c.post(URL, json={"keywords": ["PEM stack"], "company_ids": [e1] * 26}).status_code == 422
    assert c.post(URL, json={"keywords": [], "company_ids": [e1]}).status_code == 422
    assert c.post(URL, json={"keywords": ["a"] * 41, "company_ids": [e1]}).status_code == 422


def test_an_id_that_is_no_indexed_company_has_no_hits(api):  # AC-133
    c, e1, _ = api
    body = c.post(URL, json={"keywords": ["PEM stack"], "company_ids": [e1, "nope"]}).json()
    assert body["companies_without_hits"] == ["nope"]


def test_excluded_words_leave_passages_out_and_are_counted(api):
    c, e1, u1 = api
    body = c.post(URL, json={"keywords": ["PEM stack"], "company_ids": [e1, u1], "exclude": ["here", "report"]}).json()
    assert (body["chunks"], body["excluded"]) == (1, 2)
    assert [s["page"] for s in body["samples"]] == [9]
    assert c.post(URL, json={"keywords": ["PEM stack"], "company_ids": [e1]}).json()["excluded"] == 0
