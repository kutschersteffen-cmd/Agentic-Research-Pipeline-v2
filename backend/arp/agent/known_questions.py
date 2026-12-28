"""Common questions answered without a model call (spec agent-layer-parity). A question counts only when all of it, not a
part, is one of the forms below, its figure and portfolio are names ARP stores and its companies resolve to one each.
Everything else goes to the router model, so a near miss costs time and never correctness."""
from __future__ import annotations

import itertools
import re
from collections import Counter
from collections.abc import Iterator, Sequence
from typing import Any

from arp.agent.read_args import ReadArgError, company_id
from arp.agent.router import TurnRouting
from arp.agent.vote_summary import without_language
from arp.core.company_names import NameFit, alias_isin, fit, is_ordinary, words
from arp.platform.semantic import registry
from arp.platform.semantic.metrics import MetricDef, company_figures, merge_catalog

KNOWN_REASON = "A common question, answered from the stored data without a model."
MAX_COMPANY_WORDS = 7
MAX_VOTE_COMPANIES = 10  # as many as `query_votes` takes
_YEAR = r"(?:(?: in| for| im jahr| im geschaeftsjahr| fuer)?(?: fy)? ?(?P<year>(?<!\d)20\d\d))?"
_THE = r"(?:the |der |die |das |den |dem |des )?"
_MOST = r"(?:largest|biggest|highest|greatest|groessten|hoechsten|meisten|most)"
_COMPANIES = r"(?:companies|firms|unternehmen|firmen)"
_IN = r"(?:in|of|from|im|in den|in der|in dem|aus dem|des|vom|von)"
# {metric}, {portfolio}, {company} and {companies} stand for the words described in `_Forms`; texts are compared as `words` writes them
_ONE_COMPANY = (
    r"(?:what (?:is|was|were|are) |show (?:me )?|give me )?{the}{company} s {metric}{year}",
    r"(?:what (?:is|was|were|are) |show (?:me )?|give me )?{the}{metric} (?:of|for) {the}{company}{year}",
    r"(?:how (?:high|large|big|much) (?:is|was|were|are) ){the}{metric} (?:of|at|for) {the}{company}{year}",
    r"(?:wie hoch (?:ist|war|sind|waren) |was (?:ist|war) |zeige? (?:mir )?|nenne (?:mir )?)?{the}{metric} (?:von|der|bei) {the}{company}{year}",
    r"{company} {metric}{year}",
)
_COMPARE = (
    r"(?:compare |vergleiche? )?{the}{metric} (?:of|between|for|von|zwischen) {companies}{year}",
    r"(?:compare |vergleiche? ){companies} (?:by|on|nach|beim) {metric}{year}",
    r"{companies} {metric}{year}",
)
_RANK = (
    r"(?:which |what |what are the |show (?:me )?(?:the )?)?{n}{portfolio_adj}{companies_word} (?:have|has|with|had) {the}{most} {metric}{year}",
    r"(?:which |what )?{n}{companies_word} in {the}{portfolio} (?:have|has|had) {the}{most} {metric}{year}",
    r"(?:what are the |show (?:me )?(?:the )?|the )?(?:top {n}|{n}{most} ){portfolio_adj}{companies_word}(?: {in_} {the}{portfolio})? by {metric}{year}",
    r"(?:welche |zeige? (?:mir )?(?:die )?|die )?{n}{portfolio_adj}{companies_word}(?: {in_} {the}{portfolio})? (?:haben|hatten|mit) {the}{most} {metric}{year}",
    r"(?:zeige? (?:mir )?)?(?:die )?(?:top {n}|{n}{most} ){portfolio_adj}{companies_word}(?: {in_} {the}{portfolio})? nach {metric}{year}",
)
_HOLDINGS = (
    r"(?:what are |show (?:me )?)?{the}(?:top {n}|{n}{most} )?{portfolio_adj}(?:holdings|positions)",
    r"(?:what are |show (?:me )?)?{the}(?:top {n}|{n}{most} )(?:holdings|positions) {in_} {the}{portfolio}(?: portfolio)?",
    r"(?:was sind |welche sind |zeige? (?:mir )?)?{the}(?:top {n}|{n}{most} )(?:positionen|werte) {in_} {the}{portfolio}(?: portfolio| portfolios)?",
)
_SPLIT = (
    r"(?:show (?:me )?|what is )?{the}(?P<by_0>sector|country) (?:allocation|breakdown|weights|split) of {the}{portfolio}(?: portfolio)?",
    r"(?:show (?:me )?)?{the}{portfolio}(?: portfolio)? by (?P<by_0>sector|country)",
    r"(?:zeige? (?:mir )?|wie ist )?{the}(?P<by_0>sektor|laender)(?:aufteilung|verteilung|gewichtung|gewichte) {in_} {the}{portfolio}(?: portfolios?)?",
)
_VOTES = (
    r"(?:how did we vote|how have we voted|how we voted|how did our funds vote) at {the}{names}{year}{subject}{year}",
    r"(?:how did we vote|how have we voted|how we voted){subject} at {the}{names}{year}",
    r"(?:how often|how many times) (?:did we vote|have we voted) against (?:the )?management at {the}{names}{year}{subject}{year}",
    r"(?:what are |show (?:me )?)?our votes at {the}{names}{year}{subject}{year}",
    r"wie (?:haben wir|wir) (?:abgestimmt haben|abgestimmt|gestimmt) bei {the}{names}{year}{subject}{year}",
    r"wie (?:haben wir|wir|stimmten wir) bei {the}{names}{year}{subject}{year}(?: ab| abgestimmt| gestimmt)(?: haben)?",
    r"wie oft haben wir bei {the}{names}{year}{subject}{year} gegen (?:das |die )?management (?:ab)?gestimmt",
    r"(?:erstelle |schreibe? |write )?(?:mir |me )?(?:eine |an )?(?P<summary_0>executive summary) (?:unserer |of our |on our |zu unseren )(?:stimmen|abstimmungen|votes|proxy votes) (?:bei|at) {the}{names}{year}{subject}{year}",
    r"(?:was sind |zeige? (?:mir )?)?unsere (?:stimmen|abstimmungen) bei {the}{names}{year}{subject}{year}",
)
_SUBJECTS = {  # the subjects a vote question names, and the category `query_votes` reads for each
    "governance": r"(?:corporate )?governance", "SAY-ON-PAY": r"say on pay|executive pay|executive compensation|(?:vorstands)?verguetung",
    "DIRECTOR ELECTIONS": r"director elections|(?:the )?election of directors|(?:die |der )?wahl der direktoren|direktorenwahlen",
}
_REASONS = {  # the same place in the question, but it asks why
    "independence": r"(?:board |director )?independence(?: of (?:the )?(?:boards?|directors))?|unabhaengigkeit(?: (?:der|des|von) (?:boards?|direktoren|aufsichtsraete?))?",
    "overboarding": r"overboarding|too many mandates|(?:zu )?viele mandate", "gender_diversity": r"gender diversity|women on (?:the )?boards?|frauen im (?:board|aufsichtsrat)",
}
_ANALYSIS = re.compile(
    r"(?:write (?:me )?|make (?:me )?|do |create |prepare |erstelle? (?:mir )?|schreibe? (?:mir )?)?(?:an? |eine )?(?:full |complete |vollstaendige )?"
    r"(?:company analysis (?:of |for |on )|(?:unternehmens|firmen)analyse (?:von |zu |fuer |ueber )?|analyse (?:von |zu |ueber )|analy[sz]e |analysiere )" + _THE +
    r"(?P<company>.+?)(?: (?:against|versus|vs|gegen) (?P<peers>.+?))?(?: bitte| please)?")
_BY = {"sector": "sector", "country": "country", "sektor": "sector", "laender": "country"}
_NO_NAME = {  # words in a company's place that point at something said before, or belong to the figure
    "it", "its", "their", "they", "them", "this", "that", "these", "those", "our", "my", "your", "his", "her", "company", "companies", "firm",
    "ihr", "ihre", "sein", "seine", "dessen", "deren", "dieser", "diese", "dieses", "unternehmen", "firma", "konzern", "all", "alle", "total",
    "net", "gross", "average", "target", "group", "segment", "expected", "quarterly", "annual", "which", "what", "welche", "highest", "lowest",
    "largest", "peers", "sector", "portfolio",
}
_IN_NAMES = {"group", "company"}  # but "Nokia Group" is a name
_AND = re.compile(r" (?:and|und|vs|versus|with|mit|against|gegen) ")


_POLITE = re.compile(r"^\s*(?:please|bitte)\b,?|,?\s*\b(?:please|bitte|thanks|thank you|danke)[\s.!?]*$", re.IGNORECASE)


def _plain(text: str) -> str:
    """The question as its words, lower case. "&" and a list comma are read as "and", a possessive as a word of its own."""
    text = re.sub(r"['’]s\b|(?<=s)['’](?=\s)", " s", text)
    text = _POLITE.sub("", text)
    return " ".join(words(re.sub(r",\s(?:and\s|und\s)?", " and ", text.replace("&", " and "))))


def _either(names: Sequence[str]) -> str:
    return "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))


class _Forms:
    """The forms with the figures and portfolios this installation stores."""

    def __init__(self, metrics: list[MetricDef], portfolios: Sequence[tuple[str, str]]) -> None:
        self.metrics = {_plain(n): m.name for m in company_figures(metrics) for n in (m.name, *m.synonyms)}
        short = [(_plain(re.sub(r"\s*\(.*\)$", "", name)), pid) for pid, name in portfolios]
        uses = Counter(name for name, _ in short)  # two portfolios that differ only in brackets: the model, or the person, has to tell them apart
        self.portfolios = {name: pid for name, pid in short if uses[name] == 1}
        self.portfolios |= {k.replace("sp500", "s and p 500"): v for k, v in self.portfolios.items()}

        portfolio = _either(list(self.portfolios)) or "(?!)"
        self._slots = {  # a named slot is one the read needs
            "the": _THE, "year": _YEAR, "most": _MOST, "in_": _IN, "companies_word": _COMPANIES, "n": r"(?:(?P<n>\d{1,3}) )?",
            "metric": f"(?P<metric>{_either(list(self.metrics)) or '(?!)'})", "company": r"(?P<company>\w+(?: \w+)*?)",
            "names": r"(?P<names>\w+(?: \w+)*?)",
            "subject": r"(?: (?:on|about|regarding|concerning|with regard to|zu|zur|zum|wegen|bzgl|bezueglich|hinsichtlich|beim thema|in sachen)"
                       rf" (?P<subject>{'|'.join((*_SUBJECTS.values(), *_REASONS.values()))})(?: issues| topics| matters| questions| themen| fragen)?)?",
            "companies": r"(?P<companies>\w+(?: \w+)*? (?:and|und|vs|versus) \w+(?: \w+)*?)",
            "portfolio": f"(?P<portfolio>{portfolio})", "portfolio_adj": f"(?:(?P<portfolio>{portfolio}) )?",
        }

    def matches(self, forms: Sequence[str], question: str) -> Iterator[dict[str, str]]:
        """The filled slots of every form that is the whole question."""
        for form in forms:
            uses = itertools.count()  # one form may hold a slot twice, and a group name must be unique
            pattern = re.sub(r"\{(\w+)\}", lambda m, uses=uses: re.sub(r"\?P<(\w+)>", lambda g: f"?P<{g[1]}_{next(uses)}>", self._slots[m[1]]), form)
            if found := re.fullmatch(pattern, question):
                yield {re.sub(r"_\d+$", "", k): v for k, v in found.groupdict().items() if v}


def _is_meant(name: str, question: str, registered: Sequence[str], sure: NameFit) -> bool:
    """Whether one word of a question means the company it leads to, and not itself: "service revenue" is no question about
    SERVICENOW, "low revenue" none about the ticker LOW. A capital says so only inside the question; a name that fits as
    well as `sure` needs none."""
    if is_ordinary(name):
        return False
    best = min(fit(name, r) for r in registered)
    typed = re.search(rf"(?<!\w){re.escape(name)}", question, re.IGNORECASE)
    if best <= sure or alias_isin(name) or typed is None or typed[0].isupper():
        return True
    return best < NameFit.LETTERS and typed.start() > 0 and typed[0][0].isupper()


def _company(name: str, question: str, sure: NameFit = NameFit.REGISTERED_SHARE) -> str | None:
    """The one company, or the name as typed when it begins the names of several: the read then asks which one. None when
    the name is a description ("the largest DAX company"), a pronoun, an ordinary word ("oil revenue") or unknown."""
    said = name.split()
    if len(said) > MAX_COMPANY_WORDS or (said[-1] in _NO_NAME and not (len(said) > 1 and said[-1] in _IN_NAMES)):
        return None
    for spelling in dict.fromkeys((name, name.replace(" and ", " & "))):  # "Johnson & Johnson"
        try:
            found = company_id(spelling)
            if len(said) > 1 or _is_meant(name, question, [registry.get("EntityResolver").describe([found])[found].name], sure):
                return found
        except ReadArgError as exc:
            if exc.choice and sum(words(n)[:len(said)] == said for n in exc.choice["names"]) > 1 \
                    and (len(said) > 1 or _is_meant(name, question, exc.choice["names"], sure)):
                typed = re.search(re.escape(name), question, re.IGNORECASE)
                return typed[0] if typed else name
    return None


def _read(question: str, capability: str, args: dict[str, Any]) -> TurnRouting:
    return TurnRouting(route="read", capability=capability, args=args, standalone_question=question, reason=KNOWN_REASON)


def route(question: str, portfolios: Sequence[tuple[str, str]]) -> TurnRouting | None:
    """The read that answers `question`, None when it is not one of the known forms."""
    text = _plain(without_language(question))
    if len(text) > 200:
        return None
    if found := _ANALYSIS.fullmatch(text):
        return _assignment(found, question)
    source = registry.get("MetricSource")
    forms = _Forms(merge_catalog(source.list_metrics(), source.overlays()), portfolios)
    if found := next(forms.matches((*_RANK, *_HOLDINGS, *_SPLIT), text), None):
        return _portfolio_read(question, found, forms)
    for found in forms.matches((*_COMPARE, *_ONE_COMPANY), text):
        ids = [_company(n, question) for n in (_AND.split(found["companies"]) if "companies" in found else [found["company"]])]
        if None not in ids:
            return _read(question, "query_companies", _figures(found, forms) | {"company_ids": list(dict.fromkeys(ids)), "limit": len(ids)})
    return next((read for found in forms.matches(_VOTES, text) if (read := _votes_read(question, found))), None)


def _as_typed(name: str, question: str) -> str:
    """The name with its capitals and signs: "Procter & Gamble", "Coca-Cola"."""
    typed = re.search(r"\W+(?:(?:and|und)\W+)?".join(re.escape(w) for w in name.split() if w not in ("and", "und")), question, re.IGNORECASE)
    return typed[0] if typed else name


def _votes_read(question: str, found: dict[str, str]) -> TurnRouting | None:
    """The votes at the named companies. The read takes the names as typed, so its answer can say where no vote was found."""
    if "summary" in found and not any(re.fullmatch(form, found.get("subject", "")) for form in _REASONS.values()):
        return None  # the answer to a reason is laid out as a summary; any other summary is the model's to write
    each = _AND.split(found["names"])
    for names in ([found["names"]], each) if len(each) == 2 else (each,):  # "Procter & Gamble" is one name
        if len(names) <= MAX_VOTE_COMPANIES and all(_company(n, question, sure=NameFit.LEADING_WORDS) for n in names):
            # after "vote at" stands a company, so "meta" means one as much as "Meta" does
            args: dict[str, Any] = {"companies": [_as_typed(n, question) for n in names]}
            if said := found.get("subject"):
                args |= {key: name for key, forms in (("category", _SUBJECTS), ("reason", _REASONS)) for name, form in forms.items() if re.fullmatch(form, said)}
            if year := found.get("year"):
                args |= {"date_from": f"{year}-01-01", "date_to": f"{year}-12-31"}
            return _read(question, "query_votes", args)
    return None


def _assignment(found: re.Match[str], question: str) -> TurnRouting | None:
    company, *peers = [_company(n, question) for n in (found["company"], *(_AND.split(found["peers"]) if found["peers"] else []))]
    if company is None or None in peers:  # "analyse the votes at Apple" is no company
        return None
    return TurnRouting(route="assignment", args={"company": company, "peers": peers}, standalone_question=question,
                       reason="A company analysis was asked for.")


def _figures(found: dict[str, str], forms: _Forms) -> dict[str, Any]:
    args: dict[str, Any] = {"columns": [{"metric": forms.metrics[found["metric"]]}]}
    return args | ({"fiscal_year": int(found["year"])} if found.get("year") else {})


def _portfolio_read(question: str, found: dict[str, str], forms: _Forms) -> TurnRouting | None:
    named = found.get("portfolio")
    n = int(found.get("n") or 10)
    if not 1 <= n <= 100:
        return None
    if "metric" in found:
        return _read(question, "query_companies", _figures(found, forms) | {"limit": n}
                     | ({"portfolio_ids": [forms.portfolios[named]]} if named else {}))
    if named is None:
        return None
    split = {"group_by": _BY[found["by"]]} if found.get("by") else {"group_by": "company_id", "top_n": n}
    return _read(question, "aggregate_holdings", {"portfolio_ids": [forms.portfolios[named]], "metric_id": "portfolio_weight_pct"} | split)
