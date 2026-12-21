"""Argus projects: four projects on the standard Argus process, each with its own schema, rules and workbench
(spec `argus-projects`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from arp.api.auth import Principal, require_role
from arp.domains.argus.projects import rules
from arp.domains.argus.projects.model import Project, ReviewRules
from arp.domains.argus.projects.store import ProjectError

router = APIRouter(prefix="/api/argus/projects", tags=["argus"])


def _error(exc: ProjectError) -> HTTPException:
    return HTTPException(exc.status_code, str(exc))


@router.put("/{project_id}/schema/rules")
def save_rules(project_id: str, req: rules.RulesBody, user: Principal = Depends(require_role("analyst"))) -> Project:
    try:
        return rules.save_rules(project_id, user.user_id, req)
    except ProjectError as exc:
        raise _error(exc) from exc


@router.put("/{project_id}/review-rules")
def save_review_rules(project_id: str, req: ReviewRules, user: Principal = Depends(require_role("analyst"))) -> Project:
    try:
        return rules.save_review_rules(project_id, user.user_id, req)
    except ProjectError as exc:
        raise _error(exc) from exc
