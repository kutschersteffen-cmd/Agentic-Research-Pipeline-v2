"""What fixed rules say about a value the model read, from the layout of its page: which reading the table prints, and what the
footnotes of the number say. No model call; a rule never adds a value, it settles a conflict or stops a value."""

from __future__ import annotations

import math
import re

from arp.checks.numeric import STEM, candidates
from arp.extraction.page_layout import Note, PageLayout

MAX_LABEL = 5  # words
_SMALL_WORDS = {"per", "year", "the", "of", "in", "is", "for", "with"}
MAX_NOTE = 240  # characters of a footnote a reviewer sees beside the value
# question -> answer -> the words that say it, in the languages of the reports
_SAID: dict[str, dict[str, str]] = {
    "span": {
        "total": r"\bcumulative|\bcumulated|\bover (?:the|its|their|an?) (?:[\w-]+ ){0,4}(?:life|lifetime|lifespan|useful life|term)\b|\blife-?time (?:savings|emissions?|impact|avoid|reduc)|"
                 r"\bsince (?:issuance|inception)|\b(?:entire|whole|total) (?:impact |reporting |operating )?period|(?<![\d-])20\d\d\s?[-–]\s?20\d\d(?![\d-])|\bkumuliert|\büber die (?:gesamte )?(?:Laufzeit|Lebensdauer)|\bsur (?:toute )?la durée de vie|\bcumulé|\bcumulat[ie]v",
        "year": r"\bper (?:year|annum)\b|\bannual(?:ly|ised|ized)?\b|\bp\.\s?a\.|/\s?(?:year|yr|a)\b|\byearly\b|\bpro Jahr\b|\bjährlich|\bpar an\b|\bannuel|\bannu[ae]|\bal año\b|\banual"},
    "share": {
        "whole_project": r"\bnot (?:been )?(?:pro[- ]?rated|attributed|adjusted (?:for|to) (?:the|our) (?:share|financing))|\b100 ?% of (?:the |each |all )?projects?|"
                         r"(?<!not represent the )\b(?:entire|whole|full) (?:projects?|installations?|plants?)\b|\b(?:irrespective|regardless) of (?:the|our) (?:share|financing|portion)",
        "financed": r"(?<!not )(?<!not been )\bpro[- ]?rat(?:a|ed)\b|\b(?:attributed|attributable|allocated) to (?:the )?(?:green )?(?:bonds?|financing|issuer|investors?)|\bin proportion to|"
                    r"\bproportion(?:ate|al|ally|ately)\b|\battribution factor|\bshare of (?:the )?(?:total )?(?:financing|investment|project costs?|debt)|\banteilig|\bau prorata|\bpro quota"},
    "timing": {
        "expected": r"\bex[- ]ante\b|\b(?:expected|projected|forecast) (?:[\w-]+ ){0,3}(?:savings|emissions|impact|generation|production|reductions?|avoid\w+)",
        "measured": r"\bex[- ]post\b|\bactual (?:[\w-]+ ){0,2}(?:savings|generation|production|consumption|output)|\bmetered\b|\bmeasured (?:data|values?|consumption)"},
}
_LEVEL = {
    "bond": re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b"),  # an ISIN
    "issue_year": re.compile(r"\b(?:bonds?|notes?|instruments?) issued (?:in|during) 20\d\d|\bissu\w+ year\b|\bvintage\b", re.IGNORECASE),
    "portfolio": re.compile(r"\bportfolio\b|\ball (?:outstanding |our |issued )?(?:green |sustainab\w+ )?bonds\b|\b(?:total|outstanding) green (?:bonds|financ|debt)|"
                            r"\bgreen bonds outstanding", re.IGNORECASE),
}
_PATTERNS = {question: {answer: re.compile(words, re.IGNORECASE) for answer, words in answers.items()} for question, answers in _SAID.items()}


def answers_said(question: str, text: str) -> list[str]:
    """The answers to a question that a sentence gives. "Annual savings over the lifetime" is about a year."""
    said = [answer for answer, pattern in _PATTERNS.get(question, {}).items() if pattern.search(text)]
    return ["year"] if question == "span" and len(said) > 1 else said


def page_answers(question: str, text: str) -> set[str]:
    """What the words of a whole page say. Too weak alone (a page names more than one thing): it only backs a reading's answer."""
    if question == "level":
        return {answer for answer, pattern in _LEVEL.items() if pattern.search(text)}
    return set(answers_said(question, text))


def row_prints(layout: PageLayout, name: str, value: float) -> bool:
    """Whether the page's table prints `value` in a row named exactly like the object."""
    return any(math.isclose(abs(value), abs(n), rel_tol=1e-9)
               for names, cells in layout.named_rows() if any(row_named(n, name) for n in names) for cell in cells for n in candidates(cell))


def row_named(label: str, name: str) -> bool:
    return _plain(label) == _plain(name) != ""


def names_field(label: str, name: str) -> bool:
    """Whether the short text beside a number names the field: every word of its name in any form ("Total allocation amount" is the
    allocated amount, "Unallocated amount" is not). A sentence is no label, and the field's search words are too weak for one."""
    stems = [w[:STEM] for w in re.findall(r"[^\W\d_]+", name) if w.casefold() not in _SMALL_WORDS]
    return bool(stems) and len(label.split()) <= MAX_LABEL and all(re.search(rf"\b{re.escape(s)}", label, re.IGNORECASE) for s in stems)


def contradictions(texts: list[tuple[str, str]], answers: dict[str, str]) -> list[str]:
    """Where the page says something else about a number than the reading answered. An answer that no words are known for, such as
    `modelled`, contradicts none. `texts`: (what it is, its words)."""
    problems = []
    for question, given in sorted(answers.items()):
        said = [(source, meant) for source, text in texts for meant in answers_said(question, text)]
        if given in _SAID.get(question, {}) and said and all(meant != given for _, meant in said):
            problems.append(f"{said[0][0]} says {question}={said[0][1]}, the reading says {given}.")
    return problems


def notes_as_texts(notes: list[Note]) -> list[tuple[str, str]]:
    return [(f"Footnote {n.sign}", n.text) for n in notes]


def shown(note: Note) -> str:
    return f"Footnote {note.sign}: {note.text[:MAX_NOTE]}{'…' if len(note.text) > MAX_NOTE else ''}"


def _plain(text: str) -> str:
    """A row's label without what a reader skips: case, punctuation and a footnote mark or number at its end."""
    return re.sub(r"\W+", " ", re.sub(r"[\d,.\s%–*†-]+$", "", text)).strip().casefold()

