"""Which held company meets an expectation (spec `engagement-desk`, slice 4): the published fact of its rule, else what a person
found, else `not_checked`. A missing value is never `not_met`. Read-only."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime
from typing import Literal, NamedTuple
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.core.gics import sector_name
from arp.db.company_view import _primary_citations
from arp.db.engine import dsn_of
from arp.db.session import transaction
from arp.db.table_versions import kept
from arp.domains.data_hub.public import HeldOn, origin_facts
from arp.domains.stewardiq.company_stewardship import OPEN_ENGAGEMENT
from arp.domains.stewardiq.desk.expectations import ExpectationIn, FactRule, RecordedCheck, StoredExpectation
from arp.domains.stewardiq.desk.list_view import registry_rows
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.record import records_of
from arp.domains.stewardiq.desk.themes import INDIVIDUAL
from arp.domains.stewardiq.war_room import _rows
from arp.reporting.standard.engagement_brief import value_text

Result = Literal["met", "not_met", "not_checked"]
FactType = Literal["number", "yes_no", "text"]
Value = bool | float | str
EXAMPLES = 3  # per result, in `Try it on our companies`
_TYPES: dict[str, FactType] = {"number": "number", "percentage": "number", "currency_amount": "number", "boolean": "yes_no"}
_PARTS_OF_A_COMPANY = ("segment:", "object:")  # facts about a segment or a plant say nothing about the company as a whole


class FactOut(BaseModel):
    fact: str
    label: str
    unit: str | None  # null when the values have none, or several
    units: list[str]  # those of the published values
    type: FactType
    companies: int  # with a published value


class Published(NamedTuple):
    value: Value
    unit: str | None
    observation_id: int


class CompanyResult(NamedTuple):
    result: Result
    published: Published | None = None
    check: RecordedCheck | None = None


class CompanyOut(BaseModel):
    company_uuid: str
    name: str
    result: Result
    value: Value | None  # of the fact, or what a person found
    unit: str | None
    source: str | None
    checked_by: str | None
    checked_on: date | None
    held_eur: float
    engagement_id: str | None  # the open one on the theme of the expectation
    stage: str | None


class Example(BaseModel):
    company_uuid: str
    name: str
    result: Result
    value: Value | None
    unit: str | None


class Tried(BaseModel):
    """Null for a user who may not see holdings: which companies are held is part of that."""

    met: int | None = None
    not_met: int | None = None
    not_checked: int | None = None
    examples: list[Example] | None = None


class Counts(NamedTuple):
    not_met: int | None = None
    with_value: int | None = None  # companies whose result is known


# --- facts ---


def facts(session: Session) -> list[FactOut]:
    return _facts(dsn_of(session))


@kept
def _facts(dsn: str) -> list[FactOut]:
    """Every fact a rule can use, those with the most published values first. A project's copy of a field counts as the field.
    A name that is only a key gives way to the description."""
    with transaction(dsn) as session:
        rows = _rows(session, """
        WITH newest AS (
            SELECT DISTINCT ON (d.field_id) d.field_id, d.data_type, d.unit, d.definition ->> 'source_field_id' AS origin,
                   CASE WHEN d.name ~ '[_:]' THEN COALESCE(NULLIF(d.definition ->> 'description', ''), d.name) ELSE d.name END AS name
            FROM field_definitions d JOIN fields f USING (field_id) WHERE f.retired_at IS NULL ORDER BY d.field_id, d.version DESC
        ), published AS (
            SELECT COALESCE(n.origin, n.field_id) AS field_id, COUNT(DISTINCT c.company_id) AS companies,
                   array_remove(array_agg(DISTINCT NULLIF(COALESCE(c.canonical_unit, n.unit), '1')), NULL) AS units
            FROM company_facts c JOIN newest n USING (field_id)
            WHERE c.valid_to IS NULL AND c.status IN ('auto_accepted', 'approved', 'edited') GROUP BY 1
        )
        SELECT n.field_id AS fact, n.name AS label, n.data_type, COALESCE(p.companies, 0) AS companies,
               COALESCE(p.units, '{}') AS units, NULLIF(n.unit, '1') AS own_unit
        FROM newest n LEFT JOIN published p USING (field_id) WHERE n.origin IS NULL
        ORDER BY companies DESC, lower(n.name), n.field_id""")
    return [_fact_out(**row) for row in rows]


def _fact_out(fact: str, label: str, data_type: str, companies: int, units: list[str], own_unit: str | None) -> FactOut:
    if label == fact:  # neither a name nor a description: `theme:act_steel_making` reads `Act steel making`
        label = fact.rpartition(":")[2].replace("_", " ").capitalize()
    unit = own_unit if not units else units[0] if len(units) == 1 else None
    return FactOut(fact=fact, label=label, unit=unit, units=units, type=_TYPES.get(data_type, "text"), companies=companies)


def checked_rule(session: Session, rule: FactRule | None) -> FactRule | None:
    """The rule with the unit of its limit. Refuses an unknown fact, a limit of another type than the fact, and a limit without
    a unit where the values have several."""
    if rule is None:
        return None
    fact = next((f for f in facts(session) if f.fact == rule.fact), None)
    if fact is None:
        raise DeskError(422, f"Unknown fact {rule.fact}")
    if rule.op == "exists":
        return rule.model_copy(update={"unit": None})
    given = "yes_no" if isinstance(rule.value, bool) else "text" if isinstance(rule.value, str) else "number"
    if given != fact.type or (rule.op != "is" and fact.type != "number"):
        raise DeskError(422, f"The limit does not fit the fact {fact.label}.")
    if fact.type != "number":
        return rule.model_copy(update={"unit": None})
    unit = rule.unit or fact.unit
    if fact.units and unit not in fact.units:
        raise DeskError(422, f"The values of {fact.label} are in {', '.join(fact.units)}. Choose the unit of the limit.")
    return rule.model_copy(update={"unit": unit})


def published_values(session: Session, rules: Iterable[FactRule | None], companies: list[str]) -> dict[tuple[str, str], Published]:
    """(fact, company) -> the published value of its newest period."""
    wanted = sorted({rule.fact for rule in rules if rule})
    found = [f for f in origin_facts(wanted, [UUID(c) for c in companies], session=session)
             if f.value is not None and not f.basis.startswith(_PARTS_OF_A_COMPANY)]
    found.sort(key=lambda f: (f.period_end or date.min, f.basis == "", f.valid_from))
    own_units = _own_units(session, {f.origin_id for f in found if f.canonical_value is not None and f.canonical_unit is None})
    return {(f.origin_id, str(f.company_id)): _published(f, own_units.get(f.origin_id)) for f in found}


def _own_units(session: Session, fact_ids: set[str]) -> dict[str, str | None]:
    """The units the facts are defined in, for values that came without one."""
    if not fact_ids:
        return {}
    return {row["field_id"]: row["unit"] for row in _rows(session, """
        SELECT DISTINCT ON (field_id) field_id, unit FROM field_definitions WHERE field_id IN :ids
        ORDER BY field_id, version DESC""", ids=sorted(fact_ids))}


def _published(fact, own_unit: str | None) -> Published:
    unit = fact.canonical_unit or own_unit
    unit = None if unit == "1" else unit  # the unit of a plain number
    if fact.canonical_value is not None and not isinstance(fact.value, bool):
        return Published(float(fact.canonical_value), unit, fact.observation_id)
    value = fact.value if isinstance(fact.value, bool | int | float | str) else str(fact.value)
    return Published(value, unit, fact.observation_id)


# --- results ---


def meets(rule: FactRule, value: Value) -> bool:
    if rule.op == "exists":
        return True
    if rule.op == "is":
        if isinstance(rule.value, str):
            return str(value).strip().casefold() == rule.value.casefold()
        return isinstance(value, bool) == isinstance(rule.value, bool) and value == rule.value
    if isinstance(value, str):
        return False
    return value >= rule.value if rule.op == "at_least" else value <= rule.value


def _comparable(rule: FactRule, published: Published) -> bool:
    """Whether the rule can judge the value: an amount in EUR says nothing about a limit in USD."""
    return rule.op == "exists" or isinstance(published.value, bool | str) or published.unit == rule.unit


def is_due(check: RecordedCheck, every: str, today: date) -> bool:
    """A result of a person holds for a year or half a year; from the day it is due it no longer counts."""
    months = check.checked_on.month - 1 + (6 if every == "half_year" else 12)
    year, month = check.checked_on.year + months // 12, months % 12 + 1
    return (today.year, today.month, today.day) >= (year, month, check.checked_on.day)


def result_of(expectation: StoredExpectation, company_uuid: str, published: Published | None, today: date) -> CompanyResult:
    """A published value goes before what a person found, unless its unit is another than that of the limit."""
    if expectation.rule and published and _comparable(expectation.rule, published):
        return CompanyResult("met" if meets(expectation.rule, published.value) else "not_met", published)
    check = expectation.newest_check(company_uuid)
    if not (expectation.rule or expectation.manual) or check is None:
        return CompanyResult("not_checked", published)
    if is_due(check, expectation.manual.every if expectation.manual else "year", today):
        return CompanyResult("not_checked", published)
    return CompanyResult(check.result, check=check)


class HeldCompanies:
    """The companies we hold with their names, sectors and the published values that `rules` read."""

    def __init__(self, session: Session, held: HeldOn, rules: Iterable[FactRule | None]) -> None:
        self.held, self.today = held, datetime.now(UTC).date()
        self.registry = registry_rows(session, list(held.companies))
        self._values = published_values(session, rules, list(self.registry))

    def in_sectors(self, sectors: list[str]) -> list[str]:
        wanted = {sector_name(s) for s in sectors}
        return [c for c, row in self.registry.items() if not wanted or sector_name(row["sector"]) in wanted]

    def results(self, expectation: StoredExpectation) -> dict[str, CompanyResult]:
        fact = expectation.rule.fact if expectation.rule else ""
        return {c: result_of(expectation, c, self._values.get((fact, c)), self.today) for c in self.in_sectors(expectation.sectors)}

    def counts(self, expectation: StoredExpectation) -> Counts:
        """Null without a rule and without a result of a person."""
        known = [r.result for r in self.results(expectation).values() if r.result != "not_checked"]
        if not expectation.rule and not known:
            return Counts()
        return Counts(known.count("not_met"), len(known))


_WORST_FIRST = {"not_met": 0, "not_checked": 1, "met": 2}


def companies_of(session: Session, expectation: StoredExpectation, held: HeldOn) -> list[CompanyOut]:
    """Those that do not meet it first, then by the value we hold."""
    companies = HeldCompanies(session, held, [expectation.rule])
    results = companies.results(expectation)
    records = records_of(session, sorted(results))
    cited = _primary_citations(session, [r.published.observation_id for r in results.values() if r.published])
    rows = []
    for company, r in results.items():
        engagement = next((e for e in (records[company].engagements if company in records else [])
                           if e.theme_id == expectation.theme_id != INDIVIDUAL and e.status in OPEN_ENGAGEMENT), None)
        rows.append(CompanyOut(
            company_uuid=company, name=companies.registry[company]["name"], result=r.result, value=_value(r),
            unit=r.published and r.published.unit, source=_source(cited, r.published), checked_by=r.check and r.check.by,
            checked_on=r.check and r.check.checked_on, held_eur=held.companies[company].held_eur,
            engagement_id=engagement and engagement.engagement_id,
            stage=engagement.step if engagement and engagement.purpose == "change" else None))
    return sorted(rows, key=lambda c: (_WORST_FIRST[c.result], -c.held_eur, c.name.lower()))


def _value(r: CompanyResult) -> Value | None:
    return r.published.value if r.published else r.check.found if r.check else None


def _source(cited: dict, published: Published | None) -> str | None:
    """The document of a published value, with its page."""
    if published is None or published.observation_id not in cited:
        return None
    citation, title = cited[published.observation_id]
    return title if citation.page is None else f"{title}, page {citation.page}"


def try_rule(session: Session, rule: FactRule, sectors: list[str], held: HeldOn | None) -> Tried:
    rule = checked_rule(session, rule)
    if held is None:
        return Tried()
    companies = HeldCompanies(session, held, [rule])
    tried = StoredExpectation(id="", text="Try", rule=rule, sectors=sectors)
    found: dict[Result, list[Example]] = {"met": [], "not_met": [], "not_checked": []}
    for company, r in companies.results(tried).items():
        found[r.result].append(Example(company_uuid=company, name=companies.registry[company]["name"], result=r.result, value=_value(r),
                                       unit=r.published and r.published.unit))
    return Tried(**{result: len(rows) for result, rows in found.items()}, examples=[e for rows in found.values() for e in rows[:EXAMPLES]])


def refuse_known_value(session: Session, expectation: StoredExpectation, company_uuid: str) -> None:
    """A person records a result only where nothing published answers the question."""
    if not registry_rows(session, [company_uuid]):
        raise DeskError(404, f"Unknown company {company_uuid}")
    if not (expectation.rule or expectation.manual):
        raise DeskError(409, "This expectation is not linked yet. Choose a check by a person first.")
    if any(_comparable(expectation.rule, value) for value in published_values(session, [expectation.rule], [company_uuid]).values()):
        raise DeskError(409, "There is a published value for this company.")


class NotMet(BaseModel):
    """An expectation one company does not meet."""

    text: str
    value: Value
    unit: str | None
    source: str | None


def not_met_by(session: Session, expectations: list[StoredExpectation], company_uuid: str, theme_id: str) -> list[NotMet]:
    """The expectations of a theme that this company does not meet, whether we hold it or not."""
    registry = registry_rows(session, [company_uuid])
    if not registry:
        return []
    sector = sector_name(registry[company_uuid]["sector"])
    mine = [e for e in expectations if e.theme_id == theme_id and (not e.sectors or sector in map(sector_name, e.sectors))]
    values, today = published_values(session, [e.rule for e in mine], [company_uuid]), datetime.now(UTC).date()
    results = [(e, result_of(e, company_uuid, values.get((e.rule.fact, company_uuid)) if e.rule else None, today)) for e in mine]
    failed = [(e, r) for e, r in results if r.result == "not_met"]
    cited = _primary_citations(session, [r.published.observation_id for _, r in failed if r.published])
    return [NotMet(text=e.text, value=_value(r), unit=r.published and r.published.unit, source=_source(cited, r.published)) for e, r in failed]


class Gap(NamedTuple):
    """An expectation a company does not meet, or where nobody can tell. `looked`: a published value was looked for."""

    expectation: StoredExpectation
    looked: bool
    found: str | None = None
    source: str | None = None


def gaps_of(session: Session, expectations: list[StoredExpectation], themes: dict[str, list[str]]) -> dict[str, list[Gap]]:
    """Per company the gaps on its `themes`, for letters. What is met is left out."""
    registry, today = registry_rows(session, list(themes)), datetime.now(UTC).date()
    values = published_values(session, [e.rule for e in expectations], list(registry))
    results = {
        company: [(e, result_of(e, company, values.get((e.rule.fact, company)) if e.rule else None, today)) for e in expectations
                  if e.theme_id in themes[company] and (not e.sectors or sector_name(row["sector"]) in map(sector_name, e.sectors))]
        for company, row in registry.items()}
    cited = _primary_citations(session, [r.published.observation_id for found in results.values() for _, r in found if r.published])
    return {company: [_gap(e, r, cited) for e, r in found if r.result != "met"] for company, found in results.items()}


def _gap(expectation: StoredExpectation, r: CompanyResult, cited: dict) -> Gap:
    if r.result == "not_met":
        value = value_text(_value(r), r.published and r.published.unit)
        return Gap(expectation, True, value, _source(cited, r.published) or (r.check and f"Checked on {r.check.checked_on}"))
    return Gap(expectation, looked=expectation.rule is not None and r.published is None)  # a value in another unit is no gap we can name


def checked_with(expectation: ExpectationIn, labels: dict[str, str]) -> str | None:
    """The column `Checked with`: the fact of the rule, `Checked by a person`, or None while it is not linked."""
    if expectation.rule:
        return labels.get(expectation.rule.fact, expectation.rule.fact)
    return "Checked by a person" if expectation.manual else None
