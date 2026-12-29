"""Research Desk uploads (spec desk-uploads-ledger, slice 1): limits, ownership, company detection, the chat-only
index, saving to a company, and retention, over HTTP with the stand-in model and the pypdf reader."""

from __future__ import annotations

import asyncio
import io
import json
import threading
import time
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from typer.testing import CliRunner

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.config import get_settings
from arp.db import models as m
from arp.db.postgres_models import DocumentChunkModel, DocumentIndexStateModel
from arp.db.session import transaction
from arp.job_runtime.jobs import enqueue
from arp.research_desk import uploads
from tests.transition_barrier_helpers import pdf_with

ALICE = Principal(user_id="alice", name="alice", role="analyst")
BOB = Principal(user_id="bob", name="bob", role="analyst")
ADA = Principal(user_id="ada", name="ada", role="approver")
VIC = Principal(user_id="vic", name="vic", role="viewer")
LEI, ISIN = "5299000ACMEPOWER0012", "DE000ACME001"
CAPEX = "Acme Power capex was EUR 4,200 million in 2025."
FILLER = "The group's revenue and operating result developed in line with the forecast."
ANSWER = {"output": {"sentences": [{"text": "Capex was EUR 4,200 million.", "citations": [{"source": 1, "quote": CAPEX}]}]}}
REFUSED_TYPE = "Only PDF, Word (.docx) or Excel (.xlsx) files can be uploaded."


def pdf(*pages: str) -> bytes:
    return pdf_with([f"{p} {FILLER}" for p in pages])


def zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.txt", "x")
    return buf.getvalue()


class Env:
    def __init__(self, client, folder, tmp_path):
        self.client, self.folder, self.tmp_path = client, folder, tmp_path

    def as_user(self, user):
        app.dependency_overrides[current_user] = lambda: user

    def chat(self, scope=()):
        cid = self.client.post("/api/desk/chats", json={}).json()["id"]
        if scope:
            r = self.client.put(f"/api/desk/chats/{cid}/scope", json={"items": list(scope)})
            assert r.status_code == 200, r.text
        return cid

    def upload(self, cid, name, data):
        return self.client.post(f"/api/desk/chats/{cid}/uploads", files={"file": (name, data)})

    def listed(self, cid):
        return self.client.get(f"/api/desk/chats/{cid}/uploads").json()

    def ready(self, cid, name="a.pdf", data=None):
        """Uploads a valid PDF and waits until it is no longer being read; returns its record."""
        r = self.upload(cid, name, data or pdf("Annual report"))
        assert r.status_code == 202, r.text
        return self.settled(cid, r.json()["id"])

    def settled(self, cid, upload_id, timeout=30.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            row = next(u for u in self.listed(cid) if u["id"] == upload_id)
            if row["status"] != "reading":
                return row
            time.sleep(0.05)
        raise AssertionError("upload still reading")

    def ask(self, cid, question="capex"):
        r = self.client.post(f"/api/desk/chats/{cid}/turns", json={"question": question, "mode": "quick"})
        assert r.status_code == 202, r.text
        end = time.monotonic() + 30
        while time.monotonic() < end:
            out = self.client.get(f"/api/desk/turns/{r.json()['turn_id']}").json()
            if out["status"] != "running":
                return out
            time.sleep(0.05)
        raise AssertionError("turn still running")

    def age(self, upload_id, days):
        with transaction() as s:
            s.execute(update(m.DeskUpload).where(m.DeskUpload.id == upload_id)
                      .values(created_at=datetime.now(UTC) - timedelta(days=days)))


@pytest.fixture
def env(pg, tmp_path, monkeypatch):
    folder = tmp_path / "standins"
    (folder / "model").mkdir(parents=True)
    (folder / "model" / "DeskAnswer.json").write_text(json.dumps(ANSWER))
    for name, value in {"STANDINS_DIR": folder, "DOCUMENTS_DIR": tmp_path / "documents", "DESK_UPLOADS_DIR": tmp_path / "uploads",
                        "RUNS_DIR": tmp_path / "runs", "DOCUMENT_STORE_DIR": tmp_path / "store", "XBRL_DIR": tmp_path / "xbrl",
                        "HYBRID_RETRIEVAL_ENABLED": "false", "RERANK_ENABLED": "false", "MAX_UPLOAD_BYTES": "1000000", "PDF_PARSER": "text"}.items():
        monkeypatch.setenv(f"ARP_{name}", str(value))
    monkeypatch.delenv("ARP_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ARP_JOBS_IN_PROCESS", "true")  # no worker: the API runs the jobs it queues
    get_settings.cache_clear()
    with transaction() as s:
        acme = m.Company(name="Acme Power")
        short = m.Company(name="Acme")
        s.add_all([acme, short])
        s.flush()
        s.add_all([m.CompanyIdentifier(company_id=acme.id, scheme="UNIVERSE", value="acme"),
                   m.CompanyIdentifier(company_id=acme.id, scheme="LEI", value=LEI),
                   m.CompanyIdentifier(company_id=acme.id, scheme="ISIN", value=ISIN),
                   m.CompanyIdentifier(company_id=short.id, scheme="UNIVERSE", value="acme-short")])
    app.dependency_overrides[current_user] = lambda: ALICE
    with TestClient(app) as c:  # one event loop for the test, so a background read keeps running
        yield Env(c, folder, tmp_path)
    app.dependency_overrides.pop(current_user, None)
    get_settings.cache_clear()


def test_a_valid_pdf_is_read_and_added_to_the_chat_scope(env):
    cid = env.chat()
    r = env.upload(cid, "Q3 report (final).pdf", pdf("Annual report"))
    assert r.status_code == 202 and r.json()["status"] == "reading"
    assert env.settled(cid, r.json()["id"])["status"] == "ready"
    assert {"kind": "upload", "ref": str(r.json()["id"]), "label": "Q3 report (final).pdf"} in env.client.get(f"/api/desk/chats/{cid}").json()["scope"]
    stored = env.tmp_path / "uploads" / str(cid) / str(r.json()["id"]) / "Q3_report__final_.pdf"
    assert stored.is_file() and r.json()["filename"] == "Q3 report (final).pdf"


def test_a_question_waits_while_an_upload_is_still_being_read(env):  # S2-04: it was answered "no reports" and stored
    cid = env.chat()
    row = env.settled(cid, env.upload(cid, "a.pdf", pdf("Annual report")).json()["id"])

    def set_status(status):
        with transaction() as s:
            s.execute(update(m.DeskUpload).where(m.DeskUpload.id == row["id"]).values(status=status))

    ask = {"question": "capex", "mode": "quick"}
    set_status("reading")
    r = env.client.post(f"/api/desk/chats/{cid}/turns", json=ask)
    assert r.status_code == 409 and r.json()["detail"] == "Still reading a.pdf. Ask again when it is ready."
    assert env.client.get(f"/api/desk/chats/{cid}").json()["turns"] == []
    set_status("ready")
    assert env.client.post(f"/api/desk/chats/{cid}/turns", json=ask).status_code == 202


@pytest.mark.parametrize(("name", "data", "status", "detail"), [
    (".hidden.pdf", b"%PDF-1", 400, "File names cannot start with a dot."),
    ("a.html", b"<p>", 415, REFUSED_TYPE),
    ("a.exe", b"x", 415, REFUSED_TYPE),
    ("big.pdf", b"%PDF-" + b"x" * 1_000_000, 413, "File is larger than the 1 MB upload limit."),
    ("e.pdf", b"", 400, "The file is empty."),
    ("x.pdf", b"hello", 415, "The file content does not match its type."),
    ("x.docx", b"hello", 415, "The file content does not match its type."),
])
def test_refused_files_leave_nothing_behind(env, name, data, status, detail):
    cid = env.chat()
    r = env.upload(cid, name, data)
    assert (r.status_code, r.json()["detail"]) == (status, detail)
    assert not (env.tmp_path / "uploads").exists() and env.listed(cid) == []


def test_a_very_long_file_name_is_shortened_not_refused(env):
    cid = env.chat()
    r = env.upload(cid, "x" * 300 + ".pdf", pdf("Annual report"))
    assert r.status_code == 202 and env.settled(cid, r.json()["id"])["status"] == "ready"
    assert [p.name for p in (env.tmp_path / "uploads" / str(cid) / str(r.json()["id"])).iterdir()] == ["x" * 120 + ".pdf"]


def test_another_users_unscoped_section_search_never_finds_an_unsaved_upload(env):
    cid = env.chat()
    env.ready(cid, "secret.pdf", pdf("Project Zanzibar merger memo"))
    env.as_user(BOB)
    r = env.client.post("/api/semantic/query/search-sections", json={"query": "Zanzibar"})
    assert r.status_code == 200 and r.json()["hits"] == []
    env.as_user(ALICE)
    assert env.client.post("/api/semantic/query/search-sections", json={"query": "Zanzibar"}).json()["hits"] == []


def test_a_chat_holds_at_most_20_uploads_failed_ones_included(env):
    cid = env.chat()
    with transaction() as s:
        s.add_all(m.DeskUpload(chat_id=cid, owner_id="alice", filename=f"{i}.pdf", stored_path="x", size_bytes=1, sha256="s",
                               status="failed" if i < 2 else "ready") for i in range(20))
    r = env.upload(cid, "21.pdf", pdf("Annual report"))
    assert (r.status_code, r.json()["detail"]) == (409, "A chat holds at most 20 uploads.")


def test_only_the_chat_owner_reaches_its_uploads(env):
    cid = env.chat()
    uid = env.ready(cid)["id"]
    for user in (BOB, ADA):
        env.as_user(user)
        calls = [env.client.get(f"/api/desk/chats/{cid}/uploads"),
                 env.upload(cid, "b.pdf", pdf("Annual report")),
                 env.client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={})]
        assert [c.status_code for c in calls] == [404, 404, 404]
    env.as_user(VIC)
    with transaction() as s:
        chat = m.DeskChat(owner_id="vic", title="t")
        s.add(chat)
        s.flush()
        vic_chat = chat.id
    assert env.upload(vic_chat, "v.pdf", pdf("Annual report")).status_code == 403


@pytest.mark.parametrize(("pages", "key", "how"), [
    (["Report 5299000ACMEPOWER0012"], "acme", "lei"),
    (["Report", f"ISIN {ISIN}"], "acme", "isin"),
    (["acme power annual report"], "acme", "name"),
    (["Report", "Report", "Report", "Report", "Acme Power 5299000ACMEPOWER0012"], None, "none"),
])
def test_company_is_detected_from_the_first_three_pages(env, pages, key, how):
    cid = env.chat()
    row = env.ready(cid, data=pdf(*pages))
    assert (row["detected_company_id"], row["detection"]) == (key, how)
    assert row["detected_company_name"] == ("Acme Power" if key else None)


def test_the_longest_name_wins_and_two_companies_with_it_mean_none(env):
    cid = env.chat()
    assert env.ready(cid, data=pdf("Acme Power and Acme"))["detected_company_id"] == "acme"
    with transaction() as s:
        twin = m.Company(name="Acme Power")
        s.add(twin)
        s.flush()
        s.add(m.CompanyIdentifier(company_id=twin.id, scheme="UNIVERSE", value="acme-twin"))
    assert env.ready(cid, data=pdf("Acme Power report"))["detection"] == "none"


def test_a_company_with_two_universe_ids_gets_one_key_however_it_is_found(env):
    with transaction() as s:
        acme = s.scalars(select(m.Company).where(m.Company.name == "Acme Power")).one()
        s.add(m.CompanyIdentifier(company_id=acme.id, scheme="UNIVERSE", value="ACME"))
    by_lei = env.ready(env.chat(), data=pdf(f"Report {LEI}"))
    by_name = env.ready(env.chat(), data=pdf("Acme Power annual report"))
    assert by_lei["detected_company_id"] == by_name["detected_company_id"] == "acme"


def test_a_company_with_two_different_universe_ids_is_not_a_tie_with_itself(env):  # B2-B08
    with transaction() as s:
        acme = s.scalars(select(m.Company).where(m.Company.name == "Acme Power")).one()
        s.add(m.CompanyIdentifier(company_id=acme.id, scheme="UNIVERSE", value="US0000000001"))
    row = env.ready(env.chat(), data=pdf("Acme Power annual report. Acme Power sells power."))
    assert (row["detected_company_id"], row["detection"]) == ("acme", "name")


def test_the_issuer_named_most_often_wins_over_a_customer_named_once(env, monkeypatch):
    with transaction() as s:
        customer = m.Company(name="Northwind Grid Holdings")
        s.add(customer)
        s.flush()
        s.add(m.CompanyIdentifier(company_id=customer.id, scheme="UNIVERSE", value="northwind"))
    texts = {"issuer.pdf": "Acme Power annual report 2025\f\nAcme Power\nour largest customer, Northwind Grid Holdings",
             "tie.pdf": "Acme Power report\f\ncustomer Northwind Grid Holdings"}
    # the text is fixed here: a layout-aware parser (docling, in CI) may break up lines of a drawn test PDF
    monkeypatch.setattr(uploads, "parse_file_to_text_with_pages", lambda path: (
        texts[path.name].replace("\f", ""), [0, texts[path.name].index("\f")], []))
    cid = env.chat()
    assert env.ready(cid, "issuer.pdf")["detected_company_id"] == "acme"
    assert env.ready(cid, "tie.pdf")["detected_company_id"] == "northwind"  # a tie goes to the longer name


def test_an_upload_is_searched_only_by_its_own_chat_and_never_filed_under_a_company(env):
    a = env.chat()
    uid = env.ready(a, "acme-report.pdf", pdf(f"Annual report {LEI}", CAPEX))["id"]
    b = env.chat([{"kind": "company", "ref": "acme"}])
    out_b = env.ask(b)
    assert not [s for s in out_b["sources"] if s["kind"] == "upload"]
    assert [x["text"] for x in out_b["answer"]["sentences"]] == ["I found no reports or saved data in this chat's scope."]
    out_a = env.ask(a)
    source = next(s for s in out_a["sources"] if s["kind"] == "upload")
    assert (source["upload_id"], source["company_name"], source["filename"]) == (uid, "Acme Power", "acme-report.pdf")
    assert out_a["answer"]["check"]["found"] == 1
    assert not (env.tmp_path / "documents" / "acme").exists()
    with transaction() as s:
        rows = s.execute(select(DocumentChunkModel.doc_id, DocumentChunkModel.company_id)
                         .where(DocumentChunkModel.doc_id == f"desk_upload_{uid}")).all()
    assert rows and {tuple(r) for r in rows} == {(f"desk_upload_{uid}", f"desk_chat_{a}")}


def test_saving_files_the_report_under_its_company_and_keeps_the_chat_copy(env):
    cid = env.chat()
    uid = env.ready(cid, "acme-report.pdf", pdf(f"Annual report {LEI}"))["id"]
    r = env.client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={})
    assert r.status_code == 200
    assert (r.json()["saved_company_id"], r.json()["saved_company_name"]) == ("acme", "Acme Power") and r.json()["saved_at"]
    filed = env.tmp_path / "documents" / "acme" / "other" / "acme-report.pdf"
    assert filed.read_bytes() == (env.tmp_path / "uploads" / str(cid) / str(uid) / "acme-report.pdf").read_bytes()
    assert env.client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={}).json()["detail"] == "Already saved."


def test_saving_identical_bytes_again_writes_no_second_file(env):
    old = env.tmp_path / "documents" / "acme" / "other"
    old.mkdir(parents=True)
    data = pdf(f"Annual report {LEI}")
    (old / "old.pdf").write_bytes(data)
    cid = env.chat()
    uid = env.ready(cid, "again.pdf", data)["id"]
    assert env.client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={}).status_code == 200
    assert [p.name for p in old.iterdir()] == ["old.pdf"]


def test_save_asks_for_a_company_when_none_was_found_and_refuses_an_unknown_one(env):
    cid = env.chat()
    uid = env.ready(cid)["id"]
    save = lambda body: env.client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json=body)  # noqa: E731
    assert (save({}).status_code, save({}).json()["detail"]) == (422, "Pick the company to save this report under.")
    assert save({"company_id": "nope"}).json()["detail"] == "Unknown company: nope"
    r = save({"company_id": "ACME"})  # matched case-insensitively, stored in the key's own spelling
    assert (r.status_code, r.json()["saved_company_id"]) == (200, "acme")


def test_save_waits_for_a_reading_upload(env):
    cid = env.chat()
    with transaction() as s:
        row = m.DeskUpload(chat_id=cid, owner_id="alice", filename="r.pdf", stored_path="x", size_bytes=1, sha256="s")
        s.add(row)
        s.flush()
        uid = row.id
    r = env.client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={"company_id": "acme"})
    assert (r.status_code, r.json()["detail"]) == (409, "The upload is still being read.")


def test_an_encrypted_pdf_fails_with_the_intake_reason(env):
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf("Annual report"))))
    writer.encrypt(user_password="secret")
    buf = io.BytesIO()
    writer.write(buf)
    cid = env.chat()
    row = env.ready(cid, data=buf.getvalue())
    assert (row["status"], row["error"]) == ("failed", "password protected")


def test_a_docx_and_an_xlsx_are_accepted_by_type(env, monkeypatch):
    monkeypatch.setattr(uploads, "parse_file_to_text_with_pages", lambda path: (f"Acme Power {path.suffix}", [], []))
    cid = env.chat()
    rows = [env.ready(cid, f"r{ext}", zip_bytes()) for ext in (".docx", ".xlsx")]
    assert [r["status"] for r in rows] == ["ready", "ready"]


def test_a_parse_failure_fails_the_upload(env, monkeypatch):
    def broken(path):
        raise ValueError("boom")

    monkeypatch.setattr(uploads, "parse_file_to_text_with_pages", broken)
    cid = env.chat()
    row = env.ready(cid)
    assert (row["status"], row["error"]) == ("failed", "The file could not be read.")


def test_an_index_failure_fails_the_upload(env, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("no index")

    monkeypatch.setattr(uploads, "index_documents", broken)
    row = env.ready(env.chat())
    assert (row["status"], row["error"]) == ("failed", "The file could not be indexed.")


def test_at_most_two_uploads_are_read_at_once(env, monkeypatch):
    live, peak, lock = 0, 0, threading.Lock()
    real = uploads.parse_file_to_text_with_pages

    def counting(path):
        nonlocal live, peak
        with lock:
            live += 1
            peak = max(peak, live)
        time.sleep(0.3)
        with lock:
            live -= 1
        return real(path)

    monkeypatch.setattr(uploads, "parse_file_to_text_with_pages", counting)
    cid = env.chat()
    ids = [env.upload(cid, f"{i}.pdf", pdf(f"Report {i}")).json()["id"] for i in range(4)]
    assert [env.settled(cid, i)["status"] for i in ids] == ["ready"] * 4
    assert peak == 2


def test_a_given_up_upload_stays_failed_when_its_reader_finishes(env, monkeypatch):  # AC-56
    real = uploads.parse_file_to_text_with_pages

    def given_up_meanwhile(path):
        with transaction() as s:
            ids = list(s.scalars(select(m.DeskUpload.id).where(m.DeskUpload.status == "reading")))
        for upload_id in ids:
            uploads.fail_reading(upload_id)  # the `desk_upload` kind's on_fail
        return real(path)

    monkeypatch.setattr(uploads, "parse_file_to_text_with_pages", given_up_meanwhile)
    row = env.ready(env.chat())
    assert (row["status"], row["error"]) == ("failed", "Reading stopped. Upload the file again.")


def test_a_given_up_upload_that_is_already_ready_stays_ready(env):  # AC-57
    row = env.ready(env.chat())
    uploads.fail_reading(row["id"])
    with transaction() as s:
        assert s.get(m.DeskUpload, row["id"]).status == "ready"


def test_the_sweep_fails_old_reading_uploads_that_no_job_names(env, pg, monkeypatch):  # AC-56
    monkeypatch.setenv("ARP_JOBS_IN_PROCESS", "false")  # the queued job stays queued: nothing runs it and fails the upload first
    get_settings.cache_clear()
    cid = env.chat()
    now = datetime.now(UTC)
    with transaction() as s:
        rows = [m.DeskUpload(chat_id=cid, owner_id="alice", filename=f"{age}.pdf", stored_path="x", size_bytes=1, sha256="s",
                             created_at=now - timedelta(minutes=age)) for age in (6, 4, 7)]
        s.add_all(rows)
        s.flush()
        old, fresh, owned = (r.id for r in rows)
    enqueue(pg, "desk_upload", {"upload_id": owned})
    assert uploads.sweep(pg) == 1
    state = {u["id"]: u for u in env.listed(cid)}
    assert (state[old]["status"], state[old]["error"]) == ("failed", "Reading stopped. Upload the file again.")
    assert state[fresh]["status"] == state[owned]["status"] == "reading"


def test_scope_takes_an_upload_of_this_chat_only(env):
    a, b = env.chat(), env.chat()
    uid = env.ready(a)["id"]
    r = env.client.put(f"/api/desk/chats/{b}/scope", json={"items": [{"kind": "upload", "ref": str(uid)}]})
    assert (r.status_code, r.json()["detail"]) == (422, f"Unknown upload: {uid}")
    ok = env.client.put(f"/api/desk/chats/{a}/scope", json={"items": [{"kind": "upload", "ref": str(uid)}]})
    assert ok.json()["scope"] == [{"kind": "upload", "ref": str(uid), "label": "a.pdf"}]


def test_upload_scope_items_do_not_count_toward_the_50_item_limit(env):
    cid = env.chat()
    uid = env.ready(cid)["id"]
    items = [{"kind": "company", "ref": "acme"}] + [{"kind": "upload", "ref": str(uid)}]
    assert env.client.put(f"/api/desk/chats/{cid}/scope", json={"items": items}).status_code == 200


def _expired(env, days):
    cid = env.chat()
    uid = env.ready(cid, "r.pdf", pdf(f"Report {days} {CAPEX}"))["id"]
    env.age(uid, days)
    return cid, uid


def _gone(env, cid, uid) -> bool:
    with transaction() as s:
        rows = s.scalar(select(func.count(m.DeskUpload.id)).where(m.DeskUpload.id == uid))
        chunks = s.scalar(select(func.count(DocumentChunkModel.chunk_id)).where(DocumentChunkModel.doc_id == f"desk_upload_{uid}"))
        scope = s.scalar(select(func.count(m.DeskScope.id)).where(m.DeskScope.kind == "upload", m.DeskScope.ref == str(uid)))
    return not (rows or chunks or scope or (env.tmp_path / "uploads" / str(cid)).exists())


def cleanup(*args):
    from arp.cli import app as cli

    result = CliRunner().invoke(cli, ["retention", "cleanup", *args])
    assert result.exit_code == 0, result.output
    return result.output.splitlines()


def test_cleanup_deletes_unsaved_uploads_past_30_days_and_keeps_younger_and_saved_ones(env):
    old_chat, old = _expired(env, 31)
    young_chat, young = _expired(env, 29)
    saved_chat, saved = _expired(env, 40)
    assert env.client.post(f"/api/desk/chats/{saved_chat}/uploads/{saved}/save", json={"company_id": "acme"}).status_code == 200
    assert cleanup() == [f"would delete: desk upload {old}", "would delete 1, held 0, kept 0"]
    assert not _gone(env, old_chat, old)
    out = cleanup("--apply")
    assert f"deleted: desk upload {old}" in out and not [line for line in out if line.endswith((f"upload {young}", f"upload {saved}"))]
    assert _gone(env, old_chat, old) and not _gone(env, young_chat, young) and not _gone(env, saved_chat, saved)
    assert (env.tmp_path / "documents" / "acme" / "other" / "r.pdf").is_file()


def test_the_worker_retention_loop_also_expires_uploads(env):
    from arp.worker.clocks import CLOCKS, run_clock

    cid, uid = _expired(env, 31)

    async def one_pass():
        [clock] = [c for c in CLOCKS if c.name == "desk upload retention"]
        task = asyncio.create_task(run_clock(clock._replace(seconds=0.01), get_settings()))
        await asyncio.sleep(1.0)
        task.cancel()

    asyncio.run(one_pass())
    assert _gone(env, cid, uid)


def test_registry_companies_without_data_are_listed_only_when_asked_for(env):
    docs = env.tmp_path / "documents"  # entries that are no registry company are never offered
    (docs / "stray-co").mkdir(parents=True)
    (docs / ".gitkeep").write_text("")
    listed = env.client.get("/api/desk/companies?q=acme&registry=true").json()
    assert [(c["company_id"], c["name"], c["reports"]) for c in listed["items"]] == [("acme-short", "Acme", 0), ("acme", "Acme Power", 0)]
    assert env.client.get("/api/desk/companies?q=acme").json()["total"] == 0
    assert env.client.get("/api/desk/companies?q=nothing-like-it&registry=true").json()["total"] == 0
    assert env.client.get("/api/desk/companies?q=&registry=true").json()["total"] == 2


# --- the parser label an upload is indexed under (spec evidence-reindex, D3) ------------------------------------------


def _label(upload_id):
    with transaction() as s:
        return s.scalar(select(m.DeskUpload.parser_version).where(m.DeskUpload.id == upload_id))


def _chunk_rows(upload_id):
    with transaction() as s:
        return s.execute(select(DocumentChunkModel.parser_version, DocumentChunkModel.section_id)
                         .where(DocumentChunkModel.doc_id == f"{uploads.DOC_PREFIX}{upload_id}")).all()


def test_an_upload_keeps_the_parser_label_it_was_read_with_when_the_label_flips(env, monkeypatch):  # AC-31..33
    monkeypatch.setattr(uploads, "parser_version", lambda: "docling=2.1")
    cid = env.chat()
    upload_id = env.ready(cid)["id"]
    assert _label(upload_id) == "docling=2.1"  # AC-31
    before = _chunk_rows(upload_id)
    monkeypatch.setattr(uploads, "parser_version", lambda: "pypdf")  # the compute service went into cooldown
    assert env.ask(cid)["status"] != "running"
    assert _chunk_rows(upload_id) == before  # AC-32: nothing indexed again
    assert {version for version, _ in _chunk_rows(upload_id)} == {"docling=2.1"}  # AC-33


def test_an_upload_read_before_the_label_was_stored_takes_the_current_one(env, monkeypatch):  # AC-35
    cid = env.chat()
    upload_id = env.ready(cid)["id"]
    with transaction() as s:
        s.execute(update(m.DeskUpload).where(m.DeskUpload.id == upload_id).values(parser_version=None))
    monkeypatch.setattr(uploads, "parser_version", lambda: "pypdf")
    env.ask(cid)
    assert _label(upload_id) == "pypdf"


def test_deleting_an_upload_deletes_its_index_state_row(env):  # AC-36
    cid = env.chat()
    upload_id = env.ready(cid)["id"]
    doc_id = f"{uploads.DOC_PREFIX}{upload_id}"
    with transaction() as s:
        assert s.scalar(select(func.count()).select_from(DocumentIndexStateModel).where(DocumentIndexStateModel.doc_id == doc_id)) == 1
    uploads._delete_upload(get_settings(), upload_id)
    with transaction() as s:
        assert s.scalar(select(func.count()).select_from(DocumentIndexStateModel).where(DocumentIndexStateModel.doc_id == doc_id)) == 0
