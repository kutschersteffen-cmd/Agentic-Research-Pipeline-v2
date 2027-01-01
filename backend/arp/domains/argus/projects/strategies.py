"""The strategies the calibration agent works out for a finding without a model, and the trial every rule has to pass.

A rule is kept when it settles at least one of the findings it was made for and does no harm to any value known to be right.
Two kinds can never let a wrong value through, so they go live by themselves: a stop word sends more values to a person, a
page word makes ARP read more pages. Every other change stays a proposal that a person tries and adopts. `findings.py` keeps
the rules and what they were learned from."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from arp.checks.stop_words import says, words_of
from arp.domains.argus.projects.measure import RunRead
from arp.domains.argus.projects.yardstick import CheckedFact, Finding, is_right, shown
from arp.extraction.critical_review import OPEN as SCHEMA_OPEN
from arp.extraction.page_evidence import worded_pages
from arp.extraction.special_cases import KINDS, UNKNOWN
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from arp.schemas.object_types import ObjectType

RuleKind = Literal["stop_word", "page_word"]
WRONG = {"wrong_value", "wrong_answer", "wrong_year"}
MIN_RIGHT = 5  # values known to be right a stop word must spare: fewer prove nothing
MAX_MORE_PAGES = 10  # of a report a page word may add
MIN_LETTERS = 5
MAX_TRIED = 20  # words of one finding, the most promising first
# Words that say a figure is not what it seems. They come first; any other word needs a wrong
# value of a second company that carries it, else it only describes the one report.
TELLING = re.compile(r"^(?:cumul|lifetime|total|sum|expected|estimat|forecast|target|planned|since|until|baseline|average|intensity|previous|restated|"
                     r"gross|scope|consum|demand|kumul|gesamt|erwart|geplant|prévu|cumul|total|esperad|previst)", re.IGNORECASE)


@dataclass(frozen=True)
class Trial:
    fixed: frozenset[str]  # the fact ids of the findings the rule settles
    harmed: int = 0  # values known to be right that it stops, or reports it would make far longer
    proven: bool = True  # enough known values stood against it
    cost: int = 0  # more pages to read

    @property
    def harmless(self) -> bool:
        return self.proven and not self.harmed


class Rule(BaseModel):
    """One word on one field or object type. `on` is the id in this project, `source` the one every copy of the schema shares."""

    kind: RuleKind
    word: str
    on: str
    source: str


class SpecialCaseCount(BaseModel):
    """One kind of `arp.extraction.special_cases.KINDS` in the newest run."""

    kind: str
    name: str
    by_rule: int
    to_person: int


class SchemaNote(BaseModel):
    """A place where the critical review of the newest run found that the schema allows two readings."""

    field_id: str
    text: str
    values: int


# --- what a run gives a trial ----------------------------------------------------------------------------------------


class Known:
    """The values people checked, beside what the run read and the pages of its reports. Held-out values are never in it."""

    def __init__(self, schema: DataPointSchema, facts: list[CheckedFact], findings: list[Finding], read: RunRead) -> None:
        self.schema = schema
        self.fields: dict[str, FieldDefinition] = {f.field_id: f for f in schema.fields}
        self.types: dict[str, ObjectType] = {t.type_id: t for t in schema.object_types}
        self.facts = {f.fact_id: f for f in facts if not f.held_out and f.company_id in read.records}
        self.findings = [f for f in findings if f.fact_id in self.facts]
        self.names = [n for n in read.names.values() if n]
        self._read = read
        self._texts: dict[str, list[str]] = {}
        self._unread: dict[tuple, dict[int, str]] = {}

    def rows(self, field_id: str) -> list[tuple[str, dict]]:
        return [(company, row) for company, record in self._read.records.items() for row in record.get("fields") or []
                if row.get("field_id") == field_id and row.get("value") is not None]

    def right_rows(self, field_id: str) -> list[dict]:
        return [row for company, row in self.rows(field_id)
                if any(is_right(row, f) for f in self.facts.values() if f.right and (f.company_id, f.field_id) == (company, field_id))]

    def wrong_row(self, finding: Finding) -> dict | None:
        return next((row for company, row in self.rows(finding.field_id)
                     if company == finding.company_id and shown(row.get("value"), row.get("unit")) == finding.read), None)

    def pages(self, company_id: str) -> list[str]:
        if company_id not in self._texts:
            self._texts[company_id] = self._read.page_texts(company_id)
        return self._texts[company_id]

    def page_of(self, finding: Finding) -> int | None:
        return self.facts[finding.fact_id].page

    def pages_of_word(self, type_id: str, word: str) -> dict[str, set[int]]:
        """Company id -> the pages that only this word brings; empty for an object type that does not read by words."""
        kind = self.types.get(type_id)
        if kind is None or not kind.page_units:
            return {}
        others = tuple(w for w in kind.page_words if w != word)
        out: dict[str, set[int]] = {}
        for company in {f.company_id for f in self.facts.values()}:
            unread = self._unread_pages(company, type_id, others)
            if any(word.casefold() in text for text in unread.values()):  # reading all pages again by all words is slow
                brought = worded_pages(self.pages(company), kind.page_units, [*others, word])
                out[company] = {p for p in brought if p in unread}
            else:
                out[company] = set()
        return out

    def _unread_pages(self, company: str, type_id: str, words: tuple[str, ...]) -> dict[int, str]:
        """The pages these words do not bring, in small letters."""
        if (key := (company, type_id, words)) not in self._unread:
            texts = self.pages(company)
            read = set(worded_pages(texts, self.types[type_id].page_units, list(words))) if words else set()
            self._unread[key] = {p: text.casefold() for p, text in enumerate(texts, 1) if p not in read}
        return self._unread[key]

    def words(self, rule: Rule) -> list[str]:
        """The words the schema already has where the rule would put its own."""
        if rule.kind == "page_word":
            return self.types[rule.on].page_words if rule.on in self.types else []
        return self.fields[rule.on].check_config.stop_words if rule.on in self.fields else []

    def company(self, company_id: str) -> str:
        return self._read.names.get(company_id) or company_id

    def unread_figures(self) -> tuple[int, int]:
        """(values found only when the loop asked again, printed figures the two readers do not explain alike)."""
        said = {(company, u["doc_id"], u["page"], u["figure"], u["label"]): [a in self.fields and a for a in u["said"] if a]
                for company, trace in self._read.traces(self._read.records).items()
                for entry in (trace.get("fields") or {}).values() for u in entry.get("unread") or []}
        late = sum(len(a) == 2 and bool(a[0]) and a[0] == a[1] for a in said.values())
        return late, sum(len(a) < 2 or a[0] != a[1] for a in said.values())

    def special_cases(self) -> list[SpecialCaseCount]:
        """How often the newest run met each kind of special case, the unknown ones first."""
        met = Counter((c["kind"], c["needs_person"]) for record in self._read.records.values() for row in record.get("fields") or []
                      for c in row.get("special_cases") or [])
        counts = [SpecialCaseCount(kind=kind, name=k.name, by_rule=met[kind, False], to_person=met[kind, True]) for kind, k in KINDS.items()]
        return sorted((c for c in counts if c.by_rule or c.to_person), key=lambda c: (c.kind != UNKNOWN, -c.to_person, -c.by_rule))

    def schema_notes(self) -> list[SchemaNote]:
        """What the critical review of the newest run says the schema leaves open, the widest first."""
        met = Counter((row["field_id"], c["detail"]) for record in self._read.records.values() for row in record.get("fields") or []
                      for c in row.get("checks") or [] if c["check_id"] == SCHEMA_OPEN)
        return [SchemaNote(field_id=field_id, text=text, values=n) for (field_id, text), n in met.most_common()]

    def is_name(self, word: str) -> bool:
        return any(word.casefold() in name.casefold() for name in self.names)


# --- trials ----------------------------------------------------------------------------------------------------------


def try_rule(rule: Rule, known: Known) -> Trial:
    return (_try_stop if rule.kind == "stop_word" else _try_page)(rule, known)


def _try_stop(rule: Rule, known: Known) -> Trial:
    fixed = {f.fact_id for f in known.findings if f.cause in WRONG and f.field_id == rule.on and (row := known.wrong_row(f)) and says(row, [rule.word])}
    right = known.right_rows(rule.on)
    harmed = sum(bool(says(row, [rule.word])) for row in right)
    return Trial(frozenset(fixed), harmed, proven=len(right) >= MIN_RIGHT)


def _try_page(rule: Rule, known: Known) -> Trial:
    more = known.pages_of_word(rule.on, rule.word)
    fixed = {f.fact_id for f in known.findings if f.cause == "page_not_found" and known.fields[f.field_id].object_type == rule.on
             and known.page_of(f) in more.get(f.company_id, ())}
    return Trial(frozenset(fixed), sum(len(pages) > MAX_MORE_PAGES for pages in more.values()), proven=bool(more), cost=sum(map(len, more.values())))


# --- working a rule out ----------------------------------------------------------------------------------------------


def candidates(finding: Finding, known: Known) -> list[Rule]:
    """The words that could settle a finding, the most telling first."""
    field = known.fields.get(finding.field_id)
    if field is None:
        return []
    if finding.cause in WRONG:
        return [Rule(kind="stop_word", word=w, on=field.field_id, source=field.source_field_id or field.field_id) for w in _stop_words(finding, known)]
    if finding.cause == "page_not_found" and field.object_type:
        return [Rule(kind="page_word", word=w, on=field.object_type, source=field.object_type) for w in _page_words(finding, known)]
    return []


def _stop_words(finding: Finding, known: Known) -> list[str]:
    row = known.wrong_row(finding)
    if row is None:
        return []
    spared = {w for right in known.right_rows(finding.field_id) for w in words_of(right)}
    others = Counter(w for f in known.findings if f.cause in WRONG and f.field_id == finding.field_id and f.company_id != finding.company_id
                     and (r := known.wrong_row(f)) for w in words_of(r))
    usable = [w for w in words_of(row) if _usable(w, known) and w not in spared and (TELLING.match(w) or others[w])]
    return sorted(usable, key=lambda w: (not TELLING.match(w), -others[w]))[:MAX_TRIED]


def _page_words(finding: Finding, known: Known) -> list[str]:
    """The words of the lost page that stand on few other pages of its report, those of the schema's own language first."""
    texts, page = known.pages(finding.company_id), known.page_of(finding)
    if not page or page > len(texts):
        return []
    kind = known.types[known.fields[finding.field_id].object_type]
    own = _words(" ".join([kind.name, kind.description, *kind.search_queries, *(f"{f.name} {f.description}" for f in known.fields.values() if f.object_type == kind.type_id)]))
    pages_with = Counter(w for text in texts for w in _words(text))
    usable = [w for w in _words(texts[page - 1]) if _usable(w, known)]
    return sorted(usable, key=lambda w: (w not in own, pages_with[w], w))[:MAX_TRIED]


def _words(text: str) -> set[str]:
    return {w.casefold() for w in re.findall(r"[^\W\d_]+", text)}


def _usable(word: str, known: Known) -> bool:
    return len(word) >= MIN_LETTERS and not known.is_name(word)


def best(rules: list[Rule], known: Known) -> tuple[Rule, Trial] | None:
    """The harmless rule that settles the most findings; among equals the one with fewer pages to read, then the first."""
    tried = [(rule, trial) for rule in rules if (trial := try_rule(rule, known)).fixed and trial.harmless]
    return max(tried, key=lambda rt: (len(rt[1].fixed), -rt[1].cost), default=None)
