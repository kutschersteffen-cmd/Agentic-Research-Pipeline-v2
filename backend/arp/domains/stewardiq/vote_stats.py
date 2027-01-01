"""One query module for voting analytics over the voting store `vote_*` (spec one-voting-store, slice 2).

The unit is a ballot item. An item is *voted* when it has a decision and *against management* when any of its decisions
is. `against_pct` = items against management / all items, two decimals. Every route of the analytics screen selects
items through `selected_items`, so the same filters give the same items in the stats, the list and the export.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any, NamedTuple

from sqlalchemy import (
    ColumnElement,
    Date,
    Integer,
    Numeric,
    Result,
    Text,
    and_,
    any_,
    case,
    cast,
    distinct,
    exists,
    func,
    literal,
    null,
    or_,
    select,
    text,
    union_all,
)
from sqlalchemy.dialects.postgresql import ARRAY, array, distinct_on
from sqlalchemy.orm import Session, aliased

from arp.db.models import Company
from arp.db.postgres_models import (
    StwCompanyModel,
    VoteDecisionModel,
    VoteFundModel,
    VoteItemModel,
    VoteMeetingFundModel,
    VoteMeetingModel,
)
from arp.domains.stewardiq.vds_load import SOURCE as HOUSE_SOURCE
from arp.domains.stewardiq.vote_labels import FILING_SOURCE, issue, label

UNKNOWN = "Unknown"
ALL_SOURCES = "all"  # the value of the source filter that reads our own votes and the filed ones
REGIONS = {
    "Europe (ex-UK)": ("DE", "FR", "IT", "CH", "NL", "ES", "SE", "FI", "DK", "NO", "BE", "AT", "IE", "PL", "PT", "LU"),
    "United Kingdom": ("GB", "JE", "GG"),
    "North America": ("US", "CA", "BM"),
    "Asia-Pacific (Dev.)": ("JP", "AU", "SG", "HK", "NZ", "KR", "TW"),
}  # any other country is "Emerging Markets", none is "Unknown"
GROUPS = ("year", "category", "country", "region", "sector", "company", "source", "proponent")
OTHER = "Other"  # the second groups a split leaves out
MIN_VOTED_FOR_RANKING = 5
EXPORT_LIMIT = 250_000

_I, _M, _C, _S, _D = VoteItemModel, VoteMeetingModel, Company, StwCompanyModel, VoteDecisionModel
# the decisions of an item folded into two facts
_FACTS = (
    select(_D.item_id, func.bool_or(func.coalesce(_D.against_management, False)).label("against"))
    .group_by(_D.item_id)
    .subquery("facts")
)
# the vote and reason of the decision with the greatest decision_id
_LATEST = select(_D.item_id, _D.vote, _D.rationale).ext(distinct_on(_D.item_id)).order_by(_D.item_id, _D.decision_id.desc()).subquery("latest")
_company = func.coalesce(func.nullif(_C.name, ""), func.nullif(_M.issuer_name, ""), UNKNOWN)
_isin = func.nullif(_M.isin, "")
_C2, _M2 = aliased(Company), aliased(VoteMeetingModel)
_name = func.coalesce(func.nullif(_C2.name, ""), _M2.issuer_name)
# the ISIN of a company name, for its meetings that were stored without one; a name with two ISINs is left out
_ISIN_OF = (
    select(_name.label("name"), func.min(_M2.isin).label("isin"))
    .select_from(_M2).outerjoin(_C2, _C2.id == _M2.company_uuid)
    .where(_M2.isin != "").group_by(_name).having(func.count(distinct(_M2.isin)) == 1)
    .subquery("isin_of")
)  # fmt: skip
_country = func.coalesce(func.nullif(_M.country, ""), func.nullif(func.upper(func.substr(_M.isin, 1, 2)), ""), UNKNOWN)
_sector = func.coalesce(func.nullif(_C.sector, ""), func.nullif(_S.sector, ""), UNKNOWN)
_proponent = func.coalesce(func.nullif(_I.proponent, ""), UNKNOWN)
_year = cast(func.extract("year", func.timezone("UTC", _M.meeting_date)), Integer)
_month = cast(func.extract("month", func.timezone("UTC", _M.meeting_date)), Integer)
_region = case(
    *[(_country.in_(codes), name) for name, codes in REGIONS.items()],
    (_country == UNKNOWN, UNKNOWN),
    else_="Emerging Markets",
)
_categories = case((func.coalesce(func.cardinality(_I.categories), 0) == 0, array([UNKNOWN])), else_=_I.categories)
_against = func.coalesce(_FACTS.c.against, False)
_KEYS = {"year": _year, "country": _country, "region": _region, "sector": _sector, "company": _company, "source": _M.source, "proponent": _proponent}


@dataclass
class VoteFilter:
    """Values of one filter are OR-ed, different filters AND-ed. `company` takes names and ISINs."""

    year: list[int] = field(default_factory=list)
    company: list[str] = field(default_factory=list)
    category: list[str] = field(default_factory=list)
    country: list[str] = field(default_factory=list)
    region: list[str] = field(default_factory=list)
    sector: list[str] = field(default_factory=list)
    source: list[str] = field(default_factory=list)
    proponent: list[str] = field(default_factory=list)
    fund: list[str] = field(default_factory=list)  # `<customer_id>:<FundID>`
    legal_entity: list[str] = field(default_factory=list)  # a fund family name
    against_only: bool = False
    q: str | None = None
    name: str | None = None  # company picker: companies whose name contains it
    month: list[int] = field(default_factory=list)
    vote: list[str] = field(default_factory=list)
    meeting_type: list[str] = field(default_factory=list)
    item_ids: list[str] | None = None  # the items with the labels asked for (`vote_index.matching_items`); None: every item
    without_filing: bool = False  # leave out the filed votes of the index fund (`both_sources_stored`)
    until: date | None = None  # only meetings dated on or before this day (UTC)

    def conditions(self) -> list:
        out = [
            expr.in_(values)
            for expr, values in (
                (_year, self.year), (_month, self.month), (_country, self.country), (_region, self.region), (_sector, self.sector),
                (_M.source, self.source), (_proponent, self.proponent), (_M.meeting_type, self.meeting_type),
            )
            if values
        ]  # fmt: skip
        if self.vote:  # read as a set: looked up item by item it took over 8 s
            out.append(_I.item_id.in_(select(_LATEST.c.item_id).where(_LATEST.c.vote.in_(self.vote))))
        if self.company:
            other_names = _company.in_(select(_ISIN_OF.c.name).where(_ISIN_OF.c.isin.in_(self.company)))
            out.append(or_(_company.in_(self.company), _M.isin.in_(self.company), and_(_isin.is_(None), other_names)))
        if self.without_filing:
            out.append(_M.source != FILING_SOURCE)
        if self.until is not None:
            out.append(cast(func.timezone("UTC", _M.meeting_date), Date) <= self.until)
        if self.item_ids is not None:  # one array, because an IN list ends at 65,535 values
            out.append(_I.item_id == any_(cast(self.item_ids, ARRAY(Text))))
        if self.category:
            out.append(_categories.overlap(cast(array(self.category), ARRAY(Text))))
        if self.fund or self.legal_entity:  # a meeting passes when a selected fund, or a fund of a selected entity, held it
            picked = [c for c in (VoteFundModel.fund_id.in_(self.fund) if self.fund else None, VoteFundModel.family_name.in_(self.legal_entity) if self.legal_entity else None) if c is not None]
            out.append(
                exists().where(
                    VoteMeetingFundModel.meeting_id == _M.meeting_id, VoteMeetingFundModel.fund_id == VoteFundModel.fund_id, or_(*picked)
                )
            )
        if self.against_only:  # read as a set, as the votes above
            out.append(_I.item_id.in_(select(_D.item_id).where(_D.against_management)))
        if self.name:
            out.append(_company.icontains(self.name, autoescape=True))
        if self.q:
            rationale = _I.item_id.in_(select(_D.item_id).where(_D.rationale.icontains(self.q, autoescape=True)))
            out.append(
                or_(_company.icontains(self.q, autoescape=True), _M.isin.icontains(self.q, autoescape=True),
                    _I.description.icontains(self.q, autoescape=True), rationale)  # fmt: skip
            )
        return out


def both_sources_stored(session: Session) -> bool:
    """Our own votes and the filed votes of the index fund: added together they would count many meetings twice."""
    return bool(session.scalar(select(and_(*(exists().where(_M.source == s) for s in (HOUSE_SOURCE, FILING_SOURCE))))))


def _items(*columns, flt: VoteFilter):
    """`columns` of the items that pass `flt`."""
    return (
        select(*columns)
        .select_from(_I)
        .join(_M, _M.meeting_id == _I.meeting_id)
        .outerjoin(_C, _C.id == _M.company_uuid)
        .outerjoin(_S, _S.company_id == _M.company_id)
        .outerjoin(_FACTS, _FACTS.c.item_id == _I.item_id)
        .where(*flt.conditions())
    )


def _read(session: Session, query):
    """Rows of `query`, without nested loops: Postgres takes two filters on computed columns (year and country, say) for a
    handful of items, then reads all decisions once per item, which took over 8 s."""
    session.execute(text("SET LOCAL enable_nestloop = off"))
    return session.execute(query)


def _figures(rows) -> dict[str, Any]:
    items, against = rows.items, rows.against_management
    return {
        "meetings": rows.meetings, "items": items, "voted": rows.voted, "against_management": against,
        "against_pct": round(100 * against / items, 2) if items else 0.0,
    }  # fmt: skip


def _figure_columns(part):
    def total(name: str):
        return cast(func.coalesce(func.sum(part.c[name]), 0), Integer)

    return (
        func.count(func.distinct(part.c.meeting_id)).label("meetings"), total("items").label("items"),
        total("voted").label("voted"), total("against").label("against_management"),
    )  # fmt: skip


def _facts(flt: VoteFilter, groups: list[str]):
    """The items that pass `flt`, counted per meeting and per value of `groups` (`by0`, `by1`); each item is in one row.

    `stats` reads the store once, here, and adds up these rows for the totals, the groups and the split."""
    by = [(_categories if g == "category" else _KEYS[g]).label(f"by{i}") for i, g in enumerate(groups)]
    items = _items(_I.meeting_id, *by, _FACTS.c.item_id.label("decided"), _against.label("against"), flt=flt).subquery("picked")
    rows = [items.c.meeting_id, *[items.c[c.name] for c in by]]
    counts = (
        func.count().label("items"), func.count(items.c.decided).label("voted"), func.count().filter(items.c.against).label("against"),
    )  # fmt: skip
    return select(*rows, *counts).group_by(*rows).cte("facts")


def _keyed(facts, groups: dict[int, str]):
    """`facts` with the names of `groups` as text; a row with two categories is there once for each."""
    keys = [cast(func.unnest(facts.c[f"by{i}"]) if g == "category" else facts.c[f"by{i}"], Text).label(f"key{i}") for i, g in groups.items()]
    return select(*[facts.c[n] for n in ("meeting_id", "items", "voted", "against")], *keys).subquery()


def _top(facts, i: int, group_by: str, sort: str, limit: int):
    """The groups of one dimension with their figures and their place: every year, else the first `limit`."""
    keyed = _keyed(facts, {i: group_by})
    key = keyed.c[f"key{i}"]
    figures = _figure_columns(keyed)
    _, items, voted, against = (f.element for f in figures)
    order = [key]
    if group_by != "year":
        order = [func.round(100 * cast(against, Numeric) / items, 2).desc() if sort == "against_pct" else items.desc(), key]
    query = select(key.label("key"), func.row_number().over(order_by=order).label("place"), *figures).where(key.is_not(None)).group_by(key)
    if group_by != "year":
        query = query.order_by(*order).limit(limit)
        if sort == "against_pct":
            query = query.having(voted >= MIN_VOTED_FOR_RANKING)
    return query.cte(f"top{i}")


def stats(
    session: Session, flt: VoteFilter, *, group_by: str, sort: str = "items", limit: int = 50, then_by: str | None = None,
    then_limit: int = 12,
) -> dict[str, Any]:
    """{"totals": figures, "rows": [{"key", figures}]}. An item with two categories counts in both rows, once in the totals.

    With `then_by` each row also has `key2`: the rows are the cross of the top `limit` groups and the top `then_limit` groups of the second dimension (all years when it is the year), in the order of the first; the second groups left out are one `Other` row per group, so each group adds up."""
    facts = _facts(flt, [group_by, *([then_by] if then_by else [])])
    first = _top(facts, 0, group_by, sort, limit)
    names = [f.name for f in _figure_columns(facts)]
    if then_by:
        second = _top(facts, 1, then_by, "items", then_limit)
        keyed = _keyed(facts, {0: group_by, 1: then_by})
        rows = (
            select(first.c.place, first.c.key, second.c.key.label("key2"), *_figure_columns(keyed))  # no key2: the groups left out
            .select_from(keyed).join(first, first.c.key == keyed.c.key0).outerjoin(second, second.c.key == keyed.c.key1)
            .where(keyed.c.key1.is_not(None)).group_by(first.c.place, first.c.key, second.c.key)
        )  # fmt: skip
    else:
        rows = select(first.c.place, first.c.key, null().label("key2"), *[first.c[n] for n in names])
    totals = select(literal(0).label("place"), null().label("key"), null().label("key2"), *_figure_columns(facts))
    total, *found = sorted(_read(session, union_all(totals, rows)), key=lambda r: (r.place, r.key2 is None, r.key2))
    split = (lambda r: {"key2": OTHER if r.key2 is None else r.key2}) if then_by else (lambda r: {})
    return {"totals": _figures(total), "rows": [{"key": r.key, **split(r), **_figures(r)} for r in found]}


class OwnVotes(NamedTuple):
    meetings: int  # with at least one vote
    voted: int
    against: int  # against management
    proposals: int  # voted items put forward by shareholders
    supported: int


def own_votes(session: Session, year: int) -> OwnVotes:
    """The votes of our own funds in a year, each item once; an item we chose not to vote on is no vote."""
    by_shareholder = _proponent == "shareholder"
    query = _items(
        func.count(distinct(_I.meeting_id)), func.count(), func.count().filter(_against), func.count().filter(by_shareholder),
        func.count().filter(by_shareholder, func.lower(_LATEST.c.vote) == "for"),
        flt=VoteFilter(source=[HOUSE_SOURCE], year=[year]),
    ).join(_LATEST, _LATEST.c.item_id == _I.item_id).where(func.lower(func.coalesce(_LATEST.c.vote, "")) != "do_not_vote")
    return OwnVotes(*_read(session, query).one())


def _agenda_order() -> tuple[ColumnElement, ...]:
    """Item numbers by the value of their parts (2 before 10, 4.2 before 4.10); without a number, the order of the file."""
    digits = func.btrim(func.regexp_replace(_I.item_number, r"\D+", " ", "g"))
    numbers = cast(func.string_to_array(func.nullif(digits, ""), " "), ARRAY(Numeric))
    last_of_file_id = cast(func.substring(_I.external_id, r"(\d+)$"), Numeric)
    return (numbers.nulls_last(), _I.item_number, last_of_file_id.nulls_last(), _I.item_id)


def _line_order(sort: str, desc: bool) -> tuple[ColumnElement, ...]:
    by = {
        "date": _M.meeting_date, "company": func.lower(_company), "item": func.lower(_I.description), "category": func.array_to_string(_categories, ";"), "vote": _LATEST.c.vote,
    }[sort]  # fmt: skip
    first = (by.desc() if desc else by.asc()).nulls_last()
    return (first, _company, _M.meeting_date.desc().nulls_last(), _M.meeting_id, *_agenda_order())


def _line_query(*columns, flt: VoteFilter, sort: str, desc: bool):
    return _items(
        _M.meeting_id, func.date(func.timezone("UTC", _M.meeting_date)).label("meeting_date"), _company.label("company"), _M.isin,
        _country.label("country"), _M.meeting_type, _I.item_id, _I.item_number, _I.description, _I.categories, _proponent.label("proponent"),
        _I.management_recommendation, _M.source, *columns, flt=flt,
    ).order_by(*_line_order(sort, desc))  # fmt: skip


def _with_decisions(session: Session, rows: Result) -> list[dict[str, Any]]:
    """The lines of one page. Their decisions are read by item: folding all decisions for 100 lines took most of the time."""
    found = [dict(row) for row in rows.mappings()]
    decisions: dict[str, list[VoteDecisionModel]] = defaultdict(list)
    for decision in session.scalars(select(_D).where(_D.item_id.in_([line["item_id"] for line in found])).order_by(_D.decision_id)):
        decisions[decision.item_id].append(decision)
    for line in found:
        of_item = decisions[line["item_id"]]
        latest = of_item[-1] if of_item else None
        line |= {"vote": latest and latest.vote, "rationale": latest and latest.rationale,
                 "against_management": any(d.against_management for d in of_item)}
    return found


def facts(session: Session) -> Result:
    """Every stored item with what the fact file of the screen (`vote_cube`) folds."""
    return session.execute(
        _items(
            _I.item_id, _M.meeting_id, _M.source, func.date(func.timezone("UTC", _M.meeting_date)).label("date"), _company.label("company"),
            func.coalesce(_isin, _ISIN_OF.c.isin).label("isin"), _country.label("country"), _region.label("region"), _sector.label("sector"),
            _M.meeting_type, _I.description, _categories.label("categories"), _proponent.label("proponent"), _LATEST.c.vote,
            _against.label("against"), func.coalesce(_LATEST.c.rationale, "").op("!=")("").label("reason"),
            flt=VoteFilter(),
        ).outerjoin(_LATEST, _LATEST.c.item_id == _I.item_id).outerjoin(_ISIN_OF, _ISIN_OF.c.name == _company)
    )  # fmt: skip


def count_items(session: Session, flt: VoteFilter) -> int:
    return _read(session, _items(func.count(), flt=flt)).scalar_one()


def _with_labels(line: dict[str, Any]) -> dict[str, Any]:
    found = label(
        line["description"], line["categories"], line["proponent"],
        against=line["against_management"], reason=line["rationale"], source=line["source"],
    )  # fmt: skip
    return {**line, "issue": issue(line["description"]), **vars(found), "guidelines": tuple({**vars(g)} for g in found.guidelines)}


def lines(
    session: Session, flt: VoteFilter, *, limit: int | None = None, offset: int = 0, sort: str = "date", desc: bool = True
) -> list[dict[str, Any]]:
    """The vote lines with their labels; ties of `sort` end with company, newest meeting and agenda order."""
    if limit is None:
        query = _line_query(_LATEST.c.vote, _against.label("against_management"), _LATEST.c.rationale, flt=flt, sort=sort, desc=desc)
        found = _read(session, query.outerjoin(_LATEST, _LATEST.c.item_id == _I.item_id).offset(offset)).mappings()
        return [_with_labels(dict(row)) for row in found]
    query = _line_query(flt=flt, sort=sort, desc=desc).limit(limit).offset(offset)
    if sort == "vote":
        query = query.outerjoin(_LATEST, _LATEST.c.item_id == _I.item_id)
    return [_with_labels(line) for line in _with_decisions(session, _read(session, query))]


def own_lines(session: Session, year: int, item_ids: list[str]) -> list[dict[str, Any]]:
    """Those of the items on which our own funds voted in the year."""
    query = _line_query(flt=VoteFilter(source=[HOUSE_SOURCE], year=[year], item_ids=item_ids), sort="date", desc=True)
    return [line for line in _with_decisions(session, session.execute(query)) if line["vote"] and line["vote"].lower() != "do_not_vote"]


__all__ = ["ALL_SOURCES", "EXPORT_LIMIT", "GROUPS", "UNKNOWN", "VoteFilter", "both_sources_stored", "count_items", "facts", "lines", "stats"]
