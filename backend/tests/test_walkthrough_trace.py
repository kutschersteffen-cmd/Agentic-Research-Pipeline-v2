
from arp.extraction.verifier_agent import VerifierOutput
from arp.job_runtime.trace import call, field_entry, passage, read_trace, write_trace
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import DocType, DocumentChunk

RUN = "r1"


def test_field_entry_has_every_key():
    entry = field_entry("f1")
    assert set(entry) == {"field_id", "grouped", "skipped", "passages", "extractor", "verifier", "adjudicator", "vision",
                          "retrieval", "near_misses", "not_found_reason", "seconds", "gate", "gate_dropped",
                          "ranking", "sub_seconds"}  # why-this-evidence, step-timing, evidence-gate, extraction-trace specs
    assert entry == {
        "field_id": "f1",
        "grouped": False,
        "skipped": None,
        "passages": [],
        "extractor": None,
        "verifier": None,
        "adjudicator": None,
        "vision": None,
        "retrieval": None,
        "near_misses": [],
        "not_found_reason": None,
        "seconds": {},
        "gate": None,
        "gate_dropped": [],
        "ranking": None,
        "sub_seconds": {},
    }


def test_passage_keys_are_exact():
    chunk = DocumentChunk(
        doc_id="d1", company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, section="Risks", text="t", char_start=3, char_end=9
    )
    assert passage(chunk) == {"doc_id": "d1", "char_start": 3, "char_end": 9, "section": "Risks"}


def test_call_records_usage_and_answer():
    usage = LLMUsage(model="m", prompt_version="p")
    out = call(usage, VerifierOutput(agrees=True, confidence=0.9, notes="ok"))
    assert out["answer"]["agrees"] is True
    assert out["model"] == "m"
    assert out["prompt_version"] == "p"
    assert call(usage, None) is None


def test_write_then_read_round_trip(run_store):
    trace = {"fields": [field_entry("f1")]}
    write_trace(run_store, RUN, "c1", trace)
    assert read_trace(run_store, RUN, "c1") == trace


def test_empty_trace_is_not_written(run_store):
    write_trace(run_store, RUN, "c1", {})
    assert read_trace(run_store, RUN, "c1") is None
    assert run_store.read_traces(RUN) == []


def test_write_failure_records_event_and_does_not_raise(run_store, monkeypatch):  # AC-87
    def refuse(*a, **k):
        raise RuntimeError("insert refused")

    monkeypatch.setattr(run_store, "save_trace", refuse)
    write_trace(run_store, RUN, "c1", {"fields": [field_entry("f1")]})
    events = run_store.read_events(RUN)
    assert [(e["type"], e["company_id"]) for e in events] == [("trace_write_failed", "c1")]
    assert "at" in events[0]


def test_company_id_with_path_parts_is_just_a_key(run_store):  # a trace is a row now: no path to escape from
    write_trace(run_store, RUN, "../x", {"fields": [field_entry("f1")]})
    assert read_trace(run_store, RUN, "../x") == {"fields": [field_entry("f1")]}
    assert run_store.read_events(RUN) == []
    assert not (run_store.run_dir(RUN).parent / "x.json").exists()
