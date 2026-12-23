"""Which companies a Research Desk question is about: the ones it names, else every company with a report. The names
come from the registry and the report folders; this module reads them and matches them, it starts nothing."""

from __future__ import annotations

import re
from typing import NamedTuple

from arp.config import get_settings
from arp.research_desk.turn import company_names, report_files

_LEGAL_FORMS = {"&", "ab", "ag", "as", "asa", "co", "company", "corp", "corporation", "gmbh", "inc", "incorporated", "kgaa",
                "limited", "llc", "lp", "ltd", "nv", "oyj", "plc", "sa", "se", "spa"}
_SHARE_CLASSES = {"a", "b", "n", "adr"}  # "SIEMENS N AG", "SNAP INC A": holdings files name the share, not only the company
# words of company names that a question also uses for something else: a name's beginning made of them alone ("Green Hydrogen")
# names no company, and a name that is one of them ("Next") does so only inside a sentence, where its capital means something
_GENERIC_WORDS = {"advanced", "american", "block", "capital", "clean", "coherent", "discovery", "electric", "energy", "evolution",
                  "first", "fuel", "fusion", "general", "global", "green", "hydrogen", "international", "investor", "match",
                  "national", "news", "next", "power", "public", "rational", "renewable", "solar", "southern", "standard",
                  "strategy", "target", "united", "water", "waters", "wind"}
_QUESTION_WORDS = {"investor", "strategy", "target"}  # what questions are about ("Net Zero Target"): alone never a company
_SHORT_WORDS = {"apr", "bid", "gem", "rec", "tim"}  # short names stored in capitals that are also words: only their capitals name them
MIN_SHORT_NAME = 4


class KnownCompany(NamedTuple):
    """A company a question can name; `reports` counts its report files."""

    company_id: str
    name: str
    reports: int


class Ambiguous(NamedTuple):
    term: str
    companies: list[KnownCompany]


class Named(NamedTuple):
    companies: list[KnownCompany]
    ambiguous: list[Ambiguous]


def known_companies() -> list[KnownCompany]:
    """Every registry company and every report folder. The registry holds some companies twice: of the entries with one
    short name the one with the largest reports stays, and without any report one per legal form (Siemens AG and the
    Indian Siemens Ltd are two companies, and a question for "Siemens" is asked back)."""
    names = company_names()
    folder = get_settings().documents_dir
    folders = [p.name for p in folder.iterdir() if p.is_dir() and p.name[0] not in "._"] if folder.is_dir() else []
    without_folder = names.keys() - {f.upper() for f in folders}
    doubles: dict[str, list[tuple[int, KnownCompany]]] = {}
    for company_id in sorted([*folders, *without_folder]):
        files = [path for _, path in report_files(company_id)]
        found = KnownCompany(company_id, names.get(company_id.upper(), company_id), len(files))
        doubles.setdefault(_short_name(found.name).lower(), []).append((sum(f.stat().st_size for f in files), found))
    known = []
    for same in doubles.values():
        size, best = max(same, key=lambda x: x[0])
        known += [best] if size else {_legal_form(c.name): c for _, c in reversed(same)}.values()
    return sorted(known, key=lambda c: c.name.lower())


def named_companies(question: str, companies: list[KnownCompany]) -> Named:
    """The companies `question` names, in its order. The longest name wins ("Siemens Energy" is not also "Siemens"); a
    name that fits several companies is ambiguous, and the caller asks which one is meant."""
    owners: dict[str, list[KnownCompany]] = {}
    for company in companies:
        for alias in _aliases(company):
            owners.setdefault(alias, []).append(company)
    lowered = question.lower()
    hits: list[tuple[int, int, str]] = []
    for alias in sorted(owners, key=len, reverse=True):
        if alias.lower() not in lowered:  # a cheap filter before the regex
            continue
        for hit in re.finditer(rf"(?<!\w){re.escape(alias)}(?!\w)", question, re.IGNORECASE):
            if _written_as_name(question, hit, alias) and not any(hit.start() < end and start < hit.end() for start, end, _ in hits):
                hits.append((hit.start(), hit.end(), alias))
    named: dict[str, KnownCompany] = {}
    ambiguous: dict[str, Ambiguous] = {}
    for start, end, alias in sorted(hits):
        if len(owners[alias]) == 1:
            named[owners[alias][0].company_id] = owners[alias][0]
        else:
            ambiguous[alias.lower()] = Ambiguous(question[start:end], owners[alias])
    return Named(list(named.values()), list(ambiguous.values()))


def _words(name: str) -> list[str]:
    """The name's words up to its share class, without commas and brackets."""
    words = re.sub(r"\(.*?\)", " ", name).replace(",", " ").split()
    return words[:next((i for i, w in enumerate(words) if i and w.lower() == "class"), len(words))]


def _short_name(name: str) -> str:
    """The name without its legal form and share class: "RWE AG" -> "RWE", "Alphabet Inc. Class C" -> "Alphabet"."""
    words = _words(name)
    while len(words) > 1 and words[-1].lower().replace(".", "") in _LEGAL_FORMS | _SHARE_CLASSES:
        words.pop()
    return " ".join(words)


def _legal_form(name: str) -> frozenset[str]:
    return frozenset(w.lower().replace(".", "") for w in _words(name)) & _LEGAL_FORMS


def _aliases(company: KnownCompany) -> list[str]:
    """How a question can write the company: its short name, and for a company with a report also the name's beginning
    ("Heidelberg" for Heidelberg Materials). Without a report that would let thousands of registry names in."""
    words = _short_name(company.name).split()
    aliases = [" ".join(words[:n]) for n in range(1, len(words))] if company.reports else []
    return [*(a for a in aliases if len(a) >= MIN_SHORT_NAME and not set(a.lower().split()) <= _GENERIC_WORDS), " ".join(words)]


def _written_as_name(question: str, hit: re.Match[str], alias: str) -> bool:
    """A name needs its capitals: "Shell", not "shell", and "Electric Hydrogen", not "electric hydrogen". The registry
    stores many names in capitals, so "Eni" is ENI too."""
    words = hit.group().split()
    if alias.lower() in _QUESTION_WORDS:
        return False
    if alias[0].islower():
        return True
    if words[0][0].islower() or words[-1][0].islower():
        return False
    if alias.lower() in _SHORT_WORDS:
        return hit.group() == alias
    starts_sentence = re.search(r"(^|[.?!:]\s)\W*$", question[:hit.start()]) is not None
    return not (starts_sentence and alias.lower() in _GENERIC_WORDS)
