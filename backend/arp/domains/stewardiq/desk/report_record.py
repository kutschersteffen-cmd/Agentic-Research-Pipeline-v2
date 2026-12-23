"""What the record says for a report of the desk (spec `engagement-desk`, slice 8): its figures, and a sentence or a list for
each section that can be filled from engagements, promises and results. No model takes part."""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import NamedTuple

from pydantic import BaseModel, field_validator

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.domains.data_hub.public import held_companies
from arp.domains.stewardiq.case_studies.store import NAMESPACE as CASE_STUDIES
from arp.domains.stewardiq.company_stewardship import STEPS
from arp.domains.stewardiq.desk.engagements import ENGAGEMENTS, OpenEngagement, open_engagements, today
from arp.domains.stewardiq.desk.figures import FigureEngagement, days_of, figures
from arp.domains.stewardiq.desk.record import contacts_in, contacts_of, objectives_of
from arp.domains.stewardiq.desk.theme_texts import ThemeText, theme_texts
from arp.domains.stewardiq.war_room import _rows

FOCUS_SHOWN = 2
NAMED = "named"
# what happened: said of a company by name, and counted over the companies that may not be named
_SAID = {
    "goal": ("goal not reached", "goal was not reached", "goals were not reached"),
    "promise": ("a promise is open", "promise is open", "promises are open"),
    "step": ("our next step is planned", "next step is planned", "next steps are planned"),
}


class Share(BaseModel):
    n: int
    of: int
    pct: float | None  # null when `of` is 0


class ReportFigures(BaseModel):
    """Engagements with an answered contact in the year, as everywhere on the desk."""

    entities: int
    engagements: int
    by_pillar: dict[str, int]
    with_goal_and_contacts: Share  # a goal and more than one contact in the year
    steps: dict[str, int]  # how many engagements with a goal got at least this far
    escalated: int
    goals_reached: int

    @field_validator("steps")
    @classmethod
    def _in_order(cls, steps: dict[str, int]) -> dict[str, int]:
        """A frozen report comes back from the database with its keys in another order."""
        return {step: steps[step] for step in STEPS if step in steps}


class ReportRecord(NamedTuple):
    figures: ReportFigures
    texts: dict[str, str | None]  # by section key; None when the record says nothing


class _Scope(NamedTuple):
    year: int
    in_year: list[FigureEngagement]
    open_now: list[OpenEngagement]
    themes: dict[str, ThemeText]
    reasons: dict[str, str]  # what changed, by engagement, as written when it was closed
    may_name: set[str] | None  # the engagements whose company may be named; None is all of them


def report_record(dsn: str, year: int, portfolio_ids: list[str], only_allowed_names: bool) -> ReportRecord:
    """`portfolio_ids` keeps the companies these portfolios held at the end of any month of the year; empty is every company."""
    counted = figures(dsn, year, sees_holdings=False)
    held = _held_in(dsn, year, portfolio_ids) if portfolio_ids else None
    in_year = [e for e in counted.engagements if held is None or e.company_uuid in held]
    ids = [e.engagement_id for e in in_year]
    with transaction(dsn) as session:
        contacts, objectives = contacts_of(session, ids), objectives_of(session, ids)
        closed = _rows(session, f"{ENGAGEMENTS} WHERE e.engagement_id IN :ids", ids=ids) if ids else []
        scope = _Scope(
            year, in_year, [e for e in open_engagements(session) if held is None or e.company_uuid in held], theme_texts(session).themes,
            {r["engagement_id"]: ((r["more"] or {}).get("result") or {}).get("what_changed") for r in closed},
            _named_engagements(dsn) if only_allowed_names else None)
    several = [i for i in ids if objectives[i] and contacts_in([c for c in contacts[i] if c.kind != "other"], year) > 1]
    numbers = _figures(scope, len(several))
    listed = len(counted.list), sum(c.state == "engaged" for c in counted.list)
    return ReportRecord(numbers, _texts(scope, numbers, listed, bool(portfolio_ids)))


def _held_in(dsn: str, year: int, portfolio_ids: list[str]) -> set[str]:
    return {c for on in held_companies(dsn, days_of(year, today()), portfolio_ids).values() for c in on.companies}


def _named_engagements(dsn: str) -> set[str]:
    return {key for key, doc in JsonDocumentRepo(dsn, CASE_STUDIES).list_items() if doc.get("naming") == NAMED}


def _figures(scope: _Scope, with_goal_and_contacts: int) -> ReportFigures:
    total = len(scope.in_year)
    pillars = Counter(scope.themes[e.theme_id].pillar or "none" for e in scope.in_year)
    return ReportFigures(
        entities=len({e.company_uuid or e.company for e in scope.in_year}), engagements=total,
        by_pillar={p: pillars[p] for p in ("E", "S", "G", "none")},
        with_goal_and_contacts=Share(n=with_goal_and_contacts, of=total, pct=round(100 * with_goal_and_contacts / total, 1) if total else None),
        steps={step: sum(e.step is not None and STEPS.index(e.step) >= at for e in scope.in_year) for at, step in enumerate(STEPS)},
        escalated=sum(bool(e.escalation) for e in scope.in_year), goals_reached=sum(e.result == "reached" for e in scope.in_year))


def _texts(scope: _Scope, numbers: ReportFigures, listed: tuple[int, int], in_portfolios: bool) -> dict[str, str | None]:
    summary, focus = _summary(scope, numbers, in_portfolios), _focus(scope)
    return {
        "summary": summary, "focus": focus, "not_succeeded": _not_succeeded(scope), "next": _next(scope),
        "principle_3": " ".join(t for t in (summary, focus if scope.in_year else None, _list_text(scope.year, *listed), _escalated(numbers.escalated)) if t),
    }


def _summary(scope: _Scope, numbers: ReportFigures, in_portfolios: bool) -> str:
    where = " in these portfolios" if in_portfolios else ""
    if not numbers.engagements:
        return f"No engagement{where} had an answer in {scope.year}."
    goals = sum(e.result not in ("information", "no_goal") for e in scope.in_year)
    return (f"In {scope.year} we held {_count(numbers.engagements, 'engagement')} with {_count(numbers.entities, 'company', 'companies')}{where}. "
            f"{goals} had a goal. {_count(numbers.goals_reached, 'goal was', 'goals were')} reached.")


def _focus(scope: _Scope) -> str:
    most = Counter(scope.themes[e.theme_id].name for e in scope.in_year).most_common(FOCUS_SHOWN)
    return f"Most engagements were on {' and '.join(f'{name} ({n})' for name, n in most)}." if most else "No theme stood out."


def _list_text(year: int, listed: int, engaged: int) -> str | None:
    return f"The engagement list {year} names {_count(listed, 'company', 'companies')}. {engaged} of them were engaged." if listed else None


def _escalated(n: int) -> str:
    return f"{_count(n, 'engagement was', 'engagements were')} escalated." if n else "No engagement was escalated."


def _not_succeeded(scope: _Scope) -> str | None:
    return _told(scope, [_Said(e, "goal", scope.reasons.get(e.engagement_id)) for e in scope.in_year if e.result == "not_reached"])


def _next(scope: _Scope) -> str | None:
    """What is open today; for a past year only of the engagements it reports on."""
    reported = {e.engagement_id for e in scope.in_year}
    said = []
    for e in scope.open_now:
        if scope.year >= today().year or e.engagement_id in reported:
            said += [_Said(e, "promise", p.text, p.due) for p in e.promises if p.status == "open"]
            said += [_Said(e, "step", e.next_step.text, e.next_step.due)] if e.next_step else []
    return _told(scope, said)


class _Said(NamedTuple):
    engagement: FigureEngagement | OpenEngagement
    what: str  # a key of _SAID
    text: str | None
    due: str | None = None


def _told(scope: _Scope, said: list[_Said]) -> str | None:
    """One line on each company that may be named. The others are counted by theme, without words of the record, because
    those may name them."""
    lines, counted = [], Counter()
    for e, what, text, due in said:
        theme = scope.themes[e.theme_id].name
        if scope.may_name is not None and e.engagement_id not in scope.may_name:
            counted[theme, what] += 1
        else:
            words, until = f", “{text}”" if text else "", f", due {_day(due)}" if due else ""
            lines.append(f"{e.company}, {theme}: {_SAID[what][0]}{words}{until}.")
    lines += [f"{theme}: {_count(n, *_SAID[what][1:])}." for (theme, what), n in sorted(counted.items())]
    return "\n".join(lines) or None


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _day(iso: str) -> str:
    on = date.fromisoformat(iso)
    return f"{on.day} {on:%b %Y}"
