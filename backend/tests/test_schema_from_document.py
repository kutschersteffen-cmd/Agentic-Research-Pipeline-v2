"""Drafting a schema from a document, the pure parts (spec schema-from-document, slice 1: AC-10..21)."""

from __future__ import annotations

import asyncio

import pytest

from arp.db.fields import FieldVersionError, SchemaRegistry
from arp.extraction.schema_from_document import (
    ProposedField,
    Window,
    WindowFields,
    cap,
    draft_fields,
    merge,
    prompt,
    verify,
    windows,
)
from arp.platform.llm.base import LLMUsage
from arp.schemas.datapoints import DataPointSchema, FieldDefinition, FieldStatus, SourceRef


def pages_text(sizes: list[int]) -> tuple[str, list[int]]:
    """A PDF's text as the parser joins it ("\\n\\n" between pages) and each page's start offset."""
    parts = [chr(ord("a") + i % 26) * n for i, n in enumerate(sizes)]
    offsets, cursor = [], 0
    for part in parts:
        offsets.append(cursor)
        cursor += len(part) + 2
    return "\n\n".join(parts), offsets


def pages_of(ws: list[Window], offsets: list[int]) -> list[tuple[int, int]]:
    """First and last page of each window."""
    import bisect

    return [(bisect.bisect_right(offsets, w.start), bisect.bisect_right(offsets, w.start + len(w.text) - 1)) for w in ws]


def test_pdf_windows_share_one_page_and_stay_within_the_limit():  # AC-10
    text, offsets = pages_text([8_000] * 10)
    assert pages_of(windows(text, offsets, "pdf"), offsets) == [(1, 3), (3, 5), (5, 7), (7, 9), (9, 10)]


def test_one_window_for_a_short_document():
    text, offsets = pages_text([100, 100])
    (only,) = windows(text, offsets, "pdf")
    assert only.start == 0 and only.text == text


def test_a_page_over_the_limit_is_cut_at_paragraph_breaks_with_one_shared_paragraph():  # AC-11
    paragraphs = [chr(ord("a") + i) * 4_000 for i in range(9)]
    ws = windows("\n\n".join(paragraphs), [0], "pdf")
    assert [w.text.split("\n\n") for w in ws] == [paragraphs[:6], paragraphs[5:]]
    assert all(len(w.text.replace("\n\n", "")) <= 24_000 for w in ws)


def test_a_paragraph_over_the_limit_is_cut_at_the_limit():  # AC-11b
    text = "x" * 30_000
    assert [len(w.text) for w in windows(text, [0], "pdf")] == [24_000, 6_000]


def test_docx_and_html_are_cut_at_paragraph_breaks():
    paragraphs = [chr(ord("a") + i) * 4_000 for i in range(9)]
    ws = windows("\n\n".join(paragraphs), [], "text")
    assert [w.text.split("\n\n") for w in ws] == [paragraphs[:6], paragraphs[5:]]


def test_shared_page_is_left_out_when_it_would_overflow_the_next_window():
    text, offsets = pages_text([20_000, 20_000, 20_000])  # 5,000 tokens each: one per window, no room to share
    assert pages_of(windows(text, offsets, "pdf"), offsets) == [(1, 1), (2, 2), (3, 3)]


def field(quote: str, name: str = "F") -> ProposedField:
    return ProposedField(name=name, description="d", data_type="boolean", extraction_instructions="i", quote=quote)


def test_verify_finds_the_quote_ignoring_whitespace_and_case_and_names_its_page():  # AC-12
    text, offsets = pages_text([50, 50, 50, 50])
    page5 = "The undertaking shall disclose its  transition plan."
    text = text.replace("c" * 50, page5.ljust(50, "c"), 1)
    window = Window(start=offsets[2], text=text[offsets[2] :])
    assert verify(field("the undertaking shall disclose its transition plan"), window, offsets) == {
        "page": 3, "quote": "the undertaking shall disclose its transition plan"}


def test_verify_without_page_offsets_gives_no_page():  # AC-12b
    window = Window(start=0, text="Intro.\n\nThe undertaking shall disclose its plan.")
    assert verify(field("shall disclose its plan"), window, []) == {"page": None, "quote": "shall disclose its plan"}


def test_verify_drops_a_quote_that_is_not_in_the_window():  # AC-13
    assert verify(field("shall publish its transition plan"), Window(0, "The undertaking shall disclose."), []) is None


def test_verify_drops_a_quote_over_300_characters():  # AC-13b
    quote = "word " * 61
    assert len(quote) > 300 and verify(field(quote), Window(0, quote * 2), []) is None


def source(page: int) -> list[SourceRef]:
    return [SourceRef(document_id="srcdoc_1", title="t", page=page, quote=f"q{page}")]


def defined(name: str, page: int) -> FieldDefinition:
    return FieldDefinition(name=name, description="d", data_type="boolean", extraction_instructions="i", source_refs=source(page))


def test_merge_joins_fields_with_the_same_key_and_keeps_the_first_attributes():  # AC-14
    fields, merged = merge([defined("Scope 1 emissions", 1), defined("scope-1 emissions", 2), defined("Scope 2 emissions", 3)])
    assert [f.name for f in fields] == ["Scope 1 emissions", "Scope 2 emissions"] and merged == 1
    assert [s.page for s in fields[0].source_refs] == [1, 2]


def test_merge_keeps_at_most_five_sources():  # AC-15
    fields, merged = merge([defined("Same", n) for n in range(7)])
    assert len(fields) == 1 and len(fields[0].source_refs) == 5 and merged == 6


def test_cap_keeps_the_first_300():  # AC-16
    fields = [defined(f"F{i}", 1) for i in range(320)]
    kept, cut = cap(fields)
    assert kept == fields[:300] and cut == 20


def test_prompt_carries_the_kind_sentence_and_the_focus():  # AC-21
    w = Window(0, "text")
    with_focus = prompt("criteria", "Activity 4.1 only", w)
    assert "Propose one field per technical screening criterion or threshold a company report can show it meets." in with_focus
    assert "Only cover: Activity 4.1 only" in with_focus
    plain = prompt("disclosures", None, w)
    assert "Propose one field per disclosure requirement a company report can answer." in plain and "Only cover:" not in plain


class Model:
    """A model that answers each window with the fields of `answers[i]` (i = order of the call), optionally held."""

    def __init__(self, answers, hold=False):
        self.answers, self.hold, self.started, self.in_flight, self.peak = answers, hold, 0, 0, 0
        self.gates: list[asyncio.Event] = []

    async def complete_structured(self, *, system, prompt, output_model, **_):
        i, self.started = self.started, self.started + 1
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        if self.hold:
            gate = asyncio.Event()
            self.gates.append(gate)
            await gate.wait()
        self.in_flight -= 1
        return WindowFields(fields=self.answers(i)), LLMUsage()


def three_windows() -> tuple[str, list[int]]:
    return pages_text([8_000, 8_000, 8_000, 8_000, 8_000, 8_000, 8_000])  # 14,000 tokens: windows 1-3, 3-5, 5-7


def test_unverifiable_fields_are_dropped_and_counted():  # AC-17
    text, offsets = three_windows()
    parts = ["The entity shall report. " + chr(ord("a") + i) * 7_900 for i in range(7)]
    text, offsets = "\n\n".join(parts), [sum(len(p) + 2 for p in parts[:i]) for i in range(7)]
    model = Model(lambda i: [field("The entity shall report.", f"Kept {i}"), field("not in the window", f"Dropped {i}")])
    fields, report = asyncio.run(draft_fields(text, offsets, "pdf", kind="disclosures", focus=None, document_id="srcdoc_1", title="t", llm=model))
    assert report["windows"] == 3 and report["proposed"] == 6 and report["dropped_unverified"] == 3
    assert all(s.quote in text for f in fields for s in f.source_refs)


def test_at_most_four_model_calls_run_at_once():  # AC-18a
    text, offsets = pages_text([20_000] * 6)  # six windows
    model = Model(lambda i: [], hold=True)

    async def go():
        task = asyncio.ensure_future(draft_fields(text, offsets, "pdf", kind="criteria", focus=None, document_id="d", title="t", llm=model))
        await asyncio.sleep(0.05)
        in_flight = model.in_flight
        for _ in range(6):
            while len(model.gates) < model.started:
                await asyncio.sleep(0)
            for g in model.gates:
                g.set()
            await asyncio.sleep(0.01)
        await task
        return in_flight

    assert asyncio.run(go()) == 4 and model.peak == 4


def test_progress_counts_the_windows_that_answered():  # AC-18
    text, offsets = three_windows()
    model, seen = Model(lambda i: [], hold=True), []

    async def go():
        task = asyncio.ensure_future(draft_fields(
            text, offsets, "pdf", kind="criteria", focus=None, document_id="d", title="t", llm=model,
            on_windows=lambda n: seen.append(("total", n)), on_window_done=lambda k: seen.append(("done", k))))
        await asyncio.sleep(0.02)
        for gate in model.gates:
            gate.set()
            await asyncio.sleep(0.01)
        await task

    asyncio.run(go())
    assert seen == [("total", 3), ("done", 1), ("done", 2), ("done", 3)]


def test_a_failing_model_call_ends_the_draft_with_its_error():
    text, offsets = three_windows()

    class Broken:
        async def complete_structured(self, **_):
            raise RuntimeError("Model unavailable.")

    with pytest.raises(RuntimeError, match="Model unavailable."):
        asyncio.run(draft_fields(text, offsets, "pdf", kind="criteria", focus=None, document_id="d", title="t", llm=Broken()))


def test_a_field_without_sources_stores_no_source_refs_key():  # AC-19
    plain = defined("F", 1).model_copy(update={"source_refs": []})
    assert "source_refs" not in plain.model_dump(mode="json")
    assert defined("F", 1).model_dump(mode="json")["source_refs"][0]["page"] == 1


def test_changing_the_sources_of_a_released_field_needs_a_higher_field_version(pg):  # AC-20
    f = defined("F", 1).model_copy(update={"status": FieldStatus.RELEASED})
    registry = SchemaRegistry(pg)
    registry.save(DataPointSchema(schema_id="sch_ac_20", name="n", fields=[f]))
    changed = f.model_copy(update={"source_refs": [source(1)[0].model_copy(update={"quote": "other"})]})
    with pytest.raises(FieldVersionError, match=rf"Field {f.field_id} \(F\) is released at v1; changing it needs version > 1\."):
        registry.save(DataPointSchema(schema_id="sch_ac_20", name="n", fields=[changed]))


def test_merge_does_not_store_the_same_source_twice():
    fields, merged = merge([defined("Same", 1), defined("Same", 1), defined("Same", 2)])
    assert [s.page for s in fields[0].source_refs] == [1, 2] and merged == 2


def test_a_quote_repeated_in_a_window_is_placed_at_its_next_occurrence_for_each_field():
    text, offsets = pages_text([10, 10])
    text = text.replace("a" * 10, "Shall report", 1).replace("b" * 10, "Shall report", 1)
    window = Window(0, text)
    pages = [verify(field("shall report"), window, offsets, nth)["page"] for nth in (0, 1, 2)]
    assert pages == [1, 2, 2]  # a third ask finds no more and keeps the last
