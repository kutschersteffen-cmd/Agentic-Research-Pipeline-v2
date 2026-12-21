"""Headers for a file the API answers inline (B3-07): a PDF may open in the browser's viewer, anything else is sandboxed."""

from __future__ import annotations


def inline_headers(media_type: str, disposition: str | None = None) -> dict[str, str]:
    """`nosniff`, plus `Content-Security-Policy: sandbox` unless the file is a PDF, so a stored or fetched HTML or SVG
    file cannot run script on our origin."""
    headers = {"X-Content-Type-Options": "nosniff"}
    if disposition:
        headers["Content-Disposition"] = disposition
    if media_type != "application/pdf":
        headers["Content-Security-Policy"] = "sandbox"
    return headers
