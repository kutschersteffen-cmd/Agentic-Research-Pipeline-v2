"""The eight engagement themes and which one an engagement belongs to (spec `engagement-desk`, decision 3)."""

from __future__ import annotations

from typing import Literal, NamedTuple

ThemeId = Literal[
    "corporate_governance", "nature", "transition", "ai", "supply_chain_human_rights", "norm_violations",
    "financial_matters", "individual",
]
INDIVIDUAL = "individual"


class Theme(NamedTuple):
    name: str
    fir_themes: tuple[str, ...] = ()
    stored_themes: tuple[str, ...] = ()  # how older rows of `stw_engagements.theme` name it


THEMES: dict[str, Theme] = {
    "corporate_governance": Theme(
        "Corporate Governance", ("governance_board_pay", "shareholder_rights", "business_ethics"),
        ("board_governance", "executive_compensation", "lobbying_disclosure")),
    "nature": Theme("Nature", ("natural_capital", "resources_circular", "pollution"), ("nature", "biodiversity")),
    "transition": Theme("Transition", ("climate_mitigation", "climate_adaptation"), ("climate_transition", "climate")),
    "ai": Theme("AI", ("digital_responsibility",), ("ai",)),
    "supply_chain_human_rights": Theme(
        "Supply Chain & Human Rights", ("human_capital", "human_rights", "communities"), ("supply_chain_labour", "human_rights")),
    "norm_violations": Theme("Norm Violations", (), ("governance_controversy",)),
    "financial_matters": Theme("Financial Matters", ("tax_accounting",)),
    INDIVIDUAL: Theme("Individual"),
}
_BY_NAME = {t.name.lower(): theme_id for theme_id, t in THEMES.items()}
_BY_FIR_THEME = {fir: theme_id for theme_id, t in THEMES.items() for fir in t.fir_themes}
_BY_STORED_THEME = {stored: theme_id for theme_id, t in THEMES.items() for stored in t.stored_themes}


def _named(text: str, names: dict[str, str] | None) -> str | None:
    """The theme with this default name, or with this name today; `names` is `theme_texts.current_names`."""
    wanted = " ".join(text.split()).lower()
    return _BY_NAME.get(wanted) or next((theme_id for theme_id, name in (names or {}).items() if name.lower() == wanted), None)


def theme_named(text: str, names: dict[str, str] | None = None) -> str | None:
    """The theme a person means by `text`: its name or its id, whatever the case."""
    cleaned = " ".join(text.split()).lower()
    return _named(text, names) or (cleaned if cleaned in THEMES else None)


def theme_of(theme_id: str | None, theme: str | None, fir_theme: str | None, names: dict[str, str] | None = None) -> str:
    """The theme of an engagement. Everything unknown is `individual`, so ask `theme_id` alone for a real one of those."""
    if theme_id in THEMES:
        return theme_id
    stored = (theme or "").strip().lower()
    return _named(stored, names) or _BY_FIR_THEME.get(fir_theme or "") or _BY_STORED_THEME.get(stored) or INDIVIDUAL
