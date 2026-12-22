"""Parity with the pre-index join and a separately runnable benchmark.

Run from backend with python -m tests.test_theme_exposure_index.
"""
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from tracemalloc import get_traced_memory, start, stop
from types import SimpleNamespace

from arp.research.company_exposure import _sort_key, company_row, load_run_exposure, tier_thresholds

SETTINGS = SimpleNamespace(theme_tier_pure_play=0.9, theme_tier_majority=0.5, theme_tier_partial=0.1)


def _result(company, activity="a", share=0.4):
    match = dict(activity_id=activity, activity_name="Solar", verdict="include", exposure_estimate="significant",
                 revenue_exposure={"revenue": {"value_pct": share, "source": "reported"}})
    return {"_key": company, "company_matches": [match]}


def _fixture(directory, n):
    companies = [SimpleNamespace(company_id=str(i), name=f"C{i}") for i in range(n)]
    results = [_result(c.company_id) for c in companies]
    return SimpleNamespace(
        load_manifest=lambda _: SimpleNamespace(run_type="theme"), run_dir=lambda _: directory,
        read_results=lambda _: results, read_decisions=lambda _: [], load_companies=lambda _: companies, get_input=lambda *_: None,
    )


def _reference(store):
    thresholds = tier_thresholds(SETTINGS)
    rows = []
    results = store.read_results("R")
    for c in store.load_companies("R"):
        matches = [m for r in results if r.get("_key") == c.company_id for m in r.get("company_matches") or []]
        rows.append(company_row(c.company_id, c.name, matches, {}, thresholds))
    return thresholds, sorted(rows, key=_sort_key)


def _indexed(store):
    return load_run_exposure(SETTINGS, store, "R")


def test_interleaved_results_and_refresh(tmp_path):
    store = _fixture(tmp_path, 3)
    results = store.read_results("R")
    results[:] = [_result("0"), _result("1"), _result("0", "b"), _result("unknown")]
    actual = _indexed(store)
    assert actual == _reference(store)
    rows = {row["company_id"]: row for row in actual[1]}
    assert list(rows) == ["0", "1", "2"]
    assert [activity["activity_id"] for activity in rows["0"]["activities"]] == ["a", "b"]
    assert rows["2"]["activities"] == []
    results[:] = [_result("0", share=0.5)]
    actual = _indexed(store)
    assert actual == _reference(store)
    assert actual[1][0]["share"] == 0.5


def test_one_scan(tmp_path):
    store = _fixture(tmp_path, 4000)
    results = store.read_results("R")
    seen = []

    class Counted:
        def __iter__(self):
            for row in results:
                seen.append(row["_key"])
                yield row

    store.read_results = lambda _: Counted()
    assert len(_indexed(store)[1]) == 4000
    assert len(seen) == 4000


def _benchmark(store):
    assert _reference(store) == _indexed(store)
    times = {_reference: [], _indexed: []}
    for i in range(5):
        for run in (reversed(times) if i % 2 else times):
            t = perf_counter()
            run(store)
            times[run].append(round(1000 * (perf_counter() - t), 3))
    for run, samples in times.items():
        start()
        run(store)
        peak = get_traced_memory()[1]
        stop()
        print(run.__name__, "ms", samples, "peak bytes", peak)
    return median(times[_reference]) / median(times[_indexed])


if __name__ == "__main__":
    from pathlib import Path

    with TemporaryDirectory() as directory:
        for size in (250, 1000, 2000, 4000):
            ratio = _benchmark(_fixture(Path(directory), size))
            print(size, "speedup", round(ratio, 2))
            if size == 4000:
                assert ratio >= 3
