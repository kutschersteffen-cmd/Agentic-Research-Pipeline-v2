"""The currency of a printed amount, read from the report: the sign beside the number, and which dollar a bare "$" is."""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import lru_cache

from arp.normalise.units import lookup_unit
from arp.schemas.common import DocumentChunk, SourceDocument
from arp.schemas.datapoints import PeriodValue

_COUNTRY = {
    "us": "USD", "unitedstates": "USD", "c": "CAD", "ca": "CAD", "canadian": "CAD", "a": "AUD", "au": "AUD", "australian": "AUD",
    "nz": "NZD", "newzealand": "NZD", "hk": "HKD", "hongkong": "HKD", "s": "SGD", "singapore": "SGD",
}
# "U.S. dollars", "US$", "USD"; never a bare "$" or "dollars"
_NAMED = (r"(?<![\w.])(?:(?P<land>U\.?\s?S\.?|United\s+States|Canadian|Australian|New\s+Zealand|Hong\s+Kong|Singapore)\s*(?:dollars?\b|\$)"
          r"|(?P<short>CA?|AU?|NZ|HK|S)\$|(?P<code>(?:US|CA|AU|NZ|HK|SG)D)\b)")
_SCALED = r"(?:thousands|millions|billions)"
_NAMED_DOLLAR = re.compile(_NAMED)
# Sentences that name the currency of the whole report, not of one bond or one contract.
_STATEMENTS = [re.compile(p, re.IGNORECASE) for p in (
    rf"\b(?:presented|reported|expressed|stated|shown)\s+in\s+(?:{_SCALED}\s+of\s+)?{_NAMED}",
    rf"\b(?:reporting|presentation)\s+currency\b[^.;]{{0,40}}?{_NAMED}",
    rf"\b{_SCALED}\s+of\s+{_NAMED}",
    rf"{_NAMED}\s+in\s+{_SCALED}\b",
    rf"\btranslated\s+(?:in)?to\s+{_NAMED}",
)]
_FORM_10 = re.compile(r"\bform\s+10-[kq]", re.IGNORECASE)
_COVER_CHARS = 5000
_PRINTED = re.compile(r"\d[\d.,]*\d|\d")
_SIGN = re.compile(r"((?:(?<![A-Za-z.])[A-Za-z.]{1,4})?[$€£¥])")
_SIGN_BEFORE = re.compile(r"(?<![A-Za-z.])([A-Za-z.]{0,4}[$€£¥])\s*[(\-–−]?\s*$")
_CODE = re.compile(r"\b[A-Z]{3}\b|\beuros?\b")


def _codes(matches) -> set[str]:
    return {(m["code"] or _COUNTRY[re.sub(r"[\s.]", "", m["land"] or m["short"]).lower()]).upper() for m in matches}


@lru_cache(maxsize=32)
def report_dollar(text: str) -> str | None:
    """Which dollar a report's bare "$" is: the one it says it reports in, None when it names none or several. A Form 10-K or
    10-Q that names none is in US dollars: SEC rule S-X 3-20 has any other reporting currency disclosed prominently."""
    stated = _codes(m for p in _STATEMENTS for m in p.finditer(text))
    if stated:
        return stated.pop() if len(stated) == 1 else None
    return "USD" if _FORM_10.search(text, 0, _COVER_CHARS) else None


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
    text or a cited quote, else the only one of the cited passages.
    A "$" becomes the report's dollar, and stays "$" when the report does not settle which one it is."""
    texts = [pv.raw_value_text or "", *(c.quote for c in pv.citations)]
    if re.search(r"\$|dollar", pv.unit_text or "", re.IGNORECASE):
        sign: str | None = "$"
    else:
        number = _PRINTED.search(pv.raw_value_text or "")
        sign = next((s for t in texts if number and (s := _sign_beside(number[0], t))), None)
        if not sign and pv.unit_text:  # a unit without a currency, not a value whose unit was never read
            sign = _only_sign([
                p.text for id_, p in (passages or {}).items() for c in pv.citations if c.passage_id == id_ or (c.quote and c.quote in p.text)])
    if sign != "$":
        return _unambiguous(sign) if sign else None
    dollars = _codes(m for t in (pv.unit_text or "", *texts) for m in _NAMED_DOLLAR.finditer(t))
    dollars |= {d for c in pv.citations if (doc := documents.get(c.doc_id)) and (d := report_dollar(doc.full_text))}
    return dollars.pop() if len(dollars) == 1 else "$"
