"""The tagged numbers of a filing's own HTML (inline XBRL): `ix:nonFraction` elements with their context. A proxy statement tags its
pay-versus-performance table this way (`ecd:` concepts); the text a fetch keeps has no tags, so this reads the HTML."""

from __future__ import annotations

import re
from dataclasses import dataclass

from arp.ingestion.xbrl_models import fiscal_year_of

_CONTEXT = re.compile(r"<xbrli:context\b[^>]*\bid=\"([^\"]+)\"[^>]*>(.*?)</xbrli:context>", re.S | re.I)
_END = re.compile(r"<xbrli:(?:endDate|instant)>\s*(\d{4}-\d{2}-\d{2})\s*</xbrli:(?:endDate|instant)>", re.I)
_FACT = re.compile(r"<ix:nonFraction\b([^>]*)>(.*?)</ix:nonFraction>", re.S | re.I)
_ATTR = re.compile(r"([\w:.-]+)=\"([^\"]*)\"")
_TAGS = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Tagged:
    name: str  # `ecd:PeoTotalCompAmt`
    year: int | None  # the fiscal year of its context
    value: float


def _number(text: str, attrs: dict[str, str]) -> float | None:
    cleaned = _TAGS.sub("", text).replace("\xa0", " ").strip()
    if cleaned in ("", "-", "—", "–"):
        return 0.0 if "zerodash" in attrs.get("format", "") else None
    try:
        value = float(cleaned.replace(",", "").replace(" ", ""))
    except ValueError:
        return None
    value *= 10 ** int(attrs.get("scale") or 0)
    return -value if attrs.get("sign") == "-" else value


def tagged_numbers(html: str, names: tuple[str, ...]) -> list[Tagged]:
    """Every tagged number of these concepts, with the fiscal year of its context; a value that is not a plain number is left out."""
    years = {cid: (fiscal_year_of(m.group(1)) if (m := _END.search(body)) else None) for cid, body in _CONTEXT.findall(html)}
    found = []
    for attrs_text, body in _FACT.findall(html):
        attrs = dict(_ATTR.findall(attrs_text))
        if attrs.get("name") not in names or (value := _number(body, attrs)) is None:
            continue
        found.append(Tagged(attrs["name"], years.get(attrs.get("contextRef", "")), value))
    return found
