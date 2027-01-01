"""Notes on the texts of the UK Stewardship Code report (spec `uk-stewardship-report`, slice 3): forbidden words, risky
environmental claims, terms our documents do not use, phrases of a machine, numbers without a source and contradictions. All
but the contradictions are worked out here at every read, without a model. Pure functions."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Iterator
from functools import lru_cache
from typing import Literal, NamedTuple

from pydantic import BaseModel

from arp.compliance.disclosure_guard import scan_disclosure_text
from arp.domains.stewardiq.desk.uk_code_words import EMCO, STYLE, TERMS, Phrase, compiled

NoteKind = Literal["conflict", "forbidden", "emco", "number", "term", "style"]
KINDS: tuple[NoteKind, ...] = ("conflict", "forbidden", "emco", "number", "term", "style")  # of two on the same words the first wins
OWN_WORD = "This stands on your list of words to avoid."
NO_SOURCE = "This number stands in no source of this text, no document and no record. Check it, or add the document it comes from."
OFTEN = 3  # how often the documents use a term before it counts as ours


class Statement(BaseModel):
    """What a document or the record says instead."""

    title: str
    place: str | None = None
    quote: str


class Finding(BaseModel):
    kind: NoteKind
    hit: str  # as it stands in the text
    why: str
    fix: str | None = None
    says: Statement | None = None


class Note(Finding):
    id: str
    part: str


class Kept(BaseModel):
    """A wording a person decided to keep in this part."""

    part: str
    hit: str
    by: str
    at: str


class Vocabulary(NamedTuple):
    """What our documents say, as far as a note needs to know it."""

    terms: dict[str, int]  # how often each way to say it stands there, singular and plural together, by its singular
    phrases: frozenset[str]  # the phrases of STYLE that stand there
    numbers: frozenset[str]


def vocabulary(texts: Iterable[str]) -> Vocabulary:
    text = "\n".join(texts)
    forms = [form for term in TERMS for form in term]
    return Vocabulary(
        terms={form[0]: sum(len(_words(f).findall(text)) for f in form) for form in forms},
        phrases=frozenset(_plain(m.group()) for p in STYLE for m in _pattern(p).finditer(text)),
        numbers=frozenset(numbers(text)))


_NUMBER = re.compile(r"(?<![\w.,/])(\d+(?:[,’']\d+)*(?:\.\d+)?)(?:(\s?(?:%|per cent\b|percent\b))|(?:bn|mn|tn|k|m)\b)?(?![\w/]|[.,]\d)")


def numbers(text: str) -> set[str]:
    """The numbers of `text` without separators, a percentage with its sign."""
    return {_number(m) for m in _NUMBER.finditer(text)}


def _number(m: re.Match[str]) -> str:
    digits = re.sub(r"[,’']", "", m[1])
    return digits + ("%" if m[2] else "")


def findings(text: str, own_words: list[str], ours: Vocabulary, sourced: set[str], conflicts: list[Finding]) -> list[Finding]:
    """One finding for each kind and wording, in the order of the text. `sourced` are the numbers this part may give."""
    found = [*conflicts, *_candidates(text, own_words, ours, sourced)]
    taken: list[tuple[int, int, Finding]] = []
    for f in sorted(found, key=lambda f: KINDS.index(f.kind)):
        for start, end in places(text, f.hit):
            if all(end <= t_start or start >= t_end for t_start, t_end, _ in taken):
                taken.append((start, end, f))
    once: dict[tuple[str, str], Finding] = {}
    for _, _, f in sorted(taken, key=lambda t: t[0]):
        once.setdefault((f.kind, _plain(f.hit)), f)
    return list(once.values())


def noted(part: str, text: str, found: list[Finding], kept: list[Kept]) -> list[Note]:
    """The findings of a part as notes, without those that stand only in wordings a person keeps there."""
    fine = [span for k in kept if k.part == part for span in places(text, k.hit)]
    return [Note(id=_id(part, f), part=part, **f.model_dump()) for f in found
            if not all(any(at <= start and end <= to for at, to in fine) for start, end in places(text, f.hit))]


def replaced(text: str, hit: str, fix: str, leave: Iterable[str] = ()) -> str:
    """`fix` in every place of `hit` outside the wordings `leave`: with a capital letter where it begins a sentence, and after
    the article it needs."""
    held = [span for words in leave for span in places(text, words)]

    def put(m: re.Match[str]) -> str:
        start, end = m.span("hit")
        if any(start < to and at < end for at, to in held):
            return m.group()
        article, new = m["article"] or "", fix
        if article and fix[0].isalpha():
            article = article[0] + ("n" if _VOWEL_SOUND.match(fix) else "") + article[len(article.rstrip()):]
        elif m["hit"][0].isupper() and _SENTENCE_START.search(text[:start]):
            new = fix[0].upper() + fix[1:]
        return article + new

    return re.sub(rf"(?P<article>\ban?\s+)?(?P<hit>{_words(hit).pattern})", put, text, flags=re.IGNORECASE)


def before(note: Finding, others: Iterable[Finding]) -> list[str]:
    """The wordings of the notes that win over this one where both fit."""
    return [n.hit for n in others if KINDS.index(n.kind) < KINDS.index(note.kind)]


_VOWEL_SOUND = re.compile(r"(?!uni|us[ei]|eu|one\b)[aeiou]", re.IGNORECASE)
_SENTENCE_START = re.compile(r"(?:^|[.!?:\n])[\s\"“‘(•–-]*$")


def _candidates(text: str, own_words: list[str], ours: Vocabulary, sourced: set[str]) -> Iterator[Finding]:
    for f in scan_disclosure_text(text).findings:
        yield Finding(kind="forbidden", hit=f.matched_text, why=f"{f.reason} {f.suggestion}")
    for word in own_words:
        yield from (Finding(kind="forbidden", hit=m.group(), why=OWN_WORD) for m in _words(word).finditer(text))
    yield from _phrases("emco", EMCO, text)
    for m in _NUMBER.finditer(text):
        if _needs_source(m) and _number(m) not in sourced | ours.numbers:
            yield Finding(kind="number", hit=m.group().strip(), why=NO_SOURCE)
    for term in TERMS:
        for used, unused in (term, term[::-1]):
            if ours.terms[used[0]] >= OFTEN and not ours.terms[unused[0]]:
                for ours_form, form in zip(used, unused, strict=True):
                    why = f"Your documents say “{used[1]}”."
                    yield from (Finding(kind="term", hit=m.group(), why=why, fix=ours_form) for m in _words(form).finditer(text))
    yield from (f for f in _phrases("style", STYLE, text) if _plain(f.hit) not in ours.phrases)


def _phrases(kind: NoteKind, phrases: tuple[Phrase, ...], text: str) -> Iterator[Finding]:
    for p in phrases:
        yield from (Finding(kind=kind, hit=m.group(), why=p.why, fix=p.fix) for m in _pattern(p).finditer(text))


_LAW = re.compile(r"(?:§|\b(?:section|article|rule|directive|regulation|iso|form))\s*$", re.IGNORECASE)


def _needs_source(m: re.Match[str]) -> bool:
    if _LAW.search(m.string[:m.start()]):  # the name of a law or a standard, no figure
        return False
    whole = re.sub(r"\D", "", m[1].split(".")[0])
    is_year = m.group().isdigit() and 1900 <= int(m[1]) <= 2100
    return bool(m[2]) or (len(whole) >= 3 and not is_year)


def places(text: str, hit: str) -> list[tuple[int, int]]:
    """Where `hit` stands in `text`, as whole words."""
    return [m.span() for m in _words(hit).finditer(text)]


@lru_cache(maxsize=2048)
def _words(phrase: str) -> re.Pattern[str]:
    """`phrase` where it stands as whole words, without case and over a line break."""
    words = r"\s+".join(map(re.escape, phrase.split()))
    return re.compile(rf"(?<!\w){words}(?!\w)", re.IGNORECASE)


@lru_cache(maxsize=256)
def _pattern(phrase: Phrase) -> re.Pattern[str]:
    return compiled(phrase.pattern)


def _plain(words: str) -> str:
    return " ".join(words.casefold().split())


def _id(part: str, f: Finding) -> str:
    return hashlib.sha256(f"{part}\n{f.kind}\n{_plain(f.hit)}".encode()).hexdigest()[:16]
