"""The audit trail of an answer (spec agent-audit-trail): what ARP was asked, what it read with which inputs, how it calculated
each figure from which stored values, and where every number of the text comes from. Built once when the turn ends, in the
language of the question, and stored write-once beside the turn, because the data behind an answer changes later."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp import __version__
from arp.agent import sandbox
from arp.agent.answer_export import answer_tables, company_names, format_value
from arp.agent.audit_words import LIST_ONLY, READS, SEARCHED, TRUST, Words
from arp.agent.known_questions import KNOWN_REASON
from arp.agent.narrative_check import checked_numbers
from arp.agent.vote_summary import language
from arp.db.engine import get_engine
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.strata_dataset import shown_json

_log = logging.getLogger(__name__)
NAMESPACE = "agent_audit"
_ENDS = "agent_audit_chain"  # one document, `last`: the number and checksum of the newest trail
_NOT_SHOWN = {"include_citations", "include_names", "summary_only", "trust_floor"}
_MAX_CELL = 2000


class Entry(BaseModel):
    label: str
    value: str


class AuditFigure(BaseModel):
    """A figure of a step with how it is calculated again: over the rows where column `where_column` holds `where_value`, the
    sum (or `median`, or without a `numerator` the count) of a column, divided by `denominator`, times `factor`."""

    label: str
    shown: float | None
    again: float | None = None
    agrees: bool | None = None  # None: rows were cut, so it was not calculated again
    numerator: int | None = None
    denominator: int | None = None
    divisor: float | None = None  # a fixed one, such as the market value of the whole portfolio
    factor: float = 1
    where_column: int | None = None
    where_value: str | None = None
    median: bool = False
    how: str = ""  # the same in words, for doing it by hand


class AuditFormula(BaseModel):
    """A column calculated row by row: `share` a/b*100, `ratio` a/b, `product` a*b, `growth` (a/b-1)*100."""

    result: int
    kind: Literal["share", "ratio", "product", "growth"]
    a: int
    b: int
    agrees: bool


class AuditTable(BaseModel):
    title: str
    columns: list[str]
    rows: list[list[Any]]
    total_rows: int
    figures: list[AuditFigure] = []
    formulas: list[AuditFormula] = []


class ReadAgain(BaseModel):
    """The call of a read as it ran, for running it again on today's data (`audit_repeat`)."""

    capability: str
    args: dict[str, Any]


class AuditStep(BaseModel):
    title: str
    text: str
    by: Literal["person", "rule", "model", "database", "sandbox"] = "rule"  # who decided or worked here
    at: str | None = None  # when it started, UTC
    call: ReadAgain | None = None
    status: Literal["done", "failed"] = "done"
    inputs: list[Entry] = []
    code: str | None = None
    tables: list[AuditTable] = []
    notes: list[str] = []
    seconds: float | None = None


class AuditNumber(BaseModel):
    """A number of the answer's text and where it stands in the data."""

    number: str
    sentence: str
    found: str | None


class AuditTrail(BaseModel):
    turn_id: str
    question: str
    language: Literal["en", "de"]
    asked_by: str
    asked_at: str
    complete: bool = True  # False: a turn from before the trail was stored, built from what the turn itself holds
    steps: list[AuditStep]
    answer: str | None = None
    numbers: list[AuditNumber] = []
    versions: list[Entry] = []  # of ARP, the model and its instructions
    number: int | None = None  # of all stored trails, without a gap; None: not stored
    previous: str | None = None  # the checksum of the trail with the number before
    checksum: str = ""  # SHA-256 of everything else


def checksum(trail: AuditTrail) -> str:
    body = trail.model_dump(mode="json", exclude={"checksum"})
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# --- one read --------------------------------------------------------------------------------------------------


def _shown(value: Any, names: dict[str, str]) -> str:
    if isinstance(value, list):
        return ", ".join(_shown(v, names) for v in value)
    if isinstance(value, dict):
        return "; ".join(f"{k.replace('_', ' ')}: {_shown(v, names)}" for k, v in value.items() if v is not None)
    return names.get(str(value), str(value))


def _inputs(args: dict[str, Any], say: Words) -> list[Entry]:
    ids = [i for key in ("company_ids", "company_id") for i in ([args[key]] if isinstance(args.get(key), str) else args.get(key) or [])]
    names = company_names([{"company_id": i} for i in ids])
    return [Entry(label=say.label(k), value=_shown(v, names)) for k, v in args.items() if v not in (None, [], {}, "") and k not in _NOT_SHOWN]


def _how(figure: AuditFigure, columns: list[str], say: Words) -> str:
    """The calculation of a figure in words, for doing it by hand."""
    def column(i: int) -> str:
        return f"„{columns[i]}“" if say.german else f"“{columns[i]}”"

    if figure.numerator is None:
        text = say("number of rows", "Anzahl der Zeilen")
    elif figure.median:
        text = f"{say('median of', 'Median von')} {column(figure.numerator)}"
    else:
        text = f"{say('sum of', 'Summe von')} {column(figure.numerator)}"
        if figure.denominator is not None:
            text += f" ÷ {say('sum of', 'Summe von')} {column(figure.denominator)}"
        elif figure.divisor is not None:
            text += f" ÷ {format_value('', figure.divisor)}"
        if figure.factor != 1:
            text += f" × {figure.factor:g}"
    if figure.where_column is not None:
        text += f", {say('rows where', 'Zeilen mit')} {column(figure.where_column)} = {figure.where_value or say('empty', 'leer')}"
    return text


def _table_of(working: dict[str, Any], say: Words) -> AuditTable:
    at = {c: i for i, c in enumerate(working["columns"])}
    figures = []
    for f in working["figures"]:
        below, where = f["denominator"], f["where"]
        figures.append(AuditFigure(
            label=say.figure(f["label"]), shown=f["shown"], again=f["again"], agrees=f["agrees"],
            numerator=None if f["numerator"] is None else at[f["numerator"]], denominator=at[below] if isinstance(below, str) else None,
            divisor=below if isinstance(below, int | float) else None, factor=f["factor"], median=f["median"],
            where_column=at[where[0]] if where else None, where_value=("" if where[1] is None else str(say.value(*where))) if where else None))
    columns = [say.label(c) for c in working["columns"]]
    for figure in figures:
        figure.how = _how(figure, columns, say)
    rows = [[say.value(c, v) for c, v in zip(working["columns"], row, strict=True)] for row in working["rows"]]
    # a column that is empty everywhere (no group was asked for) says nothing; the last ones hold ids
    return AuditTable(title=say("Values used", "Verwendete Werte"), columns=columns, rows=rows, total_rows=working["total_rows"],
                      figures=figures, formulas=[AuditFormula(result=at[f["result"]], kind=f["kind"], a=at[f["a"]], b=at[f["b"]], agrees=f["agrees"]) for f in working["formulas"]])


def _cell(key: str, value: Any) -> Any:
    if isinstance(value, dict | list):
        return _shown(value, {})[:_MAX_CELL] or None if value else None
    return value[:_MAX_CELL] if isinstance(value, str) else value


def _cited(row: dict[str, Any]) -> dict[str, Any]:
    """A row with the first passage behind its value as columns of its own."""
    first = next(iter(row.get("citations") or []), None) or {}
    return {k: v for k, v in row.items() if k != "citations"} | ({"document": first.get("title") or first.get("doc_id"), "page": first.get("page"), "quote": first.get("quote")} if first else {})


def result_tables(result: Any, say: Words, limit: int = 5000) -> list[AuditTable]:
    """The records a read returned, as they were stored."""
    tables = []
    for title, rows in answer_tables(result, company_names(result)):
        rows = [_cited(r) for r in rows]
        columns = list(dict.fromkeys(k for r in rows for k in r if k != "provenance"))
        tables.append(AuditTable(title=title, columns=[say.label(c) for c in columns], total_rows=len(rows),
                                 rows=[[_cell(c, r.get(c)) for c in columns] for r in rows[:limit]]))
    return tables


def _notes(result: Any, say: Words) -> list[str]:
    if not isinstance(result, dict):
        return []
    source = result.get("provenance") if isinstance(result.get("provenance"), dict) else {}
    out = [f"{say('Data as of', 'Datenstand')}: {source['as_of']}"] if source.get("as_of") else []
    for key, english, german in (("missing_count", "Records without a value, left out", "Einträge ohne Wert, nicht gezählt"),
                                 ("covered_weight_pct", "Share of the market value with a value, %", "Anteil des Marktwerts mit einem Wert, %"),
                                 ("conflicting_sources_count", "Values on which sources disagree; the more trusted source counts", "Werte, bei denen Quellen abweichen; es zählt die verlässlichere Quelle"),
                                 ("simulated_count", "Simulated values", "Simulierte Werte")):
        if source.get(key):
            out.append(f"{say(english, german)}: {format_value('', source[key])}")
    if sources := source.get("coverage_by_tier"):
        out.append(f"{say('Values by trust level', 'Werte nach Vertrauensstufe')}: {_shown(sources, {})}")
    if voted := result.get("voted_by"):
        out.append(f"{say('Votes of', 'Stimmen von')}: {_shown(voted, {})}")
    return out + [str(w) for w in [*(source.get("warnings") or []), *(result.get("notes") or [])]]


def read_step(entry: dict[str, Any], say: Words) -> AuditStep:
    capability, result = entry["capability"], entry["result"]
    title = say.pair(READS.get(capability) or (capability.replace("_", " "),) * 2)
    used = entry["used"] or entry["asked"]
    inputs = [Entry(label=say("Function", "Funktion"), value=capability), *_inputs(used, say)]
    ran: dict[str, Any] = {"by": "database", "at": entry.get("at"), "seconds": entry["seconds"]}
    if entry["error"]:
        return AuditStep(title=title, status="failed", text=f"{say('This read gave no data', 'Dieser Schritt lieferte keine Daten')}: {entry['error']}", inputs=inputs, **ran)
    if entry["workings"]:
        text = " ".join(say.method(w["method"], w["facts"]) for w in entry["workings"])
        tables = [_table_of(w, say) for w in entry["workings"]]
    else:
        text, tables = say.pair(SEARCHED if capability in ("search_sections", "read_annual_report") and used.get("query") else LIST_ONLY), result_tables(result, say)
    return AuditStep(title=title, text=text, inputs=inputs, tables=tables, notes=_notes(result, say), call=ReadAgain(capability=capability, args=used), **ran)


# --- the numbers of the answer --------------------------------------------------------------------------------


class _Places:
    """Every number of the steps with its place: calculated figures come before the values they were made from."""

    def __init__(self, steps: list[AuditStep], say: Words) -> None:
        self.say = say
        figures, cells = [], []
        for n, step in enumerate(steps, 1):
            for table in step.tables:
                figures += [(abs(f.shown), n, None, f.label) for f in table.figures if f.shown is not None]
                cells += [(abs(float(v)), n, r, column) for r, row in enumerate(table.rows, 1) for v, column in zip(row, table.columns, strict=True)
                          if isinstance(v, int | float) and not isinstance(v, bool)]
        self.groups = [sorted(figures, key=lambda p: p[0]), sorted(cells, key=lambda p: p[0])]

    def at(self, value: float, slack: float, about: str) -> str | None:
        """Of several places with the same value the one whose label the text around the number names most."""
        def named(label: str) -> int:
            return sum(len(part) for part in label.split(": ") if part.casefold() in about)

        for group in self.groups:
            low, high = bisect_left(group, value - slack, key=lambda p: p[0]), bisect_right(group, value + slack, key=lambda p: p[0])
            if low < high:
                _, step, row, label = min(group[low:high], key=lambda p: (-named(p[3]), p[1], p[2] or 0))
                return f"{self.say('Step', 'Schritt')} {step}, " + (f"{self.say('row', 'Zeile')} {row}, " if row else "") + label
        return None


def _decimals(text: str) -> int:
    last = re.search(r"[.,](\d+)\D*$", text)
    return len(last[1]) if last and (len(last[1]) != 3 or text.startswith("0")) else 0


def _find(text: str, value: float, places: _Places, about: str) -> str | None:
    size = abs(value)
    written = re.match(r"[-−$€£\s]*([\d.,]+)", text)
    decimals = _decimals(written[1]) if written else 0
    digits = float(re.sub(r"[.,]", "", written[1])) / 10**decimals if written else size
    scale = round(size / digits) if digits and size > digits * 10 else 1
    slack = 0.5 * 10**-decimals * scale + 1e-9
    stored_as = [1, *([1e6, 1e3, 1e9] if scale > 1 else []), *([100] if "%" in text else [])]  # in millions, thousands or billions; a fraction
    return next((place for unit in stored_as if (place := places.at(size / unit, slack / unit, about.casefold()))), None)


def _pieces(answer: str) -> Iterator[str]:
    """The text line by line, a table cell by cell with its row and column named."""
    head: list[str] | None = None
    for line in answer.splitlines():
        plain = re.sub(r"\*\*|`", "", line).strip(" #-")
        if not plain.startswith("|"):
            head = None
            yield plain
            continue
        cells = [c.strip() for c in plain.strip("|").split("|")]
        if head is None:
            head = cells
        elif not all(re.fullmatch(r":?-+:?", c) for c in cells):
            yield cells[0]
            yield from (f"{cells[0]}, {column}: {cell}" for column, cell in zip(head[1:], cells[1:], strict=False))


def _numbers(answer: str | None, steps: list[AuditStep], question: str, say: Words) -> list[AuditNumber]:
    places = _Places(steps, say)
    asked = {value for _, value in checked_numbers(question)}
    out = []
    for plain in _pieces(answer or ""):
        for text, value in checked_numbers(plain):
            found = _find(text, value, places, plain) or (say("The question", "Die Frage") if value in asked else None)
            out.append(AuditNumber(number=text.strip(), sentence=plain[:300], found=found))
    return out


# --- the trail ------------------------------------------------------------------------------------------------


def _question_step(turn: dict[str, Any], context: dict[str, Any], trust_floor: str, asked_at: str, say: Words) -> AuditStep:
    inputs = [Entry(label=say("Question", "Frage"), value=turn["question"])]
    if turn["standalone_question"] != turn["question"]:
        inputs.append(Entry(label=say("Read as", "Verstanden als"), value=turn["standalone_question"]))
    inputs += [Entry(label=say("Asked on", "Gefragt auf"), value=str(context.get("workspace") or "—")),
               Entry(label=say("Values allowed", "Zugelassene Werte"), value=say.pair(TRUST[trust_floor]))]
    if turn.get("skill"):
        inputs.append(Entry(label="Skill", value=turn["skill"]))
    return AuditStep(title=say("The question", "Die Frage"), text=say("What ARP was asked, and where.", "Was ARP gefragt wurde, und wo."), inputs=inputs, by="person", at=asked_at)


def _choice_step(turn: dict[str, Any], log: list[dict[str, Any]], model: str | None, say: Words) -> AuditStep:
    by_rule = turn["reason"] == KNOWN_REASON or turn["route"] == "assignment"
    text = (say("Every company analysis makes the same reads, in the same order. A fixed rule chose them, without a language model.",
                "Jede Unternehmensanalyse macht dieselben Abfragen in derselben Reihenfolge. Eine feste Regel hat sie gewählt, ohne Sprachmodell.") if turn["route"] == "assignment" else say("ARP knows this kind of question. A fixed rule chose the reads, without a language model.",
                "ARP kennt diese Art von Frage. Eine feste Regel hat die Abfragen gewählt, ohne Sprachmodell.") if by_rule else
            say("A language model chose what to read. It only chooses the function and its inputs; the figures come from the database.",
                "Ein Sprachmodell hat gewählt, was gelesen wird. Es wählt nur Funktion und Eingaben, die Zahlen kommen aus der Datenbank."))
    inputs = [Entry(label=say("Chosen", "Gewählt"), value=", ".join(dict.fromkeys(e["capability"] for e in log if e["kind"] == "read")) or turn["route"])]
    if not by_rule:
        inputs += [Entry(label=say("Reason", "Begründung"), value=turn["reason"]), *([Entry(label=say("Model", "Modell"), value=model)] if model else [])]
    return AuditStep(title=say("Choose what to read", "Abfrage wählen"), text=text, inputs=inputs, by="rule" if by_rule else "model")


def _writing_steps(turn: dict[str, Any], log: list[dict[str, Any]], numbers: list[AuditNumber], say: Words) -> list[AuditStep]:
    if not turn.get("narrative"):
        return []
    check = next((e for e in log if e["kind"] == "check"), None)
    written = next((e for e in log if e["kind"] == "write"), None)
    steps = [AuditStep(title=say("Write the answer", "Antwort schreiben"), text=say(
        "ARP wrote the figures and the tables by fixed rules. A language model wrote the sentences from the data of the steps above.",
        "ARP hat die Zahlen und Tabellen nach festen Regeln geschrieben. Ein Sprachmodell hat die Sätze aus den Daten der Schritte oben geschrieben.") if turn["route"] == "assignment" else say(
        "A language model wrote the text from the data of the steps above.", "Ein Sprachmodell hat den Text aus den Daten der Schritte oben geschrieben.") if written else say(
        "ARP filled fixed sentences with the figures of the steps above, without a language model.", "ARP hat feste Sätze mit den Zahlen der Schritte oben gefüllt, ohne Sprachmodell."),
        by="model" if written else "rule", at=(written or {}).get("at"))]
    missing = [n.number for n in numbers if n.found is None]
    notes = [f"{say('Left out, because the data does not bear it out', 'Weggelassen, weil die Daten es nicht belegen')}: {w['sentence']}" for w in (check or {}).get("left_out", [])]
    if (check or {}).get("rewritten"):
        notes.insert(0, say("The text was written a second time after the first check.", "Der Text wurde nach der ersten Prüfung ein zweites Mal geschrieben."))
    if missing:
        notes.append(f"{say('Not matched to one place automatically, please look', 'Nicht automatisch einer Stelle zugeordnet, bitte ansehen')}: {', '.join(missing)}")
    text = say("Looked up every number of the text in the data. The table of numbers says where each one stands.",
               "Jede Zahl des Textes in den Daten gesucht. Die Tabelle der Zahlen sagt, wo jede steht.")
    counted = Entry(label=say("Numbers in the text", "Zahlen im Text"), value=f"{len(numbers)}, {say('found', 'gefunden')}: {len(numbers) - len(missing)}")
    return [*steps, AuditStep(title=say("Check the numbers", "Zahlen prüfen"), text=text, inputs=[counted], notes=notes)]


def code_turns(exploration: dict[str, Any], dsn: str) -> list[dict[str, Any]]:
    """The runs of a stored calculation, each with the data its calls returned and what came out."""
    out = []
    for t in exploration["turns"]:
        kept = sandbox.reads_of(dsn, t.get("read_ids") or [])
        kept += [None] * (len(t["tool_calls"]) - len(kept))
        data = [{"capability": c["capability_id"], "args": c["args"], **(k or {"result": None, "workings": []})} for c, k in zip(t["tool_calls"], kept, strict=True)]
        out.append({**t, "data": data, "output": exploration["result"] if t is exploration["turns"][-1] else None})
    return out


def _code_steps(turns: list[dict[str, Any]], say: Words) -> Iterator[AuditStep]:
    """ARP's own calculations: the code, the data it read and what it returned."""
    for t in turns:
        for call in t.get("data") or []:
            yield read_step({"capability": call["capability"], "asked": call["args"] or {}, "used": {}, "result": call["result"], "error": None, "seconds": None,
                             "workings": call["workings"]}, say)
        yield AuditStep(
            title=say("Run the calculation", "Berechnung ausführen"), status="done" if t["status"] == "done" else "failed", code=t["code"], by="sandbox",
            text=say("A language model wrote this Python code. It ran in a sealed sandbox on the data of the steps above. The result counts only once a person accepted it.",
                     "Ein Sprachmodell hat diesen Python-Code geschrieben. Er lief in einer abgeschlossenen Umgebung mit den Daten der Schritte oben. Das Ergebnis zählt erst, wenn ein Mensch es annimmt."),
            tables=result_tables(t.get("output") if isinstance(t.get("output"), dict | list) else {"value": t.get("output")}, say) if t["status"] == "done" else [],
            notes=[*([t["error"]] if t.get("error") else []), *(t.get("warnings") or []),
                   *([f"{say('Returned', 'Ergebnis')}: {format_value('', t['output'])}"] if t.get("output") is not None and not isinstance(t["output"], dict | list) else [])])


def build(turn: dict[str, Any], log: list[dict[str, Any]], *, user_id: str, context: dict[str, Any], trust_floor: str, model: str | None = None,
          code_turns: list[dict[str, Any]] | None = None, asked_at: str | None = None, complete: bool = True, records: list[AuditStep] | None = None,
          instructions: str | None = None) -> AuditTrail:
    """`log` is `loop.Ask.log`; `code_turns` are the runs of a calculation with the data each one read; `records` are the steps
    a Research Desk answer, a plan or a change has in its own records (`audit_records`); `instructions` is the text that told the
    model how to choose, kept as its checksum."""
    asked_at = asked_at or datetime.now(UTC).isoformat(timespec="seconds")
    say = Words(language(turn["question"]) == "German")
    steps = [_question_step(turn, context, trust_floor, asked_at, say), _choice_step(turn, log, model, say),
             *(read_step(e, say) for e in log if e["kind"] == "read"), *_code_steps(code_turns or [], say), *(records or [])]
    numbers = _numbers(turn.get("narrative"), steps, turn["question"], say)
    steps += _writing_steps(turn, log, numbers, say)
    if turn.get("error"):
        steps.append(AuditStep(title=say("No answer", "Keine Antwort"), status="failed", text=str(turn["error"])))
    trail = AuditTrail(turn_id=turn["turn_id"], question=turn["question"], language="de" if say.german else "en", asked_by=user_id,
                       asked_at=asked_at, complete=complete, steps=steps, answer=turn.get("narrative"), numbers=numbers,
                       versions=_versions(model if any(s.by in ("model", "sandbox") for s in steps) else None, instructions, say) if complete else [])
    calls = [s.call for s in trail.steps]
    trail = AuditTrail.model_validate(shown_json(trail.model_dump(mode="json")))
    for step, call in zip(trail.steps, calls, strict=True):
        step.call = call  # with the ids as they are stored
    return _sealed(trail)


@cache
def _arp_version() -> str:
    """The version and, where the code is a git checkout, its commit."""
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, capture_output=True, text=True, timeout=5, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return __version__
    return f"{__version__} ({commit})"


def _versions(model: str | None, instructions: str | None, say: Words) -> list[Entry]:
    entries = [Entry(label="ARP", value=_arp_version())]
    if model:
        entries.append(Entry(label=say("Language model", "Sprachmodell"), value=model))
        if instructions:
            entries.append(Entry(label=say("Its instructions, SHA-256", "Seine Anweisungen, SHA-256"), value=hashlib.sha256(instructions.encode()).hexdigest()))
    return entries


def _sealed(trail: AuditTrail) -> AuditTrail:
    return trail.model_copy(update={"checksum": checksum(trail)})


def keep(dsn: str, turn: dict[str, Any], log: list[dict[str, Any]], **asked: Any) -> None:
    """Builds the turn's trail and stores it once; a second one for the same turn changes nothing. The answer stands when
    this fails: the trail is then built from the turn when somebody opens it."""
    try:
        _append(dsn, build(turn, log, **asked))
    except Exception:  # noqa: BLE001 - whatever went wrong, the person gets the answer
        _log.exception("The audit trail of turn %s was not stored", turn["turn_id"])


def _append(dsn: str, trail: AuditTrail) -> None:
    """Stores the trail as the next link of the chain: its number and the checksum of the one before go into its own checksum,
    so a trail that was changed or taken out later shows (`broken_links`)."""
    trails, ends = JsonDocumentRepo(dsn, NAMESPACE), JsonDocumentRepo(dsn, _ENDS)
    with Session(get_engine(dsn)) as s, s.begin():
        end = ends.update("last", lambda last: last or {"number": 0, "checksum": None}, session=s)  # locks the chain
        linked = _sealed(trail.model_copy(update={"number": end["number"] + 1, "previous": end["checksum"]}))
        kept = trails.update(trail.turn_id, lambda there: there or linked.model_dump(mode="json"), session=s)
        if kept["checksum"] == linked.checksum:
            ends.update("last", lambda _: {"number": linked.number, "checksum": linked.checksum}, session=s)


def broken_links(dsn: str) -> tuple[int, list[str]]:
    """How many trails are stored, and what is wrong with them: one changed after it was stored, or one missing."""
    trails = sorted((AuditTrail.model_validate(body) for _, body in JsonDocumentRepo(dsn, NAMESPACE).list_items()), key=lambda t: t.number or 0)
    wrong, number, last = [], 0, None
    for trail in trails:
        if trail.checksum != checksum(trail):
            wrong.append(f"{trail.turn_id} was changed after it was stored")
        if trail.number != number + 1 or trail.previous != last:
            wrong.append(f"the trail before {trail.turn_id} (number {trail.number}) is missing or was changed")
        number, last = trail.number or 0, trail.checksum
    end = JsonDocumentRepo(dsn, _ENDS).get("last")
    if end and end["checksum"] != last:
        wrong.append(f"the newest trail (number {end['number']}) is missing or was changed")
    return len(trails), wrong


def stored(dsn: str, turn_id: str) -> AuditTrail | None:
    body = JsonDocumentRepo(dsn, NAMESPACE).get(turn_id)
    return None if body is None else AuditTrail.model_validate(body)


def from_turn(turn: dict[str, Any], code_turns: list[dict[str, Any]] | None = None, records: list[AuditStep] | None = None) -> AuditTrail:
    """The trail of a turn that has none stored: from its `records`, or for a turn from before trails were stored from its
    reads, without the values behind the figures (`complete` is false). A turn that failed before it read anything lacks nothing."""
    reads = [*turn.get("earlier_reads", []), {"capability": turn["capability"], "result": turn["result"]}] if turn.get("capability") and turn.get("result") is not None else []
    steps = turn.get("steps") or []
    log = [{"kind": "read", "capability": r["capability"], "asked": (steps[i]["args"] if i < len(steps) else {}), "used": {}, "result": r["result"], "error": None,
            "seconds": steps[i].get("seconds") if i < len(steps) else None, "workings": []} for i, r in enumerate(reads)]
    return build(turn, log, user_id=turn.get("asked_by") or "", context=turn.get("context") or {}, trust_floor="accepted", code_turns=code_turns,
                 asked_at=turn.get("created_at"), complete=records is not None or (not reads and bool(turn.get("error"))), records=records)
