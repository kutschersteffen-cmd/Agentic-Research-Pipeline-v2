"""`Mark as sent` for a campaign of letters and the replies to it (spec `engagement-desk`, slice 6). A person sends the letters;
ARP only notes them as contacts and looks for the answers in the record."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Literal, NamedTuple
from uuid import UUID

from sqlalchemy.orm import Session

from arp.db.postgres_models import StwEngagementModel
from arp.db.session import transaction
from arp.domains.stewardiq.contact_log import ContactIn, DatedText, log_contact
from arp.domains.stewardiq.desk.campaign_actions import need_ready, need_state
from arp.domains.stewardiq.desk.campaign_text import subject
from arp.domains.stewardiq.desk.campaigns import Campaign, Campaigns, Letters
from arp.domains.stewardiq.desk.desk_settings import desk_settings
from arp.domains.stewardiq.desk.engagement_actions import Desk
from arp.domains.stewardiq.desk.engagements import open_on_theme, today
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.record import contacts_of
from arp.domains.stewardiq.desk.voting_guidelines import theme_of_issue
from arp.domains.stewardiq.war_room import _rows

ReplyState = Literal["waiting", "answered", "address_not_valid"]
CHECK_REPLY = "Check for a reply"


class Reply(NamedTuple):
    state: ReplyState
    replied_on: str | None = None


def mark_sent(campaigns: Campaigns, desk: Desk, campaign_id: str, sent_on: date) -> None:
    """Every letter becomes one contact on the open engagement of each theme it names. Called again after an error, it logs
    only what is missing."""
    if sent_on > today():
        raise DeskError(422, "The day of sending cannot be in the future.")
    with transaction(campaigns.dsn) as session:
        due = sent_on + timedelta(days=desk_settings(session).no_reply_days)

    def apply(letters: Letters) -> None:
        campaign = letters.campaign
        need_state(campaign, "approved")
        need_ready(letters)
        for company in campaign.counted:
            _log_letter(letters, desk, company, sent_on, due)
        campaign.state, campaign.sent_on = "sent", sent_on.isoformat()

    campaigns.change(campaign_id, None, apply)


def _log_letter(letters: Letters, desk: Desk, company: str, sent_on: date, due: date) -> None:
    campaign, letter, facts = letters.campaign, letters.campaign.letters[company], letters.facts(company)
    shared_id, title = f"{campaign.id}-{company}", subject(campaign.kind, campaign.year)
    for theme_id in _themes(campaign, letter.keys):
        company_id, engagement_id = _engagement(desk, company, theme_id, facts.lead or desk.by, f"With the letters {campaign.name}")
        if not _logged(desk.store.dsn, engagement_id, shared_id):
            log_contact(desk.store, company_id, ContactIn(
                engagement_id=engagement_id, kind="letter", date=sent_on, title=title, summary="\n".join(facts.reasons) or title,
                with_whom=letter.recipient, sent_text=letters.text(company, with_held=False), shared_id=shared_id,
                next_step=DatedText(text=CHECK_REPLY, due=due)), desk.by)
        letter.engagements.append(engagement_id)


def _engagement(desk: Desk, company_uuid: str, theme_id: str, lead: str, why: str) -> tuple[str, str]:
    """(company id, engagement id) of the open engagement on the theme. Without one it is started, with no goal yet."""
    with desk.company(UUID(company_uuid)) as company:
        if found := open_on_theme(company.session, company_uuid, theme_id):
            return company.session.get(StwEngagementModel, found).company_id, found
        engagement = desk.start_on(company, theme_id, lead)
        engagement.log("started", "Engagement started", why)
        return engagement.ids


def _themes(campaign: Campaign, keys: list[str]) -> list[str]:
    """The themes a letter names, each once; a guideline without a theme of its own is one of governance."""
    if campaign.kind == "themes":
        return keys
    return list(dict.fromkeys(theme_of_issue(key) or "corporate_governance" for key in keys))


def _logged(dsn: str, engagement_id: str, shared_id: str) -> bool:
    with transaction(dsn) as session:
        return bool(_rows(session, """
            SELECT 1 FROM stw_activities WHERE engagement_id = :e AND extension_metadata -> 'contact' ->> 'shared_id' = :s""",
            e=engagement_id, s=shared_id))


def replies(session: Session, campaigns: Iterable[Campaign]) -> dict[str, dict[str, Reply]]:
    """Campaign id -> company -> its reply, for the sent ones: the first answered contact on one of the letter's engagements."""
    sent = [c for c in campaigns if c.state == "sent"]
    contacts = contacts_of(session, sorted({e for c in sent for letter in c.counted.values() for e in letter.engagements}))
    out = {}
    for c in sent:
        out[c.id] = {}
        for company, letter in c.counted.items():
            days = [k.day for e in letter.engagements for k in contacts.get(e, ()) if k.answered and k.day >= c.sent_on and k.kind != "other"]
            out[c.id][company] = Reply("answered", min(days)) if days else Reply("address_not_valid" if letter.address_not_valid else "waiting")
    return out


def set_reply(campaigns: Campaigns, campaign_id: str, company: str, reply: Literal["address_not_valid", "waiting"]) -> None:
    def apply(letters: Letters) -> None:
        need_state(letters.campaign, "sent")
        if company not in letters.campaign.counted:
            raise DeskError(422, f"Unknown company {company}")
        letters.campaign.letters[company].address_not_valid = reply == "address_not_valid"

    campaigns.change(campaign_id, None, apply, {company})
