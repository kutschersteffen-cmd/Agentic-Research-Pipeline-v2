"""Research Desk slice 1, the unit rows of spec research-desk-wave1 (AC-17, AC-29, AC-30, AC-31, AC-85), over HTTP
with the stand-in model."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.config import get_settings
from arp.db import models as m
from arp.db.session import transaction

ALICE = Principal(user_id="alice", name="alice", role="analyst")
GROUP = "Group capex: EUR 3,100 million."
ANSWER = {"output": {"sentences": [{"text": "Group capex was EUR 3,100 million.",
                                    "citations": [{"source": 1, "quote": GROUP}]}]}}


class Env:
    def __init__(self, client, folder):
        self.client, self.folder = client, folder

    def answer(self, entry=ANSWER):
        (self.folder / "model" / "DeskAnswer.json").write_text(json.dumps(entry))

    def model_calls(self, name):
        path = self.folder / "calls.jsonl"
        return [c for c in map(json.loads, path.read_text().splitlines()) if c.get("name") == name] if path.exists() else []

    def chat(self, ref="beta"):
        cid = self.client.post("/api/desk/chats", json={}).json()["id"]
        assert self.client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": ref}]}).status_code == 200
        return cid

    def ask(self, cid, question="capex", mode="quick"):
        r = self.client.post(f"/api/desk/chats/{cid}/turns", json={"question": question, "mode": mode})
        assert r.status_code == 202, r.text
        return r.json()["turn_id"]

    def wait(self, tid, timeout=30.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            out = self.client.get(f"/api/desk/turns/{tid}").json()
            if out["status"] != "running":
                return out
            time.sleep(0.05)
        raise AssertionError(f"turn {tid} still running")


@pytest.fixture
def env(pg, tmp_path, monkeypatch):
    folder = tmp_path / "standins"
    (folder / "model").mkdir(parents=True)
    docs = tmp_path / "documents"
    (docs / "beta" / "other").mkdir(parents=True)
    (docs / "beta" / "other" / "beta-2025.txt").write_text(
        "Capital expenditure in 2025 amounted to EUR 6,400 million.\nInvestments in renewables and grids: "
        f"EUR 1,900 million.\n{GROUP}\n")
    for name, value in {"STANDINS_DIR": folder, "DOCUMENTS_DIR": docs, "RUNS_DIR": tmp_path / "runs",
                        "DOCUMENT_STORE_DIR": tmp_path / "store", "XBRL_DIR": tmp_path / "xbrl",
                        "HYBRID_RETRIEVAL_ENABLED": "false", "RERANK_ENABLED": "false"}.items():
        monkeypatch.setenv(f"ARP_{name}", str(value))
    monkeypatch.delenv("ARP_ANTHROPIC_API_KEY", raising=False)
    get_settings.cache_clear()
    app.dependency_overrides[current_user] = lambda: ALICE
    with TestClient(app) as c:  # one event loop for the test, so a background turn keeps running
        e = Env(c, folder)
        e.answer()
        yield e
    app.dependency_overrides.pop(current_user, None)


def test_ac17_quick_never_reranks(env, monkeypatch):
    monkeypatch.setenv("ARP_RERANK_ENABLED", "true")
    get_settings.cache_clear()
    out = env.wait(env.ask(env.chat()))
    assert out["status"] == "done"
    assert next(s for s in out["stages"] if s["name"] == "rank")["status"] == "skipped"
    assert out["sources"] and all("rerank" not in s["scores"] for s in out["sources"])


def test_ac29_first_question_names_the_chat(env):
    cid = env.chat()
    question = "How much capex went to renewables and grids in 2025, and what share of group capex is that?"[:70]
    env.wait(env.ask(cid, question))
    assert env.client.get(f"/api/desk/chats/{cid}").json()["title"] == question[:60]


def test_ac30_stale_running_turn_is_reaped(env):
    cid = env.chat()
    with transaction() as s:
        old = m.DeskTurn(chat_id=cid, user_id="alice", question="old", mode="quick", stages=[],
                         updated_at=datetime.now(UTC) - timedelta(minutes=11))
        s.add(old)
        s.flush()
        old_id = old.id
    new_id = env.ask(cid)
    out = env.client.get(f"/api/desk/turns/{old_id}").json()
    assert (out["status"], out["error"]) == ("failed", "interrupted")
    env.wait(new_id)


def test_ac31_prompt_holds_earlier_questions(env):
    cid = env.chat()
    env.wait(env.ask(cid, "first question about capex"))
    env.wait(env.ask(cid, "second question about grids"))
    env.wait(env.ask(cid, "third"))
    prompt = env.model_calls("DeskAnswer")[-1]["prompt"]
    assert "first question about capex" in prompt and "second question about grids" in prompt


def test_ac85_chat_list_holds_20(env):
    for _ in range(21):
        assert env.client.post("/api/desk/chats", json={}).status_code == 201
    assert len(env.client.get("/api/desk/chats").json()) == 20


def test_round_robin_passages_interleaves_dedups_and_caps():
    from types import SimpleNamespace

    from arp.research_desk.turn import THOROUGH_PASSAGES, _round_robin_passages

    a = [SimpleNamespace(chunk_id=f"a{i}") for i in range(10)]
    b = [SimpleNamespace(chunk_id="a0"), SimpleNamespace(chunk_id="b1"), SimpleNamespace(chunk_id="b2")]
    picked = _round_robin_passages([a, b])
    ids = [c.chunk_id for c in picked]
    assert ids[:4] == ["a0", "a1", "b1", "a2"]
    assert len(ids) == len(set(ids)) <= THOROUGH_PASSAGES
    assert len(_round_robin_passages([[SimpleNamespace(chunk_id=f"c{i}") for i in range(20)]])) == THOROUGH_PASSAGES
    assert _round_robin_passages([]) == []


def _events(body: str) -> list[tuple[str, dict]]:
    return [
        (b.split("\n")[0].removeprefix("event: "), json.loads(b.split("\n")[1].removeprefix("data: ")))
        for b in body.strip().split("\n\n")
        if b.strip()
    ]


def _seed_run_with_review(
    run_id: str,
    company_id: str,
    items: list[tuple[str, str, str, object, str | None, list[dict]]],
) -> None:
    """Seed a Postgres run with company list, review items, and ordered decisions."""
    from arp.db.session import require_dsn
    from arp.schemas.common import CompanyRef
    from arp.storage.run_store import RunStore

    settings = get_settings()
    store = RunStore(require_dsn(settings), settings.runs_dir)
    store.create_run(run_id, "extraction", company_count=1)
    store.save_companies(run_id, [CompanyRef(company_id=company_id, name=company_id)])
    for item_key, field_id, period_end, value, unit, decisions in items:
        payload = {
            "item_key": item_key,
            "company_id": company_id,
            "field_id": field_id,
            "period_end": period_end,
            "field": {"value": value, "unit": unit},
        }
        store.append_review_item(run_id, payload)
        for dec in decisions:
            store.append_decision_row(run_id, {"item_key": item_key, **dec}, apply_facts=False)


def _seed_xbrl(cik: str, company_id: str, facts: list[dict], catalog: list[dict] | None = None) -> None:
    from arp.storage.xbrl_models import CatalogEntry, FactRow
    from arp.storage.xbrl_store import XbrlStore

    store = XbrlStore(get_settings().xbrl_dir)
    rows = [FactRow(**f) for f in facts]
    store.set_meta(
        cik,
        source_sha="a" * 64,  # gitleaks:allow
        tags=None,
        company_id=company_id,
        company_name=company_id,
        fact_count=len(rows),
    )
    store.write_facts(cik, rows)
    if catalog:
        store.write_catalog(cik, [CatalogEntry(**c) for c in catalog])


def test_event_stream_of_a_done_turn(env):  # slice 2: AC-32, AC-35
    tid = env.ask(env.chat())
    env.wait(tid)
    r = env.client.get(f"/api/desk/turns/{tid}/events")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    events = _events(r.text)
    assert [e for e, _ in events] == ["stage"] * 6 + ["end"]
    assert [d["name"] for _, d in events[:6]] == ["pick_sources", "split", "search", "rank", "write", "check"]
    assert events[-1][1] == {"status": "done"}
    app.dependency_overrides[current_user] = lambda: Principal(user_id="bob", name="bob", role="analyst")
    r = env.client.get(f"/api/desk/turns/{tid}/events")
    assert (r.status_code, r.json()["detail"]) == (404, "Turn not found")
    app.dependency_overrides[current_user] = lambda: Principal(user_id="vic", name="vic", role="viewer")
    assert env.client.get(f"/api/desk/turns/{tid}/events").status_code == 403


def test_event_stream_follows_a_running_turn(env):  # slice 2: AC-33
    env.answer({**ANSWER, "delay_seconds": 2})
    tid = env.ask(env.chat())
    events = _events(env.client.get(f"/api/desk/turns/{tid}/events").text)
    assert any(e == "stage" and d["status"] == "running" for e, d in events)
    assert events[-1] == ("end", {"status": "done"})


def test_event_stream_of_a_failed_turn(env):  # slice 2: AC-34
    env.answer({"error": "boom"})
    tid = env.ask(env.chat())
    out = env.wait(tid)
    assert out["status"] == "failed"
    r = env.client.get(f"/api/desk/turns/{tid}/events")
    assert r.status_code == 200
    events = _events(r.text)
    assert events[-1] == ("end", {"status": "failed"})


def test_ac51_ac56_approved_review_value_and_source_kind(env):
    docs = get_settings().documents_dir
    (docs / "acme" / "other").mkdir(parents=True)
    (docs / "acme" / "other" / "acme-2025.txt").write_text("Acme annual report summary on capex.\n")
    _seed_run_with_review(
        "r1",
        "acme",
        [("k1", "capex_total", "2025-12-31", 6400.0, "EUR m", [{"decision": "approve"}])],
    )
    env.answer({
        "output": {
            "sentences": [
                {"text": "Acme capex was 6400 EUR m.", "citations": [{"source": 2, "quote": "6400 EUR m"}]},
                {"text": "Missing source check.", "citations": [{"source": 99, "quote": "6400 EUR m"}]},
            ]
        }
    })
    out = env.wait(env.ask(env.chat("acme"), "capex_total"))
    assert out["status"] == "done"
    pick = next(s for s in out["stages"] if s["name"] == "pick_sources")
    assert pick["detail"]["saved_rows"] == 1
    rv = [s for s in out["sources"] if s["kind"] == "review_value"]
    assert len(rv) == 1
    assert rv[0]["run_id"] == "r1"
    assert rv[0]["value"] == 6400
    assert rv[0]["decision"] == "approve"
    assert rv[0]["company_name"] == "acme"
    assert rv[0]["text"] == "acme · capex_total · 2025-12-31 · 6400 EUR m · reviewed value, run r1"
    assert rv[0]["used"] is True
    s1, s2 = out["answer"]["sentences"]
    assert s1["status"] == "found"
    assert s1["citations"][0]["source_kind"] == "review_value"
    assert s1["citations"][0]["grounded"] is True
    assert s1["citations"][0]["page"] is None
    assert s2["status"] == "to_check"
    assert s2["citations"][0]["source_kind"] is None


def test_ac52_rejected_escalated_held_review_values_excluded(env):
    docs = get_settings().documents_dir
    (docs / "acme" / "other").mkdir(parents=True)
    (docs / "acme" / "other" / "acme-2025.txt").write_text("Acme capex text.\n")
    _seed_run_with_review(
        "r1",
        "acme",
        [
            ("k_rej", "capex_total", "2025-12-31", 6400, "EUR m", [{"decision": "approve"}, {"decision": "reject"}]),
            ("k_esc", "capex_total", "2024-12-31", 5000, "EUR m", [{"decision": "approve"}, {"decision": "escalate"}]),
            ("k_hold", "capex_total", "2023-12-31", 4000, "EUR m", [{"decision": "approve"}, {"decision": "hold"}]),
        ],
    )
    out = env.wait(env.ask(env.chat("acme"), "capex_total"))
    assert [s for s in out["sources"] if s["kind"] == "review_value"] == []


def test_ac53_edited_and_corrected_review_values(env):
    docs = get_settings().documents_dir
    (docs / "acme" / "other").mkdir(parents=True)
    (docs / "acme" / "other" / "acme-2025.txt").write_text("Acme capex text.\n")
    _seed_run_with_review(
        "r1",
        "acme",
        [
            (
                "k_edit",
                "capex_total",
                "2025-12-31",
                6400,
                "EUR m",
                [{"decision": "approve"}, {"decision": "edit", "edited_value": 6500}],
            ),
            (
                "k_corr",
                "capex_green",
                "2025-12-31",
                1200,
                "EUR m",
                [{"decision": "approve"}, {"decision": "correct", "corrected_value": {"value": 1500, "unit": "USD m"}}],
            ),
        ],
    )
    out = env.wait(env.ask(env.chat("acme"), "capex_total capex_green"))
    by_field = {s["field_id"]: s for s in out["sources"] if s["kind"] == "review_value"}
    assert by_field["capex_total"]["value"] == 6500
    assert by_field["capex_total"]["decision"] == "edit"
    assert by_field["capex_green"]["value"] == 1500
    assert by_field["capex_green"]["unit"] == "USD m"
    assert by_field["capex_green"]["decision"] == "correct"


def test_ac54_xbrl_annual_fact_source_and_filtering(env):
    docs = get_settings().documents_dir
    (docs / "acme" / "other").mkdir(parents=True)
    (docs / "acme" / "other" / "acme-2025.txt").write_text("Acme overview.\n")
    _seed_xbrl(
        "0000000001",
        "acme",
        [
            {
                "company_id": "acme",
                "cik": "0000000001",
                "taxonomy": "us-gaap",
                "concept": "CapitalExpenditure",
                "unit": "USD",
                "value": 6400000000.0,
                "period_start": "2025-01-01",
                "period_end": "2025-12-31",
                "fiscal_year": 2025,
                "fiscal_period": "FY",
                "form": "10-K",
                "filed": "2026-02-01",
                "accession": None,
                "source_sha": "a" * 64,  # gitleaks:allow
            },
            {
                "company_id": "acme",
                "cik": "0000000001",
                "taxonomy": "us-gaap",
                "concept": "CapitalExpenditure",
                "unit": "USD",
                "value": 1500000000.0,
                "period_start": "2025-01-01",
                "period_end": "2025-03-31",
                "fiscal_year": 2025,
                "fiscal_period": "Q1",
                "form": "10-Q",
                "filed": "2025-05-01",
                "accession": None,
                "source_sha": "a" * 64,  # gitleaks:allow
            },
            {
                "company_id": "acme",
                "cik": "0000000001",
                "taxonomy": "us-gaap",
                "concept": "CapitalExpenditureInstant",
                "unit": "USD",
                "value": 100.0,
                "period_start": None,
                "period_end": "2025-12-31",
                "fiscal_year": 2025,
                "fiscal_period": "FY",
                "form": "10-K",
                "filed": "2026-02-01",
                "accession": None,
                "source_sha": "a" * 64,  # gitleaks:allow
            },
            {
                "company_id": "acme",
                "cik": "0000000001",
                "taxonomy": "us-gaap",
                "concept": "CapitalExpenditureBadDate",
                "unit": "USD",
                "value": 200.0,
                "period_start": "not-a-date",
                "period_end": "2025-12-31",
                "fiscal_year": 2025,
                "fiscal_period": "FY",
                "form": "10-K",
                "filed": "2026-02-01",
                "accession": None,
                "source_sha": "a" * 64,  # gitleaks:allow
            },
        ],
    )
    out = env.wait(env.ask(env.chat("acme"), "CapitalExpenditure"))
    xbrl_sources = [s for s in out["sources"] if s["kind"] == "xbrl_fact"]
    assert len(xbrl_sources) == 1
    src = xbrl_sources[0]
    assert src["cik"] == "0000000001"
    assert src["value"] == 6400000000
    assert src["form"] == "10-K"
    assert src["company_name"] == "acme"
    assert src["text"] == "CapitalExpenditure · FY2025 FY · 6400000000 USD · XBRL fact, 10-K filed 2026-02-01"


def test_ac55_saved_rows_capped_at_20(env):
    docs = get_settings().documents_dir
    (docs / "acme" / "other").mkdir(parents=True)
    (docs / "acme" / "other" / "acme-2025.txt").write_text("Acme capex overview.\n")
    items = [(f"k{i}", f"capex_metric_{i}", "2025-12-31", 100 + i, "EUR m", [{"decision": "approve"}]) for i in range(30)]
    _seed_run_with_review("r_many", "acme", items)
    out = env.wait(env.ask(env.chat("acme"), "capex_metric"))
    saved = [s for s in out["sources"] if s["kind"] in ("review_value", "xbrl_fact")]
    assert len(saved) == 20
    pick = next(s for s in out["stages"] if s["name"] == "pick_sources")
    assert pick["detail"]["saved_rows"] == len(saved)


def test_ac57_run_scope_filters_review_values(env):
    _seed_run_with_review("r1", "acme", [("k1", "capex_total", "2025-12-31", 6400, "EUR m", [{"decision": "approve"}])])
    _seed_run_with_review("r2", "acme", [("k2", "capex_total", "2025-12-31", 7200, "EUR m", [{"decision": "approve"}])])
    cid = env.client.post("/api/desk/chats", json={}).json()["id"]
    assert env.client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "run", "ref": "r1"}]}).status_code == 200
    out = env.wait(env.ask(cid, "capex_total"))
    rv = [s for s in out["sources"] if s["kind"] == "review_value"]
    assert len(rv) == 1
    assert all(s["run_id"] == "r1" for s in rv)


def test_ac58_companies_endpoint_and_saved_only_company(env):
    docs = get_settings().documents_dir
    (docs / "acme" / "other").mkdir(parents=True)
    (docs / "acme" / "other" / "acme-2025.txt").write_text("Acme report.\n")
    _seed_run_with_review("r1", "acme", [("k1", "capex_total", "2025-12-31", 6400, "EUR m", [{"decision": "approve"}])])
    _seed_run_with_review("r_gamma", "gamma", [("kg", "capex_total", "2025-12-31", 900, "EUR m", [{"decision": "approve"}])])
    _seed_xbrl(
        "0000000001",
        "acme",
        [
            {
                "company_id": "acme",
                "cik": "0000000001",
                "taxonomy": "us-gaap",
                "concept": "CapitalExpenditure",
                "unit": "USD",
                "value": 6400000000.0,
                "period_start": "2025-01-01",
                "period_end": "2025-12-31",
                "fiscal_year": 2025,
                "fiscal_period": "FY",
                "form": "10-K",
                "filed": "2026-02-01",
                "accession": None,
                "source_sha": "a" * 64,  # gitleaks:allow
            }
        ],
    )
    res = env.client.get("/api/desk/companies", params={"q": "acm"}).json()
    assert res["total"] == 1
    assert res["items"][0] == {
        "company_id": "acme",
        "name": "acme",
        "reports": 1,
        "reviewed_values": 1,
        "xbrl_first_year": 2025,
        "xbrl_last_year": 2025,
    }

    # Saved-data-only company (no report folder) is listed, allowed in scope, and answers without NO_SOURCES.
    gamma_res = env.client.get("/api/desk/companies", params={"q": "gamma"}).json()
    assert gamma_res["items"][0]["reports"] == 0
    assert gamma_res["items"][0]["reviewed_values"] == 1
    env.answer({"output": {"sentences": [{"text": "Gamma capex was 900 EUR m.", "citations": [{"source": 1, "quote": "900 EUR m"}]}]}})
    out = env.wait(env.ask(env.chat("gamma"), "capex_total"))
    assert out["status"] == "done"
    assert len(out["sources"]) == 1
    assert out["sources"][0]["kind"] == "review_value"
    assert out["answer"]["sentences"][0]["status"] == "found"
    assert out["answer"]["sentences"][0]["citations"][0]["source_kind"] == "review_value"

    # Unknown company still rejected with 422.
    cid = env.client.post("/api/desk/chats", json={}).json()["id"]
    bad = env.client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "nosuch"}]})
    assert (bad.status_code, bad.json()["detail"]) == (422, "Unknown company: nosuch")

