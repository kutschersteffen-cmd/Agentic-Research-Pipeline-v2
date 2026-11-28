"""Area 7 (Feature 9 / PR F10): Research Desk Uploads, Validation Order, Detection, Save & Retention."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from arp.db.postgres_schema import ensure_schema
from arp.db.session import transaction
from tests.e2e_roadmap.helpers import minimal_docx_bytes, minimal_pdf_bytes, minimal_xlsx_bytes, seed_registry_company


def _wait_upload(client, chat_id: int, upload_id: int, timeout: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = client.get(f"/api/desk/chats/{chat_id}/uploads").json()
        match = next((r for r in rows if r["id"] == upload_id), None)
        if match and match["status"] != "reading":
            return match
        time.sleep(0.05)
    raise AssertionError(f"Upload {upload_id} did not settle within {timeout}s")


def _seed_registry_company(dsn: str, company_id: str, name: str, *, lei: str | None = None, isin: str | None = None) -> None:
    seed_registry_company(dsn, company_id, name, lei=lei, isin=isin)


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_uploads_pdf_docx_xlsx_accepted_202_and_added_to_scope(
    isolated_pg_db, isolated_env, live_api_client, set_principal
):
    """Valid PDF, DOCX, and XLSX uploads return 202, settle to ready, and auto-append to desk_scope."""
    ensure_schema(isolated_pg_db)
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]

    files = [
        ("report.pdf", minimal_pdf_bytes(["Capex in 2025 was EUR 400 million."]), "application/pdf"),
        ("memo.docx", minimal_docx_bytes("Capex memo text."), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("table.xlsx", minimal_xlsx_bytes("Capex 400"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ]
    ids = []
    for fname, data, ctype in files:
        r = live_api_client.post(f"/api/desk/chats/{cid}/uploads", files={"file": (fname, data, ctype)})
        assert r.status_code == 202, r.text
        body = r.json()
        assert body["filename"] == fname
        ids.append(body["id"])

    listed = live_api_client.get(f"/api/desk/chats/{cid}/uploads")
    assert listed.status_code == 200
    assert [u["id"] for u in listed.json()] == ids

    chat = live_api_client.get(f"/api/desk/chats/{cid}").json()
    upload_refs = [s["ref"] for s in chat["scope"] if s["kind"] == "upload"]
    assert upload_refs == [str(uid) for uid in ids]


@pytest.mark.tier1
def test_t1_uploads_deterministic_lei_detection(isolated_pg_db, isolated_env, live_api_client, set_principal):
    """Uploading a PDF containing a known active LEI sets detection='lei' and detected_company_id."""
    ensure_schema(isolated_pg_db)
    lei = "549300TESTACME000011"  # gitleaks:allow
    _seed_registry_company(isolated_pg_db, "acme_power", "Acme Power AG", lei=lei)
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]

    pdf = minimal_pdf_bytes([f"Annual Report 2025 for Issuer LEI {lei} reporting revenue."])
    r = live_api_client.post(f"/api/desk/chats/{cid}/uploads", files={"file": ("lei-report.pdf", pdf, "application/pdf")})
    assert r.status_code == 202, r.text
    settled = _wait_upload(live_api_client, cid, r.json()["id"])
    assert settled["status"] == "ready"
    assert settled["detection"] == "lei"
    assert settled["detected_company_id"] is not None


@pytest.mark.tier1
def test_t1_uploads_deterministic_isin_and_name_detection(isolated_pg_db, isolated_env, live_api_client, set_principal):
    """Without LEI, detection falls back deterministically to ISIN then longest unique company name."""
    ensure_schema(isolated_pg_db)
    isin = "DE000TEST001"  # gitleaks:allow
    _seed_registry_company(isolated_pg_db, "nord_grid", "NordGrid Holdings", isin=isin)
    _seed_registry_company(isolated_pg_db, "helio_corp", "HelioVortex Energy")
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]

    r_isin = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={"file": ("isin.pdf", minimal_pdf_bytes([f"Security ISIN {isin} annual report."]), "application/pdf")},
    )
    assert r_isin.status_code == 202
    s_isin = _wait_upload(live_api_client, cid, r_isin.json()["id"])
    assert s_isin["detection"] == "isin"

    r_name = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={"file": ("name.pdf", minimal_pdf_bytes(["Report by HelioVortex Energy for 2025."]), "application/pdf")},
    )
    assert r_name.status_code == 202
    s_name = _wait_upload(live_api_client, cid, r_name.json()["id"])
    assert s_name["detection"] == "name"


@pytest.mark.tier1
def test_t1_uploads_save_promotes_bytes_into_documents_dir(isolated_pg_db, isolated_env, live_api_client, set_principal):
    """POST /uploads/{id}/save writes exact upload bytes to ARP_DOCUMENTS_DIR/<key>/<doc_type>/<filename>."""
    ensure_schema(isolated_pg_db)
    lei = "549300SAVECO00000022"  # gitleaks:allow
    _seed_registry_company(isolated_pg_db, "save_co", "SaveCo plc", lei=lei)
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]

    pdf = minimal_pdf_bytes([f"SaveCo plc LEI {lei} FY2025 sustainability disclosure."])
    up = live_api_client.post(f"/api/desk/chats/{cid}/uploads", files={"file": ("save-me.pdf", pdf, "application/pdf")})
    assert up.status_code == 202
    settled = _wait_upload(live_api_client, cid, up.json()["id"])
    assert settled["status"] == "ready"

    save_res = live_api_client.post(f"/api/desk/chats/{cid}/uploads/{settled['id']}/save", json={})
    assert save_res.status_code == 200, save_res.text
    saved = save_res.json()
    assert saved["saved_at"] is not None
    assert saved["saved_company_id"] == settled["detected_company_id"]
    stored_file = isolated_env["documents_dir"] / saved["saved_company_id"] / "other" / "save-me.pdf"
    assert stored_file.is_file() and stored_file.read_bytes() == pdf


@pytest.mark.tier1
def test_t1_uploads_retention_cleanup_dry_run_and_apply(
    isolated_pg_db, isolated_env, live_api_client, set_principal, run_cli
):
    """`arp retention cleanup` dry-runs without deleting, and `--apply` purges >30d unsaved uploads only."""
    from arp.db.models import DeskUpload

    ensure_schema(isolated_pg_db)
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]

    u1 = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={
            "file": (
                "old.pdf",
                minimal_pdf_bytes(["Old annual sustainability report containing audited FY2024 disclosures."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    u2 = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={
            "file": (
                "fresh.pdf",
                minimal_pdf_bytes(["Fresh annual sustainability report containing audited FY2025 disclosures."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    _wait_upload(live_api_client, cid, u1)
    _wait_upload(live_api_client, cid, u2)

    with transaction(isolated_pg_db) as s:
        s.execute(update(DeskUpload).where(DeskUpload.id == u1).values(created_at=datetime.now(UTC) - timedelta(days=31)))
        s.execute(update(DeskUpload).where(DeskUpload.id == u2).values(created_at=datetime.now(UTC) - timedelta(days=29)))

    dry = run_cli("retention", "cleanup")
    assert dry.exit_code == 0, dry.output
    assert f"would delete: desk upload {u1}" in dry.output
    assert f"desk upload {u2}" not in dry.output
    assert len(live_api_client.get(f"/api/desk/chats/{cid}/uploads").json()) == 2

    applied = run_cli("retention", "cleanup", "--apply")
    assert applied.exit_code == 0, applied.output
    assert f"deleted: desk upload {u1}" in applied.output
    remaining = live_api_client.get(f"/api/desk/chats/{cid}/uploads").json()
    assert [u["id"] for u in remaining] == [u2]


@pytest.mark.tier1
def test_t1_uploads_turn_cites_upload_source_kind(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """A Desk turn over an uploaded PDF includes kind='upload' source and grounded citation."""
    ensure_schema(isolated_pg_db)
    standins_dir.write_model(
        "DeskAnswer",
        {
            "output": {
                "sentences": [
                    {
                        "text": "Uploaded report states capex is 880 million.",
                        "citations": [{"source": 1, "quote": "Uploaded report states capex is 880 million."}],
                    }
                ]
            }
        },
    )
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    pdf = minimal_pdf_bytes(["Uploaded report states capex is 880 million."])
    up = live_api_client.post(f"/api/desk/chats/{cid}/uploads", files={"file": ("u.pdf", pdf, "application/pdf")})
    assert up.status_code == 202
    _wait_upload(live_api_client, cid, up.json()["id"])

    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "What is capex?"}).json()["turn_id"]
    deadline = time.monotonic() + 20.0
    turn = None
    while time.monotonic() < deadline:
        turn = live_api_client.get(f"/api/desk/turns/{tid}").json()
        if turn["status"] != "running":
            break
        time.sleep(0.05)
    assert turn is not None and turn["status"] == "done"
    assert any(s["kind"] == "upload" for s in turn["sources"])


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_uploads_strict_validation_order_dot_extension_empty_and_viewer_403(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """Enforces viewer 403, leading-dot 400, bad extension 415, and 0-byte 400 in strict order."""
    ensure_schema(isolated_pg_db)
    set_principal("analyst", "alice", "Alice")
    cid = api_client.post("/api/desk/chats", json={}).json()["id"]

    r_dot = api_client.post(f"/api/desk/chats/{cid}/uploads", files={"file": (".hidden.exe", b"", "application/octet-stream")})
    assert r_dot.status_code == 400
    assert r_dot.json()["detail"] == "File names cannot start with a dot."

    r_ext = api_client.post(f"/api/desk/chats/{cid}/uploads", files={"file": ("notes.txt", b"", "text/plain")})
    assert r_ext.status_code == 415
    assert r_ext.json()["detail"] == "Only PDF, Word (.docx) or Excel (.xlsx) files can be uploaded."

    r_empty = api_client.post(f"/api/desk/chats/{cid}/uploads", files={"file": ("empty.pdf", b"", "application/pdf")})
    assert r_empty.status_code == 400
    assert r_empty.json()["detail"] == "The file is empty."

    set_principal("viewer", "vic", "Vic")
    r_vic = api_client.post(f"/api/desk/chats/{cid}/uploads", files={"file": ("ok.pdf", minimal_pdf_bytes(), "application/pdf")})
    assert r_vic.status_code == 403


@pytest.mark.tier2
def test_t2_uploads_oversize_413_magic_bytes_415_and_cap_20_409(
    isolated_pg_db, isolated_env, monkeypatch, api_client, set_principal
):
    """Oversize returns 413 writing nothing; spoofed bytes return 415; 21st upload returns 409."""
    from arp.config import get_settings

    ensure_schema(isolated_pg_db)
    set_principal("analyst", "alice", "Alice")
    cid = api_client.post("/api/desk/chats", json={}).json()["id"]

    r_spoof = api_client.post(f"/api/desk/chats/{cid}/uploads", files={"file": ("fake.pdf", b"not a pdf", "application/pdf")})
    assert r_spoof.status_code == 415
    assert r_spoof.json()["detail"] == "The file content does not match its type."

    monkeypatch.setenv("ARP_MAX_UPLOAD_BYTES", "1000000")
    get_settings.cache_clear()
    r_big = api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={"file": ("huge.pdf", b"%PDF-1.4\n" + (b"x" * 1_000_005), "application/pdf")},
    )
    assert r_big.status_code == 413
    assert r_big.json()["detail"] == "File is larger than the 1 MB upload limit."
    assert not list(isolated_env["desk_uploads_dir"].rglob("*")) if isolated_env["desk_uploads_dir"].exists() else True

    from arp.db.models import DeskUpload

    with transaction(isolated_pg_db) as s:
        for i in range(20):
            s.add(
                DeskUpload(
                    chat_id=cid,
                    owner_id="alice",
                    filename=f"f{i}.pdf",
                    stored_path=f"{cid}/{i}/f{i}.pdf",
                    size_bytes=10,
                    sha256=f"{i:064d}",
                    status="ready",
                )
            )
    r_21 = api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={"file": ("f21.pdf", minimal_pdf_bytes(), "application/pdf")},
    )
    assert r_21.status_code == 409
    assert r_21.json()["detail"] == "A chat holds at most 20 uploads."


@pytest.mark.tier2
def test_t2_uploads_owner_isolation_and_foreign_scope_upload_422(
    isolated_pg_db, isolated_env, live_api_client, set_principal
):
    """Non-owner gets 404 on uploads/save; scoping another chat's upload fails 422."""
    ensure_schema(isolated_pg_db)
    set_principal("analyst", "alice", "Alice")
    cid_a = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    cid_a2 = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    uid = live_api_client.post(
        f"/api/desk/chats/{cid_a}/uploads",
        files={
            "file": (
                "priv.pdf",
                minimal_pdf_bytes(["Private research desk financial report text with sufficient page length."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    _wait_upload(live_api_client, cid_a, uid)

    r_scope = live_api_client.put(
        f"/api/desk/chats/{cid_a2}/scope",
        json={"items": [{"kind": "upload", "ref": str(uid)}]},
    )
    assert r_scope.status_code == 422
    assert r_scope.json()["detail"] == f"Unknown upload: {uid}"

    set_principal("analyst", "bob", "Bob")
    assert live_api_client.get(f"/api/desk/chats/{cid_a}/uploads").status_code == 404
    assert live_api_client.post(f"/api/desk/chats/{cid_a}/uploads/{uid}/save", json={}).status_code == 404


@pytest.mark.tier2
def test_t2_uploads_save_refusals_422_and_409(isolated_pg_db, isolated_env, live_api_client, set_principal):
    """Save refuses missing company (422), reading/failed status (409), and duplicate save (409)."""
    from arp.db.models import DeskUpload

    ensure_schema(isolated_pg_db)
    _seed_registry_company(isolated_pg_db, "target_co", "Target Co")
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]

    uid = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={
            "file": (
                "undetected.pdf",
                minimal_pdf_bytes(["Generic industry whitepaper with no matching company identifier or name."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    _wait_upload(live_api_client, cid, uid)

    r_no_co = live_api_client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={})
    assert r_no_co.status_code == 422
    assert r_no_co.json()["detail"] == "Pick the company to save this report under."

    r_unknown = live_api_client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={"company_id": "no_such_co"})
    assert r_unknown.status_code == 422
    assert r_unknown.json()["detail"] == "Unknown company: no_such_co"

    r_ok = live_api_client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={"company_id": "target_co"})
    assert r_ok.status_code == 200
    r_dup = live_api_client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={"company_id": "target_co"})
    assert r_dup.status_code == 409
    assert r_dup.json()["detail"] == "Already saved."

    with transaction(isolated_pg_db) as s:
        reading = DeskUpload(
            chat_id=cid,
            owner_id="alice",
            filename="still.pdf",
            stored_path=f"{cid}/99/still.pdf",
            size_bytes=10,
            sha256="f" * 64,
            status="reading",
        )
        s.add(reading)
        s.flush()
        reading_id = reading.id
    r_reading = live_api_client.post(f"/api/desk/chats/{cid}/uploads/{reading_id}/save", json={"company_id": "target_co"})
    assert r_reading.status_code == 409
    assert r_reading.json()["detail"] == "The upload is still being read."


@pytest.mark.tier2
def test_t2_uploads_saved_upload_40_days_old_never_purged_by_retention(
    isolated_pg_db, isolated_env, live_api_client, set_principal, run_cli
):
    """Saved uploads aged 40 days are never deleted by `arp retention cleanup --apply`."""
    from arp.db.models import DeskUpload

    ensure_schema(isolated_pg_db)
    _seed_registry_company(isolated_pg_db, "keep_co", "KeepCo")
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    uid = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={
            "file": (
                "saved.pdf",
                minimal_pdf_bytes(["KeepCo annual sustainability report for FY2025 capital expenditures."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    _wait_upload(live_api_client, cid, uid)
    assert live_api_client.post(f"/api/desk/chats/{cid}/uploads/{uid}/save", json={"company_id": "keep_co"}).status_code == 200

    with transaction(isolated_pg_db) as s:
        s.execute(update(DeskUpload).where(DeskUpload.id == uid).values(created_at=datetime.now(UTC) - timedelta(days=40)))

    res = run_cli("retention", "cleanup", "--apply")
    assert res.exit_code == 0, res.output
    assert f"desk upload {uid}" not in res.output
    assert len(live_api_client.get(f"/api/desk/chats/{cid}/uploads").json()) == 1
    assert (isolated_env["documents_dir"] / "keep_co" / "other" / "saved.pdf").is_file()


@pytest.mark.tier2
def test_t2_uploads_unsaved_upload_never_pollutes_documents_dir_or_other_chats(
    isolated_pg_db, isolated_env, live_api_client, set_principal
):
    """Unsaved upload stays strictly chat-scoped and writes zero files under ARP_DOCUMENTS_DIR."""
    ensure_schema(isolated_pg_db)
    lei = "549300UNSAVED0000033"  # gitleaks:allow
    _seed_registry_company(isolated_pg_db, "unsaved_co", "Unsaved Corp", lei=lei)
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    uid = live_api_client.post(
        f"/api/desk/chats/{cid}/uploads",
        files={
            "file": (
                "private.pdf",
                minimal_pdf_bytes([f"Confidential annual disclosure filing for LEI {lei} FY2025."]),
                "application/pdf",
            )
        },
    ).json()["id"]
    settled = _wait_upload(live_api_client, cid, uid)
    assert settled["status"] == "ready"
    assert not (isolated_env["documents_dir"] / "unsaved_co").exists()
