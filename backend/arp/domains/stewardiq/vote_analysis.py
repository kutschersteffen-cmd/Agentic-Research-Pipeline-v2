"""The model's analysis of one ballot item (spec voting-rules-engine, slice 5): it answers the questions of the item's kind from
the company's stored documents. An answer is kept only with a quote that is in the cited document, else the question is
`not_found`. Nothing here changes a recommendation."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select

from arp.config import Settings
from arp.db.postgres_models import VoteDocumentModel, VoteItemModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_store
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.platform.llm.base import LLMClient
from arp.stewardship import voting_analysis, voting_rules

logger = logging.getLogger(__name__)

NO_MODEL = "The model could not be reached"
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


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def _excerpt(text: str, question: str, limit: int) -> str:
    """The paragraphs of a document that share the most words with the question, in document order, up to `limit` characters."""
    words = {w for w in re.findall(r"[a-z]{4,}", question.casefold())}
    paragraphs = [p for p in re.split(r"\n\s*\n|(?<=\.)\s{2,}", text) if p.strip()]
    ranked = sorted(range(len(paragraphs)), key=lambda i: -len(words & set(re.findall(r"[a-z]{4,}", paragraphs[i].casefold()))))
    chosen, used = [], 0
    for i in ranked:
        if used + len(paragraphs[i]) > limit and chosen:
            break
        chosen.append(i)
        used += len(paragraphs[i])
    return "\n\n".join(paragraphs[i] for i in sorted(chosen))


def checked(answer: Answer, documents: list[dict]) -> dict:
    """The stored form of an answer: `answered` for a yes or no whose quote is in the cited document, else `not_found`."""
    doc = next((d for d in documents if d["document_id"] == answer.document_id), None)
    if answer.value == "not_found" or doc is None or not answer.quote or _norm(answer.quote) not in _norm(doc["text"]):
        return {"status": "not_found", "value": "not_found", "text": "", "document_id": None, "document": None, "quote": None}
    return {
        "status": "answered",
        "value": answer.value,
        "text": answer.text,
        "document_id": doc["document_id"],
        "document": doc["title"],
        "quote": answer.quote.strip(),
    }


async def answer_question(llm: LLMClient, question: str, item: str, documents: list[dict]) -> dict:
    """One question answered from the documents, checked: see `checked`."""
    per_document = EXCERPT_CHARS // max(1, len(documents))
    blocks = [f"[document {d['document_id']}] {d['title']}\n{_excerpt(d['text'], question, per_document)}" for d in documents]
    prompt = f"Ballot item: {item}\n\nQuestion: {question}\n\nDocuments:\n\n" + "\n\n".join(blocks)
    answer, _usage = await llm.complete_structured(system=SYSTEM, prompt=prompt, output_model=Answer)
    return checked(answer, documents)


def _documents(s, meeting) -> list[dict]:
    """The company's stored documents filed on or before the meeting, newest first."""
    q = (
        select(VoteDocumentModel).where(VoteDocumentModel.company_id == meeting.company_id)
        if meeting.company_id
        else select(VoteDocumentModel).where(False)
    )
    docs = [d for d in s.scalars(q.order_by(VoteDocumentModel.filed_at.desc().nulls_last(), VoteDocumentModel.document_id))
            if meeting.meeting_date is None or d.filed_at is None or d.filed_at <= meeting.meeting_date.date()]  # fmt: skip
    return [{"document_id": d.document_id, "title": d.title, "text": d.text} for d in docs[:MAX_DOCUMENTS]]


def require_item(s, item_id: str) -> VoteItemModel:
    item = s.get(VoteItemModel, item_id)
    if item is None:
        raise vote_store.NotFound(f"Unknown item {item_id}")
    return item


def _load(dsn: str, item_id: str) -> tuple[list[dict], str, list[dict], str]:
    """(questions, the item text, documents, the meeting id) of an item; NotFound or VoteRefused 422."""
    with transaction(dsn) as s:
        item = require_item(s, item_id)
        meeting = vote_store._meeting(s, item.meeting_id)
        kind, _ = voting_rules.classify(item.description, list(item.categories or []), item.proponent)
        asked = voting_analysis.questions(kind, vote_store.meeting_context(s, meeting).contested)
        if not asked:
            raise VoteRefused(422, f"No analysis questions for {kind}")
        documents = _documents(s, meeting)
        if not documents:
            raise VoteRefused(422, "No document for this meeting")
        return asked, item.description or "", documents, meeting.meeting_id


def check_request(dsn: str, item_id: str) -> str:
    """The meeting id of the item when it can have an analysis; NotFound, or VoteRefused 422 (no questions, no document)."""
    return _load(dsn, item_id)[3]


async def run_job(dsn: str, settings: Settings, llm: LLMClient, item_id: str) -> None:
    """The analysis of `item_id`: its document ends `done`, or `failed` when no question could be answered."""
    voting_analysis.start(dsn, item_id)
    asked, item, documents, _ = await asyncio.to_thread(_load, dsn, item_id)
    answers, errors = [], 0
    for q in asked:
        try:
            answers.append(
                {"question_id": q["id"], "question": q["question"], **await answer_question(llm, q["question"], item, documents)}
            )
        except Exception as exc:  # noqa: BLE001 - a gateway error or a bad answer ends this question only
            logger.warning("Analysis of %s, question %s failed: %s: %s", item_id, q["id"], type(exc).__name__, exc)
            errors += 1
            answers.append({"question_id": q["id"], "question": q["question"], "status": "error", "value": "not_found", "text": "", "document_id": None, "document": None, "quote": None})  # fmt: skip
    if errors == len(asked):
        voting_analysis.fail(dsn, item_id, NO_MODEL)
    else:
        voting_analysis.finish(dsn, item_id, answers, settings.llm_model)


async def golden(llm: LLMClient, cases: list[dict]) -> list[dict]:
    """Run the golden cases (`id`, `item`, `question`, `document`, `expected`); a case is correct when the answer has the expected value
    and, for a yes or no, a quote that is in the document."""
    out = []
    for case in cases:
        documents = [{"document_id": case["id"], "title": case["id"], "text": case["document"]}]
        got = await answer_question(llm, case["question"], case["item"], documents)
        out.append({"id": case["id"], "expected": case["expected"], "got": got["value"], "correct": got["value"] == case["expected"]})
    return out
