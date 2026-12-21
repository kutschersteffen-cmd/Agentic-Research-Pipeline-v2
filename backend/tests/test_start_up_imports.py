"""The API, the worker and the CLI start without importing the LLM client libraries (audit B5-11: 6-9 s of imports)."""

from __future__ import annotations

import subprocess
import sys

import pytest

_HEAVY = ("google.genai", "anthropic", "llama_index")


@pytest.mark.parametrize("entry", ["arp.api.main", "arp.worker.main", "arp.cli"])
def test_an_entry_point_does_not_import_the_llm_client_libraries(entry):
    code = f"import sys, {entry}; print([m for m in {_HEAVY!r} if m in sys.modules])"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=True)
    assert out.stdout.strip() == "[]"
