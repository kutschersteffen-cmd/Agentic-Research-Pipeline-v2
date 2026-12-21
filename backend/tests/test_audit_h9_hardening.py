"""Audit 2026-12-20, bundle H9: runtime hardening (B3-03, B3-06, B3-07, B3-08, B3-10, B3-11, B3-15, F4-16, ask threads)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from arp.api import security_headers
from arp.api.deps import settings_dep
from arp.api.inline_file import inline_headers
from arp.api.main import app, mount_frontend
from arp.config import Settings

REPO = Path(__file__).resolve().parents[2]


# --- B3-03 / B3-11: security headers when the API serves the frontend --------------------------------------------


def test_the_served_frontend_carries_the_security_headers(tmp_path):
    (tmp_path / "index.html").write_text("<p>hi</p>")
    served = FastAPI()
    served.get("/api/thing")(lambda: PlainTextResponse("x"))
    mount_frontend(served, tmp_path)
    c = TestClient(served)
    page = c.get("/")
    assert {k: page.headers.get(k) for k in security_headers.HEADERS} == security_headers.HEADERS
    assert "Content-Security-Policy" not in c.get("/api/thing").headers  # API answers set their own


def test_without_a_frontend_nothing_is_added():
    plain = FastAPI()
    mount_frontend(plain, None)
    plain.get("/x")(lambda: PlainTextResponse("x"))
    assert "Content-Security-Policy" not in TestClient(plain).get("/x").headers


def test_nginx_and_the_api_send_the_same_policy():
    conf = (REPO / "frontend" / "nginx.conf").read_text()
    assert re.search(r'set \$csp "([^"]*)";', conf).group(1) == security_headers.CSP


def test_the_policy_allows_no_third_party_host():
    assert "http" not in security_headers.CSP and "jsdelivr" not in (REPO / "frontend" / "nginx.conf").read_text()


# --- B3-07: files answered inline ------------------------------------------------------------------------------------


def test_inline_files_are_not_sniffed_and_only_pdfs_are_unsandboxed():
    assert inline_headers("application/pdf", 'inline; filename="a.pdf"') == {
        "X-Content-Type-Options": "nosniff", "Content-Disposition": 'inline; filename="a.pdf"'}
    assert inline_headers("text/html")["Content-Security-Policy"] == "sandbox"
    assert inline_headers("image/svg+xml")["X-Content-Type-Options"] == "nosniff"


# --- B3-06: fetch a source ---------------------------------------------------------------------------------------------


@pytest.fixture
def signed_in(tmp_path):
    users = tmp_path / "users.json"
    rows = [{"token": "tv" * 12, "user_id": "u_v", "name": "V", "role": "viewer"},
            {"token": "ta" * 12, "user_id": "u_a", "name": "A", "role": "analyst"}]
    users.write_text(json.dumps({"users": rows}))
    app.dependency_overrides.clear()  # an autouse fixture signs everyone in
    app.dependency_overrides[settings_dep] = lambda: Settings(
        auth_mode="local", users_file=users, sandbox_shared_secret="s", cache_dir=tmp_path / "cache")
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_inspecting_a_source_needs_an_analyst_and_comes_back_sandboxed(signed_in, monkeypatch):
    async def fetched(url, user_agent, cache_dir):
        return b"<script>alert(1)</script>", "text/html"

    monkeypatch.setattr("arp.api.routers.taxonomies.fetch_source_original", fetched)
    url = "/api/taxonomies/sources/inspect?url=https://example.org/a"
    assert signed_in.get(url, headers={"Authorization": "Bearer " + "tv" * 12}).status_code == 403
    r = signed_in.get(url, headers={"Authorization": "Bearer " + "ta" * 12})
    assert r.status_code == 200
    assert (r.headers["content-security-policy"], r.headers["x-content-type-options"]) == ("sandbox", "nosniff")


# --- B3-08: the example tokens ------------------------------------------------------------------------------------


def _users_file(tmp_path, token):
    f = tmp_path / "users.json"
    f.write_text(json.dumps({"users": [{"token": token, "user_id": "u1", "name": "U", "role": "approver"}]}))
    return f


@pytest.mark.parametrize("token", ["change-me-approver", "Change-Me-X" + "a" * 30])
def test_a_users_file_with_an_example_token_is_refused(tmp_path, token):
    from arp.api.auth import _read_users
    from arp.core.errors import NotConfigured

    with pytest.raises(NotConfigured, match="example.json") as exc:
        _read_users(_users_file(tmp_path, token))
    assert token not in str(exc.value)  # the message ends up in logs


def test_start_up_refuses_short_tokens_but_loading_accepts_them(tmp_path):
    from arp.api.auth import _read_users, check_token_strength
    from arp.core.errors import NotConfigured

    short = _read_users(_users_file(tmp_path, "tv"))  # tests and tools sign in with short tokens
    with pytest.raises(NotConfigured, match="u1"):
        check_token_strength(short, tmp_path / "users.json")
    check_token_strength(_read_users(_users_file(tmp_path, "x" * 48)), tmp_path / "users.json")


def test_start_up_accepts_the_test_users_file():
    from arp.api.auth import check_token_strength, load_users

    path = Path(__file__).resolve().parents[2] / "config" / "users.e2e.json"  # e2e_stack.sh and the Journeys job run local mode on it
    check_token_strength(load_users(path), path)


# --- B3-10: a gcloud access token is masked in traces -----------------------------------------------------------


def test_a_google_access_token_is_masked():
    from arp.core.secrets_mask import mask_secrets

    assert mask_secrets("key ya29.a0AfH6SMB-" + "x" * 40 + " end") == "key *** end"


# --- B3-09 / B3-04: dev mode is announced, the launcher binds to loopback -------------------------------------------


def test_dev_mode_says_what_it_does_at_start_up():
    from arp.api.main import DEV_MODE_WARNING

    assert "approver with every grant" in DEV_MODE_WARNING and "ARP_AUTH_MODE=local" in DEV_MODE_WARNING


def test_the_launcher_binds_to_loopback_unless_told_otherwise():
    script = (REPO / "scripts" / "launch_jupyter.sh").read_text()
    assert "bind_host=${ARP_LAUNCH_BIND_HOST:-127.0.0.1}" in script and '--host "$bind_host"' in script
    assert "--host 0.0.0.0" not in script


def test_api_documentation_pages_keep_their_own_script_sources(tmp_path):
    (tmp_path / "index.html").write_text("<p>hi</p>")
    served = FastAPI()
    mount_frontend(served, tmp_path)
    c = TestClient(served)
    assert "Content-Security-Policy" in c.get("/").headers
    assert "Content-Security-Policy" not in c.get("/docs").headers
