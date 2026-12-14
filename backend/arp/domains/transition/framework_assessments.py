"""Stored framework assessments, their CSV and the handoff of their grades to StewardIQ (spec design-studio-part2,
slice 7, decision 12). A run is one document of `app_documents` (namespace `design_studio_assessments`, key
`<framework_id>@<assessment_id>`); nothing about a company is computed again after it."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

from pydantic import BaseModel

from arp.core.csv_safe import csv_row
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.transition.framework_engine import FrameworkCompanyRow
from arp.domains.transition.handoffs import record_grades
from arp.domains.transition.store import NotFound
from arp.schemas.common import new_id

NAMESPACE = "design_studio_assessments"
CSV_HEADER = [
    "issuer_ref", "company", "sector", "region", "credibility", "feasibility", "blocked_share_pct", "regulation", "technology",
    "demand", "economics", "final_score", "capped", "grade", "stewardiq_grade", "conclusion", "provisional",
]


class FrameworkAssessment(BaseModel):
    assessment_id: str
    framework_id: str
    version: int
    created_by: str
    created_at: str
    companies: list[FrameworkCompanyRow]


class FrameworkAssessmentSummary(BaseModel):
    assessment_id: str
    version: int
    created_by: str
    created_at: str
    company_count: int


class FrameworkAssessmentList(BaseModel):
    assessments: list[FrameworkAssessmentSummary]


class FrameworkHandoffRequest(BaseModel):
    issuer_refs: list[str] | None = None


class FrameworkSkipped(BaseModel):
    issuer_ref: str
    reason: str


class FrameworkHandoffResult(BaseModel):
    handoff_id: str
    sent: dict[str, str]
    skipped: list[FrameworkSkipped]


class AssessmentStore:
    def __init__(self, dsn: str) -> None:
        self.repo = JsonDocumentRepo(dsn, NAMESPACE)

    @staticmethod
    def _key(framework_id: str, assessment_id: str) -> str:
        return f"{framework_id}@{assessment_id}"

    def create(self, framework: dict, companies: list[dict], by: str) -> dict:
        doc = {"assessment_id": new_id("fwa"), "framework_id": framework["framework_id"],
               "version": framework["version"], "created_by": by,
               "created_at": datetime.now(UTC).isoformat(timespec="microseconds"), "companies": companies}
        self.repo.put(self._key(doc["framework_id"], doc["assessment_id"]), doc)
        return doc

    def get(self, framework_id: str, assessment_id: str) -> dict:
        doc = self.repo.get(self._key(framework_id, assessment_id))
        if doc is None:
            raise NotFound(f"Unknown assessment: {assessment_id}.")
        return doc

    def list_for(self, framework_id: str) -> list[dict]:
        keys = [k for k in self.repo.list_keys() if k.startswith(f"{framework_id}@")]
        docs = sorted(self.repo.get_many(keys).values(), key=lambda d: d["created_at"], reverse=True)
        return [{**{k: d[k] for k in ("assessment_id", "version", "created_by", "created_at")}, "company_count": len(d["companies"])}
                for d in docs]


def _cell(value: object) -> object:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return f"{value:.1f}" if isinstance(value, float) else value


def export_csv(assessment: dict) -> str:
    """Header, then one line per company in stored order; numbers with one decimal, booleans `true`/`false`, null empty."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_HEADER)
    for c in assessment["companies"]:
        pillars = c["pillars"]
        writer.writerow(csv_row(_cell(v) for v in (
            c["issuer_ref"], c["company"], c["sector"], c["region"], c["credibility"], c["feasibility"], c["blocked_share_pct"],
            pillars["regulation"], pillars["technology"], pillars["demand"], pillars["economics"], c["final_score"], c["capped"],
            c["grade"], c["stewardiq_grade"], c["conclusion"], c["provisional"])))
    return out.getvalue()


def grades_to_send(assessment: dict, issuer_refs: list[str] | None) -> tuple[dict[str, str], list[dict]]:
    """(ref -> StewardIQ grade, the skipped with their reasons): only the letters A to F go to StewardIQ."""
    by_ref = {c["issuer_ref"]: c for c in assessment["companies"]}
    sent: dict[str, str] = {}
    skipped: list[dict] = []
    for ref in issuer_refs if issuer_refs is not None else list(by_ref):
        company = by_ref.get(ref)
        if company is None:
            skipped.append({"issuer_ref": ref, "reason": "Not in this assessment."})
        elif company["grade"] is None:
            skipped.append({"issuer_ref": ref, "reason": "No grade."})
        elif company["stewardiq_grade"] is None:
            skipped.append({"issuer_ref": ref, "reason": f"Grade {company['grade']} is not a StewardIQ grade."})
        else:
            sent[ref] = company["stewardiq_grade"]
    return sent, skipped


def send_grades(assessment: dict, project_id: str, issuer_refs: list[str] | None, by: str) -> dict:
    """One `stewardship_grades` handoff in the framework's project, so `live_grades` and the worklist need no change."""
    sent, skipped = grades_to_send(assessment, issuer_refs)
    grades = {ref: {"grade": grade, "letter_rating": grade, "scorecard_id": assessment["framework_id"],
                    "scorecard_version": assessment["version"]} for ref, grade in sent.items()}
    handoff = record_grades(project_id, assessment["assessment_id"], grades, by)
    return {"handoff_id": handoff["handoff_id"], "sent": sent, "skipped": skipped}
