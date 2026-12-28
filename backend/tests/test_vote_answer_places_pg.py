"""Every kind of vote question, in German and in English: each number of the answer stands at the figure that its sentence, row and
column name (spec agent-audit-trail, AC-16, AC-21). The votes are chosen so that many figures have the same value."""
from __future__ import annotations

import asyncio
import re

import pytest

from arp.agent import loop
from arp.agent.audit_trail import build
from arp.agent.router import TurnRouting
from arp.agent.vote_answer import REASONS
from arp.config import get_settings
from arp.core.auth import Principal
from arp.db.session import transaction
from tests.test_vote_scope_pg import _company, _item, _meeting, _reason, client  # noqa: F401  (client is a fixture)

BOTH, ONE = ["Apple", "Nucor"], ["Apple"]
IN_2026 = {"date_from": "2026-01-01", "date_to": "2026-12-31"}
FIRST, NEW = ("ORDINARY", "2025-05-08"), ("ORDINARY", "2026-05-14")
WHY = {"independence": "1.1.11.a. The board is not independent. 1.1.12. A committee member.", "overboarding": "1.1.9. Overboarded.",
       "attendance": "1.1.16. Attendance.", "gender_diversity": "1.1.11.b. Too few women.", "voting_rights": "1.1.1.g. Unequal voting rights."}
SCOPES = [{}, IN_2026, *({"category": c} for c in ("governance", "SAY-ON-PAY", "DIRECTOR ELECTIONS")), *({"reason": r} for r in REASONS), {"category": "SAY-ON-PAY", **IN_2026}]


@pytest.fixture
def votes(pg, client):  # noqa: F811
    """Two companies with two meetings each. Every reason is given once a meeting at Apple, once in all at Nucor."""
    with transaction(pg) as s:
        for name in ("Apple Inc.", "Nucor Corporation"):
            company = _company(s, name)
            for _, day in (FIRST, NEW):
                meeting = _meeting(s, name, day, source="vds", company=company)
                pay = _item(s, meeting, cats=("SAY-ON-PAY",), desc="Advisory vote on executive compensation", votes=((("against", True) if day == NEW[1] else ("for", False)),))
                _reason(s, pay, "Against - 2.1.2. No clawback." if day == NEW[1] else None)
                _item(s, meeting, cats=("DIRECTOR ELECTIONS",), desc="Elect Director Sam Silent", votes=(("against", True),))
                for i, why in enumerate(WHY.values()):
                    against = name == "Apple Inc." or day == NEW[1]
                    item = _item(s, meeting, cats=("DIRECTOR ELECTIONS",), desc=f"Elect Director Person {'ABCDE'[i]}", votes=(("against" if against else "for", against),))
                    _reason(s, item, f"Against - {why}" if against else None)


def _answered(pg, question: str, args: dict) -> tuple[str, list[tuple[str, str | None]]]:
    ask = loop.Ask(question=question, context={"workspace": "home"}, trust_floor="accepted", who=Principal(user_id="v", name="v", role="viewer", roles=[]),
                   settings=get_settings(), skill=None, llm=None, base_prompt="")
    outcome = asyncio.run(loop.run(TurnRouting(route="read", capability="query_votes", args=args, standalone_question=question, reason="test"), ask))
    assert outcome["status"] == "done", outcome
    turn = {"turn_id": "t", "question": question, "standalone_question": question, "reason": "test", "route": "read", "error": None, **outcome}
    trail = build(turn, ask.log, user_id="v", context={}, trust_floor="accepted")
    assert all(f.agrees is not False for step in trail.steps for table in step.tables for f in table.figures)
    return outcome["narrative"], [(n.number.replace(" ", ""), n.found and n.found.split(", ", 1)[1]) for n in trail.numbers]


def _named(german: bool) -> dict[str, str]:
    """The labels as the trail writes them, by what the text says."""
    if german:
        return {"against": "Gegen das Management", "votes": "Stimmen", "share": "Anteil gegen das Management, %", "meetings": "Hauptversammlungen", "why": "Davon begründet",
                "silent": "Kein Grund gespeichert", "only": "Einziger Grund"}
    return {"against": "Against management", "votes": "Votes", "share": "Share against management, %", "meetings": "Meetings", "why": "With a reason",
            "silent": "No reason stored", "only": "Only reason"}


def _capital(text: str) -> str:
    return text[0].upper() + text[1:]


def _read_by_hand(narrative: str, reason: str | None, german: bool) -> list[tuple[str, str | None]]:
    """The numbers of the text with the figures a person would look for, from the words of each line alone. A limit in one of our
    rules is no figure of the votes."""
    say, out, head = _named(german), [], None
    asked = _capital(REASONS[reason][not german]) if reason else ""
    for line in narrative.splitlines():
        if line.startswith("| ---"):
            continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("| ").split("|")]
            if head is None:
                head = cells
            elif head[0] in ("Grund", "Reason"):
                columns = [cells[0], f"{cells[0]}: {say['only']}", *(f"{company}: {cells[0]}" for company in head[3:])]
                out += zip(cells[1:], columns, strict=True)
            else:
                against, votes = re.findall(r"\d+", cells[1])
                out += [(against, f"{cells[0]}: {say['against']}"), (votes, f"{cells[0]}: {say['votes']}"), (cells[2], f"{cells[0]}: {say['why']}"), (cells[3], f"{cells[0]}: {asked}")]
            continue
        head = None
        if found := re.match(r"\*\*(\d+) (?:of|von) (\d+) (?:votes|Stimmen).*\((\d+[.,]\d ?%)\)\*\* \(\w+: (\d+)", line):
            out += zip((n.replace(" ", "") for n in found.groups()), (say["against"], say["votes"], say["share"], say["meetings"]), strict=True)
        elif found := re.match(r"\*\*(\d+) (?:of|von) (\d+) (?:votes|begründeten)", line):
            out += [(found[1], asked), (found[2], say["why"])]
            out += [(n, say["silent"]) for n in re.findall(r"(?:stored for|Für) (\d+)", line)]
        elif found := re.match(r"- \*\*(.+?)\*\*: (\d+) (?:of|von) (\d+) .*?\((.*)\)$", line):
            out += [(found[2], f"{found[1]}: {say['against']}"), (found[3], f"{found[1]}: {say['votes']}")]
            for subject, against, votes in re.findall(r"([^,]+?) (\d+) (?:of|von) (\d+)", found[4]):
                about = f"{found[1]}: {_capital(subject.strip())}"
                out += [(against, f"{about}: {say['against']}"), (votes, f"{about}: {say['votes']}")]
        elif found := re.match(r"- \*\*(.+?)\*\* \((.*?)\):", line):
            out += [(n, f"{found[1]}: {_capital(part.strip())}") for part, n in re.findall(r"([^,]+?) (\d+)", found[2])]
        elif found := re.match(r"(?:All|Gezählt sind alle) (\d+)", line):
            out += [(found[1], say["against"]), *((n, say["silent"]) for n in re.findall(r"(?:No stored reason|Ohne gespeicherten Grund): (\d+)", line))]
        elif line.startswith("- "):
            out += [(n, None) for n in re.findall(r"\d+%", line)]
    return out


@pytest.mark.parametrize("companies", [BOTH, ONE], ids=["both", "one"])
@pytest.mark.parametrize("scope", SCOPES, ids=lambda s: "-".join(map(str, s.values())) or "plain")
@pytest.mark.parametrize("question", ["Wie haben wir abgestimmt?", "How did we vote?"], ids=["de", "en"])
def test_each_number_stands_at_the_figure_its_sentence_names(pg, votes, question, scope, companies):
    german = question.startswith("Wie")
    narrative, numbers = _answered(pg, question, {"companies": companies, **scope})
    by_hand = _read_by_hand(narrative, scope.get("reason"), german)
    assert len(by_hand) >= 8, narrative
    assert numbers == by_hand, narrative


def test_a_number_that_is_no_figure_has_no_place(pg, votes, monkeypatch):
    monkeypatch.setattr("arp.agent.vote_answer.REASONS_SHOWN", 2)
    narrative, numbers = _answered(pg, "How did we vote?", {"companies": BOTH})
    assert "4 rarer reasons are not shown." in narrative and numbers[-1] == ("4", None)
