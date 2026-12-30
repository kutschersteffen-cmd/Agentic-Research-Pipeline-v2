"""The house's own list of words to avoid in its reports (spec `uk-stewardship-report`, slice 3)."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from arp.db.json_document_repo import JsonDocumentRepo

NAMESPACE, KEY = "uk_code_words", "words"
Word = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class ReportWords(BaseModel):
    words: Annotated[list[Word], Field(max_length=200)] = []


def report_words(dsn: str) -> ReportWords:
    return ReportWords.model_validate(JsonDocumentRepo(dsn, NAMESPACE).get(KEY) or {})


def set_report_words(dsn: str, new: ReportWords) -> ReportWords:
    """In the order given, each word once."""
    once = ReportWords(words=list({w.casefold(): w for w in reversed(new.words)}.values())[::-1])
    JsonDocumentRepo(dsn, NAMESPACE).put(KEY, once.model_dump())
    return once
