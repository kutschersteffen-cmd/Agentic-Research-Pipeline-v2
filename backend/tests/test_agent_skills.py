"""Skills (spec agent-skills): the loader's checks, `GET /api/agent/skills` and what a skill changes in a turn."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from arp.agent.skills import load_skills, skills
from arp.platform.agent import catalog as cat

GOOD = "---\nname: abc\ndescription: d\nroutes: read\ncapabilities: query_facts\n---\nDo it.\n"


def write(tmp_path: Path, text: str, folder: str = "abc") -> Path:
    (tmp_path / folder).mkdir()
    (tmp_path / folder / "SKILL.md").write_text(text)
    return tmp_path


def problem(tmp_path: Path, text: str, folder: str = "abc") -> str:
    with pytest.raises(ValueError, match=r"^skill ") as err:
        load_skills(write(tmp_path, text, folder))
    return str(err.value).split(": ", 1)[1]


def test_a_good_file_loads(tmp_path):
    [skill] = load_skills(write(tmp_path, GOOD))
    assert (skill.id, skill.routes, skill.capabilities, skill.instructions) == ("abc", ["read"], ["query_facts"], "Do it.")


@pytest.mark.parametrize("text, expected", [
    ("name: abc\n", "no front matter"),
    ("---\nname: abc\n", "no front matter"),
    (GOOD.replace("description: d", "description"), "bad line 3"),
    (GOOD.replace("routes: read\n", ""), "missing field routes"),
    (GOOD.replace("description: d", "description: "), "missing field description"),
    (GOOD.replace("name: abc", "name: xyz"), "name xyz does not match folder abc"),  # AC-16
    (GOOD.replace("routes: read", "routes: read, bogus"), "unknown route bogus"),  # AC-17
    (GOOD.replace("query_facts", "no_such_cap"), "unknown capability no_such_cap"),  # AC-15
    (GOOD.replace("Do it.\n", "  \n"), "body is empty"),
    (GOOD.replace("Do it.", "x" * 4001), "body is 4001 chars, max 4000"),  # AC-19
    (GOOD.replace("description: d", "description: " + "x" * 201), "description is 201 chars, max 200"),  # AC-19a
    (GOOD.replace("capabilities: query_facts", "capabilities: query_facts\ntriggers: " + ", ".join(f"t{i}" for i in range(11))),
     "triggers has 11 entries, max 10"),
])
def test_each_problem_has_its_message(tmp_path, text, expected):
    assert problem(tmp_path, text) == expected


def test_code_route_and_triggers_load(tmp_path):
    text = GOOD.replace("routes: read", "routes: read, code").replace(
        "capabilities: query_facts", "capabilities: query_facts\ntriggers: PCAF, financed emissions")
    [skill] = load_skills(write(tmp_path, text))
    assert skill.routes == ["read", "code"]
    assert skill.triggers == ("PCAF", "financed emissions")


def test_match_skill_prefers_more_hits_then_longer_trigger():
    from arp.agent.skills import Skill, match_skill

    a = Skill("a", "d", ["read", "code"], ["query_facts"], "i", ("emissions",))
    b = Skill("b", "d", ["read", "code"], ["query_facts"], "i", ("financed emissions", "PCAF"))
    assert match_skill("unrelated question", [a, b]) is None
    assert match_skill("Show PCAF financed emissions", [a, b]) == b
    assert match_skill("Show financed emissions", [a, b]) == b
    assert match_skill("Show emissions only", [a, b]) == a


def test_a_bad_folder_name_is_named(tmp_path):
    assert problem(tmp_path, GOOD.replace("abc", "Abc"), "Abc") == "bad id Abc"


def test_the_message_names_the_file(tmp_path):
    with pytest.raises(ValueError) as err:
        load_skills(write(tmp_path, "x"))
    assert str(err.value).startswith(f"skill {tmp_path / 'abc' / 'SKILL.md'}: ")


def test_only_read_and_plan_steps_are_allowed(tmp_path, monkeypatch):  # AC-18
    facts = next(c for c in cat.catalog() if c.id == "query_facts")
    monkeypatch.setitem(cat._CATALOG, "p_x", replace(facts, id="p_x", effect="propose", lane="plan", handler=None))
    load_skills(write(tmp_path, GOOD.replace("query_facts", "universe_build")))
    other = tmp_path / "other"
    other.mkdir()
    assert problem(other, GOOD.replace("query_facts", "p_x")) == "capability p_x is not a read or plan step"


def test_the_shipped_skills_load():  # AC-20
    shipped = skills()
    assert [s.id for s in shipped] == [
        "capital-market-evidence",
        "cash-flow-effects",
        "company-valuation",
        "disclosure-pipeline",
        "engagement-dossier",
        "ic-committee-pack-storyline",
        "monthly-alert-triage",
        "pcaf-climate-attribution",
        "stewardship-case-study-draft",
        "theme-deep-dive",
        "transition-walk-vs-talk-audit",
        "value-chain-shock-modeling",
        "voice-portfolio-stewardship",
        "xbrl-extraction-reconciliation",
    ]
    assert all(1 <= len(s.instructions) <= 4000 for s in shipped)


@pytest.mark.asyncio
async def test_sandbox_execute_intersects_allowed_capabilities(monkeypatch):
    from arp.agent import sandbox
    from arp.config import Settings
    from arp.core.auth import Principal
    from arp.platform.semantic import openapi_sdk

    minted: list[list[str]] = []
    monkeypatch.setattr(sandbox, "mint_token", lambda ids, *_a, **_kw: minted.append(ids) or "tok")
    monkeypatch.setattr(sandbox, "release", lambda _tok: None)
    monkeypatch.setattr(openapi_sdk, "artifacts", lambda: {"am_sdk": ""})

    class FakeResp:
        def raise_for_status(self): pass
        def json(self): return {"status": "done", "result": {"ok": 1}, "error": None}

    class FakeClient:
        def __init__(self, **_kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *_a): pass
        async def post(self, *_a, **_kw): return FakeResp()

    monkeypatch.setattr(sandbox.httpx, "AsyncClient", FakeClient)
    principal = Principal(user_id="u1", name="u1", role="analyst")
    out = await sandbox.execute("RESULT = 1", principal, Settings(sandbox_url="http://sandbox.test"),
                                allowed_capabilities=["query_facts", "universe_build", "not_a_cap"])
    assert out["status"] == "done"
    assert minted == [["query_facts"]]


@pytest.mark.asyncio
async def test_agent_code_route_forwards_narrative_and_stewardship_skill_matches_big_tech(monkeypatch):
    from arp.agent import turn_run
    from arp.agent.skills import match_skill
    from arp.config import Settings
    from arp.core.auth import Principal

    matched = match_skill("What is our stance on Big Tech governance and proxy voting?")
    assert matched is not None and matched.id == "voice-portfolio-stewardship"
    assert "code" in matched.routes

    async def fake_quant_explore(*_a, **_kw):
        return {
            "id": "exp-1",
            "status": "done",
            "result": [{"issuer": "Alphabet", "vote": "FOR"}],
            "narrative": "## Bottom Line\nAM cast 18 AGAINST votes.",
            "narrative_unverified": [],
        }

    monkeypatch.setattr(turn_run.loop, "explore", fake_quant_explore)
    out = await turn_run.run_code(
        "Big Tech governance", store=object(), settings=Settings(), principal=Principal(user_id="u1", name="u1", role="analyst"),
        max_turns=3, skill=matched,
    )
    assert out["status"] == "done"
    assert out["narrative"] == "## Bottom Line\nAM cast 18 AGAINST votes."
    assert out["narrative_unverified"] == []



def test_triggers_match_whole_words_only():  # B2-C03
    from arp.agent.skills import Skill, match_skill

    voice = Skill("voice", "d", ["read"], [], "i", ("VOICE", "proxy voting"))
    assert match_skill("Show the invoice factoring exposure", [voice]) is None
    assert match_skill("Show the VOICE ledger", [voice]) == voice
    assert match_skill("How did proxy voting go?", [voice]) == voice
    assert match_skill("Is voice-based proxy voting-related?", [voice]) == voice
