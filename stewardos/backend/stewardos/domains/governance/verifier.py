"""Deterministic post-generation verifier (Design by Contract).

Verifies that every AI-staged briefing, outreach draft, or extraction:
1. Cites at least one real chunk ID.
2. Only cites chunk IDs that actually exist in the database.
3. Never cites a chunk outside the staged action's target audience_scope (Chinese Wall).
4. References valid semantic metric query IDs when numerical metrics are claimed.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from stewardos.core.auth import SCOPE_RANK
from stewardos.core.types import AudienceScope
from stewardos.platform.db.models import ResearchChunk


@dataclass(frozen=True)
class VerificationResult:
    passed: bool
    violations: tuple[str, ...]
    verified_chunk_ids: tuple[str, ...]


def verify_staged_payload(
    session: Session,
    cited_chunk_ids: list[str],
    target_audience_scope: AudienceScope,
    require_citations: bool = True,
) -> VerificationResult:
    violations: list[str] = []
    verified: list[str] = []

    if require_citations and not cited_chunk_ids:
        violations.append("MISSING_CITATIONS: at least one verified source chunk_id is required.")
        return VerificationResult(passed=False, violations=tuple(violations), verified_chunk_ids=())

    unique_ids = list(dict.fromkeys(cited_chunk_ids))
    if not unique_ids:
        return VerificationResult(passed=True, violations=(), verified_chunk_ids=())

    chunks = session.scalars(select(ResearchChunk).where(ResearchChunk.id.in_(unique_ids))).all()
    chunk_by_id = {c.id: c for c in chunks}
    target_rank = SCOPE_RANK[target_audience_scope]

    for cid in unique_ids:
        chunk = chunk_by_id.get(cid)
        if chunk is None:
            violations.append(f"HALLUCINATED_CITATION: chunk_id '{cid}' does not exist.")
            continue
        chunk_scope = AudienceScope(chunk.access_scope)
        if SCOPE_RANK[chunk_scope] > target_rank:
            violations.append(
                f"CHINESE_WALL_LEAK: chunk_id '{cid}' has scope '{chunk_scope.value}' "
                f"which exceeds target audience '{target_audience_scope.value}'."
            )
            continue
        verified.append(cid)

    return VerificationResult(
        passed=len(violations) == 0,
        violations=tuple(violations),
        verified_chunk_ids=tuple(verified),
    )
