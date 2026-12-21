"""The API, the worker and the CLI start without importing the LLM client libraries (audit B5-11: 6-9 s of imports)."""

from __future__ import annotations

import subprocess
import sys

_HEAVY = ("google.genai", "anthropic", "llama_index")
_ENTRIES = ("arp.api.main", "arp.worker.main", "arp.cli")


def test_an_entry_point_does_not_import_the_llm_client_libraries():
    code = "import sys, {}; print([m for m in {!r} if m in sys.modules])".format(", ".join(_ENTRIES), _HEAVY)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=180, check=False)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip().splitlines()[-1] == "[]"
