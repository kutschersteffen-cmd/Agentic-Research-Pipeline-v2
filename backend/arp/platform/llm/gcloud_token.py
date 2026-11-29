"""ARP's own token provider for a Gemini gateway that takes a gcloud access token as its API key.

Set ARP_GEMINI_TOKEN_PROVIDER=arp.platform.llm.gcloud_token:GcloudTokenProvider. Every read of `token` runs
`gcloud auth print-access-token`; GeminiClient reuses a token for ARP_GEMINI_TOKEN_TTL_SECONDS and reads it again
after a 401/403, so the subprocess runs about once per client and TTL, not once per call.
"""

from __future__ import annotations

import shutil
import subprocess


class GcloudTokenProvider:
    def __init__(self, command: str = "gcloud") -> None:
        self._command = command

    @property
    def token(self) -> str:
        exe = shutil.which(self._command)
        if exe is None:
            raise RuntimeError(f"`{self._command}` is not on PATH; GcloudTokenProvider needs the Google Cloud CLI signed in.")
        out = subprocess.run([exe, "auth", "print-access-token"], capture_output=True, text=True, timeout=60, check=False)
        if out.returncode != 0:
            raise RuntimeError(f"`gcloud auth print-access-token` failed with exit code {out.returncode}: {out.stderr.strip()[:200]}")
        return out.stdout.strip()
