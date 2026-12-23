"""Readable names for the codes stored with the votes: categories, votes and countries (spec voting-dashboards, slice F)."""

from __future__ import annotations

from arp.domains.stewardiq.vds_load import COUNTRY_CODES

CATEGORY_NAMES = {  # the N-PX categories; the ones left out read well in sentence case
    "SECTION 14A SAY-ON-PAY VOTES": "Say on pay",
    "AUDIT-RELATED": "Audit",
    "SHAREHOLDER RIGHTS AND DEFENSES": "Shareholder rights",
    "ENVIRONMENT OR CLIMATE": "Environment and climate",
    "HUMAN RIGHTS OR HUMAN CAPITAL/WORKFORCE": "Human rights and workforce",
    "DIVERSITY, EQUITY, AND INCLUSION": "Diversity and inclusion",
}
_VOTE_NAMES = {"do_not_vote": "Did not vote"}
_COUNTRY_NAMES = {code: name for name, code in COUNTRY_CODES.items()} | {  # codes the filing and ISINs add
    "US": "United States", "AN": "Netherlands Antilles", "BR": "Brazil", "CL": "Chile", "CN": "China", "CO": "Colombia", "CW": "Curacao",
    "CY": "Cyprus", "CZ": "Czech Republic", "EG": "Egypt", "GR": "Greece", "HU": "Hungary", "ID": "Indonesia", "IL": "Israel", "IM": "Isle of Man",
    "IN": "India", "KW": "Kuwait", "KY": "Cayman Islands", "KZ": "Kazakhstan", "LR": "Liberia", "MX": "Mexico", "MY": "Malaysia", "PA": "Panama",
    "PE": "Peru", "PH": "Philippines", "QA": "Qatar", "SA": "Saudi Arabia", "TH": "Thailand", "TR": "Turkey", "AE": "United Arab Emirates",
    "ZA": "South Africa",
}  # fmt: skip


def _sentence_case(code: str) -> str:
    return code.replace("_", " ").capitalize()


def category_name(code: str) -> str:
    return CATEGORY_NAMES.get(code) or _sentence_case(code)


def vote_name(code: str | None) -> str:
    return _VOTE_NAMES.get(code or "") or _sentence_case(code or "")


def country_name(code: str) -> str:
    """Votes from the vote files already carry a name where the loader knows no code."""
    return _COUNTRY_NAMES.get(code, code)
