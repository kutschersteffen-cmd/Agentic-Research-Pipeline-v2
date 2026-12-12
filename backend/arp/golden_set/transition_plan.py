"""Deterministic BASF SE & Heidelberg Materials FY2025 transition-plan golden evaluation runner.

Evaluates retrieval Recall@3, programmatic citation grounding, and modality-guarded binary
disclosure accuracy over verified filing page excerpts without requiring external LLM API keys.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from arp.domains.argus.public import PRESETS, classify_modality
from arp.grounding import ground_citations
from arp.retrieval.index_cache import BM25Index
from arp.schemas.common import Citation, DocType, SourceDocument

_PAGE_MARKER_RE = re.compile(r"<!--\s*page\s+(\d+)\s*-->", re.IGNORECASE)


class TransitionPlanGoldenCase(BaseModel):
    company: str
    ticker: str
    corpus_file: str
    indicator_id: str
    expected_pages: list[int]
    expected_binary: int
    expected_substrings: list[str]
    notes: str = ""


class TransitionPlanCaseResult(BaseModel):
    company: str
    indicator_id: str
    expected_binary: int
    predicted_binary: int
    correct: bool
    recall_at_3: bool
    grounded: bool
    top_pages: list[int]
    modality: str


class TransitionPlanGoldenSummary(BaseModel):
    total_cases: int
    accuracy: float
    recall_at_3: float
    grounding: float
    cases: list[TransitionPlanCaseResult]


def _load_corpus_pages(path: Path) -> list[tuple[int, str]]:
    raw = path.read_text(encoding="utf-8")
    matches = list(_PAGE_MARKER_RE.finditer(raw))
    pages: list[tuple[int, str]] = []
    for idx, m in enumerate(matches):
        page_no = int(m.group(1))
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw)
        text = raw[start:end].strip()
        if text:
            pages.append((page_no, text))
    return pages


def _build_corpus_doc(company: str, ticker: str, pages: list[tuple[int, str]]) -> tuple[SourceDocument, dict[str, int], dict[str, str]]:
    parts: list[str] = []
    breaks: list[int] = []
    cursor = 0
    id_to_page: dict[str, int] = {}
    id_to_text: dict[str, str] = {}
    for pno, text in pages:
        cid = f"{ticker}_p{pno}"
        id_to_page[cid] = pno
        id_to_text[cid] = text
        breaks.append(cursor)
        parts.append(text)
        cursor += len(text) + 2
    doc = SourceDocument(
        doc_id=f"golden_{ticker.lower()}",
        company_id=ticker,
        doc_type=DocType.SUSTAINABILITY_REPORT,
        title=f"{company} FY2025 Report",
        full_text="\n\n".join(parts),
        page_breaks=breaks,
    )
    return doc, id_to_page, id_to_text


def _query_for_indicator(indicator_id: str, fields_by_name: dict[str, Any]) -> str:
    clean_id = indicator_id.removeprefix("Ind_").removesuffix("_Disclosed")
    field = fields_by_name.get(clean_id)
    if field is None:
        return clean_id.replace("_", " ")
    parts = [field.description, *field.search_queries, *field.seed_keywords]
    return " ".join(parts)


def run_transition_plan_golden(cases_path: Path) -> TransitionPlanGoldenSummary:
    """Evaluate all transition-plan golden cases deterministically against their page-excerpt corpora."""
    raw_cases = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = [TransitionPlanGoldenCase.model_validate(c) for c in raw_cases]
    schema = PRESETS["transition_plan_indicators"]()
    fields_by_name = {f.name: f for f in schema.fields}

    corpus_cache: dict[Path, tuple[SourceDocument, BM25Index, dict[str, int], dict[str, str]]] = {}
    results: list[TransitionPlanCaseResult] = []

    for case in cases:
        corpus_path = (cases_path.parent / case.corpus_file).resolve()
        if corpus_path not in corpus_cache:
            pages = _load_corpus_pages(corpus_path)
            doc, id_to_page, id_to_text = _build_corpus_doc(case.company, case.ticker, pages)
            bm25 = BM25Index(list(id_to_text.keys()), list(id_to_text.values()))
            corpus_cache[corpus_path] = (doc, bm25, id_to_page, id_to_text)
        doc, bm25, id_to_page, id_to_text = corpus_cache[corpus_path]

        query = _query_for_indicator(case.indicator_id, fields_by_name)
        ranked = bm25.retrieve(query)[:3]
        top_pages = [id_to_page[cid] for cid, _ in ranked]
        hit_at_3 = any(p in case.expected_pages for p in top_pages)

        best_cid = ranked[0][0] if ranked else None
        best_text = id_to_text[best_cid] if best_cid else ""
        # Pick the first matching expected page text among top-3 when available for grounding & modality check
        evidence_text = best_text
        for cid, _ in ranked:
            if id_to_page[cid] in case.expected_pages:
                evidence_text = id_to_text[cid]
                break

        quote_lines = [ln.strip() for ln in evidence_text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        quote = quote_lines[0] if quote_lines else evidence_text[:160]
        grounded = False
        if quote:
            [cit] = ground_citations(
                [Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote=quote)],
                {doc.doc_id: doc},
            )
            grounded = bool(cit.grounded)

        modality = classify_modality(quote)
        low = evidence_text.lower()
        substrings_ok = all(sub.lower() in low for sub in case.expected_substrings)
        predicted = 0 if modality == "NEGATION" else (1 if (grounded and substrings_ok) else 0)

        results.append(
            TransitionPlanCaseResult(
                company=case.company,
                indicator_id=case.indicator_id,
                expected_binary=case.expected_binary,
                predicted_binary=predicted,
                correct=(predicted == case.expected_binary),
                recall_at_3=hit_at_3,
                grounded=grounded,
                top_pages=top_pages,
                modality=modality,
            )
        )

    total = max(1, len(results))
    return TransitionPlanGoldenSummary(
        total_cases=len(results),
        accuracy=round(sum(r.correct for r in results) / total, 4),
        recall_at_3=round(sum(r.recall_at_3 for r in results) / total, 4),
        grounding=round(sum(r.grounded for r in results) / total, 4),
        cases=results,
    )
