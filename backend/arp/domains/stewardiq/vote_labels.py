"""What a ballot item is about and which of our guidelines its vote refers to (spec voting-dashboards, amendment A2, A3).

Pure functions on the stored texts; nothing is read from the database here. A guideline is *recorded* when the published
reason names a section of the guidelines, *derived* when it follows from the type of the item only. The section file
holds our own short wording of each section, never the text of the guidelines themselves."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from arp.domains.stewardiq.vds_load import _ENV_RE, _SOC_RE
from arp.stewardship.npx_load import SOURCE as FILING_SOURCE
from arp.stewardship.style import load
from arp.stewardship.voting_kinds import classify

SECTIONS: dict[str, dict[str, str]] = load("guideline_sections.json")["sections"]
_POSITIONS = load("am_house_voting_policy.json")["positions"]
_AREA_TEXTS = {  # the two areas that fold several guidelines, and the one guideline without a position
    "board": ("Board composition", "Independence, number of mandates, attendance, gender diversity or combined chair and CEO. The item alone does not tell which one applied."),
    "pay": ("Executive pay", "Link to performance, amount, severance or disclosure. The item alone does not tell which one applied."),
}  # fmt: skip
_NO_POSITION = {"board.election_practices": "Candidates are qualified, disclosed and elected one by one for short terms."}
_KIND_AREAS = {"director_election": "board", "say_on_pay": "pay", "say_on_pay_frequency": "pay", "remuneration_policy": "pay",
               "auditor_ratification": "audit.auditor_tenure"}  # fmt: skip
for _p in _POSITIONS:
    _KIND_AREAS.setdefault(_p["vote_target"], _p["issue_id"])


def _guideline_texts() -> dict[str, tuple[str, str]]:
    names = {i["issue_id"]: i["title"] for i in load("policy_issue_catalogue.json")["issues"]}
    expected = {p["issue_id"]: p["rationale"] for p in _POSITIONS} | _NO_POSITION
    return {**{i: (names[i], text) for i, text in expected.items()}, **_AREA_TEXTS}


GUIDELINES = _guideline_texts()  # id -> (name, what we expect)

_TOPICS = tuple(
    (name, re.compile(rf"\b({words})\b", re.IGNORECASE))
    for name, words in (
        ("AI governance", r"artificial intelligence|ai|algorithmic|facial recognition"),
        ("Climate and nature transition", r"transition plan|climate|biodiversity|nature|deforestation|net[- ]zero"),
        ("Virtual meetings", r"virtual|electronic meeting|hybrid meeting|remote participation"),
        ("Cybersecurity and data privacy", r"cyber ?security|data privacy|data breach|information security"),
        ("Emissions in the value chain", r"scope 3|value chain emissions|methane|fossil fuel|financed emissions|ghg|greenhouse"),
        ("Workforce and human rights", r"human rights|living wage|freedom of association|pay gap|gender pay|worker safety|supply chain labor"),
        ("Anti-ESG proposals", r"anti-esg|dei|civil rights audit|viewpoint|debanking|ideological|discrimination"),
    )
)
TOPICS = tuple(name for name, _ in _TOPICS)
_ANY_TOPIC = re.compile("|".join(words.pattern for _, words in _TOPICS), re.IGNORECASE)  # most items have none
# The loader files every shareholder proposal without an environmental or social word under shareholder rights, "Report on Use of
# Artificial Intelligence" too; these words tell which of them are about how the company is governed.
_GOVERNED = re.compile(
    r"\b(board|directors?|chair(man)?|committee|vot(e|es|ing)|written consent|(general|special|annual|shareholder) meetings?|agms?|"
    r"class of shares|share structure|recapitalization|by-?laws?|articles|constitution|charter|governance|severance|clawback|"
    r"compensation|remuneration|bonus(es)?|share retention|stock plan|repurchase|buybacks?|dividends?|capital return|"
    r"fiscal council|auditors?|spill|ownership threshold)\b", re.IGNORECASE)
_NOT_GOVERNED = re.compile(
    r"\b(child|gender|racial|discriminat\w*|nuclear|csr|decarboni[sz]ation|degree celsius|human capital)\b", re.IGNORECASE)
_SOCIAL_WORDS = ("child", "human rights", "hate", "pay gap")
# a number like 1.1.9 or 1.1.11.b that opens a reason or one of its parts; "Please refer to Item 4.1.1" does not
_SECTION_RE = re.compile(r"(?:^|\n|- |: )\s*(\d{1,2}(?:\.\d{1,2}){1,2}(?:\.[a-z]\b)?)(?![\d.]*[\d%])(.*)")
# In spring 2026 the guidelines got new numbers for issuing shares; both numberings occur side by side for a few days, so the words after
# the number decide: 4.3.5 was about issues without subscription rights and is now about the size of a buyback.
_SHARE_ISSUE = re.compile(r"issuance|can be issued|preferred shares", re.IGNORECASE)
_ISSUE_SECTIONS = {"4.3.2": "4.2", "4.3.3": "4.2", "4.3.5": "4.2.7", "4.3.6": "4.2.8", "4.3.7": "4.2.5", "4.4.4": "4.2"}  # old number -> new


@dataclass(frozen=True)
class Guideline:
    id: str
    section: str | None  # None: derived from the type of the item
    expects: str


@dataclass(frozen=True)
class Labels:
    pillar: str
    topic: str | None
    area: str | None
    guidelines: tuple[Guideline, ...]


def pillar(text: str) -> str:
    if _ENV_RE.search(text):
        return "E"
    return "S" if _SOC_RE.search(text) else "G"


def is_governance_proposal(text: str) -> bool:
    """Whether a shareholder proposal is about how the company is governed: board, votes, share classes, pay, audit."""
    return bool(_GOVERNED.search(text)) and not _NOT_GOVERNED.search(text)


# What a vote answer groups the items by; the kinds not listed are `other`.
_SUBJECTS = {
    "elections": ("director_election",), "auditor": ("auditor_ratification",),
    "pay": ("say_on_pay", "say_on_pay_frequency", "remuneration_policy", "equity_plan", "non_executive_fees"),
    "capital": ("share_issuance", "share_buyback", "dividend_allocation", "capital_structure"),
}  # fmt: skip
_SUBJECT_OF = {kind: subject for subject, kinds in _SUBJECTS.items() for kind in kinds}


def vote_subject(text: str | None, categories: list[str], proponent: str | None) -> str:
    """`elections`, `auditor`, `pay`, `capital`, `shareholder_proposals` or `other`."""
    found = _SUBJECT_OF.get(classify(text, categories, proponent)[0], "other")
    return "shareholder_proposals" if (proponent or "").lower() == "shareholder" and found != "elections" else found


def topic(text: str) -> str | None:
    if not _ANY_TOPIC.search(text):
        return None
    return next((name for name, words in _TOPICS if words.search(text)), None)


@lru_cache(maxsize=100_000)
def issue(text: str | None) -> str:
    """The item without brackets, years and roles, so that the same item is found at the next meeting."""
    text = re.sub(r" \([^)]*\)", "", text or "")
    text = re.sub(r" for (the )?(Fiscal Year|Fiscal(?= \d)|FY|Year(?= \d| End)).*| for \d{4}$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^Approve \d{4}( and \d{4})? (?=Remuneration|Profit Distribution|Related Party)", "Approve ", text, flags=re.IGNORECASE)
    text = re.sub(r"^Approve Discharge of ((Management|Supervisory) Board Member )?", "Discharge: ", text, flags=re.IGNORECASE)
    text = re.sub(r"^(Re-?e|E)lect (Director )?", "Election: ", text, flags=re.IGNORECASE)
    if re.match(r"Election|Ratify|Appoint|Reappoint", text):
        text = re.sub(r" (to|as) .*", "", text)
    return text.strip()


def _folded(guideline: str) -> str:
    """The area of a guideline: all board guidelines are one area, all pay guidelines another."""
    head = guideline.split(".")[0]
    return head if head in _AREA_TEXTS else guideline


def area(text: str, categories: list[str], proponent: str | None) -> str:
    """The subject of an item from its type alone."""
    return _area(text, tuple(categories), proponent)


@lru_cache(maxsize=100_000)
def _area(text: str, categories: tuple[str, ...], proponent: str | None) -> str:
    low, shareholder = text.lower(), (proponent or "").lower() == "shareholder"
    if "one-vote" in low or "recapitalization plan" in low:
        return "capital.one_share_one_vote"
    if shareholder and any(w in low for w in _SOCIAL_WORDS):
        return "social.shareholder_proposals"
    if not shareholder:
        if "virtual" in low:
            return "rights.shareholder_rights"
        if "appoint" in low and "committee" in low:
            return "board"
        if "repurchase" in low:
            return "capital.share_buybacks"
        if "stock plan" in low:
            return "pay"
    kind, _ = classify(text, list(categories), proponent)
    return _folded(_KIND_AREAS.get(kind) or ("gov.shareholder_proposals" if shareholder else "general.default_management"))


def _known(section: str) -> dict[str, str] | None:
    """The entry of the section, else of the longest shorter one (1.2.3 -> 1.2)."""
    parts = section.split(".")
    while parts:
        if entry := SECTIONS.get(".".join(parts)):
            return entry
        parts.pop()
    return None


# Why a vote on a director went against management, by the sections a published reason names. Only sections whose words always say
# the same are listed: a bare 1.1.11 is about cross-shareholdings, 1.1.11.b about women on the board.
_REASONS = {
    "independence": {"board": ("1.1.11.a", "1.1.18", "1.2.15", "1.2.17"), "committees": ("1.1.12", "1.1.15"), "chair_and_ceo": ("1.1.7",)},
    "overboarding": {"overboarding": ("1.1.9", "1.1.24")},
    "attendance": {"attendance": ("1.1.16", "1.1.25", "1.1.26", "1.2.16")},
    "gender_diversity": {"gender_diversity": ("1.1.11.b",)},
    "voting_rights": {"voting_rights": ("1.1.1.g",)},
}


def reason_parts(reason: str, published: str | None) -> list[str]:
    """The parts of `reason` that a published reason names, empty when it is about something else."""
    sections = {section for section, _ in _SECTION_RE.findall(published or "")}
    return [part for part, named in _REASONS[reason].items() if not sections.isdisjoint(named)]


def expected(reason: str, published: list[str | None]) -> list[str]:
    """What we expect, for every section of `reason` that the published reasons name, each text once."""
    named = {section for text in published for section, _ in _SECTION_RE.findall(text or "")}
    return list(dict.fromkeys(SECTIONS[s]["expects"] for sections in _REASONS[reason].values() for s in sections if s in named and s in SECTIONS))


def _entries(reason: str | None) -> list[tuple[str, dict[str, str]]]:
    """`(section as published, its entry)` for every section a published reason names, in its order."""
    found = []
    for section, words in _SECTION_RE.findall(reason or ""):
        today = _ISSUE_SECTIONS.get(section, section) if _SHARE_ISSUE.search(words) else section
        if entry := _known(today):
            found.append((section, entry))
    return found


_FIRST_SECTION: dict[str, str] = {}  # what we expect -> the first section that says it: 1.1.11 and 1.1.11.a are one reason
for _section, _entry in SECTIONS.items():
    _FIRST_SECTION.setdefault(_entry["expects"], _section)


def named_sections(reason: str | None) -> set[str]:
    """The different things a published reason holds against the item, each as the first section of our guidelines for it."""
    return {_FIRST_SECTION[entry["expects"]] for _, entry in _entries(reason)}


def recorded_guidelines(reason: str | None) -> tuple[Guideline, ...]:
    """The guidelines a published reason names, in its order, each once; `section` is the number as published."""
    found: dict[str, Guideline] = {}
    for section, entry in _entries(reason):
        found.setdefault(entry["id"], Guideline(entry["id"], section, entry["expects"]))
    return tuple(found.values())


@lru_cache(maxsize=100_000)  # the same agenda texts come back every year
def _pillar_and_topic(text: str) -> tuple[str, str | None]:
    return pillar(text), topic(text)


def label(text: str | None, categories: list[str], proponent: str | None, *, against: bool, reason: str | None, source: str) -> Labels:
    text = text or ""
    e_s_g, new_topic = _pillar_and_topic(text)
    if source == FILING_SOURCE:  # not our votes, and the filing gives no reasons
        return Labels(e_s_g, new_topic, None, ())
    if recorded := recorded_guidelines(reason):
        return Labels(e_s_g, new_topic, _folded(recorded[0].id), recorded)
    subject = area(text, categories, proponent)
    derived = (Guideline(subject, None, GUIDELINES[subject][1]),) if against else ()
    return Labels(e_s_g, new_topic, subject, derived)


def catalogue() -> list[dict[str, str]]:
    """Every id an item can carry, with its name and what we expect in general."""
    return [{"id": i, "name": name, "expects": text} for i, (name, text) in sorted(GUIDELINES.items())]


__all__ = ["FILING_SOURCE", "GUIDELINES", "SECTIONS", "TOPICS", "Guideline", "Labels", "area", "catalogue", "issue", "is_governance_proposal", "label", "named_sections", "pillar", "recorded_guidelines", "topic", "vote_subject"]
