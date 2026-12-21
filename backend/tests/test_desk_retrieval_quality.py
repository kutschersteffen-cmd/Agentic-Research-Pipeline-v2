"""Spec desk-retrieval-quality: a passage's window holds its chunk, and `search_sections` finds spelling variants."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import current_user
from arp.api.main import app
from arp.config import Settings, get_settings
from arp.core.auth import Principal
from arp.db import models as m
from arp.db.postgres_models import DocumentChunkModel, DocumentSectionModel
from arp.db.session import transaction
from arp.retrieval.evidence import EvidenceRequest, context_window, find_evidence
from arp.retrieval.financial_tokens import normalize_token, uk_us_variants
from arp.retrieval.sections import CHUNKER_VERSION

SEARCH = "/api/semantic/query/search-sections"


@pytest.mark.parametrize(("args", "expected"), [
    ((431834, 432307, 433754, 433766, 1500), (431321, 432821)),  # chunk outside its section: centred on the chunk
    ((100, 300, 200, 1000, 400), (0, 400)),                      # crosses the section start: counts as outside
    ((1000, 1100, 900, 5000, 500), (900, 1400)),                 # inside the section: as before
    ((10, 60, 2000, 3000, 200), (0, 135)),
])
def test_context_window_holds_a_chunk_outside_its_section(args, expected):
    assert context_window(*args) == expected


def test_uk_us_variants_pair_yse_and_yze_endings():
    assert "electrolyzer" in uk_us_variants("electrolyser")
    assert "electrolysers" in uk_us_variants("electrolyzers")
    assert "catalyzed" in uk_us_variants("catalysed")
    assert uk_us_variants("use") == {"use"}  # under 7 letters
    assert "analyze" in uk_us_variants("analyse")  # the word list keeps its pairs
    assert normalize_token("electrolyser") == "electrolyser"


def _company(s) -> str:
    c = m.Company(name="C")
    s.add(c)
    s.flush()
    return str(c.id)


def _chunk(s, company, n, text, *, start=0, section="s1", doc="d1"):
    s.add(DocumentChunkModel(
        chunk_id=f"k{n}", doc_id=doc, company_id=company, doc_type="annual_report", content_key=f"key_{doc}",
        parser_version="p1", chunker_version=CHUNKER_VERSION, section_id=section, char_start=start,
        char_end=start + len(text), page=1, token_count=5, text=text))


def _section(s, section="s1", doc="d1", ordinal=1, start=0, end=100_000):
    s.add(DocumentSectionModel(
        section_id=section, content_key=f"key_{doc}", parser_version="p1", chunker_version=CHUNKER_VERSION,
        ordinal=ordinal, heading="H", heading_path=["H"], role="h", level=1, kind="text", char_start=start,
        char_end=end, page_start=1, page_end=1))
    s.flush()


@pytest.fixture
def client(pg, monkeypatch, tmp_path):
    from arp.runtime.container import wire

    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    get_settings.cache_clear()
    wire()
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="v", role="viewer", roles=[])
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)
    get_settings.cache_clear()


def _search(client, query, company):
    body = client.post(SEARCH, json={"query": query, "company_ids": [company]}).json()
    return body["match"], [h["text"] for h in body["hits"]], body


def _with_chunks(pg, *texts, extra=()):
    with transaction(pg) as s:
        company = _company(s)
        _section(s)
        for n, text in enumerate([*texts, *extra]):
            _chunk(s, company, n, text)
    return company


ELECTROLYZER = "We plan 2 GW of electrolyzer capacity by 2030."


def test_a_passage_window_holds_its_chunk_when_its_section_is_another_one(pg, tmp_path):
    text = "x" * 100 + "We invest EUR 8bn in our distribution networks." + "y" * 300
    with transaction(pg) as s:
        company = _company(s)
        _section(s, start=400, end=412)
        _chunk(s, company, 1, text[100:147], start=100)
    settings = Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")
    pkg = find_evidence(EvidenceRequest(company_id=company, query="distribution networks invest", profile="fulltext"),
                        settings)
    assert pkg.passages
    assert pkg.passages[0].context_char_start <= 100 and pkg.passages[0].context_char_end >= 147


def test_search_falls_back_to_the_rarest_words_when_no_chunk_has_all(pg, client):
    company = _with_chunks(pg, ELECTROLYZER, "Our sector targets are set.")
    match, texts, _ = _search(client, "electrolyser capacity targets", company)
    assert (match, texts[0]) == ("any", ELECTROLYZER)


def test_search_with_every_word_in_a_chunk_returns_only_that_chunk(pg, client):
    company = _with_chunks(pg, "Electrolyzer capacity targets were raised.", ELECTROLYZER)
    assert _search(client, "electrolyser capacity targets", company)[:2] == (
        "all", ["Electrolyzer capacity targets were raised."])


def test_search_matches_stems_and_spellings(pg, client):
    company = _with_chunks(pg, "Emissions fell in 2025.", ELECTROLYZER)
    assert _search(client, "emission", company)[:2] == ("all", ["Emissions fell in 2025."])
    assert _search(client, "electrolysers", company)[:2] == ("all", [ELECTROLYZER])


@pytest.mark.parametrize(("query", "texts", "hits"), [
    ('"electrolyzer capacity"', [ELECTROLYZER, "Our sector targets are set."], 1),
    ("targets -sector", [ELECTROLYZER, "Our sector targets are set."], 0),
    ("the and of", ["The plan and the cost of it."], 1),
    ("solar or wind", ["Solar output rose.", "Wind output fell."], 2),
])
def test_search_with_web_syntax_or_no_content_word_runs_as_before(pg, client, query, texts, hits):
    company = _with_chunks(pg, *texts)
    match, found, _ = _search(client, query, company)
    assert (match, len(found)) == ("syntax", hits)


def test_or_hits_are_ordered_by_word_rarity(pg, client):
    company = _with_chunks(pg, "Targets and capacity targets.", "Electrolyzer capacity.",
                           extra=[f"Capacity and targets row {n}." for n in range(1, 21)])
    match, texts, _ = _search(client, "electrolyzer capacity targets", company)
    assert (match, texts[0]) == ("any", "Electrolyzer capacity.")


def test_search_stays_with_the_requested_company(pg, client):
    company = _with_chunks(pg, ELECTROLYZER, "Our sector targets are set.")
    with transaction(pg) as s:
        other = _company(s)
        _section(s, "s2", "d2")
        _chunk(s, other, 99, "Electrolyzer capacity targets were raised.", section="s2", doc="d2")
    match, _, body = _search(client, "electrolyser capacity targets", company)
    assert match == "any" and {h["company_id"] for h in body["hits"]} == {company}
