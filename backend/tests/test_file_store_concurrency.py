"""Concurrency regressions for the taxonomy version store, which previously had neither a lock nor an atomic write.

The store is reached from sync FastAPI route handlers, which run on real worker threads, so the threads below are
what those routes do under concurrent requests. The same pattern as tests/test_run_store_locking.py, which covers
RunStore/EngagementStore.

Before the fix, 8 concurrent new_version calls produced one v2 that 7 of them overwrote in turn.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

# KeyedLock's cross-process half needs fcntl, which is POSIX-only, and degrades to a documented no-op without it
# (see KeyedLock's docstring). The thread-level guarantee still holds. A deliberate platform boundary.
_NO_FLOCK = pytest.mark.skipif(sys.platform == "win32", reason="flock is POSIX-only; KeyedLock documents the no-op")


def _run_in_threads(target, count: int) -> list[BaseException]:
    """Runs `target(i)` on `count` threads, collecting any exception each
    raised -- a thread that dies would otherwise just print a traceback
    and leave the test passing."""
    errors: list[BaseException] = []

    def wrapped(i: int) -> None:
        try:
            target(i)
        except BaseException as exc:  # noqa: BLE001 - recorded and asserted on below
            errors.append(exc)

    threads = [threading.Thread(target=wrapped, args=(i,)) for i in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


def _theme() -> ThemeDefinition:
    return ThemeDefinition(name="Grid flexibility", description="Demand-side flexibility assets.")


def test_concurrent_new_version_assigns_one_version_per_edit(tmp_path, pg):
    """Each edit must get its own version file. Previously they all read
    the same current version and wrote the same v2, so the last writer's
    edit was the only one kept -- in a store whose entire premise is that
    a version, once written, is never overwritten."""
    store = TaxonomyStore(pg)
    taxonomy = store.create("Grid flexibility", _theme(), DerivationMethod.MANUAL)
    edits = 8

    errors = _run_in_threads(
        lambda i: store.new_version(taxonomy.taxonomy_id, _theme(), DerivationMethod.MANUAL, source_notes=f"edit {i}"),
        edits,
    )

    assert errors == []
    versions = store.list_versions(taxonomy.taxonomy_id)
    assert [v.version for v in versions] == list(range(1, edits + 2))
    assert store.get(taxonomy.taxonomy_id).version == edits + 1
    # Every edit's own note survived: none was overwritten by another.
    assert sorted(v.source_notes for v in versions[1:]) == sorted(f"edit {i}" for i in range(edits))


def test_writing_an_existing_version_file_is_refused(tmp_path, pg):
    """The O_EXCL guard itself: a second writer landing on a version
    number that already exists fails loudly rather than replacing it."""
    store = TaxonomyStore(pg)
    taxonomy = store.create("Grid flexibility", _theme(), DerivationMethod.MANUAL)

    with pytest.raises(FileExistsError):
        store._write_new_version(taxonomy)


def test_ratify_rewrites_its_version_in_place(tmp_path, pg):
    """Ratification is the one write that replaces a stored version, so it can't use put_if_absent -- but the stored
    record must still be the whole ratified version (list_versions silently skips a version it can't read)."""
    store = TaxonomyStore(pg)
    taxonomy = store.create("Grid flexibility", _theme(), DerivationMethod.MANUAL)

    ratified = store.ratify(taxonomy.taxonomy_id, 1, ratified_by="analyst@example.com")

    assert ratified.status.value == "ratified"
    stored = store._versions_repo.get(store._version_key(taxonomy.taxonomy_id, 1))
    assert stored["ratified_by"] == "analyst@example.com"
    assert [v.version for v in store.list_versions(taxonomy.taxonomy_id)] == [1]
    assert store.get(taxonomy.taxonomy_id, 1).status.value == "ratified"


# --- across processes, not just across threads ---------------------------


@_NO_FLOCK
def test_keyed_lock_serializes_across_processes(tmp_path):
    """The boundary a threading.RLock cannot cover, and one this app
    actually crosses: `arp ...` CLI commands write the same runs/,
    portfolios/, engagements/ and taxonomies/ directories as a live API
    process, and `uvicorn --workers N` would put several API processes on
    them. Two subprocesses take the same keyed lock and record when they
    held it; their intervals must not overlap.
    """
    import subprocess
    import sys
    import textwrap

    lock_dir = tmp_path / "locked"
    lock_dir.mkdir()
    script = textwrap.dedent(
        """
        import json, sys, time
        from pathlib import Path
        sys.path.insert(0, %r)
        from arp.storage.locks import KeyedLock

        lock_dir = Path(sys.argv[1])
        label = sys.argv[2]
        locks = KeyedLock(lock_path=lambda key: lock_dir / f"{key}.lock")
        with locks.acquire("shared"):
            entered = time.monotonic()
            time.sleep(0.4)
            left = time.monotonic()
        (lock_dir / f"{label}.json").write_text(json.dumps({"entered": entered, "left": left}))
        """
    ) % str(Path(__file__).resolve().parents[1])
    script_path = tmp_path / "hold_lock.py"
    script_path.write_text(script)

    procs = [
        subprocess.Popen([sys.executable, str(script_path), str(lock_dir), label])
        for label in ("first", "second")
    ]
    for proc in procs:
        assert proc.wait(timeout=60) == 0

    spans = sorted(
        (json.loads((lock_dir / f"{label}.json").read_text()) for label in ("first", "second")),
        key=lambda s: s["entered"],
    )
    # The second process cannot have entered before the first one left.
    assert spans[0]["left"] <= spans[1]["entered"], f"overlapping hold windows: {spans}"


@_NO_FLOCK
def test_a_nested_acquire_of_the_same_key_does_not_release_early(tmp_path):
    """RLock reentrancy has to extend to the file lock, or an inner
    `with` block exiting would drop the flock while the outer one still
    believes it holds it."""
    from arp.storage.locks import KeyedLock

    locks = KeyedLock(lock_path=lambda key: tmp_path / f"{key}.lock")

    with locks.acquire("k"):
        with locks.acquire("k"):
            assert "k" in locks._files
        assert "k" in locks._files, "inner exit released the cross-process lock"
    assert "k" not in locks._files


def test_run_store_and_engagement_store_lock_files_stay_out_of_listings(tmp_path, pg):
    """The lock files live beside the data they guard, so they must not
    show up as runs or taxonomy versions."""
    from arp.db.runs import RunStore
    from arp.schemas.common import JobStatus, RunManifest

    run_store = RunStore(pg, tmp_path / "runs")
    run_store.save_manifest(RunManifest(run_id="run_1", run_type="extraction", status=JobStatus.COMPLETED))
    with run_store.lock("run_1"):
        pass

    taxonomy_store = TaxonomyStore(pg)
    taxonomy = taxonomy_store.create("T", _theme(), DerivationMethod.MANUAL)

    assert [m.run_id for m in run_store.list_runs()] == ["run_1"]
    assert [v.version for v in taxonomy_store.list_versions(taxonomy.taxonomy_id)] == [1]
    assert taxonomy_store.list_all()[0].taxonomy_id == taxonomy.taxonomy_id
