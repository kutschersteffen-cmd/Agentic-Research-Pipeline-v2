"""The figures an RFP answer may use (spec `rfp-live-figures`, slice 2): which figures a question is offered, and their
values from the Engagement Desk and the voting data. `arp.rfp` reaches this through the hook `register_rfp_figures`."""

from __future__ import annotations

import re
import threading
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import date

from arp.config import get_settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.desk.engagements import ENGAGEMENTS, open_engagements
from arp.domains.stewardiq.desk.escalation import STAGE_LABELS, STAGES
from arp.domains.stewardiq.desk.figures import EngagementFigures, figures
from arp.domains.stewardiq.desk.target_path import engagement_targets
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.vds_load import SOURCE as HOUSE_SOURCE
from arp.domains.stewardiq.vote_stats import VoteFilter, stats
from arp.domains.stewardiq.war_room import _rows
from arp.rfp.figures import Figure, Key, Placeholder, Row

WORDS = ("stewardship", "engage", "dialogue", "escalat", "commitment", "financed emission", "pcaf", "proxy", "vote", "voting", "agm",
         "annual general meeting", "shareholder meeting")
GROUPS = ("engagements", "contacts", "emissions", "commitments", "escalations", "votes")
MAX_YEARS, FIRST_YEAR = 3, 2000
_YEAR = r"((?:19|20)\d\d)"
_RANGES = (re.compile(rf"\b{_YEAR}\s*(?:to|-|–|until)\s*{_YEAR}\b"), re.compile(rf"\bbetween\s+{_YEAR}\s+and\s+{_YEAR}\b"))
_ANY_YEAR = re.compile(rf"\b{_YEAR}\b")
_LAST_YEAR = re.compile(r"\b(?:last|previous) year\b")
KINDS = (("call", "Calls"), ("meeting", "Meetings"), ("letter", "Letters"), ("email", "E-mails"), ("shareholder_meeting", "Shareholder meetings"))


def wants_figures(question: str) -> bool:
    low = question.casefold()
    return any(word in low for word in WORDS)


def years_of(question: str, today: date) -> list[int]:
    """The years the question names (at most the three latest, none later than today's); the current year when it names none."""
    named = {int(y) for y in _ANY_YEAR.findall(question)}
    for pattern in _RANGES:
        for a, b in pattern.findall(question):
            named |= set(range(min(int(a), int(b)), max(int(a), int(b)) + 1))
    if _LAST_YEAR.search(question.casefold()):
        named.add(today.year - 1)
    if not named:
        return [today.year]
    return sorted(y for y in named if FIRST_YEAR <= y <= today.year)[-MAX_YEARS:]


def _n(number: int) -> str:
    return f"{number:,}"


def _pct(share: float) -> str:
    return f"{share:.1f}%"


def _figure(group: str, year: int, label: str, headline: tuple[str, str], of: str | None, as_of: date, simulated: bool,
            rows: list[tuple[str, str, str]]) -> Figure:
    """`headline`: (placeholder name, value text); `rows`: (placeholder name, label, value text)."""
    name, value = headline
    placeholders = [Placeholder(name, label, value)]
    if of is not None:
        placeholders.append(Placeholder("target", f"{label}, target", of))
    placeholders += [Placeholder(n, f"{label}: {row_label}", text) for n, row_label, text in rows]
    return Figure(group=group, year=year, label=label, value=value, of=of, as_of=as_of, simulated=simulated,
                  rows=tuple(Row(row_label, text) for _, row_label, text in rows), placeholders=tuple(placeholders))


class _Run:
    """The figures of one run: a year is read once."""

    def __init__(self, today: date, holdings: bool) -> None:
        self.today, self.holdings = today, holdings
        self._lock = threading.Lock()
        self._years: dict[int, EngagementFigures] = {}
        self._made: dict[Key, Figure | None] = {}

    @property
    def dsn(self) -> str:
        return require_dsn(get_settings())

    def figure(self, key: Key) -> Figure | None:
        with self._lock:
            if key not in self._made:
                self._made[key] = self._build(*key)
            return self._made[key]

    def _year(self, year: int) -> EngagementFigures:
        if year not in self._years:
            self._years[year] = figures(self.dsn, year, self.holdings)
        return self._years[year]

    def _as_of(self, year: int) -> date:
        return self.today if year == self.today.year else date(year, 12, 31)

    def _build(self, group: str, year: int) -> Figure | None:
        if year < FIRST_YEAR or year > self.today.year:
            return None
        return getattr(self, f"_{group}")(year, self._as_of(year)) if group in GROUPS else None

    def _engagements(self, year: int, as_of: date) -> Figure | None:
        found = self._year(year).engagements
        if not found:
            return None
        with transaction(self.dsn) as session:
            names = current_names(session)
        target = engagement_targets(self.dsn, year).total  # the total of the Targets tab; none or 0 is no target
        themes = Counter(e.theme_id for e in found)
        rows = [("companies", "Companies", _n(len({e.company_uuid or e.company for e in found})))]
        rows += [(f"theme_{t}", names.get(t, t), _n(n)) for t, n in sorted(themes.items(), key=lambda kv: (-kv[1], names.get(kv[0], kv[0]).casefold()))]
        return _figure("engagements", year, "Engagements", ("count", _n(len(found))), _n(target) if target else None, as_of,
                       any(e.simulated for e in found), rows)

    def _contacts(self, year: int, as_of: date) -> Figure | None:
        counts = self._year(year).contacts
        total = sum(getattr(counts, kind) for kind, _ in KINDS)
        if not total:
            return None
        return _figure("contacts", year, "Contacts", ("count", _n(total)), None, as_of, self._year(year).contacts_simulated,
                       [(kind, label, _n(getattr(counts, kind))) for kind, label in KINDS])

    def _emissions(self, year: int, as_of: date) -> Figure | None:
        emissions = self._year(year).emissions if self.holdings else None
        last = emissions.points[-1] if emissions and emissions.points else None
        if emissions is None or last is None or last.covered_pct is None or emissions.as_of is None:
            return None
        target = None if last.target_pct is None else _pct(last.target_pct)
        return _figure("emissions", year, "Financed emissions covered", ("share", _pct(last.covered_pct)), target,
                       date.fromisoformat(emissions.as_of[:10]), emissions.simulated, [])

    def _commitments(self, year: int, as_of: date) -> Figure | None:
        if year != self.today.year:
            return None
        with transaction(self.dsn) as session:
            if not _rows(session, f"{ENGAGEMENTS} LIMIT 1"):
                return None
            overdue = [e for e in open_engagements(session)
                       if any(p.status == "open" and p.due and p.due < self.today.isoformat() for p in e.promises)]
        count = sum(p.status == "open" and bool(p.due) and p.due < self.today.isoformat() for e in overdue for p in e.promises)
        return _figure("commitments", year, "Overdue commitments", ("count", _n(count)), None, as_of, any(e.simulated for e in overdue),
                       [("companies", "Companies", _n(len({e.company_uuid or e.company for e in overdue})))])

    def _escalations(self, year: int, as_of: date) -> Figure | None:
        if year != self.today.year:
            return None
        with transaction(self.dsn) as session:
            if not _rows(session, f"{ENGAGEMENTS} LIMIT 1"):
                return None
            escalated = [e for e in open_engagements(session) if STAGES.index(e.escalation_stage) >= 1]
        per_stage = Counter(STAGES.index(e.escalation_stage) + 1 for e in escalated)
        return _figure("escalations", year, "Escalations", ("count", _n(len(escalated))), None, as_of, any(e.simulated for e in escalated),
                       [(f"stage_{n}", STAGE_LABELS[STAGES[n - 1]], _n(per_stage[n])) for n in sorted(per_stage)])

    def _votes(self, year: int, as_of: date) -> Figure | None:
        flt = VoteFilter(source=[HOUSE_SOURCE], year=[year], until=as_of)
        with transaction(self.dsn) as session:
            totals = stats(session, flt, group_by="year", limit=1)["totals"]
        voted, against = totals["voted"], totals["against_management"]
        if not voted:
            return None
        return _figure("votes", year, "Votes", ("count", _n(voted)), None, as_of, False, [
            ("meetings", "Meetings", _n(totals["meetings"])), ("against", "Against management", _n(against)),
            ("against_share", "Share against management", _pct(100 * against / voted))])


def provider(today: date, holdings: bool) -> Callable[[str, Iterable[Key]], list[Figure]]:
    """`offer(question, used)`: the figures for the question by its words and years, then those of `used` that are not in them."""
    run = _Run(today, holdings)

    def offer(question: str, used: Iterable[Key] = ()) -> list[Figure]:
        keys = [(g, y) for y in years_of(question, today) for g in GROUPS] if wants_figures(question) else []
        keys += [k for k in dict.fromkeys(used) if k not in keys]
        return [f for k in keys if (f := run.figure(k)) is not None]

    return offer
