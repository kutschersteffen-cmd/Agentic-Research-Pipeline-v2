"""What a person can change about the eight themes (spec `engagement-desk`, slice 4): name, what it covers and the pillar it
counts under in reports. The ids and which engagement belongs to which theme are `themes.py`."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import AppDocument
from arp.domains.stewardiq.desk.lists import STALE, DeskError
from arp.domains.stewardiq.desk.themes import THEMES

NAMESPACE, KEY = "engagement_themes", "themes"
Pillar = Literal["E", "S", "G"]


class ThemeText(BaseModel):
    name: str
    covers: str
    pillar: Pillar | None = None


class ThemeTexts(BaseModel):
    version: int = 0
    themes: dict[str, ThemeText]


_SHIPPED: dict[str, tuple[str, Pillar | None]] = {
    "corporate_governance": ("Board, pay, shareholder rights", "G"),
    "nature": ("Water, forests, land use", "E"),
    "transition": ("Emissions, energy, investment plans", "E"),
    "ai": ("Use of AI, rules and responsibility", "G"),
    "supply_chain_human_rights": ("Suppliers, wages, working conditions", "S"),
    "norm_violations": ("Breaches of international standards", "S"),
    "financial_matters": ("Debt, refinancing, use of capital", "G"),
    "individual": ("Own text per company", None),
}


def _read(doc: dict | None) -> ThemeTexts:
    """The stored texts over the shipped ones."""
    shipped = {theme_id: {"name": THEMES[theme_id].name, "covers": covers, "pillar": pillar} for theme_id, (covers, pillar) in _SHIPPED.items()}
    doc = doc or {}
    return ThemeTexts(version=doc.get("version", 0), themes=shipped | doc.get("themes", {}))


def theme_texts(session: Session) -> ThemeTexts:
    document = session.get(AppDocument, (NAMESPACE, KEY))
    return _read(document.payload if document else None)


def current_names(session: Session) -> dict[str, str]:
    """Theme id -> its name today."""
    return {theme_id: theme.name for theme_id, theme in theme_texts(session).themes.items()}


def change_theme(dsn: str, theme_id: str, new: ThemeText, version: int) -> None:
    if set(new.name) & set(",;"):
        raise DeskError(422, "A theme name has no comma and no semicolon: they separate the themes in the list file.")

    def updated(doc: dict | None) -> dict:
        texts = _read(doc)
        if texts.version != version:
            raise DeskError(409, STALE)
        others = {name.lower() for other, text in texts.themes.items() if other != theme_id for name in (text.name, THEMES[other].name)}
        if new.name.lower() in others:
            raise DeskError(422, "Another theme has this name.")
        texts.themes[theme_id] = new
        return {"version": version + 1, "themes": {t: text.model_dump() for t, text in texts.themes.items()}}

    JsonDocumentRepo(dsn, NAMESPACE).update(KEY, updated)
