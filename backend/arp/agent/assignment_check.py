"""What a sentence the model wrote for a company analysis has to pass (spec analyst-assignment): its figures stand in the sources it
names and belong to the company it is about, and it recommends no trade."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from arp.agent import answer_check
from arp.compliance.disclosure_guard import scan_disclosure_text

_TRADE = r"(?:buy(?!\s+back)|sell|hold|purchas|accumulat)(?:e|ing)?"
_TITLE = r"(?:stocks?|shares?|equity|positions?|holdings?)"
_AKTIE = r"(?:aktien?|papiere?|titel|stock)"
_CHANGE = rf"(?:avoid|reduce|trim|add to|increase)\b[^.;]{{0,20}}\b{_TITLE}"
_RATING = r"(?:strong |clear |good )?(?:buy|sell|hold|outperform|underperform|overweight|underweight)"
_HANDELN = r"(?:nach|zu)?(?:kaufen|verkaufen|halten|zukaufen)"
_AENDERN = r"(?:aktien?|titel|positionen|position)\b[^.;]{0,30}\b(?:meiden|aufstocken|reduzieren|abbauen)"
_RECOMMENDS = re.compile("|".join((
    # "could sell" is a risk many reports name, no advice
    rf"\b(?:investors?|shareholders?|holders)\s+(?:should|must|may want to|might want to|ought to|are advised to)\b[^.;]{{0,60}}\b(?:{_TRADE}|{_CHANGE})\b",
    # "we must buy scrap" is what a company says of its business
    rf"\b(?:we|you|one)(?:\s+(?:should|must|would|may want to|might want to|ought to)|['’]d)\b[^.;]{{0,60}}\b(?:{_TRADE}\b[^.;]{{0,30}}\b{_TITLE}|{_CHANGE})\b",
    rf"\b(?:time|moment|level|price)\s+to\s+{_TRADE}\b[^.;]{{0,30}}\b{_TITLE}\b",
    rf"\b(?:buying|selling|holding)\b[^.;]{{0,20}}\b{_TITLE}\b[^.;]{{0,20}}\b(?:makes? sense|pays? off|(?:is|looks|seems) (?:\w+ )?(?:sensible|advisable|wise|attractive|worthwhile))\b",
    r"\b(?:attractive|good|favou?rable|compelling)\s+(?:entry (?:point|level|price)|buying opportunity)\b",
    rf"\b(?:recommend|advise)(?:s|d|ed|ing)?\b[^.;]{{0,40}}\b(?:{_TRADE}|{_CHANGE})\b",
    rf"^\s*(?:\w+:\s*)?(?:buy|sell|hold|avoid)\b(?:\s*[.!]|[^.;]{{0,30}}\b{_TITLE}\b)",
    rf"\b(?:is|are|as|remains?|looks?(?: like)?|rate[sd]?(?: (?:it|them|the \w+))?|rating:?)\s+(?:an?\s+)?{_RATING}\b(?=\s*(?:[.,;!)]|$|for\b|at\b|rating|recommendation|candidate))",
    r"\b(?:buy|sell|hold)[ -](?:rating|recommendation|candidate|opportunity|signal)\b", r"\b(?:price target|undervalued|overvalued|worth buying)\b",
    rf"\b{_TITLE}\s+(?:is|are|looks?|seems?|appears?)\s+(?:\w+\s+)?(?:attractive|cheap|expensive|a bargain)\b",
    rf"\b(?:anleger|investoren|aktionäre)\b[^.;]{{0,20}}\b(?:sollten?|müssen|muss)\b[^.;]{{0,60}}\b(?:{_HANDELN}|{_AENDERN})\b",
    rf"\b(?:wir|man)\s+(?:sollten?|müssen|muss|würden?)\b[^.;]{{0,40}}\b(?:{_AKTIE}\b[^.;]{{0,30}}\b{_HANDELN}|{_AENDERN})\b",
    rf"\b(?:zeitpunkt|moment|zeit)\b[^.;]{{0,30}}\b{_AKTIE}\b[^.;]{{0,20}}\b{_HANDELN}\b",
    rf"\b(?:kauf|verkauf)\b[^.;]{{0,20}}\b{_AKTIE}\b[^.;]{{0,20}}\b(?:lohnt|sinnvoll|ratsam|empfehlenswert)\b",
    r"\b(?:attraktive[rn]?|gute[rn]?|günstige[rn]?)\s+(?:einstieg\w*|kaufgelegenheit)\b",
    rf"\b(?:empfehlen|empfiehlt|empfohlen|raten|rät)\b[^.;]{{0,60}}\b(?:{_HANDELN}|{_AENDERN}|zu(?:m|r)? (?:kauf|verkauf))\b", rf"^\s*{_HANDELN}\s*[.!]",
    r"\b(?:kauf|verkaufs|halte)-?(?:empfehlung|kandidat|signal)", r"\b(?:kursziel|unterbewertet|überbewertet|kaufenswert)\b",
    r"\b(?:aktien?|titel|papiere?)\s+(?:ist|sind|bleibt|wirkt|wirken)\s+(?:\w+\s+){0,2}(?:kauf|verkauf|attraktiv|günstig|billig|teuer)\b",
)), re.IGNORECASE)


_COMMON = {"american", "general", "united", "first", "national", "international", "global"}  # they name no company alone
SOURCE_HEADINGS = ("Sources", "Quellen")  # the last section of an analysis, which quotes the report
_MARK = re.compile(r"\s*\[[^\[\]\n]{1,60}\]")


def without_marks(text: str) -> str:
    """The text without the marks of its sources, "[1]" or "[Key figures]"."""
    return _MARK.sub("", text)


@dataclass(frozen=True)
class Source:
    """One source shown to the model: its text, where the reader finds it, and what a figure may be taken from."""

    text: str
    held: list[Any]
    title: str | None = None  # a section of the analysis itself, which the summary rests on
    passage: dict[str, Any] | None = None  # a passage of the annual report


@dataclass
class Checked:
    text: str
    sources: list[Source]
    numbers: list[float] = field(default_factory=list)  # that the named sources do not hold
    why: str | None = None  # why it is left out: "figure", "source" or "recommendation"


def recommends(text: str, company: str = "") -> bool:
    """Whether the sentence tells the reader to buy, sell or hold, or calls the share cheap or dear. "Buy Nucor" means its share."""
    if name := re.sub(r"^the\s+", "", company, flags=re.IGNORECASE):
        short = name.split()[0]
        names = [name, name.title()] if short.casefold() in _COMMON else [name, name.title(), short, short.title()]  # the SEC writes NUCOR CORP
        text = re.sub(rf"\b(?:{'|'.join(map(re.escape, names))})(?!\w)", "the stock", text)
    return _RECOMMENDS.search(text) is not None


def checked(text: str, numbers: list[int], shown: list[Source], company: str) -> Checked:
    """`numbers` are those of the sources the sentence names, from 1."""
    text = " ".join(without_marks(text).lstrip("-•* ").split())  # a model likes to write marks of its own
    known = bool(numbers) and all(1 <= n <= len(shown) for n in numbers)
    named = [shown[n - 1] for n in dict.fromkeys(numbers)] if known else []
    if not known:
        # the figures no source at all holds are still named to the reader
        wrong = answer_check.unsupported(text, [h for s in shown for h in s.held], "", about=company)
        return Checked(text, [], [n for u in wrong for n in u.numbers], "source")
    wrong = [n for u in answer_check.unsupported(text, [h for s in named for h in s.held], "", about=company) for n in u.numbers]
    if recommends(text, company) or scan_disclosure_text(text).has_block:
        return Checked(text, named, wrong, "recommendation")
    return Checked(text, named, wrong, "figure" if wrong else None)
