"""Page-image check for a value whose citation failed the text grounding check.

PDF tables often come out of text extraction with shifted columns or merged numbers, so a right
value can fail grounding. This renders the cited page and asks the model to read the figure off
the image. A match clears NOT_GROUNDED (not on high-risk fields); anything else stays in review."""

from __future__ import annotations

import asyncio
import bisect
import math
from collections.abc import Callable

from pydantic import BaseModel, Field

from arp.checks.numeric import candidates
from arp.ingestion.pdf_page import render_page
from arp.platform.llm.base import LLMClient, LLMUsage, joined_call_ids
from arp.schemas.common import Citation, DocumentChunk, SourceDocument
from arp.schemas.datapoints import ExtractedField, FieldDefinition, ValueState
from arp.schemas.review import ReasonCode

_SYSTEM = """\
You read one page of a company report as an image. Find the figure the question asks for and copy it \
exactly as printed (digits, separators, sign). Report only what the page shows; if the figure is not \
on this page, say so."""


class PageReading(BaseModel):
    found: bool = Field(description="True only if the page visibly prints the requested figure.")
    figure_text: str | None = Field(default=None, description="The figure exactly as printed on the page.")
    notes: str = ""


def cited_page(
    ef: ExtractedField, passages: dict[str, DocumentChunk], documents_by_id: dict[str, SourceDocument]
) -> tuple[SourceDocument, int] | None:
    """The PDF page of the first citation whose evidence passage is known: 1-indexed."""
    for c in ef.citations:
        chunk = passages.get(c.passage_id or "")
        doc = documents_by_id.get(c.doc_id)
        if chunk and doc and doc.page_breaks and (doc.local_path or "").lower().endswith(".pdf"):
            return doc, chunk.page or bisect.bisect_right(doc.page_breaks, chunk.char_start)
    return None


def chart_candidate_pages(doc: SourceDocument) -> list[int]:
    """Sorted unique 1-indexed chart candidate pages for a local PDF document."""
    if not doc.chart_pages or not (doc.local_path or "").lower().endswith(".pdf"):
        return []
    return sorted({int(p) for p in doc.chart_pages if int(p) >= 1})


def _parse_chart_float(text: str | None) -> float | None:
    if not text:
        return None
    for val in candidates(text):
        if math.isfinite(val):
            return float(val)
    return None


def _merge_usage(acc: LLMUsage | None, usage: LLMUsage | None) -> LLMUsage | None:
    if usage is None:
        return acc
    if acc is None:
        return usage
    return acc.model_copy(update={
        "input_tokens": acc.input_tokens + usage.input_tokens,
        "output_tokens": acc.output_tokens + usage.output_tokens,
        "cache_read_tokens": acc.cache_read_tokens + usage.cache_read_tokens,
        "cache_creation_tokens": acc.cache_creation_tokens + usage.cache_creation_tokens,
        "attempts": acc.attempts + usage.attempts,
        "call_ids": joined_call_ids(acc, usage),
    })


def same_figure(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    xs, ys = candidates(a), candidates(b)
    return any(math.isclose(abs(x), abs(y), rel_tol=1e-9) for x in xs for y in ys)


async def check_on_page(
    company_name: str,
    field: FieldDefinition,
    ef: ExtractedField,
    passages: dict[str, DocumentChunk],
    documents_by_id: dict[str, SourceDocument],
    llm: LLMClient,
    on_reading: Callable[[PageReading], None] | None = None,
) -> tuple[ExtractedField, LLMUsage | None]:
    """Returns `ef` unchanged (and no usage) when there is no PDF page to look at.
    `on_reading` receives the model's reading (the walkthrough trace keeps it)."""
    located = cited_page(ef, passages, documents_by_id)
    if located is None:
        return ef, None
    doc, page = located
    image = await asyncio.to_thread(render_page, doc.local_path, page)
    if image is None:
        return ef, None
    prompt = (
        f"Company: {company_name}\nFigure: {field.name} -- {field.description}\n"
        f"Period: {ef.period_text or 'the latest reported period'}\n"
        f"Read this figure off page {page} of '{doc.title}'."
    )
    reading, usage = await llm.complete_structured(system=_SYSTEM, prompt=prompt, output_model=PageReading, images=[image])
    if on_reading:
        on_reading(reading)
    if reading.found and same_figure(reading.figure_text, ef.raw_value_text):
        note = f"Page {page} image shows {reading.figure_text!r}, matching the value (vision check)."
        reasons = ef.review_reasons if field.high_risk else [r for r in ef.review_reasons if r != ReasonCode.NOT_GROUNDED]
    else:
        seen = repr(reading.figure_text) if reading.found else "no such figure"
        note = f"Page {page} image shows {seen}, not confirming the value (vision check)."
        reasons = ef.review_reasons
    notes = " ".join(filter(None, [ef.verifier_notes, note]))
    return ef.model_copy(update={"review_reasons": reasons, "verifier_notes": notes}), usage


async def read_chart_pages(
    company_name: str,
    field: FieldDefinition,
    ef: ExtractedField,
    doc: SourceDocument,
    pages: list[int],
    llm: LLMClient,
    on_reading: Callable[[PageReading], None] | None = None,
) -> tuple[ExtractedField, LLMUsage | None]:
    """Render candidate chart pages in order and extract a missing numeric figure via vision LLM.

    The resulting value is always flagged `ReasonCode.NOT_GROUNDED` with `grounded=False` so a human
    reviewer confirms any figure read solely off a chart image.
    """
    if not pages or not doc.local_path:
        return ef, None
    total_usage: LLMUsage | None = None
    for page in pages:
        image = await asyncio.to_thread(render_page, doc.local_path, page)
        if image is None:
            continue
        prompt = (
            f"Company: {company_name}\nFigure: {field.name} -- {field.description}\n"
            f"Period: {ef.period_text or 'the latest reported period'}\n"
            f"Read this figure off chart page {page} of '{doc.title}'."
        )
        reading, usage = await llm.complete_structured(
            system=_SYSTEM, prompt=prompt, output_model=PageReading, images=[image]
        )
        total_usage = _merge_usage(total_usage, usage)
        if on_reading:
            on_reading(reading)
        val = _parse_chart_float(reading.figure_text) if reading.found else None
        if val is not None:
            citation = Citation(
                doc_id=doc.doc_id,
                doc_type=doc.doc_type,
                quote=reading.figure_text,
                page=page,
                grounded=False,
            )
            reasons = list(ef.review_reasons)
            if ReasonCode.NOT_GROUNDED not in reasons:
                reasons.append(ReasonCode.NOT_GROUNDED)
            note = f"Read {reading.figure_text!r} from chart page {page} (vision check)."
            notes = " ".join(filter(None, [ef.verifier_notes, note]))
            updated = ef.model_copy(update={
                "value": val,
                "raw_value_text": reading.figure_text,
                "value_state": ValueState.FOUND,
                "citations": [*ef.citations, citation],
                "review_reasons": reasons,
                "verifier_notes": notes,
            })
            return updated, total_usage
    return ef, total_usage
