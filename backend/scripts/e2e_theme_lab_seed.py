"""Seed one finished theme run for Theme Lab tests, without a model call (spec theme-lab-real-data).

    python scripts/e2e_theme_lab_seed.py --taxonomy-id TAX [--spec spec.json] [--status completed] [--failed-count 2]

Writes the run's manifest, one result row per company (`company_matches`) and one review-queue item per match
flagged for review, straight through `RunStore`, then prints `{"run_id": ..., "item_keys": [...]}`. It needs the
same `ARP_POSTGRES_DSN` (and `ARP_RUNS_DIR`) as the API it seeds. The taxonomy must exist already.

`--spec` is a JSON file, or `-` for stdin: a list of matches, or an object `{"matches": [...], "created_at": "..."}`.
A match: `company_id`, `name` (default: the id), `activity_id` (default `a1`), `exposure_estimate`
(`pure_play|significant|minor|none`, default `none`), `confidence` (0-1, default 0.8), `revenue_exposure`
(a share from 0 to 1; leave it out for a match that discloses none), `flagged_for_review` (default false), `verdict`
(`include|exclude|uncertain`; default: `exclude` for the estimate `none`, else `include`), `evidence_status` and `quote` (a
citation the rating shows as its source), `isin` and `lei` (kept with the run's companies, so export and "Send to project
Themes" work), `company_reading`: a stored reading (`StoredReading` in `arp/research/company_reading.py`), and `company_links`: the
stored links (`StoredLinks` in `arp/research/company_links.py`, spec theme-lab-link-types), each written into the company's result row
beside `company_matches`.
The object form takes three more optional keys for the stages of a run (spec theme-lab-stages): `applied` (`companies`: each with
`company_id`, `name`, `has_report` and `left_out_by`, missing ones with their default, and optionally `scope`, the fields of a
`CompanyScope`), stored as the applied list of version 1 with the run's `created_at` as `applied_at`; `older_reports` (company id to
the title of the filing that was too old), written as `older_report` into the result row; and `failed` (a list of `company_id`, `name`,
`error`), each stored as a company of the run and as a run error under the key `company_id`.
A match may carry `report` (`doc_id`, `title`, `published_at`): the newest document the run used, written into the company's result row (spec
theme-lab-quarterly-review). The object form takes `approved_before`, an object in the same form (or the path of a JSON file with one): it is
written first, as an older finished run with its applied list, then submitted by one user and approved by another, with the workspace, the
snapshot and the entry of the approved lists. Its own optional keys are `approved_at` (default 2026-10-12T09:00:00+00:00), `submitted_by` and
`approved_by`; its `created_at` defaults to a day before `approved_at`. Another call for the same taxonomy adds a second run; `version` names the
theme version a run belongs to (default 1).
Without `--spec`, three matches: pure_play 0.91, significant 0.70, minor 0.55, the first two flagged.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.domains.rd_lab.governance import (
    RatifyWorkspaceRequest,
    SubmitReviewRequest,
    ratify_workspace,
    snapshot_repo_for,
    submit_for_review,
)
from arp.domains.rd_lab.theme_builder.applied import AppliedCompany, AppliedStore
from arp.domains.rd_lab.theme_builder.companies import run_settings
from arp.domains.rd_lab.theme_builder.ratings import ratings_now
from arp.domains.rd_lab.theme_builder.review_store import ApprovedList, ReviewStore
from arp.domains.rd_lab.theme_builder.store import CompanyScope, builder_key
from arp.domains.rd_lab.workspace_store import WORKSPACE_NAMESPACE, ThemeWorkspace, ThemeWorkspaceStore
from arp.schemas.common import Citation, CompanyRef, DocType, JobStatus, RunManifest, new_id, now_iso
from arp.schemas.revenue_exposure import MetricExposure, RevenueExposureResult
from arp.schemas.thematic import CompanyMatch, ExposureEstimate, MatchVerdict

DEFAULT_MATCHES = [
    {"company_id": "seed_pure", "name": "Seed Pure Play", "exposure_estimate": "pure_play", "confidence": 0.91,
     "revenue_exposure": 0.62, "flagged_for_review": True},
    {"company_id": "seed_signif", "name": "Seed Significant", "exposure_estimate": "significant", "confidence": 0.70,
     "revenue_exposure": 0.31, "flagged_for_review": True},
    {"company_id": "seed_minor", "name": "Seed Minor", "exposure_estimate": "minor", "confidence": 0.55},
]


def build_match(spec: dict) -> CompanyMatch:
    activity_id = spec.get("activity_id", "a1")
    share = spec.get("revenue_exposure")
    exposure = None
    if share is not None:
        exposure = RevenueExposureResult(
            activity_id=activity_id, revenue=MetricExposure(value_pct=share, source="catalogue"),
            capex=MetricExposure(), sector_relevant=True,
        )
    estimate = ExposureEstimate(spec.get("exposure_estimate", "none"))
    return CompanyMatch(
        company_id=spec["company_id"], name=spec.get("name", spec["company_id"]), ticker=spec.get("ticker"),
        activity_id=activity_id, activity_name=spec.get("activity_name", activity_id),
        verdict=MatchVerdict(spec["verdict"]) if "verdict" in spec else MatchVerdict.EXCLUDE if estimate is ExposureEstimate.NONE else MatchVerdict.INCLUDE,
        exposure_estimate=estimate, confidence=spec.get("confidence", 0.8),
        adjudicator_rationale=spec.get("rationale", "Seeded for a test."),
        revenue_exposure=exposure, flagged_for_review=spec.get("flagged_for_review", False),
        evidence_status=spec.get("evidence_status"),
        citations=[Citation(doc_id="seed_doc", doc_type=DocType.ANNUAL_REPORT, quote=spec["quote"], grounded=True)] if spec.get("quote") else [],
    )


def seed_theme_run(
    store: RunStore, taxonomy_id: str, matches: list[dict], *,
    status: str = "completed", failed_count: int = 0, created_at: str | None = None,
    applied: dict | None = None, older_reports: dict[str, str] | None = None, failed: list[dict] | None = None, approved_before: dict | str | None = None,
    version: int = 1,
) -> dict:
    """Stores the run and returns `{"run_id", "item_keys"}`; `created_at` orders it against other runs of the taxonomy."""
    if approved_before is not None:
        seed_approved(store, taxonomy_id, json.loads(Path(approved_before).read_text(encoding="utf-8")) if isinstance(approved_before, str) else approved_before)
    failed = failed or []
    failed_count += len(failed)
    manifest = RunManifest(
        run_id=new_id("theme"),
        run_type="theme", status=JobStatus(status), params={"taxonomy_id": taxonomy_id, **({"taxonomy_version": version} if version != 1 else {})},
        company_count=len({m["company_id"] for m in matches}) + failed_count, failed_count=failed_count,
        completed_count=len({m["company_id"] for m in matches}),
    )
    if created_at:
        manifest.created_at = created_at
    store.save_manifest(manifest)
    built = [build_match(m) for m in matches]
    named = {m["company_id"]: m for m in matches}
    store.save_companies(manifest.run_id, [
        CompanyRef(company_id=c, name=named[c].get("name", c), isin=named[c].get("isin"), lei=named[c].get("lei")) for c in named
    ] + [CompanyRef(company_id=f["company_id"], name=f.get("name", f["company_id"])) for f in failed])
    for f in failed:
        store.append_error(manifest.run_id, {"key": f["company_id"], "error": f.get("error", "The filing could not be read.")})
    reports = {m["company_id"]: m["report"] for m in reversed(matches) if m.get("report")}
    readings = {m["company_id"]: m["company_reading"] for m in matches if m.get("company_reading")}
    links = {m["company_id"]: m["company_links"] for m in matches if m.get("company_links") is not None}
    for company_id in dict.fromkeys(m.company_id for m in built):
        rows = [m.model_dump(mode="json") for m in built if m.company_id == company_id]
        store.append_result(manifest.run_id, {
            "_key": company_id, "company_matches": rows, **({"company_reading": readings[company_id]} if company_id in readings else {}),
            **({"company_links": links[company_id]} if company_id in links else {}),
            **({"older_report": older_reports[company_id]} if company_id in (older_reports or {}) else {}),
            **({"report": reports[company_id]} if company_id in reports else {})})
    if applied is not None:
        companies = [AppliedCompany(company_id=c["company_id"], name=c.get("name", c["company_id"]), left_out_by=c.get("left_out_by"),
                                    has_report=None if c.get("left_out_by") else c.get("has_report", True)) for c in applied.get("companies", [])]
        AppliedStore(store.dsn).put(taxonomy_id, version, CompanyScope(**applied.get("scope", {})), companies, applied_at=manifest.created_at)
    item_keys = []
    for match in built:
        if match.flagged_for_review:
            key = f"{match.company_id}:{match.activity_id}"
            store.append_review_item(manifest.run_id, {"item_key": key, "queued_at": now_iso(), **match.model_dump(mode="json")})
            item_keys.append(key)
    return {"run_id": manifest.run_id, "item_keys": item_keys}


def seed_approved(store: RunStore, taxonomy_id: str, spec: dict) -> None:
    """An older finished run with its applied list, submitted, approved by another user and kept as the approved list of version 1."""
    approved_at = spec.get("approved_at", "2026-10-12T09:00:00+00:00")
    older = {k: spec[k] for k in ("applied", "older_reports", "failed") if k in spec}
    matches = spec["matches"]
    created = spec.get("created_at") or (datetime.fromisoformat(approved_at) - timedelta(days=1)).isoformat()
    seeded = seed_theme_run(store, taxonomy_id, matches, created_at=created, **older)
    manifest = store.load_manifest(seeded["run_id"])
    applied = AppliedStore(store.dsn).get(taxonomy_id, 1)
    key, workspaces = builder_key(taxonomy_id, 1), ThemeWorkspaceStore.from_dsn(store.dsn)
    rows = [r.model_dump(mode="json") for r in ratings_now(store, [manifest], ThemeWorkspace(taxonomy_id=key), applied.left_out() if applied else ())]
    submitter, approver = spec.get("submitted_by", "seed-submitter"), spec.get("approved_by", "seed-approver")
    count = sum(r["rating"] != "None" for r in rows)
    submit_for_review(workspaces, key, SubmitReviewRequest(expected_version=workspaces.get(key).version, company_count=count), actor=submitter, ratings=rows)
    ratify_workspace(workspaces, snapshot_repo_for(store.dsn), key, RatifyWorkspaceRequest(expected_version=workspaces.get(key).version, company_count=count), approver_id=approver)
    JsonDocumentRepo(store.dsn, WORKSPACE_NAMESPACE).update(key, lambda stored: {**(stored or {}), "ratified_at": approved_at})
    entry = ApprovedList(
        version=1, approved_at=approved_at, approved_by=approver, submitted_by=submitter, ratings=rows,
        companies=[{"company_id": c.company_id, "left_out_by": c.left_out_by} for c in applied.companies] if applied else None,
        settings={"run": run_settings(manifest, get_settings().evidence_max_chunks).model_dump(mode="json"), "links": applied.scope.links if applied else None})
    ReviewStore(store.dsn).change(taxonomy_id, lambda doc: doc.approved.append(entry))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--taxonomy-id", required=True)
    parser.add_argument("--spec", help="JSON file with the matches, or - for stdin")
    parser.add_argument("--status", default="completed", choices=[s.value for s in JobStatus])
    parser.add_argument("--failed-count", type=int, default=0)
    args = parser.parse_args()
    spec: object = DEFAULT_MATCHES
    if args.spec == "-":
        spec = json.load(sys.stdin)
    elif args.spec:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    extra = {k: spec[k] for k in ("applied", "older_reports", "failed", "approved_before", "version") if k in spec} if isinstance(spec, dict) else {}
    matches, created_at = (spec["matches"], spec.get("created_at")) if isinstance(spec, dict) else (spec, None)
    settings = get_settings()
    store = RunStore(require_dsn(settings), settings.runs_dir)
    print(json.dumps(seed_theme_run(
        store, args.taxonomy_id, matches, status=args.status, failed_count=args.failed_count, created_at=created_at, **extra,
    )))


if __name__ == "__main__":
    main()
