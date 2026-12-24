"""Released case studies as a source of RFP answers (spec `rfp-live-figures`, slice 3).

Only the text a person released is used, never the current record. `arp.rfp` knows nothing of where case studies come from; the
provider is registered in `wire()` (`arp.platform.hooks.register_rfp_case_studies`)."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass

from arp.platform import hooks

logger = logging.getLogger(__name__)

CASE_STUDY = "case_study"
WITHDRAWN_FLAG = "withdrawn case study"
TOP = 3
GONE = "The case study was withdrawn or released again. Change this answer first."


@dataclass(frozen=True)
class CaseStudy:
    """The version of a case study that is released and shown: `slot` `named` or `anonymous`."""

    issue_id: str
    company_id: str
    slot: str
    content_sha256: str
    title: str  # `<company>, <theme>`; of an anonymous one `Anonymous, <theme>`
    released_at: str  # the day
    text: str  # what the model reads
    answer: str  # what `Use in RFP Q&A` inserts: `<title>, <period>`, then the parts, put together by code


def offer(question: str) -> list[CaseStudy]:
    """The released case studies a question may use, or none. A failure while they are read is logged."""
    access = hooks.get_rfp_case_studies()
    try:
        return access.offer(question) if access else []
    except Exception:  # noqa: BLE001 - the question is drafted without case studies
        logger.exception("RFP case studies could not be read")
        return []


def current(issue_ids: Iterable[str]) -> dict[str, CaseStudy]:
    """The version of each of these that is released now. One that is not released has no entry."""
    ids = sorted(set(issue_ids))
    access = hooks.get_rfp_case_studies()
    if not ids or access is None:
        return {}
    return access.current(ids)


def is_case_study(src: dict) -> bool:
    return src.get("kind") == CASE_STUDY


def quote_of(answer: str) -> str:
    """Everything after the first line of an inserted answer, trimmed."""
    return answer.partition("\n")[2].strip()


def of_answer(sources: list[dict]) -> list[CaseStudy]:
    """The case studies an answer cites that are still the released version, to offer them again."""
    cited = [src for src in sources if is_case_study(src) and not src.get("withdrawn")]
    now = current(src["issue_id"] for src in cited)
    return [cs for src in cited if (cs := now.get(src["issue_id"])) and not _differs(src, cs)]


def _differs(src: dict, cs: CaseStudy) -> bool:
    return (src["slot"], src["content_sha256"]) != (cs.slot, cs.content_sha256)


def gone(sources: list[dict]) -> bool:
    """A cited version is no longer the released one, and the answer was not marked `withdrawn` by an edit."""
    cited = [src for src in sources if is_case_study(src) and not src.get("withdrawn")]
    now = current(src["issue_id"] for src in cited)
    return any((cs := now.get(src["issue_id"])) is None or _differs(src, cs) for src in cited)


def mark_withdrawn(sources: list[dict]) -> list[dict]:
    """`sources` with `withdrawn: true` on every case study whose cited version is gone."""
    cited = [src for src in sources if is_case_study(src) and not src.get("withdrawn")]
    now = current(src["issue_id"] for src in cited)
    return [{**src, "withdrawn": True} if src in cited and ((cs := now.get(src["issue_id"])) is None or _differs(src, cs)) else src
            for src in sources]


def withdrawn_in(sources: list[dict]) -> bool:
    return any(is_case_study(src) and src.get("withdrawn") for src in sources)


def source_of(cs: CaseStudy, quote: str) -> dict:
    return {"kind": CASE_STUDY, "issue_id": cs.issue_id, "company_id": cs.company_id, "slot": cs.slot, "content_sha256": cs.content_sha256,
            "title": cs.title, "released_at": cs.released_at, "quote": quote}


def listing(cases: list[CaseStudy], tag) -> str:
    """The case studies as the model sees them, each whole; `tag` makes the text safe between its delimiters."""
    return "\n\n".join(f"[C{c.issue_id}] {c.title} (released on {c.released_at})\n<passage>\n{tag(c.text)}\n</passage>" for c in cases)
