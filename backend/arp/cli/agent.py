from __future__ import annotations

import asyncio
from pathlib import Path

import typer

from arp.config import get_settings

agent_app = typer.Typer(help="The Agent screen: board and exploration golden sets.")


@agent_app.command("board-golden")
def board_golden(
    cases: Path = typer.Option(..., help="One {id, prompt, expected_kind, expected_live?} JSON object per line."),
    min_pass: int = typer.Option(..., "--min-pass", help="Exit 1 when fewer cases pass."),
) -> None:
    """Draw each case once with the real model over Done plan D; a case passes on the first draft."""
    from arp.agent_board import golden
    from arp.llm.factory import build_llm_client

    llm = build_llm_client(get_settings())
    rows = golden.load_cases(cases)

    async def run() -> list[str | None]:
        return list(await asyncio.gather(*(golden.run_case(llm, c) for c in rows)))

    results = asyncio.run(run())
    for case, why in zip(rows, results, strict=True):
        typer.echo(f"{case['id']}: {'pass' if why is None else 'fail: ' + why}")
    passed = sum(why is None for why in results)
    typer.echo(f"board golden: {passed}/{len(rows)} passed (min {min_pass})")
    if passed < min_pass:
        raise typer.Exit(code=1)


@agent_app.command("golden")
def explore_golden(
    cases: Path = typer.Option(..., help="One {id, question, expected_capabilities: [str], skill?} JSON object per line."),
    min_pass: int = typer.Option(..., "--min-pass", help="Exit 1 when fewer cases pass."),
) -> None:
    """Explore each case once with the real model in the real sandbox; a case passes when its code runs to done and
    calls each expected capability. Starts sandbox/ itself when ARP_SANDBOX_URL does not answer."""
    import arp.api.main  # noqa: F401  (registers the OpenAPI schema the am_sdk comes from)
    from arp.agent import golden
    from arp.llm.factory import build_llm_client

    settings = get_settings()
    llm = build_llm_client(settings)
    rows = golden.load_cases(cases)
    with golden.tool_route() as origin, golden.sandbox_service(settings, origin):
        async def run() -> list[str | None]:
            return [await golden.run_case(settings, llm, c) for c in rows]  # one at a time: one Pyodide run each

        results = asyncio.run(run())
    for case, why in zip(rows, results, strict=True):
        typer.echo(f"{case['id']}: {'pass' if why is None else 'fail: ' + why}")
    passed = sum(why is None for why in results)
    typer.echo(f"explore golden: {passed}/{len(rows)} passed (min {min_pass})")
    if passed < min_pass:
        raise typer.Exit(code=1)


def app_poster(settings):
    """`(post, close)`: posts a case to the agent router in this process, as a caller of its own and with the LLM disk
    cache off; the model calls and reads of each post are counted (`arp.agent.ask_golden.metered`)."""
    import time
    import uuid

    import httpx
    from fastapi import FastAPI

    from arp.agent import ask_golden as golden
    from arp.agent.golden import PRINCIPAL
    from arp.api.auth import current_user
    from arp.api.deps import settings_dep
    from arp.api.routers import agent

    live = settings.model_copy(update={"llm_cache_enabled": False})
    # A caller of its own per run: a Research Desk turn a run leaves running counts against the next run's limit of three
    caller = PRINCIPAL.model_copy(update={"user_id": f"golden-{uuid.uuid4().hex[:8]}"})
    app = FastAPI()
    app.include_router(agent.router)
    app.dependency_overrides[settings_dep] = lambda: live
    app.dependency_overrides[current_user] = lambda: caller
    meter = golden.Meter()
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://golden", timeout=300)

    async def post(case: dict) -> golden.Observed:
        body = {"question": case["question"], "context": case.get("context") or {"workspace": "home"}}
        body |= {k: case[k] for k in ("skill", "trust_floor") if k in case}
        meter.reset()
        started = time.monotonic()
        with golden.metered(meter):
            response = await client.post("/api/agent/turns", json=body)
        seconds = time.monotonic() - started
        if response.status_code != 200:
            raise RuntimeError(f"POST /api/agent/turns answered {response.status_code}: {response.text[:200]}")
        return golden.Observed(response.json(), meter.calls, meter.cost, seconds, list(meter.reads))

    return post, client.aclose


@agent_app.command("ask-golden")
def ask_golden(
    cases: Path = typer.Option(..., help="One {id, type, question, context, expected, must?} JSON object per line."),
    min_pass: int = typer.Option(..., "--min-pass", help="Exit 1 when fewer cases pass, or a `must` case fails."),
    budgets: bool = typer.Option(False, "--budgets", help="Also exit 1 when a case or a type is over its model-call, time or cost budget."),
) -> None:
    """Post each case to `POST /api/agent/turns` (in this process, LLM disk cache off) and score the stored turn. No worker
    runs, so code, documents, plan and edit cases are scored on the router's decision and the first response."""
    import arp.api.main  # noqa: F401  (registers the capability catalog)
    from arp.agent import ask_golden as golden

    post, close = app_poster(get_settings())

    async def run():
        try:
            return await golden.run_cases(golden.load_cases(cases), post)
        finally:
            await close()

    results = asyncio.run(run())
    lines, ok = golden.summary(results, "ask", min_pass, golden.budget_breaks(results) if budgets else None)
    typer.echo("\n".join(lines))
    if not ok:
        raise typer.Exit(code=1)


@agent_app.command("calculation-words")
def calculation_words(
    cases: Path = typer.Option(..., help="One {id, kind, question(s), expected?} JSON object per line (tests/golden/calculation_words.jsonl)."),
    min_pass: int = typer.Option(..., "--min-pass", help="Exit 1 when fewer cases pass, or when a missing input or a number nobody gave got a card."),
    answers: Path | None = typer.Option(None, help="No model: a JSON file {case id: {TurnRouting: [..], CalculationWords: [..]}} with the answer of each call, in order."),
    prompts_out: Path | None = typer.Option(None, help="With --answers: where the calls that have no answer yet are written (system prompt and prompt of each). Exit 2."),
) -> None:
    """Post each description to `POST /api/agent/turns` over a fixture project and score the card. Not part of CI. The model is the configured one,
    or with --answers the answers of a person or of Claude, written from the system prompt and prompt of each call alone."""
    import json

    import arp.api.main  # noqa: F401  (registers the capability catalog)
    from arp.cli.calculation_words_golden import load_cases, run
    from arp.llm.factory import build_llm_client

    settings = get_settings()
    rows = load_cases(cases)
    given = json.loads(answers.read_text(encoding="utf-8")) if answers else {}
    report = run(rows, given, settings, None if answers else build_llm_client(settings))
    for case in rows:
        if case["id"] in report.results:
            why = report.results[case["id"]]
            typer.echo(f"{case['id']}: {'pass' if why is None else 'fail: ' + why}")
    if report.waiting:
        if prompts_out:
            prompts_out.write_text(json.dumps(report.waiting, ensure_ascii=False, indent=1), encoding="utf-8")
        typer.echo(f"{len(report.waiting)} calls wait for an answer" + (f", written to {prompts_out}" if prompts_out else ""))
        raise typer.Exit(code=2)
    typer.echo(f"calculation words: {report.passed}/{len(rows)} passed (min {min_pass})")
    if report.broke:
        typer.echo(f"a card was made where none may be: {', '.join(report.broke)}")
    if report.passed < min_pass or report.broke:
        raise typer.Exit(code=1)


@agent_app.command("audit-check")
def audit_check() -> None:
    """Check that no stored audit trail was changed or taken out: every checksum and the chain of numbers. Exit 1 when one was."""
    from arp.agent.audit_chain import broken_links
    from arp.db.session import require_dsn

    count, wrong = broken_links(require_dsn(get_settings()))
    typer.echo("\n".join([f"{count} audit trails checked, {len(wrong)} faults", *wrong]))
    if wrong:
        raise typer.Exit(code=1)
