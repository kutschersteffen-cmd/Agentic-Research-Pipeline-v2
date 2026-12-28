"""The audit trail of an answer (spec agent-audit-trail): what ARP was asked, what it read with which inputs, how it calculated
each figure from which stored values, and where every number of the text comes from. Built once when the turn ends, in the
language of the question, and stored write-once beside the turn, because the data behind an answer changes later."""
from __future__ import annotations

import ast
import hashlib
import json
import operator
import re
import statistics
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from arp import __version__
from arp.agent import sandbox
from arp.agent.answer_export import answer_tables, company_names, format_value
from arp.agent.assignment_check import SOURCE_HEADINGS, without_marks
from arp.agent.audit_model import AuditFigure, AuditFormula, AuditNumber, AuditStep, AuditTable, AuditTrail, Entry, ReadAgain
from arp.agent.audit_places import Line, Places
from arp.agent.audit_words import LIST_ONLY, READS, SEARCHED, TRUST, Words
from arp.agent.company_answer import INPUT
from arp.agent.counted import plain as without_figures
from arp.agent.counted import split
from arp.agent.known_questions import KNOWN_REASON
from arp.agent.narrative_check import checked_numbers
from arp.agent.vote_summary import language
from arp.db.strata_dataset import shown_json
from arp.platform.semantic import working

_NOT_SHOWN = {"include_citations", "include_names", "summary_only", "trust_floor"}
_MAX_CELL = 2000
_ROUNDED = 0.5 + 1e-9  # the text of ARP shows an amount without decimals


def checksum(trail: AuditTrail) -> str:
    """Over the fields the trail was stored with: a field that a later version of ARP adds is no change of an old trail."""
    body = trail.model_dump(mode="json", exclude={"checksum"}, exclude_unset=True)
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def sealed(trail: AuditTrail) -> AuditTrail:
    return trail.model_copy(update={"checksum": checksum(trail)})


# --- the figures from the values ------------------------------------------------------------------------------


def _as_text(value: Any) -> str:
    """A value as the condition of a figure names it."""
    return "" if value is None else str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)


_PLACE = re.compile(r"\{(\d+)\}")
_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _calculated(expression: str, values: list[float | None]) -> float | None:
    """"{0} / {1} * 100" with these values."""
    def result(node: ast.expr) -> float:
        match node:
            case ast.Constant(value=int() | float() as number):
                return number
            case ast.Subscript(slice=ast.Constant(value=int() as place)):
                return float(values[place])
            case ast.BinOp(left=left, op=op, right=right):
                return _OPERATORS[type(op)](result(left), result(right))
        raise ValueError(expression)

    try:
        return result(ast.parse(_PLACE.sub(r"v[\1]", expression), mode="eval").body)
    except (ZeroDivisionError, TypeError, IndexError):  # a value is missing or was changed
        return None


def _from_rows(figure: AuditFigure, rows: list[list[Any]]) -> float | None:
    if figure.numerator is None:
        return float(len(rows))
    if figure.expression:
        return _calculated(figure.expression, [r[figure.numerator] for r in rows])
    values = [r[figure.numerator] for r in rows if r[figure.numerator] is not None]
    below = figure.divisor if figure.denominator is None else sum(r[figure.denominator] or 0 for r in rows)
    if not values or below == 0:
        return None
    return statistics.median(values) if figure.median else sum(values) / (1 if below is None else below) * figure.factor


def _from_row(kind: str, a: float | None, b: float | None) -> float | None:
    if a is None or b is None or (kind != "product" and not b):
        return None
    return a * b if kind == "product" else a / b * 100 if kind == "share" else a / b if kind == "ratio" else (a / b - 1) * 100


def work_out(trail: AuditTrail) -> AuditTrail:
    """The trail with every figure calculated again from the values it keeps, and from nothing else."""
    trail = trail.model_copy(deep=True)
    for table in (t for step in trail.steps for t in step.tables):
        whole = table.total_rows == len(table.rows)
        groups: dict[int, dict[str, list[list[Any]]]] = {}
        for column in {f.where_column for f in table.figures} - {None}:
            by_value = groups.setdefault(column, {})
            for row in table.rows:
                by_value.setdefault(_as_text(row[column]), []).append(row)
        for figure in table.figures:
            rows = table.rows if figure.where_column is None else groups[figure.where_column].get(figure.where_value or "", [])
            again = _from_rows(figure, rows) if whole else None
            figure.again = None if again is None else float(again) + 0.0  # no -0.0, which the database does not know
            figure.agrees = working.agrees(figure.shown, figure.again) if whole else None
        for formula in table.formulas:
            formula.agrees = all(working.agrees(r[formula.result], _from_row(formula.kind, r[formula.a], r[formula.b])) for r in table.rows)
    return trail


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


def _in_words(expression: str, inputs: list[str]) -> str:
    """"Net income 2025 ÷ ((Equity 2025 + Equity 2024) ÷ 2) × 100"."""
    text = expression.replace("/", "÷").replace("*", "×")
    return _PLACE.sub(lambda m: inputs[int(m[1])] if int(m[1]) < len(inputs) else "…", text)


def _table_of(working: dict[str, Any], say: Words) -> AuditTable:
    at = {c: i for i, c in enumerate(working["columns"])}
    figures = []
    for f in working["figures"]:
        below, where = f["denominator"], f["where"]
        figures.append(AuditFigure(
            label=say.figure(f["label"]), shown=f["shown"],
            numerator=None if f["numerator"] is None else at[f["numerator"]], denominator=at[below] if isinstance(below, str) else None,
            divisor=below if isinstance(below, int | float) else None, factor=f["factor"], median=f["median"], expression=f.get("expression"),
            where_column=at[where[0]] if where else None, where_value=_as_text(say.value(*where)) if where else None))
    columns = [say.label(c) for c in working["columns"]]
    for figure in figures:
        figure.how = _how(figure, columns, say)
        if figure.expression:
            figure.how = _in_words(figure.expression, [f"{r[at['input']]} {r[at['input_year']]}" for r in working["rows"]])
    rows = [[say.value(c, v) for c, v in zip(working["columns"], row, strict=True)] for row in working["rows"]]
    # a column that is empty everywhere (no group was asked for) says nothing; the last ones hold ids
    return AuditTable(title=say("Values used", "Verwendete Werte"), columns=columns, rows=rows, total_rows=working["total_rows"],
                      figures=figures, formulas=[AuditFormula(result=at[f["result"]], kind=f["kind"], a=at[f["a"]], b=at[f["b"]]) for f in working["formulas"]])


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
        if capability == "query_facts":  # only the key figures among its values were worked out
            tables = [*result_tables(result, say), *tables]
    else:
        text, tables = say.pair(SEARCHED if capability in ("search_sections", "read_annual_report") and used.get("query") else LIST_ONLY), result_tables(result, say)
    return AuditStep(title=title, text=text, inputs=inputs, tables=tables, notes=_notes(result, say), call=ReadAgain(capability=capability, args=used), **ran)


def _changes_step(entry: dict[str, Any], say: Words) -> AuditStep:
    """What ARP worked out itself from the values of the reads before."""
    return AuditStep(title=say("Work out the changes", "Veränderungen berechnen"), text=" ".join(say.method(w["method"], w["facts"]) for w in entry["workings"]),
                     tables=[_table_of(w, say) for w in entry["workings"]])


# --- the numbers of the answer --------------------------------------------------------------------------------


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


def _marked(figure: str, value: float, steps: list[AuditStep], say: Words) -> str | None:
    """The place of a number whose writer marked it with its figure, or with the input of a key figure it is."""
    for n, step in enumerate(steps, 1):
        for table in step.tables:
            if figure.startswith(INPUT) and (name := say.label("input")) in table.columns:
                at, year, amount = (table.columns.index(c) for c in (name, say.label("input_year"), say.label("input_value")))
                asked = figure.removeprefix(INPUT)
                sizes = [abs(value) * scale for scale in (1, 1e3, 1e-3, 1e-6, 1e-9)]  # "132.175" in a German text is 132,175, "30.734 Mio." counts in ones
                row = next((r for r, row in enumerate(table.rows, 1) if asked in (row[at], f"{row[at]} {row[year]}")
                            and any(abs(abs(row[amount]) - size) <= _ROUNDED for size in sizes)), None)
                if row:
                    return f"{say('Step', 'Schritt')} {n}, {say('row', 'Zeile')} {row}, {table.columns[amount]}: {table.rows[row - 1][at]}"
            if any(f.label == say.figure(figure) and f.shown is not None and abs(f.shown - value) <= 0.05 + 1e-9 for f in table.figures):
                return f"{say('Step', 'Schritt')} {n}, {say.figure(figure)}"
    return None


def _numbers_in(plain: str) -> Iterator[tuple[str, float, int]]:
    """Each number of a line with its value and where it stands."""
    end = 0
    for text, value in checked_numbers(plain):
        here = re.compile(rf"(?<![\d.,]){re.escape(text.strip(' %'))}(?!\d)").search(plain, end)  # the 0 of "2024: 0" is not the one in 2024
        start, end = here.span() if here else (end, end)
        yield text, value, start


def _numbers(answer: str | None, steps: list[AuditStep], question: str, say: Words, every_number_marked: bool = False, sourced: list[dict[str, str]] | None = None) -> list[AuditNumber]:
    """The numbers of a text with their places. Where ARP wrote the text itself, the numbers carry the figure they were written from
    (`counted`); with `every_number_marked` one without a mark has no place. A sentence of `sourced` names
    its source, and its numbers were checked against it. All others are searched by what the text around them names."""
    places = Places(steps, say)
    asked = {value for _, value in checked_numbers(question)}
    out = []
    for piece in _pieces(answer or ""):
        plain, figures = split(piece)
        line = Line(plain, places)
        spans = [(at, at + len(s["sentence"]), s["marks"]) for s in sourced or [] if (at := plain.find(s["sentence"])) >= 0]
        for text, value, start in _numbers_in(plain):
            end = start + len(text.strip())
            mark = next((figure for at, figure in figures.items() if start < at <= end + 2 and not plain[end:at].strip(" %")), None)
            if mark or every_number_marked:
                found = _marked(mark, value, steps, say) if mark else None
            elif named := next((marks for first, last, marks in spans if first <= start < last), None):
                found = f"{say('Source named beside the sentence', 'Quelle neben dem Satz')}: {named}"
            else:
                found = places.find(text, value, line, start) or (say("The question", "Die Frage") if value in asked else None)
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


_LEFT_OUT = {
    "figure": ("Left out, because the data does not bear it out", "Weggelassen, weil die Daten es nicht belegen"),
    "source": ("Left out, because it names no source", "Weggelassen, weil keine Quelle genannt ist"),
    "recommendation": ("Left out, because an analysis gives no advice to buy or sell", "Weggelassen, weil eine Analyse keine Empfehlung zum Kauf oder Verkauf gibt"),
}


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
    notes = [f"{say.pair(_LEFT_OUT.get(w.get('why'), _LEFT_OUT['figure']))}: {w['sentence']}" for w in (check or {}).get("left_out", [])]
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
             *(read_step(e, say) if e["kind"] == "read" else _changes_step(e, say) for e in log if e["kind"] in ("read", "calculated")), *_code_steps(code_turns or [], say), *(records or [])]
    own = next((e for e in log if e["kind"] == "words" and e["text"] and without_figures(e["text"]) == turn.get("narrative")), None)
    text = own["text"] if own else turn.get("narrative")
    if turn["route"] == "assignment" and text:  # the last section quotes the report
        text = without_marks(re.split(rf"^## (?:{'|'.join(SOURCE_HEADINGS)})$", text, flags=re.MULTILINE)[0])
        text = re.sub(r"\b\d{1,2}-[A-Z]\b(?:/A)?", "", text)  # the 8 of a form 8-K is no figure
    sourced = next((e.get("sentences") for e in log if e["kind"] == "write"), None)
    numbers = _numbers(text, steps, turn["question"], say, every_number_marked=own is not None and own["every_number_marked"], sourced=sourced)
    steps += _writing_steps(turn, log, numbers, say)
    if turn.get("error"):
        steps.append(AuditStep(title=say("No answer", "Keine Antwort"), status="failed", text=str(turn["error"])))
    trail = AuditTrail(turn_id=turn["turn_id"], question=turn["question"], language="de" if say.german else "en", asked_by=user_id,
                       asked_at=asked_at, complete=complete, steps=steps, answer=turn.get("narrative"), numbers=numbers,
                       versions=_versions(model if any(s.by in ("model", "sandbox") for s in steps) else None, instructions, say) if complete else [])
    calls = [s.call for s in trail.steps]
    trail = AuditTrail.model_validate(json.loads(json.dumps(shown_json(trail.model_dump(mode="json"))), parse_float=_as_stored))
    for step, call in zip(trail.steps, calls, strict=True):
        step.call = call  # with the ids as they are stored
    return sealed(work_out(trail))


def _as_stored(number: str) -> float | int:
    """A number as the database gives it back: it knows no -0.0 and writes from 1e16 on without a point."""
    value = float(number) + 0.0
    return value if abs(value) < 1e16 else int(value)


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


def from_turn(turn: dict[str, Any], code_turns: list[dict[str, Any]] | None = None, records: list[AuditStep] | None = None) -> AuditTrail:
    """The trail of a turn that has none stored: from its `records`, or for a turn from before trails were stored from its
    reads, without the values behind the figures (`complete` is false). A turn that failed before it read anything lacks nothing."""
    reads = [*turn.get("earlier_reads", []), {"capability": turn["capability"], "result": turn["result"]}] if turn.get("capability") and turn.get("result") is not None else []
    steps = turn.get("steps") or []
    log = [{"kind": "read", "capability": r["capability"], "asked": (steps[i]["args"] if i < len(steps) else {}), "used": {}, "result": r["result"], "error": None,
            "seconds": steps[i].get("seconds") if i < len(steps) else None, "workings": []} for i, r in enumerate(reads)]
    return build(turn, log, user_id=turn.get("asked_by") or "", context=turn.get("context") or {}, trust_floor="accepted", code_turns=code_turns,
                 asked_at=turn.get("created_at"), complete=records is not None or (not reads and bool(turn.get("error"))), records=records)
