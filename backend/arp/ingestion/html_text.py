from __future__ import annotations

import re

from arp.ingestion.esef import RAISED_STYLE, parse_ixbrl

_IXBRL_NS = "http://www.xbrl.org/2013/inlineXBRL"
_GAP = "\ufffc"  # stands for two spaces until the text is extracted: trafilatura keeps one space and drops private characters
_INLINE = r"(?:\s|&(?:nbsp|thinsp|#160|#xa0|#8201|#x2009);|<!--[^<>]*-->|</?(?:span|font|a|b|i|u|em|strong|small)\b[^<>]*>)*"
# A digit, then a raised digit (footnote mark), and the other way round.
_BEFORE_MARK = re.compile(rf"(\d)({_INLINE}<(?:sup\b|\w+\b[^<>]*(?:{RAISED_STYLE}))[^<>]*>{_INLINE})(?=\d)", re.I)
_AFTER_MARK = re.compile(rf"(\d{_INLINE}</sup>)(?={_INLINE}\d)", re.I)


def extract_html_text(raw_html: str) -> str:
    """HTML -> plain text for every ingestion path: EDGAR filings, local
    disclosure files and fetched taxonomy sources.

    `favor_recall=True` keeps boilerplate-adjacent disclosure prose that
    trafilatura's default precision mode drops; the BeautifulSoup pass is
    the fallback for documents trafilatura declines entirely, and for large
    documents it cuts to a fragment: filing-agent 10-Ks wrap each printed
    page in its own block and trafilatura keeps only the cover (Nucor
    FY2025: 4,812 of ~440k characters). Both the parser choice and the
    `"\\n"` separator affect chunk boundaries and therefore citation
    offsets, so they are decided here once rather than per ingestion
    package. Changing this logic needs a bump of
    edgar._EDGAR_PARSER_LOGIC_VERSION.
    """
    if _IXBRL_NS in raw_html:
        # trafilatura drops the text of tags it doesn't know, so every ix:nonFraction figure in a table cell is lost.
        from lxml import etree

        try:
            return parse_ixbrl(re.sub(r"^﻿?\s*<\?xml[^>]*\?>", "", raw_html).encode())[0]
        except (etree.XMLSyntaxError, ValueError):
            pass  # not well-formed XML or an unreadable fact: today's path below
    import trafilatura

    raw_html = _AFTER_MARK.sub(rf"\1{_GAP}", _BEFORE_MARK.sub(rf"\1{_GAP}\2", raw_html))
    extracted = (trafilatura.extract(raw_html, favor_recall=True) or "").replace(_GAP, "  ")
    if extracted and len(extracted) >= _TRUSTED_EXTRACT_CHARS:
        return extracted
    from bs4 import BeautifulSoup

    full = BeautifulSoup(raw_html, "lxml").get_text("\n").replace(_GAP, "  ")
    full_words = len(full.split())
    if extracted and not (full_words >= _LARGE_DOC_WORDS and len(extracted.split()) < _MIN_KEPT_SHARE * full_words):
        return extracted
    return full


# An extract this long is never the cover-page fragment, so the full-text parse is skipped.
_TRUSTED_EXTRACT_CHARS = 50_000
# Below this size a document is a web page, where dropping most words as navigation is correct.
_LARGE_DOC_WORDS = 10_000
# Truncated filings keep 1-2% of their words; complete ones keep about 100%.
_MIN_KEPT_SHARE = 0.2
