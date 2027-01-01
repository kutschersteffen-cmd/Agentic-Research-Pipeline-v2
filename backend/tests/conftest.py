from __future__ import annotations

import importlib
import json
import os
import sys
from datetime import UTC, datetime

import pytest

from arp.api.auth import Principal
from arp.domains.transition.barrier.fetching import fetch_sources as _REAL_FETCH_SOURCES  # before any test patches it
from arp.runtime.container import wire

# The app defaults to local sign-in, which refuses to start without a users file and a sandbox secret; most tests use the
# loopback dev sign-in. A test that needs another mode sets it itself, and an explicit ARP_AUTH_MODE wins.
os.environ.setdefault("ARP_AUTH_MODE", "dev")

wire()  # the capability catalog is empty until wire() ran

PRINCIPAL = Principal(user_id="u_test", name="Test", role="approver", roles=["holdings_reader"])  # as the dev sign-in: REST holdings routes need the grant


def pytest_configure(config):
    """Under pytest-xdist each worker runs on its own database (`arp_test_gw0`, ...): the `pg` fixture empties the
    tables before every test, so workers sharing one database would empty each other's rows. Runs before collection,
    so a module that reads ARP_TEST_POSTGRES_DSN at import sees the worker's database."""
    worker, base = os.environ.get("PYTEST_XDIST_WORKER"), os.environ.get("ARP_TEST_POSTGRES_DSN")
    if not (worker and base):
        return
    from sqlalchemy import create_engine, pool, text
    from sqlalchemy.engine import make_url

    url = make_url(base)
    name = f"{url.database}_{worker}"
    admin = create_engine(url, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}).scalar():
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    os.environ["ARP_TEST_POSTGRES_DSN"] = url.set(database=name).render_as_string(hide_password=False)


_SHARD_WEIGHTS = os.path.join(os.path.dirname(__file__), "shard_weights.json")


def shard_parts(nodeids, n, weights):
    """Splits the node ids into n parts of about equal run time: whole modules, heaviest first, each to the part with
    the least seconds so far. weights maps a module path to its seconds; a module it lacks counts the average seconds
    per test of the known modules times its test count. Deterministic, so every shard computes the same split."""
    modules = {}
    for i in nodeids:
        modules.setdefault(i.split("::", 1)[0], []).append(i)
    known = [(weights[m], len(ids)) for m, ids in modules.items() if m in weights]
    per_test = sum(w for w, _ in known) / max(1, sum(c for _, c in known)) or 1.0
    cost = {m: weights.get(m, per_test * len(ids)) for m, ids in modules.items()}
    parts, load = [[] for _ in range(n)], [0.0] * n
    for m in sorted(modules, key=lambda m: (-cost[m], m)):
        k = load.index(min(load))
        parts[k] += modules[m]
        load[k] += cost[m]
    return parts


def pytest_collection_modifyitems(config, items):
    """CI runs the suite as ARP_TEST_SHARD=K/N jobs: part K gets whole test modules, balanced by the seconds in
    tests/shard_weights.json (see shard_parts). Writes part.txt, collected.txt and, as tests finish, ran.txt and
    seconds.txt (module, seconds) to ARP_TEST_IDS_DIR for .github/scripts/backend_shards.py."""
    shard = os.environ.get("ARP_TEST_SHARD")
    if not shard:
        return
    k, n = (int(x) for x in shard.split("/"))
    out = os.environ["ARP_TEST_IDS_DIR"]
    with open(os.path.join(out, "part.txt"), "w") as f:
        f.write(shard + "\n")
    with open(os.path.join(out, "collected.txt"), "w") as f:
        f.writelines(item.nodeid + "\n" for item in items)
    weights = {}
    if os.path.exists(_SHARD_WEIGHTS):
        with open(_SHARD_WEIGHTS) as f:
            weights = json.load(f)
    keep = set(shard_parts([item.nodeid for item in items], n, weights)[k - 1])
    config.hook.pytest_deselected(items=[item for item in items if item.nodeid not in keep])
    items[:] = [item for item in items if item.nodeid in keep]


def pytest_runtest_logfinish(nodeid, location):
    """Each test this shard ran, skipped ones included, goes to ran.txt. Under xdist the controller process writes it
    (it sees every worker's reports once); a worker would add each test a second time."""
    if (out := os.environ.get("ARP_TEST_IDS_DIR")) and not os.environ.get("PYTEST_XDIST_WORKER"):
        with open(os.path.join(out, "ran.txt"), "a") as f:
            f.write(nodeid + "\n")


def pytest_runtest_logreport(report):
    """Setup, call and teardown seconds per module go to seconds.txt, for refreshing tests/shard_weights.json (written
    by the xdist controller only, like ran.txt)."""
    if (out := os.environ.get("ARP_TEST_IDS_DIR")) and not os.environ.get("PYTEST_XDIST_WORKER"):
        with open(os.path.join(out, "seconds.txt"), "a") as f:
            f.write(f"{report.nodeid.split('::', 1)[0]}\t{report.duration:.3f}\n")


_loaded_on = datetime.now(UTC).date()  # the day the test files were loaded


@pytest.fixture(autouse=True)
def _todays_constants():
    """A run that crosses midnight UTC: a test file that keeps the day in a module constant `TODAY` is loaded again, or its
    tests would call yesterday today. A reload keeps the module's namespace, so the tests already collected see the new day."""
    global _loaded_on
    today = datetime.now(UTC).date()
    if today == _loaded_on:
        return
    stale = [m for name, m in list(sys.modules.items()) if name.startswith("tests.") and vars(m).get("TODAY") == _loaded_on]
    _loaded_on = today
    for module in [*stale, *stale]:  # twice, because one file may import the constant from another that comes later
        importlib.reload(module)


@pytest.fixture(autouse=True)
def _fresh_cached_stores():
    """get_run_store and get_document_content_store each cache a store on the DSN of the first test that asked for it; a
    module that drops its own database (tests/test_stewardship_voting_api.py) would leave the next test of the worker
    pointing at it."""
    yield
    from arp.retrieval import registry_factory
    from arp.storage import factories

    for get_store in (factories.get_run_store, registry_factory.get_document_content_store):
        if clear := getattr(get_store, "cache_clear", None):  # a test may have replaced it with a plain function
            clear()


@pytest.fixture(autouse=True)
def _no_waiting_for_sec(monkeypatch):
    """SecClient spaces its requests and waits before it tries again; a test with a fake SEC need not."""

    async def no_wait(seconds: float) -> None:
        pass

    monkeypatch.setattr("arp.platform.sec_client.sleep", no_wait)
    monkeypatch.setattr("arp.platform.sec_client._stand_in", None)  # wire() sets it when a test has a stand-ins folder


@pytest.fixture(autouse=True)
def _nothing_kept_from_another_test(monkeypatch):
    """Kept values and answers go when their tables change, not when a test replaces a function they were made with. The
    warm-up thread of a started app would read tables that the next test empties."""
    from arp.db import table_versions

    monkeypatch.setenv("ARP_WARM_UP", "false")
    table_versions.forget()
    if answers := sys.modules.get("arp.api.kept_answers"):
        answers.forget()


@pytest.fixture(autouse=True)
def _no_gemini_key_from_the_environment(monkeypatch):
    """With ARP_GEMINI_API_KEY set, build_llm_client returns the Gemini-fallback wrapper (spec llm-gemini-fallback),
    so a developer's or cloud session's key would change what every factory test sees. A test that needs the key
    passes gemini_api_key=... to Settings or sets the variable itself."""
    monkeypatch.delenv("ARP_GEMINI_API_KEY", raising=False)


@pytest.fixture(autouse=True)
def _disable_hybrid_retrieval_by_default(monkeypatch):
    """Settings.hybrid_retrieval_enabled defaults to True in production
    (see arp/config.py), but that path downloads a ~220MB embedding model
    from HuggingFace on first use -- exactly the kind of network
    dependency this suite is designed to never need (see README: "pytest
    -q # unit tests, no API key/network required"). Any test that
    specifically wants to exercise hybrid retrieval should construct its
    own Settings(hybrid_retrieval_enabled=True, ...) (an explicit
    constructor kwarg overrides this env var) and mock embed_texts, rather
    than relying on the real network call.
    """
    monkeypatch.setenv("ARP_HYBRID_RETRIEVAL_ENABLED", "false")


@pytest.fixture(autouse=True)
def _disable_rerank_by_default(monkeypatch):
    """Settings.rerank_enabled is opt-in, and the cross-encoder
    downloads a model on first use -- same no-network rule as hybrid
    retrieval above. Tests of reranking patch `arp.retrieval.rerank._score`."""
    monkeypatch.setenv("ARP_RERANK_ENABLED", "false")


@pytest.fixture(autouse=True)
def _offline_evidence_models(monkeypatch):
    """The document index counts tokens with the MiniLM tokenizer and the evidence service embeds with MiniLM; both
    would download from Hugging Face. A test of the real models patches them back itself."""
    from arp.retrieval import embeddings
    from arp.retrieval import sections as document_sections
    from tests.evidence_stubs import BagOfWordsEmbedder, WordTokenizer

    monkeypatch.setattr(document_sections, "_tokenizer", lambda: WordTokenizer())
    monkeypatch.setattr(embeddings, "_get_model", lambda: BagOfWordsEmbedder())


@pytest.fixture(autouse=True)
def _fresh_evidence_caches():
    """The evidence service keeps token data and query vectors per process; many tests replace the embedder with their
    own vectors, so an entry of one test must never reach the next."""
    from arp.retrieval import evidence

    evidence.clear_caches()


@pytest.fixture(autouse=True)
def _no_remote_compute(monkeypatch):
    """A developer's backend/.env may name the Cloud Run compute services
    (arp/compute/); tests never send work there. Tests of the cloud path
    patch arp.compute.client.get_settings."""
    monkeypatch.setenv("ARP_COMPUTE_PARSE_URL", "")
    monkeypatch.setenv("ARP_COMPUTE_MODELS_URL", "")


@pytest.fixture(autouse=True)
def _review_quality_dir_in_tmp(monkeypatch, tmp_path):
    """A confirmed correction appends to settings.review_quality_dir; never the repo's data/ in tests."""
    monkeypatch.setenv("ARP_REVIEW_QUALITY_DIR", str(tmp_path / "review_quality"))


@pytest.fixture(autouse=True)
def _identity_lookups_offline(monkeypatch):
    """execute_identity_run turns on the GLEIF/Wikidata/site lookups; a test that passes no transport
    gets one that refuses every request, so the lookups degrade to the no-hit path instead of the network."""
    import httpx

    from arp.discovery import identity_pipeline

    real = identity_pipeline.resolve_company_identity

    def refuse(request):
        raise httpx.ConnectError("network disabled in tests", request=request)

    async def offline(company, *, transport=None, **kwargs):
        return await real(company, transport=transport or httpx.MockTransport(refuse), **kwargs)

    monkeypatch.setattr(identity_pipeline, "resolve_company_identity", offline)


@pytest.fixture
def offline_dns(monkeypatch):
    """The SSRF hook resolves every host it guards. With this, `localhost` and `127.0.0.1` resolve as usual and
    every other host to a public address, so a mock-transport fetch through the hook runs offline."""
    import socket

    real = socket.getaddrinfo

    def resolve(host, *args, **kwargs):
        if host in ("localhost", "127.0.0.1"):
            return real(host, *args, **kwargs)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]

    monkeypatch.setattr("arp.net_safety.socket.getaddrinfo", resolve)


@pytest.fixture(autouse=True)
def _barrier_sources_offline(monkeypatch):
    """A derivation with the refresh flag on fetches its registered sources. Unless a test serves them with
    `transition_barrier_helpers.fetch_stub`, the fetch sends no request and returns no note; a fetch with the
    flag off fails the run (AC-115). The flag is read where the derivation reads it: the API override, else
    `get_settings()`."""
    from arp.domains.transition.barrier import fetching

    async def offline(sources, today):
        from arp.api.deps import settings_dep
        from arp.api.main import app
        from arp.config import get_settings

        override = app.dependency_overrides.get(settings_dep)
        settings = override() if override else get_settings()
        assert settings.transition_barrier_refresh_enabled, "a source was fetched with the refresh flag off"
        return []

    offline.real = _REAL_FETCH_SOURCES  # what fetch_stub puts back
    monkeypatch.setattr(fetching, "fetch_sources", offline)


@pytest.fixture(scope="session")
def _pg_schema():
    dsn = os.environ.get("ARP_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.fail("ARP_TEST_POSTGRES_DSN is required: docker compose up -d postgres", pytrace=False)
    from arp.db.migrations import upgrade_head

    upgrade_head(dsn)
    return dsn


@pytest.fixture
def reads_passages(monkeypatch):
    """The app as it read before the checked reading became the default: the best passages, each answer checked by a second model, and (for a
    test that turns the checked reading on itself) the groups of the schema together and open answers asked again. For tests of those paths."""
    from arp.config import get_settings

    for key, value in {"EVIDENCE_READING": "passages", "CHECKED_READ_TOGETHER": "groups", "CHECKED_ASK_AGAIN": "true"}.items():
        monkeypatch.setenv(f"ARP_{key}", value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def pg(_pg_schema, monkeypatch, tmp_path):
    """Empty tables for each test; yields the DSN, which is also the settings DSN (ARP_POSTGRES_DSN).
    Set through monkeypatch so a test's own setenv/delenv of it unwinds in the right order."""
    from arp.config import get_settings
    from tests.postgres_helpers import reset_postgres_tables

    reset_postgres_tables(_pg_schema)
    monkeypatch.setenv("ARP_POSTGRES_DSN", _pg_schema)
    monkeypatch.setenv("ARP_BLOB_STORE_DIR", str(tmp_path / "blobs"))  # provider payloads, never the repo's data/
    get_settings.cache_clear()
    yield _pg_schema
    from arp.job_runtime.jobs import join_in_process_jobs

    join_in_process_jobs()  # a job thread of this test must not query the tables the next test truncates
    get_settings.cache_clear()


@pytest.fixture
def run_store(pg, tmp_path):
    from arp.db.runs import RunStore

    return RunStore(pg, tmp_path / "runs")


class FakeLLMClient:
    """Deterministic stand-in for LLMClient in tests: returns pre-scripted
    responses keyed by the requested output_model's class name, in order.
    No network, no API key needed.
    """

    def __init__(self, script: dict[str, list]) -> None:
        self._script = {k: list(v) for k, v in script.items()}
        self.calls: list[str] = []
        self.prompts: list[str] = []
        self.systems: list[str] = []
        self.images: list[list[bytes] | None] = []

    async def complete_structured(self, *, system, prompt, output_model, max_validation_retries=2, temperature=0.0, max_tokens=8192, images=None):
        from arp.platform.llm.base import LLMUsage

        name = output_model.__name__
        self.calls.append(name)
        self.prompts.append(prompt)
        self.systems.append(system)
        self.images.append(images)
        queue = self._script.get(name)
        if not queue:
            raise AssertionError(f"FakeLLMClient has no scripted response left for {name}")
        return queue.pop(0), LLMUsage(input_tokens=10, output_tokens=10, provider="fake")


@pytest.fixture
def fake_llm():
    return FakeLLMClient


class FakeSearchClient:
    """Deterministic stand-in for WebSearchClient: returns pre-scripted
    results per query substring match, in order added. No network."""

    def __init__(self, results_by_query_substring: dict[str, list]) -> None:
        self._results = results_by_query_substring
        self.queries: list[str] = []

    async def search(self, query: str, max_results: int = 5):
        self.queries.append(query)
        for substring, results in self._results.items():
            if substring in query:
                return results[:max_results]
        return []


@pytest.fixture
def fake_search():
    return FakeSearchClient


@pytest.fixture(autouse=True)
def _signed_in_approver():
    """Every router now sits behind arp.api.auth.authorize; existing API tests
    exercise endpoint behaviour, not sign-in, so they run as an approver.
    tests/test_auth.py clears these overrides to test the real thing."""
    from arp.api.auth import authorize, current_user
    from arp.api.main import app

    principal = PRINCIPAL
    app.dependency_overrides[authorize] = lambda: principal
    app.dependency_overrides[current_user] = lambda: principal
    yield
    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides.pop(current_user, None)


@pytest.fixture
def sample_house_universe(pg, tmp_path, monkeypatch):
    """The house stewardship program on the synthetic sample (it defaults to the portfolio holdings)."""
    from arp.config import get_settings
    from arp.stewardship.universe import HouseUniverseSetting

    monkeypatch.setenv("ARP_STEWARDSHIP_STREAMS_DIR", str(tmp_path / "house_universe_streams"))
    get_settings.cache_clear()
    HouseUniverseSetting(get_settings().postgres_dsn).set("sample", "tests")
    yield
    get_settings.cache_clear()
