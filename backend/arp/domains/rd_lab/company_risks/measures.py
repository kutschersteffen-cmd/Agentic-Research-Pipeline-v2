"""Finds the sentences in which a company says what it does about a risk. A rule, no language model: in a sample three of four were real measures."""

from __future__ import annotations

import re
from collections.abc import Iterable

from arp.domains.rd_lab.company_risks.categories import Category


def _any_case(words: str) -> re.Pattern[str]:
    return re.compile(words, re.IGNORECASE)


# The first kind whose words stand in the sentence counts.
KINDS: dict[str, re.Pattern[str]] = {
    "Hedging": _any_case(r"hedg|forward contract|derivative|swap"),
    "Insurance": _any_case(r"\b(maintain|carry|have|purchase|obtain)\w*\b.{0,60}\binsurance"),
    "More than one supplier or place": _any_case(
        r"divers|dual.sourc|(multiple|alternative|additional) (suppliers|sources)|second source|reshor|nearshor|relocat"),
    "Stocks and long-term contracts": _any_case(
        r"long.term (contract|agreement|supply)|safety stock|buffer|inventory (level|build)|pre.?pay|firm commitment"),
    "Higher prices": _any_case(r"(price|pricing) (increase|adjust|action)|surcharge|pass(ed|ing)? (on|through|along)|raise(d)? prices"),
    "Cost programme": _any_case(r"productivity|cost (saving|reduction|control|mitigation)|efficienc|restructur"),
    "Rules, training and checks": _any_case(r"polic(y|ies)|procedure|training|complian\w+ program|internal control|monitor|audit"),
    "Technical protection and backup": _any_case(
        r"encrypt|firewall|back.?up|redundan|disaster recovery|business continuity|incident response|penetration|multi-factor|"
        r"security (program|measures|controls)"),
    "Capital and credit lines": _any_case(
        r"revolving|credit facilit|refinanc|repay|reduce (our )?(debt|leverage)|commercial paper|liquidity reserve"),
    "Pay and development of staff": _any_case(r"compensation|retention|succession|career|incentive"),
    "New products and research": _any_case(r"research and development|invest\w* in (new|innovation|technolog|product)|develop\w* new"),
    "Lower emissions and adaptation": _any_case(r"renewable|reduc\w+ (our )?(greenhouse|carbon|emission)|resilien|energy.efficien"),
}
_ACTS = _any_case(
    r"\b(we|the company|the group|our company)\b[^.;]{0,40}\b(have|has|maintain\w*|use|uses|utili[sz]e\w*|enter\w*|implement\w*|purchase\w*|carry|"
    r"carries|seek\w*|monitor\w*|invest\w*|manage\w*|work\w*|continue\w*|employ\w*|adopt\w*|established?|took|take|taken|develop\w*|conduct\w*|"
    r"diversif\w*|hedge\w*|provide\w*|perform\w*|require\w*)\b")
_ONLY_WARNS = _any_case(
    r"\b(may not|cannot|can not|could|no assurance|unable|fail\w*|there can be|if we|might|would|will|expect|adversely|increase in|successful\w*|"
    r"inadequate|insufficient|risks? (related|associated)|harm|litigation|claims against|subject to|competitors|customers? (have|may)|depend\w*|"
    r"rely|relies|reliance|limited|lack|not|no longer|loss|in the past|provide\w* .{0,20}(clients|customers))\b")
_SHORTEST, _LONGEST = 50, 420


def measures(body: str, against: Iterable[Category]) -> list[tuple[str, str, str]]:
    """Category, kind of measure and the sentence, the first of each kind per category."""
    wanted = [c for c in against if c.measures]
    found: dict[tuple[str, str], str] = {}
    for sentence in re.split(r"(?<=[.])\s+(?=[A-Z])", body) if wanted else ():
        kind = _kind(sentence)
        for category in wanted:
            if kind in category.measures:
                found.setdefault((category.key, kind), sentence)
    return [(key, kind, sentence) for (key, kind), sentence in found.items()]


def _kind(sentence: str) -> str | None:
    if not _SHORTEST < len(sentence) < _LONGEST:
        return None
    # what the company does stands before any "but"; after "Although" it stands before the first comma
    said = sentence.split(",")[0] if sentence.startswith(("Although", "While", "Even")) else \
        re.split(r",? (?:but|however|although|though|there can be)\b", sentence)[0]
    if not _ACTS.search(said) or _ONLY_WARNS.search(said.replace("not only", "")):
        return None
    return next((kind for kind, words in KINDS.items() if words.search(said)), None)
