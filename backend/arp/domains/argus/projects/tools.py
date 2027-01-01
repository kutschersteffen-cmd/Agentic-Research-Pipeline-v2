"""Which tools the project should read with: the PDF parser, the search, the models, how much is read.

A recommendation rests on a finished dry run, in which both setups read the same companies and are measured against the same
checked values learned from; `gain.py` says whether a lead is more than luck. Where the errors point at a tool nobody has compared yet, the comparison itself is suggested."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from arp.argus.profiles import AppSettings
from arp.domains.argus.projects.gain import Gain
from arp.domains.argus.projects.improve import Idea
from arp.domains.argus.projects.measure import Measured
from arp.domains.argus.projects.yardstick import Tally

MIN_VALUES = 20  # checked values both variants must have been measured on
BETTER = 0.01  # one percentage point: less is noise on a few hundred values
CHEAPER = 0.8  # as good, at no more than this share of the cost

LABELS = {"parser": "PDF reader", "search": "search", "reranker": "reranker", "model": "extractor model", "verifier_model": "verifier model",
          "adjudicator_model": "adjudicator model", "reading": "reading", "pages_per_field": "pages per field", "mode": "quality",
          "passages_per_field": "passages per field", "rerank_candidates": "passages to rerank", "ocr": "text recognition",
          "batch_size": "fields per call", "read_together": "fields read together", "fields_per_call": "most fields per call", "ask_again": "ask again",
          "second_model": "second model", "critical_review": "critical review", "quote_match": "quote match", "tagged_first": "tagged values first", "vision_model": "page image model"}


class Tried(BaseModel):
    """A finished dry run that only changes tools: the setup of the project and the candidate, measured alike."""

    workbench_id: str
    change: dict[str, Any]  # the settings the candidate changes
    current: Measured
    candidate: Measured
    gain: Gain


def _shares(t: Tally) -> tuple[float, float]:
    return t.found_share or 0.0, t.right_share or 0.0


def _verdict(tried: Tried) -> str | None:
    """`better`, `cheaper`, or None. Better: more right than luck explains, and neither share worse; never at the price of a wrong value
    nobody would look at."""
    now, new = tried.current.learning, tried.candidate.learning
    if min(now.found + now.missed, new.found + new.missed) < MIN_VALUES or new.sure_wrong > now.sure_wrong:
        return None
    gains = [b - a for a, b in zip(_shares(now), _shares(new), strict=True)]
    if min(gains) <= -BETTER:
        return None
    if tried.gain.verdict == "better" and max(gains) >= BETTER:
        return "better"
    comparable = tried.current.cost_usd and not tried.current.reused_answers and not tried.candidate.reused_answers
    return "cheaper" if comparable and tried.gain.lost <= tried.gain.gained and tried.candidate.cost_usd <= CHEAPER * tried.current.cost_usd else None


def _line(label: str, m: Measured) -> str:
    found, right = _shares(m.learning)
    spent = "some answers reused, so cost and time do not count" if m.reused_answers else f"{m.cost_usd:.2f} USD, {m.seconds / 60:.0f} min"
    return f"{label}: found {found:.1%}, right {right:.1%}, {spent}"


def said(change: dict[str, Any]) -> str:
    return ", ".join(f"{LABELS.get(k, k)} {str(v).replace('_', ' ')}" for k, v in change.items())


def _recommendation(tried: Tried, verdict: str) -> Idea:
    why = "It reads more of the checked values right" if verdict == "better" else "It is as accurate and costs less"
    return Idea(kind="tools", field_id="", sentence=f"Use {said(tried.change)}. {why}.",
                evidence=[_line("Now", tried.current), _line("Candidate", tried.candidate), f"{tried.current.companies} companies"],
                change={"settings": tried.change})


def _gain(tried: Tried) -> tuple[float, float]:
    return sum(_shares(tried.candidate.learning)) - sum(_shares(tried.current.learning)), -tried.candidate.cost_usd


def tool_ideas(tried: list[Tried], used: AppSettings, causes: dict[str, int]) -> list[Idea]:
    """The best measured tool change, then the comparisons worth running. `used`: what the project reads with now; `causes`:
    the errors of its newest run."""
    good = [(t, v) for t in tried if (v := _verdict(t))]
    ideas = [_recommendation(*max(good, key=lambda p: _gain(p[0])))] if good else []
    compared = [t.change for t in tried]
    ideas += [Idea(kind="tools_to_try", field_id="", sentence=f"Compare {said(change)} with what the project uses now. Not measured yet.",
                   evidence=[f"{why}: {n}"], change={"settings": change})
              for change, why, n in _worth_trying(used, causes) if change not in compared]
    return ideas


def _worth_trying(used: AppSettings, causes: dict[str, int]) -> list[tuple[dict[str, Any], str, int]]:
    out: list[tuple[dict[str, Any], str, int]] = []
    if (n := causes.get("page_not_found", 0)) and used.search == "words":
        out.append(({"search": "words_and_meaning"}, "The search did not find the page", n))
    if (n := causes.get("value_missed", 0) + causes.get("picture_page", 0)) and used.parser == "text":
        out.append(({"parser": "hybrid"}, "The page was read or is a picture, the value was not found", n))
    return out
