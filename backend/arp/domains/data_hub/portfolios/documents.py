"""The saved documents of the Portfolios workspace, shared by all users, last write wins: dashboards, sets of exclusion
rules and views of the holdings table. Owns their shapes; the figures of a widget are computed in the browser."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from arp.db.json_document_repo import JsonDocumentRepo

Kind = Literal["dashboards", "rule-sets", "holdings-views"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Group = Literal["sector", "region", "country", "company", "transition_grade", "esg_criterion", "esg_score"]
Measure = Literal["weight", "market_value", "financed_emissions", "per_eur_m", "esg", "waci", "holdings"]
Chart = Literal[
    "bar", "line", "ranking", "lollipop", "stacked", "donut", "treemap", "waffle", "diverging", "scatter", "heatmap", "small"
]
TextCriterion = Literal["sector", "region", "country", "transition_grade", "company"]
NumberCriterion = Literal[
    "esg_below", "controversy_from", "intensity_above", "coal_above", "oil_gas_above", "tobacco_above", "weapons_above"
]
FlagCriterion = Literal["norms_violation", "controversial_weapons"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PortfolioWidget(_Strict):
    id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    title: Name
    group: Group
    measure: Measure
    show: Literal["chart", "table"]
    chart: Chart
    split_by: Group | None = None
    width: Literal[2, 3, 6]  # of 6 columns


class PortfolioDashboardIn(_Strict):
    name: Name
    widgets: Annotated[list[PortfolioWidget], Field(max_length=30)]


class ExclusionRule(_Strict):
    criterion: TextCriterion | NumberCriterion | FlagCriterion
    value: StrictBool | Annotated[float, Field(allow_inf_nan=False)] | Name = True

    @model_validator(mode="after")
    def _value_fits_criterion(self) -> ExclusionRule:
        if self.criterion in FlagCriterion.__args__:
            fits, need = self.value is True, "true"
        elif self.criterion in TextCriterion.__args__:
            fits, need = isinstance(self.value, str), "a text"
        else:
            fits, need = isinstance(self.value, float), "a number"
        if not fits:
            raise ValueError(f"The value of '{self.criterion}' must be {need}")
        return self


class ExclusionRuleSetIn(_Strict):
    name: Name
    rules: Annotated[list[ExclusionRule], Field(max_length=100)]
    redistribute: Literal["all", "sector"] = "all"


class HoldingsViewIn(_Strict):
    name: Name
    columns: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=64)]], Field(max_length=50)]


class PortfolioDashboard(PortfolioDashboardIn):
    id: str


class ExclusionRuleSet(ExclusionRuleSetIn):
    id: str


class HoldingsView(HoldingsViewIn):
    id: str


DocumentIn = PortfolioDashboardIn | ExclusionRuleSetIn | HoldingsViewIn
Document = PortfolioDashboard | ExclusionRuleSet | HoldingsView

# kind -> (namespace in `app_documents`, what its documents look like)
_KINDS: dict[Kind, tuple[str, type[DocumentIn]]] = {
    "dashboards": ("portfolio_dashboards", PortfolioDashboardIn),
    "rule-sets": ("portfolio_rule_sets", ExclusionRuleSetIn),
    "holdings-views": ("portfolio_holdings_views", HoldingsViewIn),
}


def _repo(dsn: str, kind: Kind) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, _KINDS[kind][0])


def saved_documents(dsn: str, kind: Kind) -> list[dict]:
    documents = [{"id": key, **payload} for key, payload in _repo(dsn, kind).list_items()]
    return sorted(documents, key=lambda d: (d["name"].casefold(), d["id"]))


def save_document(dsn: str, kind: Kind, document_id: str, body: DocumentIn) -> dict:
    """Creates or replaces a document; ValueError when `body` is a document of another kind."""
    if not isinstance(body, _KINDS[kind][1]):
        raise ValueError(f"This is not a document of the kind '{kind}'")
    payload = body.model_dump(mode="json")
    _repo(dsn, kind).put(document_id, payload)
    return {"id": document_id, **payload}


def delete_document(dsn: str, kind: Kind, document_id: str) -> bool:
    return _repo(dsn, kind).delete(document_id)
