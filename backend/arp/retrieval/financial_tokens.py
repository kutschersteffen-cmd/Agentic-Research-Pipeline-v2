"""Financial & climate-disclosure tokenization, UK<->US ESG normalization, and tsquery sanitization.

Preserves hyphenated regulatory/filing identifiers (`10-k`, `e1-4`, `non-gaap`), currencies
(`€1,250.5m`), signed/bracketed percentages & accounting negatives (`-12.4%`, `(450)`),
temperatures (`1.5°c`), and Unicode words (including German umlauts) while normalizing
UK<->US climate/ESG spellings bidirectionally for Postgres and in-memory BM25 retrieval.
"""

from __future__ import annotations

import re

# Hyphenated alphanumeric tokens come FIRST so `10-K` -> `10-k` and `E1-4` -> `e1-4`.
FIN_TOKEN_RE = re.compile(
    r"[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)+|"
    r"\(?[-–−+]?[$€£¥]?\d[\d,\.]*(?:%|°c|bn|mn|m|k)?\)?|"
    r"[^\W_]+",
    re.IGNORECASE,
)

_SAFE_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)

# words every chunk has: they match everywhere and say nothing (the `simple` search configuration drops none)
STOPWORDS = frozenset(re.findall(
    r"\w+", "a an the and or of to in on at by for with from as is are was were be been being does do did has have had it its this "
    "that these those which who whom what when where how not no than then there their they them his her he she we our us you "
    "your i if into over under about per also can could may might will would shall should s "
    "der die das den dem des ein eine einer einem einen und oder von zu im am auf bei für mit aus als ist sind war waren "
    "wird werden wurde wurden hat haben es sich dass nicht kein keine welche wie auch nach über unter durch zur zum"))

# Canonical UK -> US ESG & climate-finance normalization map.
UK_TO_US: dict[str, str] = {
    "decarbonisation": "decarbonization",
    "programme": "program",
    "programmes": "programs",
    "organisation": "organization",
    "organisations": "organizations",
    "organisational": "organizational",
    "analyse": "analyze",
    "analysed": "analyzed",
    "analysing": "analyzing",
    "labelled": "labeled",
    "neutralise": "neutralize",
    "neutralising": "neutralizing",
    "neutralisation": "neutralization",
    "optimise": "optimize",
    "optimisation": "optimization",
    "minimise": "minimize",
    "utilisation": "utilization",
    "capitalised": "capitalized",
    "modelling": "modeling",
    "tonne": "ton",
    "tonnes": "tons",
    "co2eq": "co2e",
    "tco2eq": "tco2e",
    "mtco2eq": "mtco2e",
}

_BIDIR_VARIANTS: dict[str, frozenset[str]] = {}
for _uk, _us in UK_TO_US.items():
    _pair = frozenset({_uk, _us})
    _BIDIR_VARIANTS[_uk] = _BIDIR_VARIANTS.get(_uk, frozenset()) | _pair
    _BIDIR_VARIANTS[_us] = _BIDIR_VARIANTS.get(_us, frozenset()) | _pair


def normalize_token(token: str) -> str:
    """Normalize a single lowercased token to canonical US ESG spelling."""
    low = token.lower().rstrip(".,;:")
    return UK_TO_US.get(low, low)


_YSE_ENDINGS = {"yser": "yzer", "ysers": "yzers", "yse": "yze", "yses": "yzes", "ysed": "yzed", "ysing": "yzing"}
_YSE_ENDINGS.update({us: uk for uk, us in list(_YSE_ENDINGS.items())})  # both ways: `electrolyser` <-> `electrolyzer`


def uk_us_variants(word: str) -> set[str]:
    """Return all bidirectional UK<->US spelling variants for `word` (always including `word`).

    Besides the word list, a word of 7+ letters swaps its -yse/-yze ending (`catalysed` <-> `catalyzed`)."""
    low = word.lower()
    variants = set(_BIDIR_VARIANTS.get(low) or {low})
    if len(low) >= 7:
        variants |= {low[: -len(end)] + other for end, other in _YSE_ENDINGS.items() if low.endswith(end)}
    return variants


def financial_tokenize(text: str) -> list[str]:
    """Tokenize financial and climate disclosure text with canonical UK->US normalization."""
    tokens: list[str] = []
    for raw in FIN_TOKEN_RE.findall(text):
        tok = raw.lower().rstrip(".,;:")
        if not tok:
            continue
        if tok == "net-zero":
            tokens.append("net")
            tokens.append("zero")
            continue
        norm = UK_TO_US.get(tok, tok)
        tokens.append(norm)
        if tok.startswith("(") and tok.endswith(")") and len(tok) > 2:
            inner = tok[1:-1].lstrip("$€£¥").replace(",", "")
            if inner and inner != norm:
                tokens.append(inner)
        elif "," in tok and any(ch.isdigit() for ch in tok):
            plain = tok.lstrip("$€£¥+-–−").replace(",", "")
            if plain and plain != norm:
                tokens.append(plain)
    return tokens


def sanitize_tsquery_phrase(text: str) -> list[str]:
    """Extract safe alphanumeric words for Postgres `to_tsquery('simple', ...)` (never raw punctuation)."""
    return [w.lower() for w in _SAFE_WORD_RE.findall(text) if w]


def expand_tsquery_word(word: str) -> list[str]:
    """Expand a single safe word into bidirectional UK<->US variants (each safe for Postgres simple tsquery)."""
    out: list[str] = []
    for variant in sorted(uk_us_variants(word)):
        parts = sanitize_tsquery_phrase(variant)
        if len(parts) == 1:
            out.append(parts[0])
        elif len(parts) > 1:
            out.append(" <-> ".join(parts))
    return out
