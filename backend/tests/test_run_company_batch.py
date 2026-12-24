import asyncio
from dataclasses import dataclass

from arp.db.runs import RunStore
from arp.job_runtime import batch_runner
from arp.job_runtime.batch_runner import run_company_batch
from arp.job_runtime.job_manager import JobManager
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import CompanyRef, JobStatus


@dataclass
class _Result:
    company_id: str
    flagged: bool
    usage: LLMUsage


def _companies(*ids: str) -> list[CompanyRef]:
    return [CompanyRef(company_id=i, name=i.title()) for i in ids]


async def _run(run_store: RunStore, run_id: str, companies: list[CompanyRef], worker) -> None:
    await run_company_batch(
        run_id,
        companies,
        run_store=run_store,
        worker=worker,
        result_to_json=lambda r: {"company_id": r.company_id},
        review_items=lambda c, r: [(c.company_id, {"company_id": c.company_id})] if r.flagged else [],
        cost_usd=lambda r: 0.5,
        concurrency=2,
    )


async def test_progress_review_queue_and_failures_are_recorded(tmp_path, pg):
    run_store = RunStore(pg, tmp_path)
    companies = _companies("ok", "flagged", "broken")
    run_id = JobManager(run_store).create_run("test", {}, len(companies)).run_id

    async def worker(c: CompanyRef) -> _Result:
        if c.company_id == "broken":
            raise RuntimeError("boom")
        return _Result(c.company_id, c.company_id == "flagged", LLMUsage(input_tokens=10, output_tokens=3))

    await _run(run_store, run_id, companies, worker)

    results = run_store.read_results(run_id)
    assert sorted(r["company_id"] for r in results) == ["flagged", "ok"]
    assert [r["item_key"] for r in run_store.read_review_queue(run_id)] == ["flagged"]
    assert [e["key"] for e in run_store.read_errors(run_id)] == ["broken"]

    m = run_store.load_manifest(run_id)
    assert (m.completed_count, m.failed_count, m.review_count) == (2, 1, 1)
    assert (m.input_tokens, m.output_tokens, m.estimated_cost_usd) == (20, 6, 1.0)
    assert m.status == JobStatus.PARTIALLY_COMPLETED


async def test_cancel_requested_stops_new_items_and_marks_run_cancelled(tmp_path, pg):
    run_store = RunStore(pg, tmp_path)
    companies = _companies("a", "b", "c")
    job_manager = JobManager(run_store)
    run_id = job_manager.create_run("test", {}, len(companies)).run_id
    job_manager.request_cancel(run_id)

    async def worker(c: CompanyRef) -> _Result:
        raise AssertionError("no item should start after cancel")

    await _run(run_store, run_id, companies, worker)

    assert run_store.load_manifest(run_id).status == JobStatus.CANCELLED


async def test_cost_limit_stops_new_items_and_says_why(tmp_path, pg):
    # an Argus settings profile's cost limit (argus-target-state AC-62): checked before each new item, running ones finish
    run_store = RunStore(pg, tmp_path)
    companies = _companies("a", "b", "c", "d", "e", "f")
    run_id = JobManager(run_store).create_run("test", {"cost_limit_usd": 1.0}, len(companies)).run_id
    started: list[str] = []

    async def worker(c: CompanyRef) -> _Result:
        started.append(c.company_id)
        await asyncio.sleep(0.2)  # a company's cost counts once it is stored, which is after the next one may start
        return _Result(c.company_id, False, LLMUsage())

    await run_company_batch(
        run_id, companies, run_store=run_store, worker=worker, result_to_json=lambda r: {"company_id": r.company_id},
        cost_usd=lambda r: 0.5, concurrency=1,
    )

    m = run_store.load_manifest(run_id)
    assert len(started) < len(companies) and m.completed_count == len(started)  # the ones started finished; the rest never began
    assert (m.status, m.params["stop_reason"], m.estimated_cost_usd) == (JobStatus.CANCELLED, "Cost limit reached", 0.5 * len(started))
    assert m.estimated_cost_usd >= 1.0


async def test_no_cost_limit_runs_every_item(tmp_path, pg):
    run_store = RunStore(pg, tmp_path)
    companies = _companies("a", "b")
    run_id = JobManager(run_store).create_run("test", {}, len(companies)).run_id

    async def worker(c: CompanyRef) -> _Result:
        return _Result(c.company_id, False, LLMUsage())

    await _run(run_store, run_id, companies, worker)

    m = run_store.load_manifest(run_id)
    assert (m.status, "stop_reason" in m.params) == (JobStatus.COMPLETED, False)


async def test_a_stop_ends_a_company_that_is_being_read(tmp_path, pg, monkeypatch):
    # no further model call for it, no result and no error row; the finished company keeps its result
    monkeypatch.setattr(batch_runner, "STOP_POLL_S", 0.05)
    run_store = RunStore(pg, tmp_path)
    companies = _companies("done", "long")
    job_manager = JobManager(run_store)
    run_id = job_manager.create_run("test", {}, len(companies)).run_id
    calls: list[int] = []

    async def worker(c: CompanyRef) -> _Result:
        if c.company_id == "long":
            for n in range(200):
                if n == 5:
                    await asyncio.to_thread(job_manager.request_cancel, run_id)
                calls.append(n)
                await asyncio.sleep(0.05)
        return _Result(c.company_id, False, LLMUsage())

    await _run(run_store, run_id, companies, worker)

    made = len(calls)
    await asyncio.sleep(0.2)
    assert made < 200 and len(calls) == made  # it was ended, not left running
    assert [r["company_id"] for r in run_store.read_results(run_id)] == ["done"] and run_store.read_errors(run_id) == []
    m = run_store.load_manifest(run_id)
    assert (m.status, m.completed_count, m.failed_count) == (JobStatus.CANCELLED, 1, 0)


async def test_the_cost_limit_lets_the_company_that_is_being_read_finish(tmp_path, pg, monkeypatch):
    monkeypatch.setattr(batch_runner, "STOP_POLL_S", 0.05)
    run_store = RunStore(pg, tmp_path)
    companies = _companies("a", "b")
    job_manager = JobManager(run_store)
    run_id = job_manager.create_run("test", {}, len(companies)).run_id

    async def worker(c: CompanyRef) -> _Result:
        await asyncio.to_thread(job_manager.stop_for_cost, run_id)
        await asyncio.sleep(0.3)
        return _Result(c.company_id, False, LLMUsage())

    await _run(run_store, run_id, companies, worker)

    assert {r["company_id"] for r in run_store.read_results(run_id)} >= {"a"}
    job_manager.mark_running(run_id)  # a resume starts without the last attempt's reason, so a stop then works at once
    assert "stop_reason" not in run_store.load_manifest(run_id).params


async def test_a_database_that_is_away_for_a_moment_ends_no_company(tmp_path, pg, monkeypatch):
    monkeypatch.setattr(batch_runner, "STOP_POLL_S", 0.05)
    run_store = RunStore(pg, tmp_path)
    companies = _companies("a", "b")
    run_id = JobManager(run_store).create_run("test", {}, len(companies)).run_id
    load, away = run_store.load_manifest, []

    async def worker(c: CompanyRef) -> _Result:
        def refuse(_run_id: str):
            away.append(c.company_id)
            raise OSError("connection refused")

        monkeypatch.setattr(run_store, "load_manifest", refuse)
        await asyncio.sleep(0.3)
        monkeypatch.setattr(run_store, "load_manifest", load)
        return _Result(c.company_id, False, LLMUsage())

    await _run(run_store, run_id, companies, worker)

    assert away and len(run_store.read_results(run_id)) == 2 and run_store.read_errors(run_id) == []
