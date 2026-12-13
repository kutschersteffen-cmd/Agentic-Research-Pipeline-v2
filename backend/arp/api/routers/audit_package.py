"""The audit package over HTTP (spec audit-package, slice 1): a ZIP for one observation or one run, built at read time
by `arp.db.audit_package`. It carries prompt texts, so it needs the role `analyst`, as the call detail does."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Response

from arp.api.auth import Principal, require_role
from arp.db import audit_package
from arp.db.session import transaction

router = APIRouter(prefix="/api", tags=["audit package"])


def _zip_response(build, filename: str) -> Response:
    try:
        with transaction() as s:
            content = build(s)
    except audit_package.PackageError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return Response(content, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/observations/{observation_id}/audit-package.zip", response_class=Response)
def get_observation_package(
    observation_id: int = Path(ge=1, le=2**63 - 1), user: Principal = Depends(require_role("analyst")),
) -> Response:
    return _zip_response(lambda s: audit_package.observation_package(s, observation_id, user),
                         f"audit-observation-{observation_id}.zip")


@router.get("/runs/{run_id}/audit-package.zip", response_class=Response)
def get_run_package(run_id: str, user: Principal = Depends(require_role("analyst"))) -> Response:
    return _zip_response(lambda s: audit_package.run_package(s, run_id, user), f"audit-run-{run_id}.zip")
