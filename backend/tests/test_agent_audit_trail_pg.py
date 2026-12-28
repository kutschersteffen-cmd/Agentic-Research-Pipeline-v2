"""The audit trail of an answer (spec agent-audit-trail): the steps with their values, the files, the same reads again, and the
chain that shows a changed record."""
from __future__ import annotations

import io
import json

import pytest
from openpyxl import load_workbook
from typer.testing import CliRunner

from arp.agent import audit_files
from arp.agent.audit_trail import AuditTrail, _numbers, broken_links, build, checksum, from_turn
from arp.agent.audit_words import Words
from arp.agent.router import TurnStore
from arp.api.auth import current_user
from arp.api.main import app
from arp.cli import app as cli
from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import VoteDecisionModel
from arp.db.session import transaction
from arp.platform.semantic import working
from tests.test_vote_scope_pg import _company, _item, _meeting, _reason, client  # noqa: F401  (client is a fixture)

QUESTION = "Wie haben wir bei Apple zur Unabhängigkeit der Boards abgestimmt?"


@pytest.fixture
def votes(pg) -> list[str]:
    """Five votes at one meeting: four against management, three of them with a reason, two for a lack of independence."""
    with transaction(pg) as s:
        meeting = _meeting(s, "Apple Inc.", "2025-02-25", source="vds", company=_company(s, "Apple Inc."))
        items = []
        for name, vote, reason in (("Art Levinson", "against", "Against - 1.1.9. Overboarded.\n\n1.1.12. A non-independent member on the Audit Committee."),
                                   ("Alex Gorsky", "against", "Against - 1.1.11.a. The board is not sufficiently independent."), ("Ron Sugar", "against", "Against - 1.1.9. Overboarded."),
                                   ("Sue Wagner", "against", None), ("Tim Cook", "for", None)):
            items.append(_item(s, meeting, cats=("DIRECTOR ELECTIONS",), desc=f"Elect Director {name}", votes=((vote, vote == "against"),)))
            _reason(s, items[-1], reason)
    return items


def _ask(client, question=QUESTION) -> str:  # noqa: F811
    res = client.post("/api/agent/turns", json={"question": question, "context": {"workspace": "home"}})
    assert res.status_code == 200, res.text
    return res.json()["turn_id"]


def _audit(client, turn_id) -> dict:  # noqa: F811
    res = client.get(f"/api/agent/turns/{turn_id}/audit")
    assert res.status_code == 200, res.text
    return res.json()


def test_the_trail_tells_every_step_with_its_values(client, votes):  # noqa: F811
    view = _audit(client, _ask(client))
    trail = view["trail"]
    assert view["unchanged"] is True and trail["language"] == "de" and trail["asked_by"] == "v" and trail["number"] == 1
    assert [(s["title"], s["by"]) for s in trail["steps"]] == [
        ("Die Frage", "person"), ("Abfrage wählen", "rule"), ("Abstimmungen gelesen", "database"), ("Antwort schreiben", "rule"), ("Zahlen prüfen", "rule")]
    counted, reasons = trail["steps"][2]["tables"]
    assert {f["label"]: f["shown"] for f in counted["figures"][:5]} == {
        "Stimmen": 5, "Gegen das Management": 4, "Davon begründet": 3, "Mangelnde Unabhängigkeit": 2, "Kein Grund gespeichert": 1}
    assert {f["label"]: f["shown"] for f in reasons["figures"]} == {
        "Gegen das Management": 4, "Kein Grund gespeichert": 1, "Grund nennt keine unserer Regeln": 0,
        "Zu viele Mandate": 2, "Zu viele Mandate: Einziger Grund": 1, "Apple Inc.: Zu viele Mandate": 2,
        "Board nicht unabhängig genug": 1, "Board nicht unabhängig genug: Einziger Grund": 1, "Apple Inc.: Board nicht unabhängig genug": 1,
        "Ausschuss nicht unabhängig genug": 1, "Ausschuss nicht unabhängig genug: Einziger Grund": 0, "Apple Inc.: Ausschuss nicht unabhängig genug": 1}
    assert all(f["agrees"] for t in (counted, reasons) for f in t["figures"])
    assert len(counted["rows"]) == 5 and len(reasons["rows"]) == 5  # Art Levinson has two reasons, Tim Cook none
    assert trail["numbers"] and all(n["found"] for n in trail["numbers"])


def test_every_file_of_the_trail_opens(client, votes):  # noqa: F811
    turn = _ask(client)
    start = {"xlsx": b"PK", "docx": b"PK", "md": b"# Audit Trail: Wie", "txt": b"Audit Trail: Wie", "json": b"{"}
    for fmt, magic in start.items():
        res = client.get(f"/api/agent/turns/{turn}/audit/{fmt}")
        assert res.status_code == 200 and res.content.startswith(magic), fmt
        assert res.headers["content-disposition"] == f'attachment; filename="arp-audit-trail.{fmt}"'
    kept = AuditTrail.model_validate_json(client.get(f"/api/agent/turns/{turn}/audit/json").content)
    assert kept.checksum == checksum(kept)
    assert client.get(f"/api/agent/turns/{turn}/audit/csv").status_code == 422


def test_the_same_reads_again_say_what_changed(client, pg, votes):  # noqa: F811
    turn = _ask(client)
    again = client.post(f"/api/agent/turns/{turn}/audit/repeat").json()["steps"]
    assert [(s["step"], s["same"], s["changed"]) for s in again] == [(3, True, [])]
    with transaction(pg) as s:
        s.get(VoteDecisionModel, f"vote_{votes[3]}_0").rationale = "Against - 1.1.11.a. The board is not sufficiently independent."
    before = _audit(client, turn)
    [step] = client.post(f"/api/agent/turns/{turn}/audit/repeat").json()["steps"]
    assert step["same"] is False and {"label": "Mangelnde Unabhängigkeit", "then": 2, "now": 3} in step["changed"]
    assert _audit(client, turn) == before


def test_only_the_person_who_asked_sees_the_trail(client, votes):  # noqa: F811
    turn = _ask(client)
    app.dependency_overrides[current_user] = lambda: Principal(user_id="other", name="o", role="viewer", roles=[])
    for res in (client.get(f"/api/agent/turns/{turn}/audit"), client.get(f"/api/agent/turns/{turn}/audit/xlsx"), client.post(f"/api/agent/turns/{turn}/audit/repeat")):
        assert res.status_code == 404


def test_a_running_answer_has_no_trail_yet(client, pg, votes, monkeypatch):  # noqa: F811
    turn = _ask(client)
    real = TurnStore.get
    monkeypatch.setattr(TurnStore, "get", lambda self, *a: real(self, *a) | {"status": "running"})
    monkeypatch.setattr("arp.api.routers.agent_audit._settled", lambda t: t)
    assert client.get(f"/api/agent/turns/{turn}/audit").status_code == 409


def test_a_changed_or_missing_record_shows(client, pg, votes):  # noqa: F811
    turns = [_ask(client) for _ in range(3)]
    assert broken_links(pg) == (3, [])
    assert [_audit(client, t)["trail"]["number"] for t in turns] == [1, 2, 3]
    trails = JsonDocumentRepo(pg, "agent_audit")
    trails.update(turns[1], lambda t: t | {"asked_by": "somebody"})
    assert _audit(client, turns[1])["unchanged"] is False
    count, wrong = broken_links(pg)
    assert count == 3 and wrong == [f"{turns[1]} was changed after it was stored"]
    result = CliRunner().invoke(cli, ["agent", "audit-check"])
    assert result.exit_code == 1 and "3 audit trails checked, 1 faults" in result.output
    trails.delete(turns[1])
    assert broken_links(pg) == (2, [f"the trail before {turns[2]} (number 3) is missing or was changed"])


def test_the_answer_stands_when_its_trail_cannot_be_stored(client, votes, monkeypatch):  # noqa: F811
    def broken(*_a):
        raise RuntimeError("no space left")

    monkeypatch.setattr("arp.agent.audit_trail._append", broken)
    view = _audit(client, _ask(client))
    assert view["unchanged"] is None and view["trail"]["complete"] is False and view["trail"]["number"] is None


# --- without a database ----------------------------------------------------------------------------------------


def _trail(figures, columns=("group", "votes"), rows=(("A*", 2), ("B", 3), ("A*", None)), formulas=(), narrative="**5** votes") -> AuditTrail:
    worked = working.as_document(working.Working("count_votes", list(columns), [list(r) for r in rows], figures, list(formulas)))
    turn = {"turn_id": "t", "question": "How many votes?", "standalone_question": "How many votes?", "reason": "r", "route": "read", "narrative": narrative}
    log = [{"kind": "asked", "at": "2026-12-28T10:00:00+00:00"},
           {"kind": "read", "capability": "query_votes", "asked": {}, "used": {}, "result": {}, "error": None, "seconds": 0.1, "workings": [worked]}]
    return build(turn, log, user_id="v", context={"workspace": "home"}, trust_floor="accepted", model="m", instructions="choose", asked_at="2026-12-28T10:00:00+00:00")


def test_excel_calculates_each_figure_from_the_values_sheet():
    trail = _trail([working.Figure("votes", 5, "votes"), working.Figure("A*: votes", 2, "votes", where=("group", "A*")), working.Figure("rows", 3),
                    working.Figure("A*: median", 2, "votes", where=("group", "A*"), median=True)])
    book = load_workbook(io.BytesIO(audit_files.MAKE["xlsx"][0](trail)))
    formulas = [str(getattr(c.value, "text", c.value)) for sheet in book for row in sheet.iter_rows() for c in row if str(getattr(c.value, "text", c.value)).startswith("=")]
    assert any(f.startswith("=SUM(") for f in formulas) and any(f.startswith("=ROWS(") for f in formulas) and any(f.startswith("=MEDIAN(IF(") for f in formulas)
    assert any(f.startswith("=SUMIFS(") and '"=A~*"' in f for f in formulas)  # a star in a name is not a wildcard


def test_a_figure_that_the_values_do_not_give_is_marked():
    [table] = _trail([working.Figure("votes", 6, "votes")]).steps[2].tables
    assert (table.figures[0].again, table.figures[0].agrees) == (5, False)


def test_the_versions_name_the_model_and_its_instructions_only_where_it_worked():
    trail = _trail([working.Figure("votes", 5, "votes")])
    assert [v.label for v in trail.versions] == ["ARP", "Language model", "Its instructions, SHA-256"]
    assert trail.steps[1].by == "model" and trail.asked_at == "2026-12-28T10:00:00+00:00"


def test_a_number_goes_to_the_place_its_row_and_column_name():
    steps = _trail([working.Figure("X Corp: votes", 7), working.Figure("Y Corp: votes", 7)]).steps
    text = "| Company | Votes |\n| --- | --- |\n| Y Corp | 7 |\n\nAnd 99 more"
    assert [(n.number, n.sentence, n.found) for n in _numbers(text, steps, "", Words(False))] == [
        ("7", "Y Corp, Votes: 7", "Step 3, Y Corp: Votes"), ("99", "And 99 more", None)]


def test_the_checksum_covers_every_field():
    body = json.loads(_trail([working.Figure("votes", 5, "votes")]).model_dump_json())
    body["steps"][2]["tables"][0]["rows"][0][1] = 3
    changed = AuditTrail.model_validate(body)
    assert checksum(changed) != changed.checksum


def test_paper_leaves_rows_out_but_never_a_figure_that_does_not_agree():
    figures = [working.Figure(f"C{i}: votes", 5, "votes") for i in range(100)] + [working.Figure("odd: votes", 6, "votes")]
    text = audit_files.MAKE["md"][0](_trail(figures, narrative="## By year\n\n| Year | Votes |\n| --- | --- |\n| 2025 | 5 |")).decode()
    assert "_81 of 101 rows. The Excel file has all._" in text and "| odd: Votes | 6 | 5 |" in text
    assert "| 2025 | 5 |" in text and "## By year" not in text


def test_a_turn_that_failed_before_it_read_anything_lacks_nothing():
    turn = {"turn_id": "t", "question": "Company analysis of Nucor", "standalone_question": "Company analysis of Nucor", "route": "assignment", "capability": None, "result": None, "reason": "", "error": "no model"}
    assert from_turn(turn).complete is True
    assert from_turn(turn | {"error": None}).complete is False
