from __future__ import annotations

import asyncio
from pathlib import Path

import typer

from arp.orchestration import plan_spec
from arp.orchestration.plan_planner import PlanRejected, draft_plan, replan_plan
from arp.orchestration.plan_store import PlanStore

plan_app = typer.Typer(help="Research Orchestrator: draft, check, approve and run plans (JSON steps).")


@plan_app.command("check")
def check(path: Path) -> None:
    """Check a plan file (JSON steps)."""
    try:
        plan_spec.dry_run(path.read_text())
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(1) from exc
    typer.echo("ok")


@plan_app.command("dry-run")
def dry_run_cmd(target: str) -> None:
    """List the steps a plan file or a stored plan (its id) will take, without starting any run."""
    path = Path(target)
    if not path.exists():
        _print_steps(_plan_or_exit(_store(), target)["dry_run"])
        return
    try:
        calls = plan_spec.dry_run(path.read_text())
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(1) from exc
    _print_steps(calls)


def _store() -> PlanStore:
    from arp.config import get_settings
    from arp.db.session import require_dsn

    return PlanStore(require_dsn(get_settings()))


def _llm():
    from arp.config import get_settings
    from arp.llm.factory import build_llm_client

    return build_llm_client(get_settings())


def _context() -> str:
    from arp.config import get_settings
    from arp.orchestration.plan_planner import planner_context
    from arp.storage.taxonomy_store import TaxonomyStore
    from arp.universe import saved_universes

    settings = get_settings()
    return planner_context(
        TaxonomyStore(settings.taxonomies_dir, dsn=settings.postgres_dsn).list_all(),
        saved_universes(settings.runs_dir),
    )


def _check_sources(steps: list[dict]) -> list[str]:
    from arp.config import get_settings
    from arp.universe import universe_source_errors

    return universe_source_errors(get_settings().runs_dir, steps)


def _print_steps(calls: list[dict]) -> None:
    for c in calls:
        dep = f"  (depends on {c['depends_on']})" if c["depends_on"] else ""
        typer.echo(f"{c['seq']} {c['kind']} {c['params']}{dep}")


@plan_app.command("draft")
def draft(brief: str) -> None:
    """Have the planner write a plan for a research brief; stores it as a draft."""
    store = _store()
    try:
        plan_id = asyncio.run(draft_plan(brief, _llm(), store, _context(), check=_check_sources))
    except PlanRejected as exc:
        typer.echo(str(exc))
        raise typer.Exit(1) from exc
    typer.echo(plan_id)
    _print_steps(store.get(plan_id)["dry_run"])


def _plan_or_exit(store: PlanStore, plan_id: str) -> dict:
    from arp.orchestration.plan_store import PlanNotFound

    try:
        return store.get(plan_id)
    except PlanNotFound as exc:
        typer.echo(f"Unknown plan: {plan_id}")
        raise typer.Exit(1) from exc


def _current_or_exit(store: PlanStore, plan_id: str) -> dict:
    """The plan; exits 1 with the retired-format text when its script is not plan JSON (checked before any status)."""
    plan = _plan_or_exit(store, plan_id)
    if not plan_spec.is_plan(plan["script"]):
        typer.echo(plan_spec.RETIRED)
        raise typer.Exit(1)
    return plan


@plan_app.command("show")
def show(plan_id: str) -> None:
    """Show a plan's status, steps, dry run and the calls its run made."""
    store = _store()
    plan = _plan_or_exit(store, plan_id)
    typer.echo(f"{plan['id']}  {plan['status']}" + (f"  approved by {plan['approved_by']}" if plan["approved_by"] else ""))
    typer.echo(plan["script"])
    _print_steps(plan["dry_run"])
    for c in store.calls(plan_id):
        typer.echo(f"call {c['seq']} {c['kind']} {c['status']} {c['run_id'] or c['result_ref'] or ''}".rstrip())


@plan_app.command("approve")
def approve(plan_id: str, user: str = typer.Option(..., "--user", help="Who approves the plan.")) -> None:
    store = _store()
    if _current_or_exit(store, plan_id)["status"] != "draft":
        typer.echo("only a draft plan can be approved")
        raise typer.Exit(1)
    store.approve(plan_id, user)
    typer.echo("approved")


def _runtime():
    from arp.config import get_settings
    from arp.orchestration.plan_worker import build_runtime

    return build_runtime(get_settings())


@plan_app.command("run")
def run(plan_id: str) -> None:
    """Run an approved plan in the foreground until it ends: queues its job like the API does and runs it here (a worker
    that claims it first runs it instead, and so does one that continues the plan after a review gate). A review gate
    is waited for. Refused when the plan already has a job."""
    import time

    from arp.config import get_settings
    from arp.job_runtime.jobs import RunBusy, run_until_done
    from arp.orchestration.plan_executor import PlanNotRunnable, claim_plan
    from arp.orchestration.plan_worker import active_plan_jobs, enqueue_plan

    store = _store()
    _current_or_exit(store, plan_id)
    _, reviewed = _runtime()
    try:
        claim_plan(store, plan_id)
    except PlanNotRunnable as exc:
        typer.echo(str(exc))
        raise typer.Exit(1) from exc
    while True:
        try:
            job_ids = [enqueue_plan(store, plan_id)]
        except RunBusy:
            job_ids = active_plan_jobs(store, plan_id)  # the leader's scan queued it first: wait for that job
        asyncio.run(run_until_done(get_settings(), job_ids))
        while (status := store.get(plan_id)["status"]) == "awaiting_review":
            waiting = [c for c in store.calls(plan_id) if c["status"] == "awaiting_review"]
            if not waiting or reviewed(waiting[0]):
                break
            time.sleep(5)
        if status not in {"running", "awaiting_review"}:
            break
    typer.echo(status)
    if status == "failed":
        typer.echo(store.get(plan_id)["error"] or "")
        raise typer.Exit(1)


@plan_app.command("worker")
def worker(once: bool = typer.Option(False, "--once", help="Scan once and exit.")) -> None:
    """Queue a job for plans that were started (`POST /api/plans/{id}/run`) or whose review gate was passed, until
    stopped; `arp worker run` runs the jobs. Scans every ARP_PLAN_WORKER_SECONDS (5 when it is 0) and prints the id
    of each plan it queued."""
    import time

    from arp.config import get_settings
    from arp.orchestration.plan_worker import scan

    store = _store()
    _, reviewed = _runtime()
    while True:
        for plan_id in scan(store, reviewed):
            typer.echo(plan_id)
        if once:
            return
        time.sleep(get_settings().plan_worker_seconds or 5)


@plan_app.command("replan")
def replan(plan_id: str, user: str | None = typer.Option(None, "--user", help="Who asks for the re-plan.")) -> None:
    """Have the planner write the remaining work of a failed plan; finished steps are kept. Stores it as a draft."""
    from arp.orchestration.plan_store import PlanNotReplannable

    store = _store()
    _current_or_exit(store, plan_id)
    try:
        asyncio.run(replan_plan(plan_id, _llm(), store, _context(), user, check=_check_sources))
    except (PlanRejected, PlanNotReplannable) as exc:
        typer.echo(str(exc))
        raise typer.Exit(1) from exc
    plan = store.get(plan_id)
    typer.echo(f"version {plan['version']}")
    _print_steps(plan["dry_run"])


@plan_app.command("resume")
def resume(plan_id: str) -> None:
    """Run a failed plan again; steps that already finished are not repeated."""
    run(plan_id)


@plan_app.command("cancel")
def cancel(plan_id: str) -> None:
    """The step in progress finishes; no later step starts."""
    from arp.orchestration.plan_executor import PlanNotRunnable, cancel_plan

    store = _store()
    _plan_or_exit(store, plan_id)
    try:
        cancel_plan(plan_id, store)
    except PlanNotRunnable as exc:
        typer.echo(str(exc))
        raise typer.Exit(1) from exc
    typer.echo("cancelled")


DEMO_BRIEF = "Demo: EU grid storage green capex as a report"


def _demo_script() -> str:
    return plan_spec.dump([
        {"id": "u", "kind": "universe_build",
         "args": {"taxonomy_id": "tax_demo_grid_storage", "source": "data/demo/universe.csv"}},
        {"id": "e", "kind": "extraction",
         "args": {"universe_run_id": {"ref": "u.run_id"}, "schema_id": "green_capex",
                  "companies": {"companies_of": "u", "exposure": ["pure_play", "significant"]}}},
        {"id": "r", "kind": "report_render", "args": {"source_ids": [{"ref": "e.run_id"}]}},
    ])


DEMO_REPLANNED_BRIEF = "Demo (re-planned): EU grid storage green capex as a report"
DEMO_OLD_SCRIPT = plan_spec.dump([
    {"id": "u", "kind": "universe_build",
     "args": {"taxonomy_id": "tax_demo_grid_storage_v0", "source": "data/demo/universe.csv"}},
    {"id": "e", "kind": "extraction", "args": {"universe_run_id": {"ref": "u.run_id"}, "schema_id": "green_capex"}},
    {"id": "r", "kind": "report_render", "args": {"source_ids": [{"ref": "e.run_id"}]}},
])
DEMO_OLD_ERROR = "step 1 universe_build failed: taxonomy tax_demo_grid_storage_v0 is not ratified"


@plan_app.command("seed-demo")
def seed_demo(replanned: bool = typer.Option(False, "--replanned",
                                             help="Store the plan already re-planned once (version 2).")) -> None:
    """Store a demo plan (no LLM call) to show the Plans page. With --replanned the plan is at version 2,
    its failed first script under previous versions."""
    store = _store()
    script = _demo_script()
    if replanned:
        old = {"version": 1, "script": DEMO_OLD_SCRIPT, "error": DEMO_OLD_ERROR, "replanned_at": "2026-10-31T09:00:00+00:00",
               "replanned_by": "plans-demo"}
        plan_id = store.create(DEMO_REPLANNED_BRIEF, script, previous_scripts=[old])
    else:
        plan_id = store.create(DEMO_BRIEF, script)
    typer.echo(plan_id)
    _print_steps(store.get(plan_id)["dry_run"])


@plan_app.command("golden")
def golden(
    cases: Path = typer.Option(..., "--cases", help="JSONL: {id, brief, expected_kinds}."),
    min_pass: int = typer.Option(..., "--min-pass", help="Fail unless at least this many cases pass."),
) -> None:
    """Run the planner on known briefs; a case passes when its plan is accepted and its dry run takes the
    expected step kinds in that order (other steps allowed in between)."""
    from arp.orchestration.plan_golden import load_cases, run_case

    async def _all() -> list[tuple[str, bool, str]]:
        llm = _llm()
        return [(c["id"], *(await run_case(c, llm))) for c in load_cases(cases)]

    results = asyncio.run(_all())
    for case_id, ok, detail in results:
        typer.echo(f"{'pass' if ok else 'FAIL'}  {case_id}: {detail}")
    passed = sum(ok for _, ok, _ in results)
    typer.echo(f"{passed}/{len(results)} passed (need {min_pass})")
    if passed < min_pass:
        raise typer.Exit(1)
