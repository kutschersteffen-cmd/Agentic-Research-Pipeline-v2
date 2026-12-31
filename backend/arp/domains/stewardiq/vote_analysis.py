"""The model's analysis of one ballot item (spec voting-rules-engine, slice 5): it answers the questions of the item's kind from
the company's stored documents. An answer is kept only with a quote that is in the cited document, else the question is
`not_found`. Nothing here changes a recommendation."""

from __future__ import annotations

import asyncio
import logging
import math
import re
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import or_, select

from arp.config import Settings
from arp.db.postgres_models import VoteDocumentModel, VoteGovernanceFactModel, VoteItemModel
from arp.db.session import transaction
from arp.domains.argus.public import question_lines
from arp.domains.stewardiq import vote_store
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.grounding import is_grounded
from arp.platform.llm.base import LLMClient
from arp.schemas.datapoints import DataPointSchema
from arp.stewardship import voting_analysis, voting_rules

logger = logging.getLogger(__name__)

NO_MODEL = "The model could not be reached"
BAD_ANSWERS = "The model's answers could not be read"
MIN_QUOTE_WORDS = 2  # one word ("pay") is no evidence of a sentence
PIECE_CHARS = 800  # a document is read in pieces of about this size
EXCERPT_CHARS = 24_000  # of the documents, per question
MAX_DOCUMENTS = 5
SYSTEM = (
    "You are a proxy voting analyst. Answer one question about a ballot item using only the documents given. "
    "Answer yes, no or not_found; use not_found whenever the documents do not settle it. For yes and no, give the id of the document and "
    "one verbatim quote from it (a sentence or table row, copied exactly) that supports the answer, and a one-sentence explanation. Never guess."
)


class Answer(BaseModel):
    value: Literal["yes", "no", "not_found"]
    text: str = ""
    document_id: str | None = None
    quote: str | None = None


def _stem(word: str) -> str:
    return word[:5]


def _pieces(text: str) -> list[str]:
    """The text cut into pieces of at most PIECE_CHARS: at sentence and line ends, a longer sentence (a filing can be one line) at spaces."""
    sentences = []
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+", text):
        while len(sentence) > PIECE_CHARS:
            cut = sentence.rfind(" ", 0, PIECE_CHARS) + 1 or PIECE_CHARS
            sentences.append(sentence[:cut])
            sentence = sentence[cut:]
        if sentence.strip():
            sentences.append(sentence)
    pieces, current = [], ""
    for sentence in sentences:
        if current and len(current) + 1 + len(sentence) > PIECE_CHARS:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}" if current else sentence
    return [*pieces, current] if current else pieces


def _excerpt(text: str, question: str, limit: int) -> str:
    """The pieces of a document that fit the question best, in document order, up to `limit` characters. A word of four letters
    or more, and a short word inside a hyphenated one ("say-on-pay"), counts the less the more pieces hold it, so "proxy" or
    "statement" do not decide; with no word in common the document starts."""
    pieces = _pieces(text)
    words = {_stem(w) for w in re.findall(r"[a-z]{4,}|(?<=-)[a-z]{3,}|[a-z]{3,}(?=-)", question.casefold())}  # "say-on-pay", not "the"
    held = [{_stem(w) for w in re.findall(r"[a-z]{3,}", p.casefold())} & words for p in pieces]
    weight = {w: math.log(1 + len(pieces) / sum(w in h for h in held)) for w in words if any(w in h for h in held)}
    score = [sum(weight[w] for w in h) for h in held]
    chosen, used = [], 0
    for i in sorted(range(len(pieces)), key=lambda i: (-score[i], i)):
        if used + len(pieces[i]) + 2 > limit:
            if chosen:
                continue  # a smaller piece may still fit
            return pieces[i][:limit]
        chosen.append(i)
        used += len(pieces[i]) + 2
    return "\n\n".join(pieces[i] for i in sorted(chosen))


def checked(answer: Answer, documents: list[dict]) -> dict:
    """The stored form of an answer: `answered` for a yes or no whose quote is in the cited document, else `not_found`."""
    doc = next((d for d in documents if d["document_id"] == answer.document_id), None)
    if answer.value == "not_found" or doc is None or len((answer.quote or "").split()) < MIN_QUOTE_WORDS or not is_grounded(answer.quote, doc["text"]):
        return {"status": "not_found", "value": "not_found", "text": "", "document_id": None, "document": None, "quote": None}
    return {
        "status": "answered",
        "value": answer.value,
        "text": answer.text,
        "document_id": doc["document_id"],
        "document": doc["title"],
        "quote": answer.quote.strip(),
    }


async def answer_question(llm: LLMClient, question: str, item: str, documents: list[dict], meaning: str = "") -> dict:
    """One question answered from the documents, checked: see `checked`. `meaning` is the schema's text of the question, if it has one."""
    per_document = EXCERPT_CHARS // max(1, len(documents))
    blocks = [f"[document {d['document_id']}] {d['title']}\n{_excerpt(d['text'], question, per_document)}" for d in documents]
    what = f"\n\nWhat the question means (from the schema):\n{meaning}" if meaning else ""
    prompt = f"Ballot item: {item}\n\nQuestion: {question}{what}\n\nDocuments:\n\n" + "\n\n".join(blocks)
    answer, _usage = await llm.complete_structured(system=SYSTEM, prompt=prompt, output_model=Answer)
    return checked(answer, documents)


def _documents(s, meeting) -> list[dict]:
    """The documents the meeting's facts were read from and the company's other stored documents, filed on or before the
    meeting: this meeting's proxy statement first, then the newest. A demo meeting has no company id, only its facts."""
    read = select(VoteGovernanceFactModel.document_id).where(
        VoteGovernanceFactModel.meeting_id == meeting.meeting_id, VoteGovernanceFactModel.document_id.is_not(None)
    )
    ways = [VoteDocumentModel.document_id.in_(read), *([VoteDocumentModel.company_id == meeting.company_id] if meeting.company_id else [])]
    day = meeting.meeting_date.date() if meeting.meeting_date else None
    docs = [d for d in s.scalars(select(VoteDocumentModel).where(or_(*ways)).order_by(VoteDocumentModel.filed_at.desc().nulls_last(), VoteDocumentModel.document_id))
            if day is None or d.filed_at is None or d.filed_at <= day]  # fmt: skip
    mine = set(s.scalars(read))
    docs.sort(key=lambda d: not (d.document_id in mine and d.form == "DEF 14A"))  # stable: the newest stay first
    return [{"document_id": d.document_id, "title": d.title, "text": d.text} for d in docs[:MAX_DOCUMENTS]]


def require_item(s, item_id: str) -> VoteItemModel:
    item = s.get(VoteItemModel, item_id)
    if item is None:
        raise vote_store.NotFound(f"Unknown item {item_id}")
    return item


def questions_of(s, item_id: str) -> tuple[str, list[dict]]:
    """The kind of an item and the questions for it; none for a kind nobody wrote questions for."""
    item = require_item(s, item_id)
    kind, _ = voting_rules.classify(item.description, list(item.categories or []), item.proponent)
    return kind, voting_analysis.questions(kind, vote_store.meeting_context(s, vote_store._meeting(s, item.meeting_id)).contested)


def _load(dsn: str, item_id: str) -> tuple[list[dict], str, list[dict], str]:
    """(questions, the item text, documents, the meeting id) of an item; NotFound or VoteRefused 422."""
    with transaction(dsn) as s:
        item = require_item(s, item_id)
        meeting = vote_store._meeting(s, item.meeting_id)
        kind, asked = questions_of(s, item_id)
        if not asked:
            raise VoteRefused(422, f"No analysis questions for {kind}")
        documents = _documents(s, meeting)
        if not documents:
            raise VoteRefused(422, "No document for this meeting")
        return asked, item.description or "", documents, meeting.meeting_id


def check_request(dsn: str, item_id: str) -> str:
    """The meeting id of the item when it can have an analysis; NotFound, or VoteRefused 422 (no questions, no document)."""
    return _load(dsn, item_id)[3]


async def run_job(dsn: str, settings: Settings, llm: LLMClient, item_id: str, schema: DataPointSchema) -> None:
    """The analysis of `item_id`: its document ends `done`, or `failed` when no question could be answered."""
    voting_analysis.start(dsn, item_id)
    asked, item, documents, _ = await asyncio.to_thread(_load, dsn, item_id)
    answers, errors = [], []
    for q in asked:
        try:
            answers.append(
                {"question_id": q["id"], "question": q["question"], **await answer_question(llm, q["question"], item, documents, question_lines(schema, [q["id"]]))}
            )
        except Exception as exc:  # noqa: BLE001 - a gateway error or a bad answer ends this question only
            logger.warning("Analysis of %s, question %s failed: %s: %s", item_id, q["id"], type(exc).__name__, exc)
            errors.append(exc)
            answers.append({"question_id": q["id"], "question": q["question"], "status": "error", "value": "not_found", "text": "", "document_id": None, "document": None, "quote": None})  # fmt: skip
    if len(errors) == len(asked):
        voting_analysis.fail(dsn, item_id, BAD_ANSWERS if all(isinstance(e, ValueError) for e in errors) else NO_MODEL)
    else:
        voting_analysis.finish(dsn, item_id, answers, settings.llm_model)


async def golden(llm: LLMClient, cases: list[dict], schema: DataPointSchema) -> list[dict]:
    """Run the golden cases (`id`, `item`, `question`, `document`, `expected`); a case is correct when the answer has the expected value
    and, for a yes or no, a quote that is in the document. A case with a `question_id` is asked with that field's text from the schema."""
    out = []
    for case in cases:
        documents = [{"document_id": case["id"], "title": case["id"], "text": case["document"]}]
        meaning = question_lines(schema, [case["question_id"]]) if "question_id" in case else ""
        got = await answer_question(llm, case["question"], case["item"], documents, meaning)
        out.append({"id": case["id"], "expected": case["expected"], "got": got["value"], "correct": got["value"] == case["expected"]})
    return out
