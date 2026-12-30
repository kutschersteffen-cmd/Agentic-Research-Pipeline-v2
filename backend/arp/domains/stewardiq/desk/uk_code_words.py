"""The word lists behind the notes on the UK Stewardship Code report (spec `uk-stewardship-report`, slice 3). A change here is
a change of the house style or of how we read the law, not of the program."""

from __future__ import annotations

import re
from typing import NamedTuple


class Phrase(NamedTuple):
    pattern: str  # whole words, without case; a blank stands for any space or hyphen
    why: str
    fix: str | None = None  # fits in the same place of the sentence


_NEUTRAL = ("The EU rules on environmental claims (Directive 2024/825, Annex 4c) forbid a claim to be neutral that rests on offsetting. "
            "Say what was reduced, by how much and since when.")
_GENERAL = ("The EU rules on environmental claims (Directive 2024/825, Annex 4a) forbid a general environmental claim without proof. "
            "Say which aspect is meant and how it is measured.")
_FUTURE = ("The EU rules on environmental claims (Directive 2024/825, Article 6) allow a claim about the future only with a public plan, "
           "targets that can be checked and an independent expert. Name them, or say what is done today.")
_NEUTRALS = r"(?:climate|carbon|co2|emissions?|greenhouse gas) neutral(?:ity)?"

# The first pattern that fits wins, so a claim about the future comes before the word in it.
EMCO = (
    Phrase(rf"(?:will|shall) (?:be|become|reach|achieve) (?:net zero|{_NEUTRALS})(?: by \d{{4}})?", _FUTURE),
    Phrase(r"(?:be|become|reach|achieve|net zero|neutral) (?:net zero )?by 20\d\d", _FUTURE),
    Phrase(r"will (?:halve|cut|reduce|eliminate) (?:\w+ ){0,3}emissions", _FUTURE),
    Phrase(_NEUTRALS, _NEUTRAL),
    Phrase(r"(?:carbon|climate) (?:free|positive|negative)|net zero (?:fund|portfolio|product|compan(?:y|ie)|investment)s?", _NEUTRAL),
    Phrase(r"(?:environmentally|environment|eco|climate|nature) friendly|environmentally (?:responsible|sound|conscious|safe)", _GENERAL),
    Phrase(r"(?:green|greener|clean) (?:fund|portfolio|product|investment|compan(?:y|ie))s?", _GENERAL),
    Phrase(r"sustainable (?:fund|portfolio|product|compan(?:y|ie))s?", _GENERAL),  # "sustainable investment" is a term of the law
    Phrase(r"(?:sustainable|greener|cleaner|better) (?:future|world|planet)|good for the (?:environment|planet|climate)", _GENERAL),
)


class Term(NamedTuple):
    one: tuple[str, str]  # singular, plural
    other: tuple[str, str]


TERMS = (
    Term(("portfolio company", "portfolio companies"), ("investee company", "investee companies")),
    Term(("focus area", "focus areas"), ("Focus Theme", "Focus Themes")),
    Term(("proxy advisor", "proxy advisors"), ("proxy voting service provider", "proxy voting service providers")),
    Term(("shareholder resolution", "shareholder resolutions"), ("shareholder proposal", "shareholder proposals")),
)

_MACHINE = "Texts written by a machine often say this, and none of your documents does."
STYLE = tuple(Phrase(pattern, _MACHINE, fix) for pattern, fix in (
    (r"plays an? (?:pivotal|crucial|vital|key|critical|central) role", "matters"),
    (r"play an? (?:pivotal|crucial|vital|key|critical|central) role", "matter"),
    (r"played an? (?:pivotal|crucial|vital|key|critical|central) role", "mattered"),
    (r"delves into", "looks at"), (r"delve into", "look at"), (r"delving into", "looking at"),
    (r"leveraging", "using"), (r"harnessing the power of", "using"), (r"harness the power of", "use"),
    (r"(?:is|stands as|serves as) a testament to", "shows"),
    (r"underscores the importance of", "shows the importance of"),
    (r"navigating the complexities of", "dealing with"), (r"navigate the complexities of", "deal with"),
    (r"(?:unwavering|steadfast) commitment", "commitment"), (r"of paramount importance", "very important"),
    (r"paving the way for", "preparing"), (r"paves the way for", "prepares"),
    (r"multifaceted", "complex"), (r"meticulously", "carefully"), (r"seamlessly", "well"), (r"cutting edge", "new"),
    (r"in today['’]s (?:\w+ ){1,4}(?:world|landscape|environment)", "today"),
    (r"(?:ever|rapidly) (?:evolving|changing) (?:landscape|world|environment)", None),
    (r"(?:it is|it['’]s) (?:important|worth) (?:to note|noting) that", None),
    (r"(?:driving|drive|drives|foster|fostering) (?:positive|meaningful|lasting|real) change", None),
    (r"rich tapestry|game changer|at the forefront of|holistic approach|robust framework", None),
))


def compiled(pattern: str) -> re.Pattern[str]:
    """`pattern` as whole words: a blank fits any run of spaces and hyphens."""
    words = pattern.replace(" ", r"[\s\-‐‑]+")
    return re.compile(rf"(?<!\w)(?:{words})(?!\w)", re.IGNORECASE)
