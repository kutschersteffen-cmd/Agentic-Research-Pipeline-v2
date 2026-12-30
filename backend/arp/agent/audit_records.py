"""The audit trail of an answer that is not one read or calculation (spec agent-audit-trail): a Research Desk answer, a plan,
a change to a record and an edit keep their own records, so their steps are read from those each time."""
from __future__ import annotations

from typing import Any

from arp.agent.audit_model import AuditStep, AuditTable, Entry
from arp.agent.audit_words import Words

_STAGES = {
    "pick_sources": ("Pick the sources", "Quellen wählen"), "split": ("Split the question", "Frage aufteilen"), "search": ("Search the reports", "Berichte durchsuchen"),
    "rank": ("Rank the passages", "Textstellen ordnen"), "write": ("Write the answer", "Antwort schreiben"), "check": ("Check the answer", "Antwort prüfen"),
}  # fmt: skip


def _entries(values: dict[str, Any], say: Words) -> list[Entry]:
    return [Entry(label=say.label(k), value=", ".join(map(str, v)) if isinstance(v, list) else str(v)) for k, v in values.items()
            if v is not None and not isinstance(v, dict) and not (isinstance(v, list) and any(isinstance(x, dict) for x in v))]


def _table(title: str, columns: list[str], rows: list[list[Any]]) -> list[AuditTable]:
    return [AuditTable(title=title, columns=columns, rows=rows, total_rows=len(rows))] if rows else []


def desk_steps(desk: dict[str, Any], say: Words) -> list[AuditStep]:
    """The stages of a Research Desk turn, every passage it read, and each sentence with its quotes and its calculation."""
    steps = [AuditStep(title=say.pair(_STAGES.get(s["name"], (s["name"],) * 2)), status="failed" if s["status"] == "failed" else "done", text="",
                       inputs=_entries(s.get("detail") or {}, say), seconds=None if s.get("ms") is None else round(s["ms"] / 1000, 1))
             for s in desk["stages"] if s["status"] not in ("skipped", "pending")]
    for step in steps:
        step.text = say("A stage of the Research Desk.", "Ein Schritt des Research Desk.")
    sources = _table(say("Passages read", "Gelesene Textstellen"),
                     [say("Source", "Quelle"), say("Company", "Unternehmen"), say("Document", "Dokument"), say("Page", "Seite"), say("Used", "Verwendet"), say("Passage", "Textstelle")],
                     [[s["n"], s.get("company_name"), s.get("filename"), s.get("page"), say("yes", "ja") if s.get("used") else say("no", "nein"), s.get("text")] for s in desk["sources"]])
    if sources:
        steps.append(AuditStep(title=say("What was read", "Was gelesen wurde"), tables=sources,
                               text=say("The passages the model was given. It answers from these alone.", "Die Textstellen, die das Modell bekam. Es antwortet nur aus diesen.")))
    answer = desk.get("answer") or {}
    rows = [[s["n"], s["text"], {"found": say("found in the source", "in der Quelle gefunden"), "calculated": say("calculated", "berechnet")}.get(s["status"], say("to check", "zu prüfen")),
             "; ".join(f"[{c['source']}] {c.get('quote') or ''}" for c in s["citations"]), _calculation(s, answer)] for s in answer.get("sentences") or []]
    if rows:
        steps.append(AuditStep(title=say("Every sentence and its proof", "Jeder Satz und sein Beleg"),
                               text=say("Each quote was looked up in its source, each calculation was done again.", "Jedes Zitat wurde in seiner Quelle gesucht, jede Rechnung noch einmal gerechnet."),
                               tables=_table(say("Sentences", "Sätze"), [say("No.", "Nr."), say("Sentence", "Satz"), say("Check", "Prüfung"), say("Quotes", "Zitate"), say("Calculation", "Rechnung")], rows)))
    return steps


def _calculation(sentence: dict[str, Any], answer: dict[str, Any]) -> str | None:
    found = sentence.get("calculation")
    if isinstance(found, str):
        found = next((c for c in answer.get("calculations") or [] if c.get("id") == found), None)
    return " ".join(str(found[k]) for k in ("label", "expression", "result", "value") if found.get(k) is not None) if isinstance(found, dict) else None


def plan_steps(plan: dict[str, Any], calls: list[dict[str, Any]], say: Words) -> list[AuditStep]:
    """The plan's steps with their inputs and what each run gave."""
    ran = {c["seq"]: c for c in calls}
    rows = [[s["seq"], s["kind"], "; ".join(f"{k}: {v}" for k, v in (s.get("params") or {}).items()), (c := ran.get(s["seq"], {})).get("status") or say("not run yet", "noch nicht gelaufen"),
             c.get("run_id") or c.get("result_ref"), None if c.get("result") is None else str(c["result"])[:2000]] for s in plan["dry_run"]]
    inputs = _entries({"brief": plan["brief"], "version": plan["version"], "status": plan["status"], "approved_by": plan["approved_by"], "approved_at": plan["approved_at"]}, say)
    return [AuditStep(title=say("The plan", "Der Plan"), inputs=inputs, status="failed" if plan["status"] == "failed" else "done", notes=[plan["error"]] if plan["error"] else [],
                      text=say("A language model drafted these steps. They run only after a person approved the plan.",
                               "Ein Sprachmodell hat diese Schritte entworfen. Sie laufen erst, wenn ein Mensch den Plan freigibt."),
                      tables=_table(say("Steps", "Schritte"), [say("No.", "Nr."), say("Step", "Schritt"), say("Inputs", "Eingaben"), say("State", "Stand"), say("Run", "Lauf"), say("Result", "Ergebnis")], rows))]


def _prepared(proposal: dict[str, Any], say: Words) -> str:
    """What happened to a suggestion or a run of calculations: it only stands on the card until a person presses the button."""
    name = proposal.get("pressed_by")
    return {
        None: say("ARP prepared this. Nothing was stored or started.", "ARP hat das vorbereitet. Es wurde nichts gespeichert oder gestartet."),
        "SAVED": (say(f"ARP prepared this. The field was added and the formula stored as a suggestion when {name} pressed the button.",
                      f"ARP hat das vorbereitet. Das Feld wurde angelegt und die Formel als Vorschlag gespeichert, als {name} den Knopf drückte.")
                  if proposal.get("kind") == "new_field" else
                  say(f"ARP prepared this. It was stored as a suggestion when {name} pressed the button.",
                      f"ARP hat das vorbereitet. Es wurde als Vorschlag gespeichert, als {name} den Knopf drückte.")),
        "STARTED": say(f"ARP prepared this. The run was started when {name} pressed the button.",
                       f"ARP hat das vorbereitet. Der Lauf wurde gestartet, als {name} den Knopf drückte."),
        "ALREADY_WAITING": say(f"ARP prepared this. A run was already waiting when {name} pressed the button.",
                               f"ARP hat das vorbereitet. Ein Lauf wartete schon, als {name} den Knopf drückte."),
    }[proposal.get("state")]


def change_steps(proposal: dict[str, Any], say: Words) -> list[AuditStep]:
    """The prepared change: what it changes, from what to what, and who decided."""
    rows = [[c.get("label"), c.get("before"), c.get("after")] for c in proposal["changes"]]
    table = _table(say("Changes", "Änderungen"), [say("Field", "Feld"), say("Before", "Vorher"), say("After", "Nachher")], rows)
    if proposal.get("kind", "approval") != "approval":
        return [AuditStep(title=proposal["title"], inputs=_entries({"subject": proposal["subject"]}, say), text=_prepared(proposal, say), tables=table)]
    state = proposal.get("state") or say("not sent for approval", "nicht zur Freigabe gesendet")
    return [AuditStep(title=proposal["title"], inputs=_entries({"subject": proposal["subject"], "state": state, "decided_by": proposal.get("decided_by"), "note": proposal.get("note")}, say),
                      text=say("ARP prepared this change. It is written only after a second person approved it.", "ARP hat diese Änderung vorbereitet. Sie wird erst geschrieben, wenn eine zweite Person sie freigibt."),
                      tables=table)]
