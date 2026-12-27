"""What the API and the command line ask of Green Bonds, each in one transaction."""

from __future__ import annotations

import shutil
import uuid
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.green_bond_models import BondList, BondTerms, ImpactCalculation
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import Company
from arp.db.postgres_models import HoldingModel, PortfolioModel, SecurityModel
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.green_bonds import checking, criteria, intake, reading, report_search, sign_off, sums
from arp.domains.argus.green_bonds.audit_package import audit_package
from arp.domains.argus.green_bonds.bond_checks import BondCheck, ChecksOfList
from arp.domains.argus.green_bonds.calculation import calculate, not_counted
from arp.domains.argus.green_bonds.checks import doubts
from arp.domains.argus.green_bonds.comparison import ListComparison, compare
from arp.domains.argus.green_bonds.estimate import FullResult
from arp.domains.argus.green_bonds.exclusions import Exclusions
from arp.domains.argus.green_bonds.financed_share import said, share_open
from arp.domains.argus.green_bonds.from_reading import HeldBond, package_of
from arp.domains.argus.green_bonds.investor_report import investor_report
from arp.domains.argus.green_bonds.list_file import rates_from_prices, read_list
from arp.domains.argus.green_bonds.model import (
    MEASURES,
    CalculationInput,
    Figure,
    ImpactResult,
    Level,
    Pool,
    Relation,
    ReportState,
    Rules,
    StagePart,
)
from arp.domains.argus.green_bonds.package import ListEntry, Package
from arp.domains.argus.green_bonds.rulebook import Rule, rule_of
from arp.domains.argus.green_bonds.stages import stage_parts
from arp.domains.argus.green_bonds.taxonomy import TaxonomyProfile, taxonomy
from arp.domains.argus.green_bonds.workbook import workbook
from arp.domains.argus.projects.sources import bond_issuers
from arp.domains.argus.projects.store import Invalid, NotFound
from arp.extraction.run_outputs import page_field
from arp.job_runtime.review_queue import effective_decisions
from arp.schemas.datapoints import ExtractedField
from arp.schemas.object_types import distinguish_problem


class Portfolios(BaseModel):
    portfolios: list[reading.FollowedPortfolio]


class SavedCalculations(BaseModel):
    calculations: list[reading.SavedCalculation]


class ReportedFigure(Figure):
    not_counted: str | None = Field(description="Why the figure stays out of the calculation; null when it counts or is no measure of impact.")
    doubt: str | None = Field(description="Why the figure does not fit the others of the report; it counts all the same.")
    stages: list[StagePart] = Field(default=[], description="For avoided CO2: whether it has happened.")
    share_open: bool = Field(default=False, description="For avoided CO2 that counts: the report does not say that it is the financed part.")
    financed_part: str | None = Field(default=None, description="For a measure of impact: how ARP knows which part of the projects it stands for; null where the report leaves it open.")
    rule: Rule | None = Field(description="The rule of the rulebook that keeps the figure out of the total.")


class PoolOfBond(BaseModel):
    pool_id: str
    name: str
    level: Level
    allocated_share: float
    report_state: ReportState
    relation: Relation
    confirmed_by: str | None = Field(description="Who confirmed that the report belongs to the bond in this way.")
    figures: list[ReportedFigure]
    taxonomy: TaxonomyProfile | None = Field(default=None, description="The uses against the EU taxonomy; null for an older bond or without amounts.")


class HeldOn(BaseModel):
    portfolio_id: str
    portfolio: str
    as_of_date: str
    nominal: float | None
    market_value_eur: float | None


class BondDetail(BaseModel):
    security_id: str
    isin: str | None
    name: str
    issuer: str | None
    currency: str
    coupon_pct: float | None = None
    issue_year: int | None = None
    maturity: str | None = None
    issue_size: float | None = None
    green_label: str | None = None
    source: str | None = None
    held: list[HeldOn]
    pools: list[PoolOfBond]
    criteria: criteria.CriteriaProfile
    checks: list[BondCheck]
    exclusions: Exclusions


class NewList(BaseModel):
    """What the form asks for beside the file."""

    portfolio: str
    portfolio_id: str | None = None
    as_of_date: date
    volume_eur: float
    source: str | None = None


class FigureCheck(BaseModel):
    """What a person saw on the page of the report."""

    value: float | None = Field(default=None, description="The number the page gives, when it is another one.")
    wrong: str | None = Field(default=None, min_length=3, max_length=500, description="Why the figure must not count.")


class AddedList(BaseModel):
    portfolio_id: str
    as_of_date: str
    already_there: bool
    new_bonds: int
    new_issuers: int


def import_package(package: Package, by: str) -> intake.Written:
    with transaction() as session:
        return intake.write_package(session, package, by)


def take_over(run_id: str, run_store: RunStore, by: str, said: dict[str, str] | None = None) -> intake.Written:
    """Brings what a run read about the issuers of known bonds into the calculation. Doing it again after a review only adds
    what changed. `said`: see `package_of`."""
    if problem := distinguish_problem({k: [v] for k, v in (said or {}).items()}):
        raise Invalid(problem)
    if (read := run_store.load_companies(run_id)) is None:
        raise NotFound("ARP does not know this run.")
    companies = {c.company_id: c.entity_id for c in read if c.entity_id}
    decided, queued = effective_decisions(run_store, run_id), {r["item_key"]: r for r in run_store.read_review_queue(run_id)}
    package = Package()
    with transaction() as session:
        for record in run_store.read_results(run_id):
            company = session.get(Company, companies.get(record["company_id"]))
            bonds = _bonds_of(session, company) if company else []
            if company and bonds:
                rows = [r for f in record["fields"] if (r := _decided(record, f, decided, queued))]
                own = package_of(rows, company.name, bonds, said)
                package = Package(pools=[*package.pools, *own.pools], figures=[*package.figures, *own.figures])
        return intake.write_package(session, package, by)


def _bonds_of(session: Session, company: Company) -> list[HeldBond]:
    rows = session.execute(
        select(SecurityModel.isin, BondTerms.issue_year).join(BondTerms, BondTerms.security_id == SecurityModel.security_id)
        .where(SecurityModel.company_uuid == company.id, SecurityModel.isin.is_not(None)).order_by(SecurityModel.isin))
    return [HeldBond(isin=isin, issue_year=year) for isin, year in rows]


def _decided(record: dict, f: dict, decided: dict[str, dict], queued: dict[str, dict]) -> ExtractedField | None:
    """A fact as a person left it: an approved or corrected one waits for nobody, a rejected one is gone."""
    row = ExtractedField.model_validate(f)
    shown = page_field(record, f, decided, queued)
    status = shown.get("review_status")
    if status == "reject":
        return None
    if status == "approve":
        return row.model_copy(update={"review_reasons": []})
    if status in ("correct", "edit"):
        if not isinstance(shown["value"], int | float) or shown.get("unit") != row.unit or row.scale_applied is None:
            return row  # text, or a number whose new unit nobody converted: it keeps waiting
        return row.model_copy(update={"value": shown["value"], "canonical_value": shown["value"] * row.scale_applied, "review_reasons": []})
    return row


def portfolios() -> Portfolios:
    with transaction() as session:
        return Portfolios(portfolios=reading.followed_portfolios(session))


def impact(portfolio_id: str, as_of_date: str, rules: Rules | None = None) -> ImpactResult:
    with transaction() as session:
        data = reading.calculation_input(session, portfolio_id, as_of_date, rules)
    return calculate(data)


def impact_sums(portfolio_id: str, as_of_date: str) -> sums.ImpactSums:
    with transaction() as session:
        data = reading.calculation_input(session, portfolio_id, as_of_date)
    return sums.sums(data)


def goals(portfolio_id: str, as_of_date: str) -> sums.Goals:
    with transaction() as session:
        data = reading.calculation_input(session, portfolio_id, as_of_date)
    return sums.goals(data)


def changes(portfolio_id: str, before: str, after: str) -> ListComparison:
    return compare(impact(portfolio_id, before), impact(portfolio_id, after))


def _reported(pool: Pool, rates: dict[str, float]) -> list[ReportedFigure]:
    left_out, doubted = not_counted(pool, Rules(), rates), doubts(pool, rates)
    return [ReportedFigure(
        **f.model_dump(), not_counted=left_out.get(f.ref), rule=rule_of(left_out.get(f.ref)), doubt=doubted.get(f.ref),
        stages=stage_parts(f, pool) if f.field == "ghg_avoided" else [],
        financed_part=said(f, pool) if f.field in MEASURES else None, share_open=f.field == "ghg_avoided" and f.ref not in left_out and share_open(f, pool)) for f in pool.figures if f.field not in criteria.PROFILE_ONLY]


def bond(security_id: str) -> BondDetail:
    """The terms of a bond, where it is held, and every figure of the reports about it."""
    with transaction() as session:
        security = session.get(SecurityModel, security_id)
        if security is None:
            raise NotFound("ARP does not know this bond.")
        issuer = bond_issuers(session, [security_id]).get(security_id)
        terms = session.get(BondTerms, security_id)
        held = session.execute(
            select(HoldingModel, PortfolioModel.name, BondList.eur_per_unit)
            .join(BondList, (BondList.portfolio_id == HoldingModel.portfolio_id) & (BondList.as_of_date == HoldingModel.as_of_date))
            .join(PortfolioModel, PortfolioModel.portfolio_id == HoldingModel.portfolio_id)
            .where(HoldingModel.kind == "portfolio", HoldingModel.security_id == security_id)
            .order_by(HoldingModel.as_of_date.desc(), PortfolioModel.name)).all()
        links, pools = reading.pools_of(session, [security_id])
        needed = {f.reference_currency for p in pools.values() for f in p.figures if f.reference_currency}
        day, stated = (held[0][0].as_of_date, held[0][2]) if held else (date.today().isoformat(), {})
        rates = reading.with_average_rates(stated, needed, int(day[:4]))
        own, confirmed = links.get(security_id, []), {link.pool.pool_id: link.confirmed_by for link in sign_off.links_of(session, pools, [security_id]).get(security_id, [])}
        checked, found = sign_off.checks_of_bond(session, security_id, pools, int(day[:4]))
        return BondDetail(
            checks=checked, exclusions=found,
            criteria=criteria.profile([(link.relation, pools[link.pool_id]) for link in own], terms.issue_year if terms else None, int(day[:4]), rates),
            security_id=security_id, isin=security.isin, name=security.name, currency=security.currency,
            issuer=session.get_one(Company, issuer).name if issuer else None,
            **({key: getattr(terms, key) for key in intake.TERMS} if terms else {}),
            held=[HeldOn(portfolio_id=h.portfolio_id, portfolio=name, as_of_date=h.as_of_date, nominal=h.quantity, market_value_eur=h.market_value_eur)
                  for h, name, _ in held],
            pools=[PoolOfBond(
                **pools[link.pool_id].model_dump(include={"pool_id", "name", "level", "allocated_share", "report_state"}), relation=link.relation, confirmed_by=confirmed[link.pool_id],
                figures=_reported(pools[link.pool_id], rates), taxonomy=taxonomy(pools[link.pool_id]) if link.relation == "covers" else None) for link in own])


def add_list(new: NewList, sheet: list[tuple[int, dict]], by: str) -> AddedList:
    """Stores a dated list from a sheet. Bonds and issuers ARP does not know yet are added with it."""
    file = read_list(sheet)
    portfolio_id = new.portfolio_id or new.portfolio.strip()
    entry = ListEntry(
        portfolio_id=portfolio_id, portfolio=new.portfolio, as_of_date=new.as_of_date, volume_eur=new.volume_eur,
        eur_per_unit=rates_from_prices(file), source=new.source, positions=file.positions)
    written = import_package(Package(bonds=file.bonds, lists=[entry]), by)
    return AddedList(
        portfolio_id=portfolio_id, as_of_date=new.as_of_date.isoformat(), already_there=written.lists == 0, new_bonds=written.bonds, new_issuers=written.issuers)


def save_calculation(portfolio_id: str, as_of_date: str, by: str) -> reading.SavedCalculation:
    with transaction() as session:
        return reading.save_calculation(session, portfolio_id, as_of_date, by)


def saved_calculations(portfolio_id: str) -> SavedCalculations:
    with transaction() as session:
        return SavedCalculations(calculations=reading.saved_calculations(session, portfolio_id))


def checked_calculation(calculation_id: uuid.UUID) -> reading.CheckedCalculation:
    with transaction() as session:
        return reading.checked_calculation(session, calculation_id)


def figures_to_check(portfolio_id: str, as_of_date: str, reports: Path) -> checking.ToCheck:
    with transaction() as session:
        data = reading.calculation_input(session, portfolio_id, as_of_date)
    return checking.to_check(data, reports)


def check_figure(figure_id: int, seen: FigureCheck, by: str) -> None:
    with transaction() as session:
        checking.confirm(session, figure_id, seen.value, seen.wrong, by)


def look_again(portfolio_id: str, as_of_date: str, reports: Path) -> checking.LookedAgain:
    with transaction() as session:
        return checking.look_again(session, reading.calculation_input(session, portfolio_id, as_of_date), reports)


def store_reports(folder: Path, reports: Path) -> int:
    """Copies the PDFs of a folder into ARP, so that their pages can be shown and searched; returns how many are new."""
    reports.mkdir(parents=True, exist_ok=True)
    new = [f for f in sorted(folder.iterdir()) if f.suffix.lower() == ".pdf" and not (reports / f.name).exists()]
    for f in new:
        shutil.copyfile(f, reports / f.name)
    return len(new)


def impact_workbook(portfolio_id: str, as_of_date: str) -> bytes:
    with transaction() as session:
        data = reading.calculation_input(session, portfolio_id, as_of_date)
        more = sign_off.sheets_of(session, data)
    return workbook(data, calculate(data), more)


def bond_checks(portfolio_id: str, as_of_date: str) -> ChecksOfList:
    with transaction() as session:
        return sign_off.checks_of_list(session, reading.calculation_input(session, portfolio_id, as_of_date))


def confirm_assignment(security_id: str, pool_id: str, by: str) -> None:
    with transaction() as session:
        sign_off.confirm_assignment(session, security_id, pool_id, by)


def release_state(calculation_id: uuid.UUID) -> sign_off.ReleaseState:
    with transaction() as session:
        row = session.get(ImpactCalculation, calculation_id)
        if row is None:
            raise NotFound("ARP has no such calculation.")
        return sign_off.ReleaseState(missing=sign_off.missing_for_release(session, row))


def release(calculation_id: uuid.UUID, by: str, approves_own: bool) -> None:
    with transaction() as session:
        sign_off.release(session, calculation_id, by, approves_own)
        session.flush()
        _reports(session).put_if_absent(str(calculation_id), {"html": _make_report(session, calculation_id)})


def report_finds() -> report_search.Finds:
    with transaction() as session:
        return report_search.finds(session)


def decide_find(find_id: int, decision: report_search.Decision, by: str) -> None:
    with transaction() as session:
        report_search.decide(session, find_id, decision, by)


def calculation_package(calculation_id: uuid.UUID) -> bytes:
    with transaction() as session:
        return audit_package(reading.checked_calculation(session, calculation_id), session.get_one(ImpactCalculation, calculation_id).inputs)


def calculation_report(calculation_id: uuid.UUID) -> str:
    """The report for investors about a saved result. A draft is made from what was saved, so it always gives the same figures; the
    report of a released result is the file stored at the release, whatever has changed in ARP since."""
    with transaction() as session:
        if stored := _reports(session).get(str(calculation_id)):
            return stored["html"]
        return _make_report(session, calculation_id)


def _reports(session: Session) -> JsonDocumentRepo:
    return JsonDocumentRepo(session.connection(), "green_bond_investor_report")


def _make_report(session: Session, calculation_id: uuid.UUID) -> str:
    saved, row = reading.checked_calculation(session, calculation_id), session.get_one(ImpactCalculation, calculation_id)
    saved.result.derived = FullResult.model_validate(row.result).derived if row.result.get("estimates") else []  # as saved, not by today's rules
    return investor_report(saved, row.inputs, [] if saved.released_by else sign_off.missing_in_saved(saved.result, CalculationInput.model_validate(row.inputs)))
