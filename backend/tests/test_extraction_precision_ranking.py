"""Spec extraction-precision, slice 1: Max mode reranks on the Argus field path, and word forms match."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from arp.argus.profiles import ProfileSettings, standard_settings, step_overrides
from arp.config import Settings
from arp.db.postgres_models import DocumentChunkModel
from arp.db.session import transaction
from arp.extraction.field_graph import document_evidence, field_evidence
from arp.extraction.steps import MODES
from arp.retrieval import embeddings, rerank
from arp.retrieval.evidence import EvidenceRequest, _bm25, _tsquery, find_evidence, keywords_match
from arp.retrieval.index import index_documents
from arp.schemas.common import DocType, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition

TEXT = "# Item 1. Business\nWe operate 774 gas stations. We also sell coffee.\n"


def source(doc_id: str, text: str) -> SourceDocument:
    return SourceDocument(doc_id=doc_id, company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title=doc_id,
                          full_text=text, content_key=f"key_{doc_id}", parser_version="pv1")


def settings_for(pg, tmp_path, **kw) -> Settings:
    return Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store", **kw)


@pytest.fixture
def calls(monkeypatch) -> dict[str, int]:
    """How often the reranker and the query embedding ran."""
    seen = {"rerank": 0, "embed": 0}
    embed = embeddings.embed_texts

    def score(query, texts):
        seen["rerank"] += 1
        return [float(i) for i in range(len(texts))]

    def embed_counted(texts):
        seen["embed"] += 1
        return embed(texts)

    monkeypatch.setattr(rerank, "_score", score)
    monkeypatch.setattr(embeddings, "embed_texts", embed_counted)
    return seen


def field() -> FieldDefinition:
    return FieldDefinition(field_id="stations", name="Gas stations", description="How many gas stations are operated",
                           data_type=FieldDataType.NUMBER, extraction_instructions="count", seed_keywords=["gas stations"])


def run_field(settings: Settings) -> dict:
    explain: dict = {}
    assert field_evidence(field(), [source("d1", TEXT)], settings, explain=explain)
    return explain


def test_lean_with_rerank_enabled_reranks_the_field_path(pg, tmp_path, calls):  # AC-1
    explain = run_field(settings_for(pg, tmp_path, rerank_enabled=True))
    assert calls["rerank"] == 1 and explain["method"] == "rerank" and explain["reranked"] is True


def test_the_default_does_not_rerank(pg, tmp_path, calls):  # AC-2
    explain = run_field(settings_for(pg, tmp_path))
    assert calls["rerank"] == 0 and explain["method"] == "lean"


def test_fulltext_profile_stays_fulltext_even_with_rerank_enabled(pg, tmp_path, calls):  # AC-3
    explain = run_field(settings_for(pg, tmp_path, rerank_enabled=True, evidence_profile="fulltext"))
    assert calls == {"rerank": 0, "embed": 0} and explain["method"] == "fulltext"


def test_max_mode_reranks(pg, tmp_path, calls):  # AC-4
    run_field(MODES["max"].apply(settings_for(pg, tmp_path)))
    assert calls["rerank"] == 1


def test_document_evidence_does_not_rerank(pg, tmp_path, calls):  # AC-4b
    explain: dict = {}
    settings = settings_for(pg, tmp_path, rerank_enabled=True)
    assert document_evidence([source("d1", TEXT)], "gas stations", ["gas stations"], settings, explain=explain)
    assert calls["rerank"] == 0 and explain["method"] == "lean"


def test_a_profile_with_the_reranker_off_beats_max_mode(pg, tmp_path, calls):  # AC-4c
    profile = standard_settings().model_copy(update={"reranker": "off"})
    settings = step_overrides(profile).apply(MODES["max"].apply(settings_for(pg, tmp_path)))
    assert isinstance(profile, ProfileSettings) and settings.rerank_enabled is False
    run_field(settings)
    assert calls["rerank"] == 0


def terms(**kw) -> set[str]:
    return set((_tsquery(EvidenceRequest(company_id="c", **{"query": "", **kw})) or "").split(" | "))


def test_a_plural_adds_the_english_stem_and_the_german_singular_prefix():  # AC-5
    assert {"emissions", "emiss:*", "emission:*"} <= terms(query="emissions")
    assert {"invest:*", "investment:*"} <= terms(query="investments")


def test_a_stem_is_used_only_when_it_prefixes_the_word():  # AC-5b
    assert "emiss:*" in terms(query="emission") and "emission:*" not in terms(query="emission")
    umsatz = terms(query="Umsatzerlöse")
    assert "umsatzerlös:*" in umsatz and "umsatzerlos:*" not in umsatz


def test_a_stem_that_would_over_cut_an_english_word_is_not_used():  # spec amendment: no `inter:*`, `offs:*`, `unit:*`
    for word in ("interest", "offsets", "units", "market", "scope", "target"):
        assert not {t for t in terms(query=word) if t.endswith(":*")} - {"offset:*"}, word
    assert "offset:*" in terms(query="offsets") and "emission:*" in terms(query="emissionen")


def test_phrases_and_words_with_digits_stay_exact():  # AC-6
    found = terms(keywords=["net zero", "CO2"])
    assert "net <-> zero" in found and not any(t.endswith(":*") for t in found)


def test_bm25_counts_a_word_form_as_a_hit():  # AC-8b
    rows = [type("Row", (), {"chunk_id": "c1", "section_id": "s", "role": "r", "doc_id": "d", "char_start": 0, "char_end": 10,
                             "text": "Emissionen sanken"})()]
    found = _bm25(rows, {"emissions": 1.0}, {"emissions": 1}, 2)
    assert len(found) == 1 and found[0].scores.fulltext > 0


def test_a_word_form_counts_only_for_a_chunk_without_the_exact_word():  # spec amendment (recall@5 on the gold set)
    def row(chunk_id: str, text: str):
        return type("Row", (), {"chunk_id": chunk_id, "section_id": "s", "role": "r", "doc_id": "d", "char_start": 0,
                                "char_end": 10, "text": text})()

    scores = {m.chunk_id: m.scores.fulltext for m in _bm25(
        [row("form", "Emissionen sanken stark"), row("exact", "emissions rose")], {"emissions": 1.0}, {"emissions": 2}, 4)}
    assert scores["form"] > 0 and scores["exact"] > 0
    exact_only = _bm25([row("both", "emissions rose rose")], {"emissions": 1.0}, {"emissions": 2}, 4)[0].scores.fulltext
    with_forms = _bm25([row("both", "emissions emission emissionen")], {"emissions": 1.0}, {"emissions": 2}, 4)[0].scores.fulltext
    assert with_forms == pytest.approx(exact_only)  # same length, one exact hit each: the other forms add nothing


def indexed(settings: Settings, *docs: SourceDocument) -> None:
    index_documents(list(docs), settings, embed=False)


def find(settings: Settings, doc_ids: list[str], query: str, k: int = 8):
    return find_evidence(EvidenceRequest(doc_ids=doc_ids, query=query, profile="fulltext", k=k), settings)


def test_a_german_word_form_is_found(pg, tmp_path):  # AC-7
    settings = settings_for(pg, tmp_path)
    indexed(settings, source("d1", "# Klima\nUnsere Emissionen sanken.\n"))
    assert len(find(settings, ["d1"], "emission").passages) == 1


def test_a_german_noun_matches_an_english_query(pg, tmp_path):  # AC-8c
    settings = settings_for(pg, tmp_path)
    indexed(settings, source("d1", "# Lage\nUnsere Investitionen stiegen.\n"))
    assert len(find(settings, ["d1"], "investments").passages) == 1


def test_the_exact_word_still_ranks_above_a_word_form(pg, tmp_path):  # AC-8
    settings = settings_for(pg, tmp_path)
    indexed(settings, source("d1", "# Klima\nDie Emissionen des Konzerns sanken im Jahr 2024 deutlich.\n"),
            source("d2", "# Klima\nScope 1 emissions and emission targets.\n"))
    passages = find(settings, ["d1", "d2"], "emissions", k=2).passages
    assert [p.doc_id for p in passages] == ["d2", "d1"]


def test_the_keyword_filter_matches_word_forms(pg, tmp_path):  # AC-8d
    settings = settings_for(pg, tmp_path)
    indexed(settings, source("d1", "# Klima\nUnsere Emissionen sanken.\n"))
    with transaction(pg) as session:
        hits = session.scalars(select(DocumentChunkModel.chunk_id).where(keywords_match(["emissions"]))).all()
    assert len(hits) == 1
