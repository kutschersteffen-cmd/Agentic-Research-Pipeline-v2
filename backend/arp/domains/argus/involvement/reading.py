"""The three model calls. The model quotes and sorts text; an answer whose quote is not in the text does not count."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.argus.involvement.model import Answer, Block, Fit, Passage, Sort
from arp.domains.argus.involvement.rules import Activity
from arp.extraction.extractor_agent import format_evidence
from arp.grounding import is_grounded
from arp.platform.llm.base import LLMClient
from arp.schemas.common import DocumentChunk

_FIT_TOKENS = 32768  # up to some fifteen blocks times twenty-two activities


def grounded(quote: str | None, text: str) -> bool:
    """Only a full match: a near one could have lost a `not`."""
    return bool(quote) and is_grounded(quote, text, 1.0)


# "Not material" says that a report leaves a topic out, or that the company does little of it: never a denial
_NOT_MATERIAL = re.compile(
    r"\b(not|non)[\s-]+(\w+\s+)?(material|significant)\b|\bno\s+(material|significant)\b|\b(immaterial|insignificant|negligible)\b"
    r"|\b(nicht|keine?\w?)\s+(\w+\s+)?wesentlich|\b(unwesentlich|unerheblich|geringfügig|vernachlässigbar)", re.I)


# --- segments -------------------------------------------------------------------------------------------------------


class SegmentText(BaseModel):
    number: int
    quote: str = Field(description="Verbatim passage that says what the segment does and sells.")


class OtherAmount(BaseModel):
    segment_number: int | None = None
    value: float | None = None
    unit: str | None = None
    quote: str = Field(description="Verbatim passage with the label or the explanation of the amount.")


class SegmentsDraft(BaseModel):
    segments: list[SegmentText] = []
    others: list[OtherAmount] = []


_SEGMENTS = """\
You read the segment and revenue notes of a company's annual report.
Rules:
- segments: for each numbered segment, the passage that says what it does and what it sells, as completely as the report
  states it in one place. Give one entry for every numbered segment some passage describes, a region too, and prefer the
  passage that names its products. Leave a segment out when the report only names it.
- others: each amount of revenue INSIDE one of these segments that the report labels "other" (or "miscellaneous", "Sonstige")
  or explains with open wording such as "among other things". Give the number of its segment, the amount as printed, its unit
  (ISO currency code and scale word, e.g. "EUR million"; never convert) and the passage. Leave out the group's
  consolidation and reconciliation amounts.
- Every `quote` is an EXACT, VERBATIM substring of the evidence. Never write a description yourself."""


async def read_segments(company: str, segments: list[str], chunks: list[DocumentChunk], llm: LLMClient) -> SegmentsDraft:
    numbered = "\n".join(f"{n}. {name}" for n, name in enumerate(segments, 1))
    prompt = f"Company: {company}\nSegments:\n{numbered}\n\nEvidence:\n{format_evidence(chunks)}"
    draft, _ = await llm.complete_structured(system=_SEGMENTS, prompt=prompt, output_model=SegmentsDraft)
    return draft


# Words that can stand around a segment's name without saying anything about what it does
_EMPTY_WORDS = {
    "a", "an", "the", "our", "its", "of", "in", "and", "or", "for", "to", "is", "are", "as", "segment", "segments", "business", "unit", "units",
    "division", "area", "areas", "group", "company", "reportable", "reported", "operating",
    "der", "die", "das", "des", "dem", "den", "und", "oder", "ist", "sind", "segmente", "geschäftsbereich", "geschäftsfeld", "bereich", "konzern",
}


def describes(quote: str, segments: list[str]) -> bool:
    """Whether the quote says more than the names of the segments."""
    def words(text: str) -> set[str]:
        return set(re.findall(r"[^\W\d_]+", text.lower()))

    return bool(words(quote) - _EMPTY_WORDS - words(" ".join(segments)))


# --- fit ------------------------------------------------------------------------------------------------------------


class FitLine(BaseModel):
    block: str
    activity: str
    answer: Literal["stated", "denied", "possible", "unlikely"]
    quote: str | None = None


class FitDraft(BaseModel):
    fits: list[FitLine] = []


_FIT = """\
You judge whether a business activity can be part of what a text about a company describes. Answer for EVERY pair of a block and
an activity, by their ids, with one of:
- stated: the text names the activity as something the company sells. `quote` is required.
- denied: the text names the activity and says the company does not do it, the whole of it as defined; a denial of one part, such as
  one fuel of several, is not enough. `quote` is required.
- possible: the activity is not named, but it is related to the named products, or the wording leaves room for it.
- unlikely: the activity is not named and is unrelated to every named product.
Rules:
- Use only the text of the block and the definition of the activity, not what you know about the company.
- Own use and minority stakes are not sales. Silence is never a denial.
- Making a product and trading products somebody else made are separate activities: judge each by its own definition.
- `quote` is an EXACT, VERBATIM substring of the block's text."""

_STRENGTH: tuple[Answer, ...] = ("stated", "denied", "possible", "unlikely")


def _checked(line: FitLine | None, block: Block, activity: str) -> Fit:
    if line is None:  # the model left the pair out
        return Fit(block=block.id, activity=activity, answer="possible")
    if line.answer in ("stated", "denied"):
        if grounded(line.quote, block.text or "") and not (line.answer == "denied" and _NOT_MATERIAL.search(line.quote or "")):
            return Fit(block=block.id, activity=activity, answer=line.answer, quote=line.quote)
        return Fit(block=block.id, activity=activity, answer="possible")
    return Fit(block=block.id, activity=activity, answer=line.answer)


def check_fits(draft: FitDraft, blocks: list[Block], activities: list[Activity]) -> list[Fit]:
    """One fit per block and activity. Of two answers for one pair the one that says most counts."""
    lines: dict[tuple[str, str], FitLine] = {}
    for line in sorted(draft.fits, key=lambda x: _STRENGTH.index(x.answer), reverse=True):
        lines[line.block, line.activity] = line
    return [_checked(lines.get((b.id, a.id)), b, a.id) if b.text else Fit(block=b.id, activity=a.id, answer="unclear")
            for b in blocks for a in activities]


async def _ask_fits(company: str, blocks: list[Block], activities: list[Activity], llm: LLMClient, only: str = "") -> list[FitLine]:
    listed = "\n".join(f"- {a.id} ({a.name}): {a.definition}" for a in activities)
    texts = "\n\n".join(f"[block={b.id}{f' | segment={b.segment}' if b.segment else ''}]\n{b.text}" for b in blocks)
    draft, _ = await llm.complete_structured(
        system=_FIT, prompt=f"Company: {company}\n\nActivities:\n{listed}\n\nBlocks:\n{texts}{only}", output_model=FitDraft, max_tokens=_FIT_TOKENS)
    return draft.fits


async def read_fits(company: str, blocks: list[Block], activities: list[Activity], llm: LLMClient) -> list[Fit]:
    """Pairs the model leaves out are asked once more; `check_fits` makes those still missing `possible`."""
    pairs = {(b.id, a.id) for b in blocks if b.text for a in activities}
    if not pairs:
        return check_fits(FitDraft(), blocks, activities)
    lines = await _ask_fits(company, [b for b in blocks if b.text], activities, llm)
    if missing := pairs - {(x.block, x.activity) for x in lines}:
        left_out = {b.id: [a.id for a in activities if (b.id, a.id) in missing] for b in blocks}
        only = "\n\nAnswer only for these pairs, every one of them:\n" + "\n".join(f"- {b}: {', '.join(ids)}" for b, ids in left_out.items() if ids)
        again = await _ask_fits(company, [b for b in blocks if left_out[b.id]], [a for a in activities if a.id in {i for _, i in missing}], llm, only)
        lines += [x for x in again if (x.block, x.activity) in missing]
    return check_fits(FitDraft(fits=lines), blocks, activities)


# --- passages -------------------------------------------------------------------------------------------------------


class SortLine(BaseModel):
    number: int
    sort: Sort
    quote: str


class SortDraft(BaseModel):
    passages: list[SortLine] = []


_SORT = """\
You sort passages from a company's documents by what they say about ONE business activity. For every numbered passage give one of:
- sells: the company or a company it controls earns revenue from third parties with the activity.
- own_use: the company uses the product or does the activity only for itself.
- denied: the passage says the company does not do the activity, the whole of it as defined. A denial of only a part, such as one fuel
  or one product of several, is a mention.
- mention: anything else, such as a market report, a law, a supplier, a customer, a minority stake or another meaning of the word.
  A passage that has nothing to do with the activity is a mention too.
Rules:
- Making a product and trading products somebody else made are separate activities. A passage about the other one is a mention.
  When a passage gives no sign of who made the product, leave it out; a shop or a supplier that sells many makers' goods trades them.
- "Not material" is never a denial. In a table of disclosure requirements it says that the report leaves a topic out: a mention.
  Of the activity's revenue it says that there may be some: leave the passage out.
- Judge only what the passage says. Leave a passage out only when it may be about the company doing the activity and does not let you decide.
- `quote` is the EXACT, VERBATIM substring of the passage that shows it."""


_DISCLOSURE = re.compile(r"\bESRS\b|\bSBM-\d|\bdisclosure requirement|\binvolvement in activities\b|\bAngabepflicht", re.I)


def _checked_sort(line: SortLine | None, p: Passage) -> Passage:
    """The passage with its sort. A "not material" the model took for a denial says nothing in a row of the table of disclosure
    requirements; elsewhere the company may well do the activity on a small scale, so a person has to look."""
    if line is None or not grounded(line.quote, p.text):
        return p
    sort: Sort | None = line.sort
    if sort == "denied":
        rows = [row for row in p.text.splitlines() if "|" in row and grounded(line.quote, row)]
        if any(_NOT_MATERIAL.search(text) for text in (line.quote, *rows)):
            sort = "mention" if any(map(_DISCLOSURE.search, rows)) else None
    return p.model_copy(update={"sort": sort, "quote": line.quote})


async def sort_passages(company: str, activity: Activity, passages: list[Passage], llm: LLMClient) -> list[Passage]:
    """The passages with their sort. One the model left out, or whose quote is not in it, stays without."""
    texts = "\n\n".join(f"[passage {n}]\n{p.text}" for n, p in enumerate(passages, 1))
    prompt = f"Company: {company}\nActivity: {activity.name}. {activity.definition}\n\nPassages:\n{texts}"
    draft, _ = await llm.complete_structured(system=_SORT, prompt=prompt, output_model=SortDraft)
    lines = {line.number: line for line in draft.passages}
    return [_checked_sort(lines.get(n), p) for n, p in enumerate(passages, 1)]
