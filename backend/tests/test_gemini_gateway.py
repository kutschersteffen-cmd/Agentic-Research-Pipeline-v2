"""Gemini through a company gateway: ARP_GEMINI_BASE_URL plus a token provider whose token is read before every call."""
import json
import sys
import threading
import types as pytypes
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from pydantic import BaseModel

from arp.config import Settings
from arp.llm.factory import build_llm_client
from arp.llm.gemini_client import GeminiClient, load_token_provider


class Answer(BaseModel):
    value: int


class _Gateway(BaseHTTPRequestHandler):
    seen: list[tuple[str, str | None]] = []

    def do_POST(self):  # noqa: N802 - http.server's name
        self.rfile.read(int(self.headers["Content-Length"]))
        _Gateway.seen.append((self.path, self.headers.get("x-goog-api-key")))
        body = json.dumps({
            "candidates": [{"content": {"role": "model", "parts": [{"text": '{"value": 7}'}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def gateway():
    _Gateway.seen = []
    server = HTTPServer(("127.0.0.1", 0), _Gateway)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


class _Rotating:
    """Stands in for a company OAuth token provider: a new token on every read after the first two."""

    def __init__(self):
        self.reads = 0

    @property
    def token(self):
        self.reads += 1
        return "tok-1" if self.reads <= 2 else "tok-2"


async def test_calls_go_to_the_gateway_with_the_current_token_and_a_location_model_name(tmp_path, gateway):
    provider = _Rotating()
    client = GeminiClient(api_key=None, model="gemini-3.5-flash-eu-xb", cache_dir=tmp_path, cache_enabled=False,
                          base_url=gateway, token_provider=provider)
    for _ in range(3):
        answer, usage = await client.complete_structured(system="s", prompt="p", output_model=Answer)
        assert answer.value == 7 and usage.provider == "google"
    paths = [p for p, _ in _Gateway.seen]
    assert all("models/gemini-3.5-flash-eu-xb:generateContent" in p for p in paths)
    assert [k for _, k in _Gateway.seen] == ["tok-1", "tok-1", "tok-2"]  # the expired token is replaced mid-run


def test_the_factory_wires_base_url_and_provider_from_settings(tmp_path, monkeypatch):
    module = pytypes.ModuleType("bank_auth_fake")

    class GoogleOAuthTokenProvider:
        token = "abc"

    module.GoogleOAuthTokenProvider = GoogleOAuthTokenProvider
    monkeypatch.setitem(sys.modules, "bank_auth_fake", module)
    s = Settings(anthropic_api_key=None, gemini_api_key=None, cache_dir=tmp_path, gemini_base_url="https://gw.example",
                 gemini_token_provider="bank_auth_fake:GoogleOAuthTokenProvider")
    assert s.gemini_available
    client = build_llm_client(s, model="gemini-3.5-flash-eu-xb")
    assert isinstance(client, GeminiClient)
    sdk = client._sdk()._api_client
    assert sdk.api_key == "abc" and sdk._http_options.base_url == "https://gw.example"
    # a Claude model id with only the gateway configured falls back to the Gemini fallback model on the gateway
    fallback = build_llm_client(s.model_copy(update={"gemini_fallback_model": "gemini-3.5-flash-eu-xb"}), model="claude-sonnet-5-5")
    assert isinstance(fallback, GeminiClient) and fallback.model == "gemini-3.5-flash-eu-xb"


def test_without_gateway_settings_the_plain_api_key_client_is_unchanged(tmp_path):
    client = build_llm_client(Settings(anthropic_api_key=None, gemini_api_key="g", cache_dir=tmp_path), model="gemini-3.8-flash")
    sdk = client._sdk()._api_client
    assert sdk.api_key == "g" and client._token_provider is None


@pytest.mark.parametrize("spec, message", [
    ("no_colon", "module:Name"),
    ("arp_no_such_module_xyz:Thing", "cannot be loaded"),
    ("json:dumps", "no `token` attribute"),
])
def test_a_bad_token_provider_setting_fails_with_a_clear_message(spec, message):
    with pytest.raises(ValueError, match=message):
        load_token_provider(spec)
