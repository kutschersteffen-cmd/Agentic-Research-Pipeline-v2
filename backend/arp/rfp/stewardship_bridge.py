"""The old live evidence of an RFP answer: a text of StewardIQ numbers added as a reference document with the id -9001.
It is no longer drafted (figures are placeholders now, `figures.py`); answers stored with it still open as after PR 1107."""

from __future__ import annotations

LIVE_STEWARDSHIP_DOC_ID = -9001
LIVE_STEWARDSHIP_TITLE = "StewardIQ Live External Evidence"


def cites_live(sources: list[dict]) -> bool:
    """Whether an answer with these stored sources quotes the old live evidence: figures of one day, which no row of `rfp_reference_documents` holds."""
    return any(src.get("document_id") == LIVE_STEWARDSHIP_DOC_ID for src in sources)
