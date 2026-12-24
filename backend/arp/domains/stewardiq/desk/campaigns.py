"""Letters to many companies (spec `engagement-desk`, slice 6): the stored campaign and what its letters look like now. What a
person does to one is `campaign_actions.py`, sending is `campaign_sending.py`.

A reader's tick and a legal check hold for the words they were given for: each keeps a digest of those words, and every change
drops the ones whose words are different now."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal, NamedTuple

from pydantic import BaseModel

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.domains.stewardiq.desk.campaign_facts import CompanyFacts, Kind, PassageText, facts_of
from arp.domains.stewardiq.desk.campaign_text import HELD, FindingEdit, LetterParts, digest, letter_text, shown_findings
from arp.domains.stewardiq.desk.engagements import LegalCheck
from arp.domains.stewardiq.desk.expectations import Expectations
from arp.domains.stewardiq.desk.legal_gate import need_check
from arp.domains.stewardiq.desk.lists import STALE, DeskError, EngagementLists

NAMESPACE = "engagement_campaigns"
COMMON = "common"
State = Literal["draft", "in_review", "approved", "sent"]
LetterState = Literal["recipient_missing", "legal", "own_text", "ready"]


class Tick(BaseModel):
    """Who read a text, and which words."""

    by: str
    of: str


class StoredCheck(LegalCheck):
    of: str


class StoredPassage(PassageText):
    read: Tick | None = None


class StoredLetter(BaseModel):
    keys: list[str]
    ticked: bool = True
    left_out: bool = False
    recipient: str | None = None
    own_text: str | None = None
    edits: dict[str, FindingEdit] = {}
    legal_check: StoredCheck | None = None
    read: Tick | None = None
    fixed: CompanyFacts | None = None  # what the record said at `Send for reading`; None while the letter follows it
    engagements: list[str] = []  # where the sent letter was logged
    address_not_valid: bool = False

    @property
    def counts(self) -> bool:
        """Only these letters are checked, read, sent and counted."""
        return self.ticked and not self.left_out

    @property
    def changed_by_hand(self) -> bool:
        return bool(self.own_text or self.edits)


class Campaign(BaseModel):
    id: str
    version: int = 1
    name: str
    kind: Kind
    year: int
    state: State = "draft"
    common_text: str
    common_read: Tick | None = None
    passages: list[StoredPassage]
    letters: dict[str, StoredLetter]  # by registry company
    created_at: str
    created_by: str
    authors: list[str]  # user ids of everyone who wrote or changed something
    send_back_reason: str | None = None
    sent_on: str | None = None

    @property
    def counted(self) -> dict[str, StoredLetter]:
        return {c: letter for c, letter in self.letters.items() if letter.counts}

    def names_held(self) -> bool:
        own = [letter.own_text or "" for letter in self.counted.values()]
        return any(HELD in text for text in (self.common_text, *(p.text for p in self.passages), *own))


class Actor(NamedTuple):
    user_id: str
    name: str
    role: str
    approves_own: bool
    sees_holdings: bool


class Letters:
    """The letters of a campaign with the facts they rest on: those of today, or those fixed for the reader. Read for a few
    companies only, it knows nothing of the others."""

    def __init__(self, campaign: Campaign, today: dict[str, CompanyFacts], needs_check: set[str]) -> None:
        self.campaign, self._today, self.needs_check = campaign, today, needs_check

    def __contains__(self, company: str) -> bool:
        """A company that left the registry, or that was not read, has no facts."""
        return self.campaign.letters[company].fixed is not None or company in self._today

    def facts(self, company: str) -> CompanyFacts:
        return self.campaign.letters[company].fixed or self._today[company]

    def parts(self, company: str) -> LetterParts:
        letter, facts = self.campaign.letters[company], self.facts(company)
        used = [(p.key, p.label, p.text) for p in self.campaign.passages if p.key in letter.keys]
        return LetterParts(kind=self.campaign.kind, common_text=self.campaign.common_text, passages=used, facts=facts, edits=letter.edits,
                           own_text=letter.own_text, signed_by=facts.lead or self.campaign.created_by)

    def text(self, company: str, with_held: bool) -> str:
        return letter_text(self.parts(company), with_held)

    def words_for_legal(self, company: str) -> str:
        """Without the amount, which changes every day and which not everybody may see."""
        return digest(self.text(company, with_held=False))

    def own_words(self, company: str) -> str:
        """What stands in this letter alone."""
        parts = self.parts(company)
        return digest(parts.own_text, *(f.model_dump_json() for f in shown_findings(parts)))

    def legal_check(self, company: str) -> StoredCheck | None:
        check = self.campaign.letters[company].legal_check
        return check if check and check.of == self.words_for_legal(company) else None

    def state(self, company: str) -> LetterState:
        letter = self.campaign.letters[company]
        if not letter.recipient:
            return "recipient_missing"
        if company in self.needs_check and not self.legal_check(company):
            return "legal"
        parts = self.parts(company)
        if not parts.own_text and (not shown_findings(parts) or any(not text.strip() for _, _, text in parts.passages)):
            return "own_text"
        return "ready"

    def texts_to_read(self) -> dict[str, bool]:
        """Every text the second person reads once -> whether it is read: the common text, each passage a letter uses, and each
        letter changed by hand."""
        counted, c = self.campaign.counted, self.campaign
        used = {key for letter in counted.values() for key in letter.keys}
        return {
            COMMON: _holds(c.common_read, digest(c.common_text)),
            **{p.key: _holds(p.read, digest(p.text)) for p in c.passages if p.key in used and p.text.strip()},
            **{company: _holds(letter.read, self.own_words(company)) for company, letter in counted.items() if letter.changed_by_hand and company in self}}

    def drop_outdated_marks(self) -> None:
        c = self.campaign
        if not _holds(c.common_read, digest(c.common_text)):
            c.common_read = None
        for passage in c.passages:
            if not _holds(passage.read, digest(passage.text)):
                passage.read = None
        for company, letter in c.letters.items():
            if company in self:
                letter.legal_check = self.legal_check(company)
                letter.read = letter.read if _holds(letter.read, self.own_words(company)) else None


def _holds(tick: Tick | None, words: str) -> bool:
    return tick is not None and tick.of == words


class Campaigns:
    """The stored campaigns, one document each."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def all(self) -> list[Campaign]:
        return [Campaign.model_validate(doc) for _, doc in self._repo.list_items()]

    def get(self, campaign_id: str) -> Campaign:
        return _present(self._repo.get(campaign_id))

    def add(self, campaign: Campaign) -> None:
        self._repo.put(campaign.id, campaign.model_dump(mode="json"))

    def letters(self, campaign: Campaign, only: set[str] | None = None) -> Letters:
        """`only`: the companies whose letters the caller looks at; there can be thousands of others."""
        wanted = {c: letter for c, letter in campaign.letters.items() if only is None or c in only}
        following = {c: letter.keys for c, letter in wanted.items() if letter.fixed is None}
        expectations = Expectations(self.dsn).all() if following and campaign.kind == "themes" else []
        lst = EngagementLists(self.dsn).get(campaign.year)
        with transaction(self.dsn) as session:
            today = facts_of(session, campaign.kind, campaign.year, following, lst=lst, expectations=expectations) if following else {}
            return Letters(campaign, today, need_check(session, wanted))

    def change(self, campaign_id: str, version: int | None, apply: Callable[[Letters], None], only: set[str] | None = None) -> Campaign:
        """Runs `apply` on the stored campaign; an error in it stores nothing. `version` is the one the caller saw, None: only the
        state counts. `only` as in `letters`."""

        def updated(doc: dict | None) -> dict:
            campaign = _present(doc)
            if version is not None and campaign.version != version:
                raise DeskError(409, STALE)
            apply(self.letters(campaign, only))
            campaign.version += 1
            return campaign.model_dump(mode="json")

        return Campaign.model_validate(self._repo.update(campaign_id, updated))


def _present(doc: dict | None) -> Campaign:
    if doc is None:
        raise DeskError(404, "Letters not found")
    return Campaign.model_validate(doc)
