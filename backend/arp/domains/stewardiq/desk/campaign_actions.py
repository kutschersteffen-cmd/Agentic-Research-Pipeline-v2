"""What a person does to a campaign of letters before it is sent (spec `engagement-desk`, slice 6): start it, change it, record a
legal check, send it for reading, read, approve, send back and remind."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field

from arp.db.session import transaction
from arp.domains.data_hub.public import HeldOn
from arp.domains.stewardiq.desk.campaign_facts import Kind, passages, recipients
from arp.domains.stewardiq.desk.campaign_text import FindingEdit, common_start, digest
from arp.domains.stewardiq.desk.campaigns import (
    COMMON,
    Actor,
    Campaign,
    Campaigns,
    Letters,
    StoredCheck,
    StoredLetter,
    StoredPassage,
    Tick,
)
from arp.domains.stewardiq.desk.engagement_actions import JointCheckIn, OptionalText, Text
from arp.domains.stewardiq.desk.expectations import Expectations
from arp.domains.stewardiq.desk.lists import DeskError, EngagementLists
from arp.domains.stewardiq.rbac import ApprovalRefused, check_approval
from arp.reporting.letters import long_day
from arp.schemas.common import new_id, now_iso
from arp.stewardship.drafting import LEGAL_FIRST

NOT_READY = "Some letters are not ready."
WORDS_OF_STATE = {"draft": "a draft", "in_review": "with the reader", "approved": "approved", "sent": "sent"}


class NewCampaign(BaseModel):
    name: Text
    kind: Kind
    year: Annotated[int, Field(ge=2000, le=2100)]


class PassageIn(BaseModel):
    key: str
    text: str


class FindingIn(BaseModel):
    """Only the fields that are sent change; null brings the words of the record back."""

    key: str
    found: OptionalText = None
    request: OptionalText = None
    left_out: bool = False


class LetterIn(BaseModel):
    """Only the fields that are sent change."""

    company_uuid: str
    ticked: bool = True
    left_out: bool = False
    recipient: OptionalText = None
    own_text: OptionalText = None
    findings: list[FindingIn] = []


class EditCampaign(BaseModel):
    version: int
    name: Text | None = None
    common_text: Text | None = None
    passages: list[PassageIn] = []
    letters: list[LetterIn] = []


class CompanyLegalCheck(JointCheckIn):
    version: int
    company_uuid: str


class VersionIn(BaseModel):
    version: int


class ReadIn(VersionIn):
    parts: Annotated[list[str], Field(min_length=1)]


class CampaignSendBack(BaseModel):
    reason: Text


def need_state(campaign: Campaign, *states: str) -> None:
    if campaign.state not in states:
        raise DeskError(409, f"These letters are {WORDS_OF_STATE[campaign.state]}.")


def is_second_person(campaign: Campaign, actor: Actor) -> bool:
    try:
        _need_second_person(campaign, actor)
    except DeskError:
        return False
    return True


def _need_second_person(campaign: Campaign, actor: Actor) -> None:
    try:
        check_approval(authors=campaign.authors, approver_id=actor.user_id, approver_role=actor.role, action="approving letters",
                       approves_own=actor.approves_own)
    except ApprovalRefused as refused:
        raise DeskError(403, str(refused)) from refused


class CampaignDesk:
    """The campaigns a user works on."""

    def __init__(self, dsn: str, actor: Actor) -> None:
        self.dsn, self.actor = dsn, actor
        self.campaigns = Campaigns(dsn)

    def start(self, new: NewCampaign) -> str:
        lst, expectations = EngagementLists(self.dsn).get(new.year), Expectations(self.dsn).all()
        with transaction(self.dsn) as session:
            found = recipients(session, new.kind, new.year, lst)
            keys = list(dict.fromkeys(key for r in found for key in r.keys))
            texts = passages(session, new.kind, keys, expectations)
        if not found:
            raise DeskError(422, f"We did not vote against management in {new.year}." if new.kind == "votes"
                            else f"The engagement list {new.year} has no company.")
        campaign = Campaign(
            id=new_id("cpg"), **new.model_dump(), common_text=common_start(new.kind), created_at=now_iso(),
            created_by=self.actor.name, authors=[self.actor.user_id], passages=[StoredPassage(**text.model_dump()) for text in texts],
            letters={r.company_uuid: StoredLetter(keys=r.keys, ticked=r.ticked) for r in found})
        self.campaigns.add(campaign)
        return campaign.id

    def edit(self, campaign_id: str, body: EditCampaign) -> set[str] | None:
        """Any change brings the campaign back to draft, where the letters follow the record again. Gives the companies whose
        letters it can have changed; None: all."""
        named = {change.company_uuid for change in body.letters}
        whole = body.common_text is not None or bool(body.passages)

        def apply(letters: Letters) -> None:
            nonlocal whole
            campaign = letters.campaign
            whole = whole or campaign.state != "draft"
            need_state(campaign, "draft", "in_review", "approved")
            before = campaign.model_dump()
            campaign.name = body.name or campaign.name
            campaign.common_text = body.common_text or campaign.common_text
            for passage in body.passages:
                _passage(campaign, passage.key).text = passage.text.strip()
            for change in body.letters:
                _change_letter(letters, change)
            if campaign.model_dump() == before:
                return
            if self.actor.user_id not in campaign.authors:
                campaign.authors.append(self.actor.user_id)
            self._back_to_draft(letters)

        self.campaigns.change(campaign_id, body.version, apply, None if whole else named)
        return None if whole else named

    def _back_to_draft(self, letters: Letters) -> None:
        campaign = letters.campaign
        if campaign.state != "draft":
            campaign.state = "draft"
            for letter in campaign.letters.values():
                letter.fixed = None
            letters = self.campaigns.letters(campaign)
        letters.drop_outdated_marks()

    def record_check(self, campaign_id: str, body: CompanyLegalCheck) -> set[str]:
        def apply(letters: Letters) -> None:
            need_state(letters.campaign, "draft", "in_review", "approved")
            _letter(letters, body.company_uuid).legal_check = StoredCheck(
                checked_by=body.checked_by, checked_on=body.checked_on.isoformat(), note=body.note, of=letters.words_for_legal(body.company_uuid))

        self.campaigns.change(campaign_id, body.version, apply, {body.company_uuid})
        return {body.company_uuid}

    def send_for_reading(self, campaign_id: str, version: int, held: HeldOn | None) -> None:
        """From here on every letter keeps the facts it has now, so nobody approves something else than what was read."""

        def apply(letters: Letters) -> None:
            campaign = letters.campaign
            need_state(campaign, "draft")
            need_ready(letters)
            amounts = _amounts(letters, held) if campaign.names_held() else {}
            letters.drop_outdated_marks()
            for company, letter in campaign.letters.items():
                if company in letters:
                    letter.fixed = letters.facts(company).model_copy(update={"held_eur": amounts.get(company)})
            campaign.state, campaign.send_back_reason = "in_review", None

        self.campaigns.change(campaign_id, version, apply)

    def read(self, campaign_id: str, body: ReadIn) -> set[str]:
        def apply(letters: Letters) -> None:
            _need_second_person(letters.campaign, self.actor)
            need_state(letters.campaign, "in_review")
            for part in body.parts:
                _tick(letters, part, self.actor.name)

        self.campaigns.change(campaign_id, body.version, apply, {*body.parts})
        return {*body.parts}

    def approve(self, campaign_id: str, version: int) -> None:
        def apply(letters: Letters) -> None:
            _need_second_person(letters.campaign, self.actor)
            need_state(letters.campaign, "in_review")
            need_ready(letters)
            if not all(letters.texts_to_read().values()):
                raise DeskError(409, "Read every text first.")
            letters.campaign.state = "approved"

        self.campaigns.change(campaign_id, version, apply)

    def send_back(self, campaign_id: str, body: CampaignSendBack) -> None:
        def apply(letters: Letters) -> None:
            _need_second_person(letters.campaign, self.actor)
            need_state(letters.campaign, "in_review")
            letters.campaign.send_back_reason = body.reason
            self._back_to_draft(letters)

        self.campaigns.change(campaign_id, None, apply)

    def remind(self, campaign_id: str, waiting: list[str]) -> str:
        """A new campaign to the companies that have not answered, with the words of the first letters."""
        first = self.campaigns.get(campaign_id)
        need_state(first, "sent")
        if not waiting:
            raise DeskError(409, "Nobody is waiting for a reminder.")
        again = first.model_copy(deep=True, update={
            "id": new_id("cpg"), "version": 1, "name": f"Reminder: {first.name.removeprefix('Reminder: ')}", "state": "draft", "sent_on": None,
            "common_text": f"We wrote to you on {long_day(date.fromisoformat(first.sent_on))} and have not received an answer yet.\n\n{first.common_text}",
            "common_read": None, "created_at": now_iso(), "created_by": self.actor.name, "authors": [self.actor.user_id],
            "passages": [StoredPassage(**p.model_dump(exclude={"read"})) for p in first.passages],
            "letters": {c: StoredLetter(**first.letters[c].model_dump(include={"keys", "recipient", "own_text", "edits"})) for c in waiting}})
        self.campaigns.add(again)
        return again.id


def need_ready(letters: Letters) -> None:
    counted = letters.campaign.counted
    if not counted:
        raise DeskError(409, "Choose at least one company.")
    states = {letters.state(c) if c in letters else "recipient_missing" for c in counted}
    if letters.campaign.state != "draft" and "legal" in states:
        raise DeskError(409, LEGAL_FIRST)
    if states != {"ready"}:
        raise DeskError(409, NOT_READY)


def _amounts(letters: Letters, held: HeldOn | None) -> dict[str, float]:
    if held is None:
        raise DeskError(422, "The text names what we hold. You may not see holdings: take {held} out or ask a colleague.")
    amounts = {c: held.companies[c].held_eur for c in letters.campaign.counted if c in held.companies}
    if missing := [c for c in letters.campaign.counted if not amounts.get(c)]:
        raise DeskError(422, f"We hold nothing of {letters.facts(missing[0]).company} today. Take {{held}} out of the text or leave the letter out.")
    return amounts


def _passage(campaign: Campaign, key: str) -> StoredPassage:
    if found := next((p for p in campaign.passages if p.key == key), None):
        return found
    raise DeskError(422, f"Unknown passage {key}")


def _letter(letters: Letters, company: str) -> StoredLetter:
    if company not in letters.campaign.letters or company not in letters:
        raise DeskError(422, f"Unknown company {company}")
    return letters.campaign.letters[company]


def _change_letter(letters: Letters, change: LetterIn) -> None:
    letter = _letter(letters, change.company_uuid)
    for field in change.model_fields_set & {"ticked", "left_out", "recipient", "own_text"}:
        setattr(letter, field, getattr(change, field))
    known = {f.key for f in letters.facts(change.company_uuid).findings}
    for finding in change.findings:
        if finding.key not in known:
            raise DeskError(422, f"Unknown finding {finding.key}")
        edit = letter.edits.get(finding.key, FindingEdit()).model_copy(update=finding.model_dump(include=finding.model_fields_set - {"key"}))
        if edit == FindingEdit():
            letter.edits.pop(finding.key, None)
        else:
            letter.edits[finding.key] = edit


def _tick(letters: Letters, part: str, by: str) -> None:
    campaign = letters.campaign
    if part == COMMON:
        campaign.common_read = Tick(by=by, of=digest(campaign.common_text))
    elif part in campaign.letters:
        _letter(letters, part).read = Tick(by=by, of=letters.own_words(part))
    else:
        passage = _passage(campaign, part)
        passage.read = Tick(by=by, of=digest(passage.text))
