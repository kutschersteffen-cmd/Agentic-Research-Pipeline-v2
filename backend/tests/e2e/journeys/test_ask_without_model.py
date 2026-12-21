"""Ask ARP with no model at all (F4-10): a question the deterministic fast route answers must not need a model client.

A second API process on :8011 runs on the same database with no stand-ins and no model key; the first one (the stack)
answers with the stand-ins, so it cannot show this. API only, no browser.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from tests.e2e.journeys.harness import TOKEN, URL

pytestmark = [pytest.mark.journey, pytest.mark.skipif(not URL, reason="ARP_JOURNEY_URL not set")]
PORT = 8011


@pytest.fixture
def api_without_model():
    env = {k: v for k, v in os.environ.items() if k != "ARP_STANDINS_DIR" and "API_KEY" not in k and "GEMINI" not in k}
    backend = Path(__file__).resolve().parents[3]
    env.setdefault("ARP_USERS_FILE", str(backend.parent / "config" / "users.e2e.json"))  # as e2e_stack.sh does
    secret = Path(os.environ.get("TMPDIR", "/tmp")) / "arp-e2e" / "sandbox_secret"  # auth mode local needs one (e2e_stack.sh wrote it)
    if secret.is_file():
        env.setdefault("ARP_SANDBOX_SHARED_SECRET", secret.read_text())
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "arp.api.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=backend, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(90):
            try:
                if httpx.get(f"http://127.0.0.1:{PORT}/api/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(1)
        else:
            pytest.fail("the API without a model did not start")
        yield f"http://127.0.0.1:{PORT}"
    finally:
        proc.terminate()
        proc.wait(timeout=20)


def test_fast_route_question_needs_no_model(api_without_model):
    r = httpx.post(f"{api_without_model}/api/agent/turns", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=60,
                   json={"question": "Show engagements",  # the engagement fast route needs a company in the context (agent-reads-by-name item 4)
                         "context": {"workspace": "stewardiq", "company_id": "7c3df530-407b-468c-9459-b0957ddeb6c8"}})
    assert r.status_code == 200, f"{r.status_code}: {r.text[:300]}"
    assert r.json()["status"] == "done", r.text[:300]
