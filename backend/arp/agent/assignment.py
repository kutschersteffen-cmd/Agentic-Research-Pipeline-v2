"""An assignment: a whole piece of work instead of one answer (spec analyst-assignment). The company analysis takes seven fixed
steps. Code reads the data and writes every figure; the model writes three short texts, each sentence with the mark of its source. A sentence
without a source, with a figure its source does not hold or with advice to buy or sell is left out (`assignment_check`). A missing
model or missing data costs a section, not the analysis."""
from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from arp.agent import vote_answer
from arp.agent.assignment_check import SOURCE_HEADINGS, Checked, Source, checked, without_marks
from arp.agent.company_answer import INPUT, shown_date, shown_number, shown_value
from arp.agent.counted import counted, plain
from arp.agent.read_args import ReadArgError, company_id
from arp.agent.router import TurnRouting, run_read
from arp.agent.vote_summary import language
from arp.core.auth import Principal
from arp.core.fiscal_year import fiscal_year_of
from arp.db.company_view import SEC_SOURCE
from arp.db.strata_dataset import shown_source
from arp.platform.llm.base import LLMClient
from arp.platform.semantic import working

KEY_FIGURES = ("Revenue", "Operating income", "Net income", "Operating cash flow", "Capex")
COMPARED = ({"metric": "Revenue"}, {"metric": "Revenue", "growth_years": 1}, {"metric": "Operating income", "divided_by": "Revenue"},
            {"metric": "Net income", "divided_by": "Revenue"})
MAX_PEERS = 5
MAX_SENTENCES = 5
FILINGS_SHOWN = 50
FILING_KINDS = ["annual", "interim", "event", "proxy"]  # stake reports and insiders' trades say nothing about the business
MODEL_TIMEOUT_S = 120
NOT_WRITTEN = "ARP could not write this section."
NOT_READ = "ARP could not read all the data for this section, so something may be missing here."
SOURCES = SOURCE_HEADINGS[0]
_GERMAN = {
    "Summary": "Zusammenfassung", "Key figures": "Kennzahlen", "Compared with peers": "Vergleich mit Wettbewerbern", "Why the figures moved": "Warum sich die Zahlen bewegt haben",
    "Risks the company names": "Risiken, die das Unternehmen nennt", "Since the annual report": "Seit dem Geschäftsbericht", "Our votes and engagements": "Unsere Abstimmungen und Engagements",
    SOURCES: SOURCE_HEADINGS[1], NOT_READ: "ARP konnte nicht alle Daten für diesen Abschnitt lesen. Hier kann etwas fehlen.",
    "Annual report": "Geschäftsbericht", "Votes": "Abstimmungen", "Engagements": "Engagements", "Risk factors": "Risikofaktoren", "Management discussion": "Lagebericht",
    NOT_WRITTEN: "ARP konnte diesen Abschnitt nicht schreiben.",
    "Revenue": "Umsatz", "Operating income": "Operatives Ergebnis", "Net income": "Nettoergebnis", "Operating cash flow": "Operativer Cashflow", "Capex": "Investitionen",
    "Revenue growth": "Umsatzwachstum", "operating margin": "operative Marge", "net margin": "Nettomarge",
    "ARP holds no figures for this company.": "ARP hat keine Zahlen zu diesem Unternehmen.",
    "ARP holds no figures for these companies.": "ARP hat keine Zahlen zu diesen Unternehmen.",
    "ARP holds no value for the newest fiscal year.": "ARP hat keinen Wert für das neueste Geschäftsjahr.",
    "ARP holds no sector or no revenue for this company, so it has no peers to compare.": "ARP hat keinen Sektor oder keinen Umsatz zu diesem Unternehmen und kann es daher nicht vergleichen.",
    "ARP holds no list of filings for this company.": "ARP hat keine Liste der Meldungen dieses Unternehmens.",
    "ARP holds no votes and no engagements for this company.": "ARP hat keine Abstimmungen und keine Engagements zu diesem Unternehmen.",
    "The management discussion does not say what moved revenue or profit.": "Der Lagebericht nennt nicht, was Umsatz oder Ergebnis bewegt hat.",
    "ARP holds no management discussion for this company.": "ARP hat keinen Lagebericht zu diesem Unternehmen.",
    "ARP holds no annual report text for this company.": "ARP hat keinen Text des Geschäftsberichts zu diesem Unternehmen.",
    # what an 8-K reports (`filing_reads`)
    "new major contract": "neuer wichtiger Vertrag", "contract ended": "Vertrag beendet", "insolvency": "Insolvenz", "cyber incident": "Cybervorfall",
    "acquisition or disposal": "Kauf oder Verkauf von Unternehmensteilen", "results": "Ergebnisse", "new debt": "neue Schulden", "debt due early": "Schulden vorzeitig fällig",
    "restructuring": "Restrukturierung", "impairment": "Wertminderung", "delisting notice": "Hinweis auf Delisting", "unregistered share sale": "nicht registrierter Aktienverkauf",
    "change of auditor": "Wechsel des Abschlussprüfers", "earlier accounts not reliable": "frühere Abschlüsse nicht verlässlich", "change of control": "Kontrollwechsel",
    "change of directors or officers": "Wechsel im Board oder Management", "change of bylaws": "Satzungsänderung", "shareholder votes": "Abstimmung der Aktionäre",
    "investor information": "Anlegerinformation", "other events": "andere Ereignisse",
}  # fmt: skip


def in_german(text: str) -> str:
    """A fixed word of an analysis in German; anything else stays as it is."""
    return _GERMAN.get(text, text)


SYSTEM = f"""\
You write one section of a company analysis for an investment analyst. Use only the numbered sources shown; never your memory.
Return at most {MAX_SENTENCES} short, plain sentences. sources: the numbers of the sources each sentence rests on, at least one,
and only those that say it. Copy every figure exactly as it stands there, with its unit, and compute none. Name the cause the source
names. Say what the company states as its statement. No recommendation to buy, sell or hold, no price, no forecast of your own."""


class AssignmentRequest(BaseModel):
    """What the worker needs to do the work, with every name resolved."""

    kind: Literal["company_analysis"] = "company_analysis"
    company_id: str
    company: str
    peer_ids: list[str] = []  # empty: ARP picks them
    language: Literal["English", "German"] = "English"
    remark: str | None = None  # why the version before was sent back


class Assignment(AssignmentRequest):
    """What a finished turn keeps of its assignment. A decision is final."""

    state: Literal["to_approve", "approved", "sent_back"] = "to_approve"
    decided_by: str | None = None
    decided_at: str | None = None
    decision_note: str | None = None


class SourcedSentence(BaseModel):
    text: str
    sources: list[int] = Field(description="Numbers of the sources shown that the sentence rests on.")


class AssignmentText(BaseModel):
    sentences: list[SourcedSentence]


def resolve(args: dict[str, Any], question: str = "") -> AssignmentRequest:
    """The request for the names a person typed, in the language of the question; raises ReadArgError when a name is unknown or can mean several."""
    typed = str(args.get("company") or "").strip()
    if not typed:
        raise ReadArgError("Name the company to analyse.")
    cid = company_id(typed)
    peers = args.get("peers") or []
    peer_ids = dict.fromkeys(company_id(str(p)) for p in ([peers] if isinstance(peers, str) else peers))
    return AssignmentRequest(company_id=cid, company=_name(cid), peer_ids=[p for p in peer_ids if p != cid][:MAX_PEERS],
                             language=language(question))


def _name(cid: str) -> str:
    from arp.platform.semantic import registry

    return registry.get("EntityResolver").describe([cid])[cid].name


@dataclass
class _Work:
    request: AssignmentRequest
    who: Principal
    trust_floor: str
    llm: LLMClient
    on_step: Callable[[list[dict[str, Any]]], None]
    reads: list[dict[str, Any]] = field(default_factory=list)
    sections: list[tuple[str, str]] = field(default_factory=list)  # the numbers ARP wrote carry their figure (`counted`)
    held: dict[str, list[Any]] = field(default_factory=dict)  # what was read for each section
    failed: bool = False  # a read of the section at hand gave an error: what it would have said is unknown, not missing
    passages: list[dict[str, Any]] = field(default_factory=list)  # those a sentence names, in the order of their marks
    written: list[dict[str, str]] = field(default_factory=list)  # each sentence of the model that stands, with its marks
    log: list[dict[str, Any]] = field(default_factory=list)  # every read and what was left out, for the audit trail
    left_out: list[Checked] = field(default_factory=list)

    @property
    def german(self) -> bool:
        return self.request.language == "German"

    def say(self, text: str) -> str:
        return _GERMAN[text] if self.german else text

    def gap(self, text: str) -> str:
        """`text` says that ARP holds nothing, which is known only when every read worked."""
        return self.say(NOT_READ if self.failed else text)

    async def section(self, title: str, writing: Awaitable[str]) -> None:
        before = len(self.reads)
        body = await writing
        if self.failed and self.say(NOT_READ) not in body:
            body += f"\n{self.say(NOT_READ)}"
        self.failed = False
        self.sections.append((title, body))
        self.held[title] = [r["result"] for r in self.reads[before:]]

    async def read(self, capability: str, *, keep: bool = True, **args: Any) -> dict[str, Any] | None:
        """The read's result, None when it failed; `keep` puts it among the turn's sources."""
        started = time.monotonic()
        routing = TurnRouting(route="read", capability=capability, args=args, standalone_question="", reason="")
        with working.recorded() as workings:
            outcome = await run_in_threadpool(run_read, routing, {}, self.trust_floor, self.who)
        found = outcome.get("result")
        result = found.model_dump(mode="json") if isinstance(found, BaseModel) else found
        seconds = round(time.monotonic() - started, 1)
        self.log.append({"kind": "read", "capability": capability, "asked": args, "used": outcome.get("args") or {}, "result": result,
                         "error": outcome.get("error"), "seconds": seconds, "workings": [asdict(w) for w in workings]})
        if outcome["status"] != "done":
            self.failed = True
            return None
        if keep:
            self.reads.append({"capability": capability, "args": args, "result": result, "seconds": seconds})
            await run_in_threadpool(self.on_step, self.steps())
        return result

    def steps(self) -> list[dict[str, Any]]:
        return [{"kind": "read", "capability": r["capability"], "args": r["args"], "seconds": r["seconds"]} for r in self.reads]

    def mark(self, source: Source) -> str:
        """[1] for a passage, which the last section quotes; [Key figures] for a section of the analysis."""
        if source.passage is None:
            return f"[{self.say(source.title or '')}]"
        if source.passage not in self.passages:
            self.passages.append(source.passage)
        return f"[{self.passages.index(source.passage) + 1}]"


async def write(request: AssignmentRequest, llm: LLMClient, who: Principal, *, trust_floor: str = "accepted",
                on_step: Callable[[list[dict[str, Any]]], None] = lambda steps: None, log: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The outcome of the finished turn. `on_step` hears of every read, so that the person can follow the work; `log` gets
    what was done, for the audit trail."""
    work = _Work(request, who, trust_floor, llm, on_step, log=[] if log is None else log)
    year, newest = await _newest(work)
    lost = work.failed  # the peers rest on the newest figure too
    await work.section("Key figures", _key_figures(work, year))
    work.failed = lost
    await work.section("Compared with peers", _peers(work, newest))
    report = await _report(work)
    lost, work.failed = work.failed, False
    await work.section("Why the figures moved", _moved(work, lost or bool(report)))
    work.failed = lost
    await work.section("Risks the company names", _risks(work, report))
    work.failed = lost  # without the report its date is unknown
    await work.section("Since the annual report", _filings(work, report[0]["filed_at"] if report else None))
    await work.section("Our votes and engagements", _stewardship(work))
    summary = await _text(work, "Summary: the points an analyst must know first, the most important one first", _own_sections(work))
    sources = _sources(work)
    marked = "\n\n".join(f"## {work.say(title)}\n{body}" for title, body in [("Summary", summary), *work.sections, *([(SOURCES, sources)] if sources else [])])
    work.log += [{"kind": "words", "text": marked, "every_number_marked": False}, {"kind": "write", "by": "model", "sentences": work.written},
                 {"kind": "check", "left_out": [{"sentence": c.text, "numbers": c.numbers, "why": c.why} for c in work.left_out]}]
    last = work.reads[-1] if work.reads else {"capability": None, "result": None}
    return {"status": "done", "narrative": plain(marked), "narrative_unverified": list(dict.fromkeys(n for c in work.left_out for n in c.numbers)), "steps": work.steps(),
            "capability": last["capability"], "result": last["result"],
            "earlier_reads": [{"capability": r["capability"], "result": r["result"]} for r in work.reads[:-1]],
            "assignment": Assignment(**request.model_dump()).model_dump(mode="json")}


def _own_sections(work: _Work) -> list[Source]:
    """The sections as the sources of the summary. The figures of the peers count only with the name they stand beside."""
    out = []
    for title, body in work.sections:
        text = without_marks(plain(body))
        own = [] if title == "Compared with peers" else [{"company": work.request.company, "text": text}]
        out.append(Source(f"{title}\n{text}", [*work.held[title], *own], title=title))
    return out


def _sources(work: _Work) -> str:
    """The passages behind the marks, word for word, and where the stored figures come from."""
    lines = []
    for n, p in enumerate(work.passages, 1):
        section, day, quote = work.say(p["section"].replace("_", " ").capitalize()), shown_date(p["filed_at"][:10], work.german), " ".join(p["text"].split())
        lines.append(f"- [{n}] {p['form']} vom {day}, {section}: „{quote}“ {p['url']}" if work.german else f"- [{n}] {p['form']}, filed {day}, {section}: “{quote}” {p['url']}")
    tables = [w for e in work.log if e["kind"] == "read" and e["capability"] == "query_companies" for w in e["workings"]]
    named = {str(row[i]) for w in tables for i, c in enumerate(w["columns"]) if c.split(" ")[-1] == "source" for row in w["rows"] if row[i]}
    if named:
        names = ", ".join(sorted("SEC company facts" if n == SEC_SOURCE else shown_source(n, n.replace("_", " ")) for n in named))
        lines.append(f"- Kennzahlen und Vergleich: in ARP gespeicherte Werte aus: {names}." if work.german else f"- Key figures and comparison: values stored in ARP from: {names}.")
    return "\n".join(lines)


# --- figures, written by code --------------------------------------------------------------------------------------


def _row_of(found: dict[str, Any] | None, cid: str) -> dict[str, Any] | None:
    return next((r for r in found["rows"] if r["company_id"] == cid), None) if found else None


async def _newest(work: _Work) -> tuple[int | None, dict[str, Any] | None]:
    """The newest fiscal year with a value of the first key figure stored, and the comparison row it stands in."""
    cid = work.request.company_id
    for metric in KEY_FIGURES:
        found = await work.read("query_companies", keep=False, columns=[{"metric": metric}], company_ids=[cid])
        if row := _row_of(found, cid):
            return fiscal_year_of(date.fromisoformat(row["period_end"])), {**row, "column": found["columns"][0]}
    return None, None


async def _key_figures(work: _Work, year: int | None) -> str:
    if year is None:
        return work.gap("ARP holds no figures for this company.")
    cid = work.request.company_id
    lines, values = [], _Values()
    for metric in KEY_FIGURES:
        found = {y: await work.read("query_companies", keep=y == year, columns=[{"metric": metric}], company_ids=[cid], fiscal_year=y) for y in (year, year - 1, year - 4)}
        lines.append(_figure_line(work, metric, [found[y] for y in (year, year - 1, year - 4)], values))
    if values.rows:
        columns = ["input", "input_year", "input_value", "unit", "period_end"]
        work.log.append({"kind": "calculated", "workings": [asdict(working.Working("yearly_change", columns, values.rows, values.figures))]})
    return "\n".join(lines)


@dataclass
class _Values:
    """The stored values the section names and the changes worked out from them, for the audit trail."""

    rows: list[list[Any]] = field(default_factory=list)
    figures: list[working.Figure] = field(default_factory=list)

    def add(self, name: str, row: dict[str, Any], column: dict[str, Any]) -> str:
        """Keeps the value and gives the name its number is marked with."""
        year = fiscal_year_of(date.fromisoformat(row["period_end"]))
        self.rows.append([name, year, row[column["key"]], column["unit"], row["period_end"]])
        return f"{INPUT}{name} {year}"


def _figure_line(work: _Work, metric: str, found: list[dict[str, Any] | None], values: _Values) -> str:
    now, before, earlier = (_row_of(f, work.request.company_id) for f in found)
    name = work.say(metric)
    if now is None:
        return f"- {name}: {work.say(NOT_READ if found[0] is None else 'ARP holds no value for the newest fiscal year.')}"
    column, german = found[0]["columns"][0], work.german
    key = column["key"]
    number = shown_number(now[key], german)
    newest = shown_value(now, column, german).replace(number, counted(number, values.add(name, now, column)), 1)
    line = f"- {name}: {newest} {'im Geschäftsjahr bis' if german else 'in the fiscal year to'} {shown_date(now['period_end'], german)}"
    if before and before.get(key) is not None:  # the same key, so the same unit
        was = counted(shown_number(before[key], german), values.add(name, before, column))
        if before[key] > 0 and now[key] > 0:
            change = (now[key] / before[key] - 1) * 100
            of = f"{name}, Veränderung zum Vorjahr, %" if german else f"{name}, change on the year before, %"
            values.figures.append(working.Figure(of, change, "input_value", expression=f"({{{len(values.rows) - 2}}} / {{{len(values.rows) - 1}}} - 1) * 100"))
            shown = counted(f"{change:+.1f}".replace(".", "," if german else "."), of)
            line += f", {shown} % zum Vorjahr ({was})" if german else f", {shown}% on the year before ({was})"
        else:
            line += f", nach {was} im Vorjahr" if german else f", after {was} the year before"
    if earlier and earlier.get(key) is not None:
        line += f"; {counted(shown_number(earlier[key], german), values.add(name, earlier, column))} {'vier Jahre zuvor' if german else 'four years before'}"
    return line + "."


async def _peers(work: _Work, newest: dict[str, Any] | None) -> str:
    cid, ids = work.request.company_id, work.request.peer_ids
    if not ids:
        ids = await _nearest(work, newest)
    if not ids:
        return work.gap("ARP holds no sector or no revenue for this company, so it has no peers to compare.")
    found = await work.read("query_companies", columns=list(COMPARED), company_ids=[cid, *ids])
    if found is None or not found["rows"]:
        return work.gap("ARP holds no figures for these companies.")
    lines = []
    for row in found["rows"]:
        values = [f"{figure_label(c['key'], work.german)} {shown_value(row, c, work.german)}" for c in found["columns"] if row.get(c["key"]) is not None]
        lines.append(f"- {'**' + row['company'] + '**' if row['company_id'] == cid else row['company']}: {', '.join(values)}")
    missing = found.get("companies_without_value") or []
    chosen, none = (("Verglichen mit den Unternehmen des Sektors {} mit dem nächsten Umsatz.", "Kein Wert ist gespeichert für {}.") if work.german else
                    ("Peers: the companies of the sector {} with the nearest revenue.", "No value is stored for {}."))
    if not work.request.peer_ids:
        lines.append(chosen.format(newest["sector"]))
    if missing:
        lines.append(none.format(", ".join(missing)))
    return "\n".join(lines)


def figure_label(key: str, german: bool) -> str:
    """A compared figure in the words of the analysis."""
    name = key.split(",", 1)[0]
    name = {"Operating income / Revenue": "operating margin", "Net income / Revenue": "net margin"}.get(name, name)
    return in_german(name) if german else name


async def _nearest(work: _Work, newest: dict[str, Any] | None) -> list[str]:
    """The companies of the sector whose revenue lies nearest: the next ones above and below, then the closest of both."""
    if newest is None or not newest.get("sector") or not newest["column"]["key"].startswith("Revenue"):
        return []
    key, cid = newest["column"]["key"], work.request.company_id
    in_ones = newest[key] * _SCALE.get((newest["column"]["unit"] or "").rsplit(" ", 1)[-1], 1)
    near: dict[str, float] = {}
    for bound, order in (("min", "asc"), ("max", "desc")):
        found = await work.read("query_companies", keep=False, columns=[{"metric": "Revenue", bound: in_ones}], sectors=[newest["sector"]], order=order, limit=MAX_PEERS + 1)
        near |= {r["company_id"]: abs(r[key] - newest[key]) for r in (found or {"rows": []})["rows"] if r.get(key) is not None and r["company_id"] != cid}
    return sorted(near, key=lambda c: (near[c], c))[:MAX_PEERS]


_SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9}


async def _filings(work: _Work, since: str | None) -> str:
    start = date.fromisoformat(since[:10]) + timedelta(days=1) if since else date.today() - timedelta(days=365)
    found = await work.read("list_filings", company_ids=[work.request.company_id], kinds=FILING_KINDS, filed_from=start.isoformat(), limit=FILINGS_SHOWN)
    if not found or any("holds no list" in n for n in found["notes"]):
        return work.gap("ARP holds no list of filings for this company.")
    lines = [f"- {shown_date(r['filed_at'][:10], work.german)}, {r['form']}{': ' + _about(work, r['about']) if r['about'] else ''}" for r in found["rows"]]
    if len(lines) == FILINGS_SHOWN:
        lines.append(f"Gezeigt sind die neuesten {FILINGS_SHOWN}." if work.german else f"The newest {FILINGS_SHOWN} are shown.")
    none = (f"Seit dem {shown_date(str(start), True)} ist kein Bericht, kein Ereignis und keine Einladung zur Hauptversammlung gelistet." if work.german
            else f"No report, event or proxy statement is listed since {start}.")
    return "\n".join(lines) or none


def _about(work: _Work, about: str) -> str:
    return ", ".join(_GERMAN.get(part, part) for part in about.split(", ")) if work.german else about


async def _stewardship(work: _Work) -> str:
    cid = work.request.company_id
    votes = await work.read("query_votes", company_ids=[cid])
    talks = await work.read("query_stewardship", company_ids=[cid])
    parts = [_votes(work, votes)] if votes else []
    parts += [f"- Engagement {'zu' if work.german else 'on'} {r['theme']}: {r['status']}" for r in (talks or {"rows": []})["rows"]]
    return "\n".join(p for p in parts if p) or work.gap("ARP holds no votes and no engagements for this company.")


def _votes(work: _Work, found: dict[str, Any]) -> str:
    """What an answer about votes says, as part of this section: its headings are bold lines, its dates in the language of the analysis."""
    text = vote_answer.with_figures("Wie haben wir abgestimmt?" if work.german else "How did we vote?", found) or ""
    text = re.sub(r"^#+ (.+)$", r"**\1**", text, flags=re.MULTILINE)
    return re.sub(r"\b\d{4}-\d\d-\d\d\b", lambda m: shown_date(m[0], work.german), text)


# --- texts, written by the model ----------------------------------------------------------------------------------

NO_REPORT = "ARP holds no annual report text for this company."


async def _report(work: _Work) -> list[dict[str, Any]]:
    found = await work.read("read_annual_report", company_ids=[work.request.company_id], section="risk_factors")
    return found["rows"] if found else []


async def _moved(work: _Work, has_report: bool) -> str:
    found = await work.read("read_annual_report", company_ids=[work.request.company_id], section="management_discussion",
                            query="revenue operating income increased decreased driven by", limit=10)
    if found and any(note.endswith("no passage holds these words") for note in found["notes"]):
        return work.say("The management discussion does not say what moved revenue or profit.")
    if not found or not found["rows"]:
        return work.gap("ARP holds no management discussion for this company." if has_report else NO_REPORT)
    return await _text(work, "Why the figures moved: what drove revenue and profit in the year reported", [Source(r["text"], [{"rows": [r]}], passage=r) for r in found["rows"]])


async def _risks(work: _Work, report: list[dict[str, Any]]) -> str:
    if not report:
        return work.gap(NO_REPORT)
    headings = [{**r, "text": line} for r in report for line in r["text"].split("\n")]
    return await _text(work, "Risks the company names: the ones that weigh most on its business, each in one sentence", [Source(h["text"], [{"rows": [h]}], passage=h) for h in headings])


_WRONG = """

Write the whole section again. These sentences did not hold. Either they name no source shown, or their own sources do not hold a
figure of theirs for this company, or they advise to buy, sell or hold:
"""


async def _text(work: _Work, task: str, sources: list[Source]) -> str:
    """The section's sentences that hold, each with the marks of its sources. The model gets one more try with what was wrong."""
    shown = "\n\n".join(f"[{i}] {source.text}" for i, source in enumerate(sources, 1))
    remark = f"\n\nThe reviewer sent the last version back with this remark: {work.request.remark}" if work.request.remark else ""
    prompt = f"Company: {work.request.company}\nSection: {task}\nWrite in {work.request.language}.{remark}\n\nSources:\n{shown}"
    said: list[Checked] = []
    for _ in range(2):
        wrong = [c for c in said if c.why]
        answer = await _asked(work.llm, prompt + (_WRONG + "\n".join(f"- {c.text}" for c in wrong) if wrong else ""))
        if answer is None:
            break
        said = [await run_in_threadpool(checked, s.text, s.sources, sources, work.request.company) for s in answer]
        if not any(c.why for c in said):
            break
    work.left_out += [c for c in said if c.why]
    kept = [(c.text, " ".join(dict.fromkeys(map(work.mark, c.sources)))) for c in said if not c.why]
    work.written += [{"sentence": text, "marks": marks} for text, marks in kept]
    return " ".join(f"{text} {marks}" for text, marks in kept) or work.say(NOT_WRITTEN)


async def _asked(llm: LLMClient, prompt: str) -> list[SourcedSentence] | None:
    try:
        out, _usage = await asyncio.wait_for(llm.complete_structured(system=SYSTEM, prompt=prompt, output_model=AssignmentText), MODEL_TIMEOUT_S)
    except Exception:  # noqa: BLE001 - the figures stand without the text
        return None
    return out.sentences[:MAX_SENTENCES]
