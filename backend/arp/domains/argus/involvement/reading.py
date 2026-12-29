"""The three model calls. The model quotes and sorts text; an answer whose quote is not in the text does not count."""

from __future__ import annotations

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
  states it in one place. Leave a segment out when the report does not describe it.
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
- denied: the text names the activity and says the company does not do it. `quote` is required.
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
        if grounded(line.quote, block.text or ""):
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


async def read_fits(company: str, blocks: list[Block], activities: list[Activity], llm: LLMClient) -> list[Fit]:
    with_text = [b for b in blocks if b.text]
    if not with_text:
        return check_fits(FitDraft(), blocks, activities)
    listed = "\n".join(f"- {a.id} ({a.name}): {a.definition}" for a in activities)
    texts = "\n\n".join(f"[block={b.id}{f' | segment={b.segment}' if b.segment else ''}]\n{b.text}" for b in with_text)
    draft, _ = await llm.complete_structured(
        system=_FIT, prompt=f"Company: {company}\n\nActivities:\n{listed}\n\nBlocks:\n{texts}", output_model=FitDraft, max_tokens=_FIT_TOKENS)
    return check_fits(draft, blocks, activities)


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
- denied: the passage says the company does not do the activity.
- mention: anything else, such as a market report, a law, a supplier, a customer, a minority stake or another meaning of the word.
Rules:
- Making a product and trading products somebody else made are separate activities. A passage about the other one is a mention.
  When a passage gives no sign of who made the product, leave it out; a shop or a supplier that sells many makers' goods trades them.
- Judge only what the passage says. Leave a passage out when it does not let you decide.
- `quote` is the EXACT, VERBATIM substring of the passage that shows it."""


async def sort_passages(company: str, activity: Activity, passages: list[Passage], llm: LLMClient) -> list[Passage]:
    """The passages with their sort. One the model left out, or whose quote is not in it, stays without."""
    texts = "\n\n".join(f"[passage {n}]\n{p.text}" for n, p in enumerate(passages, 1))
    prompt = f"Company: {company}\nActivity: {activity.name}. {activity.definition}\n\nPassages:\n{texts}"
    draft, _ = await llm.complete_structured(system=_SORT, prompt=prompt, output_model=SortDraft)
    lines = {line.number: line for line in draft.passages}
    out = []
    for n, p in enumerate(passages, 1):
        line = lines.get(n)
        out.append(p.model_copy(update={"sort": line.sort, "quote": line.quote}) if line and grounded(line.quote, p.text) else p)
    return out
