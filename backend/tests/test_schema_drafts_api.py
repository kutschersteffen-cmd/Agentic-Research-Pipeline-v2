"""Drafting a schema from a document over HTTP with the stand-in model (spec schema-from-document, slice 1)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from reportlab.pdfgen import canvas

from arp.api.auth import Principal, authorize, current_user
from arp.api.main import app
from arp.config import get_settings
from arp.db.runs import RunStore
from arp.extraction import schema_drafts
from arp.extraction.schema_drafts import DraftStore, fail_if_running
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from tests.job_helpers import jobs

QUOTE = "The undertaking shall disclose its transition plan"
USERS = {"alice": Principal(user_id="alice", name="alice", role="analyst"),
         "vic": Principal(user_id="vic", name="vic", role="viewer")}
FIELD = {"name": "Transition plan adopted", "description": "Whether the undertaking has adopted a transition plan.",
         "data_type": "boolean", "unit": None, "allowed_values": None, "extraction_instructions": "Answer yes if adopted.",
         "seed_keywords": ["transition plan"], "quote": QUOTE}


def pdf(pages: int = 3, quote_page: int = 2) -> bytes:
    out = BytesIO()
    c = canvas.Canvas(out)
    for n in range(1, pages + 1):
        c.drawString(72, 700, f"{QUOTE} for climate change mitigation." if n == quote_page else f"Page {n}")
        c.showPage()
    c.save()
    return out.getvalue()


class Env:
    def __init__(self, client, who, folder, dsn, tmp):
        self.client, self.who, self.folder, self.dsn, self.tmp = client, who, folder, dsn, tmp

    def as_(self, name):
        self.who["user"] = USERS[name]
        return self.client

    def stand_in(self, name, entry):
        (self.folder / "model" / f"{name}.json").write_text(json.dumps(entry))

    def upload(self, data=None, filename="fixture.pdf", user="alice", **form):
        form = {"name": "Draft", "kind": "disclosures", **form}
        return self.as_(user).post("/api/extraction/schemas/draft-from-document", data=form,
                                   files={"file": (filename, pdf() if data is None else data)})

    def _open_runs(self):
        runs = self.client.get("/api/runs", params={"run_type": "schema_draft"}).json()["runs"]
        return [m for m in runs if m["status"] in ("running", "pending")]

    def wait(self, draft_id, timeout=120.0):  # a PDF read starts slower on a runner busy with four xdist workers
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            d = self.client.get(f"/api/extraction/schema-drafts/{draft_id}").json()
            if d["status"] != "running" and not self._open_runs():
                return d  # the job moves the draft to done, then ends its run: wait for both
            time.sleep(0.05)
        raise AssertionError("draft still running")

    def calls(self):
        path = self.folder / "calls.jsonl"
        return [c for c in map(json.loads, path.read_text().splitlines()) if c["kind"] == "model"] if path.exists() else []


@pytest.fixture
def env(pg, tmp_path, monkeypatch):
    folder = tmp_path / "standins"
    (folder / "model").mkdir(parents=True)
    monkeypatch.setenv("ARP_STANDINS_DIR", str(folder))
    monkeypatch.delenv("ARP_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("ARP_JOBS_IN_PROCESS", "true")  # the draft job runs in this process, as a worker would run it
    get_settings.cache_clear()
    who = {"user": USERS["alice"]}
    app.dependency_overrides.pop(authorize, None)
    app.dependency_overrides[current_user] = lambda: who["user"]
    with TestClient(app) as c:
        e = Env(c, who, folder, pg, tmp_path)
        e.stand_in("WindowFields", {"error": "Model unavailable.", "error_when_prompt_contains": "Only cover: fail",
                                    "output": {"fields": [FIELD]}})
        yield e
    app.dependency_overrides.pop(current_user, None)
    get_settings.cache_clear()


def test_a_pdf_becomes_a_draft_with_sourced_fields(env):  # AC-1, 2, 2b, 4, 4b, 23, 24
    data = pdf()
    r = env.upload(data, name="AC-1 Plan")
    assert r.status_code == 202
    body = r.json()
    assert body["schema_id"] == "sch_ac_1_plan" and body["draft_id"].startswith("sdr_") and len(body["draft_id"]) == 16
    d = env.wait(body["draft_id"])
    assert d["status"] == "done" and d["kind"] == "disclosures" and d["message"] is None
    assert d["document"] == {"document_id": "srcdoc_" + hashlib.sha256(data).hexdigest()[:12], "title": "fixture", "suffix": ".pdf", "pages": 3}
    assert d["progress"] == {"windows_done": 1, "windows_total": 1}
    assert d["report"] == {"windows": 1, "proposed": 1, "dropped_unverified": 0, "merged": 0, "cut": 0, "truncated": False, "fields": 1}
    (field,) = d["schema"]["fields"]
    assert field["name"] == "Transition plan adopted" and d["schema"]["schema_id"] == "sch_ac_1_plan"
    assert field["source_refs"] == [{"document_id": d["document"]["document_id"], "title": "fixture", "page": 2, "quote": QUOTE}]
    served = env.client.get(f"/api/extraction/schema-drafts/{body['draft_id']}/document")
    assert served.status_code == 200 and served.headers["content-type"].startswith("application/pdf") and served.content == data
    runs = env.client.get("/api/runs", params={"run_type": "schema_draft"}).json()["runs"]
    assert [(m["run_id"], m["status"]) for m in runs] == [(body["run_id"], "completed")]
    (call,) = env.calls()
    assert call["name"] == "WindowFields" and "Propose one field per disclosure requirement a company report can answer." in call["prompt"]
    assert "Propose one field" not in call["system"]


def test_a_failing_model_fails_the_draft_and_its_run(env):  # AC-3, 26
    body = env.upload(focus="fail").json()
    d = env.wait(body["draft_id"])
    assert (d["status"], d["message"]) == ("failed", "Model unavailable.")
    run = [m for m in env.client.get("/api/runs").json()["runs"] if m["run_id"] == body["run_id"]][0]
    assert run["status"] == "failed"
    r = env.client.post(f"/api/extraction/schema-drafts/{body['draft_id']}/saved", json={"schema_id": "sch_x"})
    assert (r.status_code, r.json()) == (409, {"detail": "Only a finished draft can be saved."})


def test_a_missing_model_key_fails_the_draft(env, monkeypatch):  # AC-3b
    from arp.core.errors import NotConfigured

    def no_key(settings):
        raise NotConfigured("ARP_ANTHROPIC_API_KEY is not set")

    monkeypatch.setattr(schema_drafts, "build_llm_client", no_key)
    d = env.wait(env.upload().json()["draft_id"])
    assert (d["status"], d["message"]) == ("failed", "ARP_ANTHROPIC_API_KEY is not set")


def test_a_draft_left_running_fails_when_its_job_is_given_up_with_its_run(env):  # AC-3c, 3d
    settings, run_store = get_settings(), RunStore(env.dsn, env.tmp / "runs")
    gate = threading.Event()
    real = schema_drafts.parse_file_to_text_with_pages
    schema_drafts.parse_file_to_text_with_pages = lambda path: (gate.wait(5), real(path))[1]
    try:
        body = env.upload().json()
        assert env.client.get(f"/api/extraction/schema-drafts/{body['draft_id']}").json()["progress"] is None  # AC-12c
        fail_if_running(settings, run_store, body["draft_id"])
        d = env.client.get(f"/api/extraction/schema-drafts/{body['draft_id']}").json()
        assert (d["status"], d["message"]) == ("failed", "Drafting was interrupted. Start it again.")
        assert run_store.load_manifest(body["run_id"]).status == "failed"
    finally:
        gate.set()
        schema_drafts.parse_file_to_text_with_pages = real
        end = time.monotonic() + 10
        while jobs(env.dsn, "status IN ('queued', 'running')") and time.monotonic() < end:  # the job ends before the next test resets the tables
            time.sleep(0.05)


def test_a_file_without_text_fails_the_draft(env, monkeypatch):  # AC-7
    monkeypatch.setattr(schema_drafts, "parse_file_to_text_with_pages", lambda path: ("  \n", [], []))
    d = env.wait(env.upload().json()["draft_id"])
    assert (d["status"], d["message"]) == ("failed", "No text could be read from this file.")


def test_a_docx_without_the_parsing_extra_fails_the_draft(env, monkeypatch):  # AC-7b
    def no_docling(path):
        raise ImportError("docling")

    monkeypatch.setattr(schema_drafts, "parse_file_to_text_with_pages", no_docling)
    d = env.wait(env.upload(b"PK", filename="standard.docx").json()["draft_id"])
    assert (d["status"], d["message"]) == ("failed", "Reading DOCX needs the parsing extra: pip install 'arp[parsing]'.")


def test_html_has_no_pages(env):  # AC-8e
    html = f"<html><body><p>{QUOTE} for climate change mitigation.</p></body></html>".encode()
    body = env.upload(html, filename="fixture.html", name="AC-8e").json()
    d = env.wait(body["draft_id"])
    assert d["document"]["pages"] is None and d["schema"]["fields"][0]["source_refs"][0]["page"] is None
    served = env.client.get(f"/api/extraction/schema-drafts/{body['draft_id']}/document")
    assert served.headers["content-type"].startswith("text/html") and served.content == html


@pytest.mark.parametrize(("kwargs", "status", "detail"), [
    ({"filename": "notes.txt", "data": b"x"}, 415, "Upload a PDF, DOCX or HTML file."),
    ({"name": "  "}, 422, "Give the schema a name."),
    ({"kind": "rules"}, 422, "Kind must be criteria or disclosures."),
    ({"focus": "x" * 501}, 422, "Focus is limited to 500 characters."),
    ({"data": b"not a pdf"}, 422, "This PDF cannot be read."),
    ({"user": "vic"}, 403, "Requires role 'analyst' or higher"),
])
def test_bad_uploads_are_refused_and_start_nothing(env, kwargs, status, detail):  # AC-5, 5b, 6a, 8
    r = env.upload(**kwargs)
    assert (r.status_code, r.json()["detail"]) == (status, detail)
    assert env.client.get("/api/extraction/schema-drafts").json() == {"drafts": []}
    assert env.client.get("/api/runs", params={"run_type": "schema_draft"}).json() == {"runs": []}


def test_a_pdf_over_800_pages_is_refused(env):  # AC-6
    writer, out = PdfWriter(), BytesIO()
    for _ in range(801):
        writer.add_blank_page(72, 72)
    writer.write(out)
    r = env.upload(out.getvalue())
    assert (r.status_code, r.json()["detail"]) == (422, "This PDF has 801 pages; the limit is 800. Split it or use Focus.")


def test_a_file_over_the_upload_limit_is_refused(env, monkeypatch):  # AC-6b
    monkeypatch.setenv("ARP_MAX_UPLOAD_BYTES", "1000")
    get_settings.cache_clear()
    r = env.upload(b"%PDF" + b"0" * 2000)
    assert (r.status_code, r.json()["detail"]) == (413, "File is larger than the 0 MB upload limit.")


def test_an_existing_schema_id_or_an_open_draft_blocks_the_name(env):  # AC-5c, 27b
    env.client.post("/api/extraction/schemas", json=DataPointSchema(schema_id="sch_taken", name="Taken").model_dump(mode="json"))
    r = env.upload(name="Taken")
    assert (r.status_code, r.json()["detail"]) == (409, "A schema with id sch_taken exists. Choose another name.")
    env.wait(env.upload(name="Open one").json()["draft_id"])
    again = env.upload(name="Open one")
    assert (again.status_code, again.json()["detail"]) == (409, "A schema with id sch_open_one exists. Choose another name.")


def test_viewers_read_drafts_but_do_not_list_other_peoples(env):  # AC-8b, 8c, 8d, 9
    body = env.upload().json()
    env.wait(body["draft_id"])
    assert [d["draft_id"] for d in env.client.get("/api/extraction/schema-drafts").json()["drafts"]] == [body["draft_id"]]
    assert env.as_("vic").get("/api/extraction/schema-drafts").json() == {"drafts": []}
    assert env.client.get(f"/api/extraction/schema-drafts/{body['draft_id']}").status_code == 200
    assert env.client.get(f"/api/extraction/schema-drafts/{body['draft_id']}/document").status_code == 200
    assert env.client.get("/api/extraction/schema-drafts/sdr_000000000000").status_code == 404


def test_saving_marks_the_draft_and_drops_it_from_the_list(env):  # AC-25
    body = env.upload(name="AC-25").json()
    d = env.wait(body["draft_id"])
    url = f"/api/extraction/schema-drafts/{body['draft_id']}/saved"
    r = env.client.post(url, json={"schema_id": "sch_unknown"})
    assert (r.status_code, r.json()["detail"]) == (422, "Schema sch_unknown is not registered.")
    assert env.client.post("/api/extraction/schemas", json=d["schema"]).status_code == 200
    ok = env.client.post(url, json={"schema_id": "sch_ac_25"})
    assert (ok.status_code, ok.json()["status"]) == (200, "saved")
    assert env.client.get("/api/extraction/schema-drafts").json() == {"drafts": []}
    assert env.client.get(f"/api/extraction/schema-drafts/{body['draft_id']}").json()["status"] == "saved"
    assert env.client.post(url, json={"schema_id": "sch_ac_25"}).status_code == 409


def test_a_draft_expires_after_30_days(env):  # AC-27
    body = env.upload().json()
    env.wait(body["draft_id"])
    store = DraftStore(env.dsn)
    assert store.get(body["draft_id"], datetime.now(UTC) + timedelta(days=29)) is not None
    old = (datetime.now(UTC) - timedelta(days=31)).isoformat()
    store.repo.update(body["draft_id"], lambda r: {**r, "created_at": old})
    assert env.client.get(f"/api/extraction/schema-drafts/{body['draft_id']}").status_code == 404
    assert env.client.get("/api/extraction/schema-drafts").json() == {"drafts": []}


def test_a_schema_names_the_file_it_was_drafted_from_for_good(env):  # schema-workbench-more-settings AC-25, AC-26
    d = env.wait(env.upload(filename="Green guide.pdf", name="From a file").json()["draft_id"])
    address, source = f"/api/extraction/schema-drafts/{d['draft_id']}", "/api/extraction/schemas/sch_from_a_file/source"
    assert env.client.get(source).status_code == 404
    env.client.post("/api/extraction/schemas", json=d["schema"])
    assert (env.client.get(source).status_code, env.client.get(source).json()) == (200, None)  # not marked as saved yet
    store = DraftStore(env.dsn)
    old = (datetime.now(UTC) - timedelta(days=31)).isoformat()
    store.repo.update(d["draft_id"], lambda r: {**r, "created_at": old})
    assert env.client.get(f"{address}/document").status_code == 404  # an unsaved draft ends after 30 days, with its file
    store.move(d["draft_id"], "saved", saved_schema_id="sch_from_a_file")
    assert env.client.get(source).json() == {"draft_id": d["draft_id"], "file_name": "Green guide.pdf"}
    assert env.client.get(f"{address}/document").status_code == 200
    assert env.client.get(address).status_code == 404


def test_a_source_ref_field_round_trips_through_the_registry(env):
    d = env.wait(env.upload(name="Round trip").json()["draft_id"])
    saved = env.client.post("/api/extraction/schemas", json=d["schema"]).json()
    again = env.client.get("/api/extraction/schemas/sch_round_trip").json()
    assert saved["fields"][0]["source_refs"] == again["fields"][0]["source_refs"] == d["schema"]["fields"][0]["source_refs"]
    assert FieldDefinition.model_validate(again["fields"][0]).source_refs[0].page == 2


def test_a_file_name_outside_latin_1_is_served(env):
    body = env.upload(filename="ESRS \u2013 E1 (2023).pdf", name="En dash").json()
    env.wait(body["draft_id"])
    served = env.client.get(f"/api/extraction/schema-drafts/{body['draft_id']}/document")
    assert served.status_code == 200
    assert served.headers["content-disposition"] == 'inline; filename="ESRS _ E1 (2023).pdf"; filename*=UTF-8\'\'ESRS%20%E2%80%93%20E1%20%282023%29.pdf'


# From a description, and stopping a draft (spec schema-workbench-a, slice 2)

DESCRIBED = {"name": "Whatever the model says", "description": "Spending.", "fields": [
    {"name": "Total capex", "description": "All capex.", "data_type": "currency_amount", "unit": "EUR", "extraction_instructions": "Read it."},
    {"name": "Green capex", "description": "The green part.", "data_type": "currency_amount", "unit": "EUR", "extraction_instructions": "Read it."}]}


def describe(env, user="alice", **body):
    return env.as_(user).post("/api/extraction/schemas/draft-from-text", json={"name": "Capex plan", "text": "How much is green?", **body})


def test_a_description_becomes_a_draft(env):  # AC-39
    env.stand_in("_SchemaDraft", {"output": DESCRIBED})
    r = describe(env)
    assert (r.status_code, r.json()["schema_id"]) == (202, "sch_capex_plan")
    d = env.wait(r.json()["draft_id"])
    assert (d["status"], d["kind"], d["document"], d["text"], d["progress"], d["report"]) == ("done", "description", None, "How much is green?", None, None)
    assert (d["schema"]["schema_id"], d["schema"]["name"]) == ("sch_capex_plan", "Capex plan")
    assert [f["name"] for f in d["schema"]["fields"]] == ["Total capex", "Green capex"]
    assert env.client.get(f"/api/extraction/schema-drafts/{d['draft_id']}/document").status_code == 404
    assert env.client.get("/api/runs", params={"run_type": "schema_draft"}).json()["runs"][0]["status"] == "completed"


@pytest.mark.parametrize(("body", "status", "detail"), [
    ({"name": " "}, 422, "Give the schema a name."),
    ({"text": " "}, 422, "Describe what you want to know."),
    ({"text": "x" * 4001}, 422, "The description is limited to 4000 characters."),
    ({"name": "Taken"}, 409, "A schema with id sch_taken exists. Choose another name."),
    ({"user": "vic"}, 403, "Requires role 'analyst' or higher"),
])
def test_a_bad_description_is_refused(env, body, status, detail):  # AC-44, AC-47c
    env.client.post("/api/extraction/schemas", json=DataPointSchema(schema_id="sch_taken", name="Taken").model_dump(mode="json"))
    r = describe(env, **body)
    assert (r.status_code, r.json()["detail"]) == (status, detail)
    assert env.client.get("/api/extraction/schema-drafts").json() == {"drafts": []}


def test_doubles_in_a_described_draft_become_one_field(env):
    total, green = DESCRIBED["fields"]
    env.stand_in("_SchemaDraft", {"output": {**DESCRIBED, "fields": [total, {**total, "name": "total  Capex"}, green, total]}})
    d = env.wait(describe(env).json()["draft_id"])
    assert [f["name"] for f in d["schema"]["fields"]] == ["Total capex", "Green capex"]


@pytest.mark.parametrize("start", [describe, lambda env: env.upload(name="Capex plan")])
def test_a_draft_without_fields_fails(env, start):
    env.stand_in("_SchemaDraft", {"output": {**DESCRIBED, "fields": []}})
    env.stand_in("WindowFields", {"output": {"fields": []}})
    d = env.wait(start(env).json()["draft_id"])
    assert (d["status"], d["message"], d["schema"]) == ("failed", "No fields were found.", None)
    assert env.client.get(f"/api/runs/{d['run_id']}").json()["status"] == "failed"


def test_a_new_schema_never_becomes_the_next_version_of_another(env):
    def post(name, field, base=0):
        body = DataPointSchema(schema_id="sch_mine", name=name, fields=[FieldDefinition(field_id=field, name=field, description="", data_type="string", extraction_instructions="")])
        return env.as_("alice").post(f"/api/extraction/schemas?base_version={base}", json=body.model_dump(mode="json"))

    assert (post("Mine", "a").status_code, post("Mine", "a").json()["version"]) == (200, 1)  # the same content again changes nothing
    r = post("Copy", "b")
    assert (r.status_code, r.json()["detail"]) == (409, "A schema with id sch_mine exists. Choose another name.")
    assert env.client.get("/api/extraction/schemas/sch_mine").json()["name"] == "Mine"
    assert post("Mine", "b", base=1).json()["version"] == 2


def test_a_running_draft_can_be_stopped(env, monkeypatch):  # AC-41, AC-47c
    asked, gate = threading.Event(), threading.Event()

    async def slow(text, llm):
        asked.set()
        await asyncio.to_thread(gate.wait, 10)
        return DataPointSchema.model_validate(DESCRIBED), None

    monkeypatch.setattr(schema_drafts, "draft_schema", slow)
    body = describe(env).json()
    url = f"/api/extraction/schema-drafts/{body['draft_id']}/cancel"
    assert asked.wait(30)
    assert env.as_("vic").post(url).status_code == 403
    r = env.as_("alice").post(url)
    assert (r.status_code, r.json()["status"], r.json()["message"]) == (200, "failed", "Stopped.")
    gate.set()  # the model answers after the stop
    end = time.monotonic() + 20
    while jobs(env.dsn, "status IN ('queued', 'running')") and time.monotonic() < end:
        time.sleep(0.05)
    assert env.client.get(f"/api/extraction/schema-drafts/{body['draft_id']}").json()["status"] == "failed"
    assert env.client.get(f"/api/runs/{body['run_id']}").json()["status"] == "cancelled"
    assert (env.client.post(url).status_code, env.client.post(url).json()["detail"]) == (409, "Only a running draft can be stopped.")


def test_only_a_running_draft_can_be_stopped(env):  # AC-42
    d = env.wait(env.upload().json()["draft_id"])
    r = env.client.post(f"/api/extraction/schema-drafts/{d['draft_id']}/cancel")
    assert (r.status_code, r.json()["detail"]) == (409, "Only a running draft can be stopped.")
    assert env.client.get(f"/api/extraction/schema-drafts/{d['draft_id']}").json()["status"] == "done"
    assert env.client.post("/api/extraction/schema-drafts/sdr_none/cancel").json()["detail"] == "Draft not found."
