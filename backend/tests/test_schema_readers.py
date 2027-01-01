"""schema-per-extraction slice 3: the readers take their meaning and their rules from the schema (company reading and link type here)."""

import asyncio

from arp.config import Settings
from arp.platform.llm.base import LLMUsage
from arp.research.company_links import LINK_TYPES, CompanyLinksDraft, Link
from arp.research.company_reading import CompanyReadingCheck, CompanyReadingDraft, StoredReading, read_passages, reading_level
from arp.research.reading_schemas import build_company_link_schema, build_company_reading_schema
from arp.schemas.common import DocType, DocumentChunk, SourceDocument
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition

THEME = ThemeDefinition(name="Hydrogen", description="Water splitting.", activities=[ActivityDefinition(
    name="Electrolysers", in_scope_description="Makes electrolysers.", out_of_scope_description="Sells gas.")])
REPORT = SourceDocument(doc_id="d1", company_id="x", doc_type=DocType.ANNUAL_REPORT, title="d1", full_text="Electrolyser sales were 71 million.")
PASSAGE = DocumentChunk(chunk_id="c1", doc_id="d1", company_id="x", doc_type=DocType.ANNUAL_REPORT, text="Electrolyser sales were 71 million.",
                        char_start=0, char_end=36)


class Scripted:
    """A stand-in model that answers each call from a list and keeps the texts it was sent."""

    def __init__(self, answers: dict[str, list]):
        self.answers, self.sent = answers, []

    async def complete_structured(self, *, system, prompt, output_model, max_tokens=None, **_):
        self.sent.append((output_model.__name__, system, prompt))
        queue = self.answers[output_model.__name__]
        return output_model.model_validate(queue.pop(0) if len(queue) > 1 else queue[0]), LLMUsage()


def _read(schema, llm):
    settings = Settings(anthropic_api_key="unused")
    return asyncio.run(read_passages(THEME, "X", REPORT, [PASSAGE], schema=schema, llm=llm, verifier_llm=llm, settings=settings))


def _llm(high: float, again_high: float | None = None):
    drafts = [{"share_low_pct": 10, "share_high_pct": high}] + ([{"share_low_pct": 10, "share_high_pct": again_high}] if again_high is not None else [])
    return Scripted({"CompanyReadingDraft": drafts, "CompanyReadingCheck": [{"share_low_pct": 10, "share_high_pct": 20}]})


def test_a_share_over_the_limit_asks_the_draft_again_and_the_check_reads_the_last_draft():  # AC-48
    llm = _llm(120, again_high=25)
    stored, usages = _read(build_company_reading_schema(), llm)
    assert [name for name, *_ in llm.sent] == ["CompanyReadingDraft", "CompanyReadingDraft", "CompanyReadingCheck"] and len(usages) == 3
    assert "between 0 and 100" in llm.sent[1][2] and stored.draft.share_high_pct == 25
    assert "25" in llm.sent[2][2] and "120" not in llm.sent[2][2]
    assert stored.findings == []


def test_a_draft_that_stays_broken_is_kept_with_its_finding():  # AC-48
    stored, _ = _read(build_company_reading_schema(), _llm(120, again_high=130))
    assert [(f.field_id, f.rule, f.level) for f in stored.findings] == [("cr_share_high_pct", "range", 1)]
    settings = Settings(anthropic_api_key="unused")
    stored.draft.share_low_pct, stored.check.share_low_pct, stored.check.share_high_pct = 60, 60, 70  # all shares pure-play, but the 130 was cut to 100
    assert reading_level(stored, settings) == "Unclear"
    stored.findings = []
    assert reading_level(stored, settings) == "High"


def test_a_changed_limit_in_the_schema_changes_the_reading():  # AC-49
    schema = build_company_reading_schema()
    for f in schema.fields:
        if f.field_id == "cr_share_high_pct":
            f.check_config.max_value = 200.0
    llm = _llm(120)
    stored, usages = _read(schema, llm)
    assert len(usages) == 2 and stored.findings == []


def test_the_text_of_the_schema_is_in_the_prompt_of_each_reader():  # AC-47
    for marker in ("ZZ-TEST-TEXT", "YY-TEST-TEXT"):
        schema = build_company_reading_schema()
        first = next(f for f in schema.fields if f.field_id == "cr_share_low_pct")
        first.does_not_count = marker
        llm = _llm(20)
        _read(schema, llm)
        assert marker in llm.sent[0][1] and ("YY-TEST-TEXT" if marker == "ZZ-TEST-TEXT" else "ZZ-TEST-TEXT") not in llm.sent[0][1]

    from arp.research.company_links import _system

    link = build_company_link_schema()
    link.fields[0].does_not_count = "ZZ-TEST-TEXT"
    assert "ZZ-TEST-TEXT" in _system(THEME, link)


def test_the_link_choices_of_the_schema_are_those_of_the_reader():  # AC-24, AC-50
    field = build_company_link_schema().fields[0]
    assert tuple(field.allowed_values or ()) == LINK_TYPES
    assert list(CompanyLinksDraft.model_json_schema()["$defs"]["Link"]["properties"]["type"]["enum"]) == list(LINK_TYPES)


def test_a_stored_reading_without_findings_still_loads():  # AC-51
    stored = StoredReading.model_validate({
        "document": {"doc_id": "d1", "title": "d1"}, "draft": CompanyReadingDraft().model_dump(), "check": CompanyReadingCheck().model_dump()})
    assert stored.findings == []


def test_every_pair_of_a_link_stays_valid():
    assert Link(type="makes", activity_id="a0", evidence={"quote": "q", "passage_id": "p"}).type == "makes"


# --- involvement ------------------------------------------------------------------------------------------------------


def _segments(first: float, again: float | None = None):
    from arp.domains.argus.involvement import reading
    from arp.domains.argus.involvement.schema import build_involvement_schema

    answers = [{"others": [{"segment_number": 1, "value": first, "unit": "EUR million", "quote": "Other revenue"}]}]
    if again is not None:
        answers.append({"others": [{"segment_number": 1, "value": again, "unit": "EUR million", "quote": "Other revenue"}]})
    llm = Scripted({"SegmentsDraft": answers})
    draft, findings = asyncio.run(reading.read_segments("X", ["A"], [PASSAGE], llm, build_involvement_schema()))
    return llm, draft, findings


def test_a_negative_other_amount_is_asked_again_and_a_broken_one_is_left_out():  # AC-56
    llm, draft, findings = _segments(-5, again=-6)
    assert len(llm.sent) == 2 and "other-1" in llm.sent[1][2]
    assert draft.others[0].value is None and draft.others[0].quote == "Other revenue"  # the block keeps its text, the amount is gone
    assert [(f.row, f.field_id, f.level) for f in findings] == [("other-1", "inv_other_amount", 1)]


def test_an_amount_that_keeps_the_rules_is_read_once():
    llm, draft, findings = _segments(5)
    assert len(llm.sent) == 1 and draft.others[0].value == 5 and findings == []


def test_a_computed_share_over_the_limit_is_a_finding_and_nothing_else():  # AC-57
    from arp.domains.argus.involvement.collect import share_findings
    from arp.domains.argus.involvement.model import Item
    from arp.domains.argus.involvement.rules import standard_rules
    from arp.domains.argus.involvement.schema import build_involvement_schema

    activities = standard_rules().activities
    item = Item(activity="tobacco", effect="for", kind="fit", share_low_pct=120.0, share_high_pct=50.0)
    findings = share_findings(build_involvement_schema(), [item], activities)
    assert [(f.field_id, f.level) for f in findings] == [("inv_tobacco_share_pct", 1)] and item.share_low_pct == 120.0


def test_the_fit_and_sort_prompts_carry_the_text_of_the_schema():  # AC-47
    from arp.domains.argus.involvement import reading
    from arp.domains.argus.involvement.model import Block, SearchPassage, TextSource
    from arp.domains.argus.involvement.rules import standard_rules
    from arp.domains.argus.involvement.schema import build_involvement_schema

    schema = build_involvement_schema()
    sort = next(f for f in schema.fields if f.field_id == "inv_passage_sort")
    sort.does_not_count = "ZZ-TEST-TEXT"
    schema.description = "YY-TEST-TEXT"
    activity = standard_rules().activities[0]
    block = Block(id="b", kind="segment", text="We sell it.", source=TextSource(), nace=[])
    llm = Scripted({"FitDraft": [{"fits": []}], "SortDraft": [{"passages": []}]})
    asyncio.run(reading.read_fits("X", [block], [activity], llm, schema))
    asyncio.run(reading.sort_passages("X", activity, [SearchPassage(chunk_id="1", text="T", source=TextSource())], llm, schema))
    fit_call, sort_call = next(c for c in llm.sent if c[0] == "FitDraft"), next(c for c in llm.sent if c[0] == "SortDraft")
    assert "YY-TEST-TEXT" in fit_call[1] and "ZZ-TEST-TEXT" in sort_call[1]


def test_stored_evidence_without_findings_still_loads():  # AC-51
    from arp.domains.argus.involvement.model import Evidence

    evidence = Evidence.model_validate({
        "company_id": "c", "year": 2025, "collected_at": "", "group_revenue": None, "consolidation": None, "blocks": [], "fits": [],
        "searches": [], "items": [], "activity_hashes": {}})
    assert evidence.findings == []
