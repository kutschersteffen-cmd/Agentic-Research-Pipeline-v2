"""The words of the letters of a campaign (spec `engagement-desk`, slice 6): the common text, one passage per reason or theme and
the findings of each company, put together the same way for the page, the file and the logged contact. Pure functions."""

from __future__ import annotations

import hashlib

from pydantic import BaseModel

from arp.domains.stewardiq.desk.campaign_facts import NOTHING_PUBLISHED, CompanyFacts, Finding, Kind

HELD = "{held}"
HIDDEN = "(amount held)"  # for a reader who may not see holdings
_START = {
    "votes": "Dear Sir or Madam,\n\nWe hold shares in {company} on behalf of our clients. At your shareholder meeting we did not follow "
             "the board on {count} of the items. We would like to explain why.",
    "themes": "Dear Sir or Madam,\n\nWe are invested in {company} on behalf of our clients. This year we would like to speak with you "
              "about the points below. We would welcome a call in the coming weeks."}


class FindingEdit(BaseModel):
    """What a person changed in a finding for one letter; None leaves the record's words."""

    found: str | None = None
    request: str | None = None
    left_out: bool = False


class LetterParts(BaseModel):
    """All that one letter is made of."""

    kind: Kind
    common_text: str
    passages: list[tuple[str, str, str]]  # key, label, text
    facts: CompanyFacts
    edits: dict[str, FindingEdit]
    own_text: str | None
    signed_by: str


def common_start(kind: Kind) -> str:
    return _START[kind]


def subject(kind: Kind, year: int) -> str:
    return f"Our votes at your shareholder meetings in {year}" if kind == "votes" else f"Topics for our dialogue in {year}"


def digest(*texts: str | None) -> str:
    return hashlib.sha256("\x1f".join(t or "" for t in texts).encode()).hexdigest()


def shown_findings(parts: LetterParts) -> list[Finding]:
    """The findings of the letter as it says them."""
    out = []
    for finding in parts.facts.findings:
        edit = parts.edits.get(finding.key, FindingEdit())
        if not edit.left_out:
            out.append(finding.model_copy(update=edit.model_dump(include={"found", "request"}, exclude_none=True)))
    return out


def held_words(eur: float) -> str:
    return f"EUR {eur / 1e6:,.1f} million" if eur >= 1e6 else f"EUR {eur:,.0f}"


def letter_text(parts: LetterParts, with_held: bool = True) -> str:
    """The whole letter; paragraphs are divided by an empty line."""
    findings = shown_findings(parts)
    held = parts.facts.held_eur
    words = {"{company}": parts.facts.company, "{lead}": parts.signed_by, HELD: held_words(held) if with_held and held else HIDDEN,
             "{count}": str(len(findings) if parts.kind == "votes" else len(parts.passages))}
    blocks = [parts.common_text]
    for key, label, text in parts.passages:
        own = [f for f in findings if f.passage == key]
        if own or text.strip():
            blocks += [label, _without(text, own), *(_finding_text(f, parts.kind) for f in own)]
    blocks += [parts.own_text or "", f"Kind regards\n{parts.signed_by}"]
    return "\n\n".join(_filled(b.strip(), words) for b in blocks if b.strip())


def _expects(finding: Finding) -> str:
    return f"We expect: {finding.expectation}"


def _without(text: str, findings: list[Finding]) -> str:
    """The passage without the lines that a finding below it says again."""
    said = {_expects(f) for f in findings}
    return "\n".join(line for line in text.splitlines() if line.strip() not in said)


def _finding_text(finding: Finding, kind: Kind) -> str:
    expects = _expects(finding)
    asks = finding.request and f"We ask you for this: {finding.request}"
    if kind == "votes":
        lines = [f"We voted against management. {finding.source}.", finding.found and f"Our reason: {finding.found}", expects, asks]
    else:
        source = f" (source: {finding.source})" if finding.source else ""
        lines = [expects, finding.found if finding.found in (None, NOTHING_PUBLISHED) else f"We found: {finding.found}{source}", asks]
    return "\n".join(filter(None, lines))


def _filled(text: str, words: dict[str, str]) -> str:
    for placeholder, value in words.items():
        text = text.replace(placeholder, value)
    return text
