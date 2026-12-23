"""Name, legal entity and style of a portfolio. Entity and style are portfolio tags (`entity:<name>`,
`style:active|passive`), so other tags stay untouched and no column is needed."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from arp.db.postgres_models import PortfolioModel
from arp.db.session import transaction
from arp.schemas.portfolio import Portfolio

ENTITY, STYLE = "entity:", "style:"

Label = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class UnknownPortfolio(LookupError):
    """No portfolio has this id."""

    def __init__(self, portfolio_id: str) -> None:
        super().__init__(f"Unknown portfolio '{portfolio_id}'")


class PortfolioPatch(BaseModel):
    """Only the fields that are sent change; a null or blank legal entity and a null style remove the tag."""

    model_config = ConfigDict(extra="forbid")
    name: Annotated[Label, StringConstraints(min_length=1)] = ""  # never stored: `model_fields_set` says what was sent
    legal_entity: Label | None = None
    style: Literal["active", "passive"] | None = None


def _tag_value(tags: list[str], prefix: str) -> str | None:
    return next((t.removeprefix(prefix) for t in tags if t.startswith(prefix)), None)


def legal_entity_of(tags: list[str]) -> str | None:
    return _tag_value(tags, ENTITY)


def style_of(tags: list[str]) -> str | None:
    return _tag_value(tags, STYLE)


def _with_tag(tags: list[str], prefix: str, value: str | None) -> list[str]:
    others = [t for t in tags if not t.startswith(prefix)]
    return [*others, f"{prefix}{value}"] if value else others


def patch_portfolio(dsn: str, portfolio_id: str, patch: PortfolioPatch) -> Portfolio:
    with transaction(dsn) as session:
        row = session.get(PortfolioModel, portfolio_id, with_for_update=True)
        if row is None:
            raise UnknownPortfolio(portfolio_id)
        sent = patch.model_fields_set
        if "name" in sent:
            row.name = patch.name
        if "legal_entity" in sent:
            row.tags = _with_tag(row.tags, ENTITY, patch.legal_entity)
        if "style" in sent:
            row.tags = _with_tag(row.tags, STYLE, patch.style)
        return Portfolio(portfolio_id=row.portfolio_id, name=row.name, tags=list(row.tags))
