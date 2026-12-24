"""The content of one engagement case study, compiled from the engagement record (spec engagement-case-studies).

Pure code: the caller loads the record and what the register holds into `Inputs`; `build` returns the content of
one version (named or anonymous) and its problems. No model writes any text."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

from arp.schemas.engagement import FIR_THEME_LABELS, CommitmentStatus, EngagementIssue, EngagementRecord, IssueStatus
from arp.stewardship.style import check as phrase_check

LIMITS = {"theme": 80, "reason": 600, "goal": 600, "result": 600, "next_step": 300}
TIMELINE_MAX = 8
SIMULATED_SOURCES = frozenset({"mock_voice_seed", "voice_demo", "cockpit_demo"})
CLOSED = (IssueStatus.RESOLVED, IssueStatus.CLOSED)
OUTCOME = "Outcome ("
# Same day: Opened, escalation, commitment, milestone, activity, Closed.
_DAY_ORDER = {"opened": 0, "escalation": 1, "commitment": 2, "milestone": 3, "activity": 4, "closed": 5}
# Which entries a long timeline keeps first (after the first and the last).
_KEEP_ORDER = ("escalation", "commitment", "milestone", "activity", "opened", "closed")
LEGAL_FORMS = ("AG", "SE", "KGaA", "plc", "Inc", "Corp", "Ltd", "NV", "SA", "SpA", "AB", "ASA", "Oyj")
# Words in a company name that say nothing about which company it is.
# fmt: off
GENERAL_WORDS = frozenset(
    [
        "steel", "energy", "energies", "group", "holding", "holdings", "bank", "banks", "power", "oil", "gas",
        "international", "global", "industries", "industrial", "company", "companies", "capital", "partners",
        "resources", "systems", "technologies", "technology", "services", "solutions", "motors", "utilities",
        "financial", "insurance", "pharma", "chemicals", "chemical", "materials", "mining", "electric",
        "electricity", "airlines", "telecom", "communications", "trust", "real", "estate", "royal", "united",
        "first", "american", "national", "german", "deutsche", "european", "general", "petroleum", "automotive",
        "foods", "food", "retail", "logistics", "water", "renewables", "renewable", "networks", "media", "digital",
        "health", "healthcare", "life", "sciences", "metals", "paper", "cement", "construction", "building",
        "products",
    ]
)
# fmt: on
ISIN_RE = re.compile(r"(?<![A-Z0-9])[A-Z]{2}[A-Z0-9]{9}\d(?![A-Z0-9])")
LEI_RE = re.compile(r"(?<![A-Z0-9])[A-Z0-9]{18}\d{2}(?![A-Z0-9])")
NUMBER_RE = re.compile(r"(?<!\w)\d+(?:,\d{3})*(?:\.\d+)?(?!\d)")  # "45kt" counts, the digits inside an id or "CO2" do not
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
# The next word starts with a capital or a digit, and the full stop is not that of an initial or a title.
SENTENCE_END_RE = re.compile(r"(?<=[.!?])(?<!\b[A-Z]\.)(?<!\b(?:Dr|Mr|Ms|No|St)\.)(?<!\bMrs\.)(?<!\bProf\.)\s+(?=[^\W_a-z])|\n")
WORD_RE = re.compile(r"[^\W\d_]+")
CHANGE_UNKNOWN = "n/a"
THE_COMPANY = "the company"
DOUBLE_ARTICLE_RE = re.compile(rf"\b([Tt]he) {THE_COMPANY}\b")  # "the RWE board" becomes "the company board"


@dataclass(frozen=True)
class FactView:
    """One value of the company in the ledger, as the figure shows it."""

    value: float | None
    unit: str | None
    status: str
    simulated: bool
    internal_only: bool
    source: str  # the document title or the data source's name
    from_provider: bool

    @property
    def allowed(self) -> bool:
        return self.status in ("approved", "edited", "auto_accepted") and not self.simulated and not self.internal_only


@dataclass(frozen=True)
class Inputs:
    """Everything the content is compiled from, loaded by the caller."""

    record: EngagementRecord
    issue: EngagementIssue
    next_step: dict | None = None  # what we do next, set on the desk: `text` and `due`
    closed_on: str | None = None  # day of the last status event to resolved or closed
    register_sector: str | None = None
    linked: bool = False
    company_key: str = ""  # the register company (one for every stewardship id that points to it), else the stewardship id
    restricted: bool = False
    levels: dict[str, str] = field(default_factory=dict)  # objective_id -> level of the VOICE rule, once the goal is closed
    names: tuple[str, ...] = ()  # every name of the company, merged ones included
    identifiers: tuple[str, ...] = ()  # ISIN, LEI and TICKER values, expired ones included
    facts: dict[int, FactView | None] = field(default_factory=dict)  # year -> the fact of the chosen figure field
    blocklist: dict = field(default_factory=lambda: {"phrases": []})


def sha256_of(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _day(iso: str) -> str:
    return iso[:10]


def _words(text: str) -> list[str]:
    return WORD_RE.findall(text)


def _whole(text: str, ignore_case: bool = True) -> re.Pattern:
    return re.compile(r"(?<!\w)" + re.escape(text) + r"(?!\w)", re.IGNORECASE if ignore_case else 0)


# ---- people ---------------------------------------------------------------------------------------------------------


def colleagues(issue: EngagementIssue) -> list[str]:
    """The ids of the people who logged or decided something in the record (at least 4 characters)."""
    ids = [c.logged_by for c in issue.correspondence] + [t.decided_by for t in issue.escalation_history]
    ids += [c.validated_by for c in issue.commitments] + [c.recorded_by for c in issue.commitments]
    return sorted({i.strip() for i in ids if i and len(i.strip()) >= 4}, key=lambda i: (-len(i), i))


def scrub(text: str, record: EngagementRecord, issue: EngagementIssue) -> str:
    """A text of the record without people: a contact's full name becomes the contact's role, a colleague's id
    becomes "a colleague"."""
    for contact in sorted(record.contacts, key=lambda c: -len(c.name)):
        if contact.name.strip():
            text = _whole(contact.name.strip()).sub(lambda _m, role=contact.role: role, text)
    for colleague in colleagues(issue):
        text = _whole(colleague).sub("a colleague", text)
    return text


def person_hits(text: str, record: EngagementRecord, issue: EngagementIssue) -> list[str]:
    """Full names and name words of contacts and colleagues that stand in `text` as whole words. A word of 4 letters
    only counts in the same case, a longer one in any case."""
    hits: list[str] = []
    for full in [n for c in record.contacts if (n := c.name.strip())] + colleagues(issue):
        found = _whole(full).search(text)
        if found:
            hits.append(found.group(0))
        for word in _words(full):
            if len(word) < 4:
                continue
            found = _whole(word, ignore_case=len(word) >= 5).search(text)
            if found and found.group(0) not in hits:
                hits.append(found.group(0))
    return hits


# ---- the parts built from the record --------------------------------------------------------------------------------


def _theme(issue: EngagementIssue) -> str:
    return FIR_THEME_LABELS[issue.fir_theme] if issue.fir_theme else issue.theme


def _closing_text(issue: EngagementIssue) -> str:
    logged = [c.summary for c in issue.correspondence if c.summary.startswith(OUTCOME) and "): " in c.summary]
    return logged[-1].split("): ", 1)[1] if logged else ""


def _quote_only(evidence: str) -> str:
    """`<title>, page n: "<quote>"` and `<title>: "<quote>"` lose everything before the quote."""
    return re.sub(r'^[^"]*?: (?=")', "", evidence)


def _record_texts(inp: Inputs, anonymous: bool) -> dict[str, str]:
    """The five texts as the record has them, people removed."""
    issue, record = inp.issue, inp.record

    def clean(text: str | None) -> str:
        return scrub((text or "").strip(), record, issue)

    goal = [
        clean(o.description) + (f" (target date {_day(o.target_date)})" if o.target_date else "")
        for o in issue.objectives
        if o.description.strip()
    ]
    result = []
    for o in issue.objectives:
        said = [
            o.result.value.replace("_", " ").capitalize() + "." if o.result else "",
            f"Influence level {inp.levels[o.objective_id]}." if o.objective_id in inp.levels else "",
            clean(o.outcome),
        ]
        if any(said):
            result.append(" ".join(s for s in said if s))
    for c in issue.commitments:
        if c.status in (CommitmentStatus.VERIFIED, CommitmentStatus.MISSED):
            proof = clean(_quote_only(c.evidence or "") if anonymous else c.evidence).rstrip(".")
            evidence = f" ({proof})" if proof else ""
            result.append(f"{c.status.value.capitalize()}: {clean(c.text).rstrip('.')}{evidence}.")
    if issue.status in CLOSED and (closing := clean(_closing_text(issue))):
        result.append(closing)
    if issue.status in CLOSED:
        next_step = "The engagement is closed."
    else:
        ours = [(inp.next_step["text"], inp.next_step.get("due"))] if inp.next_step else []
        promised = [(c.text, c.target_date) for c in issue.commitments if c.status == CommitmentStatus.OPEN]
        next_step = "\n".join(clean(words) + (f" (target date {_day(due)})" if due else "") for words, due in ours + promised)
    return {
        "theme": clean(_theme(issue)),
        "reason": clean(issue.rationale) or clean(issue.source_detail),
        "goal": "\n".join(goal),
        "result": "\n".join(result),
        "next_step": next_step,
    }


def _entry(stamp: str, kind: str, text: str, detail: str = "") -> tuple[str, int, str, str, str, str]:
    """(day, order within the day, full timestamp, kind, text, detail of a contact): sorted as it stands."""
    return (_day(stamp), _DAY_ORDER[kind], stamp, kind, text, detail)


def _first_sentence(summary: str, inp: Inputs) -> str:
    """What the timeline says about a contact. Nobody can edit it there, so a sentence that still names a person after
    `scrub` is left out."""
    sentence = scrub(SENTENCE_END_RE.split(summary.strip(), maxsplit=1)[0], inp.record, inp.issue)
    return "" if person_hits(sentence, inp.record, inp.issue) else sentence


def _timeline(inp: Inputs) -> tuple[list[dict], str | None]:
    issue = inp.issue
    rows = [_entry(issue.opened_at, "opened", "Opened")]
    rows += [
        _entry(t.changed_at, "escalation", f"Escalation: {t.stage.value.replace('_', ' ')}") for t in issue.escalation_history
    ]
    rows += [_entry(t.changed_at, "milestone", f"Milestone: {t.stage.value.replace('_', ' ')}") for t in issue.milestone_history]
    for c in issue.correspondence:
        if not c.summary.startswith(OUTCOME) and c.date:
            kind = (c.activity_type or c.type).value.replace("_", " ").capitalize()
            rows.append(_entry(c.date, "activity", kind, _first_sentence(c.summary, inp)))
    for c in issue.commitments:
        rows.append(_entry(c.made_at, "commitment", "Commitment made"))
        if c.status != CommitmentStatus.OPEN and c.validated_at:
            rows.append(_entry(c.validated_at, "commitment", f"Commitment {c.status.value}"))
    if issue.status in CLOSED and inp.closed_on:
        rows.append(_entry(inp.closed_on, "closed", issue.status.value.capitalize()))
    rows.sort()
    if issue.status in CLOSED and not inp.closed_on:
        rows.append(("", _DAY_ORDER["closed"], "", "closed", "Closed, date not recorded", ""))
    more = None
    if len(rows) > TIMELINE_MAX:
        middle = list(range(1, len(rows) - 1))
        ranked = [i for kind in _KEEP_ORDER for i in reversed(middle) if rows[i][3] == kind]
        kept = sorted({0, len(rows) - 1, *ranked[: TIMELINE_MAX - 2]})
        more = f"and {len(rows) - TIMELINE_MAX} further entries"
        rows = [rows[i] for i in kept]
    return [{"date": row[0], "text": row[4], **({"detail": row[5]} if row[3] == "activity" else {})} for row in rows], more


def _period(inp: Inputs) -> str:
    issue = inp.issue
    end = (inp.closed_on or "closed") if issue.status in CLOSED else "ongoing"
    return f"{_day(issue.opened_at)} to {end}"


# ---- the figure -----------------------------------------------------------------------------------------------------


def _figure(inp: Inputs, choice: dict | None, anonymous: bool) -> tuple[dict | None, list[dict]]:
    if not choice:
        return None, []
    ends = [(choice["year_from"], inp.facts.get(choice["year_from"])), (choice["year_to"], inp.facts.get(choice["year_to"]))]
    problems = []
    for year, fact in ends:
        if fact is None:
            problems.append({"code": "figure", "part": "figure", "value": f"no value for {year}"})
        elif not fact.allowed:
            problems.append({"code": "figure", "part": "figure", "value": f"the value for {year} may not be used"})
        elif fact.value is None:
            problems.append({"code": "figure", "part": "figure", "value": f"the value for {year} has no canonical value"})
    if not problems and ends[0][1].unit != ends[1][1].unit:
        problems.append({"code": "figure", "part": "figure", "value": "the two values have different units"})
    if problems:
        return None, problems
    (_, a), (_, b) = ends
    change = CHANGE_UNKNOWN if a.value == 0 else f"{round((b.value - a.value) / a.value * 100, 1) + 0.0:.1f} %"

    def side(year: int, fact: FactView) -> dict:
        source = ("Data provider" if fact.from_provider else "Company report") if anonymous else fact.source
        return {"year": year, "value": fact.value, "unit": fact.unit, "source": source}

    return {
        "field_id": choice["field_id"], "basis": choice.get("basis", ""),
        "from": side(ends[0][0], a), "to": side(ends[1][0], b), "change": change,
    }, []  # fmt: skip


# ---- problems -------------------------------------------------------------------------------------------------------


def _numbers(text: str) -> set[float]:
    return {float(n.replace(",", "")) for n in NUMBER_RE.findall(DATE_RE.sub(" ", text))}


def _record_numbers(inp: Inputs) -> tuple[set[float], set[str], set[int]]:
    """Numbers in the texts of the record, the full dates in it, and the years of those dates."""
    issue = inp.issue
    texts = [inp.record.name, issue.theme, issue.rationale, issue.source_detail]
    for o in issue.objectives:
        texts += [o.description, o.outcome or "", o.proof_statement or "", o.influence_evidence or ""]
    for c in issue.commitments:
        texts += [c.text, c.evidence or "", c.proof_statement or ""]
    texts += [c.summary for c in issue.correspondence] + [t.reason for t in issue.escalation_history + issue.milestone_history]
    fields = [issue.opened_at, inp.closed_on or ""]
    if inp.next_step:
        texts.append(inp.next_step["text"])
        fields.append(inp.next_step.get("due") or "")
    fields += (
        [o.target_date or "" for o in issue.objectives]
        + [o.started_at or "" for o in issue.objectives]
        + [o.closed_at or "" for o in issue.objectives]
    )
    fields += [c.date for c in issue.correspondence] + [c.made_at for c in issue.commitments]
    fields += [c.validated_at or "" for c in issue.commitments] + [c.target_date or "" for c in issue.commitments]
    fields += [t.changed_at for t in issue.escalation_history + issue.milestone_history]
    dates = {_day(f) for f in fields if DATE_RE.match(f or "")} | {d for t in texts for d in DATE_RE.findall(t)}
    return set().union(*(_numbers(t) for t in texts)), dates, {int(d[:4]) for d in dates}


def _unknown_numbers(text: str, inp: Inputs, figure: dict | None) -> list[str]:
    known, dates, years = _record_numbers(inp)
    if figure:
        known |= {figure["from"]["value"], figure["to"]["value"]}
        known |= {float(n) for n in NUMBER_RE.findall(figure["change"])}
        years |= {figure["from"]["year"], figure["to"]["year"]}
    shown = DATE_RE.sub(lambda m: " " if m.group(0) in dates else m.group(0), text)
    out = []
    for token in NUMBER_RE.findall(shown):
        value = float(token.replace(",", ""))
        if value not in known and not (value == int(value) and int(value) in years):
            out.append(token)
    return out


def _problem(code: str, part: str, value: str = "") -> dict:
    return {"code": code, "part": part, "value": value}


def _text_problems(parts: dict[str, str], overridden: set[str], inp: Inputs, figure: dict | None) -> list[dict]:
    problems = []
    for part, text in parts.items():
        if part != "theme" and not text.strip():
            problems.append(_problem("gap", part))
        if part not in overridden and len(text) > LIMITS[part]:
            problems.append(_problem("too_long", part, f"{len(text)} > {LIMITS[part]}"))
        for flag in phrase_check(text, inp.blocklist):
            problems.append(_problem("phrase", part, flag["phrase"]))
        for hit in person_hits(text, inp.record, inp.issue):
            problems.append(_problem("person", part, hit))
        if part in overridden:
            problems += [_problem("number", part, n) for n in _unknown_numbers(text, inp, figure)]
    return problems


# ---- anonymising ----------------------------------------------------------------------------------------------------


# "SpA" also as "S.p.A.", "plc" as "p.l.c.", with a comma before: "HP, Inc."
LEGAL_FORM_RE = re.compile(r"[\s,]+(?:" + "|".join(r"\.?".join(form) + r"\.?" for form in LEGAL_FORMS) + r")$", re.IGNORECASE)


def _without_legal_form(name: str) -> str:
    """The name without its legal forms at the end ("Foo Holding AG" -> "Foo Holding"); itself when nothing is left."""
    name = name.strip()
    stripped = name
    while (shorter := LEGAL_FORM_RE.sub("", stripped, count=1)) != stripped and shorter:
        stripped = shorter
    return stripped or name


def name_variants(names: tuple[str, ...]) -> list[str]:
    out = {n.strip() for n in names if n.strip()}
    out |= {_without_legal_form(n) for n in list(out)}
    return sorted(out, key=lambda n: (-len(n), n))


def _name_patterns(inp: Inputs) -> list[re.Pattern]:
    patterns = []
    for name in name_variants(inp.names):
        patterns.append(_whole(name, ignore_case=len(name) >= 4))
    for ident in sorted({i.strip() for i in inp.identifiers if len(i.strip()) >= 3}, key=lambda i: (-len(i), i)):
        patterns.append(_whole(ident, ignore_case=len(ident) >= 4))
    return patterns


def _anonymiser(inp: Inputs):
    patterns = _name_patterns(inp)

    def anonymise(text: str) -> str:
        for pattern in patterns:
            text = pattern.sub(THE_COMPANY, text)
        return DOUBLE_ARTICLE_RE.sub(r"\1 company", text)

    return anonymise


def _name_problems(texts: dict[str, str], inp: Inputs, sector: str | None) -> list[dict]:
    skip = {w.lower() for w in LEGAL_FORMS} | GENERAL_WORDS | {w.lower() for w in _words(sector or "")}
    name_words = {w.lower() for n in inp.names for w in _words(n) if len(w) >= 4} - skip
    problems = []
    for part, text in texts.items():
        for pattern in (ISIN_RE, LEI_RE):
            problems += [_problem("name", part, m) for m in pattern.findall(text)]
        problems += [_problem("name", part, w) for w in _words(text) if w.lower() in name_words]
    return problems


def names_in(text: str, inp: Inputs) -> list[str]:
    """What of the company's names and identifiers still stands in `text` (a file's text, for instance)."""
    found = [p["value"] for p in _name_problems({"file": text}, inp, sector_of(inp))]
    return found + (["name"] if not found and _anonymiser(inp)(text) != text else [])


def mention(text: str, inp: Inputs) -> str | None:
    """The company's full name or an identifier as `text` writes it. A single word in small letters is taken for the
    ordinary word: a target is not the company Target."""
    found = (m[0] for pattern in _name_patterns(inp) for m in pattern.finditer(text))
    return next((name for name in found if " " in name or not name[0].islower()), None)


# ---- the version ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Version:
    content: dict
    problems: list[dict]

    @property
    def sha256(self) -> str:
        return sha256_of(self.content)


def sector_of(inp: Inputs) -> str | None:
    return (inp.record.sector or inp.register_sector or "").strip() or None


def record_texts(inp: Inputs) -> dict[str, str]:
    """What each part says when nobody wrote it by hand."""
    return _record_texts(inp, anonymous=False)


def build(inp: Inputs, doc: dict, anonymous: bool) -> Version:
    """The content of one version from the record and the stored texts and figure choice of `doc`, with its problems.
    Computed on every read; `versions.py` keeps a copy whenever it changed."""
    base = _record_texts(inp, anonymous)
    overrides = {p: o["value"] for p, o in doc.get("texts", {}).items() if p in LIMITS}
    texts = {**base, **overrides}
    figure, problems = _figure(inp, doc.get("figure"), anonymous)
    problems = problems + _text_problems(texts, set(overrides), inp, figure)
    if inp.issue.data_source in SIMULATED_SOURCES:
        problems.append(_problem("simulated", "issue"))
    if inp.restricted:
        problems.append(_problem("restricted", "issue"))
    timeline, more = _timeline(inp)
    sector = sector_of(inp)
    header = {
        "company": inp.record.name, "sector": sector, "theme": texts["theme"],
        "pillars": [p.value for p in inp.issue.esg_pillars], "period": _period(inp),
        "status": "Ongoing" if inp.issue.status not in CLOSED else inp.issue.status.value.capitalize(),
    }  # fmt: skip
    parts = {p: texts[p] for p in ("reason", "goal", "result", "next_step")}
    content = {"header": header, **parts, "timeline": timeline, "timeline_more": more, "figure": figure}
    if not anonymous:
        return Version(content, problems)
    anonymise = _anonymiser(inp)

    def anonymous_entry(entry: dict) -> dict:
        shown = {**entry, "text": anonymise(entry["text"])}
        if "detail" in entry:
            detail = anonymise(entry["detail"])
            shown["detail"] = "" if _name_problems({"detail": detail}, inp, sector) else detail
        return shown

    header = {**header, "company": f"{sector} company" if sector else "A company", "theme": anonymise(texts["theme"])}
    content = {
        "header": header,
        **{p: anonymise(t) for p, t in parts.items()},
        "timeline": [anonymous_entry(e) for e in timeline],
        "timeline_more": more,
        "figure": figure,
    }
    residual = {"theme": header["theme"], **{p: content[p] for p in parts}}
    residual |= {f"timeline:{i}": e["text"] for i, e in enumerate(content["timeline"])}
    return Version(content, problems + _name_problems(residual, inp, sector))
