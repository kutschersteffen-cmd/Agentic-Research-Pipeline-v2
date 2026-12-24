"""The reports and letters on Today (spec `today-categories`): drafts of reports with open points, and letters that wait to be
read or for their legal check."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

from arp.domains.stewardiq.desk.campaigns import Actor, Campaign
from arp.domains.stewardiq.desk.engagements import OpenEngagement
from arp.domains.stewardiq.desk.reports import Reports
from arp.domains.stewardiq.desk.today_letters import SentBack, WaitingLetter, letters_waiting
from arp.domains.stewardiq.desk.today_lines import ACTIONS, WaitingLine, line_of


def report_lines(dsn: str, actor: Actor, mine: bool, on: date) -> Iterator[WaitingLine]:
    """`mine` keeps what this person wrote on. A draft whose day has passed is a missed timeline."""
    for r in Reports(dsn, actor.sees_holdings).all():
        if not r.open_points or (mine and actor.name not in r.authors):
            continue
        late = (on - date.fromisoformat(r.due)).days if r.due else 0
        yield WaitingLine(
            category="missed" if late > 0 else "approvals", kind="report", action=ACTIONS["report"], company_uuid=None, company=r.title, engagement_id=None,
            report_id=r.id, text="1 point is open" if r.open_points == 1 else f"{r.open_points} points are open", due=r.due, days=late if late > 0 else None)


def letter_lines(dsn: str, everyones: list[OpenEngagement], own: set[str], actor: Actor, sent_back: SentBack) -> Iterator[WaitingLine]:
    """Letters go to who may read them, also when a colleague leads the engagement; a legal check to who leads it,
    so `own` holds the ids of the engagements to show."""
    for w in letters_waiting(dsn, everyones, actor, sent_back):
        if w.kind == "letter" or w.about.engagement_id in own:
            yield _letter_line(w)


def _letter_line(w: WaitingLetter) -> WaitingLine:
    if isinstance(w.about, Campaign):
        return WaitingLine(category="approvals", kind=w.kind, action=ACTIONS[w.kind], company_uuid=None, company=w.about.name, engagement_id=None,
                           campaign_id=w.about.id, text=w.text)
    return line_of(w.about, "approvals", w.kind, w.text)
