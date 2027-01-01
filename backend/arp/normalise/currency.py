"""The currency of a printed amount, read from the report: the sign beside the number, and which dollar a bare "$" is."""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import lru_cache

from arp.normalise.units import lookup_scale, lookup_unit
from arp.schemas.common import DocType, DocumentChunk, SourceDocument
from arp.schemas.datapoints import PeriodValue

_COUNTRY = {
    "us": "USD", "unitedstates": "USD", "c": "CAD", "ca": "CAD", "cdn": "CAD", "canadian": "CAD", "a": "AUD", "au": "AUD",
    "australian": "AUD", "nz": "NZD", "newzealand": "NZD", "hk": "HKD", "hongkong": "HKD", "s": "SGD", "singapore": "SGD",
}
_DOLLARS = set(_COUNTRY.values())
# "U.S. dollars", "US$", "Cdn$", "USD"; never a bare "$" or "dollars"
_DOLLAR = (r"(?<![\w.])(?:(?P<land>U\.?\s?S\.?|United\s+States|Canadian|CDN\.?|Cdn\.?|Australian|New\s+Zealand|Hong\s+Kong|Singapore)\s*(?:[Dd]ollars?\b|\$)"
           r"|(?P<short>CA?|AU?|NZ|HK|S)\$|(?P<code>(?:US|CA|AU|NZ|HK|SG)D)\b)")
_NAMED_DOLLAR = re.compile(_DOLLAR)
_ANY = rf"(?:the\s+)?(?:{_DOLLAR}|(?P<other>euros?\b|pounds?\s+sterling\b|Swiss\s+francs?\b|(?:EUR|GBP|CHF|SEK|NOK|DKK|JPY|CNY|PLN|CZK|HUF|INR)\b|Indian\s+rupees?\b|[€£₹]))"
_OTHER = {"pound": "GBP", "pounds": "GBP", "£": "GBP", "swiss": "CHF", "euro": "EUR", "euros": "EUR", "€": "EUR", "indian": "INR", "₹": "INR"}
_SCALED = r"(?:thousand|million|billion)s?"
# Wordings that name the currency of the whole report.
_STATEMENTS = [re.compile(p, re.IGNORECASE) for p in (
    rf"\b(?:statements?|amounts?|figures?)\b[^.;]{{0,60}}?\b(?:presented|reported|expressed|stated)\s+in\s+(?:{_SCALED}\s+of\s+)?{_ANY}",
    rf"\b(?:reporting|presentation)\s+currency\b[^.;]{{0,40}}?{_ANY}",
    rf"{_ANY}\s+is\s+[^.;]{{0,40}}?\b(?:reporting|presentation)\s+currency\b",
    rf"\bcurrenc(?:y|ies)\s+other\s+than\s+{_ANY}",
)]
# What a bare "$" means: the reporting currency too, unless the report says it reports in one that is no dollar.
_DOLLAR_MEANS = [re.compile(
    rf"(?:\$|\bdollars?\b)[^.;]{{0,60}}?\b(?:refers?\s+to|means?|denotes?|stands?\s+for)\s+{_ANY}", re.IGNORECASE)]
# Wordings that may stand over one table only: they count when the report names no other dollar.
_HINTS = [re.compile(p, re.IGNORECASE) for p in (
    rf"\b(?:presented|reported|expressed|stated|shown)\s+in\s+(?:{_SCALED}\s+of\s+)?{_ANY}",
    rf"(?:\b(?:amounts?|figures?)\b|\$)[^.;]{{0,60}}?\b(?:are|is)\s+(?:in|to)\s+(?:{_SCALED}\s+of\s+)?{_ANY}",
    rf"\b{_SCALED}\s+of\s+{_ANY}",
    rf"{_ANY}\s+in\s+{_SCALED}\b",
    rf"\(\s*(?:in\s+)?{_ANY}\s*{_SCALED}\b",
)]
_OTHER_DOLLAR = re.compile(r"\$\s?Cdn\b|\bdollars?\s+(?:are|means?)\s+(?:Canadian|Australian)|\bcurrency\s+of\s+(?:Canada|Australia)\b", re.IGNORECASE)
_INDIAN_SCALE = re.compile(r"\b(?:crore|lakh)s?\b", re.IGNORECASE)
_FORM_10 = re.compile(r"\bform\s+10-[kq]", re.IGNORECASE)
_FORM_14A = re.compile(r"\bschedule\s+14a\b", re.IGNORECASE)
_COVER_CHARS = 5000
_PRINTED = re.compile(r"\d[\d.,]*\d|\d")
_SIGN = re.compile(r"((?:(?<![A-Za-z.])[A-Za-z.]{1,4})?[$€£¥₹])")
_SIGN_BEFORE = re.compile(r"(?<![A-Za-z.])([A-Za-z.]{0,4}[$€£¥₹])\s*[(\-–−]?\s*$")
_CODE = re.compile(r"\b[A-Z]{3}\b|\beuros?\b")
_AMOUNT = re.compile(r"(?:\b[A-Z]{3}|[$€£¥₹])\s?\d[\d.,]*\s?[A-Za-z]{0,8}\b|\b\d[\d.,]*\s?(?:[A-Za-z]{1,8}\s)?(?:[A-Z]{3}\b|[€£¥₹])")  # "EUR 500m", "500 million EUR"
_WORDS = re.compile(r"[^\W\d]{2,}")
# "Total allocated proceeds (USDm)": a label of three words or more, as "net proceeds" also stands in sentences
_LABEL_WITH_UNIT = re.compile(r"(?:(?P<label>[^\W\d]+(?:[ \t][^\W\d]+){2,})[ \t]*)?\((?:in )?(?P<unit>[^()\d]{1,16})\)")
_AMOUNT_UNIT = re.compile(r"(?P<before>[A-Z]{3}|[A-Z]{0,2}[$€£¥₹])?\s*(?P<scale>[A-Za-z]+)?\s*(?P<after>[A-Z]{3}|[€£¥₹])?")


def _code(m: re.Match) -> str:
    if land := m["land"] or m["short"]:
        return _COUNTRY[re.sub(r"[\s.]", "", land).lower()]
    word = m["code"] or m["other"]
    return _OTHER.get(word.split()[0].lower(), word.upper())


def _codes(patterns: list[re.Pattern], text: str) -> set[str]:
    return {_code(m) for p in patterns for m in p.finditer(text)}


@lru_cache(maxsize=32)
def report_currency(text: str) -> str | None:
    """The currency a report says it reports in; None when it says none or several, or only hints at one dollar and names
    another. A Form 10-K or 10-Q that names no other dollar is in US dollars: SEC rule S-X 3-20 has any other reporting
    currency disclosed prominently."""
    stated, hinted = _codes(_STATEMENTS, text), _codes(_HINTS, text)
    if not stated or stated & _DOLLARS:
        stated |= _codes(_DOLLAR_MEANS, text)
    if not stated and not hinted and _FORM_10.search(text, 0, _COVER_CHARS):
        hinted = {"USD"}
    if len(found := stated | hinted) != 1:
        return None
    others = _codes([_NAMED_DOLLAR], text) - found
    if not stated and found <= _DOLLARS and (others or _OTHER_DOLLAR.search(text)):
        return None
    return found.pop()


@lru_cache(maxsize=32)
def _in_rupees(text: str) -> bool:
    """Whether a report says it reports in rupees; that it also shows single tables in dollars does not matter for crore and lakh."""
    return "INR" in _codes(_STATEMENTS, text)


def _sign_beside(number: str, text: str) -> str | None:
    for m in re.finditer(rf"(?<![\d.,]){re.escape(number)}(?![.,]?\d)", text):
        if sign := _SIGN_BEFORE.search(text, max(0, m.start() - 12), m.start()):
            return sign[1]
    return None


def _unambiguous(sign: str) -> str | None:
    info = lookup_unit(sign)
    return info.canonical if info and info.dimension == "currency" and not info.ambiguous else None


def _only_sign(passages: list[str]) -> str | None:
    """The one currency a passage prints. A statement often has the sign in its first and last row only."""
    found = {_unambiguous(m[1]) or m[1] for t in passages for m in _SIGN.finditer(t)}
    found |= {code for t in passages for w in _CODE.findall(t) if (code := _unambiguous(w))}
    return found.pop() if len(found) == 1 else None


def printed_currency(
    pv: PeriodValue, documents: Mapping[str, SourceDocument], passages: Mapping[str, DocumentChunk] | None = None,
) -> str | None:
    """The currency printed with the value, for a unit that names none ("In millions"): the sign beside the number in the raw
    text or a cited quote. Without one, the only currency of the cited passages, if the report says it reports in it.
    A "$" becomes the report's dollar, and stays "$" when the report does not settle which one it is."""
    if len(unit := {_code(m) for m in _NAMED_DOLLAR.finditer(pv.unit_text or "")}) == 1:
        return unit.pop()
    own = {report_currency(doc.full_text) for c in pv.citations if (doc := documents.get(c.doc_id))}
    report = own.pop() if len(own) == 1 else None
    texts = [pv.raw_value_text or "", *(c.quote for c in pv.citations)]
    number = _PRINTED.search(pv.raw_value_text or "")
    sign = "$" if re.search(r"\$|dollar", pv.unit_text or "", re.IGNORECASE) else next(
        (s for t in texts if number and (s := _sign_beside(number[0], t))), None)
    if not sign and _INDIAN_SCALE.search(pv.unit_text or "") and any(_in_rupees(doc.full_text) for c in pv.citations if (doc := documents.get(c.doc_id))):
        return "INR"  # "(I in crore)": the PDF lost the rupee sign
    if not sign and pv.unit_text:  # a unit without a currency, not a value whose unit was never read
        sign = _only_sign([
            p.text for id_, p in (passages or {}).items() for c in pv.citations if c.passage_id == id_ or (c.quote and c.quote in p.text)])
        if sign and report and report != sign and (sign != "$" or report not in _DOLLARS):
            return None  # another amount's: a euro bond beside a table in dollars
        if sign != "$" and not report:
            return None
    if sign != "$":
        return _unambiguous(sign) if sign else None
    dollars = {_code(m) for t in texts for m in _NAMED_DOLLAR.finditer(t)} | ({report} if report else set())
    cited = [documents.get(c.doc_id) for c in pv.citations]
    if not dollars & _DOLLARS and cited and all(doc and _proxy_statement(doc.full_text, doc.doc_type == DocType.PROXY_DEF14A) for doc in cited):
        return "USD"
    return dollars.pop() if len(dollars) == 1 and dollars <= _DOLLARS else "$"


@lru_cache(maxsize=32)
def _proxy_statement(text: str, filed_as_one: bool) -> bool:
    """A proxy statement to the SEC that names no other dollar: item 402 of Regulation S-K has every amount of pay reported in US dollars."""
    return (filed_as_one or bool(_FORM_14A.search(text, 0, _COVER_CHARS))) and _codes([_NAMED_DOLLAR], text) <= {"USD"} and not _OTHER_DOLLAR.search(text)


def unit_of_same_label(report: str, page: str) -> tuple[str, str] | None:
    """(unit, label) for an amount whose page prints no unit: a label on that page stands elsewhere in the report with the unit
    in brackets, "Total allocated proceeds (USDm)". Only when the report prints one such unit throughout and the page names no
    currency or scale of its own, beside whole amounts such as "EUR 500m"."""
    labels = _money_labels(report)
    if len({"".join(unit.split()).casefold() for _, unit in labels}) != 1 or _names_a_unit(page):
        return None
    words = f" {_plain(page)} "
    return next(((unit, label) for label, unit in labels if label and re.search(rf" {re.escape(_plain(label))} (?![(\[])", words)), None)


def _names_a_unit(page: str) -> bool:
    rest = _AMOUNT.sub(" ", page)
    return bool(_SIGN.search(rest) or _codes([re.compile(_ANY, re.IGNORECASE)], rest)
                or any(lookup_scale(w) or _is_money(w) for w in _WORDS.findall(rest)))


@lru_cache(maxsize=32)
def _money_labels(text: str) -> tuple[tuple[str | None, str], ...]:
    """Every unit of money in brackets with the label before it, None where it has no such label."""
    return tuple((m["label"], m["unit"].strip()) for m in _LABEL_WITH_UNIT.finditer(text) if _is_money(m["unit"].strip()))


def _is_money(unit: str) -> bool:
    m = _AMOUNT_UNIT.fullmatch(unit)
    named = m and [c for c in (m["before"], m["after"]) if c]
    return bool(named) and len(named) == 1 and lookup_unit(named[0]) is not None and lookup_unit(named[0]).dimension == "currency" \
        and (m["scale"] is None or lookup_scale(m["scale"]) is not None)


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold()
