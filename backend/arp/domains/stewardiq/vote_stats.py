"""One query module for voting analytics over the voting store `vote_*` (spec one-voting-store, slice 2).

The unit is a ballot item. An item is *voted* when it has a decision and *against management* when any of its decisions
is. `against_pct` = items against management / all items, two decimals. Every route of the analytics screen selects
items through `selected_items`, so the same filters give the same items in the stats, the list and the export.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy import ColumnElement, Integer, Numeric, Result, Text, and_, any_, case, cast, exists, func, or_, select
from sqlalchemy.dialects.postgresql import ARRAY, array, distinct_on
from sqlalchemy.orm import Session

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
EXPORT_LIMIT = 100_000
LINE_FIELDS = (
    "meeting_id", "meeting_date", "company", "isin", "country", "meeting_type", "item_id", "item_number", "description", "categories",
    "proponent", "management_recommendation", "vote", "against_management", "rationale", "source",
)  # fmt: skip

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
_country = func.coalesce(func.nullif(_M.country, ""), func.nullif(func.upper(func.substr(_M.isin, 1, 2)), ""), UNKNOWN)
_sector = func.coalesce(func.nullif(_C.sector, ""), func.nullif(_S.sector, ""), UNKNOWN)
_proponent = func.coalesce(func.nullif(_I.proponent, ""), UNKNOWN)
_year = cast(func.extract("year", func.timezone("UTC", _M.meeting_date)), Integer)
_month = cast(func.extract("month", func.timezone("UTC", _M.meeting_date)), Integer)
_vote = select(_D.vote).where(_D.item_id == _I.item_id).order_by(_D.decision_id.desc()).limit(1).scalar_subquery()  # as `_line_query` reads it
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

    def conditions(self) -> list:
        out = [
            expr.in_(values)
            for expr, values in (
                (_year, self.year), (_month, self.month), (_country, self.country), (_region, self.region), (_sector, self.sector),
                (_M.source, self.source), (_proponent, self.proponent), (_M.meeting_type, self.meeting_type), (_vote, self.vote),
            )
            if values
        ]  # fmt: skip
        if self.company:
            out.append(or_(_company.in_(self.company), _M.isin.in_(self.company)))
        if self.without_filing:
            out.append(_M.source != FILING_SOURCE)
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
        if self.against_only:
            out.append(_against)
        if self.name:
            out.append(_company.icontains(self.name, autoescape=True))
        if self.q:
            rationale = exists().where(_D.item_id == _I.item_id, _D.rationale.icontains(self.q, autoescape=True))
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


def _figures(rows) -> dict[str, Any]:
    items, against = rows.items, rows.against_management
    return {
        "meetings": rows.meetings, "items": items, "voted": rows.voted, "against_management": against,
        "against_pct": round(100 * against / items, 2) if items else 0.0,
    }  # fmt: skip


def _figure_columns(sub):
    return (
        func.count(func.distinct(sub.c.meeting_id)).label("meetings"), func.count().label("items"),
        func.count().filter(sub.c.voted).label("voted"), func.count().filter(sub.c.against).label("against_management"),
    )  # fmt: skip


def _key(group_by: str):
    return func.unnest(_categories) if group_by == "category" else _KEYS[group_by]


def _group_rows(
    flt: VoteFilter, group_by: str, then_by: str | None, sort: str, limit: int, keys: list[str] | None = None, keys2: list[str] | None = None,
    other: bool = False,
):
    facts = (_I.meeting_id.label("meeting_id"), (_FACTS.c.item_id.is_not(None)).label("voted"), _against.label("against"))
    columns = [cast(_key(group_by), Text).label("key"), *([cast(_key(then_by), Text).label("key2")] if then_by else []), *facts]
    sub = _items(*columns, flt=flt).subquery("grouped")
    group = [sub.c.key, *([sub.c.key2] if then_by and not other else [])]
    pct = func.round(cast(100.0 * func.count().filter(sub.c.against) / func.count(), Numeric), 2)
    query = select(*group, *_figure_columns(sub)).where(*[c.is_not(None) for c in group]).group_by(*group)
    if keys is not None:  # the second dimension: only the groups the first query picked
        query = query.where(sub.c.key.in_(keys))
        if keys2 is not None:
            query = query.where(sub.c.key2.not_in(keys2) if other else sub.c.key2.in_(keys2))
        return query.order_by(*group)
    if group_by == "year":
        return query.order_by(sub.c.key)
    if sort == "against_pct":
        query = query.having(func.count().filter(sub.c.voted) >= MIN_VOTED_FOR_RANKING).order_by(pct.desc(), sub.c.key)
    else:
        query = query.order_by(func.count().desc(), sub.c.key)
    return query.limit(limit)


def stats(
    session: Session, flt: VoteFilter, *, group_by: str, sort: str = "items", limit: int = 50, then_by: str | None = None,
    then_limit: int = 12,
) -> dict[str, Any]:
    """{"totals": figures, "rows": [{"key", figures}]}. An item with two categories counts in both rows, once in the totals.

    With `then_by` each row also has `key2`: the rows are the cross of the top `limit` groups and the top `then_limit` groups of the second dimension (all years when it is the year), in the order of the first; the second groups left out are one `Other` row per group, so each group adds up."""
    facts = (_I.meeting_id.label("meeting_id"), (_FACTS.c.item_id.is_not(None)).label("voted"), _against.label("against"))
    plain = _items(*facts, flt=flt).subquery("plain")
    totals = session.execute(select(*_figure_columns(plain))).one()
    first = session.execute(_group_rows(flt, group_by, None, sort, limit)).all()
    if not then_by:
        return {"totals": _figures(totals), "rows": [{"key": str(r.key), **_figures(r)} for r in first]}
    keys = [str(r.key) for r in first]
    second = [str(r.key) for r in session.execute(_group_rows(flt, then_by, None, "items", then_limit))]
    cells = [(str(r.key), str(r.key2), r) for r in session.execute(_group_rows(flt, group_by, then_by, sort, limit, keys, second))]
    rest = session.execute(_group_rows(flt, group_by, then_by, sort, limit, keys, second, other=True))  # the groups left out, so a group adds up
    cells += [(str(r.key), OTHER, r) for r in rest]
    rank = {key: i for i, key in enumerate(keys)}  # the order of the first query (largest, or highest against %, first)
    cells.sort(key=lambda c: (rank[c[0]], c[1] == OTHER, c[1]))
    return {"totals": _figures(totals), "rows": [{"key": k, "key2": k2, **_figures(r)} for k, k2, r in cells]}


def _agenda_order() -> tuple[ColumnElement, ...]:
    """Item numbers by the value of their parts (2 before 10, 4.2 before 4.10); without a number, the order of the file."""
    digits = func.btrim(func.regexp_replace(_I.item_number, r"\D+", " ", "g"))
    numbers = cast(func.string_to_array(func.nullif(digits, ""), " "), ARRAY(Numeric))
    last_of_file_id = cast(func.substring(_I.external_id, r"(\d+)$"), Numeric)
    return (numbers.nulls_last(), _I.item_number, last_of_file_id.nulls_last(), _I.item_id)


def _line_query(flt: VoteFilter, sort: str, desc: bool):
    by = {"date": _M.meeting_date, "company": _company, "item": _I.description, "category": func.array_to_string(_categories, ";"), "vote": _LATEST.c.vote}[sort]
    first = (by.desc() if desc else by.asc()).nulls_last()
    return (
        _items(
            _M.meeting_id, func.date(func.timezone("UTC", _M.meeting_date)).label("meeting_date"), _company.label("company"), _M.isin,
            _country.label("country"), _M.meeting_type, _I.item_id, _I.item_number, _I.description, _I.categories, _proponent.label("proponent"),
            _I.management_recommendation, _LATEST.c.vote, _against.label("against_management"), _LATEST.c.rationale, _M.source,
            flt=flt,
        )  # fmt: skip
        .outerjoin(_LATEST, _LATEST.c.item_id == _I.item_id)
        .order_by(first, _company, _M.meeting_date.desc().nulls_last(), _M.meeting_id, *_agenda_order())
    )


def facts(session: Session) -> Result:
    """Every stored item with what the fact file of the screen (`vote_cube`) folds."""
    return session.execute(
        _items(
            _I.item_id, _M.meeting_id, _M.source, func.date(func.timezone("UTC", _M.meeting_date)).label("date"), _company.label("company"),
            func.nullif(_M.isin, "").label("isin"), _country.label("country"), _region.label("region"), _sector.label("sector"),
            _M.meeting_type, _I.description, _categories.label("categories"), _proponent.label("proponent"), _LATEST.c.vote,
            _against.label("against"), func.coalesce(_LATEST.c.rationale, "").op("!=")("").label("reason"),
            flt=VoteFilter(),
        ).outerjoin(_LATEST, _LATEST.c.item_id == _I.item_id)
    )  # fmt: skip


def count_items(session: Session, flt: VoteFilter) -> int:
    return session.scalar(_items(func.count(), flt=flt)) or 0


def _with_labels(line: dict[str, Any]) -> dict[str, Any]:
    found = label(
        line["description"], line["categories"], line["proponent"],
        against=line["against_management"], reason=line["rationale"], source=line["source"],
    )  # fmt: skip
    return {**line, "issue": issue(line["description"]), **asdict(found)}


def lines(
    session: Session, flt: VoteFilter, *, limit: int | None = None, offset: int = 0, sort: str = "date", desc: bool = True
) -> list[dict[str, Any]]:
    """The vote lines with their labels; ties of `sort` end with company, newest meeting and agenda order."""
    query = _line_query(flt, sort, desc).offset(offset)
    if limit is not None:
        query = query.limit(limit)
    return [_with_labels(dict(zip(LINE_FIELDS, row, strict=True))) for row in session.execute(query)]


__all__ = ["ALL_SOURCES", "EXPORT_LIMIT", "GROUPS", "UNKNOWN", "VoteFilter", "both_sources_stored", "count_items", "facts", "lines", "stats"]
