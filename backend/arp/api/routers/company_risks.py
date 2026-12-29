"""Company risks (spec company-risks): collected from annual reports, sorted, compared, and handed to research. The work lives in
`arp.domains.rd_lab.company_risks`. Router auth is `authorize`: a viewer reads, an analyst starts work and decides."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.data_hub import public as data_hub
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import company_risks as risks

router = APIRouter(prefix="/api/company-risks", tags=["company-risks"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ScopeChoice(BaseModel):
    value: str
    name: str
    companies: int


class RisksState(risks.RisksWork):
    decisions: risks.RiskDecisions
    companies: int = Field(description="Companies with a stored annual report and a known sector.")
    sectors: list[ScopeChoice]
    themes: list[ScopeChoice]
    open_theses: dict[str, int] = Field(description="Per risk the theses that wait for a decision.")


class YearsIn(_Body):
    sector: str = Field(min_length=1, max_length=200)


class NameIn(_Body):
    name: str = Field(max_length=60, description="Empty brings the original name back.")


class LossesIn(_Body):
    choice: Literal["open", "left_out", "added"]


class ThesisDecisionIn(_Body):
    choice: risks.Choice | None = Field(description="null takes the decision back.")


class CompanyEffect(risks.RiskShockEffect):
    company: int


class RiskEffect(BaseModel):
    shock: risks.RiskShock
    effects: list[CompanyEffect] = Field(description="Companies that name the risk and report their operating income.")
    without_figures: int
    other_model: int = Field(description="Financials and real estate: their cash flows need another calculation.")


class ReportedTariffs(BaseModel):
    costs: list[risks.TariffCost]
    cash: list[risks.RiskMeasure] = Field(description="Tariffs paid and refunds of them, as sentences.")


Word = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class FolderRef(BaseModel):
    folder_id: str


def store(settings: Settings = Depends(settings_dep)) -> risks.CompanyRiskStore:
    return risks.CompanyRiskStore(require_dsn(settings))


def folders(settings: Settings = Depends(settings_dep)) -> rd_lab.ResearchFolderStore:
    return rd_lab.ResearchFolderStore(require_dsn(settings))


Store = Annotated[risks.CompanyRiskStore, Depends(store)]
Folders = Annotated[rd_lab.ResearchFolderStore, Depends(folders)]
App = Annotated[Settings, Depends(settings_dep)]
User = Annotated[Principal, Depends(current_user)]


@router.get("")
def get_state(kept: Store, settings: App) -> RisksState:
    dsn = require_dsn(settings)
    choices = risks.choices(dsn)
    titles = {t.taxonomy_id: t.name for t in rd_lab.TaxonomyStore(dsn).list_all()} if choices.themes else {}
    waiting = {key: sum(t.choice is None for t in found.theses) for key, found in kept.all_theses().items()}
    return RisksState(
        **kept.state().model_dump(), decisions=kept.decisions(), companies=sum(choices.sectors.values()),
        sectors=[ScopeChoice(value=s, name=s, companies=n) for s, n in sorted(choices.sectors.items())],
        themes=[ScopeChoice(value=t, name=titles[t], companies=n) for t, n in sorted(choices.themes.items()) if t in titles],
        open_theses={key: n for key, n in waiting.items() if n})


@router.post("/collect", status_code=202)
def collect(scope: risks.RiskScope, settings: App, user: User) -> risks.RisksWork:
    """Reads and sorts the risks in the background. It costs nothing; the finished collection replaces the one before."""
    return risks.start_collection(require_dsn(settings), scope, user.user_id, settings)


@router.get("/overview")
def get_overview(kept: Store) -> risks.RisksOverview:
    return kept.overview()


@router.get("/years")
def get_years(kept: Store) -> risks.RiskYears | None:
    return kept.years()


@router.post("/years", status_code=202)
def compare_years(body: YearsIn, settings: App, user: User) -> risks.RisksWork:
    """Loads the two older annual reports of every company in the sector from the SEC, slowly, and compares them."""
    return risks.start_years(require_dsn(settings), body.sector, user.user_id, settings)


@router.put("/names/{key}")
def rename(key: str, body: NameIn, kept: Store) -> risks.RiskDecisions:
    return kept.rename(key, body.name)


@router.put("/losses")
def decide_losses(body: LossesIn, kept: Store) -> risks.RiskDecisions:
    """Whether 'losses and swings in results' becomes a category. It counts from the next collection on."""
    return kept.decide_losses(body.choice)


@router.get("/risks/{key}")
def get_risk(key: str, kept: Store) -> risks.RiskDetail:
    return kept.risk(key)


@router.get("/risks/{key}/effect")
def get_effect(key: str, shock: Annotated[risks.RiskShock, Query()], kept: Store, settings: App) -> RiskEffect:
    """The same change for every company that names the risk. Without any change given, the one that fits the line of the risk."""
    companies, named = kept.overview().companies, [m.company for m in kept.risk(key).mentions]
    if not shock.model_fields_set:
        shock = risks.first_shock(key)
    counted = [i for i in named if companies[i].sector not in risks.OTHER_MODEL]
    reported = data_hub.last_reported_year(require_dsn(settings), risks.FIGURES)
    effects = {i: risks.effect(risks.Figures.model_validate(year), shock) for i in counted if (year := reported.get(companies[i].company_id))}
    known = [CompanyEffect(company=i, **e.model_dump()) for i, e in effects.items() if e]
    return RiskEffect(shock=shock, effects=known, without_figures=len(counted) - len(known), other_model=len(named) - len(counted))


@router.get("/tariffs/reported")
def get_reported_tariffs(kept: Store, settings: App) -> ReportedTariffs:
    """What the companies state themselves, beside their last reported year."""
    said = kept.tariffs()
    companies = kept.overview().companies
    reported = data_hub.last_reported_year(require_dsn(settings), risks.FIGURES)
    figures = {c.company: risks.Figures.model_validate(year) for c in said.costs if (year := reported.get(companies[c.company].company_id))}
    return ReportedTariffs(costs=risks.beside_figures(said.costs, figures), cash=said.cash)


@router.get("/themes/{taxonomy_id}")
def get_theme_risks(taxonomy_id: str, kept: Store, settings: App) -> risks.ThemeRisks:
    return risks.risks_of_theme(kept, risks.theme_companies(require_dsn(settings), taxonomy_id))


@router.get("/namers")
def get_namers(word: Annotated[list[Word], Query(min_length=1, max_length=40)], kept: Store, settings: App) -> risks.RiskNamers:
    """The companies whose risk section holds one of the words, each with the sentence."""
    companies = kept.overview().companies
    return risks.namers(data_hub.sections_saying(require_dsn(settings), risks.whole_words(word), "risk_factors"), companies, word)


@router.get("/risks/{key}/theses")
def get_theses(key: str, kept: Store) -> risks.RiskTheses:
    return kept.theses(key)


@router.post("/risks/{key}/theses", status_code=202)
def propose_theses(key: str, settings: App, user: User) -> risks.RiskTheses:
    """The language model proposes theses from what the companies say. It costs money, so a person starts it."""
    return risks.start_theses(require_dsn(settings), key, user.user_id, settings)


@router.put("/risks/{key}/theses/{thesis_id}")
def decide_thesis(key: str, thesis_id: str, body: ThesisDecisionIn, kept: Store, opened: Folders, user: User) -> risks.RiskTheses:
    """`research` opens a research folder for the thesis; `watch` only keeps it."""
    if body.choice == "research":
        risks.research_thesis(kept, opened, key, thesis_id, user.user_id)
        return kept.theses(key)
    return kept.decide_thesis(key, thesis_id, body.choice, user.user_id)


@router.post("/risks/{key}/companies/{company_id}/research", status_code=201)
def research_company_risk(key: str, company_id: str, kept: Store, opened: Folders, user: User) -> FolderRef:
    return FolderRef(folder_id=risks.research_company_risk(kept, opened, key, company_id, user.user_id).folder_id)


@router.get("/companies/{company_id}/value")
def get_company_value(company_id: str, kept: Store, opened: Folders) -> risks.CompanyRiskValue:
    """The research folders about risks of this company, and what the calculated ones do to its value together."""
    _, company = risks.find_company(kept.overview().companies, company_id)
    return risks.company_risk_value(company_id, company.name, opened.all())
