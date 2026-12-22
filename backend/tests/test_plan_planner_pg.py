"""Research Orchestrator planner (spec AC-11, AC-12)."""
from __future__ import annotations

import pytest

from arp.orchestration.plan_planner import SYSTEM, PlanRejected, draft_plan, planner_context, step_schemas
from arp.orchestration.plan_store import PlanStore
from tests.plan_fixtures import planned, ref, step, universe

GOOD = planned(universe(taxonomy_id="t_grid storage"))
BAD = planned(step("x", "no_such_kind"))
BAD2 = planned(step("x", "report_render", source_ids=[ref("nope")]))


async def test_retry_once_then_store_draft(pg, fake_llm):  # AC-11
    llm = fake_llm({"PlanSteps": [BAD, GOOD]})
    store = PlanStore(pg)
    plan_id = await draft_plan("grid storage", llm, store)
    assert store.get(plan_id)["status"] == "draft"
    assert llm.calls == ["PlanSteps", "PlanSteps"]
    assert "step x: unknown kind no_such_kind" in llm.prompts[1]


async def test_rejected_twice(pg, fake_llm):  # AC-12
    with pytest.raises(PlanRejected, match="step x: unknown ref nope.run_id"):
        await draft_plan("x", fake_llm({"PlanSteps": [BAD, BAD2]}), PlanStore(pg))


def test_context_lists_only_ratified():
    from types import SimpleNamespace as NS

    tax = [NS(taxonomy_id="tax_a", theme=NS(name="Grid storage"), status="ratified"),
           NS(taxonomy_id="tax_b", theme=NS(name="Draft theme"), status="draft")]
    ctx = planner_context(tax)
    assert "- tax_a: Grid storage" in ctx and "tax_b" not in ctx


def test_prompt_lists_every_step_with_its_input_schema():  # AC-10, AC-16 (agent-panel-code-mode)
    schemas = step_schemas()
    assert schemas.count("\n- ") == 5 and len(schemas.splitlines()) == 6
    assert '"required":["universe_run_id","schema_id"]' in next(
        line for line in schemas.splitlines() if line.startswith("- extraction:"))
    assert '"steps"' in SYSTEM and '"ref"' in SYSTEM and "Python" not in SYSTEM


@pytest.fixture(autouse=True)
def _no_real_llm(monkeypatch):
    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "")


async def test_dry_run_error_is_retried(pg, fake_llm):  # review: dry-run failures get the one retry
    undefined = planned(step("e", "extraction", universe_run_id=ref("nope"), schema_id="s"))
    llm = fake_llm({"PlanSteps": [undefined, GOOD]})
    plan_id = await draft_plan("b", llm, PlanStore(pg))
    assert "step e: unknown ref nope.run_id" in llm.prompts[1]
    assert PlanStore(pg).get(plan_id)["status"] == "draft"


def test_context_lists_the_extraction_schemas():  # agent check F7
    ctx = planner_context([], [], [{"schema_id": "emissions_v1", "name": "Emissions"}])
    assert "Extraction schemas (extraction schema_id):\n- emissions_v1: Emissions\n\n" in ctx
    assert "Extraction schemas (extraction schema_id):\n- none\n\n" in planner_context([], [])


async def test_an_invented_or_draft_schema_id_is_retried_with_the_error(pg, fake_llm, monkeypatch, tmp_path):  # agent check F7
    from arp.api.routers.plans import _check_planned
    from arp.config import get_settings
    from arp.db.fields import SchemaRegistry
    from arp.orchestration.plan_planner import current_planner_context
    from tests.run_review_support import save_schema

    (tmp_path / "runs" / "_universes").mkdir(parents=True)
    (tmp_path / "runs" / "_universes" / "u.csv").write_text("company_id,name\n")
    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    get_settings.cache_clear()
    SchemaRegistry(pg).release("emissions_v1", save_schema(pg, "emissions_v1").version, "own")
    save_schema(pg, "draft_only")  # never released: a run would refuse it
    assert "Extraction schemas (extraction schema_id):\n- emissions_v1: Emissions\n\n" in current_planner_context()
    invented, known = (planned(universe(), step("e", "extraction", universe_run_id=ref("u"), schema_id=sid))
                       for sid in ("green_capex_capacity", "emissions_v1"))
    llm = fake_llm({"PlanSteps": [invented, known]})
    plan_id = await draft_plan("b", llm, PlanStore(pg), check=_check_planned)
    assert 'Unknown extraction schema "green_capex_capacity". Use one of the listed extraction schemas.' in llm.prompts[1]
    assert [s["params"]["schema_id"] for s in PlanStore(pg).get(plan_id)["dry_run"] if s["kind"] == "extraction"] == ["emissions_v1"]
    assert _check_planned([{"kind": "extraction", "params": {"schema_id": "draft_only"}}]) == [
        'Unknown extraction schema "draft_only". Use one of the listed extraction schemas.']
