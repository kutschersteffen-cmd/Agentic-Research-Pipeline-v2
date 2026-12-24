"""The campaigns of letters as the pages show them (spec `engagement-desk`, slice 6), and their files. Read-only."""

from __future__ import annotations

import io
import re
import zipfile
from datetime import date
from typing import Literal

from pydantic import BaseModel

from arp.core.csv_safe import csv_text
from arp.db.session import transaction
from arp.domains.stewardiq.desk.campaign_actions import is_second_person
from arp.domains.stewardiq.desk.campaign_facts import Finding, Kind
from arp.domains.stewardiq.desk.campaign_sending import Reply, ReplyState, replies
from arp.domains.stewardiq.desk.campaign_text import FindingEdit, subject
from arp.domains.stewardiq.desk.campaigns import COMMON, Actor, Campaign, Campaigns, Letters, LetterState, State
from arp.domains.stewardiq.desk.engagements import LegalCheck, today
from arp.domains.stewardiq.desk.lists import DeskError
from arp.reporting.letters import Letter, letter_files, long_day

FileFormat = Literal["docx", "pdf", "xlsx"]
_REPLY_WORDS = {"waiting": "Waiting", "answered": "Answered", "address_not_valid": "Address not valid"}
_STATE_WORDS = {"recipient_missing": "Recipient missing", "legal": "Legal has to read it", "own_text": "Own text missing", "ready": "Ready"}


class CampaignRow(BaseModel):
    id: str
    name: str
    kind: Kind
    year: int
    state: State
    letters: int  # that are ticked and not left out
    answered: int
    sent_on: str | None


class CampaignsOut(BaseModel):
    campaigns: list[CampaignRow]


class PassageOut(BaseModel):
    key: str
    label: str
    text: str
    read_by: str | None


class FindingOut(Finding):
    left_out: bool
    changed: bool  # by hand, for this letter


class LetterOut(BaseModel):
    company_uuid: str
    company: str
    ticked: bool
    left_out: bool
    keys: list[str]  # the passages it gets
    reasons: list[str]
    findings: list[FindingOut]
    recipient: str | None
    own_text: str | None
    state: LetterState
    needs_legal: bool
    legal_check: LegalCheck | None
    to_read: bool  # changed by hand, so the second person reads it as well
    read_by: str | None
    reply: ReplyState | None
    replied_on: str | None


class LetterText(BaseModel):
    text: str  # the whole letter


class CampaignOut(BaseModel):
    id: str
    version: int
    name: str
    kind: Kind
    year: int
    state: State
    subject: str
    common_text: str
    common_read_by: str | None
    passages: list[PassageOut]
    letters: list[LetterOut]
    may_approve: bool  # the signed-in user is a second person
    send_back_reason: str | None
    sent_on: str | None


def campaign_list(campaigns: Campaigns) -> CampaignsOut:
    """The newest first."""
    found = campaigns.all()
    with transaction(campaigns.dsn) as session:
        replied = replies(session, found)
    found.sort(key=lambda c: (c.created_at, c.id), reverse=True)
    rows = [CampaignRow(**c.model_dump(include={"id", "name", "kind", "year", "state", "sent_on"}), letters=len(c.counted),
                        answered=sum(r.state == "answered" for r in replied.get(c.id, {}).values())) for c in found]
    return CampaignsOut(campaigns=rows)


def replies_of(campaigns: Campaigns, campaign: Campaign) -> dict[str, Reply]:
    with transaction(campaigns.dsn) as session:
        return replies(session, [campaign]).get(campaign.id, {})


def campaign_page(campaigns: Campaigns, campaign_id: str, actor: Actor, only: set[str] | None = None) -> CampaignOut:
    """`only`: the companies whose letters are in the answer; None: all."""
    campaign = campaigns.get(campaign_id)
    letters, replied = campaigns.letters(campaign, only), replies_of(campaigns, campaign)
    read = letters.texts_to_read()
    shown = [_letter(letters, c, read, replied.get(c)) for c in campaign.letters if c in letters and (only is None or c in only)]
    return CampaignOut(
        **campaign.model_dump(include={"id", "version", "name", "kind", "year", "state", "common_text", "send_back_reason", "sent_on"}),
        subject=subject(campaign.kind, campaign.year), may_approve=is_second_person(campaign, actor), common_read_by=campaign.common_read.by if read[COMMON] else None,
        passages=[PassageOut(key=p.key, label=p.label, text=p.text, read_by=p.read.by if read.get(p.key) else None) for p in campaign.passages],
        letters=sorted(shown, key=lambda letter: (letter.company.lower(), letter.company_uuid)))


def one_text(campaigns: Campaigns, campaign_id: str, company: str, with_held: bool) -> LetterText:
    letters = campaigns.letters(campaigns.get(campaign_id), {company})
    if company not in letters.campaign.letters or company not in letters:
        raise DeskError(404, "Letter not found")
    return LetterText(text=letters.text(company, with_held))


def _letter(letters: Letters, company: str, read: dict[str, bool], reply: Reply | None) -> LetterOut:
    letter, facts, check = letters.campaign.letters[company], letters.facts(company), letters.legal_check(company)
    return LetterOut(
        company_uuid=company, company=facts.company, reasons=facts.reasons, state=letters.state(company),
        findings=[_finding(f, letter.edits.get(f.key)) for f in facts.findings], needs_legal=company in letters.needs_check,
        legal_check=check and LegalCheck(**check.model_dump(exclude={"of"})), to_read=company in read,
        read_by=letter.read.by if read.get(company) else None, reply=reply and reply.state, replied_on=reply and reply.replied_on,
        **letter.model_dump(include={"ticked", "left_out", "keys", "recipient", "own_text"}))


def _finding(finding: Finding, edit: FindingEdit | None) -> FindingOut:
    changed = edit.model_dump(include={"found", "request"}, exclude_none=True) if edit else {}
    return FindingOut(**{**finding.model_dump(), **changed}, left_out=bool(edit and edit.left_out), changed=bool(changed))


# --- files ---


def campaign_file(campaigns: Campaigns, campaign_id: str, fmt: FileFormat, *, each: bool, with_held: bool) -> tuple[bytes, str, str]:
    """(content, file type, name). `each` gives one file per company in a zip. Call from a worker thread."""
    campaign = campaigns.get(campaign_id)
    letters = campaigns.letters(campaign)
    counted = sorted((c for c in campaign.counted if c in letters), key=lambda c: letters.facts(c).company.lower())
    if not counted:
        raise DeskError(409, "Choose at least one company.")
    if fmt == "xlsx":
        return _xlsx(letters, counted, replies_of(campaigns, campaign)), "xlsx", campaign.name
    if campaign.names_held() and not with_held:
        raise DeskError(403, "The letters name what we hold. You may not see holdings.")
    printed = [_printed(letters, company) for company in counted]
    if not each:
        return letter_files([printed], fmt)[0], fmt, campaign.name
    return _zipped(printed, letter_files([[p] for p in printed], fmt), fmt), "zip", campaign.name


def _printed(letters: Letters, company: str) -> Letter:
    campaign = letters.campaign
    day = date.fromisoformat(campaign.sent_on) if campaign.sent_on else today()
    return Letter(company=letters.facts(company).company, recipient=campaign.letters[company].recipient, day=long_day(day),
                  subject=subject(campaign.kind, campaign.year), text=letters.text(company, with_held=True),
                  draft=campaign.state in ("draft", "in_review"))


def _zipped(printed: list[Letter], files: list[bytes], fmt: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for n, (letter, content) in enumerate(zip(printed, files, strict=True), 1):
            company = re.sub(r"[^\w .&-]", "_", letter.company)
            archive.writestr(f"{n:03d} {company}.{fmt}", content)
    return out.getvalue()


def _xlsx(letters: Letters, counted: list[str], replied: dict[str, Reply]) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Letters"
    sheet.append(["Company", "Recipient", "Reasons", "State", "Reply", "Answered on"])
    for company in counted:
        facts, reply = letters.facts(company), replied.get(company)
        state = "Sent" if letters.campaign.state == "sent" else _STATE_WORDS[letters.state(company)]
        sheet.append([csv_text(cell) for cell in (
            facts.company, letters.campaign.letters[company].recipient, "; ".join(facts.reasons), state,
            reply and _REPLY_WORDS[reply.state], reply and reply.replied_on)])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
