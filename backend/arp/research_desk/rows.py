"""One Research Desk answer per company: what a turn reads for each company, and how the companies' checked answers
become the turn's one stored answer with a row per company. No database and no model here."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from arp.research_desk.check import DeskAnswer, check_answer
from arp.schemas.common import SourceDocument

RowStatus = Literal["reading", "answered", "not_found", "no_report", "unreadable", "failed"]


@dataclass
class CompanyRow:
    """A company of the turn's scope, or an uploaded report: its documents, its sources and its answer."""

    company_id: str | None
    company_name: str | None
    upload_id: int | None = None
    docs: dict[str, SourceDocument] = field(default_factory=dict)
    saved: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    offsets: dict[int, tuple[list[int], int]] = field(default_factory=dict)  # source n -> its document's page breaks, the text's offset
    status: RowStatus = "reading"
    error: str | None = None
    checked: dict | None = None  # `check_answer`'s result

    @property
    def name(self) -> str:
        """The company, or the file name of an uploaded report whose company is not known."""
        return self.company_name or next(iter(self.docs.values())).title

    def take(self, answer: DeskAnswer) -> None:
        """Checks the model's answer against this company's own sources only."""
        self.checked = check_answer(answer, {s["n"]: (s["text"], *self.offsets.get(s["n"], ([], 0))) for s in self.sources})
        for sentence in self.checked["sentences"]:
            sentence["text"] = _without_ids(sentence["text"], [c["id"] for c in self.checked["calculations"]])
        self.status = "answered" if answer.found and self.checked["sentences"] else "not_found"

    def as_dict(self) -> dict:
        """The row as the page shows it, while the turn runs and after: the first sentence and where it stands."""
        sentences = self.checked["sentences"] if self.checked else []
        cited = next((c for s in sentences[:1] for c in s["citations"] if c["grounded"]), None)
        return {"company_id": self.company_id, "company_name": self.name, "upload_id": self.upload_id,
                "status": self.status, "error": self.error,
                "answer": sentences[0]["text"] if self.status == "answered" else None,
                "to_check": self.status == "answered" and sentences[0]["status"] == "to_check",
                "source": cited["source"] if cited else None, "page": cited["page"] if cited else None}


def joined_answer(rows: list[CompanyRow]) -> dict:
    """The turn's stored answer: every company's sentences and calculations in one list, and a row per company that
    names its sentences by `n`."""
    sentences, calculations, companies = [], [], []
    for i, row in enumerate(rows, 1):
        own = row.checked or {"sentences": [], "calculations": []}
        prefix = "" if len(rows) == 1 else f"{i}."  # two companies both call their first calculation c1
        first = len(sentences) + 1
        sentences += [{**s, "n": first + k, "calculation": s["calculation"] and prefix + s["calculation"]}
                      for k, s in enumerate(own["sentences"])]
        calculations += [{**c, "id": prefix + c["id"]} for c in own["calculations"]]
        companies.append({**row.as_dict(), "sentences": list(range(first, len(sentences) + 1))})
    check = {k: sum(s["status"] == k for s in sentences) for k in ("found", "calculated", "to_check")}
    return {"sentences": sentences, "calculations": calculations, "check": check, "companies": companies}


def _without_ids(text: str, ids: list[str]) -> str:
    """The sentence without a calculation id the model wrote into it, as in "61.3% (c1)"."""
    for i in ids:
        text = re.sub(rf"\s*[(\[](?:calculation\s+)?{re.escape(i)}[)\]]", "", text)
    return text
